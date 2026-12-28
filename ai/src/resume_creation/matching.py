import datetime
from functools import lru_cache
import json
import logging
import math
import os
import re
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from graphs.constants import (
    _ATOMIC_SLASH_COMPOUNDS,
    ELIGIBILITY_MODELS,
    _contains_token,
    _deterministic_clean_jd,
    _split_or_alternatives,
    _split_outside_parens_or_slash,
)
from graphs.experience import _extract_exp_years_range
from graphs.role_classifier import evaluate_location_fit
from resume_creation.models import (
    ResumeMatchEvaluation,
    SHORTLISTING_RANK,
    normalize_shortlisting_chances,
)
from resume_creation.prompts import get_resume_matching_prompt
from utils.db import get_job
from llm import AllTokensExhaustedException, get_llm_response
from utils.latex_cleaner import _strip_latex
from utils.parser import extract_json
from utils.profile_parser import PROFILE_DIR, get_verified_resume_files, parse_candidate_profile

logger = logging.getLogger(__name__)

# Authoritative scoring weights (sum = 1.00)
DIMENSION_WEIGHTS: Dict[str, float] = {
    "mandatory_skills": 0.35,
    "experience_years": 0.15,
    "responsibilities_alignment": 0.15,
    "projects_practical_depth": 0.10,
    "domain_knowledge": 0.10,
    "preferred_qualifications": 0.10,
    "required_qualifications": 0.05,
}

# Strict lexical synonyms ONLY (identical technology/concept — never distinct tools/frameworks).
_STRICT_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "react": ("react", "react.js", "reactjs", "react 18", "react 19", "react 18/19"),
    "next.js": ("next.js", "nextjs"),
    "vue.js": ("vue", "vue.js", "vuejs"),
    "angular": ("angular", "angularjs"),
    "typescript": ("typescript", "ts"),
    "javascript": ("javascript", "js", "es6", "es6+"),
    "node.js": ("node.js", "nodejs", "node"),
    "express.js": ("express.js", "expressjs", "express"),
    "nestjs": ("nestjs", "nest.js"),
    "graphql": ("graphql", "gql"),
    "grpc": ("grpc", "protobuf", "protocol buffers"),
    "rest api": (
        "rest", "rest api", "rest apis", "restful", "restful api",
        "restful apis", "restful web services",
    ),
    "postgresql": ("postgresql", "postgres", "postgres sql", "psql"),
    "mysql": ("mysql",),
    "mssql": ("mssql", "sql server", "microsoft sql server"),
    "mongodb": ("mongodb", "mongo"),
    "cassandra": ("cassandra", "apache cassandra"),
    "sqlite": ("sqlite", "sqlite3"),
    "kubernetes": ("kubernetes", "k8s"),
    "docker": ("docker", "containerization", "containers"),
    "ci/cd": ("ci/cd", "cicd", "continuous integration", "continuous delivery", "continuous deployment"),
    "github actions": ("github actions", "gh actions"),
    "jenkins": ("jenkins",),
    "gitlab ci": ("gitlab ci", "gitlab ci/cd"),
    "terraform": ("terraform", "iac", "infrastructure as code"),
    "fastapi": ("fastapi", "fast-api"),
    "spring boot": ("spring boot", "springboot"),
    "spring security": ("spring security",),
    "spring data jpa": ("spring data jpa", "spring data"),
    "hibernate": ("hibernate",),
    "jpa": ("jpa", "spring data jpa"),
    "junit": ("junit", "junit 5", "junit5"),
    "java": ("java", "core java", "java 8", "java 11", "java 17", "java 21", "java 17/21", "java (17/21)"),
    "python": ("python", "python3", "python 3", "asyncio", "python (asyncio)"),
    "aws": ("aws", "amazon web services"),
    "gcp": ("gcp", "google cloud", "google cloud platform"),
    "azure": ("azure", "microsoft azure"),
    "sse": ("sse", "server-sent events", "server sent events"),
    "websockets": ("websocket", "websockets", "web sockets"),
    "dlq": ("dlq", "dead-letter queue", "dead-letter queues", "dead letter queue", "dead letter queues"),
    "rbac": ("rbac", "role-based access control", "role based access control"),
    "mfe": (
        "mfe", "mfes", "micro-frontend", "micro-frontends",
        "microfrontend", "microfrontends", "module federation", "webpack module federation",
    ),
    "rag": ("rag", "retrieval-augmented generation", "retrieval augmented generation"),
    "llm": ("llm", "llms", "large language model", "large language models"),
    "genai": ("genai", "gen ai", "generative ai"),
    "agentic ai": ("agentic ai", "ai agents", "ai agent", "multi-agent", "multi-agent orchestration", "agentic workflows"),
    "mcp": ("mcp", "model context protocol"),
    "a2a": ("a2a", "a2a protocol", "agent-to-agent protocol"),
    "nl2sql": ("nl2sql", "text-to-sql", "natural language to sql"),
    "vlm": ("vlm", "vlms", "vision-language model", "vision-language models"),
    "idp": ("idp", "intelligent document processing"),
    "stt": ("stt", "speech-to-text", "speech to text"),
    "tts": ("tts", "text-to-speech", "text to speech"),
    "llm-as-a-judge": ("llm-as-a-judge", "ai-as-a-judge", "llm as a judge", "ai as a judge"),
    "oauth": ("oauth", "oauth 2.0", "oauth2", "google oauth 2.0"),
    "stripe": ("stripe", "stripe api"),
    "tailwind css": ("tailwind", "tailwind css", "tailwindcss"),
    "redux toolkit": ("redux toolkit", "redux"),
    "tanstack query": ("tanstack query", "react query"),
    "oop": ("oop", "object-oriented programming", "object oriented programming"),
    "dsa": ("dsa", "data structures & algorithms", "data structures and algorithms"),
    "nlp": ("nlp", "natural language processing"),
    "ml": ("machine learning", "ml", "deep learning"),
    "pytorch": ("pytorch", "torch"),
    "tensorflow": ("tensorflow", "tf", "keras"),
    "huggingface": ("huggingface", "hugging face", "transformers"),
    "pydantic": ("pydantic", "pydantic v2"),
    "redis": ("redis", "redis cache", "redis streams"),
    "elasticsearch": ("elasticsearch", "elastic search", "elk", "opensearch"),
    "snowflake": ("snowflake",),
    "databricks": ("databricks",),
    "apache spark": ("apache spark", "spark", "pyspark"),
    "apache airflow": ("apache airflow", "airflow"),
    "dbt": ("dbt", "data build tool"),
    "bigquery": ("bigquery", "google bigquery"),
    "celery": ("celery",),
    "linux": ("linux", "unix", "ubuntu", "bash", "shell scripting"),
    "nginx": ("nginx",),
    "prometheus": ("prometheus",),
    "grafana": ("grafana",),
    "datadog": ("datadog",),
    "opentelemetry": ("opentelemetry", "otel"),
    "vllm": ("vllm",),
    "mlflow": ("mlflow",),
    "ray": ("ray", "ray serve"),
    "trpc": ("trpc",),
    "azure openai": ("azure openai", "azure open ai"),
    "pinecone": ("pinecone",),
    "weaviate": ("weaviate",),
    "qdrant": ("qdrant",),
    "faiss": ("faiss",),
    "pgvector": ("pgvector",),
    "chromadb": ("chromadb", "chroma", "chroma db"),
    "milvus": ("milvus",),
    "vector database": ("vector database", "vector databases", "vector db", "vector dbs", "vector store", "vector stores"),
    "microservices": ("microservices", "microservice architecture", "microservices architecture"),
    "distributed systems": ("distributed systems", "distributed system", "distributed architecture"),
    "event-driven": ("event-driven", "event driven", "event-driven architecture", "event driven architecture", "event-driven architectures", "event driven architectures"),
    "serverless": ("serverless", "aws lambda", "cloud functions", "cloud run", "gcp cloud run", "google cloud run"),
    "observability": ("observability", "llm observability", "ai observability", "tracing", "opentelemetry", "otel"),
    "llmops": ("llmops", "llm ops", "llm evaluation", "llm observability", "langsmith", "langfuse", "ragas", "llm gateway", "prompt caching"),
    "mlops": ("mlops", "ml ops", "mlflow", "kubeflow", "sagemaker", "model serving", "vllm", "docker", "kubernetes"),
    "distributed computing": ("distributed computing", "distributed systems", "multiprocessing", "worker pools", "redis streams", "microservices", "kafka"),
    "cloud-native": ("cloud-native", "cloud native", "docker", "kubernetes", "microservices", "cloud run", "serverless"),
    "reasoning": ("reasoning", "reasoning techniques", "react agents", "multi-agent", "langgraph", "chain-of-thought"),
    "sql": ("sql", "t-sql", "pl/sql"),
    "nosql": ("nosql", "no-sql"),
    "prisma": ("prisma", "prisma orm"),
    "drizzle": ("drizzle", "drizzle orm"),
    "pandas": ("pandas",),
    "numpy": ("numpy",),
    "scikit-learn": ("scikit-learn", "sklearn"),
    "playwright": ("playwright",),
    "cypress": ("cypress",),
    "postman": ("postman",),
    "swagger": ("swagger", "openapi", "openapi spec"),
    "rabbitmq": ("rabbitmq", "rabbit mq"),
    "sqs": ("sqs", "aws sqs", "amazon sqs"),
    "s3": ("s3", "aws s3", "amazon s3"),
    "dynamodb": ("dynamodb", "dynamo db"),
    "nextauth": ("nextauth", "nextauth.js", "auth.js"),
    "c++": ("c++", "cpp"),
    "c#": ("c#", "csharp", "c-sharp"),
    "ruby": ("ruby",),
    "ruby on rails": ("ruby on rails", "rails", "ror"),
    "php": ("php",),
    "laravel": ("laravel",),
    "rust": ("rust", "rustlang"),
    "scala": ("scala",),
    "kotlin": ("kotlin",),
    "swift": ("swift", "swiftui"),
    "flutter": ("flutter",),
    "react native": ("react native",),
    ".net": (".net", "dotnet", "asp.net", ".net core", "asp.net core"),
    "go": ("go", "golang"),
    "git": ("git", "version control"),
    "system design": ("system design", "hld", "lld", "system design (hld/lld)"),
    "hikaricp": ("hikaricp", "hikari"),
    "explain analyze": ("explain analyze",),
    "transactional outbox": ("transactional outbox", "outbox pattern"),
    "b-tree indexing": ("b-tree indexing", "b-tree indexes", "b-tree index"),
    "cross-encoder reranking": ("cross-encoder reranking", "cross-encoder", "reranking"),
    "html": ("html", "html5"),
    "css": ("css", "css3"),
}

# Adjacent / transferable sibling technologies (NEVER counted as exact match).
_ADJACENT_TECH_GROUPS: Tuple[Tuple[str, ...], ...] = (
    ("vector database", "qdrant", "faiss", "pgvector", "pinecone", "chroma", "chromadb", "weaviate", "milvus"),
    ("postgresql", "postgres", "mysql", "mssql", "sql server", "oracle", "sqlite", "mariadb"),
    ("mongodb", "dynamodb", "cassandra", "couchdb", "firestore"),
    ("aws", "gcp", "azure", "google cloud", "oci", "oracle cloud", "oracle cloud infrastructure"),
    ("ci/cd", "jenkins", "github actions", "gitlab ci", "circleci", "azure devops"),
    ("langgraph", "langchain", "llamaindex", "crewai", "autogen", "semantic kernel", "google adk", "claude agent sdk"),
    ("langsmith", "langfuse", "ragas", "deepeval", "arize", "braintrust"),
    ("openai", "anthropic", "claude", "gemini", "llama", "bedrock", "vertex ai", "snowflake cortex", "azure openai"),
    ("kafka", "rabbitmq", "redis streams", "sqs", "pubsub", "pub/sub", "pulsar", "activemq"),
    ("redux", "redux toolkit", "zustand", "recoil", "mobx", "jotai"),
    ("react", "next.js", "nextjs", "remix", "gatsby"),
    ("express", "express.js", "nestjs", "fastify", "koa", "hono"),
    ("fastapi", "django", "flask"),
    ("kubernetes", "k8s", "helm", "ecs", "eks", "gke", "cloud run"),
    ("jest", "vitest", "mocha", "cypress", "playwright", "react testing library"),
    ("junit", "junit 5", "mockito", "testng"),
    ("hibernate", "jpa", "spring data jpa", "mybatis", "jooq"),
    ("sqlalchemy", "sqlmodel", "tortoise", "prisma", "drizzle", "typeorm"),
    ("jwt", "oauth", "oauth 2.0", "oidc", "saml", "keycloak", "auth0", "spring security", "nextauth"),
    ("terraform", "pulumi", "cloudformation", "cdk", "ansible"),
    ("tesseract", "rapidocr", "paddleocr", "textract", "document ai"),
    ("faster-whisper", "whisper", "deepgram", "assemblyai"),
    ("pytorch", "tensorflow", "tf", "keras", "jax", "scikit-learn"),
    ("pandas", "polars", "numpy", "pyspark", "apache spark", "dask"),
    ("apache spark", "pyspark", "databricks", "snowflake", "bigquery", "redshift"),
    ("apache airflow", "airflow", "prefect", "dagster", "luigi", "celery"),
    ("redis", "memcached", "hazelcast", "elasticache"),
    ("elasticsearch", "opensearch", "algolia", "typesense", "solr"),
    ("prometheus", "grafana", "datadog", "opentelemetry", "new relic", "splunk", "cloudwatch"),
    ("microservices", "distributed systems", "service-oriented architecture", "event-driven architecture"),
    ("react native", "flutter", "swift", "kotlin"),
    ("pydantic", "marshmallow", "zod", "joi", "cerberus"),
    ("vllm", "tgi", "tensorrt-llm", "triton", "ollama", "llama.cpp"),
    ("mlflow", "kubeflow", "sagemaker", "wandb"),
    ("rest api", "graphql", "grpc", "trpc"),
)

_MONTH_MAP: Dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_DATE_RANGE_RE = re.compile(
    r"(?P<s_mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"0?[1-9]|1[0-2])?"
    r"[\s/.,-]*(?P<s_yr>(?:19|20)\d{2})\s*(?:-|–|—|to)\s*"
    r"(?:(?P<present>present|current|now|ongoing|till\s+date|to\s+date)|"
    r"(?:(?P<e_mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"0?[1-9]|1[0-2])[\s/.,-]*)?(?P<e_yr>(?:19|20)\d{2}))",
    re.IGNORECASE,
)

_STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "that", "this", "from", "will", "have", "your",
    "you", "our", "are", "is", "in", "on", "of", "to", "as", "an", "be", "by",
    "or", "at", "it", "if", "so", "do", "up", "no", "we", "us", "via", "per",
    "etc", "using", "across", "into", "over", "work", "working", "based",
    "build", "building", "develop", "developing", "design", "designing", "team",
    "teams", "software", "engineer", "engineering", "applications", "application",
    "systems", "system", "experience", "strong", "high", "scalable", "reliable",
    "ability", "skills", "skill", "knowledge", "good", "great", "plus", "years",
    "year", "role", "roles", "must", "should", "preferred", "required", "hands",
    "production", "solutions", "solution", "services", "service", "code", "coding",
    "new", "end", "well", "within", "through", "including", "such", "other", "both",
    "write", "writing", "ensure", "ensuring", "maintain", "maintaining", "collaborate",
    "collaborating", "product", "products", "platform", "platforms", "features",
    "feature", "tools", "tool", "best", "practices", "practice", "modern",
    "large", "real", "time", "complex", "core", "key", "various", "multiple",
    "several", "related", "relevant", "excellent", "solid", "deep", "proven",
    "demonstrated", "minimum", "least", "looking", "candidate", "ideal", "join",
    "help", "drive", "deliver", "delivery", "support", "understand", "understanding",
    "own", "ownership", "stack", "level", "tech", "technical", "framework",
    "frameworks", "language", "languages", "environment", "environments",
    "architecture", "architectures", "proficiency", "proficient", "familiarity",
    "expertise", "hands-on", "background",
}

_ALL_KNOWN_TECH_TOKENS: Set[str] = {
    tok
    for group in list(_STRICT_SYNONYMS.values()) + list(_ADJACENT_TECH_GROUPS)
    for tok in group
}

_SEMANTIC_CONCEPT_CLUSTERS: Dict[str, Set[str]] = {
    "llm_agents": {
        "llm", "llms", "agent", "agents", "agentic", "langgraph", "langchain",
        "orchestration", "tool calling", "mcp", "multi-agent", "hallucination",
        "guardrails", "evals", "prompt", "structured outputs",
    },
    "rag_retrieval": {
        "rag", "retrieval", "vector", "embeddings", "embedding", "chunking",
        "reranking", "cross-encoder", "hybrid search", "bm25", "semantic search",
        "qdrant", "faiss", "pgvector", "pinecone",
    },
    "backend_api": {
        "api", "apis", "rest", "restful", "rest api", "fastapi", "spring boot", "express",
        "nestjs", "endpoint", "endpoints", "middleware", "pagination",
        "idempotency", "rate limiting", "authentication", "authorization", "microservices",
    },
    "distributed_async": {
        "distributed", "kafka", "queue", "worker", "workers", "async", "asynchronous",
        "celery", "outbox", "dlq", "event-driven", "concurrency", "streaming",
        "sse", "websocket", "websockets",
    },
    "databases_sql": {
        "sql", "postgresql", "postgres", "mysql", "mongodb", "database", "schema",
        "query", "indexing", "index", "transactions", "acid", "explain analyze",
        "hikaricp", "orm", "migration",
    },
    "frontend_ui": {
        "react", "next.js", "typescript", "javascript", "frontend", "component",
        "components", "state management", "redux", "tailwind", "responsive",
        "accessibility", "browser", "extension", "dom", "rendering",
    },
    "cloud_devops": {
        "docker", "kubernetes", "aws", "gcp", "azure", "ci/cd", "github actions",
        "jenkins", "terraform", "deployment", "containers", "nginx", "linux",
        "monitoring", "logging",
    },
    "testing_quality": {
        "test", "tests", "testing", "unit", "integration", "pytest", "jest",
        "junit", "mockito", "wiremock", "testcontainers", "playwright", "cypress",
        "e2e", "tdd", "qa", "verification", "evals", "ragas", "langsmith",
    },
    "ml_dl_training": {
        "pytorch", "tensorflow", "fine-tuning", "training", "inference", "vllm",
        "gpu", "cuda", "model serving", "classification", "nlp", "computer vision", "ocr",
    },
    "data_engineering": {
        "etl", "elt", "pipeline", "pipelines", "spark", "airflow", "dbt",
        "snowflake", "databricks", "bigquery", "warehouse", "lakehouse", "ingestion",
    },
    "analytics_security": {
        "analytics", "dashboard", "metrics", "latency", "throughput", "security",
        "rbac", "oauth", "jwt", "encryption", "pii", "compliance",
    },
}

_INDUSTRY_DOMAIN_TERMS: Dict[str, Tuple[str, ...]] = {
    "fintech_payments": (
        "fintech", "banking", "payment gateway", "payments infrastructure", "lending",
        "underwriting", "kyc", "aml", "pci-dss", "pci dss", "ledger", "trading", "settlement",
    ),
    "healthcare_medtech": (
        "healthcare", "healthtech", "clinical", "hipaa", "hl7", "fhir", "ehr",
        "emr", "telehealth", "pharma", "patient care", "medical devices",
    ),
    "blockchain_web3": (
        "blockchain", "web3", "solidity", "smart contract", "smart contracts",
        "defi", "ethereum", "solana", "nft", "crypto exchange",
    ),
    "cybersecurity": (
        "cybersecurity", "siem", "soc2", "zero trust", "penetration testing",
        "vulnerability", "threat detection", "iam", "devsecops", "appsec",
    ),
    "ecommerce_retail": (
        "e-commerce", "ecommerce", "checkout", "cart", "catalog", "marketplace",
        "fulfillment", "inventory management", "order management", "retail",
    ),
    "embedded_iot": (
        "embedded", "firmware", "rtos", "microcontroller", "fpga", "iot", "can bus", "ble",
    ),
    "gaming_graphics": (
        "unity", "unreal engine", "opengl", "vulkan", "directx", "shader", "game engine",
    ),
    "adtech_martech": (
        "adtech", "real-time bidding", "rtb", "programmatic advertising", "attribution", "martech",
    ),
    "privacy_compliance": (
        "privacy", "dpdp", "gdpr", "consent management", "compliance", "audit trail", "governance",
    ),
    "document_ai_enterprise": (
        "intelligent document processing", "idp", "ocr", "document extraction",
        "enterprise knowledge", "text-to-sql", "nl2sql", "rag",
    ),
}

_PAIR_SPLIT_COMPOUNDS: Dict[str, Tuple[str, str]] = {
    "html/css": ("html", "css"),
    "html / css": ("html", "css"),
    "css/html": ("css", "html"),
}

_UMBRELLA_EVIDENCE_MAP: Dict[str, Tuple[str, ...]] = {
    "backend development": ("spring boot", "fastapi", "node.js", "express.js", "nestjs", "microservices", "rest api", "rest apis", "python", "java", "backend"),
    "backend engineering": ("spring boot", "fastapi", "node.js", "express.js", "nestjs", "microservices", "rest api", "rest apis", "python", "java", "backend"),
    "server-side development": ("spring boot", "fastapi", "node.js", "express.js", "nestjs", "microservices", "rest api", "rest apis"),
    "frontend development": ("react", "next.js", "vue.js", "angular", "typescript", "javascript", "mfe", "frontend"),
    "frontend engineering": ("react", "next.js", "vue.js", "angular", "typescript", "javascript", "mfe", "frontend"),
    "databases": ("postgresql", "mysql", "mssql", "mongodb", "sqlite", "cassandra", "redis", "qdrant", "faiss", "sql", "nosql", "database"),
    "database": ("postgresql", "mysql", "mssql", "mongodb", "sqlite", "cassandra", "redis", "qdrant", "faiss", "sql", "nosql", "database"),
    "relational databases": ("postgresql", "mysql", "mssql", "sqlite", "sql"),
    "rdbms": ("postgresql", "mysql", "mssql", "sqlite", "sql"),
    "data stores": ("postgresql", "mysql", "mssql", "mongodb", "redis", "qdrant", "faiss"),
    "apis": ("rest", "rest api", "rest apis", "graphql", "grpc", "fastapi", "openfeign", "endpoints"),
    "api": ("rest", "rest api", "rest apis", "graphql", "grpc", "fastapi", "openfeign", "endpoints"),
    "api development": ("rest", "rest api", "rest apis", "graphql", "grpc", "fastapi", "openfeign"),
    "api integration": ("rest", "rest api", "rest apis", "graphql", "grpc", "openfeign", "webhooks"),
    "web services": ("rest", "rest api", "rest apis", "graphql", "grpc", "spring boot", "fastapi"),
    "asynchronous programming": ("asyncio", "async", "redis streams", "celery", "kafka", "rabbitmq", "websockets", "sse", "worker pools", "dlq", "asynchronous"),
    "async programming": ("asyncio", "async", "redis streams", "celery", "kafka", "rabbitmq", "websockets", "sse", "worker pools"),
    "async processing": ("asyncio", "async", "redis streams", "celery", "kafka", "rabbitmq", "worker pools", "dlq"),
    "cloud deployment": ("aws", "gcp", "azure", "cloud run", "docker", "kubernetes", "snowpark", "vercel"),
    "cloud infrastructure": ("aws", "gcp", "azure", "cloud run", "docker", "kubernetes", "terraform"),
    "cloud-based ai infrastructure": ("aws", "gcp", "azure", "cloud run", "bedrock", "vertex ai", "snowflake cortex", "docker"),
    "ai infrastructure": ("aws", "gcp", "azure", "cloud run", "bedrock", "vertex ai", "llm gateway", "docker", "kubernetes"),
    "cloud platforms": ("aws", "gcp", "azure", "cloud run", "snowpark"),
    "cloud-native development": ("docker", "kubernetes", "microservices", "cloud run", "aws", "gcp", "azure", "cloud-native"),
    "llm fundamentals": ("llm", "llms", "large language models", "genai", "prompt engineering", "rag", "langgraph"),
    "llm apis": ("llm", "llms", "openai", "anthropic", "claude", "gemini", "bedrock", "vertex ai", "snowflake cortex"),
    "llm capabilities": ("llm", "llms", "large language models", "genai", "prompt engineering", "tool calling", "structured outputs"),
    "reasoning techniques": ("react", "multi-agent", "langgraph", "chain-of-thought", "agentic workflows", "reasoning"),
    "agentic systems": ("agentic ai", "agentic workflows", "ai agents", "multi-agent", "langgraph", "langchain", "claude agent sdk", "google adk", "mcp"),
    "agentic systems development": ("agentic ai", "agentic workflows", "ai agents", "multi-agent", "langgraph", "langchain", "claude agent sdk", "google adk", "mcp"),
    "machine learning fundamentals": ("machine learning", "pytorch", "tensorflow", "nlp", "embeddings", "reranking", "llm"),
    "security basics": ("rbac", "spring security", "jwt", "oauth", "prompt-injection defense", "guardrails", "sqlcipher", "api security"),
    "application security": ("rbac", "spring security", "jwt", "oauth", "guardrails", "api security"),
    "authentication": ("spring security", "jwt", "oauth", "oauth 2.0", "rbac", "http-only cookie sessions"),
    "authorization": ("spring security", "jwt", "oauth", "oauth 2.0", "rbac"),
    "authentication and authorization": ("spring security", "jwt", "oauth", "oauth 2.0", "rbac"),
    "identity authentication and authorization": ("spring security", "jwt", "oauth", "oauth 2.0", "rbac"),
    "security paradigms related to authentication and authorization": ("spring security", "jwt", "oauth", "oauth 2.0", "rbac", "api security"),
    "web client and server architecture": ("react", "rest", "rest api", "spring boot", "node.js", "fastapi", "express.js", "bff", "microservices"),
    "ai observability": ("langsmith", "langfuse", "ragas", "observability", "opentelemetry", "structured logging"),
    "llm observability": ("langsmith", "langfuse", "ragas", "observability", "structured logging"),
    "observability platforms": ("langsmith", "langfuse", "prometheus", "grafana", "datadog", "opentelemetry", "structured logging"),
    "monitoring and observability": ("langsmith", "langfuse", "prometheus", "grafana", "datadog", "opentelemetry", "structured logging"),
    "tracing frameworks": ("langsmith", "langfuse", "opentelemetry"),
    "automated testing": ("junit", "mockito", "jest", "react testing library", "pytest", "playwright", "cypress", "wiremock", "testcontainers"),
    "automated testing frameworks": ("junit", "mockito", "jest", "react testing library", "pytest", "playwright", "cypress", "wiremock", "testcontainers"),
    "unit testing": ("junit", "mockito", "jest", "react testing library", "pytest"),
    "ai-assisted development tools": ("cursor", "github copilot", "claude code", "copilot"),
}

_RESP_PROSE_FLUFF: Set[str] = {
    "implement", "implementing", "follow", "following", "internal", "conventions",
    "standard", "standards", "procedures", "decisions", "peers", "manager",
    "project", "projects", "lead", "leading", "understand", "tasks", "review",
    "reviews", "contribute", "contributing", "high-volume", "partner", "partnering",
    "cross-functional", "business", "units", "conduct", "identify", "resolve",
    "issues", "ceremonies", "discussions", "components", "enhancements",
    "requirements", "functionality", "translate", "participate", "collaborate",
    "deliver", "ensure", "maintain", "support", "agile", "sdlc", "best",
    "practices", "clean", "reusable", "quality", "modern", "various", "needs",
}


def _compute_semantic_similarity(
    jd_text: str,
    resume_text: str,
    resume_exp_proj_text: str,
) -> Dict[str, Any]:
    """Deterministic concept-cluster + bigram/unigram TF cosine similarity (stdlib only)."""
    jd_clean = (jd_text or "").lower()
    ev_clean = (resume_exp_proj_text or resume_text or "").lower()
    full_clean = (resume_text or "").lower()

    matched_concepts: List[str] = []
    missing_concepts: List[str] = []
    required_clusters = 0
    matched_score = 0.0

    for name, terms in _SEMANTIC_CONCEPT_CLUSTERS.items():
        jd_hits = sum(1 for t in terms if _contains_token(jd_clean, t))
        if jd_hits == 0:
            continue
        required_clusters += 1
        res_hits = sum(1 for t in terms if _contains_token(ev_clean, t))
        full_hits = sum(1 for t in terms if _contains_token(full_clean, t)) if res_hits == 0 else res_hits
        if res_hits >= 2 or (jd_hits == 1 and res_hits >= 1):
            matched_concepts.append(name)
            matched_score += 1.0
        elif res_hits >= 1 or full_hits >= 1:
            matched_concepts.append(f"{name} (partial)")
            matched_score += 0.6
        else:
            missing_concepts.append(name)

    concept_cov = (matched_score / required_clusters) if required_clusters > 0 else 0.70

    def _tokens_for_cos(text: str) -> Counter:
        words = [
            w for w in re.findall(r"[a-z][a-z0-9+#.-]{1,}", text)
            if w.rstrip(".-") not in _STOPWORDS and w.rstrip(".-") not in _RESP_PROSE_FLUFF and len(w.rstrip(".-")) >= 2
        ]
        counts: Counter = Counter(words)
        for i in range(len(words) - 1):
            counts[f"{words[i]}_{words[i + 1]}"] += 1
        return counts

    v1 = _tokens_for_cos(jd_clean[:6000])
    v2 = _tokens_for_cos((ev_clean or full_clean)[:6000])
    if not v1 or not v2:
        cos_sim = 0.5 if required_clusters == 0 else 0.0
    else:
        dot = sum(cnt * v2[tok] for tok, cnt in v1.items() if tok in v2)
        n1 = math.sqrt(sum(c * c for c in v1.values()))
        n2 = math.sqrt(sum(c * c for c in v2.values()))
        cos_sim = (dot / (n1 * n2)) if (n1 > 0 and n2 > 0) else 0.0

    blended = round(min(1.0, 0.75 * concept_cov + 0.25 * min(1.0, cos_sim * 2.2)), 3)
    return {
        "similarity": blended,
        "concept_coverage": round(concept_cov, 3),
        "cosine_similarity": round(cos_sim, 3),
        "required_clusters": required_clusters,
        "matched_concepts": matched_concepts,
        "missing_concepts": missing_concepts,
    }


def _evaluate_domain_fit(
    jd_text: str,
    resume_text: str,
    job_info: Dict[str, Any],
) -> Dict[str, Any]:
    """Detect specialized industry/domain requirements strictly from role/domain/skills/responsibilities
    (ignoring trailing benefits/EEO boilerplate so words like 'healthcare benefits' never skew scoring)."""
    resp_list = [str(x) for x in (job_info.get("responsibilities") or []) if str(x).strip()]
    core_list = [str(x) for x in (job_info.get("required_core_skills") or []) if str(x).strip()]
    focused_jd = " ".join(resp_list) if resp_list else (jd_text or "")[:1200]
    jd_combined = " ".join([
        str(job_info.get("domain") or ""),
        str(job_info.get("role") or ""),
        " ".join(core_list),
        " ".join(str(x) for x in (job_info.get("extra") or [])),
        focused_jd,
    ]).lower()
    res_low = (resume_text or "").lower()

    required_domains: List[str] = []
    matched_domains: List[str] = []
    missing_domains: List[str] = []

    for dom_name, cues in _INDUSTRY_DOMAIN_TERMS.items():
        if any(_contains_token(jd_combined, c) for c in cues):
            required_domains.append(dom_name)
            if any(_contains_token(res_low, c) for c in cues):
                matched_domains.append(dom_name)
            else:
                missing_domains.append(dom_name)

    if not required_domains:
        ratio = 0.50
    else:
        ratio = round(len(matched_domains) / len(required_domains), 3)

    return {
        "required_domains": required_domains,
        "matched_domains": matched_domains,
        "missing_domains": missing_domains,
        "domain_fit_ratio": ratio,
    }


def _evaluate_education_fit(resume_text: str, job_info: Dict[str, Any]) -> Dict[str, Any]:
    """Check whether JD mandates a graduate/CS degree vs candidate's evidenced degree."""
    raw_edu = str(job_info.get("education") or "").strip().lower()
    edu_field = "" if raw_edu in ("", "not provided", "none", "n/a") else raw_edu
    jd_combined = "\n".join([
        part for part in (
            edu_field,
            str(job_info.get("description_text") or ""),
            "\n".join(str(x) for x in (job_info.get("extra") or [])),
        )
        if part
    ]).lower()
    res_low = (resume_text or "").lower()

    has_bachelors = bool(re.search(r"\b(?:b\.?e\.?|b\.?tech|bachelor|b\.?s\.?)\b", res_low))
    has_masters = bool(re.search(r"\b(?:m\.?tech|m\.?e\.?|m\.?s\.?|master'?s|mca)\b", res_low))
    has_phd = bool(re.search(r"\b(?:ph\.?d|doctorate)\b", res_low))

    jd_norm_edu = re.sub(r"\b(ph|b|m)\.?\s*(d|s|e|tech)\.?(?=\s|$|,|/|\))", r"\1\2", jd_combined)
    jd_mentions_bachelor_or_pref = bool(
        re.search(r"\b(?:bachelor|b\.?e\.?|b\.?tech|b\.?s\.?|or\s+equivalent|preferred|nice[\s-]*to[\s-]*have|plus)\b", jd_norm_edu)
    )
    requires_phd = False
    requires_masters = False
    for sent in re.split(r"[\n.;]+", jd_norm_edu):
        sc = sent.strip()
        if not sc:
            continue
        has_bachelor_in_sent = bool(
            re.search(r"\b(?:bachelor'?s?|btech|be|bs|undergraduate)\b", sc)
        )
        is_pref_or_equiv = bool(
            re.search(
                r"\b(?:preferred|plus|bonus|desired|nice[\s-]*to[\s-]*have|or\s+bachelor|or\s+equivalent|"
                r"bachelor'?s?\s*/\s*master'?s?|be\s*/\s*me|btech\s*/\s*mtech|bs\s*/\s*ms|"
                r"bs\s+or\s+ms|bachelor'?s?\s+or\s+master'?s?|undergraduate\s+or\s+graduate)\b",
                sc,
            )
            or (has_bachelor_in_sent and re.search(r"/|\bor\b", sc))
        )
        is_pure_edu_field_only = (bool(edu_field) and sc == edu_field and jd_mentions_bachelor_or_pref)
        has_mand_cue = (
            bool(
                re.search(r"\b(?:must\s+hold|requires?|required|mandatory|minimum|education|qualification)\b", sc)
                or re.match(r"^(?:[-*]\s*)?(?:a\s+)?(?:phd|ph\.?d|doctorate|master'?s|mtech|m\.?tech|ms\s+in|m\.?s\.?\s+in)\b", sc)
            )
            or (bool(edu_field) and sc in edu_field and not is_pure_edu_field_only)
        )
        if re.search(r"\b(?:phd|ph\.?d|doctorate)\b", sc) and has_mand_cue and not is_pref_or_equiv and not is_pure_edu_field_only:
            requires_phd = True
        if re.search(r"\b(?:master'?s|mtech|m\.?tech|ms\s+in|m\.?s\.?\s+in)\b", sc) and has_mand_cue and not is_pref_or_equiv and not is_pure_edu_field_only:
            requires_masters = True

    requires_bachelors = bool(re.search(r"\b(?:bachelor'?s|b\.?tech|b\.?e\.?|b\.?s\.?|cs\s+degree)\b", jd_combined))

    missing_req: Optional[str] = None
    meets = True
    if requires_phd and not has_phd:
        meets = False
        missing_req = "PhD / Doctorate required"
    elif requires_masters and not (has_masters or has_phd):
        meets = False
        missing_req = "Master's degree required (candidate holds Bachelor's)"
    elif requires_bachelors and not (has_bachelors or has_masters or has_phd):
        meets = False
        missing_req = "Bachelor's degree not clearly evidenced"

    return {
        "meets_education": meets,
        "requires_phd": requires_phd,
        "requires_masters": requires_masters,
        "requires_bachelors": requires_bachelors,
        "missing_requirement": missing_req,
    }

_SOFT_PHRASE_RE = re.compile(
    r"\b(?:communication|team\s*work|teamwork|problem[\s-]*solving|analytical|ownership|"
    r"self[\s-]*starter|fast\s+learner|eager\s+to\s+learn|adaptability|leadership|"
    r"collaboration|interpersonal|time\s+management|attention\s+to\s+detail|"
    r"agile\s+mindset|work\s+ethic|startup\s+mindset|bias\s+for\s+action)\b",
    re.IGNORECASE,
)


def _extract_headline_from_latex(latex_source: str) -> str:
    if not latex_source:
        return ""
    body_start = latex_source.find(r"\begin{document}")
    header_slice = latex_source[body_start:] if body_start != -1 else latex_source
    sec_match = re.search(r"\\section\*?\{", header_slice)
    if sec_match:
        header_slice = header_slice[: sec_match.start()]
    hl_match = re.search(r"\\selectfont\s*([^}]+)\}", header_slice)
    if not hl_match:
        return ""
    headline = hl_match.group(1)
    headline = (
        headline.replace(r"\&", "&")
        .replace(r"\%", "%")
        .replace(r"\_", "_")
        .replace(r"\#", "#")
        .replace(r"\$", "$")
    )
    return re.sub(r"\s+", " ", headline).strip()


def extract_resume_text_for_matching(latex_source: str) -> str:
    """Convert LaTeX resume to plain text while preserving the role headline."""
    headline = _extract_headline_from_latex(latex_source)
    body = _strip_latex(latex_source)
    if headline and headline.lower() not in body[:200].lower():
        return f"Headline: {headline}\n\n{body}".strip()
    return body


def _parse_resume_sections(resume_text: str) -> Dict[str, str]:
    buckets: Dict[str, List[str]] = {
        "headline": [],
        "skills": [],
        "experience": [],
        "education": [],
        "achievements": [],
        "projects": [],
        "other": [],
    }
    current = "other"
    _bare_heading_map = {
        "skills": "skills",
        "technical skills": "skills",
        "core skills": "skills",
        "work experience": "experience",
        "experience": "experience",
        "professional experience": "experience",
        "employment": "experience",
        "work history": "experience",
        "education": "education",
        "academic background": "education",
        "achievements": "achievements",
        "awards": "achievements",
        "honors": "achievements",
        "certifications": "achievements",
        "projects": "projects",
        "selected projects": "projects",
        "key projects": "projects",
    }
    for line in (resume_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.lower().startswith("headline:") and current == "other":
            buckets["headline"].append(s.split(":", 1)[1].strip())
            continue
        if s.startswith("## "):
            heading = s[3:].strip().lower()
            if "skill" in heading:
                current = "skills"
            elif "experience" in heading or "employment" in heading or "work history" in heading:
                current = "experience"
            elif "education" in heading or "academic" in heading:
                current = "education"
            elif "achievement" in heading or "award" in heading or "certification" in heading or "honor" in heading:
                current = "achievements"
            elif "project" in heading:
                current = "projects"
            else:
                current = "other"
            continue
        bare_key = re.sub(r"[:\-\s]+", " ", s).strip().lower()
        if len(s) <= 35 and (s.isupper() or s.istitle()) and bare_key in _bare_heading_map:
            current = _bare_heading_map[bare_key]
            continue
        buckets[current].append(s)

    return {k: "\n".join(v).strip() for k, v in buckets.items()}


def _parse_month_token(tok: Optional[str], default: int) -> int:
    if not tok:
        return default
    t = tok.strip().lower().rstrip(".")
    if t.isdigit():
        num = int(t)
        return num if 1 <= num <= 12 else default
    return _MONTH_MAP.get(t, default)


def _merge_month_intervals(intervals: List[Tuple[int, int]]) -> int:
    if not intervals:
        return 0
    ordered = sorted(intervals)
    merged: List[Tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return sum(max(0, end - start) for start, end in merged)


def estimate_resume_experience_years(
    resume_text: str,
    reference_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Deterministically estimate years of work experience strictly from the EXPERIENCE section."""
    ref = reference_date or datetime.date.today()
    ref_month_idx = ref.year * 12 + ref.month

    sections = _parse_resume_sections(resume_text)
    exp_text = sections.get("experience", "")
    full_time_intervals: List[Tuple[int, int]] = []
    internship_intervals: List[Tuple[int, int]] = []
    roles_parsed: List[Dict[str, Any]] = []

    current_header = ""
    for raw_line in exp_text.splitlines():
        s = raw_line.strip()
        if not s:
            continue
        is_header = s.startswith("### ")
        if is_header:
            current_header = s[4:].strip()

        # Only parse date ranges from role header lines (or lines right after a header if date wasn't inline).
        is_bullet = s.startswith("- ")
        if is_bullet:
            continue

        for m in _DATE_RANGE_RE.finditer(s):
            s_yr = int(m.group("s_yr"))
            has_explicit_start_mon = bool(m.group("s_mon"))
            s_mon = _parse_month_token(m.group("s_mon"), default=1)
            start_idx = s_yr * 12 + s_mon
            if m.group("present"):
                has_explicit_end_mon = True
                end_idx = ref_month_idx
            else:
                e_yr = int(m.group("e_yr"))
                has_explicit_end_mon = bool(m.group("e_mon"))
                default_end_mon = 1 if not has_explicit_start_mon and not has_explicit_end_mon else 12
                e_mon = _parse_month_token(m.group("e_mon"), default=default_end_mon)
                end_idx = min(e_yr * 12 + e_mon, ref_month_idx)

            if end_idx < start_idx or (end_idx - start_idx) > 360:
                continue

            # Month-level ranges (e.g. Jan 2024 - Jun 2024 = 6 inclusive calendar months);
            # year-only ranges (e.g. 2022 - 2024) stay exact multiple of 12.
            inclusive_end = (
                end_idx + 1
                if (has_explicit_start_mon or has_explicit_end_mon or bool(m.group("present")))
                else end_idx
            )

            role_context = f"{current_header} {s}".lower()
            is_intern = bool(re.search(r"\b(?:intern|internship|trainee|co-?op)\b", role_context))
            interval = (start_idx, inclusive_end)
            if is_intern:
                internship_intervals.append(interval)
            else:
                full_time_intervals.append(interval)

            roles_parsed.append(
                {
                    "role": current_header[:80] if current_header else s[:80],
                    "range": m.group(0).strip(),
                    "months": max(0, inclusive_end - start_idx),
                    "is_internship": is_intern,
                }
            )

    ft_months = _merge_month_intervals(full_time_intervals)
    intern_months = _merge_month_intervals(internship_intervals)
    all_months = _merge_month_intervals(full_time_intervals + internship_intervals)

    ft_years = round(ft_months / 12.0, 2)
    intern_years = round(intern_months / 12.0, 2)
    total_years = round(all_months / 12.0, 2)
    # Count internships at 0.5x toward practical professional experience
    effective_years = round(ft_years + 0.5 * intern_years, 2)

    return {
        "full_time_years": ft_years,
        "internship_years": intern_years,
        "total_years": total_years,
        "effective_years": effective_years,
        "roles_parsed": roles_parsed,
    }


def get_resume_file_path(profile_name: str) -> str:
    resume_files = get_verified_resume_files()
    if profile_name not in resume_files:
        raise ValueError(
            f"Unsupported resume profile '{profile_name}'. Expected one of: {', '.join(resume_files.keys())}."
        )
    filename, _ = resume_files[profile_name]
    path = os.path.join(PROFILE_DIR, filename)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Resume template for profile '{profile_name}' not found at: {path}")
    return path


def list_available_resumes() -> Dict[str, str]:
    resume_files = get_verified_resume_files()
    available: Dict[str, str] = {}
    for name, (filename, _) in resume_files.items():
        path = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(path):
            available[name] = path
    return available


def load_resume_latex(profile_name: str) -> str:
    path = get_resume_file_path(profile_name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_description_dict(raw_description: Any) -> Tuple[Optional[Dict[str, Any]], str]:
    if isinstance(raw_description, dict):
        return raw_description, json.dumps(raw_description, ensure_ascii=False)
    text = str(raw_description or "").strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed, text
        except json.JSONDecodeError:
            pass
    return None, text


def fetch_job_information(
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
) -> Dict[str, Any]:
    parsed_desc, raw_desc_text = _parse_description_dict(job.get("description"))
    sd = dict(structured_data or parsed_desc or {})

    req_core = list(sd.get("required_core_skills") or sd.get("core_skills") or [])
    pref_skills = list(sd.get("preferred_skills") or [])
    sec_skills = list(sd.get("secondary_skills") or [])
    responsibilities = list(sd.get("responsibilities") or [])
    extra = list(sd.get("extra") or [])

    desc_parts: List[str] = []
    if cleaned_text and cleaned_text.strip():
        desc_parts.append(cleaned_text.strip())
    elif raw_desc_text and parsed_desc is None:
        desc_parts.append(_deterministic_clean_jd(raw_desc_text))
    elif parsed_desc is not None:
        # Reconstruct structured JD context when raw prose has already been replaced by structured JSON
        synth_lines: List[str] = []
        if sd.get("role"):
            synth_lines.append(f"Role: {sd['role']}")
        if sd.get("domain") and str(sd["domain"]).lower() != "not provided":
            synth_lines.append(f"Domain: {sd['domain']}")
        if sd.get("experience") and str(sd["experience"]).lower() != "not provided":
            synth_lines.append(f"Experience: {sd['experience']}")
        if sd.get("education") and str(sd["education"]).lower() != "not provided":
            synth_lines.append(f"Education: {sd['education']}")
        if req_core:
            synth_lines.append("Required Skills: " + ", ".join(str(x) for x in req_core))
        if pref_skills:
            synth_lines.append("Preferred Skills: " + ", ".join(str(x) for x in pref_skills))
        if sec_skills:
            synth_lines.append("Secondary Skills: " + ", ".join(str(x) for x in sec_skills))
        if synth_lines:
            desc_parts.append("\n".join(synth_lines))
    if responsibilities:
        resp_block = "Responsibilities:\n" + "\n".join(f"- {r}" for r in responsibilities)
        if not desc_parts or resp_block[:40].lower() not in desc_parts[0].lower():
            desc_parts.append(resp_block)
    if extra:
        desc_parts.append("Additional Notes:\n" + "\n".join(f"- {x}" for x in extra))

    role = str(job.get("role") or sd.get("role") or "").strip() or "Software Engineer"
    company = str(job.get("company") or "").strip() or "Company"
    added_date = job.get("added_date")
    added_date_str = added_date.isoformat() if hasattr(added_date, "isoformat") else str(added_date or "")

    return {
        "id": str(job.get("id") or ""),
        "role": role,
        "company": company,
        "source": str(job.get("source") or ""),
        "source_job_id": str(job.get("source_job_id") or ""),
        "external_job_id": str(job.get("external_job_id") or ""),
        "apply_link": str(job.get("apply_link") or ""),
        "portal_link": str(job.get("portal_link") or ""),
        "added_date": added_date_str,
        "fit_resume": str(job.get("fit_resume") or ""),
        "domain": str(sd.get("domain") or "Not provided"),
        "experience": str(sd.get("experience") or "Not provided"),
        "required_min_exp_years": sd.get("required_min_exp_years"),
        "required_max_exp_years": sd.get("required_max_exp_years"),
        "education": str(sd.get("education") or "Not provided"),
        "salary": str(sd.get("salary") or "Not provided"),
        "location": str(sd.get("location") or "Not provided"),
        "employment_type": str(sd.get("employment_type") or "Not provided"),
        "match_tier": str(sd.get("match_tier") or ""),
        "eligibility_reason": str(sd.get("eligibility_reason") or ""),
        "secondary_resume": str(sd.get("secondary_resume") or ""),
        "required_core_skills": req_core,
        "preferred_skills": pref_skills,
        "secondary_skills": sec_skills,
        "responsibilities": responsibilities,
        "extra": extra,
        "cleaned_description": cleaned_text.strip() if cleaned_text else "",
        "raw_description": "" if parsed_desc is not None else raw_desc_text,
        "description_text": "\n\n".join(desc_parts).strip(),
        "structured_data": sd,
    }


def _derive_default_matched_role(profile_name: str, job_info: Dict[str, Any]) -> str:
    raw_role = str(job_info.get("role") or "").strip()
    role_lower = raw_role.lower()
    if raw_role and role_lower not in ("software engineer", "software developer", "sde", "engineer", "developer"):
        return raw_role[:80]
    track_label = {
        "AI": "AI Engineer",
        "MERN": "MERN / Full-Stack Engineer",
        "Java": "Java Backend Developer",
    }.get(profile_name, profile_name)
    if raw_role:
        return f"{raw_role} ({track_label})"[:80]
    return track_label


_ALL_STRICT_SYNONYM_TERMS: Set[str] = {
    term
    for canon, syns in _STRICT_SYNONYMS.items()
    for term in (canon, *syns)
}

_SKILL_DESCRIPTOR_SUFFIX_RE = re.compile(
    r"\s+\b(?:design|development|engineering|integration|integrations|systems?|system|"
    r"workflows?|pipelines?|architectures?|architecture|frameworks?|platforms?|services?|tools?|technologies|"
    r"fundamentals?|concepts?|basics?|principles?|practices?|skills?|capabilities|knowledge|"
    r"methodology|methodologies|techniques?|patterns?|ecosystems?|stack)\b$",
    re.IGNORECASE,
)


def _strip_known_skill_descriptor(term: str) -> str:
    """Strip trailing generic nouns ONLY if the remaining base is an exact known strict-synonym term."""
    cur = re.sub(r"\s+", " ", (term or "").strip().lower())
    for _ in range(2):
        stripped = _SKILL_DESCRIPTOR_SUFFIX_RE.sub("", cur).strip()
        if not stripped or stripped == cur:
            break
        if stripped in _ALL_STRICT_SYNONYM_TERMS:
            return stripped
        cur = stripped
    return ""


def _strict_candidates_for_term(term: str) -> Set[str]:
    clean = re.sub(r"\s+", " ", (term or "").strip().lower())
    if not clean:
        return set()
    cands: Set[str] = {clean}
    for canon, syns in _STRICT_SYNONYMS.items():
        if clean == canon or clean in syns:
            cands.add(canon)
            cands.update(syns)
    return cands


def _adjacent_candidates_for_term(term: str) -> Set[str]:
    strict_cands = _strict_candidates_for_term(term)
    adj: Set[str] = set()
    for group in _ADJACENT_TECH_GROUPS:
        group_set = set(group)
        if strict_cands & group_set:
            adj.update(group_set - strict_cands)
    return adj


def _contains_token_case_sensitive(haystack: str, token: str) -> bool:
    if not haystack or not token:
        return False
    pattern = r"(?<![A-Za-z0-9+#.])" + re.escape(token) + r"(?![A-Za-z0-9+#]|\.[A-Za-z0-9])"
    return bool(re.search(pattern, haystack))


_VERSION_PLUS_RE = re.compile(
    r"^([a-z][a-z0-9+#.-]*)\s+(\d+)(?:\.(\d+))?\+$",
    re.IGNORECASE,
)

_LEADING_QUALIFIER_RE = re.compile(
    r"^(?:hands[\s-]*on\s+experience\s+(?:with|in)|experience\s+(?:with|in)|"
    r"working\s+knowledge\s+of|strong\s+background\s+in|knowledge\s+of|"
    r"proficiency\s+(?:in|with)|proficient\s+(?:in|with)|familiarity\s+with|"
    r"expertise\s+in|understanding\s+of|strong|solid|deep|good)\s+",
    re.IGNORECASE,
)

_PROTECTED_AND_PHRASES: Tuple[str, ...] = (
    "data structures and algorithms",
    "data structures & algorithms",
    "retrieval augmented generation",
    "retrieval-augmented generation",
    "continuous integration and deployment",
    "natural language processing",
    "role based access control",
    "object oriented programming",
)


def _check_version_requirement(
    text_lower: str,
    term: str,
    text_raw: str = "",
) -> Optional[str]:
    """Evaluate versioned requirement like 'Python 3.10+', 'Node 18+', 'Java 17+'.

    Returns:
      - 'EXACT' if resume shows an equal/newer explicit version, OR names the runtime with no conflicting lower version.
      - 'LOWER' if resume ONLY explicitly specifies a strictly lower version (e.g. 'Java 8' vs 'Java 17+').
      - None if `term` is not a versioned `X N+` pattern or base technology is absent.
    """
    m = _VERSION_PLUS_RE.match((term or "").strip().lower())
    if not m:
        return None
    base = m.group(1)
    req_major = int(m.group(2))
    req_minor = int(m.group(3) or 0)

    raw_base_cands = _strict_candidates_for_term(base)
    base_cands = {
        bc for bc in raw_base_cands
        if bc == base
        or base in bc
        or bc in {"node", "node.js", "nodejs", "python", "python3", "java", "core java", "react", "react.js", "reactjs", "go", "golang"}
    } or {base}

    found_versions: List[Tuple[int, int]] = []
    for bc in base_cands:
        for vm in re.finditer(
            r"(?<![a-z0-9+#.])" + re.escape(bc) + r"\s*\(?(\d+(?:\.\d+)?)(?:\s*/\s*(\d+(?:\.\d+)?))*\)?",
            text_lower,
        ):
            for num_str in re.findall(r"\d+(?:\.\d+)?", vm.group(0)[len(bc):]):
                parts = num_str.split(".")
                maj = int(parts[0])
                min_v = int(parts[1]) if len(parts) > 1 else 0
                found_versions.append((maj, min_v))

    if found_versions:
        if any(ver >= (req_major, req_minor) for ver in found_versions):
            return "EXACT"
        return "LOWER"

    # Resume names the base language/runtime cleanly without an explicit conflicting lower version
    # (e.g. "Python (AsyncIO)" for "Python 3.10+", or "Node.js" for "Node 18+").
    for bc in base_cands:
        if _contains_token(text_lower, bc):
            return "EXACT"
    return None


def _term_present_in(text_lower: str, term: str, text_raw: str = "") -> bool:
    if not text_lower or not term:
        return False
    ver_status = _check_version_requirement(text_lower, term, text_raw=text_raw)
    if ver_status == "EXACT":
        return True
    if ver_status == "LOWER":
        return False
    norm_t = re.sub(r"\s*/\s*", "/", re.sub(r"\s+", " ", (term or "").strip().lower()))
    if norm_t in _PAIR_SPLIT_COMPOUNDS:
        a, b = _PAIR_SPLIT_COMPOUNDS[norm_t]
        return _term_present_in(text_lower, a, text_raw) and _term_present_in(text_lower, b, text_raw)
    if norm_t == "ai/ml":
        has_explicit = bool(re.search(r"(?<![a-z0-9+#.])ai\s*/\s*ml(?![a-z0-9+#.])", text_lower))
        has_ml = any(_term_present_in(text_lower, ml_t, text_raw) for ml_t in ("machine learning", "deep learning", "pytorch", "tensorflow", "scikit-learn"))
        has_ai = any(_term_present_in(text_lower, ai_t, text_raw) for ai_t in ("genai", "llm", "agentic ai", "rag", "nlp"))
        return bool(has_explicit or (has_ml and (has_ai or _contains_token(text_lower, "ai"))))
    if norm_t in _UMBRELLA_EVIDENCE_MAP:
        if any(_contains_token(text_lower, cand) for cand in _UMBRELLA_EVIDENCE_MAP[norm_t]):
            return True
    if norm_t in ("full-stack development", "full stack development", "fullstack development", "full-stack", "full stack"):
        has_fe = any(_contains_token(text_lower, cand) for cand in _UMBRELLA_EVIDENCE_MAP["frontend development"])
        has_be = any(_contains_token(text_lower, cand) for cand in _UMBRELLA_EVIDENCE_MAP["backend development"])
        if has_fe and has_be:
            return True

    for cand in _strict_candidates_for_term(term):
        if cand == "go":
            # Avoid matching English prose ("go live", "go-to-market", "go through")
            if text_raw:
                if re.search(r"(?<![A-Za-z0-9+#.-])(?:Go|GO)(?![A-Za-z0-9+#-]|\.[A-Za-z0-9])(?!\s+(?:live|to|through|ahead|back)\b)", text_raw):
                    return True
            else:
                if re.search(r"(?<![a-z0-9+#.-])golang(?![a-z0-9+#.-])", text_lower):
                    return True
            continue
        if cand == "react" and text_raw:
            # Avoid matching agentic reasoning pattern "ReAct" as React.js
            scrubbed = re.sub(r"\bReAct\b", " ", text_raw)
            if _contains_token(scrubbed.lower(), cand):
                return True
            continue
        if cand in ("c", "r") and text_raw:
            if _contains_token_case_sensitive(text_raw, cand.upper()):
                return True
            continue
        if _contains_token(text_lower, cand):
            return True
    return False


def _find_adjacent_hits(text_lower: str, term: str, text_raw: str = "") -> List[str]:
    if not text_lower or not term:
        return []
    hits = [cand for cand in sorted(_adjacent_candidates_for_term(term)) if _term_present_in(text_lower, cand, text_raw)]
    return hits[:4]


def _strip_leading_qualifiers(clause: str) -> str:
    cur = re.sub(r"\s+", " ", (clause or "").strip().lower())
    for _ in range(3):
        nxt = _LEADING_QUALIFIER_RE.sub("", cur).strip(" ,:-")
        if nxt == cur or not nxt:
            break
        cur = nxt
    return cur


def _split_top_level_and_clauses(clause: str) -> List[str]:
    """Split conjunctive outer clauses on top-level ',', '&', or 'and' outside parentheses."""
    text = (clause or "").strip()
    if not text or "(" in text and text.count("(") != text.count(")"):
        return [text] if text else []

    protected = text
    placeholders: Dict[str, str] = {}
    for idx, phrase in enumerate(_PROTECTED_AND_PHRASES):
        if phrase in protected:
            tok = f"__andphrase_{idx}__"
            placeholders[tok] = phrase
            protected = protected.replace(phrase, tok)

    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    i = 0
    n = len(protected)
    while i < n:
        ch = protected[i]
        if ch == "(":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
            continue
        if depth == 0:
            m_sep = re.match(r"^(?:\s*,\s+|\s*&\s*|\s+\band\b\s+)", protected[i:], flags=re.IGNORECASE)
            if m_sep and buf and "".join(buf).strip():
                parts.append("".join(buf).strip())
                buf = []
                i += m_sep.end()
                continue
        buf.append(ch)
        i += 1
    if buf and "".join(buf).strip():
        parts.append("".join(buf).strip())

    restored: List[str] = []
    for p in parts:
        rp = p
        for tok, orig in placeholders.items():
            rp = rp.replace(tok, orig)
        rp = _strip_leading_qualifiers(rp)
        if rp:
            restored.append(rp)

    # Filter pure soft-skill fragments when concrete technical parts exist alongside them
    concrete_parts = [
        p for p in restored
        if not (_SOFT_PHRASE_RE.search(p) and not _is_concrete_tech_requirement(p))
    ]
    return concrete_parts or restored


def _are_paren_items_same_family(items: List[str]) -> bool:
    if len(items) < 2:
        return False
    item_sets = [_strict_candidates_for_term(it) for it in items]
    for group in _ADJACENT_TECH_GROUPS:
        gset = set(group)
        if all(bool(iset & gset) for iset in item_sets):
            return True
    return False


_STATUS_CREDIT: Dict[str, float] = {
    "MISSING": 0.0,
    "ADJACENT": 0.35,
    "PARTIAL": 0.55,
    "EXACT_SKILLS": 0.80,
    "EXACT_EXP": 1.0,
}


def _score_single_clause(
    clause: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
    _allow_compound_split: bool = True,
) -> Tuple[str, List[str], float]:
    """Classify one non-OR skill clause and compute granular evidence credit in [0.0, 1.0]."""
    raw = re.sub(r"\s+", " ", (clause or "").strip().lower())
    if not raw:
        return "MISSING", [], 0.0

    # Check paired slash compounds ("html/css", "ai/ml") before decomposition
    if raw in _PAIR_SPLIT_COMPOUNDS:
        t1, t2 = _PAIR_SPLIT_COMPOUNDS[raw]
        e1 = _term_present_in(exp_proj_lower, t1, exp_proj_raw)
        e2 = _term_present_in(exp_proj_lower, t2, exp_proj_raw)
        s1 = e1 or _term_present_in(skills_lower, t1, skills_raw) or _term_present_in(full_lower, t1, full_raw)
        s2 = e2 or _term_present_in(skills_lower, t2, skills_raw) or _term_present_in(full_lower, t2, full_raw)
        if e1 and e2:
            return "EXACT_EXP", [], 1.0
        if s1 and s2:
            return "EXACT_SKILLS", [], (0.80 if (e1 or e2) else 0.60)
        if s1 or s2:
            return "PARTIAL", [], (0.50 if (e1 or e2) else 0.35)
        return "MISSING", [], 0.0

    if raw == "ai/ml":
        if _term_present_in(exp_proj_lower, "ai/ml", exp_proj_raw):
            return "EXACT_EXP", [], 1.0
        if _term_present_in(full_lower, "ai/ml", full_raw):
            return "EXACT_SKILLS", [], 0.60
        has_any_ai = any(_term_present_in(full_lower, t, full_raw) for t in ("genai", "llm", "agentic ai", "rag", "nlp", "machine learning", "pytorch", "tensorflow"))
        if has_any_ai:
            return "PARTIAL", [], 0.50
        return "MISSING", [], 0.0

    # Handle explicit version-lower conflicts like "Java 17+" vs "Java 8" -> PARTIAL
    ver_exp = _check_version_requirement(exp_proj_lower, raw, text_raw=exp_proj_raw)
    ver_full = _check_version_requirement(full_lower, raw, text_raw=full_raw)
    if ver_exp == "EXACT":
        return "EXACT_EXP", [], 1.0
    if ver_full == "EXACT":
        return "EXACT_SKILLS", [], 0.60
    if ver_full == "LOWER":
        return "PARTIAL", [], 0.45

    # Split top-level conjunctive clauses (e.g. "RESTful APIs and microservices",
    # "Knowledge of distributed systems & Kafka", "OCI, AWS, Azure, Google Cloud")
    if _allow_compound_split:
        stripped_raw = _strip_leading_qualifiers(raw)
        sub_clauses = _split_top_level_and_clauses(stripped_raw)
        if len(sub_clauses) > 1 or (len(sub_clauses) == 1 and sub_clauses[0] != raw and stripped_raw != raw):
            sub_results = [
                _score_single_clause(
                    sc,
                    full_lower,
                    exp_proj_lower,
                    skills_lower,
                    full_raw=full_raw,
                    exp_proj_raw=exp_proj_raw,
                    skills_raw=skills_raw,
                    _allow_compound_split=False,
                )
                for sc in sub_clauses
            ]
            statuses = [st for st, _, _ in sub_results]
            sub_credits = [cr for _, _, cr in sub_results]
            avg_credit = sum(sub_credits) / len(sub_credits) if sub_credits else 0.0
            sub_adj = sorted({a for _, adjs, _ in sub_results for a in adjs})[:4]

            # Top-level comma lists of same-family technologies (e.g. "OCI, AWS, Azure, GCP") are disjunctive
            if len(sub_clauses) > 1 and _are_paren_items_same_family(sub_clauses):
                if "EXACT_EXP" in statuses:
                    return "EXACT_EXP", [], 1.0
                if "EXACT_SKILLS" in statuses:
                    return "EXACT_SKILLS", [], 0.60
                if "PARTIAL" in statuses:
                    return "PARTIAL", sub_adj, round(max(sub_credits), 3)
                if "ADJACENT" in statuses:
                    return "ADJACENT", sub_adj, 0.30
                return "MISSING", [], 0.0

            if all(st == "EXACT_EXP" for st in statuses):
                return "EXACT_EXP", [], 1.0
            if all(st in ("EXACT_EXP", "EXACT_SKILLS") for st in statuses):
                st_out = "EXACT_SKILLS" if "EXACT_SKILLS" in statuses else "EXACT_EXP"
                return st_out, [], round(min(0.95, max(_STATUS_CREDIT[st_out], avg_credit)), 3)
            if any(st in ("EXACT_EXP", "EXACT_SKILLS", "PARTIAL", "ADJACENT") for st in statuses):
                if all(st == "ADJACENT" for st in statuses):
                    return "ADJACENT", sub_adj, 0.30
                return "PARTIAL", sub_adj, round(min(0.92, max(0.35, avg_credit)), 3)
            return "MISSING", [], 0.0
        raw = stripped_raw or raw

    outer = re.sub(r"\([^)]*\)", "", raw).strip()
    outer = _strip_leading_qualifiers(outer)
    outer = re.sub(r"\s+", " ", outer)
    parens = re.findall(r"\(([^)]+)\)", raw)

    # Evaluate outer label first.
    outer_exp = bool(outer) and _term_present_in(exp_proj_lower, outer, exp_proj_raw)
    outer_sk = bool(outer) and (
        _term_present_in(skills_lower, outer, skills_raw)
        or _term_present_in(full_lower, outer, full_raw)
    )
    outer_status = "EXACT_EXP" if outer_exp else ("EXACT_SKILLS" if outer_sk else "MISSING")

    if outer_status == "MISSING" and outer:
        stripped_outer = _strip_known_skill_descriptor(outer)
        if stripped_outer:
            if _term_present_in(exp_proj_lower, stripped_outer, exp_proj_raw):
                outer_status = "EXACT_EXP"
            elif _term_present_in(skills_lower, stripped_outer, skills_raw) or _term_present_in(
                full_lower, stripped_outer, full_raw
            ):
                outer_status = "EXACT_SKILLS"

    if not parens:
        if outer_status != "MISSING":
            return outer_status, [], _STATUS_CREDIT[outer_status]
        adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
        return ("ADJACENT", adj, 0.30) if adj else ("MISSING", [], 0.0)

    # Evaluate parenthetical items:
    # - Disjunctive examples ("e.g. Qdrant, FAISS, Pinecone" / "A or B" / "A / B" / same-family tools) -> 1 match suffices
    # - Conjunctive sets ("AWS, Kubernetes, Terraform") -> granular partial credit
    paren_statuses: List[str] = []
    paren_credits: List[float] = []
    paren_adj: List[str] = []
    exact_matched_cands: Set[str] = set()
    any_disjunctive = False

    for p_text in parens:
        p_low = p_text.strip().lower()
        cleaned_p = re.sub(r"^(?:e\.g\.?|such\s+as|like|incl\.?|including)\s*:?\s*", "", p_low).strip()
        items = [it.strip() for it in re.split(r"[,;/]|\bor\b", cleaned_p) if len(it.strip()) >= 2]
        if not items:
            continue

        is_disj = bool(
            re.search(r"\b(?:e\.g\.?|such\s+as|like|or)\b|/", p_low)
        ) or _are_paren_items_same_family(items)
        if is_disj:
            any_disjunctive = True

        item_hits_exp = 0
        item_hits_sk = 0
        item_adj_cnt = 0
        for it in items:
            if _term_present_in(exp_proj_lower, it, exp_proj_raw):
                item_hits_exp += 1
                exact_matched_cands.update(_strict_candidates_for_term(it))
            elif _term_present_in(skills_lower, it, skills_raw) or _term_present_in(full_lower, it, full_raw):
                item_hits_sk += 1
                exact_matched_cands.update(_strict_candidates_for_term(it))
            else:
                ah = _find_adjacent_hits(full_lower, it, full_raw)
                if ah:
                    item_adj_cnt += 1
                    paren_adj.extend(ah)

        total_exact = item_hits_exp + item_hits_sk
        if is_disj:
            if item_hits_exp > 0:
                paren_statuses.append("EXACT_EXP")
                paren_credits.append(1.0)
            elif item_hits_sk > 0:
                paren_statuses.append("EXACT_SKILLS")
                paren_credits.append(0.60)
            elif item_adj_cnt > 0:
                paren_statuses.append("ADJACENT")
                paren_credits.append(0.30)
            else:
                paren_statuses.append("MISSING")
                paren_credits.append(0.0)
        else:
            raw_c = (item_hits_exp * 1.0 + item_hits_sk * 0.60 + item_adj_cnt * 0.30) / len(items)
            if total_exact == len(items):
                st_p = "EXACT_EXP" if item_hits_exp > 0 else "EXACT_SKILLS"
                paren_statuses.append(st_p)
                paren_credits.append(round(min(1.0, max(_STATUS_CREDIT[st_p], raw_c)), 3))
            elif total_exact > 0 or item_adj_cnt > 0:
                paren_statuses.append("PARTIAL")
                paren_credits.append(round(min(0.92, max(0.35, raw_c)), 3))
            else:
                paren_statuses.append("MISSING")
                paren_credits.append(0.0)

    if not paren_statuses:
        if outer_status != "MISSING":
            return outer_status, [], _STATUS_CREDIT[outer_status]
        adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
        return ("ADJACENT", adj, 0.30) if adj else ("MISSING", [], 0.0)

    paren_avg = sum(paren_credits) / len(paren_credits)
    outer_c = _STATUS_CREDIT.get(outer_status, 0.0)
    # Never report an item as merely adjacent if it was itself already exact-matched in the list
    dedup_adj = sorted(a for a in set(paren_adj) if a not in exact_matched_cands)[:4]
    if all(st == "EXACT_EXP" for st in paren_statuses):
        return "EXACT_EXP", [], 1.0
    if all(st in ("EXACT_EXP", "EXACT_SKILLS") for st in paren_statuses):
        st_out = "EXACT_EXP" if "EXACT_EXP" in paren_statuses else "EXACT_SKILLS"
        cr_out = 1.0 if st_out == "EXACT_EXP" and paren_avg >= 0.99 else round(min(0.95, max(_STATUS_CREDIT[st_out], paren_avg)), 3)
        return st_out, [], cr_out
    if any(st in ("EXACT_EXP", "EXACT_SKILLS", "PARTIAL") for st in paren_statuses):
        blended = max(paren_avg, 0.35 * outer_c + 0.65 * paren_avg) if outer_c > 0 else paren_avg
        return "PARTIAL", dedup_adj, round(min(0.92, max(0.35, blended)), 3)
    if any_disjunctive and outer_status != "MISSING":
        return "PARTIAL", dedup_adj, round(max(0.45, 0.60 * outer_c + 0.40 * paren_avg), 3)
    if outer_status != "MISSING":
        return "PARTIAL", dedup_adj, round(max(0.45, 0.60 * outer_c + 0.40 * paren_avg), 3)
    if dedup_adj:
        return "ADJACENT", dedup_adj, 0.30
    adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
    return ("ADJACENT", adj, 0.30) if adj else ("MISSING", [], 0.0)


def _classify_single_clause(
    clause: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
    _allow_compound_split: bool = True,
) -> Tuple[str, List[str]]:
    status, adj, _ = _score_single_clause(
        clause,
        full_lower,
        exp_proj_lower,
        skills_lower,
        full_raw=full_raw,
        exp_proj_raw=exp_proj_raw,
        skills_raw=skills_raw,
        _allow_compound_split=_allow_compound_split,
    )
    return status, adj


def _score_skill_expression(
    skill_expr: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
) -> Tuple[str, List[str], float]:
    expr_lower = re.sub(r"\s+", " ", str(skill_expr or "").strip().lower())
    if not expr_lower:
        return "MISSING", [], 0.0

    rank = {"MISSING": 0, "ADJACENT": 1, "PARTIAL": 2, "EXACT_SKILLS": 3, "EXACT_EXP": 4}
    best_status = "MISSING"
    best_adj: List[str] = []
    best_credit = 0.0

    for alt in _split_or_alternatives(expr_lower):
        status, adj, credit = _score_single_clause(
            alt,
            full_lower,
            exp_proj_lower,
            skills_lower,
            full_raw=full_raw,
            exp_proj_raw=exp_proj_raw,
            skills_raw=skills_raw,
        )
        if (rank[status], credit) > (rank[best_status], best_credit):
            best_status = status
            best_adj = adj
            best_credit = credit
        if best_status == "EXACT_EXP" and best_credit >= 1.0:
            break

    return best_status, best_adj, round(best_credit, 3)


def _classify_skill_expression(
    skill_expr: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
) -> Tuple[str, List[str]]:
    status, adj, _ = _score_skill_expression(
        skill_expr,
        full_lower,
        exp_proj_lower,
        skills_lower,
        full_raw=full_raw,
        exp_proj_raw=exp_proj_raw,
        skills_raw=skills_raw,
    )
    return status, adj


_NON_TECH_SOFT_ADMIN_RE = re.compile(
    r"\b(?:"
    r"attention\s+to\s+(?:detail|consistency|accuracy|quality)|"
    r"contract\s+management|vendor\s+management|stakeholder\s+management|"
    r"project\s+management|change\s+management|risk\s+management|account\s+management|"
    r"customer\s+focus|client\s+(?:focus|facing|relationship|service)|"
    r"operational\s+mindset|growth\s+mindset|business\s+acumen|"
    r"time\s+management|organizational\s+skills|multitasking|self[\s-]*(?:driven|starter|motivated)|"
    r"work\s+ethic|continuous\s+improvement|process\s+improvement|domain\s+expertise|"
    r"analytical\s+thinking|critical\s+thinking|decision\s+making|verbal\s+and\s+written|"
    r"internal\s+communications?|interpersonal|leadership\s+capabilities|legal\s+documentation|"
    r"working\s+under\s+pressure|microsoft\s+office|interest\s+in\s+[a-z\s]+(?:language|domain)"
    r")\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=4096)
def _is_concrete_tech_requirement_cached(s: str) -> bool:
    if not s:
        return False
    # Strip soft-skill phrases first so hybrid expressions like "Strong problem solving and React" stay True
    scrubbed = _SOFT_PHRASE_RE.sub(" ", s)
    low = re.sub(r"\s+", " ", scrubbed.lower()).strip(" ,&-")
    if not low:
        return False
    if any(_contains_token(low, tok) for tok in _ALL_KNOWN_TECH_TOKENS):
        return True
    if _SOFT_PHRASE_RE.search(s):
        return bool(re.search(r"[+#.]|\d|\b[A-Z]{2,}\b", scrubbed))
    if _NON_TECH_SOFT_ADMIN_RE.search(low) and not re.search(r"[+#.]|\d", scrubbed):
        return False
    if re.search(r"[+#.]|\d|\b[A-Z]{2,}\b", s):
        return True
    if len(low.split()) <= 4:
        return True
    return False


def _is_concrete_tech_requirement(expr: str) -> bool:
    """Return True if a skill expression names concrete technical skills/tools (not abstract soft fluff)."""
    return _is_concrete_tech_requirement_cached(str(expr or "").strip())


def _extract_meaningful_terms(text: str) -> List[str]:
    low = (text or "").lower()
    protected = low
    preserved: Set[str] = set()
    for comp in _ATOMIC_SLASH_COMPOUNDS:
        pat = r"(?<![a-z0-9+#.])" + re.escape(comp) + r"(?![a-z0-9+#.])"
        if re.search(pat, protected):
            preserved.add(comp)
            protected = re.sub(pat, " ", protected)

    pattern = r"(?<![a-z0-9+#.])(?:c\+\+|c#|\.net|[a-z][a-z0-9+#.-]{1,})(?![a-z0-9+#.])"
    terms = {
        tok.rstrip(".-")
        for tok in re.findall(pattern, protected)
        if tok.rstrip(".-") not in _STOPWORDS and len(tok.rstrip(".-")) >= 2 and not tok.rstrip(".-").isdigit()
    }
    terms.update(preserved)
    return sorted(terms)


def _get_verified_profile_corpus() -> Dict[str, Any]:
    """Build factual candidate skill/experience corpus from Dhiraj_Karangale_Profile.md + base resumes."""
    parsed = parse_candidate_profile()
    profile_md = str(parsed.get("profile_text") or "")
    exp_proj_parts: List[str] = []
    skills_parts: List[str] = []

    cur_sec = ""
    for line in profile_md.splitlines():
        ls = line.strip()
        if ls.startswith("## "):
            h = ls[3:].strip().lower()
            if "experience" in h or "project" in h or "achievement" in h:
                cur_sec = "exp_proj"
            elif "skill" in h:
                cur_sec = "skills"
            else:
                cur_sec = "other"
            continue
        if cur_sec == "exp_proj":
            exp_proj_parts.append(ls)
        elif cur_sec == "skills":
            skills_parts.append(ls)

    base_resumes_raw: List[str] = []
    for _track, (filename, _desc) in get_verified_resume_files().items():
        fp = os.path.join(PROFILE_DIR, filename)
        if os.path.exists(fp):
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    rt = extract_resume_text_for_matching(f.read())
                base_resumes_raw.append(rt)
                secs = _parse_resume_sections(rt)
                exp_proj_parts.append(f"{secs.get('experience', '')}\n{secs.get('projects', '')}\n{secs.get('achievements', '')}")
                skills_parts.append(secs.get("skills", ""))
            except OSError:
                continue

    exp_proj_raw = "\n".join(exp_proj_parts)
    skills_raw = "\n".join(skills_parts)
    full_raw = "\n".join([profile_md] + base_resumes_raw)
    return {
        "full_raw": full_raw,
        "full_lower": full_raw.lower(),
        "exp_proj_raw": exp_proj_raw,
        "exp_proj_lower": exp_proj_raw.lower(),
        "skills_raw": skills_raw,
        "skills_lower": skills_raw.lower(),
        "profile_md": profile_md,
    }


def _get_canonical_profile_experience_years(reference_date: datetime.date) -> Dict[str, Any]:
    """Compute consistent candidate YOE across AI/MERN/Java from Dhiraj_Karangale_Profile.md."""
    profile_md = str(parse_candidate_profile().get("profile_text") or "")
    lines: List[str] = []
    in_exp = False
    for raw in profile_md.splitlines():
        s = raw.strip()
        if s.startswith("## "):
            in_exp = "professional experience" in s.lower()
            continue
        if in_exp and (s.startswith("### ") or "duration:" in s.lower() or "employment:" in s.lower()):
            lines.append(s.replace("**", ""))
    # Format into header lines that estimate_resume_experience_years expects
    pseudo_lines: List[str] = ["## Work Experience"]
    cur_header = ""
    for item in lines:
        if item.startswith("### "):
            if cur_header:
                pseudo_lines.append(cur_header)
            cur_header = item
        elif "duration:" in item.lower():
            dur = re.sub(r"^duration:\s*", "", item, flags=re.IGNORECASE).strip()
            cur_header = f"{cur_header} | {dur}" if cur_header else dur
        elif "employment:" in item.lower() and "intern" in item.lower():
            cur_header = f"{cur_header} (Internship)"
    if cur_header:
        pseudo_lines.append(cur_header)
    return estimate_resume_experience_years("\n".join(pseudo_lines), reference_date=reference_date)


def _evaluate_experience_fit(resume_text: str, job_info: Dict[str, Any], reference_date: datetime.date) -> Dict[str, Any]:
    cand = estimate_resume_experience_years(resume_text, reference_date=reference_date)
    # Keep candidate YOE consistent across AI/MERN/Java when a 1-page resume omits the Saral internship.
    res_low_chk = (resume_text or "").lower()
    if "infosys" in res_low_chk and any(tok in res_low_chk for tok in ("dhiraj karangale", "sppu", "sinhgad", "dakarangale02@gmail.com")):
        canon = _get_canonical_profile_experience_years(reference_date)
        if canon["effective_years"] > cand["effective_years"]:
            cand = {
                **cand,
                "full_time_years": max(cand["full_time_years"], canon["full_time_years"]),
                "internship_years": max(cand["internship_years"], canon["internship_years"]),
                "total_years": max(cand["total_years"], canon["total_years"]),
                "effective_years": canon["effective_years"],
            }
    sections = _parse_resume_sections(resume_text)
    exp_text_lower = sections.get("experience", "").lower()
    exp_text_raw = sections.get("experience", "")

    sd_for_exp = {
        "experience": job_info.get("experience"),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
    }
    raw_jd = str(job_info.get("description_text") or job_info.get("cleaned_description") or "")
    req_min, req_max, exp_source = _extract_exp_years_range(sd_for_exp, raw_text=raw_jd)

    # Supplementary fallback for unstructured JDs like "3-5 years of backend development" or "7+ years of iOS"
    if req_min is None and raw_jd:
        range_supp = re.compile(
            r"\b(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:[a-z0-9+#./-]+\s+){0,3}"
            r"(?:experience|development|engineering)\b",
            re.IGNORECASE,
        )
        single_supp = re.compile(
            r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:[a-z0-9+#./-]+\s+){0,3}"
            r"(?:experience|development|engineering)\b",
            re.IGNORECASE,
        )
        for sent in re.split(r"[\n.;!?]+", raw_jd[:8000]):
            sc = sent.strip()
            if not sc or re.search(r"\b(?:preferred|desired|bonus|plus|nice[\s-]*to[\s-]*have|founded|established|in\s+business)\b", sc, re.IGNORECASE):
                continue
            rm = range_supp.search(sc)
            if rm:
                lo_v, hi_v = float(rm.group(1)), float(rm.group(2))
                if 0.0 <= lo_v <= hi_v <= 25.0:
                    req_min, req_max = lo_v, hi_v
                    exp_source = rm.group(0).strip()
                    break
            sm = single_supp.search(sc)
            if sm:
                val = float(sm.group(1))
                if 0.0 < val <= 25.0:
                    req_min = val
                    exp_source = sm.group(0).strip()
                    break

    effective_years = cand["effective_years"]

    # Estimate relevant domain/stack YOE evidenced in WORK EXPERIENCE (and weighted PROJECTS)
    proj_text_raw = sections.get("projects", "")
    proj_text_lower = proj_text_raw.lower()
    concrete_req = [s for s in (job_info.get("required_core_skills") or []) if _is_concrete_tech_requirement(s)]
    if concrete_req and (exp_text_lower or proj_text_lower):
        exp_credits: List[float] = []
        combined_credits: List[float] = []
        for req in concrete_req:
            cr_exp = (
                _score_skill_expression(
                    req, exp_text_lower, exp_text_lower, "", exp_text_raw, exp_text_raw, ""
                )[2]
                if exp_text_lower
                else 0.0
            )
            cr_proj = (
                _score_skill_expression(
                    req, proj_text_lower, proj_text_lower, "", proj_text_raw, proj_text_raw, ""
                )[2]
                if proj_text_lower
                else 0.0
            )
            exp_credits.append(cr_exp)
            combined_credits.append(max(cr_exp, 0.85 * cr_proj))
        exp_stack_ratio = round(sum(exp_credits) / len(concrete_req), 3) if exp_text_lower else None
        comb_ratio = sum(combined_credits) / len(concrete_req)
        eff_stack_ratio = max(exp_stack_ratio or 0.0, 0.92 * comb_ratio)
        relevant_years = round(effective_years * min(1.0, max(0.40, eff_stack_ratio * 1.25)), 2)
    else:
        exp_stack_ratio = None
        relevant_years = effective_years

    overqualified = False
    if req_max is not None and effective_years > max(req_max * 1.5, req_max + 2.0):
        overqualified = True

    if req_min is not None and req_min > 0:
        ratio = round(min(2.0, effective_years / req_min), 3)
        relevant_ratio = round(min(2.0, relevant_years / req_min), 3)
        gap_years = round(max(0.0, req_min - effective_years), 2)
        meets = effective_years >= req_min
    elif req_min == 0:
        ratio = 1.0
        relevant_ratio = 1.0
        gap_years = 0.0
        meets = True
    else:
        ratio = None
        relevant_ratio = None
        gap_years = 0.0
        meets = None

    return {
        "candidate_full_time_years": cand["full_time_years"],
        "candidate_internship_years": cand["internship_years"],
        "candidate_total_years": cand["total_years"],
        "candidate_effective_years": effective_years,
        "relevant_years_estimate": relevant_years,
        "work_exp_skill_ratio": exp_stack_ratio,
        "concrete_req_count": len(concrete_req),
        "required_min_years": req_min,
        "required_max_years": req_max,
        "experience_source": exp_source or job_info.get("experience") or "",
        "meets_experience": meets,
        "overqualified": overqualified,
        "exp_ratio": ratio,
        "relevant_exp_ratio": relevant_ratio,
        "exp_gap_years": gap_years,
        "roles_parsed": cand["roles_parsed"],
    }


def compute_deterministic_keyword_overlap(
    resume_text: str,
    job_info: Dict[str, Any],
    reference_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Compute strict, section-aware lexical requirement coverage and experience fit."""
    ref = reference_date or datetime.date.today()
    sections = _parse_resume_sections(resume_text)
    full_raw = resume_text or ""
    exp_proj_raw = f"{sections.get('experience', '')}\n{sections.get('projects', '')}\n{sections.get('achievements', '')}"
    skills_raw = sections.get("skills", "")
    full_lower = full_raw.lower()
    exp_proj_lower = exp_proj_raw.lower()
    skills_lower = skills_raw.lower()
    is_candidate_resume = "infosys" in full_lower or "dhiraj karangale" in full_lower or "sinhgad" in full_lower
    verified_corpus = _get_verified_profile_corpus() if is_candidate_resume else None

    def _partition(items: List[str]) -> Dict[str, Any]:
        in_exp: List[str] = []
        skills_only: List[str] = []
        partial: List[str] = []
        adjacent: List[Dict[str, Any]] = []
        missing: List[str] = []
        seen: Set[str] = set()
        total_credit = 0.0
        concrete_total = 0
        concrete_score = 0.0

        for raw in items:
            s = str(raw or "").strip()
            key = s.lower()
            if not s or key in seen:
                continue
            seen.add(key)
            status, adj_hits, credit = _score_skill_expression(
                s,
                full_lower,
                exp_proj_lower,
                skills_lower,
                full_raw=full_raw,
                exp_proj_raw=exp_proj_raw,
                skills_raw=skills_raw,
            )
            # Never award match credit for skills fabricated into a tailored resume that don't exist in the factual profile.
            if verified_corpus is not None and status != "MISSING":
                v_status, v_adj, v_credit = _score_skill_expression(
                    s,
                    verified_corpus["full_lower"],
                    verified_corpus["exp_proj_lower"],
                    verified_corpus["skills_lower"],
                    full_raw=verified_corpus["full_raw"],
                    exp_proj_raw=verified_corpus["exp_proj_raw"],
                    skills_raw=verified_corpus["skills_raw"],
                )
                if v_status == "MISSING":
                    status, adj_hits, credit = "MISSING", [], 0.0
                elif v_status == "ADJACENT":
                    status, adj_hits, credit = "ADJACENT", v_adj, min(credit, 0.30)
                elif v_status == "PARTIAL":
                    status, adj_hits, credit = "PARTIAL", v_adj or adj_hits, min(credit, v_credit)
                elif v_status == "EXACT_SKILLS" and status == "EXACT_EXP":
                    status, credit = "EXACT_SKILLS", min(credit, 0.80)
            total_credit += credit
            is_concrete = _is_concrete_tech_requirement(s)
            if is_concrete:
                concrete_total += 1
                concrete_score += credit
            if status == "EXACT_EXP":
                in_exp.append(s)
            elif status == "EXACT_SKILLS":
                skills_only.append(s)
            elif status == "PARTIAL":
                partial.append(s)
            elif status == "ADJACENT":
                adjacent.append({"required": s, "adjacent_found": adj_hits})
            else:
                missing.append(s)

        exact_all = in_exp + skills_only
        total = len(exact_all) + len(partial) + len(adjacent) + len(missing)
        ratio = (total_credit / total) if total > 0 else None
        concrete_ratio = (concrete_score / concrete_total) if concrete_total > 0 else None
        return {
            "in_exp": in_exp,
            "skills_only": skills_only,
            "exact": exact_all,
            "partial": partial,
            "adjacent": adjacent,
            "missing": missing,
            "ratio": ratio,
            "concrete_total": concrete_total,
            "concrete_ratio": concrete_ratio,
        }

    core = _partition(job_info.get("required_core_skills", []))
    pref = _partition(job_info.get("preferred_skills", []))
    sec = _partition(job_info.get("secondary_skills", []))

    # Evaluate responsibility/role terms (falling back to description_text if responsibilities list is empty).
    resp_list = [str(r) for r in job_info.get("responsibilities", []) if str(r).strip()]
    if resp_list:
        resp_text = " ".join([str(job_info.get("role") or "")] + resp_list)
    else:
        resp_text = " ".join([str(job_info.get("role") or ""), str(job_info.get("description_text") or "")[:3000]])

    resp_terms = [t for t in _extract_meaningful_terms(resp_text) if t not in _RESP_PROSE_FLUFF]
    resp_ratio = (
        sum(1 for t in resp_terms if _term_present_in(full_lower, t, full_raw)) / len(resp_terms)
        if resp_terms
        else 0.5
    )

    semantic = _compute_semantic_similarity(resp_text, full_raw, exp_proj_raw)
    domain_fit = _evaluate_domain_fit(
        str(job_info.get("description_text") or resp_text),
        full_raw,
        job_info,
    )
    education_fit = _evaluate_education_fit(full_raw, job_info)
    exp_fit = _evaluate_experience_fit(resume_text, job_info, reference_date=ref)

    weights: List[float] = []
    scores: List[float] = []
    if core["ratio"] is not None:
        weights.append(0.50)
        core_eff_ratio = core["concrete_ratio"] if (core["concrete_total"] >= 2 and core["concrete_ratio"] is not None) else core["ratio"]
        scores.append(core_eff_ratio)
    pref_eff_ratio = pref["concrete_ratio"] if (pref["concrete_total"] >= 1 and pref["concrete_ratio"] is not None) else pref["ratio"]
    if pref_eff_ratio is not None:
        weights.append(0.10)
        scores.append(pref_eff_ratio)
    if sec["ratio"] is not None:
        weights.append(0.05)
        scores.append(sec["ratio"])
    if exp_fit["exp_ratio"] is not None:
        weights.append(0.15)
        scores.append(min(1.0, exp_fit["exp_ratio"]))
    blended_resp = 0.60 * resp_ratio + 0.40 * semantic["similarity"]
    weights.append(0.12)
    scores.append(blended_resp)
    weights.append(0.08)
    scores.append(domain_fit["domain_fit_ratio"])

    weighted_ratio = sum(w * s for w, s in zip(weights, scores)) / sum(weights)

    desc_str = str(job_info.get("description_text") or "").strip()
    has_any_skills = bool(
        job_info.get("required_core_skills")
        or job_info.get("preferred_skills")
        or job_info.get("secondary_skills")
        or resp_list
    )
    is_incomplete_jd = (not has_any_skills and len(desc_str) < 80) or (
        core["ratio"] is None and pref["ratio"] is None and len(resp_terms) < 2 and len(desc_str) < 120
    )

    return {
        "reference_date": ref.isoformat(),
        "weighted_keyword_ratio": round(weighted_ratio, 3),
        "responsibility_term_ratio": round(resp_ratio, 3),
        "semantic_similarity": semantic["similarity"],
        "semantic_clusters_checked": semantic.get("required_clusters", 0),
        "is_incomplete_jd": is_incomplete_jd,
        "matched_concepts": semantic["matched_concepts"],
        "missing_concepts": semantic["missing_concepts"],
        "domain_fit": domain_fit,
        "education_fit": education_fit,
        "required_matched": core["exact"],
        "required_matched_in_experience": core["in_exp"],
        "required_matched_skills_only": core["skills_only"],
        "required_partial": core["partial"],
        "required_adjacent": core["adjacent"],
        "required_missing": core["missing"],
        "required_strict_ratio": round(core["ratio"], 3) if core["ratio"] is not None else None,
        "required_concrete_total": core["concrete_total"],
        "required_concrete_ratio": round(core["concrete_ratio"], 3) if core["concrete_ratio"] is not None else None,
        "preferred_matched": pref["exact"],
        "preferred_partial": pref["partial"],
        "preferred_adjacent": pref["adjacent"],
        "preferred_missing": pref["missing"],
        "preferred_strict_ratio": round(pref["ratio"], 3) if pref["ratio"] is not None else None,
        "preferred_concrete_total": pref["concrete_total"],
        "preferred_concrete_ratio": round(pref["concrete_ratio"], 3) if pref["concrete_ratio"] is not None else None,
        "secondary_matched": sec["exact"],
        "secondary_missing": sec["missing"],
        "experience_fit": exp_fit,
    }


def _clean_str_list(val: Any) -> List[str]:
    if not isinstance(val, list):
        return []
    seen: Set[str] = set()
    out: List[str] = []
    for item in val:
        s = str(item or "").strip()
        k = s.lower()
        if s and k not in seen:
            seen.add(k)
            out.append(s)
    return out


def _clamp_score(value: Any, default: float) -> float:
    try:
        num = float(str(value).replace("%", "").strip())
    except (ValueError, TypeError):
        return default
    if not math.isfinite(num):
        return default
    return max(0.0, min(100.0, round(num, 1)))


def _invoke_json_with_retry(
    prompt: str,
    max_attempts: int = 2,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            req_prompt = (
                prompt
                if attempt == 1
                else prompt + "\n\nCRITICAL: Your previous output had invalid JSON syntax. Return strictly valid JSON with properly escaped characters and commas."
            )
            # Keep temperature=0.0 across retries for repeatable evaluations.
            if llm_text_fn is not None:
                raw = llm_text_fn(req_prompt, 0.0)
            else:
                raw = get_llm_response(req_prompt, temperature=0.0, model_names=ELIGIBILITY_MODELS)
            parsed = extract_json(raw)
            if isinstance(parsed, dict) and parsed:
                return parsed
            last_err = ValueError("LLM returned empty JSON object.")
        except AllTokensExhaustedException:
            raise
        except Exception as err:
            last_err = err
            logger.warning("Matching JSON parse attempt %d/%d failed: %s", attempt, max_attempts, err)
    raise last_err or ValueError("Failed to get valid JSON from LLM.")


def _parse_requirement_assessment(raw_list: Any) -> Dict[str, Any]:
    exact: List[str] = []
    partial: List[str] = []
    missing: List[str] = []
    if not isinstance(raw_list, list):
        return {"exact": exact, "partial": partial, "missing": missing, "total": 0, "ratio": None}

    seen: Set[str] = set()
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        req = str(item.get("req") or "").strip()
        if not req or req.lower() in seen:
            continue
        seen.add(req.lower())
        status = str(item.get("status") or "").strip().upper()
        if status == "EXACT":
            exact.append(req)
        elif status == "PARTIAL":
            partial.append(req)
        else:
            missing.append(req)

    total = len(exact) + len(partial) + len(missing)
    ratio = (len(exact) * 1.0 + len(partial) * 0.45) / total if total > 0 else None
    return {"exact": exact, "partial": partial, "missing": missing, "total": total, "ratio": ratio}


def _downgrade_tier(current: str, max_allowed: str) -> str:
    if SHORTLISTING_RANK.get(current, 2) > SHORTLISTING_RANK.get(max_allowed, 4):
        return max_allowed
    return current


def _apply_experience_caps(
    dim_scores: Dict[str, float],
    exp_fit: Dict[str, Any],
    applied_caps: List[str],
) -> Tuple[Optional[float], str]:
    """Smoothly calibrate experience_years dimension and overall score cap around deterministic YOE ratio."""
    exp_ratio = exp_fit.get("exp_ratio")
    req_min = exp_fit.get("required_min_years")
    cand_eff = exp_fit.get("candidate_effective_years")
    rel_ratio = exp_fit.get("relevant_exp_ratio")
    work_ratio = exp_fit.get("work_exp_skill_ratio")
    concrete_req_count = exp_fit.get("concrete_req_count", 0)
    low_rel_trigger = (
        concrete_req_count >= 4
        and rel_ratio is not None
        and rel_ratio < 0.25
        and (work_ratio is None or work_ratio < 0.20)
    )

    def _clamp_exp_dim(lo: float, hi: float) -> None:
        cur = dim_scores.get("experience_years", (lo + hi) / 2.0)
        if cur > hi:
            dim_scores["experience_years"] = hi
        elif cur < lo:
            dim_scores["experience_years"] = lo

    if exp_ratio is None or not req_min:
        if low_rel_trigger:
            rel_cap = round(max(45.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 75.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y)")
        return None, "VERY_HIGH"

    if exp_ratio >= 0.92:
        if low_rel_trigger:
            rel_cap = round(max(48.0, float(rel_ratio) * 115.0), 1)
            if dim_scores.get("experience_years", 85.0) > rel_cap:
                dim_scores["experience_years"] = rel_cap
                applied_caps.append(f"low_relevant_exp({exp_fit.get('relevant_years_estimate')}y/{req_min}y)")
        return None, "VERY_HIGH"

    target_exp = round(min(96.0, max(10.0, exp_ratio * 96.0)), 1)
    _clamp_exp_dim(max(10.0, round(target_exp - 6.0, 1)), min(98.0, round(target_exp + 6.0, 1)))

    # Let the weighted 15% experience_years dimension carry most of the signal instead of
    # hard-flattening wildly different roles to the same 60.9%. Apply only gentle ceilings.
    if exp_ratio < 0.55:
        applied_caps.append(f"severe_exp_gap({cand_eff}y<{req_min}y)")
        return 82.0, "MEDIUM"
    if exp_ratio < 0.75:
        applied_caps.append(f"major_exp_gap({cand_eff}y<{req_min}y)")
        return 90.0, "HIGH"
    applied_caps.append(f"moderate_exp_gap({cand_eff}y<{req_min}y)")
    return 95.0, "HIGH"


def _compute_weighted_score(
    dim_scores: Dict[str, float],
    *,
    preferred_applicable: bool,
) -> float:
    active_weights = {
        k: v
        for k, v in DIMENSION_WEIGHTS.items()
        if k != "preferred_qualifications" or preferred_applicable
    }
    total_w = sum(active_weights.values())
    if total_w <= 0:
        return 0.0
    weighted = sum(dim_scores.get(k, 0.0) * w for k, w in active_weights.items()) / total_w
    return max(0.0, min(100.0, round(weighted, 1)))


def compute_selection_probability_breakdown(
    matching_score: float,
    exp_fit: Dict[str, Any],
    domain_fit: Dict[str, Any],
    education_fit: Dict[str, Any],
    missing_mandatory: List[str],
    critical_blockers: List[str],
    effective_mand_ratio: Optional[float],
    llm_selection_prob: Optional[float] = None,
    is_eligible: bool = True,
    job_info: Optional[Dict[str, Any]] = None,
    *,
    min_probability: float = 2.0,
    max_probability: float = 88.0,
    ineligible_cap: float = 30.0,
) -> Dict[str, Any]:
    """Compute realistic recruiter shortlisting probability with per-factor breakdown."""
    # Smooth, realistic base shortlisting curve (100% match -> 86%, 90% -> 74.6%, 70% -> 53.7%, 50% -> 35.3%, 20% -> 12.2%)
    base_from_match = matching_score * (0.55 + 0.31 * (matching_score / 100.0))
    if llm_selection_prob is not None:
        capped_llm = min(max_probability, max(min_probability, llm_selection_prob))
        sel = 0.78 * base_from_match + 0.22 * capped_llm
    else:
        sel = base_from_match

    factors: Dict[str, Any] = {
        "base_from_match": round(base_from_match, 2),
        "llm_blended": llm_selection_prob is not None,
    }

    # 1. Experience gap factor (applied ONCE)
    exp_ratio = exp_fit.get("exp_ratio")
    cand_eff = float(exp_fit.get("candidate_effective_years") or 0.0)
    req_max = exp_fit.get("required_max_years")
    exp_mult = 1.0
    if exp_ratio is not None and exp_ratio < 0.95:
        if exp_ratio < 0.55:
            exp_mult = max(0.28, 0.25 + 0.67 * exp_ratio)
        elif exp_ratio < 0.75:
            exp_mult = 0.62 + 1.00 * (exp_ratio - 0.55)
        else:
            exp_mult = 0.82 + 0.90 * (exp_ratio - 0.75)
        sel *= exp_mult

    if exp_fit.get("overqualified"):
        exp_mult *= 0.90
        sel *= 0.90
    factors["experience_multiplier"] = round(exp_mult, 3)

    # 2. Seniority title factor (e.g., Senior/Lead/Staff title vs ~2.7y candidate)
    role_title = str((job_info or {}).get("role") or "").lower()
    sen_mult = 1.0
    if role_title:
        if re.search(r"\b(?:principal|director|vp|vice\s+president|head\s+of|manager)\b", role_title) and cand_eff < 5.0:
            sen_mult = 0.60
        elif re.search(r"\b(?:staff|architect|tech(?:nical)?\s+lead|team\s+lead|engineering\s+lead)\b", role_title) and cand_eff < 4.5:
            sen_mult = 0.76
        elif re.search(r"\b(?:senior|sr\.?|sde[\s-]*3|sde[\s-]*iii)\b", role_title) and cand_eff < 3.5:
            if req_max is None or req_max > 3.0:
                sen_mult = 0.85
    sel *= sen_mult
    factors["seniority_multiplier"] = round(sen_mult, 3)

    # 3. Missing mandatory skills (applied ONCE)
    mand_penalty = min(24.0, len(missing_mandatory) * 5.0) if missing_mandatory else 0.0
    if mand_penalty:
        sel -= mand_penalty
    mand_ratio_mult = 1.0
    if effective_mand_ratio is not None and effective_mand_ratio < 0.60:
        mand_ratio_mult = 0.55 + 0.75 * effective_mand_ratio
        sel *= mand_ratio_mult
    factors["missing_mandatory_penalty"] = round(mand_penalty, 2)
    factors["mandatory_ratio_multiplier"] = round(mand_ratio_mult, 3)

    # 4. Skills-only vs production WORK EXPERIENCE bullet proof
    work_stack_ratio = exp_fit.get("work_exp_skill_ratio")
    concrete_req_count = exp_fit.get("concrete_req_count", 0)
    work_mult = 1.0
    if work_stack_ratio is not None and concrete_req_count >= 3:
        if work_stack_ratio < 0.30:
            work_mult = 0.82
        elif work_stack_ratio < 0.60:
            work_mult = 0.92 + 0.26 * (work_stack_ratio - 0.30)
    sel *= work_mult
    factors["work_exp_proof_multiplier"] = round(work_mult, 3)

    # 5. Education requirement (applied ONCE)
    edu_mult = 1.0 if education_fit.get("meets_education", True) else 0.58
    sel *= edu_mult
    factors["education_multiplier"] = edu_mult

    # 6. Specialized domain gap
    dom_mult = (
        0.82
        if (domain_fit.get("missing_domains") and domain_fit.get("domain_fit_ratio", 1.0) < 0.40)
        else 1.0
    )
    sel *= dom_mult
    factors["domain_multiplier"] = dom_mult

    # 7. Location & employment-type friction (when job metadata is provided)
    loc_mult = 1.0
    emp_mult = 1.0
    if job_info:
        loc_val = str(job_info.get("location") or "")
        extra_list = job_info.get("extra") if isinstance(job_info.get("extra"), list) else []
        if loc_val and loc_val.lower() not in ("not provided", "none", "n/a"):
            loc_eval = evaluate_location_fit(loc_val, category="MERN", extra=extra_list)
            if loc_eval.get("is_restricted_non_india"):
                loc_mult = 0.55
                sel *= loc_mult
        emp_text = f"{job_info.get('employment_type') or ''} {' '.join(str(x) for x in extra_list)}".lower()
        if re.search(r"\b(?:intern|internship|trainee)\b", emp_text):
            emp_mult = 0.50
            sel *= emp_mult
        elif re.search(r"\b(?:contract|freelance|freelancer|part[\s-]?time|temporary)\b", emp_text):
            emp_mult = 0.88
            sel *= emp_mult
    factors["location_multiplier"] = loc_mult
    factors["employment_type_multiplier"] = emp_mult

    # 8. Other critical blockers (deduplicate experience/education so they are NEVER double-counted)
    other_blockers = [
        b for b in (critical_blockers or [])
        if not re.search(r"\b(?:experience|yoe|degree|master'?s|phd|doctorate)\b", str(b).lower())
    ]
    blocker_mult = 1.0
    if len(other_blockers) >= 2:
        blocker_mult = 0.55
    elif len(other_blockers) == 1:
        blocker_mult = 0.78
    sel *= blocker_mult
    factors["blocker_multiplier"] = blocker_mult

    if not is_eligible:
        sel = min(sel * 0.55, ineligible_cap)
        factors["ineligible_capped"] = True
    else:
        factors["ineligible_capped"] = False

    # Keep selection probability realistically below match score when match >= 40%.
    if matching_score >= 40.0:
        sel = min(sel, round(matching_score - 3.5, 1))
    else:
        sel = min(sel, round(matching_score, 1))

    final_prob = max(min_probability, min(max_probability, round(sel, 1)))
    factors["final_selection_probability"] = final_prob
    return {
        "selection_probability": final_prob,
        "factors": factors,
    }


def _compute_selection_probability(
    matching_score: float,
    exp_fit: Dict[str, Any],
    domain_fit: Dict[str, Any],
    education_fit: Dict[str, Any],
    missing_mandatory: List[str],
    critical_blockers: List[str],
    effective_mand_ratio: Optional[float],
    llm_selection_prob: Optional[float] = None,
    is_eligible: bool = True,
    job_info: Optional[Dict[str, Any]] = None,
) -> float:
    """Compute realistic recruiter shortlisting probability (0-88%), cleanly distinct from JD Match %."""
    return float(
        compute_selection_probability_breakdown(
            matching_score=matching_score,
            exp_fit=exp_fit,
            domain_fit=domain_fit,
            education_fit=education_fit,
            missing_mandatory=missing_mandatory,
            critical_blockers=critical_blockers,
            effective_mand_ratio=effective_mand_ratio,
            llm_selection_prob=llm_selection_prob,
            is_eligible=is_eligible,
            job_info=job_info,
        )["selection_probability"]
    )


def _reconcile_tier_with_score(
    score: float,
    max_tier: str,
    llm_tier: str,
    selection_probability: Optional[float] = None,
    has_blockers_or_missing_mand: bool = False,
) -> str:
    sel = selection_probability if selection_probability is not None else score
    if score >= 92.0 and sel >= 75.0 and not has_blockers_or_missing_mand:
        base_tier = "VERY_HIGH"
    elif score >= 78.0 and sel >= 58.0 and not has_blockers_or_missing_mand:
        base_tier = "HIGH"
    elif score >= 78.0 and sel >= 58.0:
        base_tier = "HIGH" if llm_tier in ("HIGH", "VERY_HIGH") else "MEDIUM"
    elif score >= 55.0 and sel >= 35.0:
        base_tier = "MEDIUM"
    else:
        base_tier = "LOW"

    # Respect harsher LLM tier only when genuine blockers/gaps or borderline scores support it.
    if SHORTLISTING_RANK.get(llm_tier, 2) < SHORTLISTING_RANK.get(base_tier, 2):
        if has_blockers_or_missing_mand or score < 72.0 or sel < 50.0:
            base_tier = llm_tier
        elif score < 80.0 and base_tier == "HIGH":
            base_tier = "MEDIUM"
    return _downgrade_tier(base_tier, max_tier)


def _humanize_cap(cap: str) -> str:
    if cap.startswith("severe_exp_gap"):
        return f"Major experience deficit triggered strict seniority score cap ({cap})"
    if cap.startswith("major_exp_gap"):
        return f"Experience shortfall capped overall fit and shortlisting odds ({cap})"
    if cap.startswith("moderate_exp_gap") or cap.startswith("slight_exp_gap"):
        return f"Below minimum years-of-experience requirement ({cap})"
    if cap.startswith("low_relevant_exp"):
        return f"Target stack lacks production work-experience tenure ({cap})"
    if cap.startswith("severe_mand_shortfall") or cap.startswith("major_mand_shortfall") or cap.startswith("moderate_mand_shortfall"):
        return f"Low coverage of mandatory technical requirements capped overall match ({cap})"
    if cap.startswith("low_concrete") or cap.startswith("partial_concrete") or cap.startswith("missing_concrete"):
        return f"Missing concrete mandatory stack items reduced technical score ({cap})"
    if cap.startswith("edu_cap"):
        return "Missing mandatory academic degree requirement reduced match & shortlisting"
    if cap == "missing_mandatory_no_very_high":
        return "Missing mandatory core skill prevents VERY_HIGH classification"
    if cap.startswith("multiple_blockers") or cap == "single_blocker":
        return "Unresolved hiring blocker(s) capped maximum recruiter tier"
    return ""


def _build_structured_diagnostics(
    telemetry: Dict[str, Any],
    score: float,
    selection_probability: float,
    missing_mandatory: List[str],
    partial_matches: List[str],
    critical_blockers: List[str],
    applied_caps: List[str],
    llm_gaps: Optional[List[str]] = None,
    llm_rejection_reasons: Optional[List[str]] = None,
    llm_suggestions: Optional[List[str]] = None,
    extra_rejection_reasons: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], List[str], List[str], List[str]]:
    """Build categorized (gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements)."""
    exp_fit = telemetry.get("experience_fit") or {}
    domain_fit = telemetry.get("domain_fit") or {}
    edu_fit = telemetry.get("education_fit") or {}
    skills_only = telemetry.get("required_matched_skills_only") or []
    missing_concepts = telemetry.get("missing_concepts") or []
    pref_missing = telemetry.get("preferred_missing") or []

    gap_bullets: List[str] = []
    if missing_mandatory:
        gap_bullets.append(f"[Mandatory Skills] Missing required skills: {', '.join(missing_mandatory[:8])}")
    if partial_matches:
        gap_bullets.append(f"[Partial / Adjacent Skills] Only partial/adjacent evidence for: {', '.join(partial_matches[:6])}")
    if exp_fit.get("meets_experience") is False:
        gap_bullets.append(
            f"[Experience] {exp_fit.get('candidate_effective_years', 0)}y evidenced vs "
            f"{exp_fit.get('required_min_years')}y required (gap: {exp_fit.get('exp_gap_years', 0)}y)"
        )
    elif (
        exp_fit.get("work_exp_skill_ratio") is not None
        and exp_fit.get("work_exp_skill_ratio", 1.0) < 0.45
    ):
        gap_bullets.append(
            f"[Relevant Experience] Core stack has limited production work-experience proof "
            f"(~{exp_fit.get('relevant_years_estimate', 0)}y relevant)"
        )
    if edu_fit.get("missing_requirement"):
        gap_bullets.append(f"[Qualification] {edu_fit['missing_requirement']}")
    if domain_fit.get("missing_domains"):
        gap_bullets.append(
            f"[Domain] No explicit resume evidence in required domain(s): {', '.join(domain_fit['missing_domains'])}"
        )
    if missing_concepts:
        gap_bullets.append(
            f"[Responsibilities / Architecture] Unaddressed themes in bullets: {', '.join(c.replace('_', ' ') for c in missing_concepts[:5])}"
        )
    if pref_missing:
        gap_bullets.append(f"[Preferred Skills] Missing nice-to-have skills: {', '.join(pref_missing[:5])}")
    for g in (llm_gaps or []):
        gs = str(g).strip()
        if gs and gs.lower() not in " | ".join(gap_bullets).lower():
            gap_bullets.append(gs)
    gap_bullets = _clean_str_list(gap_bullets)[:10]

    gap_analysis_dict: Dict[str, Any] = {
        "missing_mandatory_skills": list(missing_mandatory[:15]),
        "partial_or_adjacent_skills": list(partial_matches[:15]),
        "missing_preferred_skills": list(pref_missing[:10]),
        "skills_without_bullet_proof": list(skills_only[:10]),
        "experience_gap": {
            "candidate_effective_years": exp_fit.get("candidate_effective_years"),
            "relevant_years_estimate": exp_fit.get("relevant_years_estimate"),
            "required_min_years": exp_fit.get("required_min_years"),
            "gap_years": exp_fit.get("exp_gap_years", 0.0),
            "meets_experience": exp_fit.get("meets_experience"),
        },
        "qualification_gap": edu_fit.get("missing_requirement"),
        "domain_gaps": list(domain_fit.get("missing_domains") or []),
        "missing_concepts": [c.replace("_", " ") for c in missing_concepts[:8]],
        "summary_items": gap_bullets,
    }

    rejection_reasons: List[str] = []
    for er in (extra_rejection_reasons or []):
        ers = str(er).strip()
        if ers:
            rejection_reasons.append(f"[Eligibility Gate] {ers}")
    for lr in (llm_rejection_reasons or []):
        lrs = str(lr).strip()
        if lrs:
            rejection_reasons.append(lrs)
    for b in critical_blockers:
        if not any(b.lower() in existing.lower() for existing in rejection_reasons):
            rejection_reasons.append(f"[Blocker] {b}")
    if edu_fit.get("missing_requirement") and not any("degree" in r.lower() or "master" in r.lower() or "phd" in r.lower() for r in rejection_reasons):
        rejection_reasons.append(f"[Qualification Blocker] {edu_fit['missing_requirement']}")
    if domain_fit.get("missing_domains") and not any("domain" in r.lower() for r in rejection_reasons):
        rejection_reasons.append(
            f"[Domain Risk] Specialized domain experience missing ({', '.join(domain_fit['missing_domains'])})"
        )
    for cap in applied_caps:
        msg = _humanize_cap(cap)
        if msg and not any(msg.lower() in existing.lower() for existing in rejection_reasons):
            rejection_reasons.append(msg)
    if not rejection_reasons and selection_probability < score - 8.0:
        rejection_reasons.append(
            f"Selection probability ({selection_probability}%) trails raw JD match ({score}%) due to skills-only evidence or seniority competition"
        )

    resume_improvements: List[str] = []
    for s in (llm_suggestions or []):
        ss = str(s).strip()
        if ss:
            resume_improvements.append(ss)
    if skills_only:
        resume_improvements.append(
            f"Add concrete WORK EXPERIENCE or PROJECT bullet evidence with measurable outcomes for verified skills currently listed only in SKILLS: {', '.join(skills_only[:6])}."
        )
    if missing_mandatory:
        resume_improvements.append(
            f"Genuine gap — do not fabricate: build verifiable project/production proof or upskill in missing mandatory stack: {', '.join(missing_mandatory[:6])}."
        )
    if partial_matches:
        resume_improvements.append(
            f"Highlight transferable architectural depth & integration comparisons for partial/adjacent tools: {', '.join(partial_matches[:5])}."
        )
    if missing_concepts:
        resume_improvements.append(
            f"If genuinely practiced, emphasize bullet impact & role headline around: {', '.join(c.replace('_', ' ') for c in missing_concepts[:4])}."
        )
    if not resume_improvements and score < 95.0:
        resume_improvements.append(
            "Align Role Headline and top work-experience bullets more closely with the JD's primary responsibilities while keeping claims strictly factual."
        )

    return (
        gap_analysis_dict,
        gap_bullets,
        _clean_str_list(rejection_reasons)[:10],
        _clean_str_list(resume_improvements)[:10],
    )


def compute_deterministic_match_report(
    profile_name: str,
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    *,
    extra_rejection_reasons: Optional[List[str]] = None,
    is_eligible: bool = True,
    reference_date: Optional[datetime.date] = None,
) -> ResumeMatchEvaluation:
    """Compute full 5-output diagnostic evaluation deterministically (0 LLM calls).

    Used for ineligible jobs, baseline/offline evaluation, or when LLM tokens are unavailable.
    """
    valid_profile = profile_name if profile_name in list_available_resumes() else "MERN"
    try:
        latex_source = load_resume_latex(valid_profile)
        resume_text = extract_resume_text_for_matching(latex_source)
    except Exception:
        resume_text = ""
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info, reference_date=reference_date)
    return _build_deterministic_evaluation_from_telemetry(
        valid_profile,
        job_info,
        telemetry,
        reason="deterministic_audit" if is_eligible else "eligibility_gate_deterministic",
        extra_rejection_reasons=extra_rejection_reasons,
        is_eligible=is_eligible,
    )


def _build_deterministic_evaluation_from_telemetry(
    profile_name: str,
    job_info: Dict[str, Any],
    telemetry: Dict[str, Any],
    reason: str,
    extra_rejection_reasons: Optional[List[str]] = None,
    is_eligible: bool = True,
) -> ResumeMatchEvaluation:
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]
    domain_fit = telemetry.get("domain_fit") or {}
    edu_fit = telemetry.get("education_fit") or {}
    applied_caps: List[str] = [reason]

    raw_mand = round((telemetry["required_strict_ratio"] if telemetry["required_strict_ratio"] is not None else telemetry["weighted_keyword_ratio"]) * 100.0, 1)
    raw_exp = round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 75.0
    raw_resp = round((0.55 * telemetry["responsibility_term_ratio"] + 0.45 * telemetry.get("semantic_similarity", 0.5)) * 100.0, 1)
    raw_proj = round(max(raw_mand * 0.85, raw_resp * 0.90), 1)
    raw_dom = round((domain_fit.get("domain_fit_ratio", 0.75)) * 100.0, 1)
    pref_ratio = telemetry.get("preferred_strict_ratio")
    preferred_applicable = (telemetry.get("preferred_concrete_total", 0) > 0) or any(
        _is_concrete_tech_requirement(s) for s in (job_info.get("secondary_skills") or [])
    )
    raw_pref = round((pref_ratio if pref_ratio is not None else 0.5) * 100.0, 1)
    raw_qual = 90.0 if edu_fit.get("meets_education", True) else 25.0

    dim_scores = {
        "mandatory_skills": raw_mand,
        "experience_years": raw_exp,
        "responsibilities_alignment": raw_resp,
        "projects_practical_depth": raw_proj,
        "domain_knowledge": raw_dom,
        "preferred_qualifications": raw_pref,
        "required_qualifications": raw_qual,
    }

    exp_cap, max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)
    score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
    if exp_cap is not None:
        score = min(score, exp_cap)

    if not edu_fit.get("meets_education", True):
        score = min(score, 62.0)
        max_tier = _downgrade_tier(max_tier, "MEDIUM")
        applied_caps.append("edu_cap(missing_degree)")

    conc_total = telemetry["required_concrete_total"]
    conc_ratio = telemetry["required_concrete_ratio"]
    eff_mand_ratio = conc_ratio if (conc_total >= 3 and conc_ratio is not None) else telemetry.get("required_strict_ratio")

    # Scale neutral defaults down when mandatory core stack barely matches (so 0% PHP/Laravel doesn't get 25%).
    if eff_mand_ratio is not None and eff_mand_ratio < 0.35:
        rel_scale = max(0.05, eff_mand_ratio / 0.35)
        dim_scores["experience_years"] = round(dim_scores["experience_years"] * rel_scale, 1)
        dim_scores["domain_knowledge"] = round(dim_scores["domain_knowledge"] * rel_scale, 1)
        dim_scores["preferred_qualifications"] = round(dim_scores["preferred_qualifications"] * rel_scale, 1)
        dim_scores["required_qualifications"] = round(dim_scores["required_qualifications"] * max(0.15, rel_scale), 1)
        score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)

    if eff_mand_ratio is not None and eff_mand_ratio < 0.90:
        mand_cap = round(min(92.0, max(8.0, 10.0 + 86.0 * eff_mand_ratio)), 1)
        if score > mand_cap:
            score = mand_cap
        if eff_mand_ratio < 0.40:
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append(f"severe_mand_shortfall({eff_mand_ratio:.0%})")
        elif eff_mand_ratio < 0.65:
            max_tier = _downgrade_tier(max_tier, "MEDIUM")
            applied_caps.append(f"moderate_mand_shortfall({eff_mand_ratio:.0%})")

    if conc_total >= 3 and conc_ratio is not None and conc_ratio == 0.0:
        score = min(score, 12.0)
        max_tier = _downgrade_tier(max_tier, "LOW")
        applied_caps.append("zero_mandatory_overlap")

    is_incomplete_jd = bool(telemetry.get("is_incomplete_jd"))
    if is_incomplete_jd:
        score = min(score, 50.0)
        max_tier = _downgrade_tier(max_tier, "LOW")
        applied_caps.append("incomplete_jd")

    missing_mand = list(telemetry["required_missing"])
    partial_list = list(telemetry["required_partial"]) + [
        f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})"
        for a in telemetry["required_adjacent"]
    ]
    critical_blockers: List[str] = []
    if is_incomplete_jd:
        critical_blockers.append("Incomplete JD: missing core skills, responsibilities, and experience requirements")
    if conc_total >= 3 and conc_ratio == 0.0:
        critical_blockers.append("Zero concrete mandatory technical skill overlap with target JD")
    if exp_fit.get("exp_ratio") is not None and exp_fit["exp_ratio"] < 0.55:
        critical_blockers.append(
            f"Experience shortfall: {exp_fit['candidate_effective_years']}y evidenced vs {exp_fit['required_min_years']}y required"
        )
    if edu_fit.get("missing_requirement"):
        critical_blockers.append(edu_fit["missing_requirement"])
    if conc_total >= 3 and conc_ratio is not None and 0.0 < conc_ratio < 0.40:
        critical_blockers.append(f"Severe mandatory stack gap ({conc_ratio:.0%} concrete coverage)")
    for er in (extra_rejection_reasons or []):
        critical_blockers.append(er)

    if not is_eligible:
        max_tier = "LOW"
        score = min(score, 68.0)

    sel_prob = _compute_selection_probability(
        score,
        exp_fit,
        domain_fit,
        edu_fit,
        missing_mand,
        critical_blockers,
        eff_mand_ratio,
        llm_selection_prob=None,
        is_eligible=is_eligible,
        job_info=job_info,
    )
    if is_incomplete_jd:
        sel_prob = min(sel_prob, 28.0)
    chances = _reconcile_tier_with_score(
        score,
        max_tier,
        max_tier,
        selection_probability=sel_prob,
        has_blockers_or_missing_mand=bool(critical_blockers or missing_mand),
    )
    gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
        telemetry,
        score,
        sel_prob,
        missing_mand,
        partial_list,
        critical_blockers,
        applied_caps,
        extra_rejection_reasons=extra_rejection_reasons,
    )
    if is_incomplete_jd:
        gap_bullets.insert(0, "[Incomplete JD] Missing clear technical skills, responsibilities, and experience criteria.")
        gap_analysis_dict["summary_items"] = gap_bullets[:10]
        resume_improvements.insert(0, "Obtain complete JD details (mandatory stack, responsibilities, YOE) before tailoring.")

    return ResumeMatchEvaluation(
        matching_score=round(score, 1),
        selection_probability=sel_prob,
        shortlisting_chances=chances,
        matched_role=default_role,
        keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
        matched_keywords=telemetry["required_matched"] + telemetry["preferred_matched"],
        missing_keywords=missing_mand,
        strengths=[f"Evidenced skills: {', '.join(telemetry['required_matched_in_experience'][:6])}"] if telemetry["required_matched_in_experience"] else [],
        gaps=gap_bullets,
        improvement_suggestions=resume_improvements,
        gap_analysis=gap_analysis_dict,
        rejection_reasons=rejection_reasons,
        resume_improvements=resume_improvements,
        summary=(
            f"JD Match {round(score, 1)}% | Est. Selection Probability {sel_prob}% ({chances}). "
            + (rejection_reasons[0] if rejection_reasons else "Reasonable alignment with minor adjustments needed.")
        ),
        partial_matches=partial_list,
        missing_mandatory=missing_mand,
        critical_blockers=_clean_str_list(critical_blockers),
        dimension_scores=dim_scores,
        experience_fit=exp_fit,
        raw_llm_score=None,
        applied_caps=applied_caps,
    )


def _compute_fallback_evaluation(
    profile_name: str,
    job_info: Dict[str, Any],
    telemetry: Dict[str, Any],
    reason: str,
) -> ResumeMatchEvaluation:
    return _build_deterministic_evaluation_from_telemetry(
        profile_name,
        job_info,
        telemetry,
        reason="deterministic_fallback",
        is_eligible=True,
    )


def evaluate_resume_match(
    profile_name: str,
    resume_text: str,
    job_info: Dict[str, Any],
    reference_date: Optional[datetime.date] = None,
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
    selection_probability_fn: Optional[Callable[..., float]] = None,
    reconcile_tier_fn: Optional[Callable[..., str]] = None,
) -> ResumeMatchEvaluation:
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info, reference_date=reference_date)
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]
    domain_fit = telemetry.get("domain_fit") or {}
    edu_fit = telemetry.get("education_fit") or {}

    try:
        prompt = get_resume_matching_prompt(profile_name, resume_text, job_info, telemetry)
        llm_result = _invoke_json_with_retry(prompt, max_attempts=2, llm_text_fn=llm_text_fn)

        raw_llm_score_val = llm_result.get("overall_recruiter_score", llm_result.get("matching_score"))
        raw_llm_score = _clamp_score(raw_llm_score_val, 0.0) if raw_llm_score_val is not None else None
        raw_sel_val = llm_result.get("selection_probability")
        llm_sel_prob = _clamp_score(raw_sel_val, 0.0) if raw_sel_val is not None else None
        llm_tier = normalize_shortlisting_chances(llm_result.get("shortlisting_chances"))
        matched_role = str(llm_result.get("matched_role") or "").strip()[:80] or default_role

        raw_dims = llm_result.get("dimension_scores") if isinstance(llm_result.get("dimension_scores"), dict) else {}
        has_structured_dims = bool(raw_dims) and any(k in raw_dims for k in DIMENSION_WEIGHTS)
        applied_caps: List[str] = []

        mand_assess = _parse_requirement_assessment(llm_result.get("mandatory_requirements"))
        pref_applicable_flag = llm_result.get("preferred_applicable", True)
        pref_items = list(job_info.get("preferred_skills") or []) + list(job_info.get("secondary_skills") or [])
        has_concrete_jd_preferred = (telemetry.get("preferred_concrete_total", 0) > 0) or any(
            _is_concrete_tech_requirement(s) for s in (job_info.get("secondary_skills") or [])
        )
        preferred_applicable = has_concrete_jd_preferred if pref_items else bool(pref_applicable_flag)

        dim_scores: Dict[str, float] = {}
        if has_structured_dims:
            default_dim_map = {
                "mandatory_skills": round((telemetry["required_strict_ratio"] or telemetry["weighted_keyword_ratio"]) * 100.0, 1),
                "experience_years": round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 70.0,
                "responsibilities_alignment": round((0.60 * telemetry["responsibility_term_ratio"] + 0.40 * telemetry.get("semantic_similarity", 0.5)) * 100.0, 1),
                "projects_practical_depth": 50.0,
                "domain_knowledge": round(domain_fit.get("domain_fit_ratio", 0.5) * 100.0, 1),
                "preferred_qualifications": 50.0,
                "required_qualifications": 90.0 if edu_fit.get("meets_education", True) else 25.0,
            }
            for dim_name in DIMENSION_WEIGHTS:
                dim_scores[dim_name] = _clamp_score(raw_dims.get(dim_name), default_dim_map[dim_name])

        if has_structured_dims and mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            mand_ref = mand_assess["ratio"] * 100.0
            mand_hi = round(min(100.0, mand_ref + 10.0), 1)
            mand_lo = round(max(0.0, mand_ref - 10.0), 1)
            if dim_scores["mandatory_skills"] > mand_hi:
                dim_scores["mandatory_skills"] = mand_hi
                applied_caps.append(f"mand_table_cap({mand_hi})")
            elif dim_scores["mandatory_skills"] < mand_lo and mand_assess["ratio"] >= 0.40:
                dim_scores["mandatory_skills"] = mand_lo
                applied_caps.append(f"mand_table_floor({mand_lo})")

        conc_total = telemetry["required_concrete_total"]
        conc_ratio = telemetry["required_concrete_ratio"]
        if has_structured_dims and conc_total >= 3 and conc_ratio is not None:
            conc_dim_cap = round(min(100.0, conc_ratio * 100.0 + 4.0), 1)
            if dim_scores["mandatory_skills"] > conc_dim_cap:
                dim_scores["mandatory_skills"] = conc_dim_cap
                applied_caps.append(f"concrete_tech_dim_cap({conc_dim_cap})")

        if has_structured_dims and not edu_fit.get("meets_education", True):
            if dim_scores["required_qualifications"] > 35.0:
                dim_scores["required_qualifications"] = 35.0
                applied_caps.append("edu_cap(missing_degree)")

        if has_structured_dims and domain_fit.get("missing_domains") and domain_fit.get("domain_fit_ratio", 1.0) < 0.40:
            dom_cap = round(min(55.0, domain_fit.get("domain_fit_ratio", 0.0) * 100.0 + 20.0), 1)
            if dim_scores["domain_knowledge"] > dom_cap:
                dim_scores["domain_knowledge"] = dom_cap
                applied_caps.append(f"domain_cap({dom_cap})")

        # Blend deterministic semantic similarity lightly when >=2 JD concept clusters exist
        if has_structured_dims and telemetry.get("semantic_clusters_checked", 0) >= 2:
            sem_pct = round(telemetry.get("semantic_similarity", 0.5) * 100.0, 1)
            dim_scores["responsibilities_alignment"] = round(
                0.93 * dim_scores["responsibilities_alignment"] + 0.07 * sem_pct,
                1,
            )

        pref_conc_total = telemetry.get("preferred_concrete_total", 0)
        pref_conc_ratio = telemetry.get("preferred_concrete_ratio")
        if has_structured_dims and preferred_applicable and pref_conc_total >= 2 and pref_conc_ratio is not None:
            pref_ref = pref_conc_ratio * 100.0
            pref_hi = round(min(100.0, pref_ref + 15.0), 1)
            pref_lo = round(max(0.0, pref_ref - 15.0), 1)
            if dim_scores["preferred_qualifications"] > pref_hi:
                dim_scores["preferred_qualifications"] = pref_hi
                applied_caps.append(f"pref_tech_cap({pref_hi})")
            elif dim_scores["preferred_qualifications"] < pref_lo:
                dim_scores["preferred_qualifications"] = pref_lo
                applied_caps.append(f"pref_tech_floor({pref_lo})")

        exp_cap, exp_max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)

        if has_structured_dims:
            score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
        else:
            score = raw_llm_score if raw_llm_score is not None else min(80.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))
            applied_caps.append("no_dimension_scores")

        max_tier = exp_max_tier
        if exp_cap is not None:
            score = min(score, exp_cap)

        ratios: List[float] = []
        if mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            ratios.append(mand_assess["ratio"])
        if conc_total >= 3 and conc_ratio is not None:
            ratios.append(min(1.0, conc_ratio + 0.10))
        effective_mand_ratio = min(ratios) if ratios else None

        if effective_mand_ratio is not None and effective_mand_ratio < 0.90:
            mand_cap = round(min(97.0, max(8.0, 10.0 + 86.0 * effective_mand_ratio)), 1)
            if score > mand_cap:
                score = mand_cap
            if effective_mand_ratio < 0.35:
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append(f"severe_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.62:
                max_tier = _downgrade_tier(max_tier, "LOW" if effective_mand_ratio < 0.42 else "MEDIUM")
                applied_caps.append(f"moderate_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.85:
                max_tier = _downgrade_tier(max_tier, "HIGH")
                applied_caps.append(f"minor_mand_gap({effective_mand_ratio:.0%})")

        critical_blockers = _clean_str_list(llm_result.get("critical_blockers"))
        if is_incomplete_jd := bool(telemetry.get("is_incomplete_jd")):
            score = min(score, 50.0)
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append("incomplete_jd")
            if not any("incomplete" in b.lower() or "insufficient" in b.lower() for b in critical_blockers):
                critical_blockers.append("Incomplete JD: insufficient technical skills or responsibilities specified")
        if conc_total >= 3 and conc_ratio == 0.0:
            score = min(score, 12.0)
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append("zero_mandatory_overlap")
            if not any("zero" in b.lower() or "stack" in b.lower() for b in critical_blockers):
                critical_blockers.append("Zero concrete mandatory technical skill overlap with target JD")
        if edu_fit.get("missing_requirement"):
            if not any("degree" in b.lower() or "master" in b.lower() or "phd" in b.lower() for b in critical_blockers):
                critical_blockers.append(edu_fit["missing_requirement"])

        # Only apply non-experience / non-education blocker caps so YOE and degree gaps are not double-penalized.
        non_dup_blockers = [
            b for b in critical_blockers
            if not re.search(r"\b(?:experience|yoe|degree|master'?s|phd|doctorate)\b", str(b).lower())
        ]
        if len(non_dup_blockers) >= 2:
            score = min(score, 66.0)
            max_tier = _downgrade_tier(max_tier, "LOW" if score < 55.0 else "MEDIUM")
            applied_caps.append(f"multiple_blockers({len(non_dup_blockers)})")
        elif len(non_dup_blockers) == 1:
            is_hard_blocker = conc_total >= 3 and conc_ratio is not None and conc_ratio < 0.35
            cap_val = 70.0 if is_hard_blocker else 84.0
            score = min(score, cap_val)
            max_tier = _downgrade_tier(max_tier, "MEDIUM" if is_hard_blocker else "HIGH")
            applied_caps.append("single_blocker")

        llm_missing_mandatory = _clean_str_list(
            list(llm_result.get("missing_mandatory") or []) + mand_assess["missing"]
        )
        missing_mandatory = _clean_str_list(
            llm_missing_mandatory
            + [s for s in telemetry["required_missing"] if _is_concrete_tech_requirement(s)]
        )
        if missing_mandatory:
            max_tier = _downgrade_tier(max_tier, "HIGH")
            mand_ceiling = 93.0 if len(missing_mandatory) == 1 else 88.0
            if score > mand_ceiling:
                score = mand_ceiling
                applied_caps.append("missing_mandatory_no_very_high")

        score = max(0.0, min(100.0, round(score, 1)))
        prob_fn = selection_probability_fn or _compute_selection_probability
        tier_fn = reconcile_tier_fn or _reconcile_tier_with_score
        selection_probability = prob_fn(
            score,
            exp_fit,
            domain_fit,
            edu_fit,
            missing_mandatory,
            critical_blockers,
            effective_mand_ratio,
            llm_selection_prob=llm_sel_prob,
            is_eligible=True,
            job_info=job_info,
        )
        if is_incomplete_jd:
            selection_probability = min(selection_probability, 28.0)
        chances = tier_fn(
            score,
            max_tier,
            llm_tier,
            selection_probability=selection_probability,
            has_blockers_or_missing_mand=bool(critical_blockers or missing_mandatory),
        )

        matched = _clean_str_list(llm_result.get("matched_keywords")) or (
            telemetry["required_matched"] + telemetry["preferred_matched"]
        )
        partial_matches = _clean_str_list(
            list(llm_result.get("partial_matches") or [])
            + mand_assess["partial"]
            + telemetry["required_partial"]
            + [f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})" for a in telemetry["required_adjacent"]]
        )
        missing = _clean_str_list(
            list(llm_result.get("missing_keywords") or []) + missing_mandatory
        ) or telemetry["required_missing"]
        strengths = _clean_str_list(llm_result.get("strengths"))
        llm_gaps = _clean_str_list(llm_result.get("gaps"))
        llm_rej = _clean_str_list(llm_result.get("rejection_reasons"))
        llm_sugg = _clean_str_list(llm_result.get("improvement_suggestions"))

        gap_analysis_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
            telemetry,
            score,
            selection_probability,
            missing_mandatory,
            partial_matches,
            critical_blockers,
            applied_caps,
            llm_gaps=llm_gaps,
            llm_rejection_reasons=llm_rej,
            llm_suggestions=llm_sugg,
        )
        summary = str(llm_result.get("summary") or "").strip()

        return ResumeMatchEvaluation(
            matching_score=score,
            selection_probability=selection_probability,
            shortlisting_chances=chances,
            matched_role=matched_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            matched_keywords=matched,
            missing_keywords=missing,
            strengths=strengths,
            gaps=gap_bullets,
            improvement_suggestions=resume_improvements,
            gap_analysis=gap_analysis_dict,
            rejection_reasons=rejection_reasons,
            resume_improvements=resume_improvements,
            summary=summary,
            partial_matches=partial_matches,
            missing_mandatory=missing_mandatory,
            critical_blockers=critical_blockers,
            dimension_scores=dim_scores,
            experience_fit=exp_fit,
            raw_llm_score=raw_llm_score,
            applied_caps=applied_caps,
            llm_missing_mandatory=llm_missing_mandatory,
        )
    except AllTokensExhaustedException:
        raise
    except Exception as err:
        logger.warning("Resume matching LLM failed for '%s'; using deterministic fallback: %s", profile_name, err)
        return _compute_fallback_evaluation(profile_name, job_info, telemetry, str(err))


def select_and_match_resume(
    profile_name: str,
    job: Dict[str, Any],
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    *,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
) -> Tuple[str, str, Dict[str, Any], ResumeMatchEvaluation]:
    latex_source = load_resume_latex(profile_name)
    plain_text = extract_resume_text_for_matching(latex_source)
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    eval_callable = evaluate_fn or evaluate_resume_match
    evaluation = eval_callable(profile_name, plain_text, job_info)
    return latex_source, plain_text, job_info, evaluation

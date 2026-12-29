import re
from typing import Any, Dict, Optional, Tuple

from shared.job_parsing import (
    VALID_RESUMES,
    _contains_token,
    _strip_ai_noise,
)
from shared.role_classifier import classify_job_role

# Keyword families aligned faithfully to the 3 content-verified resumes:
# - AI (Resume_DhirajKarangale_AI.txt): AI/Agentic/LLM/RAG/Evals/ML/FDE + Python/FastAPI + light React/Node/SQL
# - MERN (Resume_DhirajKarangale_MERN.txt): React/Next.js/TS/Node.js/Express.js/NestJS/GraphQL/MongoDB/SQL + light AI
# - Java (Resume_DhirajKarangale_Java.txt): Java 17/21/Spring Boot/Security/JPA/Hibernate/JUnit/Distributed + light React/AI
_DEEP_AI_KW = (
    "langchain", "langgraph", "mcp", "model context protocol", "google adk",
    "claude agent sdk", "a2a", "agentic", "multi-agent", "react agent", "react agents",
    "hybrid rag", "qdrant", "faiss", "pgvector", "pinecone", "bm25", "tf-idf",
    "cross-encoder", "reranking", "langsmith", "langfuse", "ragas", "deepeval",
    "llm evaluation", "llm evals", "llm-as-a-judge", "ai-as-a-judge", "evals",
    "ocr", "vlm", "tesseract", "rapidocr", "faster-whisper", "voice ai", "stt", "tts",
    "pytorch", "tensorflow", "hugging face", "snowflake cortex", "vertex ai", "bedrock",
    "text-to-sql", "nl2sql", "agent memory", "llm gateway", "forward deployed", "fde",
    "machine learning", "deep learning", "nlp", "computer vision", "mlops",
)
_LIGHT_AI_KW = (
    "llm", "llms", "genai", "generative ai", "rag", "openai", "claude", "gemini",
    "prompt engineering", "context engineering", "semantic caching", "prompt caching",
    "structured outputs", "embeddings", "vector database", "vector db", "ai", "ml",
    "fastapi", "python",
)
_JAVA_SPRING_KW = (
    "java", "spring boot", "springboot", "spring", "spring security", "spring data",
    "spring data jpa", "spring mvc", "hibernate", "jpa", "junit", "junit 5", "mockito",
    "hikaricp", "j2ee", "maven", "gradle", "concurrency", "multithreading",
)
_MERN_EXCLUSIVE_KW = (
    "express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs",
    "graphql", "kubernetes", "k8s", "cassandra", "sqlite", "stripe", "jest",
    "react testing library", "module federation", "micro-frontend", "micro-frontends",
    "zustand", "tailwind", "tailwind css", "vite", "html", "html5", "css", "css3",
    "mern", "cloudinary", "bff", "framer motion", "mongodb",
)
_SHARED_DB_DIST_BOTH_KW = (
    "mysql", "mssql", "acid", "cte", "ctes", "redis streams", "dlq",
    "dead-letter", "outbox", "idempotency", "rate limiting", "grpc", "protobuf", "microservices",
)
_JAVA_LEANING_KW = ("distributed systems", "system design", "dsa", "kafka", "b-tree", "explain analyze")
_SHARED_CORE_KW = ("sql", "postgresql", "postgres", "redis", "rest", "rest api", "sse", "websockets")


def _normalize_resume_choice(raw: str) -> Optional[str]:
    """Normalize LLM or legacy resume names to canonical ('AI', 'MERN', 'Java')."""
    if not raw:
        return None
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm or norm in ("NONE", "NO", "INELIGIBLE", "FALSE", "NULL", "NA"):
        return None
    # Explicit compound labels first so ordering doesn't misclassify
    if "NODEBACKEND" in norm or "NODEJSBACKEND" in norm or "EXPRESSBACKEND" in norm or "NESTJSBACKEND" in norm:
        return "MERN"
    if (
        "JAVAFULLSTACK" in norm
        or "FULLSTACKJAVA" in norm
        or "BACKENDJAVA" in norm
        or "JAVABACKEND" in norm
        or "SPRINGBOOT" in norm
        or "JAVASPRING" in norm
    ):
        return "Java"
    if (
        "AIFULLSTACK" in norm
        or "FULLSTACKAI" in norm
        or "AIENGINEER" in norm
        or "AGENTICAI" in norm
        or "GENAI" in norm
        or "FORWARDDEPLOYED" in norm
        or "APPLIEDAI" in norm
        or norm == "FDE"
    ):
        return "AI"
    if norm in ("AI", "LLM", "ML", "RAG", "AIML", "GENERATIVEAI", "AGENTIC"):
        return "AI"
    if norm in ("JAVA", "BACKEND", "SPRING", "DISTRIBUTEDSYSTEMS", "API", "SERVERSIDE"):
        return "Java"
    if norm in ("MERN", "MERNSTACK", "FULLSTACK", "FRONTEND", "WEB", "PRODUCTENGINEER", "NODE", "NODEJS", "REACT"):
        return "MERN"
    if "JAVA" in norm or "SPRING" in norm:
        return "Java"
    if "MERN" in norm or "FULLSTACK" in norm or "FRONTEND" in norm or "NODE" in norm or "REACT" in norm:
        return "MERN"
    if "BACKEND" in norm:
        return "Java"
    if re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or "LLM" in norm or "RAG" in norm or "AGENTIC" in norm:
        return "AI"
    return None


def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
    return any(_contains_token(text, kw) for kw in kws)


def _count_any(text: str, kws: Tuple[str, ...]) -> int:
    return sum(1 for kw in kws if _contains_token(text, kw))


def _pick_secondary_resume(
    primary: str,
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_info: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    info = role_info or classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)
    sec_cat = info.get("secondary_category")
    if sec_cat in VALID_RESUMES and sec_cat != primary:
        return sec_cat

    req_list = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
    pref_list = (structured_data.get("preferred_skills") or []) + (structured_data.get("secondary_skills") or [])
    combined = _strip_ai_noise(
        f"{job_role} {structured_data.get('role', '')} {' '.join(map(str, req_list))} {' '.join(map(str, pref_list))}"
    ).lower()

    scores = {"AI": 0.0, "MERN": 0.0, "Java": 0.0}
    scores["AI"] += _count_any(combined, _DEEP_AI_KW) * 3.0 + _count_any(combined, _LIGHT_AI_KW) * 1.1
    scores["Java"] += _count_any(combined, _JAVA_SPRING_KW) * 3.0 + _count_any(combined, _JAVA_LEANING_KW) * 1.0
    scores["MERN"] += _count_any(combined, _MERN_EXCLUSIVE_KW) * 2.5
    if _has_any(combined, ("react", "react.js", "reactjs", "node.js", "nodejs", "typescript", "javascript")):
        scores["MERN"] += 2.0
    if _has_any(combined, _SHARED_CORE_KW) or _has_any(combined, _SHARED_DB_DIST_BOTH_KW):
        scores["Java"] += 0.5
        scores["MERN"] += 0.5

    others = [(k, v) for k, v in scores.items() if k != primary and v > 0]
    if not others:
        return None
    others.sort(key=lambda kv: (-kv[1], ["AI", "MERN", "Java"].index(kv[0])))
    return others[0][0]


def select_resume_deterministically(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
    role_category: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """Deterministic content-aligned resume selector returning (primary, secondary) from ('AI', 'MERN', 'Java').

    Priority & content alignment:
    - AI roles -> 'AI' (verified AI/Agentic/LLM/RAG/Python/FastAPI resume)
    - MERN / JS-TS / Frontend / Node.js roles -> 'MERN' (verified React/Node/Express/Next/MongoDB/SQL resume)
    - Java / Spring Boot / Java Full-Stack roles -> 'Java' (verified Java/Spring/JPA/Hibernate/React resume)
    """
    role_info = classify_job_role(structured_data, job_role=job_role, raw_text=raw_text)

    if role_category in VALID_RESUMES:
        primary = role_category
    elif role_info.get("category") in VALID_RESUMES:
        primary = role_info["category"]
    else:
        # Tie-break fallback solely for already-approved jobs lacking a clear category tag
        req_list = [
            str(x).strip()
            for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
            if str(x).strip()
        ]
        title_clean = _strip_ai_noise(f"{job_role} {structured_data.get('role', '')}").lower()
        req_text = _strip_ai_noise(" ".join(req_list)).lower()
        body_text = _strip_ai_noise((raw_text or "")[:3000]).lower()
        probe = f"{title_clean} {req_text} {body_text if not req_list else ''}"

        scores = {
            "AI": _count_any(probe, _DEEP_AI_KW) * 3.0 + _count_any(probe, _LIGHT_AI_KW) * 1.1,
            "MERN": _count_any(probe, _MERN_EXCLUSIVE_KW) * 2.8
            + (2.5 if _has_any(probe, ("react", "node.js", "nodejs", "typescript")) else 0.0),
            "Java": _count_any(probe, _JAVA_SPRING_KW) * 3.0 + _count_any(probe, _JAVA_LEANING_KW) * 1.2,
        }
        primary = max(("AI", "MERN", "Java"), key=lambda k: (scores[k], -["AI", "MERN", "Java"].index(k)))

    secondary = _pick_secondary_resume(
        primary,
        structured_data,
        job_role=job_role,
        raw_text=raw_text,
        role_info=role_info,
    )
    return primary, secondary

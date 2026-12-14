import re
from typing import Any, Dict, List, Optional, Tuple

from graphs.constants import (
    _contains_token,
    _split_or_alternatives,
    _strip_ai_coding_tools,
)

# Keyword families mapped faithfully to the 3 actual resume files
_DEEP_AI_KW = (
    "langchain", "langgraph", "mcp", "model context protocol", "google adk",
    "claude agent sdk", "a2a", "agentic", "multi-agent", "react agent", "react agents",
    "hybrid rag", "qdrant", "faiss", "pgvector", "pinecone", "bm25", "tf-idf",
    "cross-encoder", "reranking", "langsmith", "langfuse", "ragas", "deepeval",
    "llm evaluation", "llm evals", "llm-as-a-judge", "ai-as-a-judge", "evals",
    "ocr", "vlm", "tesseract", "rapidocr", "faster-whisper", "voice ai", "stt", "tts",
    "pytorch", "hugging face", "snowflake cortex", "vertex ai", "bedrock",
    "text-to-sql", "nl2sql", "agent memory", "llm gateway", "forward deployed",
)
_LIGHT_AI_KW = (
    "llm", "llms", "genai", "generative ai", "rag", "openai", "claude", "gemini",
    "prompt engineering", "context engineering", "semantic caching", "prompt caching",
    "structured outputs", "embeddings", "vector database", "vector db", "ai", "ml", "nlp",
)
_PYTHON_KW = ("python", "fastapi", "asyncio", "sqlalchemy", "pydantic", "django", "flask")
_JAVA_SPRING_KW = (
    "java", "spring boot", "springboot", "spring", "spring security", "spring data",
    "spring data jpa", "spring mvc", "hibernate", "jpa", "junit", "junit 5", "mockito",
    "hikaricp", "j2ee", "maven", "gradle", "concurrency", "multithreading",
)
_FS_EXCLUSIVE_KW = (
    "express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs",
    "graphql", "kubernetes", "k8s", "cassandra", "sqlite", "stripe", "jest",
    "react testing library", "module federation", "micro-frontend", "micro-frontends",
    "zustand", "tailwind", "tailwind css", "vite", "html", "html5", "css", "css3",
    "mern", "cloudinary", "bff", "framer motion",
)
_SHARED_DB_DIST_BOTH_KW = (
    "mysql", "mssql", "mongodb", "acid", "cte", "ctes", "redis streams", "dlq",
    "dead-letter", "outbox", "idempotency", "rate limiting", "grpc", "protobuf", "microservices",
)
_BACKEND_LEANING_KW = ("distributed systems", "system design", "dsa", "kafka", "b-tree", "explain analyze")
_SHARED_CORE_KW = ("sql", "postgresql", "postgres", "redis", "rest", "rest api", "sse", "websockets")

_AI_ROLE_TITLE_RE = re.compile(
    r"\b(?:ai|genai|generative\s+ai|llm|rag|agentic(?:\s+ai)?|ml|nlp|applied\s+ai|forward\s+deployed)\s+(?:full[\s-]?stack\s+)?(?:engineer|developer|architect|scientist|specialist|lead|builder)\b"
    r"|\b(?:full[\s-]?stack|founding|staff|senior|principal|software|backend|product)\s+(?:ai|genai|llm|agentic)\s+(?:engineer|developer|builder)?\b"
    r"|\bforward\s+deployed\b|\bai\s+copilot\b|\bai\s+platform\b",
    re.IGNORECASE,
)
_AI_TITLE_STRONG = (
    "agentic", "forward deployed", "applied ai", "ai engineer", "ai developer", "ai platform",
    "ai agent", "founding ai", "ai full-stack", "ai full stack", "full-stack ai", "full stack ai",
    "llm engineer", "rag engineer", "genai engineer", "ml engineer", "ai copilot",
)


def _normalize_resume_choice(raw: str) -> Optional[str]:
    if not raw:
        return None
    norm = re.sub(r"[\s_\-/().,:]+", "", str(raw).strip().upper())
    if not norm or norm in ("NONE", "NO", "INELIGIBLE", "FALSE", "NULL", "NA"):
        return None
    # Handle explicit compound labels first so order doesn't misclassify
    if "NODEBACKEND" in norm or "NODEJSBACKEND" in norm or "EXPRESSBACKEND" in norm or "NESTJSBACKEND" in norm:
        return "FullStack"
    if (
        "JAVAFULLSTACK" in norm
        or "FULLSTACKJAVA" in norm
        or "BACKENDJAVA" in norm
        or "JAVABACKEND" in norm
        or "SPRINGBOOT" in norm
        or "JAVASPRING" in norm
    ):
        return "Backend"
    if (
        "AIFULLSTACK" in norm
        or "FULLSTACKAI" in norm
        or "AIENGINEER" in norm
        or "AGENTICAI" in norm
        or "GENAI" in norm
        or "FORWARDDEPLOYED" in norm
    ):
        return "AI"
    if norm in ("AI", "LLM", "ML", "RAG", "APPLIEDAI"):
        return "AI"
    if norm in ("BACKEND", "JAVA", "SPRING", "DISTRIBUTEDSYSTEMS", "API", "SERVERSIDE"):
        return "Backend"
    if norm in ("FULLSTACK", "FRONTEND", "MERN", "WEB", "PRODUCTENGINEER", "SOFTWAREENGINEER", "NODE"):
        return "FullStack"
    if "BACKEND" in norm:
        return "Backend"
    if "FULLSTACK" in norm or "FRONTEND" in norm or "MERN" in norm:
        return "FullStack"
    if re.search(r"(?:^|[^A-Z])AI(?:[^A-Z]|$)", str(raw).upper()) or "LLM" in norm or "RAG" in norm:
        return "AI"
    return None


def _split_req_items_and_or_groups(req_skills: List[str]) -> Tuple[List[str], List[List[str]]]:
    """Return (strict_single_items, or_alternative_groups) from required_core_skills."""
    singles: List[str] = []
    groups: List[List[str]] = []
    for raw in req_skills:
        s = str(raw or "").lower().strip()
        if not s:
            continue
        alts = _split_or_alternatives(s)
        if len(alts) > 1:
            groups.append(alts)
        else:
            singles.append(s)
    return singles, groups


def _has_any(text: str, kws: Tuple[str, ...]) -> bool:
    return any(_contains_token(text, kw) for kw in kws)


def _count_any(text: str, kws: Tuple[str, ...]) -> int:
    return sum(1 for kw in kws if _contains_token(text, kw))


def select_resume_deterministically(
    structured_data: Dict[str, Any],
    job_role: str = "",
    raw_text: str = "",
) -> Tuple[str, Optional[str]]:
    """Deterministic fallback aligned to the actual 3 resumes (NEVER returns NONE):
    - AI: mostly AI/LLM/Agentic/RAG + Python/FastAPI, little React/Node/SQL (NO Java/Spring, NO Express/NestJS/Next.js)
    - FullStack: mostly React/Next.js/TS + Node/Express/NestJS/GraphQL + SQL, little applied AI (NO Java/Spring, NO Python/FastAPI/LangGraph)
    - Backend: mostly Java/Spring/JPA/Distributed Systems/SQL/Redis, little React/TS/Redux/TanStack Query + light AI (NO Node/Express/NestJS, NO Python/FastAPI)
    """
    raw_title = f"{job_role} {structured_data.get('role', '')}".lower()
    domain_text = str(structured_data.get("domain") or "").lower()
    # Strip parenthetical preferred/optional clauses in title like "(pref Java)" or "(RAG bonus)"
    cleaned_title = re.sub(r"\([^)]*(?:pref|preferred|optional|plus|bonus|nice\s*to\s*have)[^)]*\)", " ", raw_title)
    title_text = _strip_ai_coding_tools(f"{cleaned_title} {domain_text}")
    role_title_only = _strip_ai_coding_tools(cleaned_title)

    req_list = [
        str(x).strip()
        for x in (structured_data.get("required_core_skills") or structured_data.get("core_skills") or [])
        if str(x).strip()
    ]
    pref_list = [
        str(x).strip()
        for key in ("preferred_skills", "secondary_skills")
        for x in (structured_data.get(key) or [])
        if str(x).strip()
    ]

    req_text = _strip_ai_coding_tools(" ".join(req_list).lower())
    pref_text = _strip_ai_coding_tools(" ".join(pref_list).lower())
    body_text = _strip_ai_coding_tools((raw_text or "")[:3000].lower())
    req_singles, req_groups = _split_req_items_and_or_groups(req_list)
    strict_req_text = _strip_ai_coding_tools(" ".join(req_singles).lower())

    scores = {"AI": 0.0, "Backend": 0.0, "FullStack": 0.0}

    # Title signals (weighted so "AI-native" or "LLM APIs" in a Full-Stack title doesn't drown out FullStack)
    is_ai_role_title = (
        bool(_AI_ROLE_TITLE_RE.search(role_title_only) or _has_any(role_title_only, _AI_TITLE_STRONG) or "ai / llm" in domain_text)
        and not _has_any(role_title_only, ("ai-native", "ai native"))
    )
    if is_ai_role_title:
        scores["AI"] += 5.0
    elif _contains_token(role_title_only, "ai") and not _has_any(role_title_only, ("ai-native", "ai native")):
        scores["AI"] += 2.0

    for kw in ("java", "spring", "spring boot", "microservices", "distributed", "database engineer"):
        if _contains_token(role_title_only, kw):
            scores["Backend"] += 4.5
    if _has_any(title_text, ("backend", "back-end", "api engineer")):
        scores["Backend"] += 2.0  # Mild only — overridden if Node.js or Python/FastAPI owns the stack

    for kw in (
        "full-stack", "full stack", "fullstack", "frontend", "front-end", "react",
        "next.js", "nextjs", "mern", "web developer", "ui engineer", "product engineer",
        "node.js", "nodejs", "node",
    ):
        if _contains_token(role_title_only, kw):
            scores["FullStack"] += 3.5

    def _apply_weights(text: str, mult: float, *, allow_bare_node: bool = True) -> None:
        if not text:
            return
        scores["AI"] += _count_any(text, _DEEP_AI_KW) * 3.0 * mult
        scores["AI"] += _count_any(text, _LIGHT_AI_KW) * 1.1 * mult
        scores["AI"] += _count_any(text, _PYTHON_KW) * 2.5 * mult
        scores["Backend"] += _count_any(text, _JAVA_SPRING_KW) * 3.0 * mult
        scores["FullStack"] += _count_any(text, _FS_EXCLUSIVE_KW) * 2.8 * mult

        node_tokens = ("node.js", "nodejs", "node") if allow_bare_node else ("node.js", "nodejs")
        if _has_any(text, node_tokens):
            scores["FullStack"] += 2.8 * mult
            scores["AI"] += 0.6 * mult
        if _has_any(text, ("react", "react.js", "reactjs")):
            scores["FullStack"] += 2.4 * mult
            scores["AI"] += 0.6 * mult
            scores["Backend"] += 0.6 * mult
        if _has_any(text, ("typescript", "javascript")):
            scores["FullStack"] += 1.8 * mult
            scores["AI"] += 0.3 * mult
            scores["Backend"] += 0.3 * mult
        if _has_any(text, ("redux", "redux toolkit", "tanstack query", "react query")):
            scores["FullStack"] += 1.6 * mult
            scores["Backend"] += 0.5 * mult

        both_cnt = _count_any(text, _SHARED_DB_DIST_BOTH_KW)
        scores["Backend"] += both_cnt * 0.9 * mult
        scores["FullStack"] += both_cnt * 0.8 * mult
        scores["AI"] += _count_any(text, _SHARED_CORE_KW) * 0.4 * mult
        scores["Backend"] += _count_any(text, _SHARED_CORE_KW) * 0.5 * mult
        scores["FullStack"] += _count_any(text, _SHARED_CORE_KW) * 0.5 * mult
        scores["Backend"] += _count_any(text, _BACKEND_LEANING_KW) * 1.3 * mult
        scores["FullStack"] += _count_any(text, _BACKEND_LEANING_KW) * 0.3 * mult

    _apply_weights(req_text, 1.0, allow_bare_node=True)
    _apply_weights(pref_text, 0.25, allow_bare_node=True)
    # In free-form JD body text, avoid bare "node" matching "cluster node" / "worker node"
    _apply_weights(body_text, 0.15 if req_list else 0.7, allow_bare_node=False)

    # Structural ownership checks (use strict_req_text so preferred_skills & OR-choices don't override)
    req_deep_ai_skills = _has_any(req_text, _DEEP_AI_KW)
    req_any_ai_skills = req_deep_ai_skills or _has_any(req_text, _LIGHT_AI_KW)
    req_deep_ai = req_deep_ai_skills or is_ai_role_title
    req_java_spring = _has_any(
        strict_req_text,
        ("java", "spring boot", "springboot", "spring security", "spring data", "spring mvc", "hibernate", "jpa"),
    )
    req_node_exclusive = _has_any(
        strict_req_text,
        ("express", "express.js", "expressjs", "nestjs", "nest.js", "next.js", "nextjs", "graphql", "mern"),
    )
    req_node = _has_any(strict_req_text, ("node.js", "nodejs", "node")) or req_node_exclusive
    req_python = _has_any(strict_req_text, ("python", "fastapi", "django", "flask"))
    req_react = _has_any(strict_req_text, ("react", "react.js", "reactjs", "next.js", "nextjs"))
    req_light_ai_only = not req_deep_ai and _has_any(req_text, _LIGHT_AI_KW)

    has_or_java_python = any(
        any(_contains_token(a, "java") for a in g) and any(_contains_token(a, "python") for a in g)
        for g in req_groups
    )
    has_or_java_node = any(
        any(_contains_token(a, "java") for a in g) and any(_has_any(a, ("node.js", "nodejs", "node")) for a in g)
        for g in req_groups
    )

    title_java = _has_any(role_title_only, ("java", "spring", "spring boot")) and not has_or_java_node
    title_node = _has_any(role_title_only, ("node.js", "nodejs", "nestjs", "express", "mern", "next.js", "nextjs"))
    title_python = _has_any(role_title_only, ("python", "fastapi"))
    title_ai_team_only = bool(re.search(r"\bai\s+team\b|\bfor\s+ai\b", role_title_only)) and not req_deep_ai_skills

    primary: Optional[str] = None
    if req_deep_ai and not title_ai_team_only:
        # Pure Java/Spring backend job with zero AI skills required stays Backend (e.g. "Java Backend Engineer - AI Platform")
        if (req_java_spring or title_java) and not req_any_ai_skills:
            primary = "Backend"
        else:
            primary = "AI"
    elif (req_java_spring or title_java) and not req_node_exclusive and not (has_or_java_node and req_react):
        # Java/Spring (+/- React, +/- light AI) -> Backend (FullStack resume has ZERO Java/Spring)
        primary = "Backend"
    elif req_node_exclusive or title_node or (req_node and not req_java_spring and not req_python):
        # Node/Express/NestJS/GraphQL/Next.js/MERN (+/- light AI) -> FullStack (Backend has ZERO Node/Express/NestJS)
        primary = "FullStack"
    elif (req_python or title_python) and not req_java_spring and not req_node_exclusive:
        # Python/FastAPI (+/- light AI, no Java/Spring) -> AI (AI is the ONLY resume with Python/FastAPI)
        if req_node and req_react and not req_light_ai_only and not _has_any(strict_req_text, ("fastapi",)):
            primary = "FullStack"
        else:
            primary = "AI"
    elif has_or_java_python and not req_react and not req_deep_ai:
        primary = "Backend"
    elif has_or_java_node and req_react:
        primary = "FullStack"

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], ["Backend", "FullStack", "AI"].index(kv[0])))
    if primary is None:
        if ranked[0][1] == 0:
            primary = (
                "FullStack"
                if _has_any(title_text, ("full-stack", "full stack", "fullstack", "frontend", "web", "ui", "product"))
                else "Backend"
            )
        else:
            primary = ranked[0][0]

    other_candidates = [(k, v) for k, v in ranked if k != primary and v > 0]
    if primary == "AI":
        if req_java_spring or has_or_java_python or title_java:
            secondary: Optional[str] = "Backend"
        elif req_react or req_node or _has_any(title_text, ("full-stack", "full stack", "fullstack")):
            secondary = "FullStack"
        else:
            secondary = other_candidates[0][0] if other_candidates else None
    elif primary == "Backend":
        if req_any_ai_skills or _has_any(pref_text, _DEEP_AI_KW + _LIGHT_AI_KW):
            secondary = "AI"
        elif req_react or _has_any(title_text, ("full-stack", "full stack", "fullstack")):
            secondary = "FullStack"
        else:
            secondary = other_candidates[0][0] if other_candidates else None
    else:  # FullStack
        if req_any_ai_skills or _has_any(title_text, ("ai-native", "ai native")) or _has_any(pref_text, _DEEP_AI_KW + _LIGHT_AI_KW):
            secondary = "AI"
        elif req_java_spring or has_or_java_node or _has_any(title_text, ("backend", "back-end")):
            secondary = "Backend"
        else:
            secondary = other_candidates[0][0] if other_candidates else None

    return primary, secondary

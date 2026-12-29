"""JD-aware, boundary-safe, question-type-aware candidate profile context builder for Q&A."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from shared.job_parsing import _contains_token
from utils.profile_parser import load_candidate_profile_text

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "you", "your", "have", "has", "are", "was", "were",
    "this", "that", "from", "about", "what", "why", "how", "when", "where", "which",
    "who", "can", "could", "would", "should", "will", "did", "does", "not", "but",
    "into", "over", "under", "more", "most", "some", "any", "all", "our", "their",
    "they", "them", "been", "being", "also", "just", "like", "very", "much", "many",
    "tell", "describe", "explain", "share", "give", "make", "work", "worked", "working",
    "role", "job", "company", "team", "experience", "experienced", "years", "year",
    "using", "used", "use", "build", "built", "develop", "developed", "please", "short",
    "brief", "answer", "question", "skills", "skill", "strong", "good", "best", "well",
    "project", "projects", "talk", "mention", "list", "highlight", "relevant", "based",
    "looking", "seeking", "requirements", "required", "preferred", "responsibilities",
    "must", "nice", "plus", "able", "knowledge", "understanding", "familiarity",
    "ability", "hands", "end", "solid", "deep", "high", "low", "new", "one", "two",
    "system", "systems", "application", "applications", "software", "engineer",
    "engineering", "developer", "development", "solutions", "solution", "platform",
})

# Strict lexical synonyms ONLY (identical tech/concept; never conflates e.g. Java vs JavaScript).
_STRICT_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "java": ("java", "core java", "java 8", "java 11", "java 17", "java 21", "java 17/21", "java (17/21)", "java (17 / 21)"),
    "javascript": ("javascript", "js", "es6", "es6+"),
    "typescript": ("typescript", "ts"),
    "python": ("python", "python3", "python 3", "asyncio"),
    "rust": ("rust",),
    "spring boot": ("spring boot", "springboot"),
    "spring security": ("spring security",),
    "spring data jpa": ("spring data jpa", "spring data"),
    "hibernate": ("hibernate",),
    "jpa": ("jpa", "spring data jpa"),
    "junit": ("junit", "junit 5", "junit5"),
    "mockito": ("mockito",),
    "react": ("react", "react.js", "reactjs", "react 18", "react 19", "react 18/19"),
    "next.js": ("next.js", "nextjs"),
    "angular": ("angular", "angularjs"),
    "vue.js": ("vue", "vue.js", "vuejs"),
    "redux": ("redux", "redux toolkit", "redux.js"),
    "zustand": ("zustand",),
    "tanstack query": ("tanstack query", "react query"),
    "tailwind css": ("tailwind", "tailwind css", "tailwindcss"),
    "bootstrap": ("bootstrap", "bootstrap 5"),
    "node.js": ("node.js", "nodejs", "node"),
    "express.js": ("express.js", "expressjs", "express"),
    "nestjs": ("nestjs", "nest.js"),
    "fastapi": ("fastapi", "fast-api"),
    "pydantic": ("pydantic",),
    "sqlalchemy": ("sqlalchemy",),
    "graphql": ("graphql", "gql"),
    "grpc": ("grpc", "protobuf", "protocol buffers"),
    "rest api": ("rest", "rest api", "rest apis", "restful", "restful api", "restful apis", "restful web services"),
    "websockets": ("websocket", "websockets", "web sockets"),
    "sse": ("sse", "server-sent events", "server sent events"),
    "mfe": ("mfe", "mfes", "micro-frontend", "micro-frontends", "microfrontend", "microfrontends", "module federation", "webpack module federation"),
    "postgresql": ("postgresql", "postgres", "psql"),
    "mysql": ("mysql",),
    "mssql": ("mssql", "sql server", "microsoft sql server"),
    "mongodb": ("mongodb", "mongo"),
    "cassandra": ("cassandra", "apache cassandra"),
    "sqlite": ("sqlite", "sqlite3"),
    "sql": ("sql", "postgresql", "mysql", "mssql", "sqlite"),
    "redis": ("redis",),
    "redis streams": ("redis streams",),
    "qdrant": ("qdrant",),
    "faiss": ("faiss",),
    "pgvector": ("pgvector",),
    "pinecone": ("pinecone",),
    "docker": ("docker", "containerization", "containerized"),
    "kubernetes": ("kubernetes", "k8s"),
    "ci/cd": ("ci/cd", "cicd", "continuous integration", "continuous delivery", "continuous deployment"),
    "jenkins": ("jenkins",),
    "github actions": ("github actions",),
    "aws": ("aws", "amazon web services"),
    "gcp": ("gcp", "google cloud", "google cloud platform"),
    "snowflake": ("snowflake", "snowflake cortex"),
    "microservices": ("microservices", "microservice", "microservices architecture"),
    "distributed systems": ("distributed systems", "distributed"),
    "event-driven": ("event-driven", "event driven", "pub/sub"),
    "dlq": ("dlq", "dead-letter queue", "dead-letter queues", "dead letter queue", "dead letter queues"),
    "rbac": ("rbac", "role-based access control", "role based access control"),
    "oauth": ("oauth", "oauth 2.0", "oauth2", "google oauth 2.0"),
    "jwt": ("jwt", "json web token"),
    "oop": ("oop", "oops", "object-oriented programming", "object oriented programming"),
    "solid": ("solid", "solid principles"),
    "dsa": ("dsa", "data structures", "algorithms"),
    "system design": ("system design", "hld", "lld"),
    "hikaricp": ("hikaricp",),
    "concurrency": ("concurrency", "multithreading"),
    "llm": ("llm", "llms", "large language model", "large language models"),
    "genai": ("genai", "gen ai", "generative ai", "applied ai"),
    "agentic ai": ("agentic ai", "ai agents", "ai agent", "autonomous agents", "multi-agent", "agentic workflows"),
    "langchain": ("langchain",),
    "langgraph": ("langgraph",),
    "rag": ("rag", "retrieval-augmented generation", "retrieval augmented generation", "hybrid rag", "agentic rag", "multimodal rag", "graphrag"),
    "mcp": ("mcp", "model context protocol"),
    "google adk": ("google adk",),
    "claude agent sdk": ("claude agent sdk",),
    "llm-as-a-judge": ("llm-as-a-judge", "ai-as-a-judge", "llm as a judge", "ai as a judge"),
    "langsmith": ("langsmith",),
    "langfuse": ("langfuse",),
    "ragas": ("ragas",),
    "deepeval": ("deepeval",),
    "nl2sql": ("nl2sql", "text-to-sql", "natural language to sql"),
    "ocr": ("ocr", "tesseract", "rapidocr"),
    "vlm": ("vlm", "vlms", "vision-language model", "vision-language models"),
    "idp": ("idp", "intelligent document processing"),
    "voice ai": ("voice ai", "stt", "tts", "speech-to-text", "text-to-speech", "faster-whisper"),
    "pytorch": ("pytorch",),
    "hugging face": ("hugging face", "transformers"),
    "openai": ("openai", "gpt-4o", "gpt"),
    "claude": ("claude", "anthropic", "claude 3.5"),
    "gemini": ("gemini", "google genai"),
    "puppeteer": ("puppeteer", "browser automation", "web scraping"),
    "stripe": ("stripe", "stripe api"),
    "firebase": ("firebase",),
    "jest": ("jest", "react testing library"),
    "dpdp": ("dpdp", "dpdp act", "consent management"),
    "bm25": ("bm25", "tf-idf", "semantic cache", "semantic caching"),
}

# Build reverse alias -> canonical lookup for fast matching.
_ALIAS_TO_CANONICAL: Dict[str, str] = {}
for _canon, _aliases in _STRICT_SYNONYMS.items():
    _ALIAS_TO_CANONICAL[_canon] = _canon
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[_alias] = _canon

_FOLLOW_UP_RE = re.compile(
    r"^\s*(?:can you |could you |please )?(?:make it|shorter|longer|more detail|elaborate|expand|simplify|rephrase|rewrite|tell me more|what else|anything else|why\?|how\?|same|another one|one more)\b",
    re.IGNORECASE,
)

_PROJECTS_Q_RE = re.compile(
    r"\b(?:project|projects|built|build|portfolio|github|open[\s-]source|npm|side\s+project|personal\s+project|best\s+work|proudest|favorite\s+project|architecture|walk\s+me\s+through\s+(?:a|one|your)\s+(?:system|app|project)|example\s+of\s+(?:a|something))\b",
    re.IGNORECASE,
)

_SKILLS_Q_RE = re.compile(
    r"\b(?:skills?|tech\s+stack|stack|technologies|languages?|frameworks?|tools?|proficienc\w*|rate\s+your|strengths?\s+in|hands[\s-]on\s+with|familiar\s+with|do\s+you\s+know|experience\s+(?:with|in)\s+[a-z0-9+#.\-]+)\b",
    re.IGNORECASE,
)

_EXPERIENCE_Q_RE = re.compile(
    r"\b(?:experience|work\s+history|current\s+role|current\s+company|infosys|saral|previous\s+role|internship|responsibilit\w*|day[\s-]to[\s-]day|impact|achievements?\s+at|accomplish\w*|background|career|what\s+do\s+you\s+do|tell\s+me\s+about\s+your\s+work)\b",
    re.IGNORECASE,
)

_FACTUAL_Q_RE = re.compile(
    r"\b(?:ctc|salary|compensation|expected\s+(?:ctc|salary|pay)|current\s+(?:ctc|salary)|notice\s+period|joining|start\s+date|available|availability|location|relocat\w*|remote|hybrid|on[\s-]?site|email|phone|mobile|contact|number|linkedin|github\s+(?:url|link)|portfolio\s+(?:url|link)|leetcode|cgpa|gpa|degree|college|university|education|graduation|graduated|years?\s+of\s+experience|total\s+experience)\b",
    re.IGNORECASE,
)

_FIT_Q_RE = re.compile(
    r"\b(?:why\s+(?:should\s+we\s+hire|do\s+you\s+want|this\s+role|this\s+company|are\s+you\s+a\s+(?:good\s+)?fit)|about\s+yourself|introduce\s+yourself|pitch|cover\s+letter|stand\s+out|makes?\s+you|interest(?:ed)?\s+in\s+(?:this|the|our))\b",
    re.IGNORECASE,
)

MAX_PROFILE_CHARS = 13500
MAX_JD_CHARS = 5000

# Explicit per-section budgets (total comfortably <= MAX_PROFILE_CHARS so Projects NEVER vanish).
_SECTION_BUDGETS: Dict[str, Dict[str, int]] = {
    "projects": {
        "contact": 320, "summary": 700, "education": 240, "preferences": 280,
        "achievements": 500, "skills": 1600, "experience": 2400, "projects": 6200,
    },
    "skills": {
        "contact": 260, "summary": 650, "education": 220, "preferences": 260,
        "achievements": 500, "skills": 4500, "experience": 2500, "projects": 3200,
    },
    "experience": {
        "contact": 260, "summary": 800, "education": 240, "preferences": 260,
        "achievements": 650, "skills": 1800, "experience": 5500, "projects": 2700,
    },
    "factual": {
        "contact": 550, "summary": 900, "education": 380, "preferences": 450,
        "achievements": 1100, "skills": 1500, "experience": 2400, "projects": 2200,
    },
    "fit": {
        "contact": 280, "summary": 950, "education": 240, "preferences": 320,
        "achievements": 800, "skills": 2200, "experience": 4000, "projects": 3400,
    },
    "general": {
        "contact": 320, "summary": 850, "education": 260, "preferences": 320,
        "achievements": 700, "skills": 2200, "experience": 3900, "projects": 3600,
    },
}


def classify_question_type(question: str) -> str:
    """Classify a question into a context-budgeting category."""
    q = (question or "").strip()
    if not q:
        return "general"
    if _FACTUAL_Q_RE.search(q) and not _PROJECTS_Q_RE.search(q):
        return "factual"
    if _PROJECTS_Q_RE.search(q):
        return "projects"
    if _FIT_Q_RE.search(q):
        return "fit"
    if _SKILLS_Q_RE.search(q) and not _EXPERIENCE_Q_RE.search(q):
        return "skills"
    if _EXPERIENCE_Q_RE.search(q):
        return "experience"
    if _SKILLS_Q_RE.search(q):
        return "skills"
    return "general"


def _tokenize(text: str) -> Set[str]:
    if not text:
        return set()
    raw = re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())
    tokens: Set[str] = set()
    for tok in raw:
        cleaned = tok.strip(".-")
        if len(cleaned) < 2 or cleaned in _STOP_WORDS:
            continue
        if cleaned.isdigit():
            continue
        tokens.add(cleaned)
    return tokens


def _canonicalize_term(term: str) -> str:
    t = re.sub(r"\s+", " ", (term or "").lower().strip())
    if not t:
        return ""
    if t in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[t]
    no_parens = re.sub(r"\([^)]*\)", "", t).strip()
    if no_parens in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[no_parens]
    return t


def _term_in_text(haystack_low: str, term: str) -> bool:
    """Boundary-safe check supporting strict synonyms (never matches 'java' inside 'javascript')."""
    if not haystack_low or not term:
        return False
    canon = _canonicalize_term(term)
    aliases = _STRICT_SYNONYMS.get(canon)
    if aliases:
        return any(_contains_token(haystack_low, alias) for alias in aliases)
    t_low = term.lower().strip()
    if len(t_low) < 2:
        return False
    return _contains_token(haystack_low, t_low)


def _extract_canonical_terms_from_text(text: str) -> Set[str]:
    """Detect all known canonical technologies/concepts mentioned in free text."""
    if not text:
        return set()
    low = text.lower()
    found: Set[str] = set()
    for canon, aliases in _STRICT_SYNONYMS.items():
        if any(_contains_token(low, alias) for alias in aliases):
            found.add(canon)
    return found


def _split_sections(markdown: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
    current_key = "_preamble"
    buf: List[str] = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            if buf:
                sections[current_key] = "\n".join(buf).strip()
            current_key = stripped[3:].strip().lower()
            buf = []
        else:
            buf.append(line)
    if buf:
        sections[current_key] = "\n".join(buf).strip()
    return sections


def _split_subsections(section_text: str, marker: str = "### ") -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    cur_title = ""
    buf: List[str] = []
    for line in section_text.splitlines():
        if line.strip().startswith(marker):
            if cur_title:
                items.append((cur_title, "\n".join(buf).strip()))
            cur_title = line.strip()[len(marker):].strip()
            buf = []
        else:
            buf.append(line)
    if cur_title:
        items.append((cur_title, "\n".join(buf).strip()))
    return items


def _compact_block(text: str, max_chars: int) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[:max_chars]
    last_nl = clipped.rfind("\n")
    if last_nl >= max_chars * 0.55:
        return clipped[:last_nl].strip()
    last_sp = clipped.rfind(" ")
    if last_sp >= max_chars * 0.7:
        return clipped[:last_sp].strip()
    return clipped.strip()


def _extract_tech_line(body: str) -> str:
    for line in (body or "").splitlines():
        ls = line.strip()
        m = re.match(r"^\*\*tech(?:\s+stack)?:\*\*\s*(.+)$", ls, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _build_searchable_profile_evidence(sections: Dict[str, str]) -> str:
    """Only skills, experience, and projects count as verified evidence (NOT Target Roles/Preferences)."""
    evidence_parts: List[str] = []
    for key in ("professional summary", "core technical skills", "professional experience", "notable projects", "projects", "education", "achievements & recognition"):
        if key in sections:
            evidence_parts.append(sections[key])
    return "\n\n".join(evidence_parts).lower()


def _match_jd_skills_against_profile(
    processed_jd: Optional[Dict[str, Any]],
    sections: Dict[str, str],
) -> Tuple[List[str], List[str]]:
    """Split JD required/preferred skills into (verified_in_profile, not_found_in_profile)."""
    if not processed_jd:
        return [], []
    evidence_low = _build_searchable_profile_evidence(sections)
    if not evidence_low:
        return [], []

    raw_skills: List[str] = []
    for k in ("requiredSkills", "preferredSkills"):
        vals = processed_jd.get(k) or []
        if isinstance(vals, list):
            raw_skills.extend(str(v).strip() for v in vals if str(v).strip())

    seen: Set[str] = set()
    matched: List[str] = []
    missing: List[str] = []
    for skill in raw_skills:
        s_low = skill.lower()
        if s_low in seen:
            continue
        seen.add(s_low)
        # Skip overly long prose requirements so we only check real skills/tools
        if len(skill) > 55 or len(skill.split()) > 6:
            continue
        if _term_in_text(evidence_low, skill):
            matched.append(skill)
        else:
            missing.append(skill)

    return matched[:25], missing[:15]


def _build_weighted_query(
    question: str,
    jd_text: str,
    processed_jd: Optional[Dict[str, Any]],
    recent_history: Optional[List[Tuple[str, str]]],
) -> Dict[str, Any]:
    """Build weighted canonical tech terms and free-text tokens for accurate ranking."""
    is_follow_up = bool(_FOLLOW_UP_RE.match((question or "").strip()))
    q_text = question or ""
    if is_follow_up and recent_history:
        q_text = f"{q_text} {recent_history[-1][0]}"

    q_tokens = _tokenize(q_text)
    q_canon = _extract_canonical_terms_from_text(q_text)

    jd_req_canon: Set[str] = set()
    jd_pref_canon: Set[str] = set()
    jd_role_canon: Set[str] = set()
    jd_req_terms: Set[str] = set()
    jd_pref_terms: Set[str] = set()
    jd_tokens: Set[str] = set()

    if processed_jd:
        for s in processed_jd.get("requiredSkills") or []:
            s_str = str(s).strip()
            if not s_str:
                continue
            jd_req_terms.add(s_str.lower())
            canon = _canonicalize_term(s_str)
            if canon in _STRICT_SYNONYMS:
                jd_req_canon.add(canon)
            jd_req_canon |= _extract_canonical_terms_from_text(s_str)
            jd_tokens |= _tokenize(s_str)

        for s in processed_jd.get("preferredSkills") or []:
            s_str = str(s).strip()
            if not s_str:
                continue
            jd_pref_terms.add(s_str.lower())
            canon = _canonicalize_term(s_str)
            if canon in _STRICT_SYNONYMS:
                jd_pref_canon.add(canon)
            jd_pref_canon |= _extract_canonical_terms_from_text(s_str)
            jd_tokens |= _tokenize(s_str)

        role_domain_str = f"{processed_jd.get('role') or ''} {processed_jd.get('domain') or ''}"
        jd_role_canon = _extract_canonical_terms_from_text(role_domain_str)
        jd_tokens |= _tokenize(role_domain_str)
        for resp in processed_jd.get("responsibilities") or []:
            jd_tokens |= _tokenize(str(resp))

    if jd_text:
        jd_canon_text = _extract_canonical_terms_from_text(jd_text)
        # Only use prose canonical terms as preferred/supporting if we already have structured required skills;
        # otherwise promote them to required so legacy JDs without processed_jd still rank accurately.
        if jd_req_canon:
            jd_pref_canon |= jd_canon_text - jd_req_canon
        else:
            jd_req_canon |= jd_canon_text
        jd_tokens |= _tokenize(jd_text)

    # Strong track inference from JD (used only as a tie-breaker / boost when JD focuses on a clear stack).
    primary_canon = jd_req_canon | jd_role_canon
    is_java_jd = "java" in primary_canon or "spring boot" in primary_canon
    is_ai_jd = bool(
        primary_canon & {"langgraph", "langchain", "rag", "llm", "genai", "agentic ai", "mcp", "nl2sql", "idp", "vlm", "pytorch"}
    )
    is_mern_jd = bool(
        primary_canon & {"express.js", "nestjs", "node.js", "next.js", "react", "redux", "zustand", "mfe"}
    )

    # Avoid mislabeling "Java" JD with a tiny incidental "React" requirement as MERN.
    if "java" in jd_role_canon or "spring boot" in jd_role_canon:
        jd_track = "java"
    elif primary_canon & {"langgraph", "langchain", "rag", "agentic ai", "mcp"} or (
        is_ai_jd and not is_java_jd
    ):
        jd_track = "ai"
    elif is_java_jd and not is_ai_jd:
        jd_track = "java"
    elif is_mern_jd and not is_java_jd and not is_ai_jd:
        jd_track = "mern"
    else:
        jd_track = ""

    return {
        "has_jd": bool(jd_text.strip() or processed_jd),
        "q_tokens": q_tokens,
        "q_canon": q_canon,
        "jd_req_canon": jd_req_canon,
        "jd_pref_canon": jd_pref_canon - jd_req_canon,
        "jd_role_canon": jd_role_canon,
        "jd_req_terms": jd_req_terms,
        "jd_pref_terms": jd_pref_terms,
        "jd_tokens": jd_tokens - q_tokens,
        "jd_track": jd_track,
    }


def _score_entry(
    title: str,
    body: str,
    query: Dict[str, Any],
    *,
    is_project: bool = False,
) -> Tuple[float, List[str]]:
    """Score a profile block (project, experience item, or skill group) with boundary-safe matching."""
    title_low = (title or "").lower()
    tech_line = _extract_tech_line(body)
    tech_low = tech_line.lower()
    body_low = (body or "").lower()
    full_low = f"{title_low}\n{tech_low}\n{body_low}"

    score = 0.0
    matched_labels: List[str] = []
    seen_labels: Set[str] = set()

    def _add_label(lbl: str) -> None:
        key = lbl.lower()
        if key not in seen_labels:
            seen_labels.add(key)
            matched_labels.append(lbl)

    # 1. Explicit question canonical terms (highest priority!)
    for canon in query["q_canon"]:
        if _term_in_text(title_low, canon):
            score += 22.0
            _add_label(canon)
        elif _term_in_text(tech_low, canon):
            score += 18.0
            _add_label(canon)
        elif _term_in_text(body_low, canon):
            score += 10.0
            _add_label(canon)

    # 2. Explicit question free-text tokens (handles project names like "mira", "consent", "db wiki", "saral")
    for tok in query["q_tokens"]:
        if tok in _ALIAS_TO_CANONICAL:
            continue
        if _contains_token(title_low, tok):
            score += 20.0
        elif _contains_token(tech_low, tok):
            score += 6.0
        elif _contains_token(body_low, tok):
            score += 3.5

    # 3. JD required canonical skills (very strong for JD-specific selection!)
    for canon in query["jd_req_canon"]:
        if _term_in_text(title_low, canon):
            score += 12.0
            _add_label(canon)
        elif _term_in_text(tech_low, canon):
            score += 10.0
            _add_label(canon)
        elif _term_in_text(body_low, canon):
            score += 5.5
            _add_label(canon)

    # 4. JD role/domain canonical skills (e.g., role="Java Backend Engineer")
    for canon in query["jd_role_canon"]:
        if canon in query["jd_req_canon"]:
            continue
        if _term_in_text(title_low, canon) or _term_in_text(tech_low, canon):
            score += 9.0
            _add_label(canon)
        elif _term_in_text(body_low, canon):
            score += 4.5
            _add_label(canon)

    # 5. JD preferred canonical skills (supporting boost)
    for canon in query["jd_pref_canon"]:
        if _term_in_text(title_low, canon) or _term_in_text(tech_low, canon):
            score += 4.0
            _add_label(canon)
        elif _term_in_text(body_low, canon):
            score += 1.5
            _add_label(canon)

    # 6. Supporting JD free-text tokens (capped so verbose JDs don't swamp exact skill hits)
    tok_bonus = 0.0
    for tok in query["jd_tokens"]:
        if tok in _ALIAS_TO_CANONICAL:
            continue
        if _contains_token(title_low, tok):
            tok_bonus += 2.0
        elif _contains_token(tech_low, tok):
            tok_bonus += 1.2
        elif _contains_token(body_low, tok):
            tok_bonus += 0.4
    score += min(tok_bonus, 10.0)

    # 7. Track alignment boost when JD has a clear primary track and the question isn't targeting a different stack.
    jd_track = query["jd_track"]
    q_overrides_track = bool(query["q_canon"]) and not (query["q_canon"] & (query["jd_req_canon"] | query["jd_role_canon"]))
    if jd_track and not q_overrides_track:
        if jd_track == "java":
            has_java = _term_in_text(full_low, "java")
            has_spring = _term_in_text(full_low, "spring boot") or _term_in_text(full_low, "spring security") or _term_in_text(full_low, "spring data jpa")
            if has_java and has_spring:
                score += 28.0 if is_project else 24.0
            elif has_java:
                score += 14.0
        elif jd_track == "ai":
            ai_hits = sum(
                1 for k in ("langgraph", "langchain", "rag", "agentic ai", "mcp", "nl2sql", "idp", "vlm")
                if _term_in_text(tech_low or full_low, k)
            )
            score += min(ai_hits * 3.5, 14.0)
        elif jd_track == "mern":
            mern_hits = sum(
                1 for k in ("node.js", "express.js", "react", "typescript", "redux", "zustand", "websockets", "mfe")
                if _term_in_text(tech_low or full_low, k)
            )
            score += min(mern_hits * 2.5, 12.0)

    return score, matched_labels[:8]


def _render_ranked_items(
    items: List[Tuple[str, str]],
    query: Dict[str, Any],
    *,
    max_items: int,
    total_budget: int,
    is_project: bool = False,
    annotate_matches: bool = False,
) -> str:
    """Rank items in DESCENDING relevance order (best match first) within an explicit character budget."""
    if not items or total_budget <= 120:
        return ""

    scored = []
    for idx, (title, body) in enumerate(items):
        score, matched = _score_entry(title, body, query, is_project=is_project)
        scored.append((idx, score, title, body, matched))

    ranked = sorted(scored, key=lambda x: (-x[1], x[0]))

    # Keep top scoring items (plus fallbacks when there are few/no query matches)
    chosen = []
    for entry in ranked:
        if len(chosen) >= max_items:
            break
        if entry[1] > 0 or len(chosen) < min(max_items, 3):
            chosen.append(entry)

    if not chosen:
        return ""

    out_blocks: List[str] = []
    used = 0
    for pos, (_idx, score, title, body, matched) in enumerate(chosen):
        remaining = total_budget - used
        if remaining < 180 and out_blocks:
            break
        # Give the #1 best match more room than lower-ranked entries.
        share = 0.50 if pos == 0 and len(chosen) > 1 else (0.34 if pos == 1 else 0.25)
        item_cap = max(350, min(remaining - 60, int(total_budget * share)))
        if pos == 0 and len(chosen) == 1:
            item_cap = remaining - 60
        header = f"### {title}"
        if annotate_matches and query["has_jd"] and matched and score >= 5.0:
            header += f" [Matches JD: {', '.join(matched)}]"
        compact_body = _compact_block(body, max(160, item_cap - len(header) - 2))
        block = f"{header}\n{compact_body}"
        if out_blocks and used + len(block) + 2 > total_budget:
            continue
        out_blocks.append(block)
        used += len(block) + 2

    return "\n\n".join(out_blocks)


def _prioritize_skill_categories(
    skill_subs: List[Tuple[str, str]],
    query: Dict[str, Any],
    total_budget: int,
) -> str:
    """Rank skill categories and float JD-matching bullet lines to the top of each category."""
    if not skill_subs or total_budget <= 150:
        return ""

    scored = []
    for idx, (title, body) in enumerate(skill_subs):
        score, matched = _score_entry(title, body, query, is_project=False)
        scored.append((idx, score, title, body, matched))

    ranked = sorted(scored, key=lambda x: (-x[1], x[0]))
    match_terms = query["q_canon"] | query["jd_req_canon"] | query["jd_role_canon"] | query["jd_pref_canon"]

    out_blocks: List[str] = []
    used = 0
    for pos, (_idx, score, title, body, _matched) in enumerate(ranked):
        if pos >= 6:
            break
        remaining = total_budget - used
        if remaining < 180 and out_blocks:
            break

        # Float matching lines within large categories (e.g. AI/ML) so relevant skills aren't clipped.
        lines = [ln for ln in body.splitlines() if ln.strip()]
        if match_terms and len(lines) > 2:
            line_scores = []
            for li, ln in enumerate(lines):
                ln_low = ln.lower()
                hits = sum(1 for term in match_terms if _term_in_text(ln_low, term))
                line_scores.append((li, hits, ln))
            ordered_lines = [ln for _li, _h, ln in sorted(line_scores, key=lambda x: (-x[1], x[0]))]
            reordered_body = "\n".join(ordered_lines)
        else:
            reordered_body = body

        per_cat_cap = min(remaining - 40, 1100 if pos == 0 and score > 0 else 700)
        block = f"### {title}\n{_compact_block(reordered_body, max(120, per_cat_cap))}"
        if out_blocks and used + len(block) + 2 > total_budget:
            continue
        out_blocks.append(block)
        used += len(block) + 2

    return "\n\n".join(out_blocks)


def _build_experience_section(
    exp_text: str,
    query: Dict[str, Any],
    total_budget: int,
) -> str:
    """Include Infosys header + top JD-relevant subsystems + Saral Group in relevance order."""
    exp_subs = _split_subsections(exp_text, "### ")
    if not exp_subs:
        return _compact_block(exp_text, total_budget)

    infosys_tuple: Optional[Tuple[str, str]] = None
    other_tuples: List[Tuple[str, str]] = []
    for title, body in exp_subs:
        if "infosys" in title.lower():
            infosys_tuple = (title, body)
        else:
            other_tuples.append((title, body))

    parts: List[str] = []
    remaining = total_budget

    # Reserve compact space for Saral Group (internship) so full work history stays visible.
    other_budget = min(550, int(total_budget * 0.20)) if other_tuples else 0
    infosys_budget = total_budget - other_budget

    if infosys_tuple:
        inf_title, inf_body = infosys_tuple
        sub_parts = _split_subsections(inf_body, "#### ")
        intro_lines: List[str] = []
        for ln in inf_body.splitlines():
            if ln.strip().startswith("#### "):
                break
            intro_lines.append(ln)
        intro = _compact_block("\n".join(intro_lines).strip(), 320)
        sub_budget = max(300, infosys_budget - len(inf_title) - len(intro) - 20)
        rendered_subs = _render_ranked_items(
            sub_parts,
            query,
            max_items=3,
            total_budget=sub_budget,
            is_project=False,
            annotate_matches=True,
        )
        block = f"### {inf_title}\n{intro}"
        if rendered_subs:
            block += f"\n\n{rendered_subs}"
        parts.append(block)
        remaining -= len(block) + 2

    if other_tuples and remaining > 180:
        for title, body in other_tuples:
            sc, matched = _score_entry(title, body, query, is_project=False)
            header = f"### {title}"
            if query["has_jd"] and matched and sc >= 5.0:
                header += f" [Matches JD: {', '.join(matched)}]"
            block = f"{header}\n{_compact_block(body, max(160, min(other_budget, remaining) - len(header) - 4))}"
            parts.append(block)
            remaining -= len(block) + 2

    return "\n\n".join(parts)


def build_qa_profile_context(
    question: str,
    jd_text: str = "",
    processed_jd: Optional[Dict[str, Any]] = None,
    recent_history: List[Tuple[str, str]] | None = None,
) -> str:
    """Build a focused, strictly budgeted, JD-tailored candidate profile context for Q&A."""
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return "Candidate profile file is empty or unavailable."

    sections = _split_sections(profile_md)
    q_type = classify_question_type(question)
    budgets = _SECTION_BUDGETS.get(q_type, _SECTION_BUDGETS["general"])
    query = _build_weighted_query(question, jd_text, processed_jd, recent_history)

    parts: List[str] = ["# Candidate Profile: Dhiraj Karangale"]

    if "contact information" in sections:
        parts.append("## Contact\n" + _compact_block(sections["contact information"], budgets["contact"]))

    if "professional summary" in sections:
        parts.append("## Summary\n" + _compact_block(sections["professional summary"], budgets["summary"]))

    if "education" in sections:
        parts.append("## Education\n" + _compact_block(sections["education"], budgets["education"]))

    if "employment preferences" in sections:
        prefs = _compact_block(sections["employment preferences"], budgets["preferences"])
        prefs = prefs.replace("₹16,00,000 – ₹18,00,000 INR LPA (16 – 18 LPA)", "16 to 18 LPA")
        prefs = prefs.replace("INR LPA", "LPA")
        parts.append("## Preferences\n" + prefs)

    if "achievements & recognition" in sections:
        parts.append("## Achievements\n" + _compact_block(sections["achievements & recognition"], budgets["achievements"]))

    # Explicit JD-to-Profile Skill Grounding (ONLY when a JD is provided)
    if query["has_jd"] and processed_jd:
        matched_skills, missing_skills = _match_jd_skills_against_profile(processed_jd, sections)
        grounding_lines: List[str] = []
        if matched_skills:
            grounding_lines.append("Verified in profile (highlight these when relevant): " + ", ".join(matched_skills))
        if missing_skills:
            grounding_lines.append(
                "NOT found in profile (do NOT claim experience with these): " + ", ".join(missing_skills)
            )
        if grounding_lines:
            parts.append("## JD Skill Alignment\n" + "\n".join(grounding_lines))

    # Skills section (reordered by relevance + matching lines floated to top)
    if "core technical skills" in sections:
        skill_subs = _split_subsections(sections["core technical skills"], "### ")
        if skill_subs:
            skills_rendered = _prioritize_skill_categories(skill_subs, query, budgets["skills"])
            if skills_rendered:
                parts.append("## Relevant Skills\n" + skills_rendered)

    # Experience section (Infosys subsystems ranked best-first + Saral Group)
    if "professional experience" in sections:
        exp_rendered = _build_experience_section(
            sections["professional experience"],
            query,
            budgets["experience"],
        )
        if exp_rendered:
            parts.append("## Experience (ranked by relevance)\n" + exp_rendered)

    # Projects section (strictly budgeted so it is NEVER truncated off the prompt!)
    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        max_projs = 4 if q_type == "projects" else 3
        proj_rendered = _render_ranked_items(
            proj_subs,
            query,
            max_items=max_projs,
            total_budget=budgets["projects"],
            is_project=True,
            annotate_matches=True,
        )
        if proj_rendered:
            parts.append("## Projects (ranked by relevance)\n" + proj_rendered)

    combined = "\n\n".join(parts)
    if len(combined) > MAX_PROFILE_CHARS:
        return combined[:MAX_PROFILE_CHARS].rsplit("\n", 1)[0].strip()
    return combined


def trim_jd_for_prompt(jd_text: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= MAX_JD_CHARS:
        return cleaned
    return cleaned[:MAX_JD_CHARS].rsplit("\n", 1)[0].strip()

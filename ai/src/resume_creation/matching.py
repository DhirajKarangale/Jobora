import datetime
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from graphs.constants import (
    ELIGIBILITY_MODELS,
    _contains_token,
    _deterministic_clean_jd,
    _split_or_alternatives,
)
from graphs.experience import _extract_exp_years_range
from resume_creation.models import (
    ResumeMatchEvaluation,
    SHORTLISTING_RANK,
    normalize_shortlisting_chances,
)
from resume_creation.prompts import get_resume_matching_prompt
from utils.db import get_job
from utils.generic_llm import AllTokensExhaustedException, get_llm_response
from utils.latex_cleaner import _strip_latex
from utils.parser import extract_json
from utils.profile_parser import PROFILE_DIR, get_verified_resume_files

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
    "postgresql": ("postgresql", "postgres", "psql"),
    "mysql": ("mysql",),
    "mssql": ("mssql", "sql server", "microsoft sql server"),
    "mongodb": ("mongodb", "mongo"),
    "cassandra": ("cassandra", "apache cassandra"),
    "sqlite": ("sqlite", "sqlite3"),
    "kubernetes": ("kubernetes", "k8s"),
    "docker": ("docker", "containerization", "containers"),
    "ci/cd": ("ci/cd", "cicd", "continuous integration"),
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
    "ml": ("machine learning", "ml"),
    "c++": ("c++", "cpp"),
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
    ("qdrant", "faiss", "pgvector", "pinecone", "chroma", "chromadb", "weaviate", "milvus"),
    ("postgresql", "postgres", "mysql", "mssql", "sql server", "oracle", "sqlite", "mariadb"),
    ("mongodb", "dynamodb", "cassandra", "couchdb", "firestore"),
    ("aws", "gcp", "azure", "google cloud"),
    ("jenkins", "github actions", "gitlab ci", "circleci", "azure devops"),
    ("langgraph", "langchain", "llamaindex", "crewai", "autogen", "semantic kernel", "google adk", "claude agent sdk"),
    ("langsmith", "langfuse", "ragas", "deepeval", "arize", "braintrust"),
    ("openai", "anthropic", "claude", "gemini", "llama", "bedrock", "vertex ai", "snowflake cortex"),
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
    ("jwt", "oauth", "oauth 2.0", "oidc", "saml", "keycloak", "auth0", "spring security"),
    ("terraform", "pulumi", "cloudformation", "cdk", "ansible"),
    ("tesseract", "rapidocr", "paddleocr", "textract", "document ai"),
    ("faster-whisper", "whisper", "deepgram", "assemblyai"),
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
    "you", "our", "are", "using", "across", "into", "over", "work", "working",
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
}

_ALL_KNOWN_TECH_TOKENS: Set[str] = {
    tok
    for group in list(_STRICT_SYNONYMS.values()) + list(_ADJACENT_TECH_GROUPS)
    for tok in group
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
            s_mon = _parse_month_token(m.group("s_mon"), default=1)
            start_idx = s_yr * 12 + s_mon
            if m.group("present"):
                end_idx = ref_month_idx
            else:
                e_yr = int(m.group("e_yr"))
                has_explicit_end_mon = bool(m.group("e_mon"))
                has_explicit_start_mon = bool(m.group("s_mon"))
                default_end_mon = 1 if not has_explicit_start_mon and not has_explicit_end_mon else 12
                e_mon = _parse_month_token(m.group("e_mon"), default=default_end_mon)
                end_idx = min(e_yr * 12 + e_mon, ref_month_idx)

            if end_idx < start_idx or (end_idx - start_idx) > 360:
                continue

            role_context = f"{current_header} {s}".lower()
            is_intern = bool(re.search(r"\b(?:intern|internship|trainee|co-?op)\b", role_context))
            interval = (start_idx, end_idx)
            if is_intern:
                internship_intervals.append(interval)
            else:
                full_time_intervals.append(interval)

            roles_parsed.append(
                {
                    "role": current_header[:80] if current_header else s[:80],
                    "range": m.group(0).strip(),
                    "months": end_idx - start_idx,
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


def fetch_job_information_from_db(conn, job_id: str) -> Optional[Dict[str, Any]]:
    job = get_job(conn, job_id)
    if not job:
        return None
    return fetch_job_information(job)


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
    r"workflows?|pipelines?|architectures?|architecture|frameworks?|platforms?|services?|tools?|technologies)\b$",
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


def _match_version_plus(text_lower: str, term: str) -> bool:
    """Match 'Java 17+', 'Python 3.10+', 'Node 18+', 'React 18+' against equal-or-newer versions in resume."""
    m = _VERSION_PLUS_RE.match((term or "").strip().lower())
    if not m:
        return False
    base = m.group(1)
    req_major = int(m.group(2))
    req_minor = int(m.group(3) or 0)
    # Match "java 17", "java (17/21)", "java 17/21", "java 21", "node.js 20" etc.
    base_cands = _strict_candidates_for_term(base)
    for bc in base_cands:
        for vm in re.finditer(
            r"(?<![a-z0-9+#.])" + re.escape(bc) + r"\s*\(?(\d+(?:\.\d+)?)(?:\s*/\s*(\d+(?:\.\d+)?))*\)?",
            text_lower,
        ):
            for num_str in re.findall(r"\d+(?:\.\d+)?", vm.group(0)[len(bc):]):
                parts = num_str.split(".")
                maj = int(parts[0])
                min_v = int(parts[1]) if len(parts) > 1 else 0
                if (maj, min_v) >= (req_major, req_minor):
                    return True
    return False


def _term_present_in(text_lower: str, term: str, text_raw: str = "") -> bool:
    if not text_lower or not term:
        return False
    if _match_version_plus(text_lower, term):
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


def _classify_single_clause(
    clause: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
) -> Tuple[str, List[str]]:
    """Classify one non-OR skill clause into:
    'EXACT_EXP', 'EXACT_SKILLS', 'PARTIAL', 'ADJACENT', or 'MISSING'.
    Returns (status, adjacent_hits).
    """
    raw = re.sub(r"\s+", " ", (clause or "").strip().lower())
    if not raw:
        return "MISSING", []

    outer = re.sub(r"\([^)]*\)", "", raw).strip()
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
            return outer_status, []
        adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
        return ("ADJACENT", adj) if adj else ("MISSING", [])

    # Evaluate parenthetical items carefully:
    # - Disjunctive examples ("e.g. Qdrant, FAISS, Pinecone" / "A or B") -> 1 match suffices
    # - Conjunctive lists ("AWS, Kubernetes, Terraform") -> partial if only a subset matches
    paren_statuses: List[str] = []
    paren_adj: List[str] = []
    any_disjunctive = False

    for p_text in parens:
        p_low = p_text.strip().lower()
        is_disj = bool(
            re.search(r"\b(?:e\.g\.?|such\s+as|like|or)\b", p_low)
        )
        cleaned_p = re.sub(r"^(?:e\.g\.?|such\s+as|like|incl\.?|including)\s*:?\s*", "", p_low).strip()
        items = [it.strip() for it in re.split(r"[,;/]|\bor\b", cleaned_p) if len(it.strip()) >= 2]
        if not items:
            continue
        if is_disj:
            any_disjunctive = True

        item_hits_exp = 0
        item_hits_sk = 0
        item_adj_cnt = 0
        for it in items:
            if _term_present_in(exp_proj_lower, it, exp_proj_raw):
                item_hits_exp += 1
            elif _term_present_in(skills_lower, it, skills_raw) or _term_present_in(full_lower, it, full_raw):
                item_hits_sk += 1
            else:
                ah = _find_adjacent_hits(full_lower, it, full_raw)
                if ah:
                    item_adj_cnt += 1
                    paren_adj.extend(ah)

        total_exact = item_hits_exp + item_hits_sk
        if is_disj:
            if item_hits_exp > 0:
                paren_statuses.append("EXACT_EXP")
            elif item_hits_sk > 0:
                paren_statuses.append("EXACT_SKILLS")
            elif item_adj_cnt > 0:
                paren_statuses.append("ADJACENT")
            else:
                paren_statuses.append("MISSING")
        else:
            if total_exact == len(items):
                paren_statuses.append("EXACT_EXP" if item_hits_exp > 0 else "EXACT_SKILLS")
            elif total_exact > 0 or item_adj_cnt > 0:
                paren_statuses.append("PARTIAL")
            else:
                paren_statuses.append("MISSING")

    if not paren_statuses:
        if outer_status != "MISSING":
            return outer_status, []
        adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
        return ("ADJACENT", adj) if adj else ("MISSING", [])

    dedup_adj = sorted(set(paren_adj))[:4]
    if all(st == "EXACT_EXP" for st in paren_statuses):
        return "EXACT_EXP", []
    if all(st in ("EXACT_EXP", "EXACT_SKILLS") for st in paren_statuses):
        return ("EXACT_EXP" if "EXACT_EXP" in paren_statuses else "EXACT_SKILLS"), []
    if any(st in ("EXACT_EXP", "EXACT_SKILLS", "PARTIAL") for st in paren_statuses):
        return "PARTIAL", dedup_adj
    # Disjunctive examples without any match fall back to outer term if outer is explicitly present
    if any_disjunctive and outer_status != "MISSING":
        return "PARTIAL", dedup_adj
    if outer_status != "MISSING":
        return "PARTIAL", dedup_adj
    if dedup_adj:
        return "ADJACENT", dedup_adj
    adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
    return ("ADJACENT", adj) if adj else ("MISSING", [])


def _classify_skill_expression(
    skill_expr: str,
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str = "",
    exp_proj_raw: str = "",
    skills_raw: str = "",
) -> Tuple[str, List[str]]:
    expr_lower = re.sub(r"\s+", " ", str(skill_expr or "").strip().lower())
    if not expr_lower:
        return "MISSING", []

    rank = {"MISSING": 0, "ADJACENT": 1, "PARTIAL": 2, "EXACT_SKILLS": 3, "EXACT_EXP": 4}
    best_status = "MISSING"
    best_adj: List[str] = []

    for alt in _split_or_alternatives(expr_lower):
        status, adj = _classify_single_clause(
            alt,
            full_lower,
            exp_proj_lower,
            skills_lower,
            full_raw=full_raw,
            exp_proj_raw=exp_proj_raw,
            skills_raw=skills_raw,
        )
        if rank[status] > rank[best_status]:
            best_status = status
            best_adj = adj
        if best_status == "EXACT_EXP":
            break

    return best_status, best_adj


def _is_concrete_tech_requirement(expr: str) -> bool:
    """Return True if a skill expression names concrete technical skills/tools (not abstract soft fluff)."""
    s = str(expr or "").strip()
    if not s or _SOFT_PHRASE_RE.search(s):
        return False
    low = s.lower()
    if len(low.split()) <= 4:
        return True
    if any(_contains_token(low, tok) for tok in _ALL_KNOWN_TECH_TOKENS):
        return True
    if re.search(r"[+#.]|\d|\b[A-Z]{2,}\b", s):
        return True
    return False


def _extract_meaningful_terms(text: str) -> List[str]:
    low = (text or "").lower()
    pattern = r"(?<![a-z0-9+#.])(?:c\+\+|c#|\.net|[a-z][a-z0-9+#.-]{1,})(?![a-z0-9+#.])"
    terms = sorted(
        {
            tok.rstrip(".-")
            for tok in re.findall(pattern, low)
            if tok.rstrip(".-") not in _STOPWORDS and len(tok.rstrip(".-")) >= 2
        }
    )
    return terms


def _evaluate_experience_fit(resume_text: str, job_info: Dict[str, Any], reference_date: datetime.date) -> Dict[str, Any]:
    cand = estimate_resume_experience_years(resume_text, reference_date=reference_date)
    sd_for_exp = {
        "experience": job_info.get("experience"),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
    }
    raw_jd = str(job_info.get("description_text") or job_info.get("cleaned_description") or "")
    req_min, req_max, exp_source = _extract_exp_years_range(sd_for_exp, raw_text=raw_jd)

    # Supplementary fallback for unstructured JDs like "7+ years of native iOS development"
    if req_min is None and raw_jd:
        supp_pat = re.compile(
            r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:[a-z0-9+#./-]+\s+){0,3}"
            r"(?:experience|development|engineering)\b",
            re.IGNORECASE,
        )
        for sent in re.split(r"[\n.;!?]+", raw_jd[:8000]):
            sc = sent.strip()
            if not sc or re.search(r"\b(?:preferred|desired|bonus|plus|nice[\s-]*to[\s-]*have|founded|established|in\s+business)\b", sc, re.IGNORECASE):
                continue
            sm = supp_pat.search(sc)
            if sm:
                val = float(sm.group(1))
                if 0.0 < val <= 25.0:
                    req_min = val
                    exp_source = sm.group(0).strip()
                    break

    effective_years = cand["effective_years"]
    if req_min is not None and req_min > 0:
        ratio = round(min(2.0, effective_years / req_min), 3)
        gap_years = round(max(0.0, req_min - effective_years), 2)
        meets = effective_years >= req_min
    else:
        ratio = None
        gap_years = 0.0
        meets = None

    return {
        "candidate_full_time_years": cand["full_time_years"],
        "candidate_internship_years": cand["internship_years"],
        "candidate_total_years": cand["total_years"],
        "candidate_effective_years": effective_years,
        "required_min_years": req_min,
        "required_max_years": req_max,
        "experience_source": exp_source or job_info.get("experience") or "",
        "meets_experience": meets,
        "exp_ratio": ratio,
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

    def _partition(items: List[str]) -> Dict[str, Any]:
        in_exp: List[str] = []
        skills_only: List[str] = []
        partial: List[str] = []
        adjacent: List[Dict[str, Any]] = []
        missing: List[str] = []
        seen: Set[str] = set()
        concrete_total = 0
        concrete_score = 0.0

        for raw in items:
            s = str(raw or "").strip()
            key = s.lower()
            if not s or key in seen:
                continue
            seen.add(key)
            status, adj_hits = _classify_skill_expression(
                s,
                full_lower,
                exp_proj_lower,
                skills_lower,
                full_raw=full_raw,
                exp_proj_raw=exp_proj_raw,
                skills_raw=skills_raw,
            )
            is_concrete = _is_concrete_tech_requirement(s)
            if is_concrete:
                concrete_total += 1
            if status == "EXACT_EXP":
                in_exp.append(s)
                if is_concrete:
                    concrete_score += 1.0
            elif status == "EXACT_SKILLS":
                skills_only.append(s)
                if is_concrete:
                    concrete_score += 0.80
            elif status == "PARTIAL":
                partial.append(s)
                if is_concrete:
                    concrete_score += 0.45
            elif status == "ADJACENT":
                adjacent.append({"required": s, "adjacent_found": adj_hits})
                if is_concrete:
                    concrete_score += 0.30
            else:
                missing.append(s)

        exact_all = in_exp + skills_only
        total = len(exact_all) + len(partial) + len(adjacent) + len(missing)
        ratio = (
            (len(in_exp) * 1.0 + len(skills_only) * 0.80 + len(partial) * 0.45 + len(adjacent) * 0.30) / total
            if total > 0
            else None
        )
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

    resp_terms = _extract_meaningful_terms(resp_text)
    resp_ratio = (
        sum(1 for t in resp_terms if _term_present_in(full_lower, t, full_raw)) / len(resp_terms)
        if resp_terms
        else 0.5
    )

    exp_fit = _evaluate_experience_fit(resume_text, job_info, reference_date=ref)

    weights: List[float] = []
    scores: List[float] = []
    if core["ratio"] is not None:
        weights.append(0.55)
        scores.append(core["ratio"])
    if pref["ratio"] is not None:
        weights.append(0.10)
        scores.append(pref["ratio"])
    if sec["ratio"] is not None:
        weights.append(0.05)
        scores.append(sec["ratio"])
    if exp_fit["exp_ratio"] is not None:
        weights.append(0.15)
        scores.append(min(1.0, exp_fit["exp_ratio"]))
    weights.append(0.15)
    scores.append(resp_ratio)

    weighted_ratio = sum(w * s for w, s in zip(weights, scores)) / sum(weights)

    return {
        "reference_date": ref.isoformat(),
        "weighted_keyword_ratio": round(weighted_ratio, 3),
        "responsibility_term_ratio": round(resp_ratio, 3),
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
    return max(0.0, min(100.0, round(num, 1)))


def _invoke_json_with_retry(prompt: str, max_attempts: int = 2) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        try:
            req_prompt = (
                prompt
                if attempt == 1
                else prompt + "\n\nCRITICAL: Your previous output had invalid JSON syntax. Return strictly valid JSON with properly escaped characters and commas."
            )
            # Keep temperature=0.0 across retries for repeatable evaluations.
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
    """Clamp experience_years cleanly around deterministic YOE ratio and return (overall_cap, max_tier)."""
    exp_ratio = exp_fit.get("exp_ratio")
    req_min = exp_fit.get("required_min_years")
    cand_eff = exp_fit.get("candidate_effective_years")
    if exp_ratio is None or not req_min:
        return None, "VERY_HIGH"

    def _clamp_exp_dim(lo: float, hi: float) -> None:
        cur = dim_scores.get("experience_years", (lo + hi) / 2.0)
        if cur > hi:
            dim_scores["experience_years"] = hi
        elif cur < lo:
            dim_scores["experience_years"] = lo

    if exp_ratio < 0.35:
        _clamp_exp_dim(5.0, 22.0)
        applied_caps.append(f"severe_exp_gap({cand_eff}y<{req_min}y)")
        return 52.0, "LOW"
    if exp_ratio < 0.50:
        _clamp_exp_dim(25.0, 38.0)
        applied_caps.append(f"major_exp_gap({cand_eff}y<{req_min}y)")
        return 68.0, "MEDIUM"
    if exp_ratio < 0.60:
        _clamp_exp_dim(42.0, 52.0)
        applied_caps.append(f"significant_exp_gap({cand_eff}y<{req_min}y)")
        return 78.0, "MEDIUM"
    if exp_ratio < 0.75:
        _clamp_exp_dim(50.0, 62.0)
        applied_caps.append(f"moderate_exp_gap({cand_eff}y<{req_min}y)")
        return 82.0, "HIGH"
    if exp_ratio < 1.0:
        _clamp_exp_dim(68.0, 82.0)
        applied_caps.append(f"slight_exp_gap({cand_eff}y<{req_min}y)")
        return 94.0, "HIGH"
    return None, "VERY_HIGH"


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


def _reconcile_tier_with_score(score: float, max_tier: str, llm_tier: str) -> str:
    if score > 95.0:
        base_tier = "VERY_HIGH" if llm_tier == "VERY_HIGH" else "HIGH"
    elif score >= 80.0:
        base_tier = "HIGH"
    elif score >= 60.0:
        base_tier = "MEDIUM"
    else:
        base_tier = "LOW"

    # Never upgrade a harsher, well-justified LLM tier (e.g. LLM says LOW on 63% wrong-domain role).
    if SHORTLISTING_RANK.get(llm_tier, 2) < SHORTLISTING_RANK.get(base_tier, 2):
        base_tier = llm_tier
    return _downgrade_tier(base_tier, max_tier)


def _compute_fallback_evaluation(
    profile_name: str,
    job_info: Dict[str, Any],
    telemetry: Dict[str, Any],
    reason: str,
) -> ResumeMatchEvaluation:
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]
    applied_caps: List[str] = ["deterministic_fallback"]

    # Conservative deterministic fallback (never claims VERY_HIGH and applies real caps).
    score = min(80.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))
    max_tier = "HIGH"

    dim_scores = {
        "mandatory_skills": round((telemetry["required_strict_ratio"] or telemetry["weighted_keyword_ratio"]) * 100.0, 1),
        "experience_years": round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 70.0,
        "responsibilities_alignment": round(telemetry["responsibility_term_ratio"] * 100.0, 1),
    }

    exp_cap, exp_max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)
    if exp_cap is not None:
        score = min(score, exp_cap)
    max_tier = _downgrade_tier(max_tier, exp_max_tier)

    conc_total = telemetry["required_concrete_total"]
    conc_ratio = telemetry["required_concrete_ratio"]
    if conc_total >= 3 and conc_ratio is not None:
        if conc_ratio < 0.35:
            score = min(score, 48.0)
            max_tier = _downgrade_tier(max_tier, "LOW")
            applied_caps.append(f"low_concrete_mandatory({conc_ratio:.0%})")
        elif conc_ratio < 0.50:
            score = min(score, 60.0)
            max_tier = _downgrade_tier(max_tier, "LOW" if conc_ratio < 0.45 else "MEDIUM")
            applied_caps.append(f"partial_concrete_mandatory({conc_ratio:.0%})")
        elif conc_ratio < 0.70:
            score = min(score, 74.0)
            max_tier = _downgrade_tier(max_tier, "MEDIUM")
            applied_caps.append(f"missing_concrete_mandatory({conc_ratio:.0%})")

    chances = _reconcile_tier_with_score(score, max_tier, max_tier)
    missing_mand = list(telemetry["required_missing"])
    partial_list = list(telemetry["required_partial"]) + [
        f"{a['required']} (adjacent: {', '.join(a['adjacent_found'])})"
        for a in telemetry["required_adjacent"]
    ]
    gaps = []
    if missing_mand:
        gaps.append(f"Missing required skills: {', '.join(missing_mand[:8])}")
    if exp_fit.get("meets_experience") is False:
        gaps.append(
            f"Experience shortfall: {exp_fit['candidate_effective_years']}y evidenced vs {exp_fit['required_min_years']}y required"
        )

    return ResumeMatchEvaluation(
        matching_score=round(score, 1),
        shortlisting_chances=chances,
        matched_role=default_role,
        keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
        matched_keywords=telemetry["required_matched"] + telemetry["preferred_matched"],
        missing_keywords=missing_mand,
        strengths=[],
        gaps=gaps,
        improvement_suggestions=[f"Provide explicit evidence for: {', '.join(missing_mand[:8])}"] if missing_mand else [],
        summary=f"Deterministic fallback evaluation ({reason}). Score capped conservatively at {round(score, 1)}%.",
        partial_matches=partial_list,
        missing_mandatory=missing_mand,
        critical_blockers=gaps if chances == "LOW" else [],
        dimension_scores=dim_scores,
        experience_fit=exp_fit,
        raw_llm_score=None,
        applied_caps=applied_caps,
    )


def evaluate_resume_match(
    profile_name: str,
    resume_text: str,
    job_info: Dict[str, Any],
    reference_date: Optional[datetime.date] = None,
) -> ResumeMatchEvaluation:
    telemetry = compute_deterministic_keyword_overlap(resume_text, job_info, reference_date=reference_date)
    default_role = _derive_default_matched_role(profile_name, job_info)
    exp_fit = telemetry["experience_fit"]

    try:
        prompt = get_resume_matching_prompt(profile_name, resume_text, job_info, telemetry)
        llm_result = _invoke_json_with_retry(prompt, max_attempts=2)

        raw_llm_score_val = llm_result.get("overall_recruiter_score", llm_result.get("matching_score"))
        raw_llm_score = _clamp_score(raw_llm_score_val, 0.0) if raw_llm_score_val is not None else None
        llm_tier = normalize_shortlisting_chances(llm_result.get("shortlisting_chances"))
        matched_role = str(llm_result.get("matched_role") or "").strip()[:80] or default_role

        raw_dims = llm_result.get("dimension_scores") if isinstance(llm_result.get("dimension_scores"), dict) else {}
        has_structured_dims = bool(raw_dims) and any(k in raw_dims for k in DIMENSION_WEIGHTS)
        applied_caps: List[str] = []

        mand_assess = _parse_requirement_assessment(llm_result.get("mandatory_requirements"))
        pref_applicable_flag = llm_result.get("preferred_applicable", True)
        has_jd_preferred = bool(job_info.get("preferred_skills") or job_info.get("secondary_skills"))
        preferred_applicable = bool(pref_applicable_flag) or has_jd_preferred

        dim_scores: Dict[str, float] = {}
        if has_structured_dims:
            default_dim_map = {
                "mandatory_skills": round((telemetry["required_strict_ratio"] or telemetry["weighted_keyword_ratio"]) * 100.0, 1),
                "experience_years": round(min(1.0, exp_fit["exp_ratio"]) * 100.0, 1) if exp_fit["exp_ratio"] is not None else 70.0,
                "responsibilities_alignment": round(telemetry["responsibility_term_ratio"] * 100.0, 1),
                "projects_practical_depth": 50.0,
                "domain_knowledge": 50.0,
                "preferred_qualifications": 50.0,
                "required_qualifications": 70.0,
            }
            for dim_name in DIMENSION_WEIGHTS:
                dim_scores[dim_name] = _clamp_score(raw_dims.get(dim_name), default_dim_map[dim_name])

        # Reconcile mandatory_skills to stay tightly calibrated around the LLM's own requirement table
        # (prevents both upward inflation and panic under-scoring across repeated runs).
        if has_structured_dims and mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            mand_ref = mand_assess["ratio"] * 100.0
            mand_hi = round(min(100.0, mand_ref + 8.0), 1)
            mand_lo = round(max(0.0, mand_ref - 12.0), 1)
            if dim_scores["mandatory_skills"] > mand_hi:
                dim_scores["mandatory_skills"] = mand_hi
                applied_caps.append(f"mand_table_cap({mand_hi})")
            elif dim_scores["mandatory_skills"] < mand_lo and mand_assess["ratio"] >= 0.40:
                dim_scores["mandatory_skills"] = mand_lo
                applied_caps.append(f"mand_table_floor({mand_lo})")

        # Reconcile mandatory_skills against strict concrete tech coverage.
        conc_total = telemetry["required_concrete_total"]
        conc_ratio = telemetry["required_concrete_ratio"]
        if has_structured_dims and conc_total >= 3 and conc_ratio is not None:
            conc_dim_cap = round(min(100.0, conc_ratio * 100.0 + 10.0), 1)
            if dim_scores["mandatory_skills"] > conc_dim_cap:
                dim_scores["mandatory_skills"] = conc_dim_cap
                applied_caps.append(f"concrete_tech_dim_cap({conc_dim_cap})")

        # Reconcile preferred_qualifications when concrete preferred skills are listed.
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

        # Apply deterministic experience-years caps.
        exp_cap, exp_max_tier = _apply_experience_caps(dim_scores, exp_fit, applied_caps)

        # Compute authoritative weighted score from the reconciled dimensions.
        if has_structured_dims:
            score = _compute_weighted_score(dim_scores, preferred_applicable=preferred_applicable)
        else:
            score = raw_llm_score if raw_llm_score is not None else min(80.0, round(telemetry["weighted_keyword_ratio"] * 100.0, 1))
            applied_caps.append("no_dimension_scores")

        max_tier = exp_max_tier
        if exp_cap is not None:
            score = min(score, exp_cap)

        # Compute effective mandatory requirement ratio combining LLM table + strict concrete tech check.
        ratios: List[float] = []
        if mand_assess["total"] >= 2 and mand_assess["ratio"] is not None:
            ratios.append(mand_assess["ratio"])
        if conc_total >= 3 and conc_ratio is not None:
            ratios.append(min(1.0, conc_ratio + 0.10))
        effective_mand_ratio = min(ratios) if ratios else None

        if effective_mand_ratio is not None:
            if effective_mand_ratio < 0.35:
                score = min(score, 48.0)
                max_tier = _downgrade_tier(max_tier, "LOW")
                applied_caps.append(f"severe_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.50:
                score = min(score, 60.0)
                max_tier = _downgrade_tier(max_tier, "LOW" if effective_mand_ratio < 0.45 else "MEDIUM")
                applied_caps.append(f"major_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.70:
                score = min(score, 74.0)
                max_tier = _downgrade_tier(max_tier, "MEDIUM")
                applied_caps.append(f"moderate_mand_shortfall({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.85:
                score = min(score, 86.0)
                max_tier = _downgrade_tier(max_tier, "HIGH")
                applied_caps.append(f"minor_mand_gap({effective_mand_ratio:.0%})")
            elif effective_mand_ratio < 0.95:
                score = min(score, 94.0)
                max_tier = _downgrade_tier(max_tier, "HIGH")

        # Merge missing mandatory requirements & critical blockers.
        critical_blockers = _clean_str_list(llm_result.get("critical_blockers"))
        if exp_fit.get("exp_ratio") is not None and exp_fit["exp_ratio"] < 0.50:
            blocker_msg = (
                f"Experience gap: {exp_fit['candidate_effective_years']}y evidenced vs {exp_fit['required_min_years']}y required"
            )
            if not any("experience" in b.lower() for b in critical_blockers):
                critical_blockers.append(blocker_msg)

        if len(critical_blockers) >= 2:
            score = min(score, 60.0)
            max_tier = _downgrade_tier(max_tier, "LOW" if score < 55.0 else "MEDIUM")
            applied_caps.append(f"multiple_blockers({len(critical_blockers)})")
        elif len(critical_blockers) == 1:
            score = min(score, 79.0)
            max_tier = _downgrade_tier(max_tier, "MEDIUM")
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
            if score > 95.0:
                score = 94.0
                applied_caps.append("missing_mandatory_no_very_high")

        # Final shortlisting tier strictly reconciled with calibrated score & blockers.
        score = max(0.0, min(100.0, round(score, 1)))
        chances = _reconcile_tier_with_score(score, max_tier, llm_tier)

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
        gaps = _clean_str_list(llm_result.get("gaps"))
        suggestions = _clean_str_list(llm_result.get("improvement_suggestions"))
        summary = str(llm_result.get("summary") or "").strip()

        return ResumeMatchEvaluation(
            matching_score=score,
            shortlisting_chances=chances,
            matched_role=matched_role,
            keyword_coverage_ratio=telemetry["weighted_keyword_ratio"],
            matched_keywords=matched,
            missing_keywords=missing,
            strengths=strengths,
            gaps=gaps,
            improvement_suggestions=suggestions,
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
) -> Tuple[str, str, Dict[str, Any], ResumeMatchEvaluation]:
    latex_source = load_resume_latex(profile_name)
    plain_text = extract_resume_text_for_matching(latex_source)
    job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)
    evaluation = evaluate_resume_match(profile_name, plain_text, job_info)
    return latex_source, plain_text, job_info, evaluation

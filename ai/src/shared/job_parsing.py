from functools import lru_cache
import html
import re
import unicodedata
from typing import Any, Dict, List

STRUCTURING_MODELS = [
    "qwen2_5",
    "llama3_3_70b",
    "deepseek_v3",
    "llama3",
    "hermes",
    "deepseek_r1_distill_llama_8b",
    "qwen2_5_7b",
    "phi3_mini",
    "gemma_7b",
    "zephyr",
]

ELIGIBILITY_MODELS = [
    "qwen2_5",
    "llama3_3_70b",
    "deepseek_v3",
    "llama3",
    "deepseek_r1_distill_llama_8b",
    "hermes",
    "mistral",
    "qwen2_5_7b",
    "phi3_mini",
    "gemma_7b",
    "zephyr",
]

def get_valid_resumes() -> tuple:
    from profile_store import load_profile_bundle
    tracks = sorted(load_profile_bundle().tracks.tracks.values(), key=lambda t: t.priority)
    return tuple(t.id for t in tracks)


def get_valid_role_categories() -> tuple:
    return (*get_valid_resumes(), "OTHER")


def get_role_category_priority() -> Dict[str, int]:
    from profile_store import load_profile_bundle
    tracks = sorted(load_profile_bundle().tracks.tracks.values(), key=lambda t: t.priority)
    prios = {t.id: int(t.priority) for t in tracks}
    prios["OTHER"] = max(prios.values(), default=0) + 1
    return prios


# Legacy module-level aliases kept initialized dynamically from profile/rules/tracks.json.
# Internal callers should prefer get_valid_resumes() / get_valid_role_categories() / get_role_category_priority().
VALID_RESUMES = get_valid_resumes()
VALID_ROLE_CATEGORIES = get_valid_role_categories()
ROLE_CATEGORY_PRIORITY: Dict[str, int] = get_role_category_priority()
ELIGIBLE_VALUES = frozenset({"YES", "TRUE", "ELIGIBLE"})

_PLACEHOLDER_ROLES = {
    "",
    "not provided",
    "none",
    "null",
    "n/a",
    "na",
    "no response insights available yet",
    "use ai to assess how you fit",
}

_INTERCHANGEABLE_BACKEND_LANGS = {
    "java", "python", "c++", "c#", "go", "golang", "ruby", "scala", "kotlin", "c"
}
_INTERCHANGEABLE_FRONTEND_FRAMEWORKS = {
    "react", "react.js", "reactjs", "angular", "vue", "vue.js", "svelte", "next.js", "nextjs"
}
_INTERCHANGEABLE_CLOUDS = {"aws", "azure", "gcp", "google cloud"}
_INTERCHANGEABLE_DBS = {
    "postgresql", "postgres", "mysql", "oracle", "sql server", "mssql",
    "mongodb", "dynamodb", "cassandra",
}

_CANDIDATE_TITLE_TRACK_RE = re.compile(
    r"\b(?:java|spring(?:\s+boot)?|python|fastapi|node(?:\.js|js)?|express|nestjs|typescript|javascript|react(?:\.js|js)?|next\.js|nextjs|full[\s-]?stack|ai|genai|llm|agentic|rag)\b",
    re.IGNORECASE,
)

_FALSE_SUBSTRING_PREFIXES = (
    "salesforce", "servicenow", "shopify", "sharepoint", "apigee",
    "power bi", "power platform", "copilot studio", "databricks",
    "actian", "dynamics", "filemaker", "preevision", "uipath",
)

_TITLE_INCOMPATIBLE_PATTERNS = [
    r"\bphp\b",
    r"\blaravel\b",
    r"\bwordpress\b",
    r"\bdrupal\b",
    r"\bmagento\b",
    r"\b(?:dot\s*net|\.net|asp\.net)\b",
    r"(?<![a-z0-9])c#(?![a-z0-9])",
    r"\bruby(?:\s+on\s+rails)?\b",
    r"\bsalesforce\b",
    r"\bservicenow\b",
    r"\bshopify\b",
    r"\bsharepoint\b",
    r"\b(?:sap|abap)\b",
    r"\bfilemaker\b",
    r"\bpreevision\b",
    r"\bautosar\b",
    r"\bmaui\b",
    r"\bxamarin\b",
    r"\bflutter\b",
    r"\bios\b",
    r"\bswift\b",
    r"\bandroid\b",
    r"\bkotlin\b",
    r"(?<![a-z0-9])(?:c\+\+|cpp)(?![a-z0-9])",
    r"\bunity(?:3d)?\b",
    r"\bunreal(?:\s+engine)?\b",
    r"\bthree\.?js\b",
    r"\bwebgl\b",
    r"\bwebgpu\b",
    r"\bgodot\b",
    r"\bblender\b",
    r"\bavatar\b",
    r"\b3d\s+(?:engineer|developer|artist|avatar|graphics|rendering|animation)\b",
    r"\b(?:game|graphics|xr|ar/vr|vr|ar)\s+(?:developer|engineer|programmer)\b",
    r"\brobotics\s+(?:engineer|developer)\b",
    r"\bblockchain\s+(?:developer|engineer)\b",
    r"\bsolidity\b",
    r"\bweb3\b",
    r"\brpa\b",
    r"\buipath\b",
    r"\bdata\s+engineer(?:s)?\b",
    r"\bdevops\b",
    r"\b(?:qa\s+engineer|sdet|test\s+engineer)\b",
    r"\bpartner\s+solutions\s+specialist\b",
]

_NEGATION_PREFIX_RE = r"(?:\bno\s+|\bnot\s+|\bnon[-\s]+|\bexcluding\s+|\bwithout\s+|\bexcept\s+)$"
_PREFERRED_MARKER_RE = re.compile(
    r"\b(?:preferred|nice[\s-]*to[\s-]*have|good[\s-]*to[\s-]*have|bonus|optional|plus|desired|familiarity|exposure|advantage)\b",
    re.IGNORECASE,
)
_RAW_EXP_SKIP_SENTENCE_RE = re.compile(
    r"\b(?:preferred|desired|nice[\s-]*to[\s-]*have|bonus|plus|good[\s-]*to[\s-]*have|ideally|in\s+business|founded|established|history|serving|clients|customers|combined|equivalent|track\s+record)\b",
    re.IGNORECASE,
)
_STRICT_ARCHITECT_RE = re.compile(
    r"\b(?:enterprise|technical|principal|staff|chief|salesforce|erp)\s+architect\b",
    re.IGNORECASE,
)
_AI_CODING_TOOLS_RE = re.compile(
    r"\b(?:cursor|github\s+copilot|ai\s+coding\s+tools?|ai[- ]assisted\s+(?:coding|development|programming|engineering)|claude\s+code|openai\s+codex|windsurf|codeium|tabnine|copilot\s+studio|microsoft\s+copilot)\b",
    re.IGNORECASE,
)
_AI_BUZZWORD_RE = re.compile(
    r"\b(?:ai[- ]native|ai[- ]first|ai[- ]powered|ai[- ]driven|ai[- ]enabled|gen[- ]?ai[- ]native)\b",
    re.IGNORECASE,
)


def is_eligible_flag(val: Any) -> bool:
    """Return True if an eligibility value represents approval (case-insensitive)."""
    return str(val or "").strip().upper() in ELIGIBLE_VALUES


def _clean_portal_role(role: Any) -> str:
    if not role:
        return ""
    cleaned = str(role).strip()
    if cleaned.lower() in _PLACEHOLDER_ROLES:
        return ""
    return cleaned


def _deterministic_clean_jd(raw_text: str) -> str:
    """Losslessly clean HTML/unicode artifacts and whitespace without risking LLM truncation."""
    if not raw_text or not raw_text.strip():
        return ""
    text = html.unescape(raw_text)
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(?:p|div|li|h[1-6]|tr)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _clean_string_list(val: Any) -> List[str]:
    if not isinstance(val, list):
        return []
    seen = set()
    out = []
    for item in val:
        s = str(item or "").strip()
        key = s.lower()
        if s and key not in seen:
            seen.add(key)
            out.append(s)
    return out


@lru_cache(maxsize=8192)
def _compile_token_pattern(token: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9+#.])" + re.escape(token) + r"(?![a-z0-9+#]|\.[a-z0-9])")


def _contains_token(haystack: str, token: str) -> bool:
    """Check token presence with alphanumeric/+/#/. boundaries so 'java' != 'javascript' while allowing sentence-ending periods."""
    if not haystack or not token:
        return False
    return bool(_compile_token_pattern(token).search(haystack))


def _is_incompatible_domain(domain_str: str, rules_config: Dict[str, Any]) -> bool:
    if not domain_str:
        return False
    d_clean = domain_str.strip().lower()
    if not d_clean or d_clean == "not provided":
        return False
    incompatible = {d.strip().lower() for d in rules_config.get("incompatible_domains", [])}
    if d_clean in incompatible:
        return True
    for bad in incompatible:
        if bad in d_clean:
            return True
    return False


_ATOMIC_SLASH_COMPOUNDS: tuple = (
    "ci/cd",
    "ai/ml",
    "ui/ux",
    "html/css",
    "css/html",
    "tcp/ip",
    "i/o",
    "b2b/b2c",
    "pub/sub",
    "hld/lld",
    "pl/sql",
    "c/c++",
    "ar/vr",
)


def _split_outside_parens_or_slash(text: str) -> List[str]:
    """Split on top-level '/' or 'or' ONLY when outside (...) parentheses."""
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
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
            if ch == "/":
                seg = "".join(buf).strip()
                if seg:
                    parts.append(seg)
                buf = []
                i += 1
                continue
            m_or = re.match(r"^\s+\bor\b\s+", text[i:], flags=re.IGNORECASE)
            if m_or and buf and "".join(buf).strip():
                seg = "".join(buf).strip()
                if seg:
                    parts.append(seg)
                buf = []
                i += m_or.end()
                continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_or_alternatives(cs_clean: str) -> List[str]:
    if not cs_clean:
        return []
    if any(prefix in cs_clean for prefix in _FALSE_SUBSTRING_PREFIXES):
        return [cs_clean]

    protected = cs_clean
    placeholders: Dict[str, str] = {}
    for idx, comp in enumerate(_ATOMIC_SLASH_COMPOUNDS):
        parts_slash = [re.escape(p) for p in comp.split("/")]
        pat = r"(?<![a-z0-9+#.])" + r"\s*/\s*".join(parts_slash) + r"(?![a-z0-9+#.])"
        if re.search(pat, protected, flags=re.IGNORECASE):
            token = f"__atomic_{idx}__"
            placeholders[token] = comp
            protected = re.sub(pat, token, protected, flags=re.IGNORECASE)

    parts = _split_outside_parens_or_slash(protected)
    if placeholders:
        restored: List[str] = []
        for p in parts:
            for token, orig in placeholders.items():
                p = p.replace(token, orig)
            restored.append(p)
        parts = restored

    return parts if len(parts) > 1 else [cs_clean]


def _is_incompatible_skill(cs: str, incompatible_stacks: set) -> bool:
    cs_clean = re.sub(r"\s+", " ", cs.lower().strip())
    if cs_clean in incompatible_stacks:
        return True
    no_parens = re.sub(r"\([^)]*\)", "", cs_clean).strip()
    if no_parens in incompatible_stacks:
        return True
    for bad in incompatible_stacks:
        if len(bad) >= 2 and _contains_token(cs_clean, bad):
            return True
    return False


def _is_preferred_or_optional_skill(skill_str: str) -> bool:
    return bool(_PREFERRED_MARKER_RE.search(skill_str or ""))


def _strip_ai_noise(text: str) -> str:
    """Strip AI coding-tool mentions and generic company buzzwords so isolated words don't trigger AI classification."""
    cleaned = _AI_CODING_TOOLS_RE.sub(" ", text or "")
    cleaned = _AI_BUZZWORD_RE.sub(" ", cleaned)
    return cleaned

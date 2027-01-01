from collections import OrderedDict
import datetime
import hashlib
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from shared.job_parsing import _ATOMIC_SLASH_COMPOUNDS, _contains_token
from shared.experience import _extract_exp_years_range
from shared.role_classifier import classify_job_role
from agents.resume_optimization.storage import get_generated_resumes_dir
from shared.resume_analysis import (
    _ALL_KNOWN_TECH_TOKENS,
    _DATE_RANGE_RE,
    _RESP_PROSE_FLUFF,
    _STOPWORDS,
    _STRICT_SYNONYMS,
    _build_structured_diagnostics,
    _classify_skill_expression,
    _clean_str_list,
    _derive_default_matched_role,
    _evaluate_experience_fit,
    _extract_meaningful_terms,
    _is_concrete_tech_requirement,
    _parse_resume_sections,
    _score_skill_expression,
    _strict_candidates_for_term,
    _term_present_in,
    compute_deterministic_keyword_overlap,
    fetch_job_information,
)
from shared.resume_models import ResumeMatchEvaluation
from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    EVIDENCE_CREDIT,
    INCOMPLETE_JD_MATCH_CAP,
    MISSING_DEGREE_MATCH_CAP,
    MISSING_PHD_MATCH_CAP,
    PROBABILITY_CALIBRATION_STATUS,
    PROBABILITY_ESTIMATE_LABEL,
    PROBABILITY_LIMITATIONS,
    PROBABILITY_MODEL_VERSION,
    SCORING_VERSION,
    interpolate_mandatory_cap,
)
from agents.resume_matching.matcher import apply_resume_completeness_caps
from agents.resume_optimization.rules_validator import extract_pdf_text
from llm import AllTokensExhaustedException
from utils.profile_parser import get_canonical_resume_tracks, get_resume_track_specs

logger = logging.getLogger(__name__)

from profile_store import load_profile_bundle

def _get_reuse_thresholds() -> Tuple[float, float, float]:
    pol = load_profile_bundle().workflow_policies.reuse_thresholds
    return (
        float(pol.direct_reuse_threshold),
        float(pol.llm_shortlist_threshold),
        float(pol.llm_suitable_min_score),
    )


_REUSE_POL = load_profile_bundle().workflow_policies.reuse_thresholds
DIRECT_REUSE_THRESHOLD = float(_REUSE_POL.direct_reuse_threshold)
LLM_SHORTLIST_THRESHOLD = float(_REUSE_POL.llm_shortlist_threshold)
LLM_SUITABLE_MIN_SCORE = float(_REUSE_POL.llm_suitable_min_score)

_SECTION_NAMES = {
    "SKILLS",
    "WORK EXPERIENCE",
    "EXPERIENCE",
    "EMPLOYMENT",
    "WORK HISTORY",
    "EDUCATION",
    "ACHIEVEMENTS",
    "AWARDS",
    "CERTIFICATIONS",
    "PROJECTS",
}

_MANDATORY_LINE_CUE_RE = re.compile(
    r"\b(?:must\s+have|required|requirements?|qualifications?|mandatory|essential|"
    r"strong\s+(?:experience|proficiency|knowledge|background)|proficient\s+in|"
    r"expertise\s+in|hands[\s-]?on\s+(?:experience\s+)?(?:with|in)|core\s+(?:skills?|stack|tech)|"
    r"minimum\s+qualifications?)\b",
    re.IGNORECASE,
)

_PREFERRED_LINE_CUE_RE = re.compile(
    r"\b(?:preferred|nice[\s-]*to[\s-]*have|good[\s-]*to[\s-]*have|bonus|optional|plus|desired|"
    r"familiarity\s+with|exposure\s+to|advantageous)\b",
    re.IGNORECASE,
)

_BOILERPLATE_LINE_RE = re.compile(
    r"\b(?:equal\s+opportunity|eeo|without\s+regard\s+to|sexual\s+orientation|gender\s+identity|"
    r"veteran\s+status|disability\s+status|benefits\s+include|about\s+the\s+company|why\s+join\s+us|"
    r"we\s+are\s+an\s+equal)\b",
    re.IGNORECASE,
)

_NON_TECH_RESP_FLUFF: Set[str] = _STOPWORDS | _RESP_PROSE_FLUFF | {
    "ability", "across", "agile", "ambiguous", "articulate", "assist", "attitude",
    "autonomy", "business", "clean", "clear", "closely", "codebase", "collaborate",
    "collaboration", "communicate", "communication", "company", "complex", "constraints",
    "continuous", "contribute", "cross", "cross-functional", "culture", "customer",
    "customers", "daily", "deadlines", "deliver", "deliverables", "delivery",
    "demonstrated", "detail", "detailed", "direction", "diverse", "documentation",
    "driven", "dynamic", "effective", "effectively", "efficient", "efficiently",
    "emerging", "encourage", "engineering", "engineers", "ensure", "environment",
    "excellent", "existing", "fast", "fast-paced", "feedback", "flexibility",
    "focus", "focused", "following", "functional", "future", "goals", "growth",
    "guidance", "helping", "high-quality", "highest", "impact", "improve",
    "improvement", "independently", "industry", "innovative", "internal", "interpersonal",
    "issues", "iterate", "junior", "key", "large", "latest", "lead", "leadership",
    "learn", "learning", "level", "lifecycle", "long-term", "maintainable", "making",
    "manage", "management", "members", "mentor", "mentoring", "mindset", "mission",
    "modern", "multiple", "needs", "objectives", "operations", "opportunities",
    "organization", "outcomes", "own", "ownership", "pace", "partner", "passionate",
    "peers", "people", "practices", "proactive", "problems", "process", "processes",
    "product", "products", "projects", "quality", "quick", "quickly", "rapidly",
    "related", "requirements", "research", "results", "reviews", "roadmap", "robust",
    "scale", "self-starter", "senior", "share", "ship", "shipping", "skills",
    "software", "solve", "solving", "stakeholder", "stakeholders", "standards",
    "startup", "strategy", "strong", "success", "successful", "support", "supporting",
    "system", "systems", "tasks", "team", "teammates", "teams", "technical",
    "technology", "technologies", "thoughtful", "time", "timely", "together",
    "understand", "understanding", "users", "user", "various", "vision", "ways",
    "work", "working", "world-class", "write", "writing",
}

_DOMAIN_LEXICON: Tuple[str, ...] = (
    "agentic ai", "generative ai", "genai", "llm", "llms", "rag", "hybrid rag",
    "machine learning", "deep learning", "nlp", "computer vision", "voice ai",
    "speech-to-text", "text-to-speech", "ocr", "intelligent document processing",
    "document ai", "nl2sql", "text-to-sql", "mlops", "llmops", "forward deployed",
    "full-stack", "full stack", "frontend", "front-end", "backend", "back-end",
    "microservices", "distributed systems", "cloud-native", "cloud native",
    "system design", "event-driven", "real-time", "fintech", "payments",
    "banking", "healthcare", "e-commerce", "ecommerce", "edtech", "cybersecurity",
    "privacy", "compliance", "dpdp", "saas", "enterprise", "analytics",
    "telephony", "developer tooling", "platform engineering", "ai platform",
)

_ORC_CACHE: Dict[str, Any] = {"hash": None, "sorted_tokens": (), "canon_map": {}}


def _sync_reuse_taxonomies() -> Tuple[Tuple[str, ...], Dict[str, str]]:
    from shared.resume_analysis import _sync_skills_taxonomies
    import shared.resume_analysis as _ra
    bundle = load_profile_bundle()
    if _ORC_CACHE["hash"] != bundle.profile_hash or not _ORC_CACHE["sorted_tokens"]:
        _sync_skills_taxonomies()
        tokens = tuple(
            sorted(
                {tok for tok in _ra._ALL_KNOWN_TECH_TOKENS if len(tok) >= 2 and tok not in {"ai", "ml"}},
                key=lambda t: (-len(t), t),
            )
        )
        cmap = {
            syn: canon
            for canon, syns in _ra._STRICT_SYNONYMS.items()
            for syn in (canon, *syns)
        }
        _ORC_CACHE["hash"] = bundle.profile_hash
        _ORC_CACHE["sorted_tokens"] = tokens
        _ORC_CACHE["canon_map"] = cmap
    return _ORC_CACHE["sorted_tokens"], _ORC_CACHE["canon_map"]


# Legacy module-level aliases kept populated for existing callers.
_SORTED_KNOWN_TECH_TOKENS, _TOKEN_CANONICAL_MAP = _sync_reuse_taxonomies()

_PDF_TEXT_CACHE: "OrderedDict[str, Tuple[Tuple[int, int], int, str]]" = OrderedDict()
_RESUME_CTX_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_MAX_PDF_CACHE_ENTRIES = 2048


def _get_cached_resume_context(resume_text: str) -> Dict[str, Any]:
    """Return LRU-cached parsed sections and lowercase/raw slices for a normalized resume."""
    text = resume_text or ""
    key = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
    cached = _RESUME_CTX_CACHE.get(key)
    if cached is not None and cached.get("text_len") == len(text):
        _RESUME_CTX_CACHE.move_to_end(key)
        return cached

    sections = _parse_resume_sections(text)
    exp_proj_raw = f"{sections.get('experience', '')}\n{sections.get('projects', '')}\n{sections.get('achievements', '')}"
    skills_raw = sections.get("skills", "")
    ctx = {
        "text_len": len(text),
        "sections": sections,
        "full_raw": text,
        "full_lower": text.lower(),
        "exp_proj_raw": exp_proj_raw,
        "exp_proj_lower": exp_proj_raw.lower(),
        "skills_raw": skills_raw,
        "skills_lower": skills_raw.lower(),
    }
    _RESUME_CTX_CACHE[key] = ctx
    _RESUME_CTX_CACHE.move_to_end(key)
    while len(_RESUME_CTX_CACHE) > _MAX_PDF_CACHE_ENTRIES:
        _RESUME_CTX_CACHE.popitem(last=False)
    return ctx


@dataclass
class ExtractedJDKeywords:
    role: str
    domain: str
    role_category: str
    mandatory_keywords: List[str] = field(default_factory=list)
    title_tech_keywords: Set[str] = field(default_factory=set)
    preferred_keywords: List[str] = field(default_factory=list)
    secondary_keywords: List[str] = field(default_factory=list)
    responsibility_phrases: List[str] = field(default_factory=list)
    responsibility_terms: List[str] = field(default_factory=list)
    domain_keywords: List[str] = field(default_factory=list)
    education_requirements: List[str] = field(default_factory=list)
    required_min_exp_years: Optional[float] = None
    required_max_exp_years: Optional[float] = None


@dataclass
class OldResumeScore:
    resume_path: str
    filename: str
    headline: str
    keyword_match_score: float
    mandatory_score: float
    experience_score: float
    responsibilities_score: float
    domain_score: float
    preferred_score: float
    matched_keywords: List[str] = field(default_factory=list)
    partial_keywords: List[str] = field(default_factory=list)
    missing_keywords: List[str] = field(default_factory=list)
    missing_mandatory_concrete: List[str] = field(default_factory=list)
    applied_caps: List[str] = field(default_factory=list)
    normalized_text: str = ""
    page_count: int = 1
    telemetry: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OldResumeCheckResult:
    found: bool
    selected_resume_path: Optional[str] = None
    selection_mode: str = "NONE"
    keyword_match_score: float = 0.0
    evaluation: Optional[ResumeMatchEvaluation] = None
    extracted_jd: Optional[ExtractedJDKeywords] = None
    candidates_evaluated: int = 0
    shortlisted_count: int = 0
    llm_checked_count: int = 0
    best_rejected_score: float = 0.0
    candidate_scores: List[OldResumeScore] = field(default_factory=list)
    reason: str = ""


def _normalize_unicode_text(text: str) -> str:
    cleaned = str(text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\u2019", "'").replace("\u2018", "'")
    cleaned = cleaned.replace("\u201c", '"').replace("\u201d", '"')
    for dash_ch in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"):
        cleaned = cleaned.replace(dash_ch, "-")
    cleaned = cleaned.replace("\u00a0", " ")
    return cleaned


def _is_contact_line(line: str) -> bool:
    from profile_store import load_profile_bundle

    low = line.lower()
    portfolio = load_profile_bundle().identity.links.get("portfolio")
    portfolio_host = portfolio.display.lower().split("/")[0] if portfolio else ""
    return (
        "@" in low
        or "linkedin.com" in low
        or "github.com" in low
        or (bool(portfolio_host) and portfolio_host in low)
        or "netlify.app" in low
        or "github.io" in low
        or "http://" in low
        or "https://" in low
        or bool(re.search(r"(?:\+\d{1,3}[\s-]*)?(?:\(?\d{3,5}\)?[\s.-]*)\d{3,4}[\s.-]*\d{3,4}", low))
    )


def normalize_pdf_resume_text(raw_text: str) -> str:
    """Convert raw pypdf text into section-aware Markdown matching `extract_resume_text_for_matching`.

    Ensures `_parse_resume_sections`, `estimate_resume_experience_years`, and
    `compute_deterministic_keyword_overlap` handle PDF resumes identically to LaTeX resumes.
    """
    cleaned = _normalize_unicode_text(raw_text)
    raw_lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
    lines = [ln for ln in raw_lines if ln]
    if not lines:
        return ""

    out_lines: List[str] = []
    current_section = "HEADER"
    pending_header_lines: List[str] = []

    def _flush_header_lines() -> None:
        if not pending_header_lines:
            return
        from profile_store import load_profile_bundle

        _name_parts = load_profile_bundle().identity.display_name.split()
        _name_re = re.compile(r"^" + r"\s+".join(re.escape(p) for p in _name_parts) + r"\b", re.IGNORECASE)
        headline_parts: List[str] = []
        for idx, h_line in enumerate(pending_header_lines):
            if _is_contact_line(h_line):
                continue
            stripped_name = _name_re.sub("", h_line).strip(" -|:,")
            # Also drop an isolated top-most candidate name line (2-3 plain capitalized words)
            if (
                idx == 0
                and stripped_name == h_line.strip(" -|:,")
                and len(stripped_name.split()) <= 3
                and not any(ch in stripped_name for ch in ("|", "-", "/", "+", "&"))
                and all(w[0].isupper() for w in stripped_name.split() if w)
            ):
                continue
            if stripped_name:
                headline_parts.append(stripped_name)
        if headline_parts:
            out_lines.append(f"Headline: {' - '.join(headline_parts)}")
        pending_header_lines.clear()

    for line in lines:
        upper = line.upper()
        if upper in _SECTION_NAMES:
            if current_section == "HEADER":
                _flush_header_lines()
            if upper in ("EXPERIENCE", "EMPLOYMENT", "WORK HISTORY"):
                canonical_sec = "WORK EXPERIENCE"
            elif upper in ("AWARDS", "CERTIFICATIONS"):
                canonical_sec = "ACHIEVEMENTS"
            else:
                canonical_sec = upper
            current_section = canonical_sec
            out_lines.append(f"## {canonical_sec}")
            continue

        if current_section == "HEADER":
            pending_header_lines.append(line)
            continue

        is_bullet = line.startswith(("\u2022", "- ", "* "))
        if is_bullet:
            bullet_body = re.sub(r"^[\u2022\-*]\s*", "", line).strip()
            if bullet_body:
                out_lines.append(f"- {bullet_body}")
            continue

        if current_section == "SKILLS":
            starts_new_skill_row = bool(re.match(r"^[A-Za-z][A-Za-z0-9 &/+()\-]{1,36}:\s", line))
            if starts_new_skill_row or not out_lines or out_lines[-1].startswith("## "):
                out_lines.append(f"- {line}")
            else:
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            continue

        if current_section == "WORK EXPERIENCE":
            if line.lower().startswith("summary:"):
                out_lines.append(line)
            elif (
                out_lines
                and out_lines[-1].startswith("### ")
                and not _DATE_RANGE_RE.search(out_lines[-1])
                and _DATE_RANGE_RE.search(line)
            ):
                # Merge wrapped company/date sub-line into its role header
                out_lines[-1] = f"{out_lines[-1]} | {line}".strip()
            elif _DATE_RANGE_RE.search(line) or (
                out_lines and out_lines[-1].startswith("## ")
            ):
                out_lines.append(f"### {line}")
            elif out_lines and out_lines[-1].startswith("- "):
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            elif out_lines and out_lines[-1].lower().startswith("summary:") and not out_lines[-1].endswith("."):
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            else:
                out_lines.append(line)
            continue

        if current_section == "PROJECTS":
            if line.lower().startswith("summary:"):
                out_lines.append(line)
            elif re.search(r"\(\d{4}\)\s*-", line):
                out_lines.append(f"### {line}")
            elif out_lines and out_lines[-1].startswith("### ") and not line.lower().startswith("summary:"):
                # Unwrap wrapped project tech stack header continuation
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            elif out_lines and out_lines[-1].startswith("- "):
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            elif out_lines and out_lines[-1].lower().startswith("summary:") and not out_lines[-1].endswith("."):
                out_lines[-1] = f"{out_lines[-1]} {line}".strip()
            else:
                out_lines.append(f"### {line}")
            continue

        # ACHIEVEMENTS / EDUCATION / OTHER
        if out_lines and out_lines[-1].startswith("- "):
            out_lines[-1] = f"{out_lines[-1]} {line}".strip()
        else:
            out_lines.append(line)

    if current_section == "HEADER":
        _flush_header_lines()

    return "\n".join(out_lines).strip()


def load_pdf_resume_text(pdf_path: str) -> Tuple[int, str]:
    """Extract and normalize text from a PDF resume, cached by (abs_path, mtime_ns, size)."""
    abs_path = os.path.abspath(pdf_path)
    st = os.stat(abs_path)
    sig = (st.st_mtime_ns, st.st_size)

    cached = _PDF_TEXT_CACHE.get(abs_path)
    if cached and cached[0] == sig:
        _PDF_TEXT_CACHE.move_to_end(abs_path)
        return cached[1], cached[2]

    page_count, raw_text = extract_pdf_text(abs_path)
    normalized = normalize_pdf_resume_text(raw_text)

    _PDF_TEXT_CACHE[abs_path] = (sig, page_count, normalized)
    _PDF_TEXT_CACHE.move_to_end(abs_path)
    while len(_PDF_TEXT_CACHE) > _MAX_PDF_CACHE_ENTRIES:
        _PDF_TEXT_CACHE.popitem(last=False)
    return page_count, normalized


def _extract_headline_from_normalized(normalized_text: str) -> str:
    for line in (normalized_text or "").splitlines():
        s = line.strip()
        if s.lower().startswith("headline:"):
            return s.split(":", 1)[1].strip()
        if s.startswith("## "):
            break
    return ""


def scan_generated_resumes(resumes_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """Scan all valid 1-page PDF resumes in the generated resumes directory."""
    target_dir = get_generated_resumes_dir(resumes_dir)
    if not os.path.isdir(target_dir):
        return []

    records: List[Dict[str, Any]] = []
    for entry in sorted(os.listdir(target_dir)):
        if entry.startswith(".") or not entry.lower().endswith(".pdf"):
            continue
        full_path = os.path.abspath(os.path.join(target_dir, entry))
        if not os.path.isfile(full_path):
            continue
        try:
            page_count, normalized_text = load_pdf_resume_text(full_path)
        except Exception as err:
            logger.warning("[OldResumeCheck] Skipping unreadable PDF '%s': %s", full_path, err)
            continue

        if page_count != 1 or len(normalized_text.strip()) < 400:
            logger.debug(
                "[OldResumeCheck] Skipping '%s' (pages=%d, len=%d).",
                entry,
                page_count,
                len(normalized_text.strip()),
            )
            continue

        norm_low = normalized_text.lower()
        if "'text':" in norm_low or '"text":' in norm_low or "{'text'" in norm_low:
            logger.warning("[OldResumeCheck] Skipping corrupted resume with serialized dict artifact: '%s'.", entry)
            continue

        records.append(
            {
                "path": full_path,
                "filename": entry,
                "page_count": page_count,
                "normalized_text": normalized_text,
                "headline": _extract_headline_from_normalized(normalized_text),
            }
        )
    return records


def _expand_covered_skill_keys(skill_exprs: List[str]) -> Set[str]:
    """Collect normalized keys and strict synonyms already represented in a skill list."""
    covered: Set[str] = set()
    for expr in skill_exprs:
        s = re.sub(r"\s+", " ", str(expr or "").strip().lower())
        if not s:
            continue
        covered.add(s)
        covered.update(_strict_candidates_for_term(s))
        no_parens = re.sub(r"\([^)]*\)", "", s).strip()
        if no_parens:
            covered.add(no_parens)
            covered.update(_strict_candidates_for_term(no_parens))
        sorted_tokens, _ = _sync_reuse_taxonomies()
        for tok in sorted_tokens:
            if _term_present_in(s, tok, expr):
                covered.add(tok)
                covered.update(_strict_candidates_for_term(tok))
    return covered


def _exact_token_match_in_text(text_lower: str, tok: str, text_raw: str) -> bool:
    if tok == "go":
        return bool(
            re.search(
                r"(?<![A-Za-z0-9+#.-])(?:Go|GO)(?![A-Za-z0-9+#-]|\.[A-Za-z0-9])(?!\s+(?:live|to|through|ahead|back)\b)",
                text_raw,
            )
        )
    if tok == "react":
        scrubbed = re.sub(r"\bReAct\b", " ", text_raw)
        return _contains_token(scrubbed.lower(), "react")
    return _contains_token(text_lower, tok)


def _extract_tech_tokens_from_text(text: str) -> List[str]:
    if not text or not text.strip():
        return []
    low = text.lower()
    found: List[str] = []
    seen_groups: Set[str] = set()
    sorted_tokens, canon_map = _sync_reuse_taxonomies()
    for tok in sorted_tokens:
        if tok in seen_groups:
            continue
        if _exact_token_match_in_text(low, tok, text):
            canonical = tok if tok in _STRICT_SYNONYMS else canon_map.get(tok, tok)
            cands = _strict_candidates_for_term(canonical)
            if not (cands & seen_groups):
                found.append(canonical)
                seen_groups.update(cands)
    return found


def _extract_domain_keywords(role: str, domain: str, responsibilities: List[str], desc_text: str) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()

    def _add(term: str) -> None:
        clean = re.sub(r"\s+", " ", str(term or "").strip())
        key = clean.lower()
        if not clean or key in ("not provided", "none", "n/a", "general software engineering") or key in seen:
            return
        seen.add(key)
        out.append(clean)

    dom_clean = re.sub(r"\s+", " ", str(domain or "").strip())
    if dom_clean and dom_clean.lower() not in ("not provided", "none", "n/a"):
        for part in re.split(r"[/,|&]+", dom_clean):
            p = part.strip()
            p_core = re.sub(r"\b(?:engineering|development)\b", "", p, flags=re.IGNORECASE).strip()
            if p_core and len(p_core) >= 2 and p_core.lower() != "general software":
                _add(p_core)

    probe_text = f"{role}\n{dom_clean}\n" + "\n".join(responsibilities) + "\n" + desc_text[:3000]
    probe_low = probe_text.lower()
    for dom_kw in _DOMAIN_LEXICON:
        if _term_present_in(probe_low, dom_kw, probe_text):
            _add(dom_kw)
    return out


def _extract_education_requirements(education_str: str) -> List[str]:
    low = str(education_str or "").lower().strip()
    if not low or low in ("not provided", "none", "n/a"):
        return []
    reqs: List[str] = []
    if re.search(r"\b(?:bachelor|b\.?e\.?|b\.?tech|b\.?s\.?|undergraduate|graduate)\b", low):
        reqs.append("bachelor")
    if re.search(r"\b(?:computer\s+science|computer\s+engineering|software\s+engineering|information\s+technology|\bcs\b|\bit\b)\b", low):
        reqs.append("computer engineering")
    if re.search(r"\b(?:master|m\.?s\.?|m\.?tech|postgraduate)\b", low):
        reqs.append("master")
    if re.search(r"\b(?:ph\.?d|doctorate)\b", low):
        reqs.append("phd")
    return reqs


def _extract_resp_engineering_terms(text: str) -> List[str]:
    terms = _extract_meaningful_terms(text)
    filtered = [t for t in terms if t not in _NON_TECH_RESP_FLUFF and len(t) >= 2]
    # Also capture explicit multi-word known tech tokens appearing in responsibility text
    for tok in _extract_tech_tokens_from_text(text):
        if tok not in filtered:
            filtered.append(tok)
    return sorted(set(filtered))


def _line_has_non_atomic_or(line_lower: str) -> bool:
    """Detect real A/B alternatives without being tricked by 'CI/CD', 'AI/ML', 'HTML/CSS', etc."""
    scrubbed = line_lower
    for comp in _ATOMIC_SLASH_COMPOUNDS:
        scrubbed = scrubbed.replace(comp, " ")
    return bool(re.search(r"/|\bor\b", scrubbed))


def _token_in_or_choice(line_lower: str, tok_cands: Set[str]) -> bool:
    """Return True only when a token appears specifically as one side of an 'A or B' / 'A / B' pair."""
    scrubbed = line_lower
    for comp in _ATOMIC_SLASH_COMPOUNDS:
        scrubbed = scrubbed.replace(comp, " ")
    for m in re.finditer(r"([a-z0-9+#.-]+)\s*(?:/|\bor\b)\s*([a-z0-9+#.-]+)", scrubbed):
        left, right = m.group(1), m.group(2)
        if left in tok_cands or right in tok_cands:
            return True
    return False


def extract_jd_keywords(job_info: Dict[str, Any]) -> ExtractedJDKeywords:
    """Extract importance-tiered keywords and requirements from the target job description."""
    role = str(job_info.get("role") or "").strip()
    domain = str(job_info.get("domain") or "").strip()
    desc_text = str(
        job_info.get("description_text")
        or job_info.get("cleaned_description")
        or job_info.get("raw_description")
        or ""
    ).strip()

    sd = dict(job_info.get("structured_data") or {})
    if not sd:
        sd = {
            "role": role,
            "domain": domain,
            "required_core_skills": list(job_info.get("required_core_skills") or []),
            "preferred_skills": list(job_info.get("preferred_skills") or []),
            "secondary_skills": list(job_info.get("secondary_skills") or []),
            "responsibilities": list(job_info.get("responsibilities") or []),
            "experience": job_info.get("experience"),
            "required_min_exp_years": job_info.get("required_min_exp_years"),
            "required_max_exp_years": job_info.get("required_max_exp_years"),
        }

    role_info = classify_job_role(sd, job_role=role, raw_text=desc_text)
    role_category = str(role_info.get("category") or "OTHER")

    mandatory = _clean_str_list(job_info.get("required_core_skills") or [])
    preferred = _clean_str_list(job_info.get("preferred_skills") or [])
    secondary = _clean_str_list(job_info.get("secondary_skills") or [])
    responsibilities = _clean_str_list(job_info.get("responsibilities") or [])

    covered_mand = _expand_covered_skill_keys(mandatory)
    covered_all = covered_mand | _expand_covered_skill_keys(preferred) | _expand_covered_skill_keys(secondary)

    # Concrete tech tokens explicitly named in the job title are core requirements
    clean_title = re.sub(
        r"\([^)]*(?:pref|preferred|optional|plus|bonus|nice\s*to\s*have)[^)]*\)",
        " ",
        role,
        flags=re.IGNORECASE,
    )
    title_tech = _extract_tech_tokens_from_text(clean_title)
    title_tech_set: Set[str] = set()
    for tok in title_tech:
        title_tech_set.update(_strict_candidates_for_term(tok))
        if not (_strict_candidates_for_term(tok) & covered_mand):
            mandatory.append(tok)
            covered_mand.update(_strict_candidates_for_term(tok))
            covered_all.update(_strict_candidates_for_term(tok))

    # Extract supplemental keywords with multi-line section header tracking
    active_section: Optional[str] = None
    had_initial_mand = bool(mandatory)
    prose_lines = [ln.strip() for ln in re.split(r"[\n;]+", desc_text[:10000]) if ln.strip()]
    for line in prose_lines:
        if _BOILERPLATE_LINE_RE.search(line):
            continue
        line_low = line.lower()
        is_pref_line = bool(_PREFERRED_LINE_CUE_RE.search(line))
        is_mand_line = bool(_MANDATORY_LINE_CUE_RE.search(line)) and not is_pref_line
        is_resp_heading = bool(re.match(r"^(?:responsibilities|what\s+you(?:'ll|\s+will)\s+do|your\s+role)\s*:?$", line_low))

        # Track section headings spanning subsequent bullet lines
        is_heading_only = line.endswith(":") and len(line.split()) <= 6
        if is_pref_line and (is_heading_only or ":" in line[:35]):
            active_section = "PREFERRED"
        elif is_mand_line and (is_heading_only or ":" in line[:35]):
            active_section = "MANDATORY"
        elif is_resp_heading:
            active_section = "RESPONSIBILITIES"

        effective_pref = is_pref_line or (active_section == "PREFERRED" and not is_mand_line)
        effective_mand = is_mand_line or (active_section == "MANDATORY" and not effective_pref)
        line_allows_unscoped_mand = effective_mand or (not had_initial_mand and not effective_pref and active_section != "RESPONSIBILITIES")
        line_has_or = _line_has_non_atomic_or(line_low)

        for tok in _extract_tech_tokens_from_text(line):
            cands = _strict_candidates_for_term(tok)
            if cands & covered_all:
                continue
            pos = line_low.find(tok)
            if pos != -1 and re.search(
                r"(?:\bno\s+|\bnot\s+|\bnon[-\s]+|\bexcluding\s+|\bwithout\s+)$",
                line_low[:pos],
            ):
                continue
            in_or_choice = line_has_or and _token_in_or_choice(line_low, cands)
            if line_allows_unscoped_mand and not in_or_choice:
                mandatory.append(tok)
                covered_mand.update(cands)
                covered_all.update(cands)
            elif effective_pref or in_or_choice:
                preferred.append(tok)
                covered_all.update(cands)

        if effective_mand:
            had_initial_mand = True

    if not responsibilities and desc_text:
        for sent in re.split(r"[\n.;]+", desc_text[:6000]):
            sc = sent.strip()
            if len(sc) < 25 or _BOILERPLATE_LINE_RE.search(sc):
                continue
            if re.match(
                r"^(?:build|design|develop|architect|implement|create|lead|own|optimize|scale|deploy|integrate|maintain)\b",
                sc,
                re.IGNORECASE,
            ):
                responsibilities.append(sc)
                if len(responsibilities) >= 8:
                    break

    resp_blob = " ".join([role] + responsibilities) if responsibilities else desc_text[:3000]
    resp_terms = _extract_resp_engineering_terms(resp_blob)
    domain_keywords = _extract_domain_keywords(role, domain, responsibilities, desc_text)
    # Extract education requirements from structured field AND mandatory JD prose (excluding 'preferred' sentences)
    non_pref_desc_lines = [
        ln for ln in desc_text[:6000].splitlines()
        if not _PREFERRED_LINE_CUE_RE.search(ln)
    ]
    edu_reqs = _extract_education_requirements(
        f"{job_info.get('education') or ''}\n" + "\n".join(non_pref_desc_lines)
    )

    sd_exp = {
        "experience": job_info.get("experience"),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
    }
    req_min, req_max, _ = _extract_exp_years_range(sd_exp, raw_text=desc_text)

    return ExtractedJDKeywords(
        role=role,
        domain=domain,
        role_category=role_category,
        mandatory_keywords=mandatory,
        title_tech_keywords=title_tech_set,
        preferred_keywords=preferred,
        secondary_keywords=secondary,
        responsibility_phrases=responsibilities,
        responsibility_terms=resp_terms,
        domain_keywords=domain_keywords,
        education_requirements=edu_reqs,
        required_min_exp_years=req_min,
        required_max_exp_years=req_max,
    )


def _status_credit(status: str) -> float:
    return EVIDENCE_CREDIT.get(status, 0.0)


def _score_weighted_skill_list(
    keywords: List[str],
    full_lower: str,
    exp_proj_lower: str,
    skills_lower: str,
    full_raw: str,
    exp_proj_raw: str,
    skills_raw: str,
    *,
    title_tech_keywords: Optional[Set[str]] = None,
    concrete_weight: float = 2.0,
    general_weight: float = 1.0,
) -> Dict[str, Any]:
    total_w = 0.0
    earned_w = 0.0
    conc_total_w = 0.0
    conc_earned_w = 0.0
    matched: List[str] = []
    partial: List[str] = []
    missing: List[str] = []
    missing_concrete: List[str] = []
    adjacent_concrete: List[str] = []

    for kw in keywords:
        status, adj_hits, expr_credit = _score_skill_expression(
            kw,
            full_lower,
            exp_proj_lower,
            skills_lower,
            full_raw=full_raw,
            exp_proj_raw=exp_proj_raw,
            skills_raw=skills_raw,
        )
        is_conc = _is_concrete_tech_requirement(kw)
        w = concrete_weight if is_conc else general_weight
        if title_tech_keywords and (
            _strict_candidates_for_term(kw) & title_tech_keywords
            or any(t in kw.lower() for t in title_tech_keywords if len(t) >= 3)
        ):
            w += 0.5

        credit = expr_credit if status != "MISSING" else _status_credit(status)
        total_w += w
        earned_w += w * credit

        if is_conc:
            conc_total_w += w
            conc_earned_w += w * credit

        if status in ("EXACT_EXP", "EXACT_SKILLS"):
            matched.append(kw)
        elif status == "PARTIAL":
            partial.append(kw)
        elif status == "ADJACENT":
            partial.append(f"{kw} (adjacent: {', '.join(adj_hits)})" if adj_hits else kw)
            if is_conc:
                adjacent_concrete.append(kw)
        else:
            missing.append(kw)
            if is_conc:
                missing_concrete.append(kw)

    return {
        "ratio": (earned_w / total_w) if total_w > 0 else None,
        "concrete_ratio": (conc_earned_w / conc_total_w) if conc_total_w > 0 else None,
        "concrete_count": len([k for k in keywords if _is_concrete_tech_requirement(k)]),
        "matched": matched,
        "partial": partial,
        "missing": missing,
        "missing_concrete": missing_concrete,
        "adjacent_concrete": adjacent_concrete,
    }


def _score_responsibilities_alignment(
    extracted_jd: ExtractedJDKeywords,
    exp_proj_lower: str,
    exp_proj_raw: str,
    skills_lower: str,
    skills_raw: str,
) -> float:
    term_scores: List[float] = []
    for term in extracted_jd.responsibility_terms:
        if _term_present_in(exp_proj_lower, term, exp_proj_raw):
            term_scores.append(1.0)
        elif _term_present_in(skills_lower, term, skills_raw):
            term_scores.append(0.25)
        else:
            term_scores.append(0.0)

    phrase_scores: List[float] = []
    for phrase in extracted_jd.responsibility_phrases:
        p_terms = _extract_resp_engineering_terms(phrase)
        if not p_terms:
            continue
        hits = 0.0
        for t in p_terms:
            if _term_present_in(exp_proj_lower, t, exp_proj_raw):
                hits += 1.0
            elif _term_present_in(skills_lower, t, skills_raw):
                hits += 0.25
        phrase_scores.append(hits / len(p_terms))

    if phrase_scores and term_scores:
        return 0.60 * (sum(phrase_scores) / len(phrase_scores)) + 0.40 * (sum(term_scores) / len(term_scores))
    if phrase_scores:
        return sum(phrase_scores) / len(phrase_scores)
    if term_scores:
        return sum(term_scores) / len(term_scores)
    return 0.0


def _score_resume_track_alignment(
    sections: Dict[str, str],
    full_raw: str,
    target_category: str,
) -> float:
    live_tracks = get_canonical_resume_tracks()
    if target_category not in live_tracks:
        return 0.80

    hl_low = sections.get("headline", "").lower()
    sk_low = sections.get("skills", "").lower()
    ep_low = f"{sections.get('experience', '')}\n{sections.get('projects', '')}".lower()
    full_low = (full_raw or "").lower()

    track_scores: Dict[str, float] = {}
    live_specs = get_resume_track_specs()
    for track in get_canonical_resume_tracks():
        spec = live_specs[track]
        s = 0.0
        for sig in spec["strong_signals"]:
            if _contains_token(hl_low, sig):
                s += 3.0
            elif _contains_token(ep_low, sig):
                s += 2.0
            elif _contains_token(sk_low, sig) or _contains_token(full_low, sig):
                s += 1.2
        for forb in spec["forbidden_primary_signals"]:
            if _contains_token(sk_low, forb) and _contains_token(ep_low, forb):
                s -= 2.5
        track_scores[track] = max(0.0, s)

    target_val = track_scores.get(target_category, 0.0)
    max_val = max(track_scores.values()) if track_scores else 0.0
    if max_val <= 0:
        return 0.60
    if target_val >= max_val * 0.85:
        return 1.00
    ratio = target_val / max_val
    return max(0.15, min(1.0, round(ratio, 3)))


def _score_domain_and_role_alignment(
    extracted_jd: ExtractedJDKeywords,
    sections: Dict[str, str],
    full_raw: str,
    domain_fit: Optional[Dict[str, Any]] = None,
) -> float:
    track_score = _score_resume_track_alignment(sections, full_raw, extracted_jd.role_category)

    hl_ep_raw = f"{sections.get('headline', '')}\n{sections.get('experience', '')}\n{sections.get('projects', '')}"
    hl_ep_low = hl_ep_raw.lower()
    skills_raw = sections.get("skills", "")
    skills_low = skills_raw.lower()

    dom_items = list(extracted_jd.domain_keywords)
    role_terms = [
        t for t in _extract_resp_engineering_terms(extracted_jd.role)
        if t not in {
            "software", "engineer", "engineering", "developer", "development",
            "senior", "junior", "associate", "lead", "staff", "principal",
            "founding", "specialist", "analyst", "professional", "architect",
            "consultant", "manager", "coordinator", "executive", "officer",
            "member", "technician", "intern", "trainee", "graduate", "fresher",
            "systems", "solutions", "enterprise", "technical", "sage",
            "ii", "iii", "iv", "i", "full", "stack", "end",
        }
    ]
    for rt in role_terms:
        if rt.lower() not in {d.lower() for d in dom_items}:
            dom_items.append(rt)

    if not dom_items:
        base_dom = track_score
    else:
        dom_credits: List[float] = []
        for item in dom_items:
            if _term_present_in(hl_ep_low, item, hl_ep_raw):
                dom_credits.append(1.0)
            elif _term_present_in(skills_low, item, skills_raw):
                dom_credits.append(0.65)
            else:
                dom_credits.append(0.0)

        dom_kw_score = sum(dom_credits) / len(dom_credits)
        base_dom = 0.55 * track_score + 0.45 * dom_kw_score

    # Prevent track overlap from masking missing specialized industry domains (e.g. FinTech, Healthcare, Web3)
    if domain_fit and domain_fit.get("missing_domains"):
        df_ratio = float(domain_fit.get("domain_fit_ratio", 0.0))
        specialized_cap = min(0.85, 0.35 + 0.50 * df_ratio)
        return min(base_dom, specialized_cap)
    return base_dom


def _score_education_fit(education_reqs: List[str], education_text: str) -> Optional[float]:
    if not education_reqs:
        return None
    low = (education_text or "").lower()
    if not low:
        return 0.0
    hits = 0.0
    for req in education_reqs:
        if req == "bachelor" and re.search(r"\b(?:bachelor|b\.?e\.?|b\.?tech|b\.?s\.?)\b", low):
            hits += 1.0
        elif req == "computer engineering" and re.search(
            r"\b(?:computer\s+engineering|computer\s+science|software\s+engineering|information\s+technology)\b",
            low,
        ):
            hits += 1.0
        elif req == "master" and re.search(r"\b(?:master|m\.?s\.?|m\.?tech)\b", low):
            hits += 1.0
        elif req == "phd" and re.search(r"\b(?:ph\.?d|doctorate)\b", low):
            hits += 1.0
    return hits / len(education_reqs)


def score_resume_against_jd(
    resume_text: str,
    resume_path: str,
    page_count: int,
    job_info: Dict[str, Any],
    extracted_jd: Optional[ExtractedJDKeywords] = None,
    reference_date: Optional[datetime.date] = None,
) -> OldResumeScore:
    """Calculate an importance-weighted, context-aware matching percentage (0-100)."""
    jd_kw = extracted_jd or extract_jd_keywords(job_info)
    ref = reference_date or datetime.date.today()

    ctx = _get_cached_resume_context(resume_text)
    sections = ctx["sections"]
    full_raw = ctx["full_raw"]
    exp_proj_raw = ctx["exp_proj_raw"]
    skills_raw = ctx["skills_raw"]
    full_lower = ctx["full_lower"]
    exp_proj_lower = ctx["exp_proj_lower"]
    skills_lower = ctx["skills_lower"]

    # Reuse `matching.py` telemetry for full requirement/experience breakdown
    augmented_job_info = dict(job_info)
    augmented_job_info["required_core_skills"] = list(jd_kw.mandatory_keywords)
    augmented_job_info["preferred_skills"] = list(jd_kw.preferred_keywords)
    augmented_job_info["secondary_skills"] = list(jd_kw.secondary_keywords)
    telemetry = compute_deterministic_keyword_overlap(resume_text, augmented_job_info, reference_date=ref)

    mand_stats = _score_weighted_skill_list(
        jd_kw.mandatory_keywords,
        full_lower,
        exp_proj_lower,
        skills_lower,
        full_raw,
        exp_proj_raw,
        skills_raw,
        title_tech_keywords=jd_kw.title_tech_keywords,
        concrete_weight=2.0,
        general_weight=1.0,
    )
    pref_stats = _score_weighted_skill_list(
        jd_kw.preferred_keywords,
        full_lower,
        exp_proj_lower,
        skills_lower,
        full_raw,
        exp_proj_raw,
        skills_raw,
        concrete_weight=1.5,
        general_weight=1.0,
    )
    sec_stats = _score_weighted_skill_list(
        jd_kw.secondary_keywords,
        full_lower,
        exp_proj_lower,
        skills_lower,
        full_raw,
        exp_proj_raw,
        skills_raw,
        concrete_weight=1.0,
        general_weight=0.8,
    )

    raw_resp_score = _score_responsibilities_alignment(
        jd_kw, exp_proj_lower, exp_proj_raw, skills_lower, skills_raw
    )
    sem_sim = float(telemetry.get("semantic_similarity", 0.0))
    resp_score = (
        0.55 * raw_resp_score + 0.45 * sem_sim
        if (jd_kw.responsibility_terms or jd_kw.responsibility_phrases)
        else sem_sim
    )
    domain_score = _score_domain_and_role_alignment(
        jd_kw, sections, full_raw, domain_fit=telemetry.get("domain_fit")
    )

    exp_fit = telemetry["experience_fit"]
    res_comp = telemetry.get("resume_completeness") or {}
    cand_eff = float(exp_fit.get("candidate_effective_years") or 0.0)
    exp_ratio = exp_fit.get("exp_ratio")
    if exp_ratio is not None:
        exp_score = min(1.0, float(exp_ratio))
        exp_applicable = True
    elif cand_eff <= 0.0:
        exp_score = 0.0
        exp_applicable = True
    else:
        exp_score = 0.0
        exp_applicable = False

    mand_score = mand_stats["ratio"] if mand_stats["ratio"] is not None else resp_score

    pref_parts: List[Tuple[float, float]] = []
    if pref_stats["ratio"] is not None:
        pref_parts.append((1.5, pref_stats["ratio"]))
    if sec_stats["ratio"] is not None:
        pref_parts.append((0.8, sec_stats["ratio"]))
    edu_score = _score_education_fit(jd_kw.education_requirements, sections.get("education", "") or full_raw)
    if edu_score is not None:
        pref_parts.append((1.0, edu_score))
    pref_score = (
        sum(w * val for w, val in pref_parts) / sum(w for w, _ in pref_parts)
        if pref_parts
        else None
    )

    # Align reuse scoring with authoritative 7-dimension weights & smooth mandatory-cap curve
    edu_fit_tmp = telemetry.get("education_fit") or {}
    qual_applicable = bool(edu_fit_tmp.get("qualification_specified")) or not edu_fit_tmp.get("meets_education", True)
    qual_score = (
        0.20 if not edu_fit_tmp.get("meets_education", True)
        else (1.0 if edu_fit_tmp.get("qualification_specified") else 0.0)
    )
    bullet_count = int(res_comp.get("bullet_count") or 0)
    ep_skill_ratio = telemetry.get("exp_proj_skill_ratio")
    if res_comp.get("has_no_exp_or_proj") or (bullet_count == 0 and not res_comp.get("has_projects_section")):
        proj_score = 0.0
    else:
        depth_factor = min(1.0, max(0.25, bullet_count / 4.0)) if bullet_count > 0 else 0.35
        proj_base = (
            (0.65 * float(ep_skill_ratio) + 0.35 * sem_sim)
            if ep_skill_ratio is not None
            else sem_sim
        )
        proj_score = min(1.0, proj_base * depth_factor)

    preferred_applicable = (
        (pref_stats.get("concrete_count", 0) > 0)
        or (sec_stats.get("concrete_count", 0) > 0)
        or (edu_score is not None)
    )
    domain_fit_tmp = telemetry.get("domain_fit") or {}
    domain_applicable = bool(domain_fit_tmp.get("domain_specified")) or bool(jd_kw.domain_keywords)
    dim_ratios = {
        "mandatory_skills": mand_score,
        "experience_years": exp_score,
        "responsibilities_alignment": resp_score,
        "projects_practical_depth": proj_score,
        "domain_knowledge": domain_score,
        "preferred_qualifications": pref_score if pref_score is not None else 0.0,
        "required_qualifications": qual_score,
    }
    active_w = {
        k: v
        for k, v in DIMENSION_WEIGHTS.items()
        if (k != "preferred_qualifications" or preferred_applicable)
        and (k != "experience_years" or exp_applicable)
        and (k != "domain_knowledge" or domain_applicable)
        and (k != "required_qualifications" or qual_applicable)
    }
    raw_pct = (sum(dim_ratios[k] * w for k, w in active_w.items()) / sum(active_w.values())) * 100.0 if active_w else 0.0
    score = raw_pct
    applied_caps: List[str] = []

    # Context-aware guards: smooth mandatory cap aligned with ResumeMatchingAgent
    missing_mand_conc = mand_stats["missing_concrete"]
    adj_mand_conc = mand_stats["adjacent_concrete"]
    conc_ratio = mand_stats["concrete_ratio"]
    conc_count = mand_stats["concrete_count"]

    if conc_count >= 1 and conc_ratio is not None and conc_ratio < 1.0:
        mand_cap = interpolate_mandatory_cap(conc_ratio)
        if score > mand_cap:
            score = mand_cap
            applied_caps.append(f"mandatory_cap({conc_ratio:.0%}<={mand_cap:.1f})")
    if len(missing_mand_conc) >= 2 or (conc_count >= 2 and conc_ratio is not None and conc_ratio < 0.75):
        score = min(score, 88.0)
        applied_caps.append(f"missing_mandatory_concrete({len(missing_mand_conc)})")
    elif len(missing_mand_conc) == 1:
        score = min(score, 94.0)
        applied_caps.append(f"single_missing_mandatory_concrete({missing_mand_conc[0]})")
    elif adj_mand_conc:
        score = min(score, 94.0)
        applied_caps.append(f"adjacent_mandatory_concrete({', '.join(adj_mand_conc[:3])})")
    elif mand_score < 0.90:
        score = min(score, 94.0)
        applied_caps.append(f"incomplete_mandatory_depth({mand_score:.0%})")

    if exp_ratio is not None:
        if exp_ratio < 0.35:
            score = min(score, 52.0)
            applied_caps.append(f"severe_exp_gap({exp_ratio:.2f})")
        elif exp_ratio < 0.50:
            score = min(score, 68.0)
            applied_caps.append(f"major_exp_gap({exp_ratio:.2f})")
        elif exp_ratio < 0.60:
            score = min(score, 78.0)
            applied_caps.append(f"significant_exp_gap({exp_ratio:.2f})")
        elif exp_ratio < 0.75:
            score = min(score, 84.0)
            applied_caps.append(f"moderate_exp_gap({exp_ratio:.2f})")
        elif exp_ratio < 1.0:
            score = min(score, 94.0)
            applied_caps.append(f"slight_exp_gap({exp_ratio:.2f})")

    edu_fit = telemetry.get("education_fit") or {}
    if not edu_fit.get("meets_education", True):
        edu_cap_val = MISSING_PHD_MATCH_CAP if edu_fit.get("requires_phd") else MISSING_DEGREE_MATCH_CAP
        score = min(score, edu_cap_val)
        applied_caps.append(f"missing_degree({edu_fit.get('missing_requirement', 'required')})")

    if domain_score < 0.55:
        score = min(score, 86.0)
        applied_caps.append(f"domain_mismatch({domain_score:.0%})")
    elif domain_score < 0.75:
        score = min(score, 94.0)
        applied_caps.append(f"partial_domain_fit({domain_score:.0%})")

    if resp_score < 0.50:
        score = min(score, 88.0)
        applied_caps.append(f"low_responsibility_evidence({resp_score:.0%})")

    dim_pct_map = {k: round(v * 100.0, 1) for k, v in dim_ratios.items()}
    score, _ = apply_resume_completeness_caps(score, "VERY_HIGH", dim_pct_map, res_comp, applied_caps)
    proj_score = dim_pct_map["projects_practical_depth"] / 100.0

    if (
        not jd_kw.mandatory_keywords
        and not jd_kw.preferred_keywords
        and not jd_kw.responsibility_phrases
        and len(jd_kw.responsibility_terms) < 2
    ):
        score = min(score, INCOMPLETE_JD_MATCH_CAP)
        applied_caps.append("incomplete_jd")

    final_score = max(0.0, min(100.0, round(score, 2)))
    headline = _extract_headline_from_normalized(resume_text)
    telemetry["projects_practical_depth_score"] = round(proj_score * 100.0, 1)

    return OldResumeScore(
        resume_path=resume_path,
        filename=os.path.basename(resume_path),
        headline=headline,
        keyword_match_score=final_score,
        mandatory_score=round(mand_score * 100.0, 1),
        experience_score=round(exp_score * 100.0, 1),
        responsibilities_score=round(resp_score * 100.0, 1),
        domain_score=round(domain_score * 100.0, 1),
        preferred_score=round((pref_score if pref_score is not None else 0.0) * 100.0, 1),
        matched_keywords=_clean_str_list(mand_stats["matched"] + pref_stats["matched"] + sec_stats["matched"]),
        partial_keywords=_clean_str_list(mand_stats["partial"] + pref_stats["partial"]),
        missing_keywords=_clean_str_list(mand_stats["missing"] + pref_stats["missing"]),
        missing_mandatory_concrete=missing_mand_conc,
        applied_caps=applied_caps,
        normalized_text=resume_text,
        page_count=page_count,
        telemetry=telemetry,
    )


def is_llm_suitable_match(evaluation: ResumeMatchEvaluation) -> Tuple[bool, str]:
    """Verify that the LLM comparison confirmed the shortlisted resume as a suitable match."""
    if "deterministic_fallback" in evaluation.applied_caps:
        return False, "LLM detailed comparison fell back to deterministic mode."
    if evaluation.critical_blockers:
        return False, f"LLM reported critical blocker(s): {'; '.join(evaluation.critical_blockers[:3])}"
    if evaluation.llm_missing_mandatory:
        return False, f"LLM reported missing mandatory requirement(s): {', '.join(evaluation.llm_missing_mandatory[:4])}"
    if evaluation.shortlisting_chances not in ("VERY_HIGH", "HIGH"):
        return False, f"LLM shortlisting_chances='{evaluation.shortlisting_chances}' is below HIGH."
    _, _, llm_suitable_min = _get_reuse_thresholds()
    if evaluation.matching_score < llm_suitable_min:
        return False, f"LLM matching_score={evaluation.matching_score:.1f}% < {llm_suitable_min:.1f}%."
    return True, f"LLM confirmed suitable match (score={evaluation.matching_score:.1f}%, chances={evaluation.shortlisting_chances})."


def _build_direct_reuse_evaluation(
    best: OldResumeScore,
    profile_name: str,
    job_info: Dict[str, Any],
    *,
    selection_probability_fn: Optional[Callable[..., float]] = None,
) -> ResumeMatchEvaluation:
    score_rounded = round(best.keyword_match_score, 1)
    telemetry = best.telemetry or {}
    exp_fit = dict(telemetry.get("experience_fit") or {})
    domain_fit = dict(telemetry.get("domain_fit") or {})
    edu_fit = dict(telemetry.get("education_fit") or {})
    partial_list = list(best.partial_keywords)
    missing_mand = list(best.missing_mandatory_concrete)
    caps = list(best.applied_caps)

    dim_scores = {
        "mandatory_skills": best.mandatory_score,
        "experience_years": best.experience_score,
        "responsibilities_alignment": best.responsibilities_score,
        "projects_practical_depth": float(telemetry.get("projects_practical_depth_score", best.responsibilities_score)),
        "domain_knowledge": best.domain_score,
        "preferred_qualifications": best.preferred_score,
        "required_qualifications": 100.0 if (edu_fit.get("qualification_specified") and edu_fit.get("meets_education", True)) else (20.0 if not edu_fit.get("meets_education", True) else 0.0),
    }
    pref_applicable = bool(job_info.get("preferred_skills") or job_info.get("secondary_skills"))

    from agents.selection_probability.calculator import (
        _reconcile_tier_with_score,
        compute_selection_probability_breakdown,
    )

    breakdown = compute_selection_probability_breakdown(
        matching_score=score_rounded,
        exp_fit=exp_fit,
        domain_fit=domain_fit,
        education_fit=edu_fit,
        missing_mandatory=missing_mand,
        critical_blockers=[],
        effective_mand_ratio=None,
        llm_selection_prob=None,
        is_eligible=True,
        job_info=job_info,
        dimension_scores=dim_scores,
        preferred_applicable=pref_applicable,
    )
    if selection_probability_fn is not None:
        try:
            sel_prob = float(
                selection_probability_fn(
                    score_rounded,
                    exp_fit,
                    domain_fit,
                    edu_fit,
                    missing_mand,
                    [],
                    None,
                    llm_selection_prob=None,
                    is_eligible=True,
                    job_info=job_info,
                    dimension_scores=dim_scores,
                    preferred_applicable=pref_applicable,
                )
            )
        except TypeError:
            sel_prob = float(
                selection_probability_fn(
                    score_rounded,
                    exp_fit,
                    domain_fit,
                    edu_fit,
                    missing_mand,
                    [],
                    None,
                    llm_selection_prob=None,
                    is_eligible=True,
                    job_info=job_info,
                )
            )
    else:
        sel_prob = float(breakdown["selection_probability"])

    max_tier = "MEDIUM" if not edu_fit.get("meets_education", True) else "VERY_HIGH"
    chances = _reconcile_tier_with_score(
        score_rounded,
        max_tier,
        "VERY_HIGH" if score_rounded >= 92.0 else "HIGH",
        selection_probability=sel_prob,
        has_blockers_or_missing_mand=bool(missing_mand),
    )
    factors = dict(breakdown["factors"])
    score_explanation = {
        "jd_match_score": score_rounded,
        "raw_weighted_score": score_rounded if not caps else None,
        "dimension_weights": dict(DIMENSION_WEIGHTS),
        "dimension_scores": dict(dim_scores),
        "preferred_applicable": pref_applicable,
        "applied_caps": list(caps),
        "content_fit_score": factors.get("content_fit_score"),
        "base_from_content_fit": factors.get("base_from_match"),
        "selection_probability": sel_prob,
        "shortlisting_chances": chances,
        "scoring_version": factors.get("scoring_version", SCORING_VERSION),
        "probability_model_version": factors.get("probability_model_version", PROBABILITY_MODEL_VERSION),
        "probability_calibration_status": factors.get("probability_calibration_status", PROBABILITY_CALIBRATION_STATUS),
        "is_calibrated": False,
        "calibrated_probability_available": False,
        "observed_outcome_count": 0,
        "display_probability": None,
        "estimate_type": "heuristic_indicator",
        "estimate_label": PROBABILITY_ESTIMATE_LABEL,
        "limitations": list(PROBABILITY_LIMITATIONS),
        "unknown_jd_fields": list(factors.get("unknown_jd_fields") or []),
        "resume_completeness": factors.get("resume_completeness"),
        "applied_factors": list(factors.get("applied_factors") or []),
        "immutable_multiplier": factors.get("immutable_multiplier", 1.0),
    }
    matched_role = best.headline[:80] if best.headline else _derive_default_matched_role(profile_name, job_info)
    gap_dict, gap_bullets, rejection_reasons, resume_improvements = _build_structured_diagnostics(
        telemetry,
        score_rounded,
        sel_prob,
        missing_mand,
        partial_list,
        [],
        caps,
    )
    return ResumeMatchEvaluation(
        matching_score=score_rounded,
        selection_probability=sel_prob,
        shortlisting_chances=chances,
        matched_role=matched_role,
        keyword_coverage_ratio=round(best.keyword_match_score / 100.0, 3),
        matched_keywords=best.matched_keywords,
        missing_keywords=best.missing_keywords,
        strengths=[
            f"Reused existing resume '{best.filename}' with {best.keyword_match_score:.1f}% JD match (Est. Shortlist Fit ~{sel_prob}%, uncalibrated heuristic)."
        ],
        gaps=gap_bullets,
        improvement_suggestions=resume_improvements,
        gap_analysis=gap_dict,
        rejection_reasons=rejection_reasons,
        resume_improvements=resume_improvements,
        summary=(
            f"Reused existing resume '{best.filename}' directly "
            f"(JD match {best.keyword_match_score:.1f}%, Est. Shortlist Fit ~{sel_prob}% [uncalibrated heuristic, {chances}])."
        ),
        partial_matches=partial_list,
        missing_mandatory=missing_mand,
        critical_blockers=[],
        dimension_scores=dim_scores,
        experience_fit=exp_fit,
        raw_llm_score=None,
        applied_caps=caps,
        score_explanation=score_explanation,
    )


def find_matching_existing_resume(
    job_info: Optional[Dict[str, Any]] = None,
    *,
    profile_name: str = "",
    resumes_dir: Optional[str] = None,
    job: Optional[Dict[str, Any]] = None,
    structured_data: Optional[Dict[str, Any]] = None,
    cleaned_text: str = "",
    reference_date: Optional[datetime.date] = None,
    evaluate_fn: Optional[Callable[..., ResumeMatchEvaluation]] = None,
    selection_probability_fn: Optional[Callable[..., float]] = None,
) -> OldResumeCheckResult:
    """Scan all generated resumes in `resumes_dir`, rank by importance-weighted JD match, and apply:
    - >= 95%: directly select and reuse the best matching resume.
    - > 90% and < 95%: send shortlisted resume(s) to LLM for detailed comparison against the complete JD.
    - <= 90%: reject and continue checking remaining candidates.
    """
    if job_info is None:
        if job is None:
            raise ValueError("Either job_info or job must be provided to find_matching_existing_resume.")
        job_info = fetch_job_information(job, structured_data=structured_data, cleaned_text=cleaned_text)

    live_tracks = get_canonical_resume_tracks()
    fb_track = load_profile_bundle().tracks.fallback_track
    extracted_jd = extract_jd_keywords(job_info)
    if profile_name in live_tracks:
        effective_profile = profile_name
    elif extracted_jd.role_category in live_tracks:
        effective_profile = extracted_jd.role_category
    else:
        raw_fit = str(job_info.get("fit_resume") or "")
        effective_profile = raw_fit if raw_fit in live_tracks else fb_track

    # Scan existing 1-page PDFs on disk directly. Do NOT load the embedding model or
    # run backfill here — only the dedicated Resume Embedding Worker handles embeddings.
    resume_records = scan_generated_resumes(resumes_dir=resumes_dir)

    if not resume_records:
        return OldResumeCheckResult(
            found=False,
            extracted_jd=extracted_jd,
            reason="No existing generated PDF resumes found in resumes directory.",
        )

    scored: List[OldResumeScore] = []
    for rec in resume_records:
        score_obj = score_resume_against_jd(
            resume_text=rec["normalized_text"],
            resume_path=rec["path"],
            page_count=rec["page_count"],
            job_info=job_info,
            extracted_jd=extracted_jd,
            reference_date=reference_date,
        )
        scored.append(score_obj)

    scored.sort(
        key=lambda c: (
            c.keyword_match_score,
            c.mandatory_score,
            c.domain_score,
            c.responsibilities_score,
        ),
        reverse=True,
    )

    best_overall = scored[0]
    best_exp_ratio = (best_overall.telemetry.get("experience_fit") or {}).get("exp_ratio")
    direct_reuse_th, llm_shortlist_th, _ = _get_reuse_thresholds()
    clean_for_direct_reuse = (
        best_overall.keyword_match_score >= direct_reuse_th
        and best_overall.domain_score >= 65.0
        and (best_exp_ratio is None or best_exp_ratio >= 0.90)
        and not any(c.startswith("missing_degree") for c in best_overall.applied_caps)
        and not best_overall.missing_mandatory_concrete
    )

    # Rule 1: >= direct_reuse_threshold AND clean domain/exp/degree fit -> directly select and reuse
    if clean_for_direct_reuse:
        direct_eval = _build_direct_reuse_evaluation(
            best_overall,
            effective_profile,
            job_info,
            selection_probability_fn=selection_probability_fn,
        )
        logger.info(
            "[OldResumeCheck] Direct match >= %.0f%% for '%s - %s': reusing '%s' (score=%.2f%%).",
            direct_reuse_th,
            job_info.get("company"),
            job_info.get("role"),
            best_overall.filename,
            best_overall.keyword_match_score,
        )
        return OldResumeCheckResult(
            found=True,
            selected_resume_path=best_overall.resume_path,
            selection_mode="DIRECT_HIGH_MATCH",
            keyword_match_score=best_overall.keyword_match_score,
            evaluation=direct_eval,
            extracted_jd=extracted_jd,
            candidates_evaluated=len(scored),
            shortlisted_count=0,
            llm_checked_count=0,
            best_rejected_score=0.0,
            candidate_scores=scored,
            reason=f"Direct reuse: '{best_overall.filename}' scored {best_overall.keyword_match_score:.2f}% (>= {direct_reuse_th:.0f}%).",
        )

    # Rule 2: Above shortlist threshold and below direct reuse -> LLM detailed comparison against complete JD
    shortlisted = [
        c for c in scored if llm_shortlist_th < c.keyword_match_score < direct_reuse_th
    ]
    llm_checked = 0
    rejection_notes: List[str] = []

    for cand in shortlisted:
        llm_checked += 1
        logger.info(
            "[OldResumeCheck] Shortlisted '%s' (keyword_score=%.2f%%) for LLM review (%d/%d).",
            cand.filename,
            cand.keyword_match_score,
            llm_checked,
            len(shortlisted),
        )
        try:
            if evaluate_fn is not None:
                eval_callable = evaluate_fn
            else:
                from agents.core.protocols import DefaultEvaluationCallableAdapter
                eval_callable = DefaultEvaluationCallableAdapter()
            llm_eval = eval_callable(
                profile_name=effective_profile,
                resume_text=cand.normalized_text,
                job_info=job_info,
                reference_date=reference_date,
            )
        except AllTokensExhaustedException:
            raise

        ok, verdict_reason = is_llm_suitable_match(llm_eval)
        if ok:
            logger.info(
                "[OldResumeCheck] LLM confirmed '%s' for '%s - %s': %s",
                cand.filename,
                job_info.get("company"),
                job_info.get("role"),
                verdict_reason,
            )
            return OldResumeCheckResult(
                found=True,
                selected_resume_path=cand.resume_path,
                selection_mode="LLM_CONFIRMED",
                keyword_match_score=cand.keyword_match_score,
                evaluation=llm_eval,
                extracted_jd=extracted_jd,
                candidates_evaluated=len(scored),
                shortlisted_count=len(shortlisted),
                llm_checked_count=llm_checked,
                best_rejected_score=best_overall.keyword_match_score if llm_checked > 1 else 0.0,
                candidate_scores=scored,
                reason=f"LLM confirmed '{cand.filename}' (keyword={cand.keyword_match_score:.2f}%, {verdict_reason}).",
            )

        rejection_notes.append(f"{cand.filename}: {verdict_reason}")
        logger.info(
            "[OldResumeCheck] Rejected shortlisted '%s' (keyword_score=%.2f%%): %s",
            cand.filename,
            cand.keyword_match_score,
            verdict_reason,
        )

    # Rule 3: 90% or below (or all shortlisted candidates rejected by LLM) -> no suitable old resume
    summary_reason = (
        f"Evaluated {len(scored)} resume(s); best keyword score {best_overall.keyword_match_score:.2f}% "
        f"(shortlisted={len(shortlisted)}, llm_checked={llm_checked})."
    )
    if rejection_notes:
        summary_reason += " Rejections: " + " | ".join(rejection_notes[:3])

    logger.info("[OldResumeCheck] No suitable existing resume found: %s", summary_reason)
    return OldResumeCheckResult(
        found=False,
        selected_resume_path=None,
        selection_mode="NONE",
        keyword_match_score=best_overall.keyword_match_score,
        evaluation=None,
        extracted_jd=extracted_jd,
        candidates_evaluated=len(scored),
        shortlisted_count=len(shortlisted),
        llm_checked_count=llm_checked,
        best_rejected_score=best_overall.keyword_match_score,
        candidate_scores=scored,
        reason=summary_reason,
    )

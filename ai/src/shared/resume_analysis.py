import datetime
from functools import lru_cache
import json
import logging
import math
import os
import re
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from shared.job_parsing import (
    _ATOMIC_SLASH_COMPOUNDS,
    ELIGIBILITY_MODELS,
    _contains_token,
    _deterministic_clean_jd,
    _split_or_alternatives,
    _split_outside_parens_or_slash,
)
from shared.experience import _extract_exp_years_range
from shared.role_classifier import evaluate_location_fit
from shared.resume_models import (
    ResumeMatchEvaluation,
    SHORTLISTING_RANK,
    downgrade_tier,
    normalize_shortlisting_chances,
)
from shared.scoring_config import (
    DIMENSION_WEIGHTS,
    EVIDENCE_CREDIT,
    PROJECT_PROOF_WEIGHT,
)
from utils.latex_cleaner import _strip_latex
from utils.profile_parser import PROFILE_DIR, get_verified_resume_files, parse_candidate_profile

logger = logging.getLogger(__name__)

# Single source of truth imported from shared.scoring_config
_STATUS_CREDIT: Dict[str, float] = EVIDENCE_CREDIT

from profile_store import load_profile_bundle as _load_profile_bundle

_TAX_CACHE: Dict[str, Any] = {"hash": None}


def _is_candidate_resume_text(full_lower: str) -> bool:
    """Require strong candidate identity markers so external resumes mentioning a shared
    employer (e.g. 'Infosys') are never cross-contaminated against the local profile corpus."""
    b = _load_profile_bundle()
    display_name = b.identity.display_name.lower().strip()
    email = b.identity.email.lower().strip()
    if display_name and display_name in full_lower:
        return True
    if email and email in full_lower:
        return True
    secondary_hits = 0
    companies = {r.company.lower().strip() for r in b.experience.roles if r.company}
    if any(c and c in full_lower for c in companies):
        secondary_hits += 1
    institutions = {e.institution.lower().strip() for e in b.education.entries if e.institution}
    if any(inst and inst in full_lower for inst in institutions):
        secondary_hits += 1
    return secondary_hits >= 2


_SKILLS_BUNDLE = _load_profile_bundle().skills
_STRICT_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    k: tuple(v) for k, v in _SKILLS_BUNDLE.strict_synonyms.items()
}

# Adjacent / transferable sibling technologies (NEVER counted as exact match).
_ADJACENT_TECH_GROUPS: Tuple[Tuple[str, ...], ...] = tuple(
    tuple(g) for g in _SKILLS_BUNDLE.adjacent_tech_groups
)


def _sync_skills_taxonomies() -> None:
    """Refresh module-level skill lookup tables in place whenever `profile/` changes."""
    bundle = _load_profile_bundle()
    if _TAX_CACHE.get("hash") == bundle.profile_hash:
        return
    sk = bundle.skills
    _STRICT_SYNONYMS.clear()
    _STRICT_SYNONYMS.update({k: tuple(v) for k, v in sk.strict_synonyms.items()})
    global _ADJACENT_TECH_GROUPS, _ALL_KNOWN_TECH_TOKENS, _ALL_STRICT_SYNONYM_TERMS
    _ADJACENT_TECH_GROUPS = tuple(tuple(g) for g in sk.adjacent_tech_groups)
    _ALL_KNOWN_TECH_TOKENS = {
        tok for group in list(_STRICT_SYNONYMS.values()) + list(_ADJACENT_TECH_GROUPS) for tok in group
    }
    _ALL_STRICT_SYNONYM_TERMS = {
        term for canon, syns in _STRICT_SYNONYMS.items() for term in (canon, *syns)
    }
    _SEMANTIC_CONCEPT_CLUSTERS.clear()
    _SEMANTIC_CONCEPT_CLUSTERS.update({k: set(v) for k, v in sk.semantic_concept_clusters.items()})
    _INDUSTRY_DOMAIN_TERMS.clear()
    _INDUSTRY_DOMAIN_TERMS.update({k: tuple(v) for k, v in sk.industry_domain_terms.items()})
    _UMBRELLA_EVIDENCE_MAP.clear()
    _UMBRELLA_EVIDENCE_MAP.update({k: tuple(v) for k, v in sk.umbrella_evidence_map.items()})
    if "_is_concrete_tech_requirement_cached" in globals():
        _is_concrete_tech_requirement_cached.cache_clear()
    _TAX_CACHE["hash"] = bundle.profile_hash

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
    k: set(v) for k, v in _SKILLS_BUNDLE.semantic_concept_clusters.items()
}

_INDUSTRY_DOMAIN_TERMS: Dict[str, Tuple[str, ...]] = {
    k: tuple(v) for k, v in _SKILLS_BUNDLE.industry_domain_terms.items()
}

_PAIR_SPLIT_COMPOUNDS: Dict[str, Tuple[str, str]] = {
    "html/css": ("html", "css"),
    "html / css": ("html", "css"),
    "css/html": ("css", "html"),
}

_UMBRELLA_EVIDENCE_MAP: Dict[str, Tuple[str, ...]] = {
    k: tuple(v) for k, v in _SKILLS_BUNDLE.umbrella_evidence_map.items()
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
    """Deterministic concept-cluster + bigram/unigram TF cosine similarity (stdlib only).

    Missing evidence is never treated as a match:
    - If Experience/Projects evidence is empty, returns 0.0 (never falls back to Skills stuffing).
    - If no concept clusters are triggered by the JD, relies strictly on cosine similarity.
    """
    _sync_skills_taxonomies()
    jd_clean = (jd_text or "").lower().strip()
    ev_clean = (resume_exp_proj_text or "").lower().strip()
    if not jd_clean or not ev_clean:
        return {
            "similarity": 0.0,
            "concept_coverage": 0.0,
            "cosine_similarity": 0.0,
            "required_clusters": 0,
            "matched_concepts": [],
            "missing_concepts": [],
        }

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
        if res_hits >= 2 or (jd_hits == 1 and res_hits >= 1):
            matched_concepts.append(name)
            matched_score += 1.0
        elif res_hits >= 1:
            matched_concepts.append(f"{name} (partial)")
            matched_score += 0.5
        else:
            missing_concepts.append(name)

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
    v2 = _tokens_for_cos(ev_clean[:6000])
    if not v1 or not v2:
        cos_sim = 0.0
    else:
        dot = sum(cnt * v2[tok] for tok, cnt in v1.items() if tok in v2)
        n1 = math.sqrt(sum(c * c for c in v1.values()))
        n2 = math.sqrt(sum(c * c for c in v2.values()))
        cos_sim = (dot / (n1 * n2)) if (n1 > 0 and n2 > 0) else 0.0

    scaled_cos = min(1.0, cos_sim * 2.2)
    if required_clusters > 0:
        concept_cov = matched_score / required_clusters
        blended = round(min(1.0, 0.75 * concept_cov + 0.25 * scaled_cos), 3)
    else:
        concept_cov = scaled_cos
        blended = round(scaled_cos, 3)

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
        ratio: Optional[float] = None
    else:
        ratio = round(len(matched_domains) / len(required_domains), 3)

    return {
        "required_domains": required_domains,
        "matched_domains": matched_domains,
        "missing_domains": missing_domains,
        "domain_fit_ratio": ratio if ratio is not None else 0.0,
        "domain_specified": bool(required_domains),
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
        missing_req = (
            "Master's degree required (candidate holds Bachelor's)"
            if has_bachelors
            else "Master's degree required (no degree evidenced on resume)"
        )
    elif requires_bachelors and not (has_bachelors or has_masters or has_phd):
        meets = False
        missing_req = "Bachelor's degree not clearly evidenced"

    # Conservative mandatory certification check (only when explicitly required/mandatory)
    _MAND_CERT_PATTERNS: Tuple[Tuple[str, str], ...] = (
        (r"\b(?:aws\s+certified(?:\s+[a-z\s]+)?)\b", r"\baws\s+certified\b"),
        (r"\b(?:gcp\s+certified|google\s+cloud\s+certified)\b", r"\b(?:gcp|google\s+cloud)\s+certified\b"),
        (r"\b(?:azure\s+certified|az-\d{3})\b", r"\b(?:azure\s+certified|az-\d{3})\b"),
        (r"\b(?:pmp\s+certifi(?:ed|cation))\b", r"\bpmp\b"),
        (r"\b(?:cissp\s+certifi(?:ed|cation)?)\b", r"\bcissp\b"),
        (r"\b(?:cka\s+certifi(?:ed|cation)?|certified\s+kubernetes\s+administrator)\b", r"\b(?:cka|certified\s+kubernetes\s+administrator)\b"),
        (r"\b(?:cpa\s+(?:license|certified|required))\b", r"\bcpa\b"),
    )
    missing_certs: List[str] = []
    for sent in re.split(r"[\n.;]+", jd_combined):
        sc = sent.strip()
        if not sc or not re.search(r"\b(?:required|mandatory|must\s+have|must\s+hold)\b", sc):
            continue
        if re.search(r"\b(?:preferred|plus|bonus|nice[\s-]*to[\s-]*have)\b", sc):
            continue
        for jd_pat, res_pat in _MAND_CERT_PATTERNS:
            m = re.search(jd_pat, sc)
            if m and not re.search(res_pat, res_low):
                missing_certs.append(m.group(0).strip())
                break
    if missing_certs and meets:
        meets = False
        missing_req = f"Mandatory certification not evidenced: {missing_certs[0]}"

    qualification_specified = bool(requires_phd or requires_masters or requires_bachelors or missing_certs)
    has_education_evidence = bool(has_bachelors or has_masters or has_phd)

    return {
        "meets_education": meets,
        "requires_phd": requires_phd,
        "requires_masters": requires_masters,
        "requires_bachelors": requires_bachelors,
        "missing_certifications": missing_certs,
        "qualification_specified": qualification_specified,
        "has_education_evidence": has_education_evidence,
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
    # Ignore injected layout-tightening block (\fontsize...\selectfont\linespread...)
    header_slice = re.sub(
        r"\n?% JOBORA_COMPACT_START.*?% JOBORA_COMPACT_END\n?",
        "\n",
        header_slice,
        flags=re.DOTALL,
    )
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
        "role_category": str(sd.get("role_category") or ""),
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
    spec = _load_profile_bundle().tracks.tracks.get(profile_name)
    track_label = (spec.display_name if spec else profile_name)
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
    _sync_skills_taxonomies()
    clean = _normalize_skill_text(term)
    if not clean:
        return set()
    cands: Set[str] = {clean}
    for canon, syns in _STRICT_SYNONYMS.items():
        if clean == canon or clean in syns:
            cands.add(canon)
            cands.update(syns)
    return cands


def _adjacent_candidates_for_term(term: str) -> Set[str]:
    _sync_skills_taxonomies()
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
    r"^(?:hands[\s-]*on\s+experience\s+(?:with|in|building|developing|designing|deploying)|"
    r"proven\s+experience\s+(?:with|in|building|developing|designing)|"
    r"production\s+experience\s+(?:with|in|building|developing|deploying)|"
    r"experience\s+(?:with|in|building|developing|designing|deploying|integrating|implementing|maintaining|optimizing|scaling)|"
    r"ability\s+to\s+(?:build|develop|design|deploy|integrate|implement|optimize|scale)|"
    r"working\s+knowledge\s+of|strong\s+background\s+in|deep\s+understanding\s+of|"
    r"good\s+understanding\s+of|knowledge\s+of|understanding\s+of|"
    r"proficiency\s+(?:in|with)|proficient\s+(?:in|with)|"
    r"familiarity\s+with|familiar\s+with|expertise\s+in|skilled\s+in|fluent\s+in|"
    r"strong|solid|deep|good|basic|modern|core|advanced|practical|scalable|production(?:-grade)?|"
    r"enterprise(?:-grade)?|high-performance|reliable|robust|resilient|secure|end-to-end)\s+",
    re.IGNORECASE,
)


def _normalize_skill_text(term: str) -> str:
    """Normalize possessive/plural/spacing noise like \"Rest Api's\" -> \"rest apis\"."""
    s = re.sub(r"\s+", " ", (term or "").strip().lower())
    s = s.replace("\u2019", "'")
    s = re.sub(r"\b([a-z0-9]+)'s\b", r"\1s", s)
    s = re.sub(r"\s*/\s*", "/", s)
    return s.strip(" .,;:")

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
    norm_t = _normalize_skill_text(term)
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


_GENERIC_STANDALONE_NOUNS: Set[str] = {
    "integration", "integrations", "system", "systems", "service", "services",
    "tool", "tools", "platform", "platforms", "application", "applications",
    "solution", "solutions", "development", "engineering", "architecture",
    "architectures", "pattern", "patterns", "model", "models", "workflow",
    "workflows", "pipeline", "pipelines", "framework", "frameworks",
    "analytics", "management", "operations", "experience", "product",
    "products", "infrastructure", "design", "optimization", "automation",
    "deployment", "deployments", "implementation", "testing", "security",
    "monitoring", "reporting", "software", "backend", "frontend", "data",
    "cloud", "api", "apis",
}


def _strip_leading_qualifiers(clause: str) -> str:
    cur = re.sub(r"\s+", " ", (clause or "").strip().lower())
    for _ in range(3):
        nxt = _LEADING_QUALIFIER_RE.sub("", cur).strip(" ,:-")
        if nxt == cur or not nxt:
            break
        # Never strip a qualifier when doing so collapses a domain phrase into a lone generic noun
        # (e.g. "enterprise integrations" -> "integrations").
        if nxt in _GENERIC_STANDALONE_NOUNS:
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
    _sync_skills_taxonomies()
    if len(items) < 2:
        return False
    item_sets = [_strict_candidates_for_term(it) for it in items]
    for group in _ADJACENT_TECH_GROUPS:
        gset = set(group)
        if all(bool(iset & gset) for iset in item_sets):
            return True
    return False


_STATUS_CREDIT = EVIDENCE_CREDIT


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
    raw = _normalize_skill_text(clause)
    if not raw:
        return "MISSING", [], 0.0
    sk_credit = _STATUS_CREDIT["EXACT_SKILLS"]
    adj_credit = _STATUS_CREDIT["ADJACENT"]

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
            return "EXACT_SKILLS", [], (round((1.0 + sk_credit) / 2.0, 3) if (e1 or e2) else sk_credit)
        if s1 or s2:
            return "PARTIAL", [], (0.50 if (e1 or e2) else round(sk_credit * 0.5, 3))
        return "MISSING", [], 0.0

    if raw == "ai/ml":
        if _term_present_in(exp_proj_lower, "ai/ml", exp_proj_raw):
            return "EXACT_EXP", [], 1.0
        if _term_present_in(full_lower, "ai/ml", full_raw):
            return "EXACT_SKILLS", [], sk_credit
        has_any_ai = any(_term_present_in(full_lower, t, full_raw) for t in ("genai", "llm", "agentic ai", "rag", "nlp", "machine learning", "pytorch", "tensorflow"))
        if has_any_ai:
            return "PARTIAL", [], _STATUS_CREDIT["PARTIAL"]
        return "MISSING", [], 0.0

    # Handle explicit version-lower conflicts like "Java 17+" vs "Java 8" -> PARTIAL
    ver_exp = _check_version_requirement(exp_proj_lower, raw, text_raw=exp_proj_raw)
    ver_full = _check_version_requirement(full_lower, raw, text_raw=full_raw)
    if ver_exp == "EXACT":
        return "EXACT_EXP", [], 1.0
    if ver_full == "EXACT":
        return "EXACT_SKILLS", [], sk_credit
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
                    return "EXACT_SKILLS", [], sk_credit
                if "PARTIAL" in statuses:
                    return "PARTIAL", sub_adj, round(max(sub_credits), 3)
                if "ADJACENT" in statuses:
                    return "ADJACENT", sub_adj, adj_credit
                return "MISSING", [], 0.0

            if all(st == "EXACT_EXP" for st in statuses):
                return "EXACT_EXP", [], 1.0
            if all(st in ("EXACT_EXP", "EXACT_SKILLS") for st in statuses):
                st_out = "EXACT_SKILLS" if "EXACT_SKILLS" in statuses else "EXACT_EXP"
                return st_out, [], round(min(0.95, max(_STATUS_CREDIT[st_out], avg_credit)), 3)
            if any(st in ("EXACT_EXP", "EXACT_SKILLS", "PARTIAL", "ADJACENT") for st in statuses):
                if all(st == "ADJACENT" for st in statuses):
                    return "ADJACENT", sub_adj, adj_credit
                return "PARTIAL", sub_adj, round(min(0.92, max(adj_credit, avg_credit)), 3)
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
        return ("ADJACENT", adj, adj_credit) if adj else ("MISSING", [], 0.0)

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
                paren_credits.append(sk_credit)
            elif item_adj_cnt > 0:
                paren_statuses.append("ADJACENT")
                paren_credits.append(adj_credit)
            else:
                paren_statuses.append("MISSING")
                paren_credits.append(0.0)
        else:
            raw_c = (item_hits_exp * 1.0 + item_hits_sk * sk_credit + item_adj_cnt * adj_credit) / len(items)
            if total_exact == len(items):
                st_p = "EXACT_EXP" if item_hits_exp > 0 else "EXACT_SKILLS"
                paren_statuses.append(st_p)
                paren_credits.append(round(min(1.0, max(_STATUS_CREDIT[st_p], raw_c)), 3))
            elif total_exact > 0 or item_adj_cnt > 0:
                paren_statuses.append("PARTIAL")
                paren_credits.append(round(min(0.92, max(adj_credit, raw_c)), 3))
            else:
                paren_statuses.append("MISSING")
                paren_credits.append(0.0)

    if not paren_statuses:
        if outer_status != "MISSING":
            return outer_status, [], _STATUS_CREDIT[outer_status]
        adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
        return ("ADJACENT", adj, adj_credit) if adj else ("MISSING", [], 0.0)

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
        return "PARTIAL", dedup_adj, round(min(0.92, max(adj_credit, blended)), 3)
    if any_disjunctive and outer_status != "MISSING":
        return "PARTIAL", dedup_adj, round(max(0.45, 0.60 * outer_c + 0.40 * paren_avg), 3)
    if outer_status != "MISSING":
        return "PARTIAL", dedup_adj, round(max(0.45, 0.60 * outer_c + 0.40 * paren_avg), 3)
    if dedup_adj:
        return "ADJACENT", dedup_adj, adj_credit
    adj = _find_adjacent_hits(full_lower, outer or raw, full_raw)
    return ("ADJACENT", adj, adj_credit) if adj else ("MISSING", [], 0.0)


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
    r"working\s+under\s+pressure|microsoft\s+office|interest\s+in\s+[a-z\s]+(?:language|domain)|"
    r"team\s+player|good\s+attitude|positive\s+attitude|willing\s+to\s+travel|flexible\s+hours|"
    r"quick\s+learner|fast\s+paced|can[\s-]*do\s+attitude|proactive\s+attitude|strong\s+passion|"
    r"passion\s+for\s+(?:learning|technology|excellence)|cultural\s+fit|eagerness\s+to\s+learn|"
    r"able\s+to\s+work\s+independently|detail[\s-]*oriented|results[\s-]*driven|go[\s-]*getter"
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
    _sync_skills_taxonomies()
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


from profile_store import compute_experience_summary, load_profile_bundle

_VERIFIED_CORPUS_CACHE: Dict[str, Any] = {"sig": None, "corpus": None}


def _get_verified_profile_corpus() -> Dict[str, Any]:
    """Build (hash-cached) factual candidate skill/experience corpus from `profile_store` + base templates."""
    bundle = load_profile_bundle()
    sig = bundle.profile_hash
    if _VERIFIED_CORPUS_CACHE["sig"] == sig and _VERIFIED_CORPUS_CACHE["corpus"] is not None:
        return _VERIFIED_CORPUS_CACHE["corpus"]

    resume_files = get_verified_resume_files()
    parsed = parse_candidate_profile()
    profile_md = str(parsed.get("profile_text") or "")
    exp_proj_parts: List[str] = []
    skills_parts: List[str] = []
    evidence_md_parts: List[str] = []

    cur_sec = ""
    for line in profile_md.splitlines():
        ls = line.strip()
        if ls.startswith("## "):
            h = ls[3:].strip().lower()
            if h in ("target roles", "employment preferences", "contact information"):
                cur_sec = "exclude"
                continue
            if "experience" in h or "project" in h or "achievement" in h or "summary" in h:
                cur_sec = "exp_proj"
            elif "skill" in h:
                cur_sec = "skills"
            else:
                cur_sec = "other"
            evidence_md_parts.append(ls)
            continue
        if cur_sec == "exclude":
            continue
        evidence_md_parts.append(ls)
        if cur_sec == "exp_proj":
            exp_proj_parts.append(ls)
        elif cur_sec == "skills":
            skills_parts.append(ls)

    base_resumes_raw: List[str] = []
    for _track, (filename, _desc) in resume_files.items():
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
    # Exclude non-evidence sections (Target Roles, Employment Preferences, Contact Info)
    # so desired roles like "Founding Engineer" never count as verified candidate experience.
    full_raw = "\n".join(["\n".join(evidence_md_parts)] + base_resumes_raw)
    corpus = {
        "full_raw": full_raw,
        "full_lower": full_raw.lower(),
        "exp_proj_raw": exp_proj_raw,
        "exp_proj_lower": exp_proj_raw.lower(),
        "skills_raw": skills_raw,
        "skills_lower": skills_raw.lower(),
        "profile_md": profile_md,
    }
    _VERIFIED_CORPUS_CACHE["sig"] = sig
    _VERIFIED_CORPUS_CACHE["corpus"] = corpus
    return corpus


def _get_canonical_profile_experience_years(reference_date: datetime.date) -> Dict[str, Any]:
    """Compute consistent candidate YOE across tracks directly from `profile/core/experience.json`."""
    s = compute_experience_summary(load_profile_bundle(), as_of=reference_date)
    total_years = round((s["full_time_months"] + s["internship_months"]) / 12.0, 2)
    return {
        "full_time_years": s["full_time_years"],
        "internship_years": s["internship_years"],
        "total_years": total_years,
        "effective_years": s["effective_years"],
        "entries": s["roles"],
    }


def get_canonical_profile_experience_summary(
    reference_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Return canonical YOE summary dynamically derived from `profile/core/experience.json`."""
    ref = reference_date or datetime.date.today()
    canon = _get_canonical_profile_experience_years(ref)
    summary_text = (
        f"{canon['effective_years']}y effective "
        f"({canon['full_time_years']}y full-time + {canon['internship_years']}y internship at 0.5x) "
        f"as of {ref.isoformat()}"
    )
    return {**canon, "reference_date": ref.isoformat(), "summary_text": summary_text}


def compute_resume_completeness(resume_text: str, experience_fit: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Deterministically assess whether a resume contains substantive verifiable evidence
    (Experience, Projects, bullets, Education, parsed dates) so short or keyword-stuffed
    resumes cannot receive artificially inflated scores."""
    raw = (resume_text or "").strip()
    non_ws_chars = len(re.sub(r"\s+", "", raw))
    sections = _parse_resume_sections(raw)
    exp_text = sections.get("experience", "")
    proj_text = sections.get("projects", "")
    edu_text = sections.get("education", "")
    skills_text = sections.get("skills", "")

    bullet_count = 0
    for sec_body in (exp_text, proj_text):
        for ln in sec_body.splitlines():
            s = ln.strip()
            if (s.startswith("- ") or s.startswith("* ") or s.startswith("•")) and len(s) >= 20:
                bullet_count += 1

    has_experience_section = len(re.sub(r"\s+", "", exp_text)) >= 50
    has_projects_section = len(re.sub(r"\s+", "", proj_text)) >= 50
    has_education_section = len(re.sub(r"\s+", "", edu_text)) >= 20
    has_skills_section = len(re.sub(r"\s+", "", skills_text)) >= 10
    roles_parsed = (experience_fit or {}).get("roles_parsed") or []
    has_parsed_dates = len(roles_parsed) > 0

    word_count = len(re.findall(r"[A-Za-z0-9+#.-]{2,}", raw))

    # Weighted completeness score in [0.0, 1.0]
    len_score = min(1.0, non_ws_chars / 900.0)
    bullet_score = min(1.0, bullet_count / 6.0)
    section_score = (
        (0.35 if has_experience_section else 0.0)
        + (0.25 if has_projects_section else 0.0)
        + (0.15 if has_education_section else 0.0)
        + (0.15 if has_parsed_dates else 0.0)
        + (0.10 if has_skills_section else 0.0)
    )
    completeness_score = round(min(1.0, 0.30 * len_score + 0.35 * bullet_score + 0.35 * section_score), 3)

    is_stub_resume = non_ws_chars < 120 or word_count < 20
    has_no_exp_or_proj = (not has_experience_section) and (not has_projects_section)
    is_short_or_incomplete = (
        is_stub_resume
        or has_no_exp_or_proj
        or non_ws_chars < 450
        or (bullet_count < 2 and not has_parsed_dates)
    )

    return {
        "char_count": non_ws_chars,
        "word_count": word_count,
        "bullet_count": bullet_count,
        "has_experience_section": has_experience_section,
        "has_projects_section": has_projects_section,
        "has_education_section": has_education_section,
        "has_skills_section": has_skills_section,
        "has_parsed_dates": has_parsed_dates,
        "completeness_score": completeness_score,
        "is_stub_resume": is_stub_resume,
        "has_no_exp_or_proj": has_no_exp_or_proj,
        "is_short_or_incomplete": is_short_or_incomplete,
    }


def _evaluate_experience_fit(resume_text: str, job_info: Dict[str, Any], reference_date: datetime.date) -> Dict[str, Any]:
    cand = estimate_resume_experience_years(resume_text, reference_date=reference_date)
    # Keep candidate YOE consistent across tracks ONLY when a real 1-page resume has parsed
    # work experience dates matching the candidate's identity (never inflate an empty/stub resume).
    bundle = load_profile_bundle()
    res_low_chk = (resume_text or "").lower()
    primary_emp = next((r.company.lower() for r in bundle.experience.roles if not r.is_internship), "")
    has_strong_identity = (
        _is_candidate_resume_text(res_low_chk)
        and bool(cand.get("roles_parsed"))
        and bool(primary_emp and primary_emp in res_low_chk)
    )
    if has_strong_identity:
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
        proven_direct: List[float] = []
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
            proven_direct.append(min(1.0, max(cr_exp, PROJECT_PROOF_WEIGHT * cr_proj)))
        exp_stack_ratio = round(sum(exp_credits) / len(concrete_req), 3) if exp_text_lower else None
        comb_ratio = sum(combined_credits) / len(concrete_req)
        proven_skill_ratio = round(sum(proven_direct) / len(concrete_req), 3)
        eff_stack_ratio = max(exp_stack_ratio or 0.0, 0.92 * comb_ratio)
        # No artificial 40% floor: 0% stack overlap must yield 0.0y relevant experience.
        relevant_years = round(effective_years * min(1.0, max(0.0, eff_stack_ratio * 1.15)), 2)
    else:
        exp_stack_ratio = None
        proven_skill_ratio = None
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
        "proven_skill_ratio": proven_skill_ratio,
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
        "canonical_summary": (
            f"{effective_years}y effective ({cand['full_time_years']}y full-time + "
            f"{cand['internship_years']}y internship at 0.5x) as of {reference_date.isoformat()}"
        ),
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
    is_candidate_resume = _is_candidate_resume_text(full_lower)
    verified_corpus = _get_verified_profile_corpus() if is_candidate_resume else None

    def _partition(items: List[str]) -> Dict[str, Any]:
        in_exp: List[str] = []
        skills_only: List[str] = []
        partial: List[str] = []
        adjacent: List[Dict[str, Any]] = []
        missing: List[str] = []
        profile_backed_missing: List[str] = []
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
            if verified_corpus is not None:
                v_status, v_adj, v_credit = _score_skill_expression(
                    s,
                    verified_corpus["full_lower"],
                    verified_corpus["exp_proj_lower"],
                    verified_corpus["skills_lower"],
                    full_raw=verified_corpus["full_raw"],
                    exp_proj_raw=verified_corpus["exp_proj_raw"],
                    skills_raw=verified_corpus["skills_raw"],
                )
                if status == "MISSING" and (
                    v_status in ("EXACT_EXP", "EXACT_SKILLS")
                    or (v_status == "PARTIAL" and v_credit >= _STATUS_CREDIT["PARTIAL"])
                ):
                    profile_backed_missing.append(s)
                elif status != "MISSING":
                    if v_status == "MISSING":
                        status, adj_hits, credit = "MISSING", [], 0.0
                    elif v_status == "ADJACENT":
                        status, adj_hits, credit = "ADJACENT", v_adj, min(credit, _STATUS_CREDIT["ADJACENT"])
                    elif v_status == "PARTIAL":
                        status, adj_hits, credit = "PARTIAL", v_adj or adj_hits, min(credit, v_credit)
                    elif v_status == "EXACT_SKILLS" and status == "EXACT_EXP":
                        status, credit = "EXACT_SKILLS", min(credit, _STATUS_CREDIT["EXACT_SKILLS"])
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
            "profile_backed_missing": profile_backed_missing,
            "ratio": ratio,
            "concrete_total": concrete_total,
            "concrete_ratio": concrete_ratio,
        }

    core = _partition(job_info.get("required_core_skills", []))
    pref = _partition(job_info.get("preferred_skills", []))
    sec = _partition(job_info.get("secondary_skills", []))

    # Evaluate responsibility/role terms STRICTLY against Experience + Projects + Headline
    # (never inflate responsibility alignment from a bare Skills keyword list).
    resp_list = [str(r) for r in job_info.get("responsibilities", []) if str(r).strip()]
    if resp_list:
        resp_text = " ".join([str(job_info.get("role") or "")] + resp_list)
    else:
        resp_text = " ".join([str(job_info.get("role") or ""), str(job_info.get("description_text") or "")[:3000]])

    evidence_with_headline_raw = f"{sections.get('headline', '')}\n{exp_proj_raw}".strip()
    evidence_with_headline_low = evidence_with_headline_raw.lower()
    resp_terms = [t for t in _extract_meaningful_terms(resp_text) if t not in _RESP_PROSE_FLUFF]
    if resp_terms and evidence_with_headline_low:
        resp_ratio = sum(
            1.0 if _term_present_in(evidence_with_headline_low, t, evidence_with_headline_raw) else 0.0
            for t in resp_terms
        ) / len(resp_terms)
    else:
        resp_ratio = 0.0

    # Measure concrete technical requirement coverage strictly inside Experience + Projects
    conc_req_for_proj = [
        str(s).strip() for s in (job_info.get("required_core_skills") or [])
        if str(s).strip() and _is_concrete_tech_requirement(str(s))
    ]
    exp_proj_only_raw = f"{sections.get('experience', '')}\n{sections.get('projects', '')}".strip()
    exp_proj_only_low = exp_proj_only_raw.lower()
    if conc_req_for_proj and exp_proj_only_low:
        ep_credits = [
            _score_skill_expression(
                req, exp_proj_only_low, exp_proj_only_low, "",
                full_raw=exp_proj_only_raw, exp_proj_raw=exp_proj_only_raw, skills_raw="",
            )[2]
            for req in conc_req_for_proj
        ]
        proj_exp_skill_ratio: Optional[float] = round(sum(ep_credits) / len(conc_req_for_proj), 3)
    elif not exp_proj_only_low:
        proj_exp_skill_ratio = 0.0
    else:
        proj_exp_skill_ratio = None

    semantic = _compute_semantic_similarity(resp_text, full_raw, exp_proj_raw)
    domain_fit = _evaluate_domain_fit(
        str(job_info.get("description_text") or resp_text),
        full_raw,
        job_info,
    )
    education_fit = _evaluate_education_fit(full_raw, job_info)
    exp_fit = _evaluate_experience_fit(resume_text, job_info, reference_date=ref)
    resume_completeness = compute_resume_completeness(resume_text, experience_fit=exp_fit)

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
    elif resume_completeness["has_no_exp_or_proj"]:
        weights.append(0.15)
        scores.append(0.0)
    blended_resp = 0.60 * resp_ratio + 0.40 * semantic["similarity"]
    weights.append(0.12)
    scores.append(blended_resp)
    if domain_fit.get("domain_specified"):
        weights.append(0.08)
        scores.append(domain_fit["domain_fit_ratio"])

    weighted_ratio = (sum(w * s for w, s in zip(weights, scores)) / sum(weights)) if weights else 0.0

    desc_str = str(job_info.get("description_text") or "").strip()
    has_concrete_jd_tech = bool(
        core["concrete_total"] > 0
        or pref["concrete_total"] > 0
        or semantic.get("required_clusters", 0) > 0
        or domain_fit.get("domain_specified")
    )
    has_any_skills = bool(
        job_info.get("required_core_skills")
        or job_info.get("preferred_skills")
        or job_info.get("secondary_skills")
        or resp_list
    )
    is_incomplete_jd = (
        (not has_any_skills and len(desc_str) < 80)
        or (core["ratio"] is None and pref["ratio"] is None and len(resp_terms) < 2 and len(desc_str) < 120)
        or (not has_any_skills and not has_concrete_jd_tech and exp_fit.get("required_min_years") is None)
    )

    return {
        "reference_date": ref.isoformat(),
        "weighted_keyword_ratio": round(weighted_ratio, 3),
        "responsibility_term_ratio": round(resp_ratio, 3),
        "exp_proj_skill_ratio": proj_exp_skill_ratio,
        "semantic_similarity": semantic["similarity"],
        "semantic_clusters_checked": semantic.get("required_clusters", 0),
        "is_incomplete_jd": is_incomplete_jd,
        "resume_completeness": resume_completeness,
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
        "required_profile_backed_missing": core["profile_backed_missing"],
        "required_strict_ratio": round(core["ratio"], 3) if core["ratio"] is not None else None,
        "required_concrete_total": core["concrete_total"],
        "required_concrete_ratio": round(core["concrete_ratio"], 3) if core["concrete_ratio"] is not None else None,
        "preferred_matched": pref["exact"],
        "preferred_partial": pref["partial"],
        "preferred_adjacent": pref["adjacent"],
        "preferred_missing": pref["missing"],
        "preferred_profile_backed_missing": pref["profile_backed_missing"],
        "preferred_strict_ratio": round(pref["ratio"], 3) if pref["ratio"] is not None else None,
        "preferred_concrete_total": pref["concrete_total"],
        "preferred_concrete_ratio": round(pref["concrete_ratio"], 3) if pref["concrete_ratio"] is not None else None,
        "secondary_matched": sec["exact"],
        "secondary_missing": sec["missing"],
        "secondary_profile_backed_missing": sec["profile_backed_missing"],
        "experience_fit": exp_fit,
    }


def check_term_against_profile_corpus(term: str) -> Tuple[str, List[str], float]:
    """Check whether a JD requirement is factually supported by the centralized `profile/` corpus + templates."""
    corpus = _get_verified_profile_corpus()
    return _score_skill_expression(
        term,
        corpus["full_lower"],
        corpus["exp_proj_lower"],
        corpus["skills_lower"],
        full_raw=corpus["full_raw"],
        exp_proj_raw=corpus["exp_proj_raw"],
        skills_raw=corpus["skills_raw"],
    )


def _extract_profile_evidence_blocks() -> List[Dict[str, str]]:
    """Split canonical profile Markdown into named evidence blocks for exact JD-to-evidence lookup."""
    corpus = _get_verified_profile_corpus()
    profile_md = str(corpus.get("profile_md") or "")
    blocks: List[Dict[str, str]] = []
    cur_section = ""
    cur_title = ""
    cur_lines: List[str] = []

    def _flush() -> None:
        if cur_title and cur_lines:
            body = "\n".join(cur_lines).strip()
            if body:
                blocks.append({
                    "section": cur_section,
                    "title": cur_title,
                    "raw": body,
                    "lower": body.lower(),
                })

    for line in profile_md.splitlines():
        s = line.strip()
        if s.startswith("## "):
            _flush()
            cur_section = s[3:].strip()
            cur_title = ""
            cur_lines = []
            sec_low = cur_section.lower()
            if sec_low in ("contact information", "target roles", "employment preferences"):
                cur_section = ""
            elif "achievements" in sec_low or "skills" in sec_low:
                cur_title = cur_section
            continue
        if not cur_section:
            continue
        if s.startswith("### "):
            _flush()
            cur_title = re.split(r"\s+[\u2014\u2013-]\s+", s[4:].strip(), maxsplit=1)[0].strip()
            cur_lines = [s]
            continue
        if s.startswith("#### "):
            _flush()
            cur_title = s[5:].strip()
            cur_lines = [s]
            continue
        cur_lines.append(line)
    _flush()
    return blocks


def build_jd_evidence_map(job_info: Dict[str, Any]) -> Dict[str, Any]:
    """Map every concrete JD requirement directly to exact matching sections/projects in
    the centralized `profile/`, separating verified profile strengths from genuine gaps."""
    blocks = _extract_profile_evidence_blocks()
    seen: Set[str] = set()
    evidenced: Dict[str, Dict[str, Any]] = {}
    partial_or_adjacent: Dict[str, Dict[str, Any]] = {}
    genuine_gaps: List[str] = []

    def _inspect_list(items: List[Any], priority: str) -> None:
        for raw in items or []:
            req = str(raw or "").strip()
            key = req.lower()
            if not req or key in seen:
                continue
            seen.add(key)
            if not _is_concrete_tech_requirement(req):
                continue

            v_status, v_adj, v_credit = check_term_against_profile_corpus(req)
            if v_status in ("EXACT_EXP", "EXACT_SKILLS"):
                sources: List[str] = []
                for blk in blocks:
                    if blk["section"].lower().startswith("core technical skills"):
                        continue
                    st, _, _ = _score_skill_expression(
                        req, blk["lower"], blk["lower"], "",
                        full_raw=blk["raw"], exp_proj_raw=blk["raw"], skills_raw="",
                    )
                    if st in ("EXACT_EXP", "EXACT_SKILLS"):
                        sources.append(blk["title"])
                evidenced[req] = {
                    "priority": priority,
                    "status": "EXACT" if v_status == "EXACT_EXP" else "SKILLS_ONLY",
                    "sources": sources[:6] if sources else ["Core Technical Skills"],
                }
            elif v_status in ("PARTIAL", "ADJACENT"):
                partial_or_adjacent[req] = {
                    "priority": priority,
                    "status": v_status,
                    "adjacent_owned": v_adj[:4],
                }
            else:
                if priority == "required":
                    genuine_gaps.append(req)

    _inspect_list(job_info.get("required_core_skills") or [], "required")
    _inspect_list(job_info.get("preferred_skills") or [], "preferred")
    _inspect_list(job_info.get("secondary_skills") or [], "secondary")

    # Also inspect responsibility/domain technical terms so optimization targets full JD prose
    resp_blob = " ".join(
        [str(job_info.get("domain") or "")]
        + [str(r) for r in (job_info.get("responsibilities") or []) if str(r).strip()]
    ).strip()
    resp_extra_terms: List[str] = []
    if resp_blob:
        for tok in _extract_meaningful_terms(resp_blob):
            if tok in _RESP_PROSE_FLUFF or len(tok) < 3:
                continue
            if tok in _ALL_KNOWN_TECH_TOKENS and tok not in seen:
                resp_extra_terms.append(tok)
    if resp_extra_terms:
        _inspect_list(resp_extra_terms[:18], "responsibility")

    # Recommend top projects from profile based on matched requirements inside project blocks.
    proj_hits: List[Tuple[int, str]] = []
    req_terms = [
        str(x).strip()
        for x in (job_info.get("required_core_skills") or []) + (job_info.get("preferred_skills") or [])
        if str(x).strip() and _is_concrete_tech_requirement(str(x))
    ]
    for blk in blocks:
        if "project" not in blk["section"].lower():
            continue
        hits = 0
        for req in req_terms:
            st, _, cr = _score_skill_expression(
                req, blk["lower"], blk["lower"], "",
                full_raw=blk["raw"], exp_proj_raw=blk["raw"], skills_raw="",
            )
            if st in ("EXACT_EXP", "EXACT_SKILLS"):
                hits += 2
            elif st in ("PARTIAL", "ADJACENT") and cr > 0:
                hits += 1
        if hits > 0:
            proj_hits.append((hits, blk["title"]))
    proj_hits.sort(key=lambda pair: (-pair[0], pair[1]))

    return {
        "evidenced_skills": evidenced,
        "partial_or_adjacent": partial_or_adjacent,
        "genuine_gaps_do_not_fabricate": genuine_gaps,
        "top_matching_projects": [title for _, title in proj_hits[:6]],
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
    profile_backed_missing = telemetry.get("required_profile_backed_missing") or []
    pref_profile_backed = telemetry.get("preferred_profile_backed_missing") or []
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
        "skills_to_surface_from_profile": _clean_str_list(list(profile_backed_missing) + list(pref_profile_backed))[:12],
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
    if profile_backed_missing:
        resume_improvements.insert(
            0,
            f"Surface these VERIFIED profile skills (absent from current draft) directly in WORK EXPERIENCE / PROJECTS / SKILLS: {', '.join(profile_backed_missing[:8])}.",
        )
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





def _compact_jd_text(text: str, max_chars: int = 4200) -> str:
    clean = str(text or "").strip()
    if len(clean) <= max_chars:
        return clean
    head = int(max_chars * 0.62)
    tail = max_chars - head - 40
    return f"{clean[:head]}\n...[truncated]...\n{clean[-tail:]}"


def _build_full_job_payload(job_info: Dict[str, Any], *, include_eligibility_hints: bool = True) -> Dict[str, Any]:
    """Build a complete yet token-efficient job details payload sent to LLMs without duplicate copies."""
    structured = dict(job_info.get("structured_data") or {})
    description_text = str(job_info.get("description_text") or "").strip()
    cleaned_description = str(job_info.get("cleaned_description") or "").strip()
    raw_description = str(job_info.get("raw_description") or "").strip()

    for biased_key in (
        "fit_resume",
        "secondary_resume",
        "match_tier",
        "role_category",
        "role_priority",
        "eligibility_reason",
        "resume_profile",
        "matched_role",
        "resume_match_score",
        "selection_probability",
        "shortlisting_chances",
        "resume_optimization_attempts",
        "resume_best_attempt",
        "resume_page_count",
        "resume_match_summary",
        "baseline_match_score",
        "baseline_selection_probability",
        "dimension_scores",
        "experience_fit",
        "matched_keywords",
        "partial_matches",
        "missing_keywords",
        "missing_mandatory",
        "critical_blockers",
        "applied_caps",
        "gap_analysis",
        "rejection_reasons",
        "resume_improvements",
    ):
        structured.pop(biased_key, None)

    full_jd = description_text or cleaned_description
    if not full_jd and raw_description and not (raw_description.startswith("{") and raw_description.endswith("}")):
        full_jd = raw_description

    payload: Dict[str, Any] = {
        "role": job_info.get("role", ""),
        "company": job_info.get("company", ""),
        "domain": job_info.get("domain", ""),
        "experience": job_info.get("experience", ""),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
        "education": job_info.get("education", ""),
        "location": job_info.get("location", ""),
        "employment_type": job_info.get("employment_type", ""),
        "required_core_skills": job_info.get("required_core_skills", []),
        "preferred_skills": job_info.get("preferred_skills", []),
        "secondary_skills": job_info.get("secondary_skills", []),
        "responsibilities": job_info.get("responsibilities", []),
        "extra": job_info.get("extra", []),
    }
    if full_jd:
        payload["job_description"] = _compact_jd_text(full_jd, max_chars=5500)

    known_keys = set(payload.keys()) | {"core_skills", "role", "company", "salary", "resume_reused", "resume_reuse_mode"}
    extra_structured = {k: v for k, v in structured.items() if k not in known_keys and v not in (None, "", [], {})}
    if extra_structured and include_eligibility_hints:
        payload["additional_job_fields"] = extra_structured

    return payload



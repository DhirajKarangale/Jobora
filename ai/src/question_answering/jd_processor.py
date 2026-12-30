"""JD cleaning and structured processing for the Question Answering module."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from llm.manager import complete_llm
from llm.models import LLMRequest
from shared.job_parsing import _contains_token, _deterministic_clean_jd

logger = logging.getLogger(__name__)

MAX_CLEANED_JD_CHARS = 12000
MAX_LLM_PROCESS_INPUT_CHARS = 9000

# Lines that are purely job-board UI chrome or legal boilerplate.
_NOISE_LINE_PATTERNS = [
    re.compile(r"^\s*(?:apply(?:\s+now|\s+for\s+this\s+job|\s+on\s+company\s+site)?|easy\s+apply|quick\s+apply|save(?:\s+job)?|saved|share(?:\s+this\s+job)?|report\s+this\s+job|show\s+more|show\s+less|see\s+more|read\s+more|back\s+to\s+jobs|skip\s+to\s+(?:main\s+)?content|sign\s+in|log\s+in|create\s+alert|get\s+similar\s+jobs)\s*[.!]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:cookie(?:s)?\s+(?:policy|settings|preferences)|privacy\s+policy|terms\s+(?:of\s+use|of\s+service|and\s+conditions)|all\s+rights\s+reserved|©|\(c\)\s*\d{4}).*$", re.IGNORECASE),
    re.compile(r"^\s*(?:follow\s+us\s+on|connect\s+with\s+us|subscribe\s+to|join\s+our\s+talent\s+network)\b.*$", re.IGNORECASE),
    re.compile(r"^\s*(?:posted|reposted)\s+\d+\s+(?:minute|hour|day|week|month)s?\s+ago\b.*$", re.IGNORECASE),
    re.compile(r"^\s*\d+\+?\s*(?:applicants?|people\s+clicked\s+apply|views?)\s*$", re.IGNORECASE),
]

_EEO_PARAGRAPH_RE = re.compile(
    r"\b(?:equal\s+opportunity\s+employer|equal\s+employment\s+opportunity|without\s+regard\s+to\s+race|protected\s+veteran\s+status|sexual\s+orientation,?\s+gender\s+identity|reasonable\s+accommodation(?:s)?\s+(?:to|for)\s+(?:qualified\s+)?individuals\s+with\s+disabilities|affirmative\s+action\s+employer|e-verify\s+employer|background\s+check\s+may\s+be\s+required)\b",
    re.IGNORECASE,
)

# High-precision catalog of common software engineering & AI skills (live-reloaded from profile/).
from profile_store import load_profile_bundle as _load_profile_bundle


def _get_known_skill_patterns() -> List[tuple[str, str]]:
    return [(item.label, item.token) for item in _load_profile_bundle().skills.jd_skill_catalog]

_EXP_RANGE_RE = re.compile(
    r"\b(\d{1,2}\s*(?:-|–|to)\s*\d{1,2}|\d{1,2}\+?)\s+years?(?:\s+of\s+(?:relevant\s+|professional\s+|hands-on\s+)?experience)?\b",
    re.IGNORECASE,
)

_PROCESS_JD_SYSTEM_PROMPT = """You clean and extract structured details from a raw job description (JD).

Return ONLY a valid JSON object with exactly these keys:
{
  "company": "company name or null",
  "role": "job title or null",
  "domain": "short focus label (e.g. 'Java Backend', 'Full-Stack MERN', 'Frontend React', 'AI / GenAI', 'Backend Python', 'Full-Stack Software Engineer') or ''",
  "experience": "short experience requirement (e.g. '2-4 years', '3+ years') or ''",
  "required_skills": ["exact core tech/skills mentioned in JD"],
  "preferred_skills": ["exact nice-to-have/preferred tech/skills mentioned in JD"],
  "responsibilities": ["short bullet of core responsibility"],
  "summary": "1-2 short plain sentences summarizing what the role requires."
}

RULES:
1. Extract ONLY facts explicitly stated in the JD. Never invent skills, companies, titles, or requirements.
2. Keep skill names clean and canonical (e.g., "Java", "Spring Boot", "REST APIs", "PostgreSQL", "React", "TypeScript", "LangGraph"). Do NOT confuse "Java" and "JavaScript".
3. Keep `required_skills` focused (max 20 items), `preferred_skills` (max 12 items), `responsibilities` (max 8 short items).
4. Set `company` and `role` to null if not clearly stated in the JD.
5. Output ONLY valid JSON. No markdown fences, no extra text."""


def clean_jd_text(raw_jd: str) -> str:
    """Deterministically clean raw JD text by stripping HTML, noise lines, and EEO boilerplate."""
    text = _deterministic_clean_jd(raw_jd or "")
    if not text:
        return ""

    # Normalize weird bullet symbols to plain "- "
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"^[ \t]*[•●▪■◦‣⁃◆◇★☆▪▸▹–—*][ \t]+", "- ", text, flags=re.MULTILINE)

    # Filter out individual UI-chrome lines and standalone EEO/legal paragraphs
    paragraphs = re.split(r"\n{2,}", text)
    kept_paragraphs: List[str] = []
    for para in paragraphs:
        p_stripped = para.strip()
        if not p_stripped:
            continue
        if len(p_stripped) > 80 and _EEO_PARAGRAPH_RE.search(p_stripped):
            continue
        kept_lines: List[str] = []
        for line in p_stripped.splitlines():
            ls = line.strip()
            if not ls:
                continue
            if any(pat.match(ls) for pat in _NOISE_LINE_PATTERNS):
                continue
            # Drop lines made solely of punctuation/separators
            if re.fullmatch(r"[\W_]+", ls):
                continue
            # Remove trailing/leading redundant spaces
            ls = re.sub(r"[ \t]+", " ", ls)
            kept_lines.append(ls)
        if kept_lines:
            kept_paragraphs.append("\n".join(kept_lines))

    cleaned = "\n\n".join(kept_paragraphs).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    if len(cleaned) > MAX_CLEANED_JD_CHARS:
        cleaned = cleaned[:MAX_CLEANED_JD_CHARS].rsplit("\n", 1)[0].strip()
    return cleaned


def _dedupe_strings(items: Any, *, max_items: int = 20, max_len: int = 160) -> List[str]:
    if not isinstance(items, list):
        return []
    seen: set[str] = set()
    out: List[str] = []
    for item in items:
        s = re.sub(r"\s+", " ", str(item or "")).strip().strip("-• ")
        if not s:
            continue
        s = s[:max_len].strip()
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def _clean_optional_str(val: Any, max_len: int = 200) -> Optional[str]:
    if val is None:
        return None
    s = re.sub(r"\s+", " ", str(val)).strip()
    if not s or s.lower() in ("null", "none", "n/a", "na", "not provided", "unknown"):
        return None
    return s[:max_len]


def _infer_domain_from_skills(role: str, skills: List[str], text_low: str) -> str:
    combined_low = f"{role} {' '.join(skills)}".lower()
    skill_low = {s.lower() for s in skills}

    # Score every track dynamically from profile/rules/tracks.json (zero hardcoded track count/names).
    bundle = _load_profile_bundle()
    tracks_ordered = sorted(bundle.tracks.tracks.values(), key=lambda t: t.priority)
    track_hits: Dict[str, int] = {}
    for spec in tracks_ordered:
        kws = list(spec.tech_family_keywords or [])
        sig = spec.signals or {}
        for kfield in ("deep_keywords", "core_keywords", "light_keywords"):
            kws.extend(str(x) for x in (sig.get(kfield) or []))
        seen_kw: set[str] = set()
        hits = 0
        for kw in kws:
            kl = str(kw or "").strip().lower()
            if not kl or kl in seen_kw:
                continue
            seen_kw.add(kl)
            if _contains_token(combined_low, kl):
                hits += 1
        if spec.id.lower() in combined_low and _contains_token(combined_low, spec.id.lower()):
            hits += 2
        if hits > 0:
            track_hits[spec.id] = hits

    has_react = any(_contains_token(combined_low, t) for t in ("react", "next.js", "angular", "vue.js"))
    has_node = any(_contains_token(combined_low, t) for t in ("node.js", "express.js", "nestjs", "mern"))
    has_python = any(_contains_token(combined_low, t) for t in ("python", "fastapi", "django"))

    # Check dynamic track matches first (highest hit count, breaking ties by track priority)
    if track_hits:
        best_spec = max(
            (t for t in tracks_ordered if t.id in track_hits),
            key=lambda t: (track_hits[t.id], -t.priority),
        )
        bid = best_spec.id
        if bid == "AI" and (has_react or has_node):
            return "Full-Stack AI"
        if bid == "AI":
            return "AI / GenAI"
        if bid == "Java" and has_react:
            return "Full-Stack Java"
        if bid == "Java":
            return best_spec.display_name
        if bid == "MERN" and has_node and has_react:
            return "Full-Stack MERN"
        if bid == "MERN" and has_react and not has_python and not has_node:
            return "Frontend React"
        if bid == "MERN" and has_node and not has_react:
            return "Node.js Backend"
        if has_react and has_node:
            return f"Full-Stack {best_spec.display_name}"
        return best_spec.display_name

    if has_react and not has_python and not has_node:
        return "Frontend React"
    if has_python and not has_react:
        return "Python Backend"
    if has_node:
        return "Node.js Backend"
    if "full stack" in text_low or "full-stack" in text_low or "fullstack" in text_low:
        return "Full-Stack Engineering"
    if "backend" in text_low or "back-end" in text_low:
        return "Backend Engineering"
    if "frontend" in text_low or "front-end" in text_low:
        return "Frontend Engineering"
    if skill_low:
        return "Software Engineering"
    return ""


def _build_keywords(
    *,
    role: str,
    domain: str,
    required_skills: List[str],
    preferred_skills: List[str],
) -> List[str]:
    seen: set[str] = set()
    keywords: List[str] = []
    for raw in [*required_skills, *preferred_skills, domain, role]:
        clean = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not clean:
            continue
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            keywords.append(clean)
    return keywords[:35]


def extract_jd_deterministic(
    cleaned_jd: str,
    *,
    company: Optional[str] = None,
    role: Optional[str] = None,
) -> Dict[str, Any]:
    """Fast, zero-LLM deterministic JD metadata extraction (used as fallback or for legacy sessions)."""
    text = (cleaned_jd or "").strip()
    text_low = text.lower()

    found_skills: List[str] = []
    seen: set[str] = set()
    for label, token in _get_known_skill_patterns():
        if label.lower() in seen:
            continue
        if _contains_token(text_low, token):
            seen.add(label.lower())
            found_skills.append(label)

    # Extract basic experience requirement
    exp_match = _EXP_RANGE_RE.search(text)
    experience = exp_match.group(0).strip() if exp_match else ""

    # Heuristic role/company extraction from explicit labels
    extracted_role = _clean_optional_str(role)
    if not extracted_role:
        rm = re.search(r"^(?:role|position|job\s+title|title)\s*:\s*(.+)$", text, flags=re.IGNORECASE | re.MULTILINE)
        if rm:
            extracted_role = _clean_optional_str(rm.group(1), max_len=140)

    extracted_company = _clean_optional_str(company)
    if not extracted_company:
        cm = re.search(r"^(?:company|organization|employer)\s*:\s*(.+)$", text, flags=re.IGNORECASE | re.MULTILINE)
        if cm:
            extracted_company = _clean_optional_str(cm.group(1), max_len=140)

    # Split responsibilities lines that start with "- " under a responsibilities-like header, or short bullet lines
    responsibilities: List[str] = []
    in_resp = False
    for line in text.splitlines():
        ls = line.strip()
        if re.match(r"^(?:key\s+)?responsibilities|what\s+you(?:'ll|\s+will)\s+do|role\s+overview|day[\s-]to[\s-]day", ls, re.IGNORECASE):
            in_resp = True
            continue
        if in_resp and re.match(r"^(?:requirements|qualifications|must\s+have|preferred|nice\s+to\s+have|benefits|about\s+(?:us|the\s+company)|perks|skills)", ls, re.IGNORECASE):
            in_resp = False
            continue
        if in_resp and ls.startswith("- "):
            bullet = ls[2:].strip()
            if 15 <= len(bullet) <= 180:
                responsibilities.append(bullet)
                if len(responsibilities) >= 6:
                    break

    domain = _infer_domain_from_skills(extracted_role or "", found_skills, text_low)
    summary = ""
    if extracted_role and found_skills:
        summary = f"{extracted_role} role focusing on {', '.join(found_skills[:5])}."
    elif found_skills:
        summary = f"Role focused on {', '.join(found_skills[:5])}."

    return {
        "company": extracted_company,
        "role": extracted_role,
        "domain": domain,
        "experience": experience,
        "requiredSkills": found_skills[:20],
        "preferredSkills": [],
        "responsibilities": responsibilities,
        "summary": summary,
        "keywords": _build_keywords(
            role=extracted_role or "",
            domain=domain,
            required_skills=found_skills[:20],
            preferred_skills=[],
        ),
    }


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_processed_json(raw: str) -> Optional[Dict[str, Any]]:
    cleaned = _strip_json_fences(raw)
    candidates = [cleaned]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        sub = cleaned[start : end + 1]
        if sub != cleaned:
            candidates.append(sub)

    for cand in candidates:
        try:
            data = json.loads(cand)
            if isinstance(data, dict):
                return data
        except (ValueError, TypeError):
            continue
    return None


def process_jd(
    raw_jd: str,
    *,
    company: Optional[str] = None,
    role: Optional[str] = None,
) -> Dict[str, Any]:
    """Clean and structurally process a submitted/updated JD for reuse across all session questions."""
    cleaned_jd = clean_jd_text(raw_jd)
    if not cleaned_jd:
        raise ValueError("Job description cannot be empty.")

    manual_company = _clean_optional_str(company)
    manual_role = _clean_optional_str(role)

    fallback = extract_jd_deterministic(
        cleaned_jd,
        company=manual_company,
        role=manual_role,
    )

    llm_input = cleaned_jd[:MAX_LLM_PROCESS_INPUT_CHARS]
    if len(cleaned_jd) > MAX_LLM_PROCESS_INPUT_CHARS:
        llm_input = llm_input.rsplit("\n", 1)[0].strip()

    prompt_bits: List[str] = []
    if manual_role:
        prompt_bits.append(f"Provided role hint: {manual_role}")
    if manual_company:
        prompt_bits.append(f"Provided company hint: {manual_company}")
    prompt_bits.append(f"RAW CLEANED JD:\n{llm_input}")
    prompt_bits.append("Extract the structured JD details as JSON:")

    provider = None
    model = None
    latency_ms = None
    parsed: Optional[Dict[str, Any]] = None

    try:
        response = complete_llm(
            LLMRequest(
                prompt="\n\n".join(prompt_bits),
                system_prompt=_PROCESS_JD_SYSTEM_PROMPT,
                temperature=0.05,
                max_tokens=700,
                timeout=35.0,
                tier="balanced",
                metadata={"module": "question_answering_jd_process"},
            )
        )
        provider = response.provider
        model = response.model
        latency_ms = round(response.latency_ms, 1)
        parsed = _parse_processed_json(response.text)
    except Exception as err:
        logger.warning("LLM JD processing failed; using deterministic extraction fallback: %s", err)

    if parsed:
        ext_company = manual_company or _clean_optional_str(parsed.get("company")) or fallback["company"]
        ext_role = manual_role or _clean_optional_str(parsed.get("role")) or fallback["role"]
        req_skills = _dedupe_strings(parsed.get("required_skills"), max_items=20, max_len=60)
        pref_skills = _dedupe_strings(parsed.get("preferred_skills"), max_items=12, max_len=60)
        # Merge in high-confidence deterministic skills that weren't captured if LLM returned few.
        if len(req_skills) < 3 and fallback["requiredSkills"]:
            merged_seen = {s.lower() for s in req_skills + pref_skills}
            for s in fallback["requiredSkills"]:
                if s.lower() not in merged_seen:
                    req_skills.append(s)
                    merged_seen.add(s.lower())
        responsibilities = _dedupe_strings(parsed.get("responsibilities"), max_items=8, max_len=200) or fallback["responsibilities"]
        experience = _clean_optional_str(parsed.get("experience"), max_len=100) or fallback["experience"]
        domain = _clean_optional_str(parsed.get("domain"), max_len=100) or _infer_domain_from_skills(
            ext_role or "", req_skills, cleaned_jd.lower()
        )
        summary = _clean_optional_str(parsed.get("summary"), max_len=360) or fallback["summary"]
    else:
        ext_company = fallback["company"]
        ext_role = fallback["role"]
        req_skills = fallback["requiredSkills"]
        pref_skills = fallback["preferredSkills"]
        responsibilities = fallback["responsibilities"]
        experience = fallback["experience"]
        domain = fallback["domain"]
        summary = fallback["summary"]

    processed_jd: Dict[str, Any] = {
        "company": ext_company,
        "role": ext_role,
        "domain": domain,
        "experience": experience,
        "requiredSkills": req_skills,
        "preferredSkills": pref_skills,
        "responsibilities": responsibilities,
        "summary": summary,
        "keywords": _build_keywords(
            role=ext_role or "",
            domain=domain,
            required_skills=req_skills,
            preferred_skills=pref_skills,
        ),
    }

    return {
        "cleanedJd": cleaned_jd,
        "company": ext_company,
        "role": ext_role,
        "processedJd": processed_jd,
        "provider": provider,
        "model": model,
        "latencyMs": latency_ms,
    }

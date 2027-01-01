import ast
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from shared.job_parsing import ELIGIBILITY_MODELS
from shared.resume_models import ResumeMatchEvaluation
from agents.resume_optimization.evidence_library import select_evidence_blocks
from agents.resume_optimization.jd_tailoring import (
    analyze_jd_requirements,
    build_project_evidence_payload,
    build_resume_tailoring_profile_digest,
    find_cross_entity_misattributions,
    map_jd_to_verified_profile,
    rank_project_highlights_for_jd,
)
from agents.resume_optimization.projects_catalog import (
    build_project_catalog_prompt_payload,
    get_project_catalog,
    lookup_catalog_project,
)
from agents.resume_optimization.prompts import (
    get_one_page_content_condense_prompt,
    get_resume_grounding_repair_prompt,
    get_resume_rules_repair_prompt,
    get_resume_slot_optimization_prompt,
)
from agents.resume_optimization.rules_validator import validate_latex_against_rules
from agents.resume_optimization.template import (
    ResumeContentSlots,
    ResumeTemplate,
    parse_resume_template,
    render_template_latex,
    template_to_prompt_payload,
)
from llm import AllTokensExhaustedException, get_llm_response
from resume.grounding_verifier import verify_tailored_resume_grounding
from utils.parser import extract_json
from utils.profile_parser import build_full_evidence_profile, parse_candidate_profile
from shared.resume_analysis import _term_present_in, build_jd_evidence_map, extract_resume_text_for_matching

logger = logging.getLogger(__name__)

_MAX_RULE_REPAIR_ROUNDS = 1


def _strip_thinking_and_fences(raw_text: str) -> str:
    text = str(raw_text or "")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"</?think>", "", text, flags=re.IGNORECASE)
    text = text.strip()
    fence_match = re.search(r"```(?:latex|tex)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match and "\\documentclass" in fence_match.group(1):
        text = fence_match.group(1).strip()
    else:
        text = re.sub(r"^```(?:latex|tex)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```\s*$", "", text)
    return text.strip()


def extract_latex_document(raw_output: str) -> str:
    cleaned = _strip_thinking_and_fences(raw_output)
    doc_start = cleaned.find(r"\documentclass")
    doc_end = cleaned.rfind(r"\end{document}")
    if doc_start == -1 or doc_end == -1 or doc_end <= doc_start:
        raise ValueError("LLM output did not contain a complete \\documentclass ... \\end{document} block.")
    return cleaned[doc_start : doc_end + len(r"\end{document}")].strip()


def _strip_latex_comments(text: str) -> str:
    out_lines: List[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith("%"):
            continue
        out_lines.append(re.sub(r"(?<!\\)%.*$", "", line))
    return "\n".join(out_lines)


def _check_balanced_braces(text: str) -> bool:
    code = _strip_latex_comments(text)
    depth = 0
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _check_balanced_environments(text: str) -> Tuple[bool, List[str]]:
    code = _strip_latex_comments(text)
    stack: List[str] = []
    for m in re.finditer(r"\\(begin|end)\{([^}]+)\}", code):
        kind, env = m.group(1), m.group(2).strip()
        if kind == "begin":
            stack.append(env)
        else:
            if not stack or stack[-1] != env:
                msg = (
                    f"Mismatched \\end{{{env}}} (expected \\end{{{stack[-1]}}})."
                    if stack
                    else f"Unexpected \\end{{{env}}}."
                )
                return False, [msg]
            stack.pop()
    if stack:
        return False, [f"Unclosed LaTeX environment(s): {', '.join(stack)}."]
    return True, []


def validate_latex_structure(latex_source: str, reference_latex: str = "") -> Tuple[bool, List[str]]:
    issues: List[str] = []
    if r"\documentclass" not in latex_source:
        issues.append("Missing \\documentclass declaration.")
    if latex_source.count(r"\begin{document}") != 1:
        issues.append("Document must contain exactly one \\begin{document}.")
    if latex_source.count(r"\end{document}") != 1:
        issues.append("Document must contain exactly one \\end{document}.")
    if not _check_balanced_braces(latex_source):
        issues.append("Unbalanced LaTeX braces detected.")
    envs_ok, env_issues = _check_balanced_environments(latex_source)
    if not envs_ok:
        issues.extend(env_issues)
    if reference_latex:
        ref_email = re.search(r"mailto:([^}\s]+)", reference_latex)
        if ref_email and ref_email.group(1).lower() not in latex_source.lower():
            issues.append(f"Contact email '{ref_email.group(1)}' was dropped during optimization.")
        if "EDUCATION" in reference_latex.upper() and "EDUCATION" not in latex_source.upper():
            issues.append("EDUCATION section was dropped during optimization.")
    return len(issues) == 0, issues


_DICT_LEAK_RE = re.compile(
    r"""(?:['"]text['"]\s*:|\{\s*['"][a-z_]+['"]\s*:|['"][a-z_]+['"]\s*:\s*['"])""",
    re.IGNORECASE,
)


def _extract_clean_slot_text(raw_val: Any) -> str:
    """Safely extract plain string from an LLM slot field, unwrapping/blocking dict leaks."""
    val = raw_val
    for _ in range(3):
        if isinstance(val, dict):
            extracted = (
                val.get("text")
                or val.get("bullet")
                or val.get("value")
                or val.get("content")
                or val.get("description")
            )
            if extracted is None:
                return ""
            val = extracted
            continue
        s = str(val or "").strip()
        if not s:
            return ""
        if s.startswith("{") and s.endswith("}") and ("'text'" in s or '"text"' in s or ":" in s):
            try:
                parsed = ast.literal_eval(s)
                if isinstance(parsed, dict):
                    val = parsed
                    continue
            except Exception:
                return ""
        if _DICT_LEAK_RE.search(s):
            return ""
        return s
    return ""


def _get_allowed_catalog_urls() -> Set[str]:
    urls: Set[str] = set()
    for proj in get_project_catalog().values():
        if proj.url:
            urls.add(proj.url.strip())
        for raw_href in proj.inline_links.values():
            m = re.search(r"\\href\{([^}]+)\}", raw_href)
            if m:
                urls.add(m.group(1).strip())
    return urls


def _shorten_summary_to_limit(text: str, max_len: Optional[int] = None) -> str:
    if max_len is None:
        max_len = load_profile_bundle().resume_layout_rules.bounds.summary_max_chars
    clean = re.sub(r"\*\*", "", str(text or "")).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean if clean.endswith(".") else (clean.rstrip(".") + "." if len(clean) < max_len else clean[: max_len - 1].rstrip(" ,;:-") + ".")
    # Prefer first complete sentence if it fits
    first_sent = re.split(r"(?<=\.)\s+", clean, maxsplit=1)[0].strip()
    if 40 <= len(first_sent) <= max_len:
        return first_sent if first_sent.endswith(".") else first_sent + "."
    trimmed = clean[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-.")
    return (trimmed + ".") if trimmed else clean[: max_len - 1] + "."


_DANGLING_CONNECTORS: Set[str] = {
    "and", "or", "with", "for", "via", "using", "through", "to", "of", "in",
    "on", "from", "across", "into", "by", "as", "at", "that", "which", "while",
    "over", "under", "approx.", "approx", "without", "between", "within",
    "toward", "towards", "around", "about", "both", "either", "neither",
    "where", "when", "each", "every", "their", "its", "our", "the", "a", "an",
    "&", ",", ";", ":", "-", "+", "/",
}


def _trim_comma_list_to_limit(text: str, max_len: int) -> str:
    """Trim a comma-separated SKILLS value cleanly before max_len without breaking parentheticals."""
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".,; ")
    if len(cleaned) <= max_len:
        return cleaned
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in cleaned:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
            continue
        buf.append(ch)
    if buf:
        item = "".join(buf).strip()
        if item:
            parts.append(item)

    kept: List[str] = []
    cur_len = 0
    for p in parts:
        add_len = len(p) + (2 if kept else 0)
        if kept and cur_len + add_len > max_len:
            break
        if len(p) > max_len and not kept:
            break
        kept.append(p)
        cur_len += add_len
    if kept:
        return ", ".join(kept).rstrip(".,; ")
    return cleaned[:max_len].rsplit(" ", 1)[0].rstrip(".,; ")


def _smart_trim_bullet_to_limit(bullet_text: str, max_plain_len: int = 120) -> str:
    """Cleanly trim an over-length bullet to <= max_plain_len preserving **bold** pairs & trailing period."""
    raw = _ensure_trailing_period(re.sub(r"\s+", " ", str(bullet_text or "")).strip())
    if len(re.sub(r"\*\*", "", raw)) <= max_plain_len:
        return raw

    tokens = re.findall(r"(?:\*\*[^*]+\*\*|\S)+", raw)
    if not tokens:
        return raw

    kept: List[str] = []
    cur_plain = 0
    limit = max(20, max_plain_len - 1)  # reserve 1 char for '.'
    for tok in tokens:
        tok_plain = re.sub(r"\*\*", "", tok)
        add_len = len(tok_plain) + (1 if kept else 0)
        if kept and cur_plain + add_len > limit:
            break
        kept.append(tok)
        cur_plain += add_len

    while len(kept) > 1 and len(" ".join(kept).split()) > 3:
        last_plain = re.sub(r"\*\*", "", kept[-1]).strip(".,;: ").lower()
        if last_plain in _DANGLING_CONNECTORS or not last_plain:
            kept.pop()
        else:
            break

    joined = " ".join(kept).strip()
    joined = re.sub(r"[,;:\-+&/]+$", "", joined).strip()
    trimmed = _ensure_trailing_period(joined.rstrip("."))
    if len(re.sub(r"\*\*", "", trimmed)) > max_plain_len and len(kept) > 1 and len(" ".join(kept).split()) > 3:
        kept.pop()
        while len(kept) > 1 and len(" ".join(kept).split()) > 3 and re.sub(r"\*\*", "", kept[-1]).strip(".,;: ").lower() in _DANGLING_CONNECTORS:
            kept.pop()
        trimmed = _ensure_trailing_period(re.sub(r"[,;:\-+&/]+$", "", " ".join(kept).strip()).rstrip("."))
    return trimmed


from profile_store import load_profile_bundle

def _get_summary_max_chars() -> int:
    return load_profile_bundle().resume_layout_rules.bounds.summary_max_chars


def _format_summary_with_prefix(raw_text: str, max_len: Optional[int] = None) -> str:
    """Format a summary string with mandatory 'Summary: ' prefix within A8 max_len chars."""
    limit = max_len if max_len is not None else _get_summary_max_chars()
    clean = re.sub(r"\*\*", "", str(raw_text or "")).strip()
    clean = re.sub(r"^summary:\s*", "", clean, flags=re.IGNORECASE).strip()
    if not clean:
        return ""
    return _shorten_summary_to_limit(f"Summary: {clean}", limit)


def _coerce_prefixed_summary(
    raw_summary: Any,
    default_summary: str,
    label: str,
    *,
    shrink_mode: bool = False,
) -> str:
    """Coerce an LLM summary slot with mandatory 'Summary: ' prefix and period without needlessly reverting."""
    raw_clean = re.sub(r"\*\*", "", _extract_clean_slot_text(raw_summary)).strip()
    body = re.sub(r"^summary:\s*", "", raw_clean, flags=re.IGNORECASE).strip()
    if not body:
        return default_summary
    cand_clean = _ensure_trailing_period(f"Summary: {body}")
    a8_max = _get_summary_max_chars()
    max_len = min(175, max(120, len(default_summary)), a8_max) if shrink_mode and default_summary else a8_max
    if len(cand_clean) > max_len:
        shortened = _shorten_summary_to_limit(cand_clean, max_len)
        if shortened and len(shortened) >= 35 and shortened.lower().startswith("summary: "):
            return shortened
    return cand_clean[:max_len].rstrip(" ,;:-.") + "." if len(cand_clean) > max_len else cand_clean


def _fit_catalog_highlights(
    highlights: List[str],
    count: int,
    jd_analysis: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Select `count` highlights prioritizing JD relevance + quantified metrics (instead of shortest only)."""
    if count <= 0 or not highlights:
        return []
    if len(highlights) == count:
        return list(highlights)
    if len(highlights) > count:
        if jd_analysis:
            ranked = rank_project_highlights_for_jd(highlights, jd_analysis)
            return ranked[:count]
        ranked_indices = sorted(
            range(len(highlights)),
            key=lambda i: (0 if len(re.sub(r"\*\*", "", highlights[i])) <= 210 else 1, abs(len(re.sub(r"\*\*", "", highlights[i])) - 115)),
        )[:count]
        return [highlights[i] for i in sorted(ranked_indices)]
    return list(highlights)


def _ensure_trailing_period(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return s
    return s if s.endswith(".") else s + "."


def _build_factual_profile_truth() -> str:
    try:
        digest = build_resume_tailoring_profile_digest()
        if digest:
            return digest
    except Exception:
        pass
    parsed = parse_candidate_profile()
    full_evidence = build_full_evidence_profile(str(parsed.get("profile_text") or ""))
    if full_evidence:
        return full_evidence
    compact = str(parsed.get("compact_profile") or "").strip()
    if compact:
        return compact[:6000]
    return str(parsed.get("profile_text") or "")[:12000]


def _select_relevant_catalog_projects(
    catalog_payload: List[Dict[str, Any]],
    job_info: Dict[str, Any],
    template_titles: Set[str],
    max_projects: int = 6,
) -> List[Dict[str, Any]]:
    """Select the top-K most JD-relevant catalog projects using FULL highlights + tech_labels."""
    if len(catalog_payload) <= max_projects:
        return catalog_payload

    jda = analyze_jd_requirements(job_info)
    mapped = map_jd_to_verified_profile(jda, job_info)
    detailed, _ = build_project_evidence_payload(
        catalog_payload,
        mapped.get("ranked_projects") or [],
        jda,
        always_include_titles=template_titles,
        max_detailed=max_projects,
    )
    return detailed


def _normalize_infy_role(raw_role: Any, orig_role: str) -> str:
    clean = re.sub(r"\*\*", "", str(raw_role or "")).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean or not orig_role:
        return orig_role
    if len(clean) > 72:
        clean = clean[:72].rsplit(" ", 1)[0].strip(" -(")
    roles = load_profile_bundle().experience.roles
    primary = next((r for r in roles if not r.is_internship and r.is_current), None) or next((r for r in roles if not r.is_internship), None)
    base_title = primary.base_title if primary else ""
    base_low = base_title.lower()
    if base_low and orig_role.lower().startswith(base_low):
        if clean.lower().startswith(base_low):
            return clean if len(clean) <= 72 else orig_role
        clean_spec = clean.strip("() ")
        combined = f"{base_title} ({clean_spec})"
        return combined if len(combined) <= 72 else orig_role
    return clean


def _coerce_slots_strictly(
    template: ResumeTemplate,
    raw_slots: Dict[str, Any],
    shrink_mode: bool = False,
    allow_length_overflow: bool = False,
    include_saral: bool = False,
    jd_analysis: Optional[Dict[str, Any]] = None,
    fallback_primary_blocks: Optional[List[str]] = None,
) -> ResumeContentSlots:
    """
    Map LLM JSON flexibly into template slots while preserving factual companies/dates/URLs,
    verified internship inclusion, dynamic layout bounds, and JD-ranked project highlights.
    """
    bundle = load_profile_bundle()
    bd = bundle.resume_layout_rules.bounds
    catalog = get_project_catalog()
    valid_sections = list(bundle.resume_layout_rules.required_section_order)

    # 0. Optional Section Reordering
    raw_order = raw_slots.get("section_order")
    section_order: Optional[List[str]] = None
    if not shrink_mode and isinstance(raw_order, list):
        norm_order = [("WORK EXPERIENCE" if str(s).strip().upper() == "EXPERIENCE" else str(s).strip().upper()) for s in raw_order]
        if len(norm_order) == len(valid_sections) and set(norm_order) == set(valid_sections):
            section_order = norm_order
    if section_order is None:
        section_order = list(template.section_order)

    # 1. ROLE / Headline (up to headline_max_chars, never silently reverted if clean)
    raw_headline = _extract_clean_slot_text(raw_slots.get("headline"))
    clean_hl = re.sub(r"\*\*", "", raw_headline).strip()
    if not clean_hl:
        headline = template.headline
    elif len(clean_hl) > bd.headline_max_chars:
        headline = _trim_headline_to_limit(clean_hl, bd.headline_max_chars) or template.headline
    else:
        headline = clean_hl

    # 2. SKILLS (dynamic row bounds from resume_layout_rules.json; both labels and skills rewritten freely)
    llm_skills = raw_slots.get("skills") if isinstance(raw_slots.get("skills"), list) else []
    valid_llm_skills = [c for c in llm_skills if isinstance(c, dict) and _extract_clean_slot_text(c.get("value"))]
    skills_out: List[Tuple[str, str]] = []
    if bd.skill_rows_min <= len(valid_llm_skills) <= bd.skill_rows_max and not shrink_mode:
        for idx, cand in enumerate(valid_llm_skills):
            orig = template.skills[idx] if idx < len(template.skills) else template.skills[-1]
            cand_label = re.sub(r"\*\*", "", _extract_clean_slot_text(cand.get("label"))).strip().rstrip(":.")
            chosen_label = f"{cand_label}:" if (cand_label and len(cand_label) >= 2) else orig.label
            if len(chosen_label) > 42:
                chosen_label = chosen_label[:41].rstrip(": ") + ":"
            val_clean = _extract_clean_slot_text(cand.get("value")).rstrip(".,; ")
            max_val_len = max(120, 420 - len(chosen_label) - 2)
            if len(val_clean) > max_val_len:
                val_clean = _trim_comma_list_to_limit(val_clean, max_val_len)
            skills_out.append((chosen_label, val_clean or orig.value.rstrip(".")))
    else:
        for idx, orig in enumerate(template.skills):
            cand = llm_skills[idx] if idx < len(llm_skills) and isinstance(llm_skills[idx], dict) else {}
            cand_label = re.sub(r"\*\*", "", _extract_clean_slot_text(cand.get("label"))).strip().rstrip(":.")
            chosen_label = f"{cand_label}:" if (not shrink_mode and cand_label and 2 <= len(cand_label) <= 40) else orig.label
            val_clean = _extract_clean_slot_text(cand.get("value")).rstrip(".,; ")
            max_val_len = len(orig.value) if shrink_mode else max(180, 420 - len(chosen_label) - 2)
            if val_clean and len(val_clean) > max_val_len:
                trimmed_val = _trim_comma_list_to_limit(val_clean, max_val_len)
                val_clean = trimmed_val or val_clean
            if not val_clean or len(val_clean) < 15:
                val_clean = orig.value.rstrip(".")
                chosen_label = orig.label
            skills_out.append((chosen_label, val_clean))

    # 3. WORK EXPERIENCE (primary role + optional verified internship; preserve internship if requested by policy)
    llm_exps = raw_slots.get("experience") if isinstance(raw_slots.get("experience"), list) else []
    exps_out: List[List[str]] = []
    exp_summaries_out: List[str] = []
    exp_roles_out: List[str] = []
    exp_headers_out: List[Dict[str, str]] = []

    _bundle_roles = bundle.experience.roles
    _primary_role = next((r for r in _bundle_roles if not r.is_internship and r.is_current), None) or next((r for r in _bundle_roles if not r.is_internship), None)
    _primary_company = _primary_role.company if _primary_role else ""
    infy_tpl = template.experiences[0]
    infy_cand = next(
        (e for e in llm_exps if isinstance(e, dict) and _primary_company and _primary_company.lower() in str(e.get("company") or "").lower()),
        llm_exps[0] if llm_exps and isinstance(llm_exps[0], dict) else {},
    )
    infy_role = infy_tpl.role_title if shrink_mode else _normalize_infy_role(infy_cand.get("role"), infy_tpl.role_title)
    exp_roles_out.append(infy_role)
    exp_headers_out.append({
        "header_date_suffix": infy_tpl.header_date_suffix,
        "header_line": infy_tpl.header_line,
        "company_line": infy_tpl.company_line,
    })
    default_infy_sum = _format_summary_with_prefix(infy_tpl.summary)
    exp_summaries_out.append(
        _coerce_prefixed_summary(infy_cand.get("summary"), default_infy_sum, _primary_company or "Experience", shrink_mode=shrink_mode)
    )

    cand_infy_bullets = [
        _extract_clean_slot_text(b)
        for b in (infy_cand.get("bullets") if isinstance(infy_cand.get("bullets"), list) else [])
        if _extract_clean_slot_text(b)
    ]
    if cand_infy_bullets:
        bullets_out: List[str] = []
        max_allowed = 215 if not shrink_mode else 185
        for cand_b in cand_infy_bullets[: bd.primary_role_bullets_max]:
            cand_b = _ensure_trailing_period(cand_b)
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            if plain_len > max_allowed:
                cand_b = _smart_trim_bullet_to_limit(cand_b, max_allowed)
            if len(re.sub(r"\*\*", "", cand_b)) >= 20:
                bullets_out.append(cand_b)
        if not bullets_out:
            bullets_out = [_ensure_trailing_period(b) for b in infy_tpl.bullets]
        elif not shrink_mode and len(bullets_out) < bd.primary_role_bullets_min:
            # Top up sparse primary-role bullets from verified evidence blocks / template bullets
            # so key enterprise systems and quantified metrics are never silently omitted.
            seen_prefixes = {re.sub(r"\W+", "", b.lower())[:28] for b in bullets_out}
            for fb_b in list(fallback_primary_blocks or []) + list(infy_tpl.bullets):
                if len(bullets_out) >= bd.primary_role_bullets_min:
                    break
                fb_clean = _ensure_trailing_period(_extract_clean_slot_text(fb_b))
                key = re.sub(r"\W+", "", fb_clean.lower())[:28]
                if len(re.sub(r"\*\*", "", fb_clean)) < 20 or key in seen_prefixes:
                    continue
                if len(re.sub(r"\*\*", "", fb_clean)) > max_allowed:
                    fb_clean = _smart_trim_bullet_to_limit(fb_clean, max_allowed)
                bullets_out.append(fb_clean)
                seen_prefixes.add(key)
        exps_out.append(bullets_out)
    else:
        exps_out.append([_ensure_trailing_period(b) for b in infy_tpl.bullets])

    # Optional 2nd verified role loaded dynamically from profile/core/experience.json
    _intern_role = next((r for r in _bundle_roles if r.is_internship), None)
    saral_tpl = template.experiences[1] if len(template.experiences) > 1 else None
    saral_cand = next(
        (e for e in llm_exps if isinstance(e, dict) and _intern_role and _intern_role.company.split()[0].lower() in str(e.get("company") or "").lower()),
        None,
    )
    should_include_saral = _intern_role is not None and (
        saral_tpl is not None
        or (saral_cand is not None and not shrink_mode)
        or (include_saral and not shrink_mode)
    )
    if should_include_saral and _intern_role is not None:
        import datetime as _dt

        def _fmt_ym(val: str) -> str:
            if len(val) == 4:
                return val
            iso = val if len(val) >= 10 else f"{val}-01"
            return _dt.date.fromisoformat(iso).strftime("%b %Y")

        _s_start = _fmt_ym(_intern_role.start_date)
        _s_end = "Present" if _intern_role.is_current else _fmt_ym(_intern_role.end_date or _intern_role.start_date)
        _date_lbl = f"{_s_start} - {_s_end}"
        s_cand = saral_cand or {}
        s_bullets_raw = [
            _extract_clean_slot_text(b)
            for b in (s_cand.get("bullets") if isinstance(s_cand.get("bullets"), list) else [])
            if _extract_clean_slot_text(b)
        ]
        # Fall back to verified profile evidence blocks if LLM omitted internship bullets
        default_intern_bullets = (
            list(saral_tpl.bullets)
            if (saral_tpl and saral_tpl.bullets)
            else [
                eb.text
                for sys_item in _intern_role.systems
                for eb in sys_item.evidence_blocks
            ][: max(1, bd.internship_bullets_count)]
        )
        if not default_intern_bullets:
            default_intern_bullets = [
                bl.text
                for sys_item in _intern_role.systems
                for bl in sys_item.bullets
            ][: max(1, bd.internship_bullets_count)]

        if s_bullets_raw or default_intern_bullets:
            s_role = (
                saral_tpl.role_title
                if (saral_tpl and shrink_mode)
                else (
                    str(s_cand.get("role") or "").strip()[:55]
                    or (saral_tpl.role_title if saral_tpl else _intern_role.base_title)
                )
            )
            if "intern" not in s_role.lower():
                s_role = _intern_role.base_title
            exp_roles_out.append(s_role)
            exp_headers_out.append({
                "header_date_suffix": saral_tpl.header_date_suffix if saral_tpl else rf"\hfill{{\normalfont\small {_date_lbl}}}",
                "header_line": saral_tpl.header_line if saral_tpl else rf"\subsection{{{_intern_role.base_title}\hfill{{\normalfont\small {_date_lbl}}}}}",
                "company_line": saral_tpl.company_line if saral_tpl else rf"\noindent\textbf{{{_intern_role.company}}}\hfill{{\small {_intern_role.resume_location}}}\par\vspace{{\CompanyGap}}",
            })
            default_s_sum = _format_summary_with_prefix(
                saral_tpl.summary if saral_tpl else _intern_role.summary_default,
            )
            exp_summaries_out.append(
                _coerce_prefixed_summary(s_cand.get("summary"), default_s_sum, _intern_role.company, shrink_mode=shrink_mode)
            )
            s_bullets_out: List[str] = []
            max_s = 215 if not shrink_mode else 185
            src_s_bullets = s_bullets_raw[:5] if s_bullets_raw else default_intern_bullets
            for sb in src_s_bullets:
                sb = _ensure_trailing_period(sb)
                if len(re.sub(r"\*\*", "", sb)) > max_s:
                    sb = _smart_trim_bullet_to_limit(sb, max_s)
                if len(re.sub(r"\*\*", "", sb)) >= 20:
                    s_bullets_out.append(sb)
            if s_bullets_out:
                exps_out.append(s_bullets_out)
            else:
                exp_roles_out.pop()
                exp_headers_out.pop()
                exp_summaries_out.pop()

    # 3b. ACHIEVEMENTS (dynamic bounds from resume_layout_rules.json, preserving verified links)
    achievements_out: Optional[List[str]] = None
    achievements_order: Optional[List[int]] = None
    raw_ach_list = raw_slots.get("achievements")
    if isinstance(raw_ach_list, list):
        cand_ach_texts: List[str] = []
        for raw_a in raw_ach_list[: bd.achievements_max]:
            txt = _extract_clean_slot_text(raw_a)
            if not txt:
                continue
            txt = _ensure_trailing_period(txt)
            if len(re.sub(r"\*\*", "", txt)) > bd.achievement_max_chars:
                txt = _smart_trim_bullet_to_limit(txt, bd.achievement_max_chars)
            if len(re.sub(r"\*\*", "", txt)) >= 20:
                cand_ach_texts.append(txt)
        if bd.achievements_min <= len(cand_ach_texts) <= bd.achievements_max:
            achievements_out = cand_ach_texts
        elif cand_ach_texts and len(cand_ach_texts) < bd.achievements_min and template.achievement_plain_items:
            # Pad shortfall from verified template achievements instead of losing all tailoring
            seen_low = {a.lower()[:32] for a in cand_ach_texts}
            for fallback_a in template.achievement_plain_items:
                if len(cand_ach_texts) >= bd.achievements_min:
                    break
                if fallback_a.lower()[:32] not in seen_low:
                    cand_ach_texts.append(_ensure_trailing_period(fallback_a))
                    seen_low.add(fallback_a.lower()[:32])
            if bd.achievements_min <= len(cand_ach_texts) <= bd.achievements_max:
                achievements_out = cand_ach_texts

    if achievements_out is None:
        raw_order = raw_slots.get("achievements_order")
        if (
            not shrink_mode
            and isinstance(raw_order, list)
            and template.achievement_items
            and len(raw_order) == len(template.achievement_items)
        ):
            try:
                int_order = [int(x) for x in raw_order]
                if set(int_order) == set(range(len(template.achievement_items))):
                    achievements_order = int_order
            except (ValueError, TypeError):
                achievements_order = None

    # 4. PROJECTS (2-4 distinct projects, 2-6 bullets each; JD-ranked fallback highlights)
    llm_projs = raw_slots.get("projects") if isinstance(raw_slots.get("projects"), list) else []
    projs_out: List[Dict[str, object]] = []
    used_titles: Set[str] = set()
    default_sum_prefix = template.projects[0].summary_prefix if template.projects else r"\noindent{\small "
    default_sum_suffix = template.projects[0].summary_suffix if template.projects else r"}\par\vspace{\ProjSummaryGap}"

    if shrink_mode:
        target_slots = [{"title": p.title} for p in template.projects]
        for p_idx, cand in enumerate(llm_projs[: len(template.projects)]):
            if isinstance(cand, dict):
                merged = dict(cand)
                merged["title"] = template.projects[p_idx].title
                target_slots[p_idx] = merged
    else:
        filtered = [c for c in llm_projs if isinstance(c, dict)][: bd.projects_max]
        if len(filtered) >= bd.projects_min:
            target_slots = filtered
        else:
            target_slots = list(filtered)
            while len(target_slots) < len(template.projects):
                p_fallback = template.projects[len(target_slots)]
                target_slots.append({"title": p_fallback.title})

    for p_idx, cand_proj in enumerate(target_slots):
        orig_proj = template.projects[p_idx] if p_idx < len(template.projects) else template.projects[-1]
        requested_title = str(cand_proj.get("title") or orig_proj.title).strip()
        use_cand_content = True

        if shrink_mode:
            cat_match = lookup_catalog_project(orig_proj.title)
            selected_title = orig_proj.title
            selected_year = orig_proj.year or (cat_match.year if cat_match else "")
            target_header_prefix = orig_proj.header_prefix
            target_inline_links = dict(orig_proj.inline_links)
            if cat_match and cat_match.inline_links:
                for lk, lv in cat_match.inline_links.items():
                    target_inline_links.setdefault(lk, lv)
            default_tech = orig_proj.tech_stack
            default_summary = _format_summary_with_prefix(orig_proj.summary)
            fallback_bullets = list(orig_proj.bullets)
            used_titles.add(selected_title.lower())
        else:
            catalog_proj = lookup_catalog_project(requested_title)
            matching_orig = next(
                (tp for tp in template.projects if tp.title.lower() == requested_title.lower()),
                None,
            )
            if catalog_proj and catalog_proj.title.lower() not in used_titles:
                is_swapped = matching_orig is None
                base_orig = matching_orig or orig_proj
                selected_title = catalog_proj.title
                selected_year = base_orig.year if not is_swapped else catalog_proj.year
                target_header_prefix = base_orig.header_prefix if not is_swapped else catalog_proj.header_prefix
                if catalog_proj.inline_links:
                    target_inline_links = dict(catalog_proj.inline_links)
                elif not is_swapped:
                    target_inline_links = dict(base_orig.inline_links)
                else:
                    target_inline_links = {}
                default_tech = base_orig.tech_stack if not is_swapped else catalog_proj.default_tech_stack
                default_summary = _format_summary_with_prefix(
                    base_orig.summary if not is_swapped else catalog_proj.summary,
                    _get_summary_max_chars(),
                )
                fallback_bullets = list(base_orig.bullets if not is_swapped else catalog_proj.highlights)
            elif matching_orig and matching_orig.title.lower() not in used_titles:
                selected_title = matching_orig.title
                selected_year = matching_orig.year
                target_header_prefix = matching_orig.header_prefix
                target_inline_links = dict(matching_orig.inline_links)
                default_tech = matching_orig.tech_stack
                default_summary = _format_summary_with_prefix(matching_orig.summary)
                fallback_bullets = list(matching_orig.bullets)
            else:
                reason = "duplicate" if (catalog_proj or matching_orig) else "unknown"
                logger.warning(
                    "Fallback for %s project '%s' in slot %d from template/catalog.",
                    reason, requested_title, p_idx + 1,
                )
                use_cand_content = False
                fallback_orig = next(
                    (tp for tp in [orig_proj, *template.projects] if tp.title.lower() not in used_titles),
                    None,
                )
                if fallback_orig is not None:
                    cat_fb = lookup_catalog_project(fallback_orig.title)
                    selected_title = fallback_orig.title
                    selected_year = fallback_orig.year or (cat_fb.year if cat_fb else "")
                    target_header_prefix = fallback_orig.header_prefix
                    target_inline_links = dict(fallback_orig.inline_links)
                    if cat_fb and cat_fb.inline_links:
                        for lk, lv in cat_fb.inline_links.items():
                            target_inline_links.setdefault(lk, lv)
                    default_tech = fallback_orig.tech_stack
                    default_summary = _format_summary_with_prefix(fallback_orig.summary)
                    fallback_bullets = list(fallback_orig.bullets)
                else:
                    cat_fb = next(
                        (cp for cp in catalog.values() if cp.title.lower() not in used_titles and len(cp.highlights) >= 2),
                        None,
                    )
                    if cat_fb is None:
                        continue
                    selected_title = cat_fb.title
                    selected_year = cat_fb.year
                    target_header_prefix = cat_fb.header_prefix
                    target_inline_links = dict(cat_fb.inline_links)
                    default_tech = cat_fb.default_tech_stack
                    default_summary = _format_summary_with_prefix(cat_fb.summary)
                    fallback_bullets = list(cat_fb.highlights)

            used_titles.add(selected_title.lower())

        tech_max_len = bd.tech_stack_max_chars
        if use_cand_content:
            tech_clean = _extract_clean_slot_text(cand_proj.get("tech_stack")).rstrip(".")
            if not tech_clean:
                tech_clean = _shorten_tech_stack(default_tech, tech_max_len)
            elif len(tech_clean) > tech_max_len:
                tech_clean = _shorten_tech_stack(tech_clean, tech_max_len)
        else:
            tech_clean = _shorten_tech_stack(default_tech, tech_max_len)

        psum_clean = (
            _coerce_prefixed_summary(
                cand_proj.get("summary"),
                default_summary,
                f"{selected_title} project",
                shrink_mode=shrink_mode,
            )
            if use_cand_content
            else default_summary
        )

        cand_bullets_raw = [
            _extract_clean_slot_text(b)
            for b in (cand_proj.get("bullets") if use_cand_content and isinstance(cand_proj.get("bullets"), list) else [])
            if _extract_clean_slot_text(b)
        ]
        bullets_out = []
        if cand_bullets_raw:
            max_p = 215 if not shrink_mode else 185
            for cand_b in cand_bullets_raw[: bd.project_bullets_max]:
                cand_b = _ensure_trailing_period(cand_b)
                if len(re.sub(r"\*\*", "", cand_b)) > max_p:
                    cand_b = _smart_trim_bullet_to_limit(cand_b, max_p)
                if len(re.sub(r"\*\*", "", cand_b)) >= 20:
                    bullets_out.append(cand_b)
        desired_fallback_count = 4 if len(target_slots) <= 2 else 3
        if len(bullets_out) < bd.project_bullets_min:
            picked_fb = _fit_catalog_highlights(
                fallback_bullets,
                max(bd.project_bullets_min, min(desired_fallback_count, len(fallback_bullets))),
                jd_analysis=jd_analysis,
            )
            bullets_out = [_ensure_trailing_period(fb) for fb in picked_fb]

        projs_out.append(
            {
                "header_prefix": target_header_prefix,
                "tech_stack": tech_clean,
                "summary": psum_clean,
                "summary_prefix": default_sum_prefix,
                "summary_suffix": default_sum_suffix,
                "bullets": bullets_out,
                "inline_links": target_inline_links,
            }
        )

    return ResumeContentSlots(
        headline=headline,
        skills=skills_out,
        experiences=exps_out,
        projects=projs_out,
        experience_summaries=exp_summaries_out,
        experience_roles=exp_roles_out,
        experience_headers=exp_headers_out,
        achievements=achievements_out,
        achievements_order=achievements_order,
        section_order=section_order,
    )


def _trim_headline_to_limit(headline: str, max_len: int = 70) -> str:
    cleaned = re.sub(r"\s+", " ", str(headline or "")).strip(" -,:;|&")
    if len(cleaned) <= max_len:
        return cleaned
    sep = " | " if " | " in cleaned else " - "
    parts = [p.strip() for p in re.split(r"\s*\|\s*|\s+-\s+|,\s*", cleaned) if p.strip()]
    kept: List[str] = []
    for p in parts:
        candidate = sep.join(kept + [p])
        if kept and len(candidate) > max_len:
            break
        if len(candidate) <= max_len:
            kept.append(p)
        else:
            break
    if kept:
        return sep.join(kept).strip(" -,:;|&")
    trimmed = cleaned[:max_len].rsplit(" ", 1)[0].strip(" -,:;|&")
    return trimmed or cleaned[:max_len].strip(" -,:;|&")


def _shorten_tech_stack(stack: str, max_len: int) -> str:
    cleaned = str(stack or "").strip().rstrip(".")
    if len(cleaned) <= max_len:
        return cleaned
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    picked: List[str] = []
    cur = 0
    for p in parts:
        add = len(p) + (2 if picked else 0)
        if picked and cur + add > max_len:
            break
        picked.append(p)
        cur += add
    return ", ".join(picked) if picked else cleaned[:max_len].rstrip(", ")


def _parse_json_tolerating_bad_escapes(raw: str, *, preserve_backslash: bool = False) -> Dict[str, Any]:
    """Parse JSON; if the LLM emitted invalid escapes (e.g. '\\&' or '\\%'), repair and re-parse."""
    try:
        parsed = extract_json(raw)
        if isinstance(parsed, dict) and parsed:
            return parsed
    except Exception:
        repl = r"\\\\\1" if preserve_backslash else r"\1"
        fixed = re.sub(r'\\([^"\\/bfnrtu])', repl, str(raw or ""))
        parsed = extract_json(fixed)
        if isinstance(parsed, dict) and parsed:
            return parsed
    raise ValueError("LLM returned empty or unparseable JSON object.")


def _invoke_slots_json(
    prompt: str,
    temperature: float = 0.1,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> Dict[str, Any]:
    for rnd in (1, 2):
        req_prompt = (
            prompt
            if rnd == 1
            else prompt + "\n\nCRITICAL: Return strictly valid JSON with proper commas, no unescaped quotes, and plain '&'/'%' (never '\\&' or '\\%') inside strings."
        )
        if llm_text_fn is not None:
            raw = llm_text_fn(req_prompt, temperature)
        else:
            raw = get_llm_response(req_prompt, temperature=temperature, model_names=ELIGIBILITY_MODELS)
        try:
            return _parse_json_tolerating_bad_escapes(raw, preserve_backslash=False)
        except Exception as err:
            if rnd == 2:
                raise err
            logger.warning("Slot optimization JSON parse failed (retrying once): %s", err)
    raise ValueError("Failed to parse slot optimization JSON.")


def _apply_latex_patches(latex_source: str, raw_output: str) -> str:
    """Apply surgical JSON find/replace patches (preferred) or extract a full LaTeX document."""
    try:
        parsed = _parse_json_tolerating_bad_escapes(raw_output, preserve_backslash=True)
        patches = parsed.get("patches") if isinstance(parsed, dict) else None
        if isinstance(patches, list) and patches:
            updated = latex_source
            applied = 0
            for p in patches:
                if not isinstance(p, dict):
                    continue
                find_s = p.get("find")
                rep_s = p.get("replace")
                if not isinstance(find_s, str) or not find_s or not isinstance(rep_s, str):
                    continue
                if find_s in updated:
                    updated = updated.replace(find_s, rep_s, 1)
                    applied += 1
            if applied > 0:
                return updated
            raise ValueError("None of the returned repair patches matched the current LaTeX.")
    except ValueError:
        if r"\documentclass" not in (raw_output or ""):
            raise
    return extract_latex_document(raw_output)


def repair_resume_latex_with_llm(
    latex_source: str,
    violations: List[str],
    reference_latex: str = "",
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
    max_rounds: Optional[int] = None,
) -> str:
    """Ask the LLM to fix specific LaTeX or PDF rule violations using surgical patches."""
    if not violations:
        return latex_source

    allowed_urls = _get_allowed_catalog_urls()
    current = latex_source
    _, pre_latex_violations = validate_latex_against_rules(
        current,
        reference_latex=reference_latex,
        allowed_urls=allowed_urls,
    )
    current_violations = list(dict.fromkeys(list(violations) + pre_latex_violations))
    rounds = max(1, int(max_rounds if max_rounds is not None else _MAX_RULE_REPAIR_ROUNDS))

    for rnd in range(1, rounds + 1):
        prompt = get_resume_rules_repair_prompt(
            latex_source=current,
            violations=current_violations,
        )
        try:
            if llm_text_fn is not None:
                raw_output = llm_text_fn(prompt, 0.0)
            else:
                raw_output = get_llm_response(prompt, temperature=0.0, model_names=ELIGIBILITY_MODELS)
        except AllTokensExhaustedException:
            raise

        try:
            repaired = _apply_latex_patches(current, raw_output)
        except ValueError as extract_err:
            logger.warning("Rule repair round %d returned unusable output: %s", rnd, extract_err)
            continue

        struct_ok, struct_issues = validate_latex_structure(repaired, reference_latex=reference_latex)
        if not struct_ok:
            logger.warning("Rule repair round %d produced invalid LaTeX structure: %s", rnd, "; ".join(struct_issues))
            current_violations = current_violations + struct_issues
            continue

        rules_ok, new_violations = validate_latex_against_rules(
            repaired,
            reference_latex=reference_latex,
            allowed_urls=allowed_urls,
        )
        if rules_ok:
            logger.info("Rule repair round %d resolved all LaTeX rule violations.", rnd)
            return repaired

        if len(new_violations) < len(current_violations):
            current = repaired
            current_violations = new_violations
        logger.warning(
            "Rule repair round %d left %d violation(s): %s",
            rnd, len(new_violations), "; ".join(new_violations[:5]),
        )

    return current


def _validate_and_repair_rendered(
    rendered: str,
    reference_latex: str,
    label: str,
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> str:
    allowed_urls = _get_allowed_catalog_urls()
    struct_ok, struct_issues = validate_latex_structure(rendered, reference_latex=reference_latex)
    if not struct_ok:
        raise ValueError(f"{label} failed LaTeX structure validation: {'; '.join(struct_issues)}")

    rules_ok, violations = validate_latex_against_rules(
        rendered,
        reference_latex=reference_latex,
        allowed_urls=allowed_urls,
    )
    if rules_ok:
        return rendered

    logger.warning("%s violated resume_creation_rules.md (%d issue(s)); invoking LLM repair: %s", label, len(violations), "; ".join(violations[:6]))
    repaired = repair_resume_latex_with_llm(rendered, violations, reference_latex=reference_latex, llm_text_fn=llm_text_fn)
    final_ok, final_violations = validate_latex_against_rules(
        repaired,
        reference_latex=reference_latex,
        allowed_urls=allowed_urls,
    )
    if not final_ok:
        raise ValueError(f"{label} still violates resume_creation_rules.md after repair: {'; '.join(final_violations[:8])}")
    return repaired


def _repair_grounding_before_pdf(
    rendered_latex: str,
    *,
    baseline_latex: str,
    profile_name: str,
    truth: str,
    forbidden_gaps: List[str],
    include_saral: bool,
    jd_analysis: Optional[Dict[str, Any]],
    fallback_primary_blocks: Optional[List[str]] = None,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> str:
    """Surgically repair unverified tools/metrics or cross-entity misattributions BEFORE PDF compile,
    preventing a single echoed JD word (e.g. 'Webhooks', 'EC2', 'Bitbucket') from discarding a whole tailored resume."""
    current = rendered_latex
    for rnd in (1, 2):
        plain = extract_resume_text_for_matching(current)
        grounding = verify_tailored_resume_grounding(
            latex_source=current,
            baseline_latex=baseline_latex,
            plain_text=plain,
            forbidden_terms=forbidden_gaps,
        )
        cross_issues = find_cross_entity_misattributions(plain)
        if not grounding.hard_issues and not cross_issues:
            return current

        logger.info(
            "[Optimizer] Pre-PDF grounding repair round %d: hard=%s cross=%s",
            rnd,
            grounding.hard_issues[:3],
            cross_issues[:3],
        )
        try:
            cur_tpl = parse_resume_template(profile_name, current)
            repair_prompt = get_resume_grounding_repair_prompt(
                template_to_prompt_payload(cur_tpl),
                grounding.hard_issues,
                truth,
                cross_entity_issues=cross_issues,
            )
            repaired_slots = _invoke_slots_json(repair_prompt, temperature=0.0, llm_text_fn=llm_text_fn)
            coerced = _coerce_slots_strictly(
                cur_tpl,
                repaired_slots,
                include_saral=include_saral,
                jd_analysis=jd_analysis,
                fallback_primary_blocks=fallback_primary_blocks,
            )
            candidate_tex = render_template_latex(cur_tpl, coerced)
            cand_valid = _validate_and_repair_rendered(
                candidate_tex,
                baseline_latex,
                f"Grounding repair round {rnd}",
                llm_text_fn=llm_text_fn,
            )
            cand_plain = extract_resume_text_for_matching(cand_valid)
            cand_grounding = verify_tailored_resume_grounding(
                latex_source=cand_valid,
                baseline_latex=baseline_latex,
                plain_text=cand_plain,
                forbidden_terms=forbidden_gaps,
            )
            cand_cross = find_cross_entity_misattributions(cand_plain)
            if len(cand_grounding.hard_issues) + len(cand_cross) < len(grounding.hard_issues) + len(cross_issues):
                current = cand_valid
                if not cand_grounding.hard_issues and not cand_cross:
                    return current
        except AllTokensExhaustedException:
            raise
        except Exception as err:
            logger.warning("[Optimizer] Pre-PDF grounding repair round %d failed (non-fatal): %s", rnd, err)
            break
    return current


def optimize_resume_latex(
    profile_name: str,
    latex_source: str,
    job_info: Dict[str, Any],
    evaluation: ResumeMatchEvaluation,
    attempt: int = 1,
    candidate_profile_truth: str = "",
    attempt_notes: Optional[List[str]] = None,
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> str:
    """Dynamically tailor resume content obeying `profile/rules/resume_creation_rules.md`."""
    template = parse_resume_template(profile_name, latex_source)
    template_payload = template_to_prompt_payload(template)
    truth = candidate_profile_truth or _build_factual_profile_truth()
    template_titles = {p.title.strip().lower() for p in template.projects}
    jd_analysis = analyze_jd_requirements(job_info) if job_info else {}
    mapped = map_jd_to_verified_profile(jd_analysis, job_info) if job_info else {}
    evidence_map = build_jd_evidence_map(job_info) if job_info else {}
    evidence_selection = select_evidence_blocks(job_info) if job_info else {}
    evidence_top_titles = {t.strip().lower() for t in (mapped.get("top_matching_projects") or [])}
    relevant_catalog, other_projects_index = build_project_evidence_payload(
        build_project_catalog_prompt_payload(),
        mapped.get("ranked_projects") or [],
        jd_analysis,
        always_include_titles=template_titles | evidence_top_titles,
        max_detailed=4,
    )
    include_saral = bool(evidence_selection.get("include_saral"))
    fallback_primary_blocks = [
        str(b.get("text") or "")
        for b in (evidence_selection.get("selected_infosys_blocks") or [])
        if str(b.get("text") or "").strip()
    ]

    prompt = get_resume_slot_optimization_prompt(
        profile_name=profile_name,
        template_payload=template_payload,
        job_info=job_info,
        evaluation=evaluation,
        candidate_profile_truth=truth,
        attempt=attempt,
        project_catalog=relevant_catalog,
        attempt_notes=attempt_notes,
        evidence_map=evidence_map,
        evidence_selection=evidence_selection,
        jd_analysis=jd_analysis,
        other_projects_index=other_projects_index,
    )

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1 if attempt == 1 else 0.15, llm_text_fn=llm_text_fn)
    except AllTokensExhaustedException:
        raise

    strategy = raw_slots.get("strategy")
    if isinstance(strategy, dict) and strategy:
        logger.info(
            "[Optimizer] Attempt %d autonomous strategy: positioning='%s', added=%s, unfabricated_gaps=%s",
            attempt,
            str(strategy.get("target_positioning") or "")[:120],
            list(strategy.get("profile_skills_added") or [])[:8],
            list(strategy.get("genuine_gaps_left_unfabricated") or [])[:8],
        )

    coerced = _coerce_slots_strictly(
        template,
        raw_slots,
        allow_length_overflow=False,
        include_saral=include_saral,
        jd_analysis=jd_analysis,
        fallback_primary_blocks=fallback_primary_blocks,
    )
    rendered = render_template_latex(template, coerced)
    validated = _validate_and_repair_rendered(rendered, latex_source, f"Optimization attempt {attempt}", llm_text_fn=llm_text_fn)
    forbidden_gaps = list((evidence_map or {}).get("genuine_gaps_do_not_fabricate") or [])
    return _repair_grounding_before_pdf(
        validated,
        baseline_latex=latex_source,
        profile_name=profile_name,
        truth=truth,
        forbidden_gaps=forbidden_gaps,
        include_saral=include_saral,
        jd_analysis=jd_analysis,
        fallback_primary_blocks=fallback_primary_blocks,
        llm_text_fn=llm_text_fn,
    )


def condense_latex_for_one_page(
    latex_source: str,
    job_keywords: Optional[Set[str]] = None,
) -> Optional[str]:
    """Deterministically perform one rule-compliant height reduction step toward a 1-page fit."""
    template = parse_resume_template("Resume", latex_source)
    kw_low = {str(k).strip().lower() for k in (job_keywords or set()) if str(k).strip()}

    def _bullet_keep_score(bullet_text: str) -> Tuple[int, int, int, int]:
        plain = re.sub(r"\*\*", "", bullet_text).strip()
        low = plain.lower()
        # Synonym-aware match so bullets proving Postgres/RESTful/etc. are not mistakenly dropped.
        kw_hits = sum(1 for kw in kw_low if _term_present_in(low, kw, plain)) if kw_low else 0
        has_metric = 1 if re.search(r"\b\d+(?:\.\d+)?\s*(?:%|x\b|ms\b|min\b|k\+|m\+|\+)|\b2,500\+|\b1,100\+|\bsub-\d+ms\b|\bunder\s+\d+\s*min\b", plain, re.IGNORECASE) else 0
        bold_cnt = bullet_text.count("**") // 2
        # Prefer dropping longer, lower-keyword, non-metric bullets first to preserve quantified proof
        return (kw_hits, has_metric, bold_cnt, -len(plain))

    exps = [list(e.bullets) for e in template.experiences]
    exp_summaries = [_format_summary_with_prefix(e.summary) if e.summary else "" for e in template.experiences]
    exp_roles = [e.role_title for e in template.experiences]
    exp_headers = [
        {
            "header_date_suffix": e.header_date_suffix,
            "header_line": e.header_line,
            "company_line": e.company_line,
        }
        for e in template.experiences
    ]
    ach_list = list(template.achievement_plain_items) if template.achievement_plain_items else None
    projects = [
        {
            "header_prefix": p.header_prefix,
            "tech_stack": p.tech_stack,
            "summary": _format_summary_with_prefix(p.summary) if p.summary else "",
            "summary_prefix": p.summary_prefix,
            "summary_suffix": p.summary_suffix,
            "bullets": list(p.bullets),
            "inline_links": dict(p.inline_links),
        }
        for p in template.projects
    ]

    bd = load_profile_bundle().resume_layout_rules.bounds
    reduced = False
    # 1. Trim extra bullets (> 3 when >= 3 projects, > 4 when 2 projects) from project with most bullets
    min_proj_b = 3 if len(projects) <= 2 else max(bd.project_bullets_min, 2)
    over_proj_indices = [i for i, p in enumerate(projects) if len(p["bullets"]) > min_proj_b]
    if over_proj_indices:
        p_idx = max(over_proj_indices, key=lambda i: (len(projects[i]["bullets"]), i))
        p_bullets = projects[p_idx]["bullets"]
        drop_idx = min(range(len(p_bullets)), key=lambda j: _bullet_keep_score(p_bullets[j]))
        p_bullets.pop(drop_idx)
        reduced = True
    # 2. Else trim excess WORK EXPERIENCE bullets (> primary_role_bullets_min, keeping top anchor bullets)
    elif exps and len(exps[0]) > max(bd.primary_role_bullets_min, 8):
        cand_range = range(2, len(exps[0])) if len(exps[0]) > 9 else range(len(exps[0]))
        drop_idx = min(cand_range, key=lambda j: _bullet_keep_score(exps[0][j]))
        exps[0].pop(drop_idx)
        reduced = True
    # 3. Else if > 2 projects remain, drop lowest-relevance non-first project (ONLY after trimming excess bullets)
    elif len(projects) > 2:
        drop_p_idx = min(
            range(1, len(projects)),
            key=lambda i: (
                sum(_bullet_keep_score(b)[0] for b in projects[i]["bullets"]),
                sum(_bullet_keep_score(b)[1] for b in projects[i]["bullets"]),
                -i,
            ),
        )
        projects.pop(drop_p_idx)
        reduced = True
    # 4. Else trim excess ACHIEVEMENTS (> achievements_min)
    elif ach_list and len(ach_list) > max(bd.achievements_min, 4):
        ach_list.pop()
        reduced = True
    # 5. Else tighten the longest slightly-wrapping orphan bullet (124-148 plain chars) to snap onto 1 clean line,
    #    ONLY if doing so does NOT chop off a quantified metric token!
    else:
        longest_loc: Optional[Tuple[str, int, int, int]] = None
        metric_re = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|x\b|ms\b|min\b|k\+|m\+|\+)", re.IGNORECASE)
        if exps:
            for j, b in enumerate(exps[0]):
                plain_b = re.sub(r"\*\*", "", b).strip()
                plen = len(plain_b)
                if 122 < plen <= 152 and (longest_loc is None or plen > longest_loc[3]):
                    snapped_try = _smart_trim_bullet_to_limit(b, 120)
                    if len(metric_re.findall(snapped_try)) >= len(metric_re.findall(plain_b)):
                        longest_loc = ("exp", 0, j, plen)
        for pi, p in enumerate(projects):
            for j, b in enumerate(p["bullets"]):
                plain_b = re.sub(r"\*\*", "", b).strip()
                plen = len(plain_b)
                if 122 < plen <= 152 and (longest_loc is None or plen > longest_loc[3]):
                    snapped_try = _smart_trim_bullet_to_limit(b, 120)
                    if len(metric_re.findall(snapped_try)) >= len(metric_re.findall(plain_b)):
                        longest_loc = ("proj", pi, j, plen)
        if longest_loc is not None:
            kind, pi, j, _ = longest_loc
            target_b = exps[0][j] if kind == "exp" else projects[pi]["bullets"][j]
            snapped = _smart_trim_bullet_to_limit(target_b, 120)
            if len(re.sub(r"\*\*", "", snapped)) < len(re.sub(r"\*\*", "", target_b)):
                if kind == "exp":
                    exps[0][j] = snapped
                else:
                    projects[pi]["bullets"][j] = snapped
                reduced = True

    if not reduced:
        return None

    slots = ResumeContentSlots(
        headline=template.headline,
        skills=[(s.label, s.value.rstrip(".")) for s in template.skills],
        experiences=exps,
        projects=projects,
        experience_summaries=exp_summaries,
        experience_roles=exp_roles,
        experience_headers=exp_headers,
        achievements=ach_list,
        section_order=list(template.section_order),
    )
    rendered = render_template_latex(template, slots)
    ok, _ = validate_latex_against_rules(
        rendered,
        reference_latex=latex_source,
        allowed_urls=_get_allowed_catalog_urls(),
    )
    return rendered if ok else None


def tighten_resume_latex_with_llm(
    latex_source: str,
    page_count: int,
    *,
    llm_text_fn: Optional[Callable[[str, float], str]] = None,
) -> str:
    """Condense bullet wording while preserving tailored keywords and layout."""
    template = parse_resume_template("Resume", latex_source)
    payload = template_to_prompt_payload(template)
    prompt = get_one_page_content_condense_prompt(payload, page_count)

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1, llm_text_fn=llm_text_fn)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, allow_length_overflow=True, shrink_mode=True)
    rendered = render_template_latex(template, coerced)
    return _validate_and_repair_rendered(rendered, latex_source, "One-page wording condense", llm_text_fn=llm_text_fn)

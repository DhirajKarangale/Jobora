import ast
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from graphs.constants import ELIGIBILITY_MODELS
from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import (
    build_project_catalog_prompt_payload,
    get_project_catalog,
    lookup_catalog_project,
)
from resume_creation.prompts import (
    get_one_page_content_condense_prompt,
    get_resume_rules_repair_prompt,
    get_resume_slot_optimization_prompt,
)
from resume_creation.rules_validator import (
    load_resume_creation_rules,
    validate_latex_against_rules,
)
from resume_creation.template import (
    ResumeContentSlots,
    ResumeTemplate,
    parse_resume_template,
    render_template_latex,
    template_to_prompt_payload,
)
from utils.generic_llm import AllTokensExhaustedException, get_llm_response
from utils.parser import extract_json
from utils.profile_parser import parse_candidate_profile

logger = logging.getLogger(__name__)

_MAX_RULE_REPAIR_ROUNDS = 2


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


def _shorten_summary_to_limit(text: str, max_len: int = 145) -> str:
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

    while len(kept) > 3:
        last_plain = re.sub(r"\*\*", "", kept[-1]).strip(".,;: ").lower()
        if last_plain in _DANGLING_CONNECTORS or not last_plain:
            kept.pop()
        else:
            break

    joined = " ".join(kept).strip()
    joined = re.sub(r"[,;:\-+&/]+$", "", joined).strip()
    trimmed = _ensure_trailing_period(joined.rstrip("."))
    if len(re.sub(r"\*\*", "", trimmed)) > max_plain_len and len(kept) > 3:
        kept.pop()
        while len(kept) > 3 and re.sub(r"\*\*", "", kept[-1]).strip(".,;: ").lower() in _DANGLING_CONNECTORS:
            kept.pop()
        trimmed = _ensure_trailing_period(re.sub(r"[,;:\-+&/]+$", "", " ".join(kept).strip()).rstrip("."))
    return trimmed


def _format_summary_with_prefix(raw_text: str, max_len: int = 145) -> str:
    """Format a summary string with mandatory 'Summary: ' prefix within max_len chars."""
    clean = re.sub(r"\*\*", "", str(raw_text or "")).strip()
    clean = re.sub(r"^summary:\s*", "", clean, flags=re.IGNORECASE).strip()
    if not clean:
        return ""
    return _shorten_summary_to_limit(f"Summary: {clean}", max_len)


def _coerce_prefixed_summary(
    raw_summary: Any,
    default_summary: str,
    label: str,
    *,
    shrink_mode: bool = False,
) -> str:
    """Coerce an LLM summary slot with mandatory 'Summary: ' prefix, period, and smart length guard."""
    raw_clean = re.sub(r"\*\*", "", _extract_clean_slot_text(raw_summary)).strip()
    body = re.sub(r"^summary:\s*", "", raw_clean, flags=re.IGNORECASE).strip()
    if not body:
        return default_summary
    cand_clean = _ensure_trailing_period(f"Summary: {body}")
    max_len = min(145, len(default_summary)) if shrink_mode and default_summary else 145
    if len(cand_clean) > max_len:
        shortened = _shorten_summary_to_limit(cand_clean, max_len)
        if shortened and len(shortened) >= 45 and shortened.lower().startswith("summary: "):
            logger.info(
                "Trimmed over-length %s summary (%d -> %d chars, max=%d).",
                label, len(cand_clean), len(shortened), max_len,
            )
            return shortened
        logger.warning(
            "Reverted out-of-range %s summary (len=%d, max=%d).",
            label, len(cand_clean), max_len,
        )
        return default_summary
    return cand_clean


def _fit_catalog_highlights(highlights: List[str], count: int) -> List[str]:
    """Select `count` highlights preserving relative order; prefer concise <= 120-char bullets."""
    if count <= 0 or not highlights:
        return []
    if len(highlights) == count:
        return list(highlights)
    if len(highlights) > count:
        ranked_indices = sorted(
            range(len(highlights)),
            key=lambda i: (0 if len(re.sub(r"\*\*", "", highlights[i])) <= 120 else 1, abs(len(re.sub(r"\*\*", "", highlights[i])) - 112)),
        )[:count]
        return [highlights[i] for i in sorted(ranked_indices)]
    return list(highlights) + [highlights[-1]] * (count - len(highlights))


def _ensure_trailing_period(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return s
    return s if s.endswith(".") else s + "."


def _build_factual_profile_truth() -> str:
    parsed = parse_candidate_profile()
    compact = str(parsed.get("compact_profile") or "").strip()
    evidence = str(parsed.get("evidence_summary") or "").strip()
    if compact and evidence:
        return f"{compact}\n\n{evidence}"
    return compact or evidence or str(parsed.get("profile_text") or "")


def _normalize_infy_role(raw_role: Any, orig_role: str) -> str:
    clean = re.sub(r"\*\*", "", str(raw_role or "")).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean or not orig_role:
        return orig_role
    if len(clean) > 65:
        return orig_role
    if orig_role.lower().startswith("specialist programmer"):
        if clean.lower().startswith("specialist programmer"):
            return clean
        clean_spec = clean.strip("() ")
        combined = f"Specialist Programmer ({clean_spec})"
        return combined if len(combined) <= 65 else orig_role
    return clean


def _coerce_slots_strictly(
    template: ResumeTemplate,
    raw_slots: Dict[str, Any],
    shrink_mode: bool = False,
    allow_length_overflow: bool = False,
) -> ResumeContentSlots:
    """
    Map LLM JSON strictly into the template's editable sections obeying Resume_Creation_Rules.md.
    """
    catalog = get_project_catalog()

    # 1. ROLE / Headline
    raw_headline = _extract_clean_slot_text(raw_slots.get("headline"))
    clean_hl = re.sub(r"\*\*", "", raw_headline).strip()
    if not clean_hl:
        headline = template.headline
    elif len(clean_hl) > 70:
        trimmed_hl = _trim_headline_to_limit(clean_hl, 70)
        logger.warning(
            "Trimmed over-length headline (%d chars -> %d chars): '%s' -> '%s'.",
            len(clean_hl), len(trimmed_hl), clean_hl, trimmed_hl,
        )
        headline = trimmed_hl or template.headline
    else:
        headline = clean_hl

    # 2. SKILLS (category labels and skill items both editable, no trailing period)
    llm_skills = raw_slots.get("skills") if isinstance(raw_slots.get("skills"), list) else []
    skills_out: List[Tuple[str, str]] = []
    max_total_skill_len = 375 if len(template.skills) == 4 else 305
    for idx, orig in enumerate(template.skills):
        cand = llm_skills[idx] if idx < len(llm_skills) and isinstance(llm_skills[idx], dict) else {}
        cand_label = re.sub(r"\*\*", "", _extract_clean_slot_text(cand.get("label"))).strip().rstrip(":.")
        if not shrink_mode and cand_label and 2 <= len(cand_label) <= 36 and orig.label:
            chosen_label = f"{cand_label}:"
        else:
            chosen_label = orig.label

        val_clean = _extract_clean_slot_text(cand.get("value")).rstrip(".")
        label_prefix_len = len(chosen_label) + (1 if chosen_label and not chosen_label.endswith(":") else 0) + 1
        rule_max_val = max(60, max_total_skill_len - label_prefix_len)
        max_len = (
            min(len(orig.value), rule_max_val)
            if shrink_mode
            else min(max(int(len(orig.value) * (1.35 if allow_length_overflow else 1.25)) + 45, 230), rule_max_val)
        )
        min_len = max(60, int(len(orig.value) * 0.60))
        if val_clean and len(val_clean) > max_len:
            trimmed_val = _trim_comma_list_to_limit(val_clean, max_len)
            if trimmed_val and len(trimmed_val) >= min_len:
                logger.info(
                    "Trimmed over-length SKILLS row %d '%s' (%d -> %d chars).",
                    idx + 1, chosen_label, len(val_clean), len(trimmed_val),
                )
                val_clean = trimmed_val
        if not val_clean or len(val_clean) < min_len or len(val_clean) > max_len:
            if val_clean:
                logger.warning(
                    "Reverted out-of-range SKILLS row %d '%s' (len=%d, bounds=%d..%d).",
                    idx + 1, chosen_label, len(val_clean), min_len, max_len,
                )
            val_clean = orig.value.rstrip(".")
            chosen_label = orig.label
        skills_out.append((chosen_label, val_clean))

    # 3. WORK EXPERIENCE (editable role specialization, Summary: prefix, 1-12 bullets <= 120 chars)
    llm_exps = raw_slots.get("experience") if isinstance(raw_slots.get("experience"), list) else []
    exps_out: List[List[str]] = []
    exp_summaries_out: List[str] = []
    exp_roles_out: List[str] = []
    for e_idx, orig_exp in enumerate(template.experiences):
        cand_exp = llm_exps[e_idx] if e_idx < len(llm_exps) and isinstance(llm_exps[e_idx], dict) else {}

        chosen_role = (
            orig_exp.role_title
            if shrink_mode
            else _normalize_infy_role(cand_exp.get("role"), orig_exp.role_title)
        )
        exp_roles_out.append(chosen_role)

        default_exp_summary = _format_summary_with_prefix(orig_exp.summary, 145)
        sum_clean = _coerce_prefixed_summary(
            cand_exp.get("summary"),
            default_exp_summary,
            orig_exp.company_hint,
            shrink_mode=shrink_mode,
        )
        exp_summaries_out.append(sum_clean)

        cand_bullets = cand_exp.get("bullets") if isinstance(cand_exp.get("bullets"), list) else []
        bullets_out: List[str] = []
        target_count = len(orig_exp.bullets)
        if shrink_mode and 8 <= len(cand_bullets) < target_count:
            iter_count = len(cand_bullets)
        else:
            iter_count = target_count
        for b_idx in range(iter_count):
            orig_b = orig_exp.bullets[b_idx] if b_idx < len(orig_exp.bullets) else orig_exp.bullets[-1]
            target_len = orig_exp.target_lengths[b_idx] if b_idx < len(orig_exp.target_lengths) else 112
            cand_b = _extract_clean_slot_text(cand_bullets[b_idx]) if b_idx < len(cand_bullets) else ""
            if not cand_b:
                bullets_out.append(_ensure_trailing_period(orig_b))
                continue
            cand_b = _ensure_trailing_period(cand_b)
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = min(target_len, 120) if shrink_mode else 120
            min_b_len = 50 if shrink_mode else 55
            if not allow_length_overflow and plain_len > max_b_len and plain_len <= 165:
                trimmed_b = _smart_trim_bullet_to_limit(cand_b, max_b_len)
                trimmed_len = len(re.sub(r"\*\*", "", trimmed_b))
                if min_b_len <= trimmed_len <= max_b_len:
                    logger.info(
                        "Trimmed over-length %s bullet %d (%d -> %d chars).",
                        orig_exp.company_hint, b_idx + 1, plain_len, trimmed_len,
                    )
                    cand_b = trimmed_b
                    plain_len = trimmed_len
            if not allow_length_overflow and (plain_len > max_b_len or plain_len < min_b_len):
                logger.warning(
                    "Reverted out-of-range %s bullet %d (len=%d, target=%d, bounds=%d..%d).",
                    orig_exp.company_hint, b_idx + 1, plain_len, target_len, min_b_len, max_b_len,
                )
                bullets_out.append(_ensure_trailing_period(orig_b))
            else:
                bullets_out.append(cand_b)
        exps_out.append(bullets_out)

    # 3b. ACHIEVEMENTS (editable wording + order across 5 bullets, or permutation fallback)
    achievements_out: Optional[List[str]] = None
    achievements_order: Optional[List[int]] = None
    raw_ach_list = raw_slots.get("achievements")
    base_plain_achs = (
        template.achievement_plain_items
        if len(template.achievement_plain_items) == len(template.achievement_items)
        else []
    )
    if (
        not shrink_mode
        and isinstance(raw_ach_list, list)
        and template.achievement_items
        and len(raw_ach_list) == len(template.achievement_items)
    ):
        cand_ach_texts: List[str] = []
        valid_any = False
        for a_idx, raw_a in enumerate(raw_ach_list):
            txt = _extract_clean_slot_text(raw_a)
            fallback_a = (
                _ensure_trailing_period(base_plain_achs[a_idx])
                if a_idx < len(base_plain_achs)
                else ""
            )
            if txt:
                txt = _ensure_trailing_period(txt)
                plain_len = len(re.sub(r"\*\*", "", txt))
                if 121 < plain_len <= 160:
                    trimmed_a = _smart_trim_bullet_to_limit(txt, 120)
                    trimmed_len = len(re.sub(r"\*\*", "", trimmed_a))
                    if 25 <= trimmed_len <= 121:
                        txt = trimmed_a
                        plain_len = trimmed_len
                if 25 <= plain_len <= 121:
                    cand_ach_texts.append(txt)
                    valid_any = True
                    continue
                logger.warning(
                    "Reverted out-of-range achievement bullet %d (len=%d).",
                    a_idx + 1, plain_len,
                )
            if fallback_a:
                cand_ach_texts.append(fallback_a)
        if valid_any and len(cand_ach_texts) == len(template.achievement_items):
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

    # 4. PROJECTS (2-3 distinct projects: edit, swap/reorder, add, or remove)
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
        filtered = [c for c in llm_projs if isinstance(c, dict)][:3]
        if len(filtered) >= 2:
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
            default_summary = _format_summary_with_prefix(orig_proj.summary, 145)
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
                    145,
                )
                fallback_bullets = list(base_orig.bullets)
                if is_swapped:
                    fallback_bullets = list(catalog_proj.highlights)
                elif len(fallback_bullets) < 5:
                    seen_fb = {re.sub(r"\*\*", "", x).strip().lower() for x in fallback_bullets}
                    for h in catalog_proj.highlights:
                        if re.sub(r"\*\*", "", h).strip().lower() not in seen_fb:
                            fallback_bullets.append(h)
                            seen_fb.add(re.sub(r"\*\*", "", h).strip().lower())
            elif matching_orig and matching_orig.title.lower() not in used_titles:
                selected_title = matching_orig.title
                selected_year = matching_orig.year
                target_header_prefix = matching_orig.header_prefix
                target_inline_links = dict(matching_orig.inline_links)
                default_tech = matching_orig.tech_stack
                default_summary = _format_summary_with_prefix(matching_orig.summary, 145)
                fallback_bullets = list(matching_orig.bullets)
            else:
                reason = "duplicate" if (catalog_proj or matching_orig) else "unknown"
                logger.warning(
                    "Rejected %s project '%s' in slot %d; selecting fallback from template/profile catalog.",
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
                    default_summary = _format_summary_with_prefix(fallback_orig.summary, 145)
                    fallback_bullets = list(fallback_orig.bullets)
                else:
                    cat_fb = next(
                        (cp for cp in catalog.values() if cp.title.lower() not in used_titles and len(cp.highlights) >= 3),
                        None,
                    )
                    if cat_fb is None:
                        raise ValueError("No unused project with >= 3 highlights available in catalog.")
                    selected_title = cat_fb.title
                    selected_year = cat_fb.year
                    target_header_prefix = cat_fb.header_prefix
                    target_inline_links = dict(cat_fb.inline_links)
                    default_tech = cat_fb.default_tech_stack
                    default_summary = _format_summary_with_prefix(cat_fb.summary, 145)
                    fallback_bullets = list(cat_fb.highlights)

            used_titles.add(selected_title.lower())

        header_fixed_len = len(f"{selected_title} ({selected_year}) - ") if selected_year else len(f"{selected_title} - ")
        tech_max_len = min(90, max(20, 105 - header_fixed_len))
        if use_cand_content:
            tech_clean = _extract_clean_slot_text(cand_proj.get("tech_stack")).rstrip(".")
            if not tech_clean:
                tech_clean = _shorten_tech_stack(default_tech, tech_max_len)
            elif len(tech_clean) > tech_max_len:
                tech_trimmed = _shorten_tech_stack(tech_clean, tech_max_len)
                logger.warning(
                    "Shortened over-length %s tech_stack (%d -> %d chars).",
                    selected_title, len(tech_clean), len(tech_trimmed),
                )
                tech_clean = tech_trimmed
        else:
            tech_clean = _shorten_tech_stack(default_tech, tech_max_len)

        if use_cand_content:
            psum_clean = _coerce_prefixed_summary(
                cand_proj.get("summary"),
                default_summary,
                f"{selected_title} project",
                shrink_mode=shrink_mode,
            )
        else:
            psum_clean = default_summary

        cand_bullets = (
            cand_proj.get("bullets")
            if use_cand_content and isinstance(cand_proj.get("bullets"), list)
            else []
        )
        if shrink_mode:
            desired_bullet_count = (
                len(cand_bullets)
                if 3 <= len(cand_bullets) <= len(orig_proj.bullets)
                else len(orig_proj.bullets)
            )
        else:
            desired_bullet_count = (
                min(5, max(3, len(cand_bullets)))
                if cand_bullets
                else max(3, min(5, len(orig_proj.bullets)))
            )
        effective_count = min(desired_bullet_count, max(len(cand_bullets), len(fallback_bullets)))
        fitted_fallbacks = _fit_catalog_highlights(fallback_bullets, effective_count)
        bullets_out = []
        for b_idx in range(effective_count):
            target_len = orig_proj.target_lengths[b_idx] if b_idx < len(orig_proj.target_lengths) else 112
            has_unique_fb = b_idx < len(fallback_bullets)
            fallback_b = _ensure_trailing_period(fitted_fallbacks[b_idx])
            cand_b = _extract_clean_slot_text(cand_bullets[b_idx]) if b_idx < len(cand_bullets) else ""
            if not cand_b:
                if has_unique_fb or len(bullets_out) < 3:
                    bullets_out.append(fallback_b)
                continue
            cand_b = _ensure_trailing_period(cand_b)
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = min(target_len, 120) if shrink_mode else 120
            min_b_len = 50 if shrink_mode else 55
            if not allow_length_overflow and plain_len > max_b_len and plain_len <= 165:
                trimmed_b = _smart_trim_bullet_to_limit(cand_b, max_b_len)
                trimmed_len = len(re.sub(r"\*\*", "", trimmed_b))
                if min_b_len <= trimmed_len <= max_b_len:
                    logger.info(
                        "Trimmed over-length %s project bullet %d (%d -> %d chars).",
                        selected_title, b_idx + 1, plain_len, trimmed_len,
                    )
                    cand_b = trimmed_b
                    plain_len = trimmed_len
            if not allow_length_overflow and (plain_len > max_b_len or plain_len < min_b_len):
                logger.warning(
                    "Reverted out-of-range %s project bullet %d (len=%d, target=%d, bounds=%d..%d).",
                    selected_title, b_idx + 1, plain_len, target_len, min_b_len, max_b_len,
                )
                if has_unique_fb or len(bullets_out) < 3:
                    bullets_out.append(fallback_b)
            else:
                bullets_out.append(cand_b)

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
        achievements=achievements_out,
        achievements_order=achievements_order,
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


def _invoke_slots_json(prompt: str, temperature: float = 0.1) -> Dict[str, Any]:
    for rnd in (1, 2):
        req_prompt = (
            prompt
            if rnd == 1
            else prompt + "\n\nCRITICAL: Return strictly valid JSON with proper commas, no unescaped quotes, and plain '&'/'%' (never '\\&' or '\\%') inside strings."
        )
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
) -> str:
    """Ask the LLM (with FULL Resume_Creation_Rules.md) to fix specific LaTeX or PDF rule violations."""
    if not violations:
        return latex_source

    rules_text = load_resume_creation_rules()
    allowed_urls = _get_allowed_catalog_urls()
    current = latex_source
    _, pre_latex_violations = validate_latex_against_rules(
        current,
        reference_latex=reference_latex,
        allowed_urls=allowed_urls,
    )
    current_violations = list(dict.fromkeys(list(violations) + pre_latex_violations))

    for rnd in range(1, _MAX_RULE_REPAIR_ROUNDS + 1):
        prompt = get_resume_rules_repair_prompt(
            latex_source=current,
            violations=current_violations,
            rules_text=rules_text,
        )
        try:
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

    logger.warning("%s violated Resume_Creation_Rules.md (%d issue(s)); invoking LLM repair: %s", label, len(violations), "; ".join(violations[:6]))
    repaired = repair_resume_latex_with_llm(rendered, violations, reference_latex=reference_latex)
    final_ok, final_violations = validate_latex_against_rules(
        repaired,
        reference_latex=reference_latex,
        allowed_urls=allowed_urls,
    )
    if not final_ok:
        raise ValueError(f"{label} still violates Resume_Creation_Rules.md after repair: {'; '.join(final_violations[:8])}")
    return repaired


def optimize_resume_latex(
    profile_name: str,
    latex_source: str,
    job_info: Dict[str, Any],
    evaluation: ResumeMatchEvaluation,
    attempt: int = 1,
    candidate_profile_truth: str = "",
    attempt_notes: Optional[List[str]] = None,
) -> str:
    """Dynamically tailor resume content obeying the complete Resume_Creation_Rules.md."""
    template = parse_resume_template(profile_name, latex_source)
    template_payload = template_to_prompt_payload(template)
    truth = candidate_profile_truth or _build_factual_profile_truth()
    rules_text = load_resume_creation_rules()

    prompt = get_resume_slot_optimization_prompt(
        profile_name=profile_name,
        template_payload=template_payload,
        job_info=job_info,
        evaluation=evaluation,
        candidate_profile_truth=truth,
        attempt=attempt,
        project_catalog=build_project_catalog_prompt_payload(),
        rules_text=rules_text,
        attempt_notes=attempt_notes,
    )

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1 if attempt == 1 else 0.15)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, allow_length_overflow=False)
    rendered = render_template_latex(template, coerced)
    return _validate_and_repair_rendered(rendered, latex_source, f"Optimization attempt {attempt}")


def condense_latex_for_one_page(
    latex_source: str,
    job_keywords: Optional[Set[str]] = None,
) -> Optional[str]:
    """Deterministically perform one rule-compliant height reduction step toward a 1-page fit."""
    template = parse_resume_template("Resume", latex_source)
    kw_low = {str(k).strip().lower() for k in (job_keywords or set()) if str(k).strip()}

    def _bullet_keep_score(bullet_text: str) -> Tuple[int, int, int]:
        plain = re.sub(r"\*\*", "", bullet_text).strip()
        low = plain.lower()
        kw_hits = sum(1 for kw in kw_low if kw in low) if kw_low else 0
        bold_cnt = bullet_text.count("**") // 2
        # Prefer dropping longer, lower-keyword bullets first to maximize vertical space savings
        return (kw_hits, bold_cnt, -len(plain))

    exps = [list(e.bullets) for e in template.experiences]
    exp_summaries = [_format_summary_with_prefix(e.summary, 145) if e.summary else "" for e in template.experiences]
    exp_roles = [e.role_title for e in template.experiences]
    projects = [
        {
            "header_prefix": p.header_prefix,
            "tech_stack": p.tech_stack,
            "summary": _format_summary_with_prefix(p.summary, 145) if p.summary else "",
            "summary_prefix": p.summary_prefix,
            "summary_suffix": p.summary_suffix,
            "bullets": list(p.bullets),
            "inline_links": dict(p.inline_links),
        }
        for p in template.projects
    ]

    reduced = False
    # 1. Trim extra bullets (> 3) from the project with most bullets (ties -> last project)
    over_proj_indices = [i for i, p in enumerate(projects) if len(p["bullets"]) > 3]
    if over_proj_indices:
        p_idx = max(over_proj_indices, key=lambda i: (len(projects[i]["bullets"]), i))
        p_bullets = projects[p_idx]["bullets"]
        drop_idx = min(range(len(p_bullets)), key=lambda j: _bullet_keep_score(p_bullets[j]))
        p_bullets.pop(drop_idx)
        reduced = True
    # 2. Else if 3 projects remain (already at 3 bullets each), drop lowest-relevance non-first project
    elif len(projects) > 2:
        drop_p_idx = min(
            range(1, len(projects)),
            key=lambda i: (
                sum(_bullet_keep_score(b)[0] for b in projects[i]["bullets"]),
                -i,
            ),
        )
        projects.pop(drop_p_idx)
        reduced = True
    # 3. Else trim excess WORK EXPERIENCE bullets (> 8), keeping the top 2 anchor bullets when > 8
    elif exps and len(exps[0]) > 8:
        cand_range = range(2, len(exps[0])) if len(exps[0]) > 9 else range(len(exps[0]))
        drop_idx = min(cand_range, key=lambda j: _bullet_keep_score(exps[0][j]))
        exps[0].pop(drop_idx)
        reduced = True
    # 4. Else tighten the longest wrapping bullet (> 104 plain chars) to snap back onto 1 visual line
    else:
        longest_loc: Optional[Tuple[str, int, int, int]] = None
        if exps:
            for j, b in enumerate(exps[0]):
                plen = len(re.sub(r"\*\*", "", b).strip())
                if plen > 104 and (longest_loc is None or plen > longest_loc[3]):
                    longest_loc = ("exp", 0, j, plen)
        for pi, p in enumerate(projects):
            for j, b in enumerate(p["bullets"]):
                plen = len(re.sub(r"\*\*", "", b).strip())
                if plen > 104 and (longest_loc is None or plen > longest_loc[3]):
                    longest_loc = ("proj", pi, j, plen)
        if longest_loc is not None:
            kind, pi, j, _ = longest_loc
            target_b = exps[0][j] if kind == "exp" else projects[pi]["bullets"][j]
            snapped = _smart_trim_bullet_to_limit(target_b, 100)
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
    )
    rendered = render_template_latex(template, slots)
    ok, _ = validate_latex_against_rules(
        rendered,
        reference_latex=latex_source,
        allowed_urls=_get_allowed_catalog_urls(),
    )
    return rendered if ok else None


def tighten_resume_latex_with_llm(latex_source: str, page_count: int) -> str:
    """Condense bullet wording while obeying the complete Resume_Creation_Rules.md & exact layout."""
    template = parse_resume_template("Resume", latex_source)
    payload = template_to_prompt_payload(template)
    rules_text = load_resume_creation_rules()
    prompt = get_one_page_content_condense_prompt(payload, page_count, rules_text=rules_text)

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, allow_length_overflow=False, shrink_mode=True)
    rendered = render_template_latex(template, coerced)
    return _validate_and_repair_rendered(rendered, latex_source, "One-page wording condense")

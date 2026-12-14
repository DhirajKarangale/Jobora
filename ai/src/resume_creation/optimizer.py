import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from graphs.constants import ELIGIBILITY_MODELS, _contains_token
from resume_creation.models import ResumeMatchEvaluation
from resume_creation.projects_catalog import (
    build_project_catalog_prompt_payload,
    get_project_catalog,
    lookup_catalog_project,
)
from resume_creation.prompts import (
    get_one_page_content_condense_prompt,
    get_resume_slot_optimization_prompt,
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
        if r"\SECTION{EDUCATION}" in reference_latex.upper() and "EDUCATION" not in latex_source.upper():
            issues.append("EDUCATION section was dropped during optimization.")
    return len(issues) == 0, issues


def find_hallucinated_terms(text: str, forbidden_terms: Optional[Set[str]] = None) -> List[str]:
    """Check text against an optional caller-provided term set (no hardcoded blocklist)."""
    if not text or not forbidden_terms:
        return []
    plain = re.sub(r"\*\*", "", text).lower()
    hits: List[str] = []
    for term in sorted(forbidden_terms):
        if term and _contains_token(plain, term):
            hits.append(term)
    return hits


def _fit_catalog_highlights(highlights: List[str], count: int) -> List[str]:
    """Select `count` highlights preserving relative order; prefer longer technical bullets when shrinking."""
    if count <= 0 or not highlights:
        return []
    if len(highlights) == count:
        return list(highlights)
    if len(highlights) > count:
        ranked_indices = sorted(
            range(len(highlights)),
            key=lambda i: len(re.sub(r"\*\*", "", highlights[i])),
            reverse=True,
        )[:count]
        return [highlights[i] for i in sorted(ranked_indices)]
    return list(highlights) + [highlights[-1]] * (count - len(highlights))


def _build_factual_profile_truth() -> str:
    parsed = parse_candidate_profile()
    compact = str(parsed.get("compact_profile") or "").strip()
    evidence = str(parsed.get("evidence_summary") or "").strip()
    if compact and evidence:
        return f"{compact}\n\n{evidence}"
    return compact or evidence or str(parsed.get("profile_text") or "")


def _coerce_slots_strictly(
    template: ResumeTemplate,
    raw_slots: Dict[str, Any],
    shrink_mode: bool = False,
    allow_length_overflow: bool = False,
) -> ResumeContentSlots:
    """
    Map LLM JSON strictly into the template's 4 editable sections using lightweight dynamic guards:
    - Exact template structure, section counts, skill category labels, and contact/experience/achievement/education locks.
    - Dynamic project selection, ordering, and deduplication against the live profile project catalog.
    - Length bounds to preserve single-page rendering inside the original LaTeX layout.
    - No hardcoded tech/word/metric blocklists.
    """
    catalog = get_project_catalog()

    # 1. ROLE / Headline
    raw_headline = str(raw_slots.get("headline") or "").strip()
    clean_hl = re.sub(r"\*\*", "", raw_headline).strip()
    if not clean_hl or len(clean_hl) > 58:
        headline = template.headline
    else:
        headline = clean_hl

    # 2. SKILLS (exact row count & locked category labels)
    llm_skills = raw_slots.get("skills") if isinstance(raw_slots.get("skills"), list) else []
    skills_out: List[Tuple[str, str]] = []
    for idx, orig in enumerate(template.skills):
        cand = llm_skills[idx] if idx < len(llm_skills) and isinstance(llm_skills[idx], dict) else {}
        val_clean = str(cand.get("value") or "").strip()
        max_len = (
            len(orig.value)
            if shrink_mode
            else int(len(orig.value) * (1.15 if allow_length_overflow else 1.10)) + 12
        )
        if not val_clean or len(val_clean) < int(len(orig.value) * 0.45) or len(val_clean) > max_len:
            val_clean = orig.value
        skills_out.append((orig.label, val_clean))

    # 3. EXPERIENCE (exact company & bullet counts; lightweight length check for 1-page lock)
    llm_exps = raw_slots.get("experience") if isinstance(raw_slots.get("experience"), list) else []
    exps_out: List[List[str]] = []
    for e_idx, orig_exp in enumerate(template.experiences):
        cand_exp = llm_exps[e_idx] if e_idx < len(llm_exps) and isinstance(llm_exps[e_idx], dict) else {}
        cand_bullets = cand_exp.get("bullets") if isinstance(cand_exp.get("bullets"), list) else []
        bullets_out: List[str] = []
        for b_idx, orig_b in enumerate(orig_exp.bullets):
            target_len = orig_exp.target_lengths[b_idx]
            cand_b = str(cand_bullets[b_idx] or "").strip() if b_idx < len(cand_bullets) else ""
            if not cand_b:
                bullets_out.append(orig_b)
                continue
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = target_len if shrink_mode else int(target_len * 1.08) + 10
            if not allow_length_overflow and (plain_len > max_b_len or plain_len < int(target_len * 0.55)):
                logger.warning(
                    "Reverted out-of-range %s bullet %d (len=%d, target=%d).",
                    orig_exp.company_hint, b_idx + 1, plain_len, target_len,
                )
                bullets_out.append(orig_b)
            elif shrink_mode and plain_len > max_b_len:
                bullets_out.append(orig_b)
            else:
                bullets_out.append(cand_b)
        exps_out.append(bullets_out)

    # 4. PROJECTS (exact slot & bullet counts; dynamic catalog lookup, ordering & deduplication)
    llm_projs = raw_slots.get("projects") if isinstance(raw_slots.get("projects"), list) else []
    projs_out: List[Dict[str, object]] = []
    used_titles: Set[str] = set()

    for p_idx, orig_proj in enumerate(template.projects):
        cand_proj = llm_projs[p_idx] if p_idx < len(llm_projs) and isinstance(llm_projs[p_idx], dict) else {}
        requested_title = str(cand_proj.get("title") or orig_proj.title).strip()
        use_cand_content = True

        if shrink_mode:
            cat_match = lookup_catalog_project(orig_proj.title)
            selected_title = orig_proj.title
            target_header_prefix = orig_proj.header_prefix
            target_inline_links = dict(orig_proj.inline_links)
            if cat_match and cat_match.inline_links:
                for lk, lv in cat_match.inline_links.items():
                    target_inline_links.setdefault(lk, lv)
            default_tech = orig_proj.tech_stack
            fallback_bullets = list(orig_proj.bullets)
            used_titles.add(selected_title.lower())
        else:
            catalog_proj = lookup_catalog_project(requested_title)
            if catalog_proj and catalog_proj.title.lower() not in used_titles:
                is_swapped = catalog_proj.title.lower() != orig_proj.title.lower()
                selected_title = catalog_proj.title
                target_header_prefix = orig_proj.header_prefix if not is_swapped else catalog_proj.header_prefix
                if catalog_proj.inline_links:
                    target_inline_links = dict(catalog_proj.inline_links)
                elif not is_swapped:
                    target_inline_links = dict(orig_proj.inline_links)
                else:
                    target_inline_links = {}
                default_tech = orig_proj.tech_stack if not is_swapped else catalog_proj.default_tech_stack
                fallback_bullets = (
                    list(orig_proj.bullets)
                    if not is_swapped
                    else _fit_catalog_highlights(catalog_proj.highlights, len(orig_proj.bullets))
                )
            else:
                reason = "duplicate" if catalog_proj else "unknown"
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
                    target_header_prefix = fallback_orig.header_prefix
                    target_inline_links = dict(fallback_orig.inline_links)
                    if cat_fb and cat_fb.inline_links:
                        for lk, lv in cat_fb.inline_links.items():
                            target_inline_links.setdefault(lk, lv)
                    default_tech = fallback_orig.tech_stack
                    raw_fb_bullets = list(fallback_orig.bullets)
                    if cat_fb and len(raw_fb_bullets) != len(orig_proj.bullets):
                        fallback_bullets = _fit_catalog_highlights(cat_fb.highlights, len(orig_proj.bullets))
                    else:
                        fallback_bullets = _fit_catalog_highlights(raw_fb_bullets, len(orig_proj.bullets))
                else:
                    cat_fb = next(
                        (cp for cp in catalog.values() if cp.title.lower() not in used_titles),
                        None,
                    )
                    if cat_fb is None:
                        raise ValueError("No unused project available in profile project catalog.")
                    selected_title = cat_fb.title
                    target_header_prefix = cat_fb.header_prefix
                    target_inline_links = dict(cat_fb.inline_links)
                    default_tech = cat_fb.default_tech_stack
                    fallback_bullets = _fit_catalog_highlights(cat_fb.highlights, len(orig_proj.bullets))

            used_titles.add(selected_title.lower())

        tech_max_len = min(max(len(orig_proj.tech_stack), len(default_tech)) + 24, 112)
        if use_cand_content:
            tech_clean = str(cand_proj.get("tech_stack") or "").strip()
            if not tech_clean or len(tech_clean) > tech_max_len:
                tech_clean = default_tech
        else:
            tech_clean = default_tech

        cand_bullets = (
            cand_proj.get("bullets")
            if use_cand_content and isinstance(cand_proj.get("bullets"), list)
            else []
        )
        bullets_out = []
        for b_idx in range(len(orig_proj.bullets)):
            target_len = orig_proj.target_lengths[b_idx]
            fallback_b = fallback_bullets[b_idx]
            cand_b = str(cand_bullets[b_idx] or "").strip() if b_idx < len(cand_bullets) else ""
            if not cand_b:
                bullets_out.append(fallback_b)
                continue
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = target_len if shrink_mode else int(target_len * 1.08) + 10
            if not allow_length_overflow and (plain_len > max_b_len or plain_len < int(target_len * 0.55)):
                logger.warning(
                    "Reverted out-of-range %s project bullet %d (len=%d, target=%d).",
                    selected_title, b_idx + 1, plain_len, target_len,
                )
                bullets_out.append(fallback_b)
            elif shrink_mode and plain_len > max_b_len:
                bullets_out.append(fallback_b)
            else:
                bullets_out.append(cand_b)

        projs_out.append(
            {
                "header_prefix": target_header_prefix,
                "tech_stack": tech_clean,
                "bullets": bullets_out,
                "inline_links": target_inline_links,
            }
        )

    return ResumeContentSlots(
        headline=headline,
        skills=skills_out,
        experiences=exps_out,
        projects=projs_out,
    )


def _invoke_slots_json(prompt: str, temperature: float = 0.1) -> Dict[str, Any]:
    for rnd in (1, 2):
        req_prompt = (
            prompt
            if rnd == 1
            else prompt + "\n\nCRITICAL: Return strictly valid JSON with proper commas and no unescaped quotes inside strings."
        )
        raw = get_llm_response(req_prompt, temperature=temperature, model_names=ELIGIBILITY_MODELS)
        try:
            parsed = extract_json(raw)
            if isinstance(parsed, dict) and parsed:
                return parsed
        except Exception as err:
            if rnd == 2:
                raise err
            logger.warning("Slot optimization JSON parse failed (retrying once): %s", err)
    raise ValueError("Failed to parse slot optimization JSON.")


def optimize_resume_latex(
    profile_name: str,
    latex_source: str,
    job_info: Dict[str, Any],
    evaluation: ResumeMatchEvaluation,
    attempt: int = 1,
    candidate_profile_truth: str = "",
) -> str:
    """Dynamically tailor text content inside the original template's 4 editable sections."""
    template = parse_resume_template(profile_name, latex_source)
    template_payload = template_to_prompt_payload(template)
    truth = candidate_profile_truth or _build_factual_profile_truth()

    prompt = get_resume_slot_optimization_prompt(
        profile_name=profile_name,
        template_payload=template_payload,
        job_info=job_info,
        evaluation=evaluation,
        candidate_profile_truth=truth,
        attempt=attempt,
        project_catalog=build_project_catalog_prompt_payload(),
    )

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1 if attempt == 1 else 0.15)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, allow_length_overflow=False)
    rendered = render_template_latex(template, coerced)

    valid, issues = validate_latex_structure(rendered, reference_latex=latex_source)
    if not valid:
        raise ValueError(f"Rendered template LaTeX failed validation on attempt {attempt}: {'; '.join(issues)}")

    return rendered


def tighten_resume_latex_with_llm(latex_source: str, page_count: int) -> str:
    """Condense bullet wording while keeping the EXACT original LaTeX layout untouched."""
    template = parse_resume_template("Resume", latex_source)
    payload = template_to_prompt_payload(template)
    prompt = get_one_page_content_condense_prompt(payload, page_count)

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, allow_length_overflow=False, shrink_mode=True)
    rendered = render_template_latex(template, coerced)

    valid, issues = validate_latex_structure(rendered, reference_latex=latex_source)
    if not valid:
        raise ValueError(f"Condensed template LaTeX failed validation: {'; '.join(issues)}")

    return rendered

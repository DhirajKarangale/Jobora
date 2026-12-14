import logging
import re
from typing import Any, Dict, List, Set, Tuple

from graphs.constants import ELIGIBILITY_MODELS, _contains_token
from resume_creation.models import ResumeMatchEvaluation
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
from utils.latex_cleaner import _strip_latex
from utils.parser import extract_json
from utils.profile_parser import load_clean_resumes, parse_candidate_profile

logger = logging.getLogger(__name__)

# Common tools/services frequently hallucinated by LLMs when matching JDs;
# checked dynamically against the candidate's actual truth corpus before blocking.
_WATCHLIST_HALLUCINATION_TERMS: Tuple[str, ...] = (
    "angular", "angularjs", "vue", "vue.js", "vuejs", "svelte", "nuxt",
    "c#", "csharp", ".net", "asp.net", "entity framework", "blazor",
    "php", "laravel", "symfony", "wordpress", "drupal", "magento",
    "ruby", "ruby on rails", "rails",
    "swift", "objective-c", "kotlin", "flutter", "dart", "react native", "xamarin", "maui",
    "salesforce", "apex", "servicenow", "sap", "abap", "shopify", "uipath", "rpa",
    "cypress", "playwright", "selenium", "puppeteer-extra", "storybook", "karma", "jasmine",
    "django", "flask", "tornado", "spring webflux", "quarkus", "micronaut",
    "kafka", "apache kafka", "rabbitmq", "activemq", "celery", "sqs", "sns", "eventbridge",
    "aws lambda", "lambda", "ec2", "ecs", "eks", "fargate", "aws rds", "aws rdb", "rds", "dynamodb",
    "redshift", "athena", "glue", "kinesis", "cloudfront", "route 53", "api gateway",
    "terraform", "ansible", "pulumi", "helm", "argocd", "openshift",
    "elasticsearch", "opensearch", "solr", "bigquery", "databricks", "pyspark", "spark", "hadoop", "airflow", "dbt",
    "datadog", "prometheus", "grafana", "splunk", "new relic", "jaeger", "opentelemetry",
    "azure", "azure devops", "aks", "golang", "elixir", "scala", "perl", "haskell",
    "prisma", "drizzle", "typeorm", "sequelize", "mongoose", "neo4j", "couchbase",
)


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
                msg = f"Mismatched \\end{{{env}}} (expected \\end{{{stack[-1]}}})." if stack else f"Unexpected \\end{{{env}}}."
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


def _build_truth_corpus_lower() -> str:
    parsed = parse_candidate_profile()
    profile_text = str(parsed.get("profile_text") or "")
    resumes_text = load_clean_resumes()
    return f"{profile_text}\n{resumes_text}".lower()


def _build_forbidden_terms() -> Set[str]:
    parsed = parse_candidate_profile()
    rules = parsed.get("rules_config", {})
    truth_lower = _build_truth_corpus_lower()

    candidates: Set[str] = set(_WATCHLIST_HALLUCINATION_TERMS)
    for bad in rules.get("incompatible_primary_stacks", []):
        b = str(bad or "").strip().lower()
        if len(b) >= 2:
            candidates.add(b)

    forbidden: Set[str] = set()
    for term in candidates:
        # Special guard for "rds" matching "standards"/"guardrails"
        if term == "rds":
            if not re.search(r"\b(?:aws\s+rds|amazon\s+rds|rds)\b", truth_lower):
                forbidden.add(term)
            continue
        if not _contains_token(truth_lower, term):
            forbidden.add(term)
    return forbidden


def find_hallucinated_terms(text: str, forbidden_terms: Set[str]) -> List[str]:
    if not text:
        return []
    plain = re.sub(r"\*\*", "", text).lower()
    hits: List[str] = []
    for term in sorted(forbidden_terms):
        # Avoid false-positive "go" / "c" style hits (we only check specific terms in forbidden_terms)
        if term == "go":
            if re.search(r"\b(?:golang|go\s+(?:lang|backend|microservices|services|api|apis))\b", plain):
                hits.append(term)
            continue
        if term == "c":
            continue
        if term == "lambda":
            if re.search(r"\b(?:aws\s+)?lambda\b", plain):
                hits.append(term)
            continue
        if term == "ec2":
            if re.search(r"\b(?:aws\s+)?ec2\b", plain):
                hits.append(term)
            continue
        if term == "rds":
            if re.search(r"\b(?:aws\s+)?rds\b", plain):
                hits.append(term)
            continue
        if term == "rdb":
            if re.search(r"\baws\s+rdb\b", plain):
                hits.append(term)
            continue
        if _contains_token(plain, term):
            hits.append(term)
    return hits


def _strip_hallucinated_skill_items(value: str, forbidden_terms: Set[str]) -> str:
    """Drop comma-separated skill entries that contain hallucinated technologies."""
    parts = [p.strip() for p in re.split(r",\s*(?![^()]*\))", value) if p.strip()]
    kept: List[str] = []
    for p in parts:
        hits = find_hallucinated_terms(p, forbidden_terms)
        if hits:
            logger.warning("Blocked hallucinated skill entry '%s' (matched: %s).", p, ", ".join(hits))
            continue
        kept.append(p)
    return ", ".join(kept)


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
    forbidden_terms: Set[str],
    allow_length_overflow: bool = False,
    shrink_mode: bool = False,
) -> ResumeContentSlots:
    """Map LLM JSON back into exact template slots, enforcing counts, lengths, and zero hallucinations."""
    # Headline
    raw_headline = str(raw_slots.get("headline") or "").strip()
    if not raw_headline or find_hallucinated_terms(raw_headline, forbidden_terms) or len(raw_headline) > 58:
        headline = template.headline
    else:
        headline = re.sub(r"\*\*", "", raw_headline).strip()

    # Skills (exact count & preserve labels)
    llm_skills = raw_slots.get("skills") if isinstance(raw_slots.get("skills"), list) else []
    skills_out: List[Tuple[str, str]] = []
    for idx, orig in enumerate(template.skills):
        cand = llm_skills[idx] if idx < len(llm_skills) and isinstance(llm_skills[idx], dict) else {}
        label = str(cand.get("label") or orig.label).strip() or orig.label
        # Keep original label if hallucinated or drastically longer
        if find_hallucinated_terms(label, forbidden_terms) or len(label) > len(orig.label) + 12:
            label = orig.label
        val_raw = str(cand.get("value") or orig.value).strip()
        val_clean = _strip_hallucinated_skill_items(val_raw, forbidden_terms)
        max_len = (
            len(orig.value)
            if shrink_mode
            else int(len(orig.value) * (1.12 if allow_length_overflow else 1.05)) + 8
        )
        if not val_clean or len(val_clean) < int(len(orig.value) * 0.45) or len(val_clean) > max_len:
            val_clean = orig.value
        skills_out.append((label, val_clean))

    # Experience (exact company count & exact bullet count per company)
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
            bad = find_hallucinated_terms(cand_b, forbidden_terms)
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = target_len if shrink_mode else int(target_len * 1.06) + 8
            if bad:
                logger.warning("Reverted hallucinated %s bullet %d (%s).", orig_exp.company_hint, b_idx + 1, ", ".join(bad))
                bullets_out.append(orig_b)
            elif not allow_length_overflow and (plain_len > max_b_len or plain_len < int(target_len * 0.55)):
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

    # Projects (exact project count, titles untouched, exact bullet count per project)
    llm_projs = raw_slots.get("projects") if isinstance(raw_slots.get("projects"), list) else []
    projs_out: List[Dict[str, object]] = []
    for p_idx, orig_proj in enumerate(template.projects):
        cand_proj = llm_projs[p_idx] if p_idx < len(llm_projs) and isinstance(llm_projs[p_idx], dict) else {}
        tech_raw = str(cand_proj.get("tech_stack") or orig_proj.tech_stack).strip()
        tech_clean = _strip_hallucinated_skill_items(tech_raw, forbidden_terms)
        if not tech_clean or len(tech_clean) > len(orig_proj.tech_stack) + 25:
            tech_clean = orig_proj.tech_stack

        cand_bullets = cand_proj.get("bullets") if isinstance(cand_proj.get("bullets"), list) else []
        bullets_out = []
        for b_idx, orig_b in enumerate(orig_proj.bullets):
            target_len = orig_proj.target_lengths[b_idx]
            cand_b = str(cand_bullets[b_idx] or "").strip() if b_idx < len(cand_bullets) else ""
            if not cand_b:
                bullets_out.append(orig_b)
                continue
            bad = find_hallucinated_terms(cand_b, forbidden_terms)
            plain_len = len(re.sub(r"\*\*", "", cand_b))
            max_b_len = target_len if shrink_mode else int(target_len * 1.06) + 8
            if bad:
                logger.warning("Reverted hallucinated %s project bullet %d (%s).", orig_proj.title, b_idx + 1, ", ".join(bad))
                bullets_out.append(orig_b)
            elif not allow_length_overflow and (plain_len > max_b_len or plain_len < int(target_len * 0.55)):
                logger.warning(
                    "Reverted out-of-range %s project bullet %d (len=%d, target=%d).",
                    orig_proj.title, b_idx + 1, plain_len, target_len,
                )
                bullets_out.append(orig_b)
            elif shrink_mode and plain_len > max_b_len:
                bullets_out.append(orig_b)
            else:
                bullets_out.append(cand_b)
        projs_out.append({"tech_stack": tech_clean, "bullets": bullets_out})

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
    """Tailor ONLY text content inside the original template's exact LaTeX structure."""
    template = parse_resume_template(profile_name, latex_source)
    template_payload = template_to_prompt_payload(template)
    truth = candidate_profile_truth or _build_factual_profile_truth()
    forbidden = _build_forbidden_terms()

    prompt = get_resume_slot_optimization_prompt(
        profile_name=profile_name,
        template_payload=template_payload,
        job_info=job_info,
        evaluation=evaluation,
        candidate_profile_truth=truth,
        attempt=attempt,
    )

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1 if attempt == 1 else 0.15)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, forbidden_terms=forbidden, allow_length_overflow=False)
    rendered = render_template_latex(template, coerced)

    valid, issues = validate_latex_structure(rendered, reference_latex=latex_source)
    if not valid:
        raise ValueError(f"Rendered template LaTeX failed validation on attempt {attempt}: {'; '.join(issues)}")

    return rendered


def tighten_resume_latex_with_llm(latex_source: str, page_count: int) -> str:
    """Condense bullet wording while keeping the EXACT original LaTeX layout untouched."""
    template = parse_resume_template("Resume", latex_source)
    payload = template_to_prompt_payload(template)
    forbidden = _build_forbidden_terms()
    prompt = get_one_page_content_condense_prompt(payload, page_count)

    try:
        raw_slots = _invoke_slots_json(prompt, temperature=0.1)
    except AllTokensExhaustedException:
        raise

    coerced = _coerce_slots_strictly(template, raw_slots, forbidden_terms=forbidden, allow_length_overflow=False, shrink_mode=True)
    rendered = render_template_latex(template, coerced)

    valid, issues = validate_latex_structure(rendered, reference_latex=latex_source)
    if not valid:
        raise ValueError(f"Condensed template LaTeX failed validation: {'; '.join(issues)}")

    return rendered

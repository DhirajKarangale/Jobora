"""Independent Grounding Verifier preventing fabricated metrics, employers, dates, and unverified claims."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional, Set

from llm import AllTokensExhaustedException
from schemas.llm_outputs import GroundingCheckOutput
from shared.job_parsing import _contains_token
from shared.resume_analysis import extract_resume_text_for_matching
from utils.profile_parser import parse_candidate_profile

logger = logging.getLogger(__name__)

_METRIC_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:%|x\b|ms\b|s\b|sec\b|min\b|k\+|\+|lpa\b|users\b|tables\b|projects\b|downloads\b))",
    re.IGNORECASE,
)
_DICT_LEAK_PATTERNS = ("'text':", '"text":', "{'text'", '{"text"')
_KNOWN_EMPLOYERS_DEFAULT = ("infosys", "saral group", "saral")


@dataclass
class GroundingReport:
    grounded: bool
    hard_issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    unsupported_claims: List[str] = field(default_factory=list)


def _normalize_metric_token(raw: str) -> str:
    return re.sub(r"\s+", "", (raw or "").lower()).rstrip("+")


def _extract_numeric_tokens(text: str) -> Set[str]:
    norm: Set[str] = set()
    for m in _METRIC_RE.findall(text or ""):
        token = _normalize_metric_token(m)
        if token:
            norm.add(token)
    return norm


def _extract_changed_bullets(candidate_text: str, source_corpus: str) -> List[str]:
    src_low = (source_corpus or "").lower()
    changed: List[str] = []
    for raw in (candidate_text or "").splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        bullet = line[2:].strip()
        if len(bullet) < 25:
            continue
        probe = bullet[:40].lower()
        if probe not in src_low:
            changed.append(bullet)
    return changed


def verify_tailored_resume_grounding(
    *,
    latex_source: str,
    baseline_latex: str = "",
    plain_text: str = "",
    forbidden_terms: Optional[List[str]] = None,
    llm_json_fn: Optional[Callable[[str, Any], GroundingCheckOutput]] = None,
) -> GroundingReport:
    """Validate tailored resume text against the candidate's factual profile & baseline resume."""
    parsed = parse_candidate_profile()
    profile_text = str(parsed.get("profile_text") or "")
    baseline_text = extract_resume_text_for_matching(baseline_latex) if baseline_latex else ""
    cand_text = plain_text or extract_resume_text_for_matching(latex_source)

    source_corpus = f"{profile_text}\n{baseline_text}"
    src_low = source_corpus.lower()
    hard_issues: List[str] = []
    warnings: List[str] = []
    unsupported_claims: List[str] = []

    cand_low = cand_text.lower()
    for leak in _DICT_LEAK_PATTERNS:
        if leak in cand_low:
            hard_issues.append(f"Corrupted serialized dict artifact detected ({leak}).")
            break

    # Hard-block newly invented percentage/scale/latency metrics absent from both profile markdown and baseline resume.
    src_metrics = _extract_numeric_tokens(source_corpus)
    cand_metrics = _extract_numeric_tokens(cand_text)
    invented_metrics = sorted(m for m in cand_metrics if m not in src_metrics)
    if invented_metrics:
        hard_issues.append(
            f"Unverified metric(s) not found in profile or baseline: {', '.join(invented_metrics[:6])}."
        )

    # Hard-block genuine-gap skills newly fabricated into the tailored resume.
    if forbidden_terms:
        leaked_gaps: List[str] = []
        for term in forbidden_terms:
            clean_t = str(term or "").strip()
            if len(clean_t) < 2:
                continue
            t_low = clean_t.lower()
            # Only flag if truly absent from profile AND baseline AND now present in candidate text.
            if (
                not _contains_token(src_low, t_low)
                and _contains_token(cand_low, t_low)
            ):
                leaked_gaps.append(clean_t)
        if leaked_gaps:
            hard_issues.append(
                f"Fabricated genuine-gap skill(s) absent from profile: {', '.join(leaked_gaps[:6])}."
            )

    # Verify primary employer, exact dates, and real degree were not dropped or fabricated.
    if "infosys" not in cand_low and "infosys" in profile_text.lower():
        hard_issues.append("Verified primary employer 'Infosys' missing from tailored resume.")
    if "infosys" in cand_low:
        if not re.search(r"\b(?:aug(?:ust)?\.?\s+2024)\s*[-–—to]+\s*(?:present|current|now)\b", cand_low):
            if "2024" not in cand_low:
                hard_issues.append("Verified employment year '2024' missing from tailored resume.")
            else:
                warnings.append("Infosys date format differs from canonical 'Aug 2024 - Present'.")
    if "saral group" in cand_low:
        if not re.search(r"\b(?:jan(?:uary)?\.?\s+2024)\s*[-–—to]+\s*(?:jun(?:e)?\.?\s+2024)\b", cand_low):
            if "2024" not in cand_low:
                hard_issues.append("Saral Group internship missing verified 2024 dates.")
            else:
                warnings.append("Saral Group date format differs from canonical 'Jan 2024 - Jun 2024'.")
    if not any(tok in cand_low for tok in ("sinhgad", "sppu", "savitribai phule")):
        hard_issues.append("Verified university/college (Sinhgad College of Engineering / SPPU) missing.")
    if "8.18" not in cand_low and re.search(r"\b(?:cgpa|gpa)\s*[:\-]?\s*\d", cand_low):
        hard_issues.append("Modified/unverified CGPA detected (expected 8.18).")

    # Optional decoupled fast-tier LLM entailment check ONLY on newly rewritten bullets.
    enable_llm_check = os.getenv("ENABLE_LLM_GROUNDING_CHECK", "false").strip().lower() in (
        "1", "true", "yes", "on"
    )
    if enable_llm_check and llm_json_fn is not None:
        changed_bullets = _extract_changed_bullets(cand_text, source_corpus)[:12]
        if changed_bullets:
            bullets_block = "\n".join(f"- {b}" for b in changed_bullets)
            prompt = (
                "Check whether each tailored resume bullet below is FACTUALLY SUPPORTED by the candidate's SOURCE FACTS.\n"
                "Flag ONLY invented employers, unverified tools/frameworks never used by the candidate, fake metrics, or exaggerated ownership.\n"
                "Allow concise paraphrasing and accurate umbrella terms (e.g., FastAPI/REST -> 'backend APIs').\n"
                'Return ONLY JSON: {"grounded": true/false, "unsupported_claims": ["..."], "notes": "short"}.\n\n'
                f"SOURCE FACTS (truncated):\n{source_corpus[:5000]}\n\n"
                f"MODIFIED BULLETS:\n{bullets_block}"
            )
            try:
                verdict = llm_json_fn(prompt, GroundingCheckOutput)
                if not verdict.grounded or verdict.unsupported_claims:
                    unsupported_claims.extend(verdict.unsupported_claims[:8])
                    warnings.append(
                        f"Grounding verifier flagged {len(verdict.unsupported_claims)} potentially unsupported claim(s)."
                    )
            except AllTokensExhaustedException:
                raise
            except Exception as err:
                logger.warning("[GroundingVerifier] Optional LLM check failed (non-fatal): %s", err)

    is_grounded = len(hard_issues) == 0 and len(unsupported_claims) == 0
    if hard_issues or warnings:
        logger.info(
            "[GroundingVerifier] grounded=%s hard=%d warnings=%d",
            is_grounded,
            len(hard_issues),
            len(warnings),
        )
    return GroundingReport(
        grounded=is_grounded,
        hard_issues=hard_issues,
        warnings=warnings,
        unsupported_claims=unsupported_claims,
    )

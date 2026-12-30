from __future__ import annotations

import logging
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import EligibilityAssessment, EligibilityRequest
from agents.core.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol
from agents.eligibility.filters import (
    apply_hard_filters,
    check_core_skill_overlap,
    validate_llm_eligibility,
)
from agents.eligibility.prompts import get_eligibility_prompt, get_structuring_prompt
from agents.eligibility.triage import pre_llm_triage
from shared.experience import _normalize_structured_data
from shared.job_parsing import (
    ELIGIBILITY_MODELS,
    STRUCTURING_MODELS,
    _clean_portal_role,
    _deterministic_clean_jd,
    get_role_category_priority,
    get_valid_resumes,
    get_valid_role_categories,
    is_eligible_flag,
)
from shared.role_classifier import classify_job_role
from llm import AllTokensExhaustedException
from utils.profile_parser import load_candidate_profile_text, parse_candidate_profile

logger = logging.getLogger(__name__)


class JobEligibilityAgent(BaseAgent[EligibilityRequest, EligibilityAssessment]):
    """
    Specialized agent for job description cleaning, structuring, role classification,
    tiered hard filtering, core skill overlap verification, and LLM eligibility evaluation.
    """

    default_name: ClassVar[str] = "eligibility"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "jd_cleaning",
        "jd_structuring",
        "role_classification",
        "eligibility_checking",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "eligibility.check",
        "eligibility.evaluate",
    )

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        llm_provider: Optional[LLMProviderProtocol] = None,
    ) -> None:
        super().__init__(config=config)
        self._llm_provider: LLMProviderProtocol = llm_provider or DefaultLLMInvokerAdapter()

    def set_llm_provider(self, llm_provider: LLMProviderProtocol) -> None:
        self._llm_provider = llm_provider

    def _run_llm_json_step(self, text: str, prompt: str, models: List[str]) -> Dict[str, Any]:
        if not text or not text.strip():
            return {}
        try:
            result = self._llm_provider.generate_json(
                prompt,
                temperature=0.0,
                model_names=models,
            )
            if isinstance(result, dict) and result:
                return result
            raise ValueError("LLM output did not return valid non-empty JSON dict.")
        except AllTokensExhaustedException:
            raise
        except Exception as e:
            raise RuntimeError(f"LLM JSON step failed: {str(e)}") from e

    def _normalize_request(self, request: EligibilityRequest | Dict[str, Any] | str) -> Tuple[str, str, str, str, str, Optional[Dict[str, Any]], str, bool]:
        if isinstance(request, EligibilityRequest):
            job_input = request.job
            if isinstance(job_input, dict):
                raw_text = request.raw_text or str(job_input.get("description") or "")
                jid = request.job_id or str(job_input.get("id") or "")
                sjid = request.source_job_id or str(job_input.get("source_job_id") or "")
                job_role = _clean_portal_role(request.job_role or job_input.get("role", ""))
                company = str(request.company or job_input.get("company") or "").strip()
            else:
                raw_text = request.raw_text or (str(job_input) if job_input is not None else "")
                jid = request.job_id
                sjid = request.source_job_id
                job_role = _clean_portal_role(request.job_role)
                company = str(request.company or "").strip()
            return (
                raw_text,
                jid,
                sjid,
                job_role,
                company,
                request.structured_data,
                request.profile_data,
                request.skip_structuring,
            )

        if isinstance(request, dict):
            raw_text = str(request.get("description") or "")
            jid = str(request.get("id") or "")
            sjid = str(request.get("source_job_id") or "")
            job_role = _clean_portal_role(request.get("role", ""))
            company = str(request.get("company") or "").strip()
            return raw_text, jid, sjid, job_role, company, None, "", False

        return str(request or ""), "", "", "", "", None, "", False

    def run(
        self,
        request: EligibilityRequest | Dict[str, Any] | str,
        context: Optional[SharedAgentContext] = None,
    ) -> EligibilityAssessment:
        (
            raw_text,
            jid,
            sjid,
            job_role,
            company,
            pre_structured,
            profile_data,
            skip_structuring,
        ) = self._normalize_request(request)

        if not raw_text and not pre_structured:
            prios = get_role_category_priority()
            assessment = EligibilityAssessment(
                id=jid,
                source_job_id=sjid,
                eligible="NO",
                is_eligible=False,
                match_tier="NO",
                role_category="OTHER",
                role_priority=prios["OTHER"],
                reasoning="Empty job description.",
            )
            if context is not None:
                context.set_artifact("eligibility_assessment", assessment)
            return assessment

        cleaned_text = _deterministic_clean_jd(raw_text) if raw_text else ""

        # Layer -1: Conservative zero-token pre-LLM triage for obvious non-target titles/YOE/blacklist.
        if not pre_structured:
            triage_hit = pre_llm_triage(job_role, cleaned_text or raw_text, company=company)
            if triage_hit is not None:
                triage_cat, triage_reason = triage_hit
                logger.info("[PreLLMTriage] Skipped job %s (%s): %s", jid, job_role, triage_reason)
                prios = get_role_category_priority()
                assessment = EligibilityAssessment(
                    id=jid,
                    source_job_id=sjid,
                    eligible="NO",
                    is_eligible=False,
                    match_tier="NO",
                    role_category=triage_cat,
                    role_priority=prios.get(triage_cat, prios["OTHER"]),
                    reasoning=triage_reason,
                    cleaned_description=cleaned_text,
                    structured_data={
                        "role": job_role or "Not provided",
                        "match_tier": "NO",
                        "role_category": triage_cat,
                        "role_priority": prios.get(triage_cat, prios["OTHER"]),
                        "eligibility_reason": triage_reason[: int(self.config.get("max_reasoning_chars", 1200))],
                    },
                    validation_flags=["pre_llm_triage"],
                )
                self._publish_context(context, assessment)
                return assessment

        if skip_structuring and isinstance(pre_structured, dict) and pre_structured:
            structured_data = _normalize_structured_data(dict(pre_structured), job_role=job_role)
        else:
            structuring_models = self.config.get("structuring_models", STRUCTURING_MODELS)
            struct_prompt = get_structuring_prompt(
                cleaned_text,
                raw_text=raw_text,
                job_role=job_role,
                company=company,
            )
            structured_dict = self._run_llm_json_step(cleaned_text, struct_prompt, structuring_models)
            structured_data = _normalize_structured_data(structured_dict, job_role=job_role)

        effective_text = cleaned_text or raw_text

        # Layer 0: Priority-ordered role classification (AI=1 > MERN=2 > Java=3 > OTHER=4)
        role_info = classify_job_role(structured_data, job_role=job_role, raw_text=effective_text)

        # Layer 1: Tiered deterministic hard filters
        hard_filter_result = apply_hard_filters(
            structured_data,
            raw_text=effective_text,
            job_role=job_role,
            role_info=role_info,
            company=company,
        )
        if hard_filter_result.get("override"):
            valid_cats = get_valid_role_categories()
            prios = get_role_category_priority()
            rej_cat = hard_filter_result.get("role_category", role_info.get("category", "OTHER"))
            if rej_cat not in valid_cats:
                rej_cat = "OTHER"
            rej_prio = int(hard_filter_result.get("role_priority") or prios.get(rej_cat, prios["OTHER"]))
            rej_reason = str(hard_filter_result.get("reason") or "Ineligible based on hard filter.")
            structured_out = dict(structured_data)
            structured_out["match_tier"] = "NO"
            structured_out["role_category"] = rej_cat
            structured_out["role_priority"] = rej_prio
            if rej_reason:
                structured_out["eligibility_reason"] = rej_reason[: int(self.config.get("max_reasoning_chars", 1200))]
            assessment = EligibilityAssessment(
                id=jid,
                source_job_id=sjid,
                eligible="NO",
                is_eligible=False,
                match_tier="NO",
                role_category=rej_cat,
                role_priority=rej_prio,
                reasoning=rej_reason,
                cleaned_description=cleaned_text,
                structured_data=structured_out,
                role_info=role_info,
                hard_filter_result=hard_filter_result,
                secondary_category=role_info.get("secondary_category"),
            )
            self._publish_context(context, assessment)
            return assessment

        parsed_profile = parse_candidate_profile()
        compact_profile = profile_data or parsed_profile.get("compact_profile", "") or load_candidate_profile_text()
        rules_config = parsed_profile.get("rules_config", {})
        allowed_skills = parsed_profile.get("allowed_skills", set())

        valid_resumes = get_valid_resumes()
        valid_cats = get_valid_role_categories()
        prios = get_role_category_priority()
        role_category = hard_filter_result.get("role_category", role_info.get("category", "OTHER"))
        role_priority = int(hard_filter_result.get("role_priority") or prios.get(role_category, prios["OTHER"]))
        location_check = hard_filter_result.get("location_check")
        if isinstance(location_check, dict):
            location_check = dict(location_check)
            location_check["_evaluated_for"] = role_category

        # Layer 2a: Core skill overlap (required_core_skills ONLY, tiered by role category)
        skill_check = check_core_skill_overlap(
            structured_data,
            allowed_skills,
            rules_config=rules_config,
            raw_text=effective_text,
            role_category=role_category if role_category in valid_resumes else None,
        )
        if skill_check.get("override"):
            rej_reason = str(skill_check.get("reason") or "Ineligible: core skill mismatch.")
            structured_out = dict(structured_data)
            structured_out["match_tier"] = "NO"
            structured_out["role_category"] = role_category if role_category in valid_cats else "OTHER"
            structured_out["role_priority"] = role_priority
            if rej_reason:
                structured_out["eligibility_reason"] = rej_reason[: int(self.config.get("max_reasoning_chars", 1200))]
            assessment = EligibilityAssessment(
                id=jid,
                source_job_id=sjid,
                eligible="NO",
                is_eligible=False,
                match_tier="NO",
                role_category=structured_out["role_category"],
                role_priority=role_priority,
                reasoning=rej_reason,
                cleaned_description=cleaned_text,
                structured_data=structured_out,
                role_info=role_info,
                hard_filter_result=hard_filter_result,
                skill_check=skill_check,
                secondary_category=role_info.get("secondary_category"),
            )
            self._publish_context(context, assessment)
            return assessment

        # Build concise context notes for the LLM
        notes: List[str] = [
            f"Pre-classified role category: {role_category} (priority={role_priority}, confidence={role_info.get('confidence', 'LOW')}) — {role_info.get('reason', '')}"
        ]
        if hard_filter_result.get("stretch_reasons"):
            notes.extend(hard_filter_result["stretch_reasons"])
        if skill_check.get("incompatible_flags"):
            notes.append(
                f"Note: core list contains {', '.join(skill_check['incompatible_flags'])}; verify if truly mandatory dealbreaker or adjacent/bonus."
            )
        if hard_filter_result.get("extraction_incomplete"):
            notes.append("Structuring was sparse/incomplete — rely on RAW JD EXCERPT below to classify and evaluate fairly.")
        if structured_data.get("required_core_skills"):
            notes.append(
                f"Skill overlap telemetry (required only): {skill_check.get('match_ratio', 0):.0%} "
                f"(matched={skill_check.get('matched', [])[:10]}, unmatched={skill_check.get('unmatched', [])[:10]})."
            )

        eval_structured = dict(structured_data)
        raw_core = structured_data.get("required_core_skills") or structured_data.get("core_skills") or []
        grouped_view = skill_check.get("grouped_core") or []
        if isinstance(raw_core, list) and grouped_view and len(grouped_view) < len(raw_core):
            eval_structured["required_core_skills"] = grouped_view
            eval_structured["core_skills"] = grouped_view

        if hard_filter_result.get("extraction_incomplete"):
            eval_structured["raw_jd_excerpt"] = effective_text[:6000]

        eligibility_models = self.config.get("eligibility_models", ELIGIBILITY_MODELS)
        prompt = get_eligibility_prompt(
            eval_structured,
            compact_profile,
            evidence_summary="",
            job_role=job_role,
            company=company,
            context_notes="\n".join(f"- {n}" for n in notes),
        )
        llm_result = self._run_llm_json_step(effective_text, prompt, eligibility_models)

        # Layer 3: Tiered post-LLM validation
        final_result = validate_llm_eligibility(
            llm_result,
            rules_config,
            structured_data=eval_structured,
            min_req_exp=hard_filter_result.get("min_req_exp"),
            role_info=role_info,
            location_check=location_check,
        )

        eligible_val = str(final_result.get("Eligible", final_result.get("eligible", "NO"))).strip()
        is_elig = is_eligible_flag(eligible_val)
        match_tier = str(final_result.get("match_tier") or ("HIGH" if is_elig else "NO")).strip().upper()
        if is_elig and match_tier not in ("HIGH", "STRETCH"):
            match_tier = "HIGH"
        elif not is_elig:
            match_tier = "NO"

        final_cat = str(final_result.get("role_category") or ("OTHER" if not is_elig else role_category)).strip()
        if final_cat not in valid_cats:
            final_cat = "OTHER"
        final_prio = int(final_result.get("role_priority") or prios.get(final_cat, prios["OTHER"]))
        reasoning = str(final_result.get("Reasoning") or "").strip()

        structured_out = dict(structured_data)
        structured_out["match_tier"] = match_tier
        structured_out["role_category"] = final_cat
        structured_out["role_priority"] = final_prio
        if reasoning:
            structured_out["eligibility_reason"] = reasoning[: int(self.config.get("max_reasoning_chars", 1200))]

        assessment = EligibilityAssessment(
            id=jid,
            source_job_id=sjid,
            eligible=eligible_val,
            is_eligible=is_elig,
            match_tier=match_tier,
            role_category=final_cat,
            role_priority=final_prio,
            reasoning=reasoning,
            cleaned_description=cleaned_text,
            structured_data=structured_out,
            role_info=role_info,
            hard_filter_result=hard_filter_result,
            skill_check=skill_check,
            validation_flags=list(final_result.get("validation_flags") or []),
            role_domain=str(final_result.get("role_domain") or ""),
            secondary_category=role_info.get("secondary_category"),
        )
        self._publish_context(context, assessment)
        return assessment

    @staticmethod
    def _publish_context(context: Optional[SharedAgentContext], assessment: EligibilityAssessment) -> None:
        if context is None:
            return
        context.set_artifact("cleaned_description", assessment.cleaned_description)
        context.set_artifact("structured_data", assessment.structured_data)
        context.set_artifact("role_info", assessment.role_info)
        context.set_artifact("eligibility_assessment", assessment)

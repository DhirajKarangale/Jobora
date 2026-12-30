from __future__ import annotations

import logging
import os
from typing import ClassVar, Dict, Optional, Tuple

from agents.core.base import AgentConfig, BaseAgent
from agents.core.context import SharedAgentContext
from agents.core.messages import AgentMessage, ResumeSelectionRequest, ResumeSelectionResult
from agents.core.protocols import DefaultLLMInvokerAdapter, LLMProviderProtocol
from agents.resume_selection.prompts import get_resume_selection_prompt
from agents.resume_selection.selector import _normalize_resume_choice, select_resume_deterministically
from shared.job_parsing import (
    ELIGIBILITY_MODELS,
    get_role_category_priority,
    get_valid_resumes,
    get_valid_role_categories,
)
from llm import AllTokensExhaustedException
from utils.profile_parser import PROFILE_DIR, build_resume_profiles, get_verified_resume_files, parse_candidate_profile

logger = logging.getLogger(__name__)


class ResumeSelectionAgent(BaseAgent[ResumeSelectionRequest, ResumeSelectionResult]):
    """
    Specialized agent that selects the best content-verified resume track dynamically
    from `profile/rules/tracks.json` (plus optional secondary track), using LLM selection
    with deterministic fallback.
    """

    default_name: ClassVar[str] = "resume_selection"
    capabilities: ClassVar[Tuple[str, ...]] = (
        "resume_selection",
        "track_alignment",
    )
    handled_message_types: ClassVar[Tuple[str, ...]] = (
        "resume.select",
        "resume.select_fallback",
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

    def select_fallback_track(self, request: ResumeSelectionRequest) -> ResumeSelectionResult:
        """Select closest resume track deterministically (used for ineligible diagnostics or fallback)."""
        valid_resumes = get_valid_resumes()
        valid_cats = get_valid_role_categories()
        prios = get_role_category_priority()
        other_prio = prios.get("OTHER", len(valid_resumes) + 1)

        role_cat = request.role_category if request.role_category in valid_resumes else None
        fb_primary, fb_secondary = select_resume_deterministically(
            request.structured_data,
            job_role=request.job_role,
            raw_text=request.raw_text,
            role_category=role_cat,
        )
        from profile_store import load_profile_bundle

        fallback_default = str(self.config.get("fallback_profile") or load_profile_bundle().tracks.fallback_track)
        chosen = fb_primary or fallback_default
        secondary = fb_secondary if (fb_secondary in valid_resumes and fb_secondary != chosen) else None
        verified_files = get_verified_resume_files()
        file_entry = verified_files.get(chosen)
        verified_path = os.path.join(PROFILE_DIR, file_entry[0]) if file_entry else None

        resolved_cat = request.role_category if request.role_category in valid_cats else chosen
        return ResumeSelectionResult(
            fit_resume=chosen,
            secondary_resume=secondary,
            role_category=resolved_cat,
            role_priority=prios.get(resolved_cat, other_prio),
            reasoning="Selected via deterministic content-verified track fallback.",
            used_fallback=True,
            verified_file_path=verified_path,
        )

    def run(
        self,
        request: ResumeSelectionRequest | Dict[str, object],
        context: Optional[SharedAgentContext] = None,
    ) -> ResumeSelectionResult:
        if isinstance(request, dict):
            request = ResumeSelectionRequest(**request)
        valid_resumes = get_valid_resumes()
        valid_cats = get_valid_role_categories()
        prios = get_role_category_priority()
        other_prio = prios.get("OTHER", len(valid_resumes) + 1)
        if not request.is_eligible:
            res = ResumeSelectionResult(
                fit_resume=None,
                secondary_resume=None,
                role_category=request.role_category if request.role_category in valid_cats else "OTHER",
                role_priority=prios.get(request.role_category or "OTHER", other_prio),
                reasoning="Job is not eligible; no primary resume selected.",
                used_fallback=False,
            )
            if context is not None:
                context.set_artifact("resume_selection", res)
            return res

        parsed_profile = parse_candidate_profile()
        resume_profiles_text = parsed_profile.get("resume_profiles") or build_resume_profiles()
        verified_files = get_verified_resume_files()

        role_category = request.role_category
        fit_resume: Optional[str] = None
        secondary_resume: Optional[str] = None
        reasoning = ""
        used_fallback = False

        # When role_category is already a verified track ID, align deterministically.
        if role_category in valid_resumes:
            _, fb_secondary = select_resume_deterministically(
                request.structured_data,
                job_role=request.job_role,
                raw_text=request.raw_text,
                role_category=role_category,
            )
            fit_resume = role_category
            secondary_resume = fb_secondary if (fb_secondary in valid_resumes and fb_secondary != fit_resume) else None
            reasoning = f"Aligned deterministically to classified track '{fit_resume}'."
            used_fallback = False
        else:
            allow_llm = bool(request.allow_llm and self.config.get("allow_llm", True))
            if allow_llm and request.raw_text.strip():
                try:
                    prompt = get_resume_selection_prompt(
                        request.structured_data,
                        resume_profiles_text,
                        job_role=request.job_role,
                        role_category="",
                    )
                    models = self.config.get("models", ELIGIBILITY_MODELS)
                    llm_result = self._llm_provider.generate_json(
                        prompt,
                        temperature=0.0,
                        model_names=models,
                    )
                    if isinstance(llm_result, dict) and llm_result:
                        fit_resume = _normalize_resume_choice(llm_result.get("fit_resume", ""))
                        secondary_raw = _normalize_resume_choice(llm_result.get("secondary_resume", ""))
                        secondary_resume = secondary_raw if secondary_raw and secondary_raw != fit_resume else None
                        reasoning = str(llm_result.get("reasoning") or "").strip()
                    else:
                        raise ValueError("LLM output did not return valid non-empty JSON dict.")
                except AllTokensExhaustedException:
                    raise
                except Exception as err:
                    logger.warning(
                        "Resume selector LLM failed for role '%s'; using deterministic fallback: %s",
                        request.job_role,
                        err,
                    )
                    reasoning = f"Fallback selection used ({str(err)[:120]})."
                    used_fallback = True

        # Strict alignment invariant: classified verified track -> exact matching resume track
        if role_category in valid_resumes and fit_resume != role_category:
            prev_choice = fit_resume
            fit_resume = role_category
            if prev_choice in valid_resumes and prev_choice != fit_resume and not secondary_resume:
                secondary_resume = prev_choice
            if secondary_resume == fit_resume:
                secondary_resume = None
            if prev_choice:
                logger.info(
                    "Aligned resume selection for role '%s' from LLM choice '%s' to verified track '%s'.",
                    request.job_role,
                    prev_choice,
                    fit_resume,
                )

        if fit_resume not in valid_resumes:
            used_fallback = True
            fb_primary, fb_secondary = select_resume_deterministically(
                request.structured_data,
                job_role=request.job_role,
                raw_text=request.raw_text,
                role_category=role_category if role_category in valid_resumes else None,
            )
            fit_resume = fb_primary
            if secondary_resume == fit_resume:
                secondary_resume = None
            if not secondary_resume and fb_secondary and fb_secondary != fit_resume:
                secondary_resume = fb_secondary
            if not reasoning:
                reasoning = "Selected via deterministic content-verified track fallback."

        if fit_resume not in verified_files:
            logger.error("Selected resume track '%s' is missing a verified resume template in profile/rules/tracks.json!", fit_resume)

        file_entry = verified_files.get(fit_resume or "")
        verified_path = os.path.join(PROFILE_DIR, file_entry[0]) if file_entry else None
        resolved_cat = role_category if role_category in valid_cats else (fit_resume or "OTHER")

        res = ResumeSelectionResult(
            fit_resume=fit_resume,
            secondary_resume=secondary_resume,
            role_category=resolved_cat,
            role_priority=prios.get(resolved_cat, other_prio),
            reasoning=reasoning,
            used_fallback=used_fallback,
            verified_file_path=verified_path,
        )
        if context is not None:
            context.set_artifact("resume_selection", res)
        return res

    def handle_message(
        self,
        message: AgentMessage,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        if message.message_type == "resume.select_fallback":
            req = (
                message.payload
                if isinstance(message.payload, ResumeSelectionRequest)
                else ResumeSelectionRequest(**dict(message.payload))
            )
            res = self.select_fallback_track(req)
            if context is not None:
                context.set_artifact("resume_selection_fallback", res)
            reply = message.reply(sender=self.name, payload=res)
            if context is not None:
                context.record_message(reply)
            return reply
        return super().handle_message(message, context=context)

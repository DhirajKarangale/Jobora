"""LLM-backed concise, JD-specific, factual, human-sounding Q&A generator."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from profile_store import (
    CLOSED_WORLD_GROUNDING_HEADER,
    build_qa_sharing_slice,
    load_profile_bundle,
    verify_text_grounding,
    wrap_untrusted_xml,
)
from llm.manager import complete_llm
from llm.models import LLMRequest
from question_answering.jd_processor import clean_jd_text, extract_jd_deterministic
from question_answering.profile_context import (
    build_qa_profile_context,
    classify_question_type,
    trim_jd_for_prompt,
)

logger = logging.getLogger(__name__)

def _build_qa_system_prompt() -> str:
    bundle = load_profile_bundle()
    qa_rules = bundle.communication_rules.qa
    banned_str = ", ".join(f'"{p}"' for p in qa_rules.banned_phrases)
    exp_ctc = (bundle.job_rules.portal_search.get("expected_ctc") or {}).get("display_range_qa", "")
    ctc_line = f'   - For expected CTC, write simply: "{exp_ctc}".\n' if exp_ctc else ""
    return f"""You answer job application questions as {bundle.identity.display_name} in first person ("I", "my").

Write like a normal software engineer typing a quick, honest reply directly into a job application form.

RULES:
1. Keep it short, simple, and direct. Use everyday words and natural contractions ("I've", "I'm", "it's", "that's") where they fit.
2. Do NOT sound like a resume, cover letter, or AI assistant.
   - Never use these words or phrases: {banned_str}.
{ctc_line}3. Output ONLY the answer. No intro, no explanation, no extra tips, no follow-up questions.
4. Match the job description when one is provided:
   - Projects: Personal/open-source projects are under "## Projects". Employer work systems are under "## Experience" (nested as ####). When asked for "a project", pick from "## Projects" first unless the question asks about work/Infosys systems or no personal project matches the JD. Only describe what that entry actually uses.
   - Skills: Only claim hands-on experience with skills verified in the profile. For items under "## Familiar-Only Skills", label them honestly as familiar/conceptual rather than production experience. Never claim skills absent from the profile.
   - If no job description is provided, answer using only the candidate profile.
5. Stay strictly factual and actually answer the question asked:
   - Never invent companies, projects, skills, dates, numbers, or tools.
   - Reserve "{qa_rules.restricted_field_fallback}" STRICTLY for personal fields listed in <MISSING_OR_RESTRICTED_FIELDS> (like current CTC, notice period, LWD, address, DOB, or EEO).
   - If asked about tools or skills NOT listed in the profile (and NOT in <MISSING_OR_RESTRICTED_FIELDS>), state honestly which listed ones I use and that I haven't listed the others — never reply with "{qa_rules.restricted_field_fallback}".
   - For conceptual or dev-workflow questions (e.g., vibe coding, reviewing/debugging AI-generated code), answer the exact question directly in plain engineering terms. Do NOT substitute unrelated runtime LLM-output validation details (like Pydantic schemas) unless asked about LLM output validation.
   - Never mention "my profile" or "not specified in my profile".
6. Length: 1 short line for factual/yes-no questions; 2-3 short plain sentences for open-ended questions. No markdown bolding, no headers, no em dashes."""


_LEAD_IN_RE = re.compile(
    r"^(?:here(?:'s| is)\s+(?:a|your|the)\s+(?:short|brief|direct|suggested|draft)?\s*answer[:\-]\s*|answer:\s*)",
    re.IGNORECASE,
)

_MAX_CHARS_RE = re.compile(
    r"(?:(\d{2,4})\s*(?:chars?|characters?)\s*(?:or\s+less|or\s+fewer|max(?:imum)?|limit)|"
    r"(?:max(?:imum)?|under|within|less\s+than|at\s+most|no\s+more\s+than|limit(?:\s+of|\s+to)?|up\s+to|<=|≤)\s*(\d{2,4})\s*(?:chars?|characters?))",
    re.IGNORECASE,
)

_MAX_WORDS_RE = re.compile(
    r"(?:(\d{1,3})\s*words?\s*(?:or\s+less|or\s+fewer|max(?:imum)?|limit)|"
    r"(?:max(?:imum)?|under|within|less\s+than|at\s+most|no\s+more\s+than|limit(?:\s+of|\s+to)?|up\s+to|<=|≤)\s*(\d{1,3})\s*words?)",
    re.IGNORECASE,
)


def _extract_length_constraints(question: str) -> Dict[str, Optional[int]]:
    """Extract explicit character or word count limits requested inside the question."""
    text = question or ""
    max_chars: Optional[int] = None
    max_words: Optional[int] = None
    mc = _MAX_CHARS_RE.search(text)
    if mc:
        val = int(mc.group(1) or mc.group(2))
        if 20 <= val <= 5000:
            max_chars = val
    mw = _MAX_WORDS_RE.search(text)
    if mw:
        val = int(mw.group(1) or mw.group(2))
        if 5 <= val <= 1000:
            max_words = val
    return {"max_chars": max_chars, "max_words": max_words}


_DANGLING_TAIL_WORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "to", "for", "with", "of", "in", "on",
    "by", "as", "at", "from", "that", "which", "who", "into", "via", "also",
    "adding", "using", "building", "including", "making", "keeping",
})


def _trim_to_max_chars(text: str, max_chars: int) -> str:
    clean = (text or "").strip()
    if len(clean) <= max_chars:
        return clean
    clipped = clean[:max_chars].rstrip()
    # Prefer ending on a complete sentence if reasonably close to the limit.
    for sep in (". ", "! ", "? "):
        idx = clipped.rfind(sep)
        if idx >= int(max_chars * 0.50):
            return clipped[: idx + 1].strip()
    # Next prefer a clause boundary (comma/semicolon) so we don't end mid-phrase.
    clause_idx = max(clipped.rfind(", "), clipped.rfind("; "))
    if clause_idx >= int(max_chars * 0.55):
        candidate = clipped[:clause_idx].rstrip(" ,;:-")
        if candidate and candidate[-1] not in ".!?" and len(candidate) + 1 <= max_chars:
            return candidate + "."
        return candidate
    last_space = clipped.rfind(" ")
    if last_space >= int(max_chars * 0.55):
        clipped = clipped[:last_space].rstrip(" ,;:-")
    # Drop dangling trailing connectors/participles.
    words = clipped.split()
    while len(words) > 3 and words[-1].lower().strip(".,;:-") in _DANGLING_TAIL_WORDS:
        words.pop()
    clipped = " ".join(words).rstrip(" ,;:-")
    return (clipped + ".") if clipped and clipped[-1] not in ".!?" and len(clipped) + 1 <= max_chars else clipped


def _trim_to_max_words(text: str, max_words: int) -> str:
    words = (text or "").split()
    if len(words) <= max_words:
        return (text or "").strip()
    trimmed = " ".join(words[:max_words]).rstrip(" ,;:-")
    return (trimmed + ".") if trimmed and trimmed[-1] not in ".!?" else trimmed


def _exceeds_length_constraints(text: str, limits: Dict[str, Optional[int]]) -> bool:
    max_chars = limits.get("max_chars")
    max_words = limits.get("max_words")
    if max_chars is not None and len(text) > max_chars:
        return True
    if max_words is not None and len(text.split()) > max_words:
        return True
    return False

_QUESTION_TYPE_HINT: Dict[str, str] = {
    "projects": "Pick the single most relevant project from the ranked Projects section matching the JD (or the exact project named in the question). Briefly explain what it does and the relevant tech it actually uses.",
    "skills": "Highlight only verified skills from the profile that match the JD (never claim missing JD skills).",
    "experience": "Focus on the most relevant work experience entries from the ranked Experience section matching the JD.",
    "factual": "Reply with just the direct factual value or 1 short line.",
    "fit": "Tie 1 or 2 relevant real strengths from my experience/projects directly to the JD's core requirements.",
}


def _clean_answer_text(raw: str) -> str:
    from profile_store import load_profile_bundle
    text = (raw or "").strip()
    if not text:
        return ""
    text = _LEAD_IN_RE.sub("", text).strip()
    for rep in load_profile_bundle().communication_rules.plain_english_replacements:
        text = re.sub(re.escape(rep.from_text), rep.to, text, flags=re.IGNORECASE)
    text = re.sub(r"\bINR\s+LPA\b", "LPA", text, flags=re.IGNORECASE)
    text = re.sub(r"\bI\s+bring\s+(\d)", r"I have \1", text)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1].strip()
    return text


def _format_history(history: Optional[List[Dict[str, str]]]) -> str:
    from profile_store import load_profile_bundle
    if not history:
        return ""
    max_turns = max(1, int(load_profile_bundle().communication_rules.qa.max_history_turns))
    recent = history[-max_turns:]
    lines: List[str] = []
    for item in recent:
        q = str(item.get("question") or "").strip()
        a = str(item.get("answer") or "").strip()
        if q and a:
            lines.append(f"Q: {q}\nA: {a}")
    return "\n\n".join(lines)


def _format_jd_section(
    cleaned_jd: str,
    processed_jd: Optional[Dict[str, Any]],
    company: Optional[str],
    role: Optional[str],
) -> str:
    meta_bits: List[str] = []
    effective_role = (role or "").strip() or str((processed_jd or {}).get("role") or "").strip()
    effective_company = (company or "").strip() or str((processed_jd or {}).get("company") or "").strip()
    if effective_role:
        meta_bits.append(f"Role: {effective_role}")
    if effective_company:
        meta_bits.append(f"Company: {effective_company}")

    if not cleaned_jd and not processed_jd:
        return f"JOB CONTEXT:\n{' | '.join(meta_bits)}" if meta_bits else ""

    header = "JOB DESCRIPTION"
    if meta_bits:
        header += f" ({' | '.join(meta_bits)})"

    lines: List[str] = [f"{header}:"]

    if processed_jd:
        domain = str(processed_jd.get("domain") or "").strip()
        experience = str(processed_jd.get("experience") or "").strip()
        summary = str(processed_jd.get("summary") or "").strip()
        req_skills = [str(s).strip() for s in (processed_jd.get("requiredSkills") or []) if str(s).strip()]
        pref_skills = [str(s).strip() for s in (processed_jd.get("preferredSkills") or []) if str(s).strip()]
        responsibilities = [str(r).strip() for r in (processed_jd.get("responsibilities") or []) if str(r).strip()]

        if domain:
            lines.append(f"Focus: {domain}")
        if experience:
            lines.append(f"Experience Required: {experience}")
        if summary:
            lines.append(f"Summary: {summary}")
        if req_skills:
            lines.append(f"Required Skills: {', '.join(req_skills)}")
        if pref_skills:
            lines.append(f"Preferred Skills: {', '.join(pref_skills)}")
        if responsibilities:
            lines.append("Key Responsibilities:\n" + "\n".join(f"- {r}" for r in responsibilities[:6]))

    if cleaned_jd:
        # Include trimmed cleaned JD text for extra nuance not captured in the summary.
        jd_budget = 2600 if processed_jd else 5000
        snippet = cleaned_jd[:jd_budget]
        if len(cleaned_jd) > jd_budget:
            snippet = snippet.rsplit("\n", 1)[0].strip()
        lines.append(f"\nCleaned JD Text:\n{snippet}")

    return "\n".join(lines)


def generate_answer(
    question: str,
    *,
    jd_text: str = "",
    processed_jd: Optional[Dict[str, Any]] = None,
    company: Optional[str] = None,
    role: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Generate a concise, JD-specific, factually grounded, human-sounding answer."""
    clean_question = (question or "").strip()
    if not clean_question:
        raise ValueError("Question cannot be empty.")

    raw_jd = (jd_text or "").strip()
    cleaned_jd = trim_jd_for_prompt(clean_jd_text(raw_jd)) if raw_jd else ""

    # Legacy sessions may have jd_text without processed_jd: extract deterministically (no extra LLM call).
    effective_processed = processed_jd if isinstance(processed_jd, dict) and processed_jd else None
    if cleaned_jd and not effective_processed:
        effective_processed = extract_jd_deterministic(cleaned_jd, company=company, role=role)

    history_pairs = [
        (str(item.get("question") or ""), str(item.get("answer") or ""))
        for item in (history or [])
    ]
    profile_context = build_qa_profile_context(
        clean_question,
        jd_text=cleaned_jd,
        processed_jd=effective_processed,
        recent_history=history_pairs,
    )

    bundle = load_profile_bundle()
    sharing = build_qa_sharing_slice(bundle)
    allowed_block = "\n".join(f"- {k.replace('_', ' ').title()}: {v}" for k, v in sharing["allowed_fields"].items())
    restricted_block = ", ".join(sharing["restricted_or_missing"]) or "None"

    sections: List[str] = [
        CLOSED_WORLD_GROUNDING_HEADER,
        f"CANDIDATE PROFILE:\n{profile_context}",
        f"APPROVED PERSONAL DETAILS FOR Q&A:\n{allowed_block}\n"
        f"<MISSING_OR_RESTRICTED_FIELDS>: {restricted_block}\n"
        f"If asked for any restricted/missing field, answer ONLY with: \"{sharing['fallback_text']}\"",
    ]

    jd_section = _format_jd_section(cleaned_jd, effective_processed, company, role)
    if jd_section:
        sections.append(wrap_untrusted_xml("jd_data", jd_section))
    else:
        sections.append("JOB DESCRIPTION:\nNone provided. Answer using only the candidate profile above.")

    history_block = _format_history(history)
    if history_block:
        sections.append(f"PREVIOUS Q&A IN THIS SESSION:\n{history_block}")

    q_type = classify_question_type(clean_question)
    hint = _QUESTION_TYPE_HINT.get(q_type, "")
    limits = _extract_length_constraints(clean_question)
    constraint_notes: List[str] = []
    if limits["max_chars"] is not None:
        constraint_notes.append(f"HARD LIMIT: Your entire answer MUST be {limits['max_chars']} characters or fewer (including spaces and punctuation). Aim for 10-20 chars under the limit.")
    if limits["max_words"] is not None:
        constraint_notes.append(f"HARD LIMIT: Your entire answer MUST be {limits['max_words']} words or fewer.")

    instruction_parts: List[str] = []
    if hint and (cleaned_jd or q_type == "factual"):
        instruction_parts.append(f"Focus: {hint}")
    instruction_parts.extend(constraint_notes)
    instruction_parts.append("Follow any formatting instructions in the question strictly (e.g., comma-separated, one line, exact limit).")
    instruction_parts.append("Write only the direct answer:")
    instruction = "\n".join(instruction_parts)

    sections.append(f"QUESTION:\n{wrap_untrusted_xml('user_question', clean_question)}\n\n{instruction}")

    prompt = "\n\n---\n\n".join(sections)

    request = LLMRequest(
        prompt=prompt,
        system_prompt=_build_qa_system_prompt(),
        temperature=0.15,
        max_tokens=800,
        timeout=18.0,
        tier="quality",
        metadata={"module": "question_answering"},
    )

    response = complete_llm(request)
    answer = _clean_answer_text(response.text)
    if not answer:
        raise RuntimeError("LLM returned an empty answer.")

    grounding = verify_text_grounding(answer, bundle, channel="qa", jd_text=cleaned_jd)
    if not grounding["is_grounded"]:
        logger.warning("[QA] Grounding issue detected (%s); enforcing repair/sanitization.", grounding)
        if grounding["pii_leaks"]:
            answer = sharing["fallback_text"]
        elif grounding["stale_metrics"] or grounding["unverified_urls"] or grounding["unowned_skill_claims"]:
            repair_note = (
                "Rewrite your previous draft removing ALL issues: "
                f"unowned_skills={grounding['unowned_skill_claims']}, "
                f"stale_metrics={grounding['stale_metrics']}, "
                f"unverified_urls={grounding['unverified_urls']}. "
                "Keep it short, honest, and strictly factual."
            )
            retry_res = complete_llm(
                LLMRequest(
                    prompt=f"{prompt}\n\n---\n\nDRAFT:\n{answer}\n\nFIX:\n{repair_note}",
                    system_prompt=_build_qa_system_prompt(),
                    temperature=0.1,
                    max_tokens=800,
                    timeout=15.0,
                    tier="quality",
                    metadata={"module": "question_answering_repair"},
                )
            )
            repaired = _clean_answer_text(retry_res.text)
            if repaired:
                recheck = verify_text_grounding(repaired, bundle, channel="qa", jd_text=cleaned_jd)
                if recheck["pii_leaks"]:
                    answer = sharing["fallback_text"]
                    grounding = recheck
                elif recheck["unowned_skill_claims"] or recheck["stale_metrics"]:
                    # Avoid wiping out a useful answer with the restricted-PII fallback;
                    # only use fallback when PII leaked.
                    grounding = recheck
                else:
                    answer = repaired
                    grounding = recheck
        for bad_url in grounding["unverified_urls"]:
            answer = answer.replace(bad_url, "").strip()

    # Enforce explicit character/word limits requested by the user question.
    if _exceeds_length_constraints(answer, limits):
        limit_desc = []
        if limits["max_chars"] is not None:
            limit_desc.append(f"{limits['max_chars']} characters or fewer (currently {len(answer)} chars)")
        if limits["max_words"] is not None:
            limit_desc.append(f"{limits['max_words']} words or fewer (currently {len(answer.split())} words)")
        shorten_note = (
            "Shorten your answer so it is strictly "
            + " and ".join(limit_desc)
            + ". Keep the key facts and first-person tone. Output ONLY the shortened answer."
        )
        try:
            short_res = complete_llm(
                LLMRequest(
                    prompt=f"ORIGINAL ANSWER:\n{answer}\n\nTASK:\n{shorten_note}",
                    system_prompt=_build_qa_system_prompt(),
                    temperature=0.1,
                    max_tokens=400,
                    timeout=15.0,
                    tier="quality",
                    metadata={"module": "question_answering_shorten"},
                )
            )
            shortened = _clean_answer_text(short_res.text)
            if shortened:
                short_check = verify_text_grounding(shortened, bundle, channel="qa", jd_text=cleaned_jd)
                if not short_check["pii_leaks"]:
                    answer = shortened
                    grounding = short_check
                    response = short_res
        except Exception as err:
            logger.warning("[QA] Failed LLM shorten retry: %s", err)

        if limits["max_chars"] is not None and len(answer) > limits["max_chars"]:
            answer = _trim_to_max_chars(answer, limits["max_chars"])
        if limits["max_words"] is not None and len(answer.split()) > limits["max_words"]:
            answer = _trim_to_max_words(answer, limits["max_words"])

    return {
        "answer": answer,
        "provider": response.provider,
        "model": response.model,
        "latencyMs": round(response.latency_ms, 1),
        "groundingReport": grounding,
        "profileHash": bundle.profile_hash,
    }

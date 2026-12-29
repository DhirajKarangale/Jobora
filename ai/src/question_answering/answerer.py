"""LLM-backed concise, JD-specific, factual, human-sounding Q&A generator."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from llm.manager import complete_llm
from llm.models import LLMRequest
from question_answering.jd_processor import clean_jd_text, extract_jd_deterministic
from question_answering.profile_context import (
    build_qa_profile_context,
    classify_question_type,
    trim_jd_for_prompt,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You answer job application questions as Dhiraj Karangale in first person ("I", "my").

Write like a normal software engineer typing a quick, honest reply directly into a job application form.

RULES:
1. Keep it short, simple, and direct. Use everyday words and natural contractions ("I've", "I'm", "it's", "that's") where they fit.
2. Do NOT sound like a resume, cover letter, or AI assistant.
   - Never use these words or phrases: "architected", "engineered", "heterogeneous", "production-grade", "enterprise-grade", "enterprise AI solutions", "scalable microservices", "I bring", "leveraged", "utilized", "spearheaded", "synergy", "dynamic environment", "cutting-edge", "robust", "seamlessly", "delve", "testament", "deep expertise", "unique blend", "proven track record", "strong fit because", "hands-on professional experience", "allowing me to", "end-to-end solutions", "smart prompt pipelines", "I am thrilled", "I am excited", "I am passionate", "furthermore", "additionally", "in conclusion", "Hope this helps", "Feel free to", "INR LPA".
   - Use plain verbs: "I built" instead of "I architected/engineered". "different file types" instead of "heterogeneous documents". "live systems" or "internal tools" instead of "production-grade platforms". "I have 2+ years" instead of "I bring 2+ years".
   - For expected CTC, write simply: "16 to 18 LPA".
3. Output ONLY the answer. No intro, no explanation, no extra tips, no follow-up questions.
4. Match the job description when one is provided:
   - Projects: Pick the most relevant project from the candidate profile that matches the JD's core stack and focus (for example, if the JD is about Java/Spring Boot, pick Consent Management, not a Python or JavaScript project). Only describe what that project actually uses.
   - Skills: Highlight the skills from the candidate profile that match the JD. Only mention skills present in the profile. Never claim skills listed under "NOT found in profile". If asked directly about a skill I don't have, say briefly that I haven't used it yet and mention the closest real skill I've used if helpful.
   - Experience and other questions: Pick the most relevant work experience, systems, or details from the profile that fit the JD (for example, Infosys Java/Spring Boot/gRPC/PostgreSQL work for Java roles; Infosys AI platforms for AI roles; React MFE/Dashboard Export and Saral Group for Frontend/Full-Stack roles).
   - If the question explicitly asks about a specific project, skill, or company, answer about that one even if the JD focuses elsewhere.
   - If no job description is provided, answer using only the candidate profile.
5. Stay strictly factual using only the candidate profile (and the job description if given):
   - Never invent companies, projects, skills, dates, numbers, challenges, tools, or implementation details not stated in the profile.
   - Do NOT bundle technologies from separate projects as if they were used in the same system; briefly distinguish which project used what when relevant.
   - Never mention "my profile" or say "not specified in my profile". If a detail isn't available (like current salary or notice period), answer briefly and naturally without making up a number (for example: "I haven't shared my current CTC yet, and I'm expecting 16 to 18 LPA." or "I can share that during the next step.").
6. Length:
   - Factual or yes/no questions: 1 short line or just the direct value.
   - Open-ended questions (experience, projects, skills, why this role, work history): 2 to 3 short, plain sentences in one paragraph. Only use bullets if the user asks for a list.
   - Follow explicit formatting or length instructions from the user (e.g., "make it shorter").
7. No markdown bolding, no headers, no em dashes."""

_LEAD_IN_RE = re.compile(
    r"^(?:here(?:'s| is)\s+(?:a|your|the)\s+(?:short|brief|direct|suggested|draft)?\s*answer[:\-]\s*|answer:\s*)",
    re.IGNORECASE,
)

_QUESTION_TYPE_HINT: Dict[str, str] = {
    "projects": "Pick the single most relevant project from the ranked Projects section matching the JD (or the exact project named in the question). Briefly explain what it does and the relevant tech it actually uses.",
    "skills": "Highlight only verified skills from the profile that match the JD (never claim missing JD skills).",
    "experience": "Focus on the most relevant work experience entries from the ranked Experience section matching the JD.",
    "factual": "Reply with just the direct factual value or 1 short line.",
    "fit": "Tie 1 or 2 relevant real strengths from my experience/projects directly to the JD's core requirements.",
}


def _clean_answer_text(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    text = _LEAD_IN_RE.sub("", text).strip()
    text = re.sub(r"\bINR\s+LPA\b", "LPA", text, flags=re.IGNORECASE)
    text = re.sub(r"\bI\s+bring\s+(\d)", r"I have \1", text)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1].strip()
    return text


def _format_history(history: Optional[List[Dict[str, str]]]) -> str:
    if not history:
        return ""
    recent = history[-6:]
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

    sections: List[str] = [f"CANDIDATE PROFILE:\n{profile_context}"]

    jd_section = _format_jd_section(cleaned_jd, effective_processed, company, role)
    if jd_section:
        sections.append(jd_section)
    else:
        sections.append("JOB DESCRIPTION:\nNone provided. Answer using only the candidate profile above.")

    history_block = _format_history(history)
    if history_block:
        sections.append(f"PREVIOUS Q&A IN THIS SESSION:\n{history_block}")

    q_type = classify_question_type(clean_question)
    hint = _QUESTION_TYPE_HINT.get(q_type, "")
    instruction = "Write only the direct answer:"
    if hint and (cleaned_jd or q_type == "factual"):
        instruction = f"Focus: {hint}\nWrite only the direct answer:"

    sections.append(f"QUESTION:\n{clean_question}\n\n{instruction}")

    prompt = "\n\n---\n\n".join(sections)

    request = LLMRequest(
        prompt=prompt,
        system_prompt=SYSTEM_PROMPT,
        temperature=0.15,
        max_tokens=400,
        timeout=40.0,
        tier="balanced",
        metadata={"module": "question_answering"},
    )

    response = complete_llm(request)
    answer = _clean_answer_text(response.text)
    if not answer:
        raise RuntimeError("LLM returned an empty answer.")

    return {
        "answer": answer,
        "provider": response.provider,
        "model": response.model,
        "latencyMs": round(response.latency_ms, 1),
    }

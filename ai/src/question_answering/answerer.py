"""LLM-backed concise, natural, human-sounding Q&A generator."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

from llm.manager import complete_llm
from llm.models import LLMRequest
from question_answering.profile_context import build_qa_profile_context, trim_jd_for_prompt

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
4. Stay strictly factual using only the candidate profile (and the job description if given):
   - Never invent companies, dates, numbers, challenges, tools, or implementation details not stated in the profile.
   - Do NOT bundle technologies from separate projects as if they were used in the same system; briefly distinguish which project used what when relevant.
   - Never mention "my profile" or say "not specified in my profile". If a detail isn't available (like current salary or notice period), answer briefly and naturally without making up a number (for example: "I haven't shared my current CTC yet, and I'm expecting 16 to 18 LPA." or "I can share that during the next step.").
5. Length:
   - Factual or yes/no questions: 1 short line or just the direct value.
   - Open-ended questions (experience, projects, skills, why this role, work history): 2 to 3 short, plain sentences in one paragraph. Only use bullets if the user asks for a list.
   - Follow explicit formatting or length instructions from the user (e.g., "make it shorter").
6. No markdown bolding, no headers, no em dashes."""

_LEAD_IN_RE = re.compile(
    r"^(?:here(?:'s| is)\s+(?:a|your|the)\s+(?:short|brief|direct|suggested|draft)?\s*answer[:\-]\s*|answer:\s*)",
    re.IGNORECASE,
)


def _clean_answer_text(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    text = _LEAD_IN_RE.sub("", text).strip()
    text = re.sub(r"\bINR\s+LPA\b", "LPA", text, flags=re.IGNORECASE)
    text = re.sub(r"\bI\s+bring\s+(\d)", r"I have \1", text)
    # Strip wrapping quotes only when the entire output is quoted.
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


def generate_answer(
    question: str,
    *,
    jd_text: str = "",
    company: Optional[str] = None,
    role: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Generate a concise, grounded, human-sounding answer for a job application question."""
    clean_question = (question or "").strip()
    if not clean_question:
        raise ValueError("Question cannot be empty.")

    clean_jd = trim_jd_for_prompt(jd_text)
    history_pairs = [
        (str(item.get("question") or ""), str(item.get("answer") or ""))
        for item in (history or [])
    ]
    profile_context = build_qa_profile_context(
        clean_question,
        jd_text=clean_jd,
        recent_history=history_pairs,
    )

    sections: List[str] = [f"CANDIDATE PROFILE:\n{profile_context}"]

    meta_bits: List[str] = []
    if role and role.strip():
        meta_bits.append(f"Role: {role.strip()}")
    if company and company.strip():
        meta_bits.append(f"Company: {company.strip()}")

    if clean_jd:
        header = "JOB DESCRIPTION"
        if meta_bits:
            header += f" ({' | '.join(meta_bits)})"
        sections.append(f"{header}:\n{clean_jd}")
    elif meta_bits:
        sections.append("JOB CONTEXT:\n" + " | ".join(meta_bits))

    history_block = _format_history(history)
    if history_block:
        sections.append(f"PREVIOUS Q&A IN THIS SESSION:\n{history_block}")

    sections.append(f"QUESTION:\n{clean_question}\n\nWrite only the direct answer:")

    prompt = "\n\n---\n\n".join(sections)

    request = LLMRequest(
        prompt=prompt,
        system_prompt=SYSTEM_PROMPT,
        temperature=0.2,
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

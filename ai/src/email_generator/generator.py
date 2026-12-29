"""LLM-backed short, natural, human-like professional email generator with automatic detail extraction."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from email_generator.profile_context import (
    build_email_profile_context,
    get_disallowed_tech_terms,
    trim_jd_for_prompt,
)
from email_generator.resume_suggester import suggest_resume_for_jd
from llm.manager import complete_llm
from llm.models import LLMRequest

logger = logging.getLogger(__name__)

EXACT_SIGNATURE = (
    "Best regards,\n"
    "Dhiraj Karangale\n"
    "+91 7620320595\n"
    "[Portfolio](https://dhirajkarangale.vercel.app/) | "
    "[LinkedIn](https://www.linkedin.com/in/DhirajKarangale/) | "
    "[GitHub](https://github.com/DhirajKarangale)"
)

SYSTEM_PROMPT = """You extract job/outreach details from any raw text the user pastes, and write a short, natural, professional email as Dhiraj Karangale in first person ("I", "my").

Write like a real software engineer sending a clean, polite, direct email to a recruiter or hiring manager.

OUTPUT FORMAT:
Return ONLY a valid JSON object with exactly these keys:
{
  "company": "extracted company name or null",
  "role": "extracted job title/role or null",
  "recruiter_name": "extracted recruiter/recipient/contact person name or null",
  "has_jd": true or false,
  "subject": "...",
  "body": "..."
}
Do not wrap the JSON in markdown fences. Do not add explanations, notes, or extra keys.

RULES FOR EXTRACTION:
1. Extract "company", "role", and "recruiter_name" strictly from the pasted text if clearly present. Use null if not found — NEVER guess or invent them.
2. If the user mentions a person to email (e.g. "reach out to Priya", "Hi John", "Hiring manager: Sneha Patel", "Name: Rahul"), extract just that person's name into "recruiter_name". Never put "Dhiraj Karangale" as "recruiter_name".
3. Set "has_jd" to true ONLY if the pasted text contains actual job description details (responsibilities, requirements, required skills, qualifications, or a substantial role posting). Set it to false for short notes, empty input, or just a company/role/recruiter name.

RULES FOR SUBJECT:
1. Short, clear, and specific (5 to 10 words).
2. Include the role and/or "Dhiraj Karangale" when helpful. No clickbait, no emojis, no exclamation marks.

RULES FOR BODY:
1. Keep it short, engaging, and to the point: 2 to 3 brief paragraphs (about 65 to 100 words before the signature).
2. STRICT JD RELEVANCE:
   - Start from the JD / target role first. Mention ONLY skills, technologies, experience, and achievements that directly match what the JD asks for.
   - Do NOT list everything from the profile. Do NOT mention unrelated technologies or projects (if the JD is for an AI role, never add Java, Spring Boot, etc.; if it's for a Java role, never add LangGraph, MCP, etc.).
   - Include only points that genuinely strengthen the application for this specific role.
3. MAKE IT STAND OUT NATURALLY (no bragging, no fluff):
   - Prioritize concrete, meaningful accomplishments over generic statements (use real impact numbers from the profile like time saved, latency cut, cost reduction, or scale when relevant).
   - If an achievement or certification from "Optional Relevant Achievements" directly strengthens fit for this role, weave in AT MOST 1 naturally in a calm, matter-of-fact way (or skip it if it doesn't add real value).
   - Never sound boastful, promotional, or salesy. Never use words like "elite", "award-winning", "world-class", "rockstar", "top-tier", "impressive", "proud to share", "standout", "proven track record", or exclamation marks.
4. Use simple, everyday English and natural, human-like wording. Prefer contractions ("I'm", "I've", "I'd") where natural.
5. Sound like a real engineer writing a quick email — NOT a resume summary or template.
   - BANNED phrases (never use): "production-grade", "enterprise-grade", "architected", "engineered", "heterogeneous", "leveraged", "utilized", "spearheaded", "synergy", "dynamic environment", "cutting-edge", "robust", "seamlessly", "delve", "testament", "deep expertise", "unique blend", "proven track record", "thrilled", "passionate", "furthermore", "additionally", "in conclusion", "I hope this email finds you well", "I am writing to express my keen interest", "I'm excited about your focus", "I'd welcome the chance to discuss how my experience aligns", "multi-agent orchestration pipelines", "AI-driven document intelligence platforms", "LLM-powered applications", "natural-language-to-SQL analytics engines".
   - Say things plainly: "AI agents" instead of "autonomous agentic systems", "a document extraction tool" instead of "AI-driven document intelligence platforms", "a text-to-SQL tool" instead of "natural-language-to-SQL analytics engines", "AI apps" instead of "LLM-powered applications".
6. Greeting:
   - If a recruiter/recipient name was found, start with "Hi <Recruiter Name>,"
   - Otherwise, if a company name was found, start with "Hi <Company> Team,"
   - Otherwise, start with "Hi Hiring Team,"
7. Structure with blank lines (\\n\\n) between paragraphs:
   - Greeting line
   - 1 short sentence stating which role I'm applying for / reaching out about
   - 1 short paragraph (2–3 concise sentences max) pairing the most relevant work/metrics from the profile with, if genuinely relevant, 1 achievement or certification stated calmly
   - 1 short, natural closing sentence (e.g., "I've attached my resume and would be glad to chat if this looks like a fit.")
8. Selective bold formatting (use **keyword** sparingly):
   - Only bold a keyword, short phrase, or key result (1 to 4 words) if it truly deserves the reader's quick focus — for example, a core matching skill, a concrete impact metric, a relevant credential, or the target role.
   - Use at most 2 to 4 bold phrases across the entire email body. If nothing truly needs emphasis, use less or none.
   - Never bold full sentences, never bold the greeting, never bold filler words, and never bold my name.
9. Stay strictly factual using only the provided candidate profile and pasted text. Never invent numbers, technologies, projects, or claims.
10. Do NOT include any sign-off or signature in the JSON "body" field (no "Best regards,", no phone number, no links). The application appends the exact signature automatically.
11. Avoid generic content, unnecessary explanations, exaggerated claims, and extra paragraphs. No em dashes, no bullet lists."""

_SIGN_OFF_RE = re.compile(
    r"(?:\n+|\A)(?:best regards|warm regards|kind regards|regards|sincerely|best|thanks(?:\s*(?:and|&)\s*regards)?|thank you|cheers|yours truly|yours sincerely)\s*[,!]?\s*(?:\n[\s\S]*)?$",
    re.IGNORECASE,
)

_TRAILING_SIG_BLOCK_RE = re.compile(
    r"\n*dhiraj\s+karangale\s*(?:\n.*)*$",
    re.IGNORECASE,
)

_JD_HINT_RE = re.compile(
    r"\b(?:responsibilities|requirements|qualifications|what you(?:'ll| will) do|who you are|about the role|must have|nice to have|years of experience|job description|apply now|key skills|we are looking for|you will build|tech stack)\b",
    re.IGNORECASE,
)

_SHORT_TRACK_HINT_RE = re.compile(
    r"\b(?:ai engineer|agentic|genai|gen ai|llm|rag|langgraph|langchain|mcp|ml engineer|java developer|java backend|spring boot|mern|full[- ]?stack|react developer|next\.?js|node\.?js|express\.?js|nestjs)\b",
    re.IGNORECASE,
)


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _clean_optional_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    text = str(val).strip()
    if not text or text.lower() in ("null", "none", "n/a", "na", "not provided", "unknown"):
        return None
    return text[:200]


def _parse_llm_output(raw: str) -> Dict[str, Any]:
    cleaned = _strip_json_fences(raw)

    candidates = [cleaned]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        sub = cleaned[start : end + 1]
        if sub != cleaned:
            candidates.append(sub)

    for cand in candidates:
        try:
            data = json.loads(cand)
            if isinstance(data, dict):
                return {
                    "company": _clean_optional_str(data.get("company")),
                    "role": _clean_optional_str(data.get("role")),
                    "recruiter_name": _clean_optional_str(data.get("recruiter_name")),
                    "has_jd": bool(data.get("has_jd")) if "has_jd" in data else None,
                    "subject": str(data.get("subject") or "").strip(),
                    "body": str(data.get("body") or "").strip(),
                }
        except (ValueError, TypeError):
            continue

    # Fallback: parse "Subject: ... \n\n Body: ..."
    subj_match = re.search(r"^\s*subject\s*:\s*(.+)$", cleaned, flags=re.IGNORECASE | re.MULTILINE)
    if subj_match:
        subject = subj_match.group(1).strip().strip('"')
        rest = cleaned[subj_match.end() :].strip()
        rest = re.sub(r"^\s*body\s*:\s*", "", rest, flags=re.IGNORECASE).strip()
        return {
            "company": None,
            "role": None,
            "recruiter_name": None,
            "has_jd": None,
            "subject": subject,
            "body": rest,
        }

    return {
        "company": None,
        "role": None,
        "recruiter_name": None,
        "has_jd": None,
        "subject": "",
        "body": cleaned,
    }


def _clean_subject(subject: str, role: Optional[str] = None, company: Optional[str] = None) -> str:
    text = (subject or "").replace("\r", " ").replace("\n", " ").strip()
    text = re.sub(r"^subject\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s+", " ", text)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1].strip()
    if text:
        return text

    clean_role = (role or "").strip()
    clean_company = (company or "").strip()
    if clean_role and clean_company:
        return f"Application for {clean_role} at {clean_company} - Dhiraj Karangale"
    if clean_role:
        return f"Application for {clean_role} - Dhiraj Karangale"
    if clean_company:
        return f"Software Engineering Opportunities at {clean_company} - Dhiraj Karangale"
    return "Software Engineering Opportunities - Dhiraj Karangale"


def _soften_ai_buzzwords(text: str) -> str:
    replacements = [
        (r"\bproduction-grade\s+", ""),
        (r"\benterprise-grade\s+", ""),
        (r"\bLLM-powered applications\b", "AI apps"),
        (r"\bAI-driven document intelligence platforms\b", "document extraction tools"),
        (r"\bAI-powered document intelligence platforms\b", "document extraction tools"),
        (r"\bnatural-language-to-SQL analytics engines\b", "text-to-SQL tools"),
        (r"\bmulti-agent orchestration pipelines\b", "multi-agent workflows"),
        (r"\bI'm writing to express my keen interest in\b", "I'm reaching out about"),
        (r"\bI am writing to express my keen interest in\b", "I'm reaching out about"),
        (r"\bI'd welcome the chance to discuss how my experience aligns with your team\.?", "I'd be glad to chat if this looks like a fit."),
    ]
    out = text
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out, flags=re.IGNORECASE)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" +([,.])", r"\1", out)
    return out


def _normalize_body_and_append_signature(body: str) -> str:
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    text = re.sub(r"^body\s*:\s*", "", text, flags=re.IGNORECASE).strip()

    prev = None
    while prev != text:
        prev = text
        text = _SIGN_OFF_RE.sub("", text).rstrip()
        if text.lower().endswith("dhiraj karangale") or "[portfolio]" in text.lower()[-300:]:
            text = _TRAILING_SIG_BLOCK_RE.sub("", text).rstrip()

    text = re.sub(
        r"\n+(?:\+91\s*7620320595.*|\[?portfolio\]?\b.*linkedin.*github.*)\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    ).rstrip()

    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = _soften_ai_buzzwords(text).strip()

    if not text:
        raise RuntimeError("LLM returned an empty email body.")

    return f"{text}\n\n{EXACT_SIGNATURE}"


def _detect_jd_heuristic(text: str) -> bool:
    clean = (text or "").strip()
    if len(clean) < 120:
        return False
    return bool(_JD_HINT_RE.search(clean)) or len(clean) >= 350


def _combine_input(
    *,
    raw_input: str = "",
    jd_text: str = "",
    company: Optional[str] = None,
    role: Optional[str] = None,
    recruiter_name: Optional[str] = None,
    extra_details: Optional[str] = None,
) -> str:
    clean_raw = (raw_input or "").strip()
    if clean_raw:
        return clean_raw

    parts: List[str] = []
    if company and company.strip():
        parts.append(f"Company: {company.strip()}")
    if role and role.strip():
        parts.append(f"Role: {role.strip()}")
    if recruiter_name and recruiter_name.strip():
        parts.append(f"Recruiter: {recruiter_name.strip()}")
    if extra_details and extra_details.strip():
        parts.append(extra_details.strip())
    if jd_text and jd_text.strip():
        parts.append(jd_text.strip())
    return "\n\n".join(parts)


def generate_email(
    *,
    raw_input: str = "",
    jd_text: str = "",
    company: Optional[str] = None,
    role: Optional[str] = None,
    recruiter_name: Optional[str] = None,
    extra_details: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract details from a single raw input box, generate a concise email,
    and suggest the most relevant resume when the input contains a JD."""
    combined_input = _combine_input(
        raw_input=raw_input,
        jd_text=jd_text,
        company=company,
        role=role,
        recruiter_name=recruiter_name,
        extra_details=extra_details,
    )
    trimmed_input = trim_jd_for_prompt(combined_input)

    # Pre-detect target track from pasted JD/role note so we filter the profile BEFORE prompting the LLM.
    pre_track: Optional[str] = None
    if combined_input and (_detect_jd_heuristic(combined_input) or _SHORT_TRACK_HINT_RE.search(combined_input)):
        pre_suggestion = suggest_resume_for_jd(combined_input, role=(role or "").strip())
        pre_track = pre_suggestion["track"] if pre_suggestion else None

    profile_context = build_email_profile_context(
        jd_text=trimmed_input,
        role=(role or "").strip(),
        extra_details=(extra_details or "").strip(),
        track=pre_track,
    )

    disallowed_terms = get_disallowed_tech_terms(trimmed_input, track=pre_track) if trimmed_input else []

    sections: List[str] = [f"RELEVANT CANDIDATE PROFILE (pre-filtered for this role):\n{profile_context}"]

    if pre_track:
        sections.append(f"TARGET ROLE TRACK: {pre_track}")

    if disallowed_terms:
        sections.append(
            "DO NOT MENTION (not requested in the JD — leave these out completely):\n- "
            + "\n- ".join(disallowed_terms)
        )

    if trimmed_input:
        sections.append(f"RAW INPUT (extract company, role, recruiter name, and JD details from this):\n{trimmed_input}")
    else:
        sections.append(
            "RAW INPUT:\n(Empty) No company, role, recruiter name, or JD provided. Write a short, polite general outreach email about relevant software engineering / AI opportunities."
        )

    sections.append(
        'Extract available details and write a short, natural, human-like email focused strictly on the target job as JSON with keys "company", "role", "recruiter_name", "has_jd", "subject", and "body" (no sign-off in body).'
    )

    prompt = "\n\n---\n\n".join(sections)

    request = LLMRequest(
        prompt=prompt,
        system_prompt=SYSTEM_PROMPT,
        temperature=0.3,
        max_tokens=550,
        timeout=45.0,
        tier="balanced",
        metadata={"module": "email_generator"},
    )

    response = complete_llm(request)
    parsed = _parse_llm_output(response.text)

    extracted_company = parsed["company"] or _clean_optional_str(company)
    extracted_role = parsed["role"] or _clean_optional_str(role)
    extracted_recruiter = parsed["recruiter_name"] or _clean_optional_str(recruiter_name)

    # Guard against accidentally extracting the candidate's own name as recruiter.
    if extracted_recruiter and "dhiraj" in extracted_recruiter.lower():
        extracted_recruiter = None

    has_jd = False
    if combined_input:
        if parsed["has_jd"] is not None:
            has_jd = bool(parsed["has_jd"]) or _detect_jd_heuristic(combined_input)
        else:
            has_jd = _detect_jd_heuristic(combined_input)

    suggested_resume = (
        suggest_resume_for_jd(combined_input, role=extracted_role or "")
        if has_jd
        else None
    )

    subject = _clean_subject(parsed["subject"], role=extracted_role, company=extracted_company)
    body = _normalize_body_and_append_signature(parsed["body"])

    return {
        "company": extracted_company,
        "role": extracted_role,
        "recruiterName": extracted_recruiter,
        "hasJd": has_jd,
        "subject": subject,
        "body": body,
        "suggestedResume": suggested_resume,
        "provider": response.provider,
        "model": response.model,
        "latencyMs": round(response.latency_ms, 1),
    }

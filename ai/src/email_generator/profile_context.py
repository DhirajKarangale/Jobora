"""Focused candidate profile context builder for the Email Generator module."""

from __future__ import annotations

import re
from typing import List, Tuple

from utils.profile_parser import load_candidate_profile_text

_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "you", "your", "have", "has", "are", "was", "were",
    "this", "that", "from", "about", "what", "why", "how", "when", "where", "which",
    "who", "can", "could", "would", "should", "will", "did", "does", "not", "but",
    "into", "over", "under", "more", "most", "some", "any", "all", "our", "their",
    "they", "them", "been", "being", "also", "just", "like", "very", "much", "many",
    "role", "job", "company", "team", "experience", "experienced", "years", "year",
    "using", "used", "use", "build", "built", "develop", "developed", "please", "email",
    "skills", "skill", "strong", "good", "best", "well", "looking", "seeking", "work",
    "working", "worked", "responsibilities", "requirements", "preferred", "required",
})

MAX_PROFILE_CHARS = 10000
MAX_JD_CHARS = 5500


def _tokenize(text: str) -> set[str]:
    if not text:
        return set()
    raw = re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())
    tokens: set[str] = set()
    for tok in raw:
        cleaned = tok.strip(".-")
        if len(cleaned) >= 2 and cleaned not in _STOP_WORDS:
            tokens.add(cleaned)
    return tokens


def _split_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_key = "_preamble"
    buf: List[str] = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            if buf:
                sections[current_key] = "\n".join(buf).strip()
            current_key = stripped[3:].strip().lower()
            buf = []
        else:
            buf.append(line)
    if buf:
        sections[current_key] = "\n".join(buf).strip()
    return sections


def _split_subsections(section_text: str, marker: str = "### ") -> List[Tuple[str, str]]:
    items: List[Tuple[str, str]] = []
    cur_title = ""
    buf: List[str] = []
    for line in section_text.splitlines():
        if line.strip().startswith(marker):
            if cur_title:
                items.append((cur_title, "\n".join(buf).strip()))
            cur_title = line.strip()[len(marker):].strip()
            buf = []
        else:
            buf.append(line)
    if cur_title:
        items.append((cur_title, "\n".join(buf).strip()))
    return items


def _compact_block(text: str, max_chars: int) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars].rsplit("\n", 1)[0].strip()


def _score_block(title: str, body: str, query_tokens: set[str]) -> float:
    if not query_tokens:
        return 0.0
    title_low = title.lower()
    body_low = body.lower()
    score = 0.0
    for tok in query_tokens:
        if tok in title_low:
            score += 6.0
        elif tok in body_low:
            score += 1.5
    return score


def _select_top_items(
    items: List[Tuple[str, str]],
    query_tokens: set[str],
    max_items: int,
    max_item_chars: int,
) -> List[str]:
    if not items:
        return []
    scored = [
        (idx, _score_block(title, body, query_tokens), title, body)
        for idx, (title, body) in enumerate(items)
    ]
    chosen: List[int] = []
    for idx, score, _title, _body in sorted(scored, key=lambda x: (-x[1], x[0])):
        if len(chosen) >= max_items:
            break
        if score > 0 or len(chosen) < min(max_items, 2):
            chosen.append(idx)
    return [
        f"### {scored[idx][2]}\n{_compact_block(scored[idx][3], max_item_chars)}"
        for idx in sorted(chosen)
    ]


def trim_jd_for_prompt(jd_text: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= MAX_JD_CHARS:
        return cleaned
    return cleaned[:MAX_JD_CHARS].rsplit("\n", 1)[0].strip()


def build_email_profile_context(
    *,
    jd_text: str = "",
    role: str = "",
    extra_details: str = "",
) -> str:
    """Build a concise, factual candidate profile snippet tailored to the job context."""
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return "Candidate: Dhiraj Karangale (profile file unavailable)."

    sections = _split_sections(profile_md)
    query_tokens = _tokenize(f"{role} {jd_text} {extra_details}")

    parts: List[str] = ["# Candidate Profile: Dhiraj Karangale"]

    if "professional summary" in sections:
        summary_text = _compact_block(sections["professional summary"], 900)
        for bad, good in (
            ("production-grade ", ""),
            ("enterprise-grade ", ""),
            ("architecting, building, and deploying", "building"),
            ("leading the design and delivery of", "working on"),
            ("multi-agent LLM orchestration pipelines", "multi-agent workflows"),
            ("AI-powered document intelligence platforms", "document extraction tools"),
            ("natural-language-to-SQL analytics engines", "text-to-SQL tools"),
        ):
            summary_text = summary_text.replace(bad, good)
        parts.append("## Summary\n" + summary_text)

    if "education" in sections:
        parts.append("## Education\n" + _compact_block(sections["education"], 300))

    if "core technical skills" in sections:
        skill_subs = _split_subsections(sections["core technical skills"], "### ")
        if skill_subs:
            picked = _select_top_items(skill_subs, query_tokens, max_items=4, max_item_chars=600)
            if picked:
                parts.append("## Relevant Skills\n" + "\n\n".join(picked))

    if "professional experience" in sections:
        exp_subs = _split_subsections(sections["professional experience"], "### ")
        exp_blocks: List[str] = []
        for title, body in exp_subs:
            if "infosys" in title.lower():
                sub_parts = _split_subsections(body, "#### ")
                intro_lines = []
                for ln in body.splitlines():
                    if ln.strip().startswith("#### "):
                        break
                    intro_lines.append(ln)
                intro = "\n".join(intro_lines).strip()
                selected_sys = _select_top_items(sub_parts, query_tokens, max_items=2, max_item_chars=800)
                exp_blocks.append(f"### {title}\n{intro}\n\n" + "\n\n".join(selected_sys))
            else:
                exp_blocks.append(f"### {title}\n" + _compact_block(body, 450))
        if exp_blocks:
            parts.append("## Experience\n" + "\n\n".join(exp_blocks))

    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        picked_projs = _select_top_items(proj_subs, query_tokens, max_items=2, max_item_chars=600)
        if picked_projs:
            parts.append("## Relevant Projects\n" + "\n\n".join(picked_projs))

    combined = "\n\n".join(parts)
    if len(combined) > MAX_PROFILE_CHARS:
        return combined[:MAX_PROFILE_CHARS].rsplit("\n", 1)[0].strip()
    return combined

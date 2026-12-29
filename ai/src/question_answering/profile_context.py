"""Smart, token-safe candidate profile context builder for Question Answering."""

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
    "tell", "describe", "explain", "share", "give", "make", "work", "worked", "working",
    "role", "job", "company", "team", "experience", "experienced", "years", "year",
    "using", "used", "use", "build", "built", "develop", "developed", "please", "short",
    "brief", "answer", "question", "skills", "skill", "strong", "good", "best", "well",
})

MAX_PROFILE_CHARS = 13000
MAX_JD_CHARS = 5500


def _tokenize(text: str) -> set[str]:
    if not text:
        return set()
    raw = re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())
    tokens: set[str] = set()
    for tok in raw:
        cleaned = tok.strip(".-")
        if len(cleaned) < 2 or cleaned in _STOP_WORDS:
            continue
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
            if cur_title or buf:
                content = "\n".join(buf).strip()
                if cur_title:
                    items.append((cur_title, content))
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


def _score_block(title: str, body: str, query_tokens: set[str], question_tokens: set[str]) -> float:
    if not query_tokens and not question_tokens:
        return 0.0
    title_low = title.lower()
    body_low = body.lower()
    score = 0.0

    for tok in question_tokens:
        if tok in title_low:
            score += 8.0
        elif tok in body_low:
            score += 2.5

    for tok in query_tokens - question_tokens:
        if tok in title_low:
            score += 3.0
        elif tok in body_low:
            score += 1.0

    return score


def _select_ranked_items(
    items: List[Tuple[str, str]],
    question_tokens: set[str],
    query_tokens: set[str],
    max_items: int,
    always_include_first: int = 0,
    max_item_chars: int = 1200,
) -> List[str]:
    if not items:
        return []

    scored = []
    for idx, (title, body) in enumerate(items):
        score = _score_block(title, body, query_tokens, question_tokens)
        scored.append((idx, score, title, body))

    chosen_indices: List[int] = []
    for idx in range(min(always_include_first, len(items))):
        chosen_indices.append(idx)

    for idx, score, _title, _body in sorted(scored, key=lambda x: (-x[1], x[0])):
        if len(chosen_indices) >= max_items:
            break
        if idx not in chosen_indices:
            if score > 0 or len(chosen_indices) < min(max_items, 3):
                chosen_indices.append(idx)

    out: List[str] = []
    for idx in sorted(chosen_indices):
        _idx, _score, title, body = scored[idx]
        compact = _compact_block(body, max_item_chars)
        out.append(f"### {title}\n{compact}")
    return out


def build_qa_profile_context(
    question: str,
    jd_text: str = "",
    recent_history: List[Tuple[str, str]] | None = None,
) -> str:
    """Build a focused, factual candidate profile snippet tailored to the question + optional JD."""
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return "Candidate profile file is empty or unavailable."

    sections = _split_sections(profile_md)
    q_tokens = _tokenize(question)
    history_text = " ".join(q for q, _a in (recent_history or [])[-3:])
    query_tokens = q_tokens | _tokenize(jd_text) | _tokenize(history_text)

    parts: List[str] = ["# Candidate Profile: Dhiraj Karangale"]

    # Always keep concise core facts (contact, summary, education, preferences, achievements)
    if "contact information" in sections:
        parts.append("## Contact\n" + _compact_block(sections["contact information"], 550))

    if "professional summary" in sections:
        parts.append("## Summary\n" + _compact_block(sections["professional summary"], 1100))

    if "education" in sections:
        parts.append("## Education\n" + _compact_block(sections["education"], 350))

    if "employment preferences" in sections:
        prefs = _compact_block(sections["employment preferences"], 400)
        prefs = prefs.replace("₹16,00,000 – ₹18,00,000 INR LPA (16 – 18 LPA)", "16 to 18 LPA")
        prefs = prefs.replace("INR LPA", "LPA")
        parts.append("## Preferences\n" + prefs)

    if "achievements & recognition" in sections:
        parts.append("## Achievements\n" + _compact_block(sections["achievements & recognition"], 1100))

    # Skills: keep all core category lines compactly, prioritizing matching categories
    if "core technical skills" in sections:
        skill_subs = _split_subsections(sections["core technical skills"], "### ")
        if skill_subs:
            selected_skills = _select_ranked_items(
                skill_subs,
                q_tokens,
                query_tokens,
                max_items=6,
                always_include_first=0,
                max_item_chars=750,
            )
            # Clean out overly dense sub-details if needed by capping
            parts.append("## Relevant Skills\n" + "\n\n".join(selected_skills))

    # Professional experience: keep Infosys header + most relevant systems, plus Saral Group
    if "professional experience" in sections:
        exp_subs = _split_subsections(sections["professional experience"], "### ")
        exp_blocks: List[str] = []
        for title, body in exp_subs:
            if "infosys" in title.lower():
                # Split Infosys #### subsystems
                sub_parts = _split_subsections(body, "#### ")
                intro_lines = []
                for ln in body.splitlines():
                    if ln.strip().startswith("#### "):
                        break
                    intro_lines.append(ln)
                intro = "\n".join(intro_lines).strip()
                selected_sys = _select_ranked_items(
                    sub_parts,
                    q_tokens,
                    query_tokens,
                    max_items=3,
                    always_include_first=0,
                    max_item_chars=1100,
                )
                exp_blocks.append(f"### {title}\n{intro}\n\n" + "\n\n".join(selected_sys))
            else:
                exp_blocks.append(f"### {title}\n" + _compact_block(body, 650))
        if exp_blocks:
            parts.append("## Experience\n" + "\n\n".join(exp_blocks))

    # Projects: select top 4 matching projects (or first 3 flagship projects if generic)
    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        selected_projs = _select_ranked_items(
            proj_subs,
            q_tokens,
            query_tokens,
            max_items=4,
            always_include_first=0,
            max_item_chars=900,
        )
        if selected_projs:
            parts.append("## Projects\n" + "\n\n".join(selected_projs))

    combined = "\n\n".join(parts)
    if len(combined) > MAX_PROFILE_CHARS:
        return combined[:MAX_PROFILE_CHARS].rsplit("\n", 1)[0].strip()
    return combined


def trim_jd_for_prompt(jd_text: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= MAX_JD_CHARS:
        return cleaned
    return cleaned[:MAX_JD_CHARS].rsplit("\n", 1)[0].strip()

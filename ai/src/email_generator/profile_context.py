"""JD-scoped, track-filtered candidate profile context builder for the Email Generator."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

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
    "engineer", "developer", "software", "full", "time", "senior", "junior", "plus",
    "ability", "knowledge", "hands", "understanding", "tools", "systems", "applications",
})

MAX_PROFILE_CHARS = 5500
MAX_JD_CHARS = 5500

# Track-level technology families used to prevent unrelated stacks from leaking into emails.
_TECH_FAMILIES: dict[str, Tuple[str, ...]] = {
    "AI": (
        "langgraph", "langchain", "rag", "mcp", "llm", "llms", "genai", "gen ai",
        "agentic", "multi-agent", "ai agent", "ai agents", "autonomous agent",
        "nl2sql", "text-to-sql", "ocr", "vlm", "qdrant", "faiss", "pgvector",
        "pinecone", "pytorch", "hugging face", "faster-whisper", "voice ai",
        "snowflake cortex", "vertex ai", "bedrock", "langsmith", "langfuse",
        "ragas", "deepeval", "prompt engineering", "evals", "embeddings",
    ),
    "JAVA": (
        "java", "spring boot", "spring security", "spring data", "spring mvc",
        "hibernate", "jpa", "junit", "mockito", "hikaricp", "j2ee", "maven", "gradle",
    ),
    "MERN": (
        "mern", "express", "express.js", "nestjs", "nest.js", "next.js", "nextjs",
        "graphql", "mongodb", "module federation", "micro-frontend", "zustand",
        "tailwind", "jest", "react testing library", "stripe",
    ),
    "FRONTEND": (
        "react", "react.js", "reactjs", "next.js", "nextjs", "frontend", "front-end",
        "ui", "css", "html", "redux", "zustand", "tailwind", "vite", "webpack",
    ),
    "PYTHON_BACKEND": ("python", "fastapi", "django", "flask"),
    "NODE_BACKEND": ("node.js", "nodejs", "express", "express.js", "nestjs", "nest.js"),
}

# Human-readable technology names to warn the LLM NOT to mention when absent from the JD.
_UNRELATED_LABELS: dict[str, str] = {
    "JAVA": "Java, Spring Boot, Spring Security, JPA, Hibernate, JUnit",
    "MERN": "MERN, Express.js, NestJS, Next.js, MongoDB, GraphQL",
    "AI": "LangGraph, LangChain, RAG, MCP, LLMs, AI agents",
    "FRONTEND": "React, Next.js, Tailwind CSS, Micro-Frontends",
    "PYTHON_BACKEND": "Python, FastAPI",
    "NODE_BACKEND": "Node.js, Express.js, NestJS",
}

# Preferred Infosys subsystems per track (matched against lowercased #### heading)
_TRACK_SUBSYSTEM_KEYWORDS: dict[str, Tuple[str, ...]] = {
    "AI": ("transcript-to-pdd", "universal document extraction", "db wiki"),
    "MERN": ("enterprise dashboard export", "transcript-to-pdd"),
    "Java": ("additional enterprise contributions",),
}

# Preferred projects per track (matched against lowercased ### heading)
_TRACK_PROJECT_KEYWORDS: dict[str, Tuple[str, ...]] = {
    "AI": ("mira", "customer 360", "satyamark", "pipelinex"),
    "MERN": ("fuse", "jobora", "pdf & ppt export", "puzzlechallenge", "balilore"),
    "Java": ("consent management",),
}

# Buzzword replacements so the LLM does not mirror resume jargon verbatim.
_PLAIN_ENGLISH_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("production-grade ", ""),
    ("enterprise-grade ", ""),
    ("cutting-edge ", ""),
    ("elite ", ""),
    ("end-to-end ", ""),
    ("Architected and developed", "Built"),
    ("Architected", "Built"),
    ("Engineered", "Built"),
    ("Leveraged", "Used"),
    ("Utilized", "Used"),
    ("Spearheaded", "Led"),
    ("multi-agent LLM orchestration pipelines", "multi-agent workflows"),
    ("AI-powered document intelligence platforms", "document extraction tools"),
    ("natural-language-to-SQL analytics engines", "text-to-SQL tools"),
    ("publication-ready Process Design Documents (PDDs)", "structured design docs (PDDs)"),
    ("LLM-powered applications", "AI apps"),
)

# Keywords to select only genuinely relevant achievement bullets from the profile per track.
_TRACK_ACHIEVEMENT_KWS: dict[str, Tuple[str, ...]] = {
    "AI": (
        "claude certified",
        "google buildathon winner",
        "push to prod 2026",
        "openai hackathon",
    ),
    "MERN": (
        "pdf & ppt export",
        "satyamark",
        "leetcode knight",
        "hackwithinfy",
    ),
    "Java": (
        "leetcode knight",
        "hackwithinfy",
    ),
}


def _contains_kw(text_low: str, kw: str) -> bool:
    pattern = r"(?<![a-z0-9+#.])" + re.escape(kw.lower()) + r"(?![a-z0-9+#]|\.[a-z0-9])"
    return bool(re.search(pattern, text_low))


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


def _plain_text(text: str) -> str:
    out = text
    for bad, good in _PLAIN_ENGLISH_REPLACEMENTS:
        out = out.replace(bad, good)
    return out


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


def _family_present(text_low: str, family: str) -> bool:
    return any(_contains_kw(text_low, kw) for kw in _TECH_FAMILIES.get(family, ()))


def _detect_excluded_families(jd_low: str, track: Optional[str]) -> set[str]:
    """Identify technology families that are NOT mentioned in the JD and should be excluded."""
    if not jd_low.strip():
        return set()

    has_ai = _family_present(jd_low, "AI")
    has_java = _family_present(jd_low, "JAVA")
    has_mern = _family_present(jd_low, "MERN")
    has_frontend = _family_present(jd_low, "FRONTEND")
    has_py = _family_present(jd_low, "PYTHON_BACKEND")
    has_node = _family_present(jd_low, "NODE_BACKEND")

    excluded: set[str] = set()
    if track == "AI":
        if not has_java:
            excluded.add("JAVA")
        if not has_mern and not has_node:
            excluded.add("MERN")
            excluded.add("NODE_BACKEND")
        if not has_frontend:
            excluded.add("FRONTEND")
    elif track == "Java":
        if not has_ai:
            excluded.add("AI")
        if not has_mern and not has_node:
            excluded.add("MERN")
            excluded.add("NODE_BACKEND")
        if not has_py:
            excluded.add("PYTHON_BACKEND")
        if not has_frontend:
            excluded.add("FRONTEND")
    elif track == "MERN":
        if not has_java:
            excluded.add("JAVA")
        if not has_ai:
            excluded.add("AI")
        if not has_py:
            excluded.add("PYTHON_BACKEND")
    else:
        # Unknown track but JD text exists: still exclude clearly absent major families.
        if has_ai and not has_java:
            excluded.add("JAVA")
        if has_java and not has_ai:
            excluded.add("AI")
        if has_java and not has_node and not has_mern:
            excluded.add("MERN")
            excluded.add("NODE_BACKEND")

    return excluded


def get_disallowed_tech_terms(jd_text: str, track: Optional[str] = None) -> List[str]:
    """Return human-readable lists of unrelated technologies absent from the JD."""
    jd_low = (jd_text or "").lower()
    excluded = _detect_excluded_families(jd_low, track)
    labels: List[str] = []
    seen: set[str] = set()
    for fam in ("JAVA", "AI", "MERN", "NODE_BACKEND", "PYTHON_BACKEND", "FRONTEND"):
        if fam in excluded:
            lbl = _UNRELATED_LABELS.get(fam, "")
            if lbl and lbl not in seen:
                seen.add(lbl)
                labels.append(lbl)
    return labels


def _filter_lines_by_excluded(text: str, excluded: set[str]) -> str:
    """Drop bullet/sentence lines focused primarily on excluded unrelated technologies."""
    if not excluded or not text:
        return text

    excluded_kws: List[str] = []
    for fam in excluded:
        excluded_kws.extend(_TECH_FAMILIES.get(fam, ()))

    kept: List[str] = []
    for line in text.splitlines():
        line_low = line.lower()
        # Keep empty/header lines; check content bullets for cross-track leakage.
        if line.strip().startswith(("-", "*")) and any(_contains_kw(line_low, kw) for kw in excluded_kws):
            continue
        # For prose lines mentioning Java/Spring Boot etc. when excluded, drop those clauses if possible.
        if line.strip() and not line.strip().startswith("#"):
            # Skip full prose lines that are dominated by excluded tech.
            hits = sum(1 for kw in excluded_kws if _contains_kw(line_low, kw))
            if hits >= 2:
                continue
        kept.append(line)

    cleaned = "\n".join(kept)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _score_block(title: str, body: str, query_tokens: set[str], preferred_title_kws: Tuple[str, ...] = ()) -> float:
    title_low = title.lower()
    body_low = body.lower()
    score = 0.0

    for tok in query_tokens:
        if _contains_kw(title_low, tok):
            score += 6.0
        elif _contains_kw(body_low, tok):
            score += 1.5

    if preferred_title_kws and any(kw in title_low for kw in preferred_title_kws):
        score += 4.0

    return score


def _select_relevant_items(
    items: List[Tuple[str, str]],
    query_tokens: set[str],
    max_items: int,
    max_item_chars: int,
    preferred_title_kws: Tuple[str, ...] = (),
    excluded_families: Optional[set[str]] = None,
) -> List[str]:
    if not items:
        return []

    excluded = excluded_families or set()
    scored: List[Tuple[int, float, str, str]] = []
    for idx, (title, body) in enumerate(items):
        filtered_body = _filter_lines_by_excluded(_plain_text(body), excluded)
        if not filtered_body.strip():
            continue
        # Skip blocks whose title is explicitly from an excluded track (e.g., Consent Management on AI track).
        title_low = title.lower()
        if "JAVA" in excluded and any(k in title_low for k in ("consent management", "dpdp", "java", "spring")):
            continue
        if "AI" in excluded and any(k in title_low for k in ("mira", "customer 360", "transcript-to-pdd", "db wiki", "document extraction")):
            continue
        if "MERN" in excluded and any(k in title_low for k in ("fuse", "pocketmoney", "balilore", "puzzlechallenge")):
            continue
        if "FRONTEND" in excluded and any(k in title_low for k in ("dashboard export", "pdf & ppt export")):
            continue

        score = _score_block(title, filtered_body, query_tokens, preferred_title_kws)
        scored.append((idx, score, title, filtered_body))

    if not scored:
        return []

    # Strictly prefer blocks with positive JD match score.
    ranked = sorted(scored, key=lambda x: (-x[1], x[0]))
    chosen = [item for item in ranked if item[1] > 0][:max_items]
    if not chosen:
        chosen = ranked[:1]

    return [
        f"### {title}\n{_compact_block(body, max_item_chars)}"
        for _idx, _score, title, body in sorted(chosen, key=lambda x: x[0])
    ]


def trim_jd_for_prompt(jd_text: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= MAX_JD_CHARS:
        return cleaned
    return cleaned[:MAX_JD_CHARS].rsplit("\n", 1)[0].strip()


def _select_matching_skill_lines(
    skills_section: str,
    jd_low: str,
    query_tokens: set[str],
    excluded: set[str],
) -> str:
    """Return ONLY individual skill lines relevant to the JD and active track."""
    skill_subs = _split_subsections(skills_section, "### ")
    if not skill_subs:
        return ""

    kept_lines: List[str] = []
    for title, body in skill_subs:
        title_low = title.lower()
        if "FRONTEND" in excluded and "frontend" in title_low:
            continue
        if "AI" in excluded and ("ai / ml" in title_low or "agentic" in title_low):
            continue

        filtered_body = _filter_lines_by_excluded(body, excluded)
        scored_lines: List[Tuple[int, str]] = []
        for raw_ln in filtered_body.splitlines():
            ln = raw_ln.strip()
            if not ln.startswith(("-", "*")):
                continue
            ln_low = ln.lower()
            hits = sum(1 for tok in query_tokens if _contains_kw(ln_low, tok))
            if hits > 0 or not jd_low:
                scored_lines.append((hits, ln))

        if scored_lines:
            scored_lines.sort(key=lambda x: -x[0])
            top_lines = [ln for _h, ln in scored_lines[:3]]
            kept_lines.append(f"### {title}\n" + "\n".join(top_lines))

    return "\n\n".join(kept_lines[:3])


def _select_relevant_achievements(
    achievements_section: str,
    query_tokens: set[str],
    track: Optional[str],
    excluded: set[str],
) -> str:
    """Pick up to 2 genuinely relevant, standout achievements from the profile."""
    if not achievements_section.strip():
        return ""

    preferred = _TRACK_ACHIEVEMENT_KWS.get(track or "", ())
    candidates: List[Tuple[float, int, str]] = []
    idx = 0

    for raw_ln in achievements_section.splitlines():
        ln = raw_ln.strip()
        if not ln.startswith(("-", "*")):
            continue
        cleaned = _plain_text(ln.replace("**", "").lstrip("-* ").strip())
        ln_low = cleaned.lower()

        # Skip unrelated achievement categories.
        if "AI" in excluded and any(k in ln_low for k in ("claude", "openai", "genai", "anthropic", "agentic", "llm", "buildathon")):
            continue
        if "FRONTEND" in excluded and "react" in ln_low and "pdf & ppt" in ln_low:
            continue
        if track == "AI" and any(k in ln_low for k in ("android applications", "play store", "open-source contributor")):
            continue
        if track in ("MERN", "Java") and any(k in ln_low for k in ("android applications", "play store", "participant", "open-source contributor")):
            continue
        if "participant" in ln_low or "open-source contributor" in ln_low:
            continue

        score = 0.0
        for kw in preferred:
            if kw in ln_low:
                score += 5.0
        for tok in query_tokens:
            if _contains_kw(ln_low, tok):
                score += 1.5

        if score > 0:
            candidates.append((score, idx, f"- {_compact_block(cleaned, 220)}"))
        idx += 1

    if not candidates:
        return ""

    candidates.sort(key=lambda x: (-x[0], x[1]))
    top: List[str] = []
    seen_cert = False
    for _s, _i, line in candidates:
        low = line.lower()
        if "claude certified" in low:
            if seen_cert:
                continue
            seen_cert = True
        top.append(line)
        if len(top) >= 2:
            break
    return "\n".join(top)


def build_email_profile_context(
    *,
    jd_text: str = "",
    role: str = "",
    extra_details: str = "",
    track: Optional[str] = None,
) -> str:
    """Build a strictly JD-relevant candidate profile snippet (no unrelated stacks)."""
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return "Candidate: Dhiraj Karangale (profile file unavailable)."

    sections = _split_sections(profile_md)
    combined_query = f"{role} {jd_text} {extra_details}".strip()
    jd_low = combined_query.lower()
    query_tokens = _tokenize(combined_query)
    excluded = _detect_excluded_families(jd_low, track)

    # Always use a crisp, track-neutral 2-line base fact (never dump the all-tracks summary paragraph!).
    parts: List[str] = [
        "# Candidate: Dhiraj Karangale",
        "Current Role: Specialist Programmer (Software Development Engineer) at Infosys (Aug 2024 – Present, 2+ years full-time).",
    ]

    if "core technical skills" in sections:
        skills_block = _select_matching_skill_lines(
            sections["core technical skills"],
            jd_low,
            query_tokens,
            excluded,
        )
        if skills_block:
            parts.append("## Relevant Skills (ONLY matching the JD)\n" + skills_block)

    if "professional experience" in sections:
        exp_subs = _split_subsections(sections["professional experience"], "### ")
        preferred_sys = _TRACK_SUBSYSTEM_KEYWORDS.get(track or "", ())
        exp_blocks: List[str] = []
        for title, body in exp_subs:
            if "infosys" in title.lower():
                sub_parts = _split_subsections(body, "#### ")
                selected_sys = _select_relevant_items(
                    sub_parts,
                    query_tokens,
                    max_items=2,
                    max_item_chars=550,
                    preferred_title_kws=preferred_sys,
                    excluded_families=excluded,
                )
                if selected_sys:
                    exp_blocks.append(f"### {title}\n" + "\n\n".join(selected_sys))
            elif track != "AI" or _family_present(jd_low, "FRONTEND") or _family_present(jd_low, "MERN"):
                # Include Saral Group internship only when relevant (not for pure AI roles).
                filtered_saral = _filter_lines_by_excluded(_plain_text(body), excluded)
                if query_tokens and _score_block(title, filtered_saral, query_tokens) > 2:
                    exp_blocks.append(f"### {title}\n" + _compact_block(filtered_saral, 350))
        if exp_blocks:
            parts.append("## Relevant Experience\n" + "\n\n".join(exp_blocks))

    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        preferred_projs = _TRACK_PROJECT_KEYWORDS.get(track or "", ())
        picked_projs = _select_relevant_items(
            proj_subs,
            query_tokens,
            max_items=1,
            max_item_chars=450,
            preferred_title_kws=preferred_projs,
            excluded_families=excluded,
        )
        if picked_projs:
            parts.append("## Relevant Project (optional — mention only if it strengthens fit)\n" + "\n\n".join(picked_projs))

    if "achievements & recognition" in sections:
        ach_block = _select_relevant_achievements(
            sections["achievements & recognition"],
            query_tokens,
            track,
            excluded,
        )
        if ach_block:
            parts.append(
                "## Optional Relevant Achievements (pick at most 1 if it genuinely strengthens this role — state calmly, never brag)\n"
                + ach_block
            )

    combined = "\n\n".join(parts)
    if len(combined) > MAX_PROFILE_CHARS:
        return combined[:MAX_PROFILE_CHARS].rsplit("\n", 1)[0].strip()
    return combined

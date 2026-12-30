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

from profile_store import load_profile_bundle as _load_profile_bundle

_CFG_CACHE: dict = {"hash": None}


def _cfg() -> dict:
    b = _load_profile_bundle()
    if _CFG_CACHE.get("hash") != b.profile_hash:
        _CFG_CACHE.clear()
        _CFG_CACHE["hash"] = b.profile_hash
        _CFG_CACHE["max_profile_chars"] = b.communication_rules.email.max_profile_chars
        _CFG_CACHE["max_jd_chars"] = b.communication_rules.email.max_jd_chars
        _CFG_CACHE["tech_families"] = {k: tuple(v.keywords) for k, v in b.skills.tech_families.items()}
        _CFG_CACHE["unrelated_labels"] = {k: v.unrelated_label for k, v in b.skills.tech_families.items()}
        _CFG_CACHE["track_subsystems"] = {tid: tuple(spec.preferred_subsystems) for tid, spec in b.tracks.tracks.items()}
        _CFG_CACHE["track_projects"] = {tid: tuple(spec.preferred_projects) for tid, spec in b.tracks.tracks.items()}
        _CFG_CACHE["plain_replacements"] = tuple(
            (item.from_text, item.to) for item in b.communication_rules.plain_english_replacements
        )
        _CFG_CACHE["track_achievements"] = {tid: tuple(spec.preferred_achievements) for tid, spec in b.tracks.tracks.items()}
    return _CFG_CACHE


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
    for bad, good in _cfg()["plain_replacements"]:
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
    return any(_contains_kw(text_low, kw) for kw in _cfg()["tech_families"].get(family, ()))


def _detect_excluded_families(jd_low: str, track: Optional[str]) -> set[str]:
    """Identify technology families NOT mentioned in the JD and unrelated to the selected track."""
    if not jd_low.strip():
        return set()

    tech_families = _cfg()["tech_families"]
    present = {fam for fam in tech_families if _family_present(jd_low, fam)}
    if not present and not track:
        return set()

    # Determine which tech families belong to the selected track dynamically from tracks.json
    track_related: set[str] = set()
    if track:
        spec = _load_profile_bundle().tracks.tracks.get(track)
        if spec is not None:
            sig = spec.signals or {}
            track_blob = " ".join(
                str(x).lower()
                for x in [
                    spec.id,
                    spec.display_name,
                    *(spec.tech_family_keywords or []),
                    *(sig.get("core_keywords") or []),
                    *(sig.get("deep_keywords") or []),
                ]
            )
            for fam, kws in tech_families.items():
                if fam.lower() == track.lower() or any(_contains_kw(track_blob, kw) for kw in kws):
                    track_related.add(fam)

    excluded: set[str] = set()
    for fam in tech_families:
        if fam in present:
            continue
        if track and fam in track_related:
            continue
        # Exclude any configured tech family absent from both the JD and the active track
        if track:
            # Keep web frontend/node families when MERN or frontend context is mentioned in JD
            if fam in ("NODE_BACKEND",) and "MERN" in present:
                continue
            excluded.add(fam)
        else:
            # Unknown track: exclude absent major families that match other tracks
            if any(f in present for f in ("AI", "JAVA", "MERN")):
                excluded.add(fam)

    return excluded


def get_disallowed_tech_terms(jd_text: str, track: Optional[str] = None) -> List[str]:
    """Return human-readable lists of unrelated technologies absent from the JD."""
    jd_low = (jd_text or "").lower()
    excluded = _detect_excluded_families(jd_low, track)
    labels: List[str] = []
    seen: set[str] = set()
    unrelated = _cfg()["unrelated_labels"]
    for fam in _cfg()["tech_families"]:
        if fam in excluded:
            lbl = unrelated.get(fam, "")
            if lbl and lbl not in seen:
                seen.add(lbl)
                labels.append(lbl)
    return labels


def _filter_lines_by_excluded(text: str, excluded: set[str]) -> str:
    """Drop bullet/sentence lines focused primarily on excluded unrelated technologies."""
    if not excluded or not text:
        return text

    tech_families = _cfg()["tech_families"]
    excluded_kws: List[str] = []
    for fam in excluded:
        excluded_kws.extend(tech_families.get(fam, ()))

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
        # Skip blocks whose title is explicitly owned by an excluded track (derived from tracks.json).
        title_low = title.lower()
        cfg = _cfg()
        skip_excluded = False
        for tid, tid_fam in (("Java", "JAVA"), ("AI", "AI"), ("MERN", "MERN")):
            if tid_fam in excluded:
                kws = (*cfg["track_projects"].get(tid, ()), *cfg["track_subsystems"].get(tid, ()))
                if any(k and k.lower() in title_low for k in kws):
                    skip_excluded = True
                    break
        if skip_excluded:
            continue
        if "FRONTEND" in excluded and "export" in title_low and ("pdf" in title_low or "dashboard" in title_low):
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
    max_jd = _cfg()["max_jd_chars"]
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= max_jd:
        return cleaned
    return cleaned[:max_jd].rsplit("\n", 1)[0].strip()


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

    preferred = _cfg()["track_achievements"].get(track or "", ())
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
    from profile_store import compute_experience_summary, load_profile_bundle

    bundle = load_profile_bundle()
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return f"Candidate: {bundle.identity.display_name} (profile unavailable)."

    sections = _split_sections(profile_md)
    combined_query = f"{role} {jd_text} {extra_details}".strip()
    jd_low = combined_query.lower()
    query_tokens = _tokenize(combined_query)
    excluded = _detect_excluded_families(jd_low, track)

    cur_role = next((r for r in bundle.experience.roles if r.is_current), bundle.experience.roles[0])
    exp_sum = compute_experience_summary(bundle)
    # Always use a crisp, track-neutral 2-line base fact (never dump the all-tracks summary paragraph!).
    parts: List[str] = [
        f"# Candidate: {bundle.identity.display_name}",
        f"Current Role: {cur_role.base_title} at {cur_role.company} ({cur_role.start_date} – Present, {exp_sum['full_time_years_int']}+ years full-time).",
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
        preferred_sys = _cfg()["track_subsystems"].get(track or "", ())
        primary_role = next((r for r in bundle.experience.roles if not r.is_internship), bundle.experience.roles[0])
        primary_company_low = primary_role.company.lower().strip()
        exp_blocks: List[str] = []
        for title, body in exp_subs:
            if primary_company_low and primary_company_low in title.lower():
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
                # Include secondary/internship role only when relevant (not for pure AI roles).
                filtered_sec = _filter_lines_by_excluded(_plain_text(body), excluded)
                if query_tokens and _score_block(title, filtered_sec, query_tokens) > 2:
                    exp_blocks.append(f"### {title}\n" + _compact_block(filtered_sec, 350))
        if exp_blocks:
            parts.append("## Relevant Experience\n" + "\n\n".join(exp_blocks))

    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        preferred_projs = _cfg()["track_projects"].get(track or "", ())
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

    max_prof = _cfg()["max_profile_chars"]
    combined = "\n\n".join(parts)
    if len(combined) > max_prof:
        return combined[:max_prof].rsplit("\n", 1)[0].strip()
    return combined

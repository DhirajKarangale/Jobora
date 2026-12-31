"""JD-aware, boundary-safe, question-type-aware candidate profile context builder for Q&A."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from shared.job_parsing import _contains_token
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
    "project", "projects", "talk", "mention", "list", "highlight", "relevant", "based",
    "looking", "seeking", "requirements", "required", "preferred", "responsibilities",
    "must", "nice", "plus", "able", "knowledge", "understanding", "familiarity",
    "ability", "hands", "end", "solid", "deep", "high", "low", "new", "one", "two",
    "system", "systems", "application", "applications", "software", "engineer",
    "engineering", "developer", "development", "solutions", "solution", "platform",
})

# Strict lexical synonyms ONLY (hash-cached & live-reloaded from profile/core/skills.json).
from profile_store import load_profile_bundle as _load_profile_bundle

_SYN_CACHE: Dict[str, Any] = {"hash": None, "synonyms": {}, "alias_map": {}}


def _get_synonym_maps() -> Tuple[Dict[str, Tuple[str, ...]], Dict[str, str]]:
    bundle = _load_profile_bundle()
    if _SYN_CACHE["hash"] != bundle.profile_hash:
        syns = {k: tuple(v) for k, v in bundle.skills.strict_synonyms.items()}
        alias_map: Dict[str, str] = {}
        for canon in syns:
            alias_map[canon] = canon
        for canon, aliases in syns.items():
            for alias in aliases:
                alias_map.setdefault(alias, canon)
        _SYN_CACHE["hash"] = bundle.profile_hash
        _SYN_CACHE["synonyms"] = syns
        _SYN_CACHE["alias_map"] = alias_map
    return _SYN_CACHE["synonyms"], _SYN_CACHE["alias_map"]

_FOLLOW_UP_RE = re.compile(
    r"^\s*(?:can you |could you |please )?(?:make it|shorter|longer|more detail|elaborate|expand|simplify|rephrase|rewrite|tell me more|what else|anything else|why\?|how\?|same|another one|one more)\b",
    re.IGNORECASE,
)

_PROJECTS_Q_RE = re.compile(
    r"\b(?:project|projects|built|build|portfolio|github(?!\s+(?:copilot|actions))|open[\s-]source|npm|side\s+project|personal\s+project|best\s+work|proudest|favorite\s+project|architecture|walk\s+me\s+through\s+(?:a|one|your)\s+(?:system|app|project)|example\s+of\s+(?:a|something))\b",
    re.IGNORECASE,
)

_SKILLS_Q_RE = re.compile(
    r"\b(?:skills?|tech\s+stack|stack|technologies|languages?|frameworks?|libraries?|techniques?|tools?|coding\s+tools?|ai\s+(?:coding\s+)?tools?|ide\s+tools?|copilot|claude\s+code|cursor|windsurf|vibe\s+cod\w*|proficienc\w*|rate\s+your|strengths?\s+in|hands[\s-]on\s+with|familiar\s+with|do\s+you\s+know|worked\s+on|experience\s+(?:with|in)\s+[a-z0-9+#.\-]+)\b",
    re.IGNORECASE,
)

_EXPERIENCE_Q_RE = re.compile(
    r"\b(?:experience|work\s+history|current\s+role|current\s+company|previous\s+role|internship|responsibilit\w*|day[\s-]to[\s-]day|impact|achievements?\s+at|accomplish\w*|background|career|what\s+do\s+you\s+do|tell\s+me\s+about\s+your\s+work)\b",
    re.IGNORECASE,
)


def _mentions_known_employer(question: str) -> bool:
    q_low = (question or "").lower()
    for role in _load_profile_bundle().experience.roles:
        comp = role.company.lower().strip()
        if comp and comp in q_low:
            return True
        first_tok = comp.split()[0] if comp else ""
        if len(first_tok) >= 4 and re.search(rf"\b{re.escape(first_tok)}\b", q_low):
            return True
    return False

_FACTUAL_Q_RE = re.compile(
    r"\b(?:ctc|salary|compensation|expected\s+(?:ctc|salary|pay)|current\s+(?:ctc|salary)|notice\s+period|joining|start\s+date|available|availability|location|relocat\w*|remote|hybrid|on[\s-]?site|email|phone|mobile|contact|number|linkedin|github\s+(?:url|link)|portfolio\s+(?:url|link)|leetcode|cgpa|gpa|degree|college|university|education|graduation|graduated|years?\s+of\s+experi[ae]nce|tot(?:a|e)l\s+experi[ae]nce)\b",
    re.IGNORECASE,
)

_FIT_Q_RE = re.compile(
    r"\b(?:why\s+(?:should\s+we\s+hire|do\s+you\s+want|this\s+role|this\s+company|are\s+you\s+a\s+(?:good\s+)?fit)|about\s+yourself|introduce\s+yourself|pitch|cover\s+letter|stand\s+out|makes?\s+you|interest(?:ed)?\s+in\s+(?:this|the|our))\b",
    re.IGNORECASE,
)

MAX_PROFILE_CHARS = 14500
MAX_JD_CHARS = 5000

# Explicit per-section budgets (total comfortably <= MAX_PROFILE_CHARS so Projects NEVER vanish).
_SECTION_BUDGETS: Dict[str, Dict[str, int]] = {
    "projects": {
        "contact": 320, "summary": 700, "education": 240, "preferences": 280,
        "achievements": 500, "skills": 1800, "experience": 2400, "projects": 6200,
    },
    "skills": {
        "contact": 260, "summary": 650, "education": 220, "preferences": 260,
        "achievements": 500, "skills": 5800, "experience": 2400, "projects": 3000,
    },
    "experience": {
        "contact": 260, "summary": 800, "education": 240, "preferences": 260,
        "achievements": 650, "skills": 2000, "experience": 5500, "projects": 2700,
    },
    "factual": {
        "contact": 550, "summary": 900, "education": 380, "preferences": 450,
        "achievements": 1100, "skills": 1500, "experience": 2400, "projects": 2200,
    },
    "fit": {
        "contact": 280, "summary": 950, "education": 240, "preferences": 320,
        "achievements": 800, "skills": 2400, "experience": 4000, "projects": 3400,
    },
    "general": {
        "contact": 320, "summary": 850, "education": 260, "preferences": 320,
        "achievements": 700, "skills": 2600, "experience": 3700, "projects": 3500,
    },
}


def classify_question_type(question: str) -> str:
    """Classify a question into a context-budgeting category."""
    q = (question or "").strip()
    if not q:
        return "general"
    if _FACTUAL_Q_RE.search(q) and not _PROJECTS_Q_RE.search(q):
        return "factual"
    if _PROJECTS_Q_RE.search(q):
        return "projects"
    if _FIT_Q_RE.search(q):
        return "fit"
    if re.search(
        r"\b(?:vibe\s+cod\w*|ai[\s-]+(?:coding\s+tools?|generated\s+code)|claude\s+code|github\s+copilot|cursor|windsurf)\b",
        q,
        re.IGNORECASE,
    ):
        return "skills"
    if _SKILLS_Q_RE.search(q) and not (_EXPERIENCE_Q_RE.search(q) or _mentions_known_employer(q)):
        return "skills"
    if _EXPERIENCE_Q_RE.search(q) or _mentions_known_employer(q):
        return "experience"
    if _SKILLS_Q_RE.search(q):
        return "skills"
    return "general"


def _tokenize(text: str) -> Set[str]:
    if not text:
        return set()
    raw = re.findall(r"[a-z0-9+#.\-]{2,}", text.lower())
    tokens: Set[str] = set()
    for tok in raw:
        cleaned = tok.strip(".-")
        if len(cleaned) < 2 or cleaned in _STOP_WORDS:
            continue
        if cleaned.isdigit():
            continue
        tokens.add(cleaned)
    return tokens


def _canonicalize_term(term: str) -> str:
    _, alias_map = _get_synonym_maps()
    t = re.sub(r"\s+", " ", (term or "").lower().strip())
    if not t:
        return ""
    if t in alias_map:
        return alias_map[t]
    no_parens = re.sub(r"\([^)]*\)", "", t).strip()
    if no_parens in alias_map:
        return alias_map[no_parens]
    return t


def _term_in_text(haystack_low: str, term: str) -> bool:
    """Boundary-safe check supporting strict synonyms (never matches 'java' inside 'javascript')."""
    if not haystack_low or not term:
        return False
    strict_syns, _ = _get_synonym_maps()
    canon = _canonicalize_term(term)
    aliases = strict_syns.get(canon)
    if aliases:
        return any(_contains_token(haystack_low, alias) for alias in aliases)
    t_low = term.lower().strip()
    if len(t_low) < 2:
        return False
    return _contains_token(haystack_low, t_low)


def _extract_canonical_terms_from_text(text: str) -> Set[str]:
    """Detect all known canonical technologies/concepts mentioned in free text."""
    if not text:
        return set()
    strict_syns, _ = _get_synonym_maps()
    low = text.lower()
    found: Set[str] = set()
    for canon, aliases in strict_syns.items():
        if any(_contains_token(low, alias) for alias in aliases):
            found.add(canon)
    return found


def _split_sections(markdown: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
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
    cleaned = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[:max_chars]
    last_nl = clipped.rfind("\n")
    if last_nl >= max_chars * 0.55:
        return clipped[:last_nl].strip()
    last_sp = clipped.rfind(" ")
    if last_sp >= max_chars * 0.7:
        return clipped[:last_sp].strip()
    return clipped.strip()


def _extract_tech_line(body: str) -> str:
    for line in (body or "").splitlines():
        ls = line.strip()
        m = re.match(r"^\*\*tech(?:\s+stack)?:\*\*\s*(.+)$", ls, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _build_searchable_profile_evidence(sections: Dict[str, str]) -> str:
    """Only skills, experience, and projects count as verified evidence (NOT Target Roles/Preferences)."""
    evidence_parts: List[str] = []
    for key in ("professional summary", "core technical skills", "professional experience", "notable projects", "projects", "education", "achievements & recognition"):
        if key in sections:
            evidence_parts.append(sections[key])
    return "\n\n".join(evidence_parts).lower()


def _match_jd_skills_against_profile(
    processed_jd: Optional[Dict[str, Any]],
    sections: Dict[str, str],
) -> Tuple[List[str], List[str]]:
    """Split JD required/preferred skills into (verified_in_profile, not_found_in_profile)."""
    if not processed_jd:
        return [], []
    evidence_low = _build_searchable_profile_evidence(sections)
    if not evidence_low:
        return [], []

    raw_skills: List[str] = []
    for k in ("requiredSkills", "preferredSkills"):
        vals = processed_jd.get(k) or []
        if isinstance(vals, list):
            raw_skills.extend(str(v).strip() for v in vals if str(v).strip())

    seen: Set[str] = set()
    matched: List[str] = []
    missing: List[str] = []
    for skill in raw_skills:
        s_low = skill.lower()
        if s_low in seen:
            continue
        seen.add(s_low)
        # Skip overly long prose requirements so we only check real skills/tools
        if len(skill) > 55 or len(skill.split()) > 6:
            continue
        if _term_in_text(evidence_low, skill):
            matched.append(skill)
        else:
            missing.append(skill)

    return matched[:25], missing[:15]


def _build_weighted_query(
    question: str,
    jd_text: str,
    processed_jd: Optional[Dict[str, Any]],
    recent_history: Optional[List[Tuple[str, str]]],
) -> Dict[str, Any]:
    """Build weighted canonical tech terms and free-text tokens for accurate ranking."""
    is_follow_up = bool(_FOLLOW_UP_RE.match((question or "").strip()))
    q_text = question or ""
    if is_follow_up and recent_history:
        q_text = f"{q_text} {recent_history[-1][0]}"

    q_tokens = _tokenize(q_text)
    q_canon = _extract_canonical_terms_from_text(q_text)

    jd_req_canon: Set[str] = set()
    jd_pref_canon: Set[str] = set()
    jd_role_canon: Set[str] = set()
    jd_req_terms: Set[str] = set()
    jd_pref_terms: Set[str] = set()
    jd_tokens: Set[str] = set()

    strict_syns, _ = _get_synonym_maps()
    if processed_jd:
        for s in processed_jd.get("requiredSkills") or []:
            s_str = str(s).strip()
            if not s_str:
                continue
            jd_req_terms.add(s_str.lower())
            canon = _canonicalize_term(s_str)
            if canon in strict_syns:
                jd_req_canon.add(canon)
            jd_req_canon |= _extract_canonical_terms_from_text(s_str)
            jd_tokens |= _tokenize(s_str)

        for s in processed_jd.get("preferredSkills") or []:
            s_str = str(s).strip()
            if not s_str:
                continue
            jd_pref_terms.add(s_str.lower())
            canon = _canonicalize_term(s_str)
            if canon in strict_syns:
                jd_pref_canon.add(canon)
            jd_pref_canon |= _extract_canonical_terms_from_text(s_str)
            jd_tokens |= _tokenize(s_str)

        role_domain_str = f"{processed_jd.get('role') or ''} {processed_jd.get('domain') or ''}"
        jd_role_canon = _extract_canonical_terms_from_text(role_domain_str)
        jd_tokens |= _tokenize(role_domain_str)
        for resp in processed_jd.get("responsibilities") or []:
            jd_tokens |= _tokenize(str(resp))

    if jd_text:
        jd_canon_text = _extract_canonical_terms_from_text(jd_text)
        # Only use prose canonical terms as preferred/supporting if we already have structured required skills;
        # otherwise promote them to required so legacy JDs without processed_jd still rank accurately.
        if jd_req_canon:
            jd_pref_canon |= jd_canon_text - jd_req_canon
        else:
            jd_req_canon |= jd_canon_text
        jd_tokens |= _tokenize(jd_text)

    # Dynamic track inference from profile/rules/tracks.json (supports any number of tracks).
    primary_canon = jd_req_canon | jd_role_canon
    bundle_tracks = sorted(_load_profile_bundle().tracks.tracks.values(), key=lambda t: t.priority)
    track_scores: Dict[str, Tuple[int, int, int]] = {}
    for spec in bundle_tracks:
        sig = spec.signals or {}
        core_kws = {
            str(x).strip().lower()
            for x in [
                *(sig.get("deep_keywords") or []),
                *(sig.get("core_keywords") or []),
                *(spec.tech_family_keywords or []),
            ]
            if str(x).strip()
        }
        role_hit = 1 if (
            any(tok in jd_role_canon for tok in core_kws)
            or spec.id.lower() in jd_role_canon
        ) else 0
        primary_hits = sum(1 for tok in core_kws if tok in primary_canon)
        if role_hit or primary_hits:
            track_scores[spec.id] = (role_hit, primary_hits, -spec.priority)

    if track_scores:
        jd_track = max(track_scores.keys(), key=lambda tid: track_scores[tid])
    else:
        jd_track = ""

    return {
        "has_jd": bool(jd_text.strip() or processed_jd),
        "q_tokens": q_tokens,
        "q_canon": q_canon,
        "jd_req_canon": jd_req_canon,
        "jd_pref_canon": jd_pref_canon - jd_req_canon,
        "jd_role_canon": jd_role_canon,
        "jd_req_terms": jd_req_terms,
        "jd_pref_terms": jd_pref_terms,
        "jd_tokens": jd_tokens - q_tokens,
        "jd_track": jd_track,
    }


def _score_entry(
    title: str,
    body: str,
    query: Dict[str, Any],
    *,
    is_project: bool = False,
) -> Tuple[float, List[str]]:
    """Score a profile block (project, experience item, or skill group) with boundary-safe matching."""
    title_low = (title or "").lower()
    tech_line = _extract_tech_line(body)
    tech_low = tech_line.lower()
    body_low = (body or "").lower()
    full_low = f"{title_low}\n{tech_low}\n{body_low}"

    score = 0.0
    matched_priority: Dict[str, int] = {}

    def _add_label(lbl: str, priority: int) -> None:
        key = lbl.lower()
        prev = matched_priority.get(key)
        if prev is None or priority < prev:
            matched_priority[key] = priority

    # 1. Explicit question canonical terms (highest priority!)
    for canon in query["q_canon"]:
        if _term_in_text(title_low, canon):
            score += 22.0
            _add_label(canon, 0)
        elif _term_in_text(tech_low, canon):
            score += 18.0
            _add_label(canon, 1)
        elif _term_in_text(body_low, canon):
            score += 10.0
            _add_label(canon, 2)

    _, alias_map = _get_synonym_maps()
    # 2. Explicit question free-text tokens (handles project and employer names)
    for tok in query["q_tokens"]:
        if tok in alias_map:
            continue
        if _contains_token(title_low, tok):
            score += 20.0
        elif _contains_token(tech_low, tok):
            score += 6.0
        elif _contains_token(body_low, tok):
            score += 3.5

    # 3. JD required canonical skills (very strong for JD-specific selection!)
    for canon in query["jd_req_canon"]:
        if _term_in_text(title_low, canon):
            score += 12.0
            _add_label(canon, 1)
        elif _term_in_text(tech_low, canon):
            score += 10.0
            _add_label(canon, 2)
        elif _term_in_text(body_low, canon):
            score += 5.5
            _add_label(canon, 3)

    # 4. JD role/domain canonical skills (e.g., role="Java Backend Engineer")
    for canon in query["jd_role_canon"]:
        if canon in query["jd_req_canon"]:
            continue
        if _term_in_text(title_low, canon) or _term_in_text(tech_low, canon):
            score += 9.0
            _add_label(canon, 2)
        elif _term_in_text(body_low, canon):
            score += 4.5
            _add_label(canon, 3)

    # 5. JD preferred canonical skills (supporting boost)
    for canon in query["jd_pref_canon"]:
        if _term_in_text(title_low, canon) or _term_in_text(tech_low, canon):
            score += 4.0
            _add_label(canon, 4)
        elif _term_in_text(body_low, canon):
            score += 1.5
            _add_label(canon, 5)

    # 6. Supporting JD free-text tokens (capped so verbose JDs don't swamp exact skill hits)
    tok_bonus = 0.0
    for tok in query["jd_tokens"]:
        if tok in alias_map:
            continue
        if _contains_token(title_low, tok):
            tok_bonus += 2.0
        elif _contains_token(tech_low, tok):
            tok_bonus += 1.2
        elif _contains_token(body_low, tok):
            tok_bonus += 0.4
    score += min(tok_bonus, 10.0)

    # 7. Dynamic track alignment boost using configured tracks in profile/rules/tracks.json.
    jd_track = query["jd_track"]
    q_overrides_track = bool(query["q_canon"]) and not (query["q_canon"] & (query["jd_req_canon"] | query["jd_role_canon"]))
    if jd_track and not q_overrides_track:
        spec = _load_profile_bundle().tracks.tracks.get(jd_track)
        if spec is not None:
            sig = spec.signals or {}
            boost_kws = list(
                dict.fromkeys(
                    str(x).strip().lower()
                    for x in [
                        *(sig.get("deep_keywords") or []),
                        *(sig.get("core_keywords") or []),
                        *(spec.tech_family_keywords or []),
                    ]
                    if str(x).strip()
                )
            )
            hits = sum(1 for k in boost_kws if _term_in_text(tech_low or full_low, k))
            if hits > 0:
                cap = 28.0 if is_project else 24.0
                score += min(hits * 3.5, cap)

    matched_labels = [k for k, _p in sorted(matched_priority.items(), key=lambda kv: (kv[1], kv[0]))]
    return score, matched_labels[:8]


def _render_ranked_items(
    items: List[Tuple[str, str]],
    query: Dict[str, Any],
    *,
    max_items: int,
    total_budget: int,
    is_project: bool = False,
    annotate_matches: bool = False,
    heading_prefix: str = "###",
) -> str:
    """Rank items in DESCENDING relevance order (best match first) within an explicit character budget."""
    if not items or total_budget <= 120:
        return ""

    scored = []
    for idx, (title, body) in enumerate(items):
        score, matched = _score_entry(title, body, query, is_project=is_project)
        scored.append((idx, score, title, body, matched))

    ranked = sorted(scored, key=lambda x: (-x[1], x[0]))

    # Keep top scoring items (plus fallbacks when there are few/no query matches)
    chosen = []
    for entry in ranked:
        if len(chosen) >= max_items:
            break
        if entry[1] > 0 or len(chosen) < min(max_items, 3):
            chosen.append(entry)

    if not chosen:
        return ""

    out_blocks: List[str] = []
    used = 0
    for pos, (_idx, score, title, body, matched) in enumerate(chosen):
        remaining = total_budget - used
        if remaining < 180 and out_blocks:
            break
        # Give the #1 best match more room than lower-ranked entries.
        share = 0.50 if pos == 0 and len(chosen) > 1 else (0.34 if pos == 1 else 0.25)
        item_cap = max(350, min(remaining - 60, int(total_budget * share)))
        if pos == 0 and len(chosen) == 1:
            item_cap = remaining - 60
        header = f"{heading_prefix} {title}"
        if annotate_matches and query["has_jd"] and matched and score >= 5.0:
            header += f" [Matches JD: {', '.join(matched)}]"
        compact_body = _compact_block(body, max(160, item_cap - len(header) - 2))
        block = f"{header}\n{compact_body}"
        if out_blocks and used + len(block) + 2 > total_budget:
            continue
        out_blocks.append(block)
        used += len(block) + 2

    return "\n\n".join(out_blocks)


_BROAD_AI_LIB_HINTS = (
    "**models & platforms:**",
    "**llm frameworks & orchestration:**",
    "**retrieval-augmented generation (rag):**",
    "**voice ai & speech:**",
    "**multimodal ai:**",
    "**llm evaluation & observability:**",
    "**protocols & agent sdks:**",
)


def _prioritize_skill_categories(
    skill_subs: List[Tuple[str, str]],
    query: Dict[str, Any],
    total_budget: int,
    *,
    question_low: str = "",
) -> str:
    """Rank skill categories and float JD-matching bullet lines to the top of each category."""
    if not skill_subs or total_budget <= 150:
        return ""

    asks_libraries = any(tok in question_low for tok in ("librar", "framework", "sdk", "model", "platform", "vector"))
    asks_ai_tools = any(tok in question_low for tok in ("coding tool", "ai tool", "copilot", "claude code", "cursor", "windsurf"))

    scored = []
    for idx, (title, body) in enumerate(skill_subs):
        score, matched = _score_entry(title, body, query, is_project=False)
        t_low = title.lower()
        if asks_ai_tools and "ai-assisted development" in t_low:
            score += 40.0
        if asks_libraries and ("libraries" in t_low or "databases" in t_low or "ai / ml" in t_low):
            score += 12.0
        scored.append((idx, score, title, body, matched))

    ranked = sorted(scored, key=lambda x: (-x[1], x[0]))
    match_terms = query["q_canon"] | query["jd_req_canon"] | query["jd_role_canon"] | query["jd_pref_canon"]
    wide_budget = total_budget >= 4000

    out_blocks: List[str] = []
    used = 0
    for pos, (_idx, score, title, body, _matched) in enumerate(ranked):
        if pos >= 9:
            break
        remaining = total_budget - used
        if remaining < 140 and out_blocks:
            break

        # Float matching lines within large categories (e.g. AI/ML) so relevant skills aren't clipped.
        lines = [ln for ln in body.splitlines() if ln.strip()]
        if (match_terms or asks_libraries) and len(lines) > 2:
            line_scores = []
            for li, ln in enumerate(lines):
                ln_low = ln.lower()
                hits = sum(1 for term in match_terms if _term_in_text(ln_low, term))
                hint_boost = 1 if (asks_libraries and any(h in ln_low for h in _BROAD_AI_LIB_HINTS)) else 0
                line_scores.append((li, hits, hint_boost, ln))
            ordered_lines = [ln for _li, _h, _hb, ln in sorted(line_scores, key=lambda x: (-x[1], -x[2], x[0]))]
            reordered_body = "\n".join(ordered_lines)
        else:
            reordered_body = body

        is_ai_cat = "ai / ml" in title.lower()
        if pos == 0 and score > 0:
            cap_limit = 2600 if (wide_budget and is_ai_cat) else (1800 if wide_budget else 1300)
        elif wide_budget and is_ai_cat:
            cap_limit = 2400
        else:
            cap_limit = 950 if wide_budget else 750
        per_cat_cap = min(remaining - 40, cap_limit)
        block = f"### {title}\n{_compact_block(reordered_body, max(120, per_cat_cap))}"
        if out_blocks and used + len(block) + 2 > total_budget:
            continue
        out_blocks.append(block)
        used += len(block) + 2

    return "\n\n".join(out_blocks)


def _build_experience_section(
    exp_text: str,
    query: Dict[str, Any],
    total_budget: int,
) -> str:
    """Include primary employer header + top JD-relevant subsystems + secondary roles in relevance order."""
    exp_subs = _split_subsections(exp_text, "### ")
    if not exp_subs:
        return _compact_block(exp_text, total_budget)

    bundle = _load_profile_bundle()
    primary_role = next((r for r in bundle.experience.roles if not r.is_internship), bundle.experience.roles[0])
    primary_company_low = primary_role.company.lower().strip()

    primary_tuple: Optional[Tuple[str, str]] = None
    other_tuples: List[Tuple[str, str]] = []
    for title, body in exp_subs:
        if primary_company_low and primary_company_low in title.lower():
            primary_tuple = (title, body)
        else:
            other_tuples.append((title, body))

    parts: List[str] = []
    remaining = total_budget

    # Reserve compact space for secondary/internship roles so full work history stays visible.
    other_budget = min(550, int(total_budget * 0.20)) if other_tuples else 0
    primary_budget = total_budget - other_budget

    if primary_tuple:
        p_title, p_body = primary_tuple
        sub_parts = _split_subsections(p_body, "#### ")
        intro_lines: List[str] = []
        for ln in p_body.splitlines():
            if ln.strip().startswith("#### "):
                break
            intro_lines.append(ln)
        intro = _compact_block("\n".join(intro_lines).strip(), 320)
        sub_budget = max(300, primary_budget - len(p_title) - len(intro) - 20)
        rendered_subs = _render_ranked_items(
            sub_parts,
            query,
            max_items=3,
            total_budget=sub_budget,
            is_project=False,
            annotate_matches=True,
            heading_prefix="####",
        )
        block = f"### {p_title}\n{intro}"
        if rendered_subs:
            block += f"\n\n{rendered_subs}"
        parts.append(block)
        remaining -= len(block) + 2

    if other_tuples and remaining > 180:
        for title, body in other_tuples:
            sc, matched = _score_entry(title, body, query, is_project=False)
            header = f"### {title}"
            if query["has_jd"] and matched and sc >= 5.0:
                header += f" [Matches JD: {', '.join(matched)}]"
            block = f"{header}\n{_compact_block(body, max(160, min(other_budget, remaining) - len(header) - 4))}"
            parts.append(block)
            remaining -= len(block) + 2

    return "\n\n".join(parts)


def build_qa_profile_context(
    question: str,
    jd_text: str = "",
    processed_jd: Optional[Dict[str, Any]] = None,
    recent_history: List[Tuple[str, str]] | None = None,
) -> str:
    """Build a focused, strictly budgeted, JD-tailored candidate profile context for Q&A."""
    profile_md = load_candidate_profile_text()
    if not profile_md.strip():
        return "Candidate profile file is empty or unavailable."

    sections = _split_sections(profile_md)
    q_type = classify_question_type(question)
    budgets = _SECTION_BUDGETS.get(q_type, _SECTION_BUDGETS["general"])
    query = _build_weighted_query(question, jd_text, processed_jd, recent_history)

    from profile_store import build_qa_sharing_slice, compute_experience_summary, load_profile_bundle

    bundle = load_profile_bundle()
    sharing = build_qa_sharing_slice(bundle)
    exp_summary = compute_experience_summary(bundle)
    parts: List[str] = [f"# Candidate Profile: {bundle.identity.display_name}"]

    # Enforce A5 sharing_policy strictly: only approved personal fields enter Q&A context
    approved_bits = [f"- {k.replace('_', ' ').title()}: {v}" for k, v in sharing["allowed_fields"].items()]
    if approved_bits:
        parts.append("## Approved Details\n" + "\n".join(approved_bits))

    parts.append(
        "## Verified Experience Summary\n"
        f"- Full-time: {exp_summary['full_time_years_int']} yrs {exp_summary['additional_months']} mos "
        f"({exp_summary['full_time_years']} yrs, {exp_summary['full_time_months']} mos)\n"
        f"- Internship: {exp_summary['internship_months']} mos ({exp_summary['internship_years']} yrs)\n"
        f"- Weighted Effective Experience: {exp_summary['effective_years']} yrs"
    )

    if "professional summary" in sections:
        parts.append("## Summary\n" + _compact_block(sections["professional summary"], budgets["summary"]))

    if "education" in sections:
        parts.append("## Education\n" + _compact_block(sections["education"], budgets["education"]))

    if "achievements & recognition" in sections:
        parts.append("## Achievements\n" + _compact_block(sections["achievements & recognition"], budgets["achievements"]))

    # Explicit JD-to-Profile Skill Grounding (ONLY when a JD is provided)
    if query["has_jd"] and processed_jd:
        matched_skills, missing_skills = _match_jd_skills_against_profile(processed_jd, sections)
        grounding_lines: List[str] = []
        if matched_skills:
            grounding_lines.append("Verified in profile (highlight these when relevant): " + ", ".join(matched_skills))
        if missing_skills:
            grounding_lines.append(
                "NOT found in profile (do NOT claim experience with these): " + ", ".join(missing_skills)
            )
        if grounding_lines:
            parts.append("## JD Skill Alignment\n" + "\n".join(grounding_lines))

    # Skills section (reordered by relevance + matching lines floated to top)
    if "core technical skills" in sections:
        skill_subs = _split_subsections(sections["core technical skills"], "### ")
        if skill_subs:
            skills_rendered = _prioritize_skill_categories(
                skill_subs,
                query,
                budgets["skills"],
                question_low=(question or "").lower(),
            )
            if skills_rendered:
                parts.append("## Relevant Skills\n" + skills_rendered)
                # Flag listed_only skills as familiar-only (no production/project evidence) so Q&A stays honest.
                rendered_low = skills_rendered.lower()
                priority_familiar = {
                    "fine-tuning", "lora", "peft", "model distillation", "quantization",
                    "vllm", "next.js", "graphql", "pinecone", "pgvector", "kubernetes",
                    "langfuse", "ragas", "deepeval", "aws bedrock", "gcp vertex ai",
                }
                familiar_hits: List[str] = []
                for sk in bundle.skills.owned_skills:
                    if sk.evidence_level != "listed_only":
                        continue
                    c_low = sk.canonical.lower()
                    if c_low in priority_familiar and _contains_token(rendered_low, c_low):
                        familiar_hits.append(sk.canonical)
                if familiar_hits:
                    parts.append(
                        "## Familiar-Only Skills (conceptual / listed only — do NOT claim production project experience with these)\n"
                        + ", ".join(dict.fromkeys(familiar_hits))
                    )

    # Experience section (primary employer subsystems ranked best-first + secondary roles)
    if "professional experience" in sections:
        exp_rendered = _build_experience_section(
            sections["professional experience"],
            query,
            budgets["experience"],
        )
        if exp_rendered:
            parts.append("## Experience (ranked by relevance)\n" + exp_rendered)

    # Projects section (strictly budgeted so it is NEVER truncated off the prompt!)
    proj_text = sections.get("notable projects") or sections.get("projects") or ""
    if proj_text:
        proj_subs = _split_subsections(proj_text, "### ")
        max_projs = 4 if q_type == "projects" else 3
        proj_rendered = _render_ranked_items(
            proj_subs,
            query,
            max_items=max_projs,
            total_budget=budgets["projects"],
            is_project=True,
            annotate_matches=True,
        )
        if proj_rendered:
            parts.append("## Projects (ranked by relevance)\n" + proj_rendered)

    combined = "\n\n".join(parts)
    if len(combined) > MAX_PROFILE_CHARS:
        return combined[:MAX_PROFILE_CHARS].rsplit("\n", 1)[0].strip()
    return combined


def trim_jd_for_prompt(jd_text: str) -> str:
    cleaned = re.sub(r"\n{3,}", "\n\n", (jd_text or "").strip())
    if len(cleaned) <= MAX_JD_CHARS:
        return cleaned
    return cleaned[:MAX_JD_CHARS].rsplit("\n", 1)[0].strip()

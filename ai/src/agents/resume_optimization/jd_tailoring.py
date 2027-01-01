"""Deterministic JD analysis, verified-profile mapping, compact evidence digest,
cross-entity attribution checks, and non-scoring resume quality auditing.

Strictly scoped to resume creation, generation, and updating.
Does NOT alter JD Match Score, Selection Probability, Resume Selection, or Eligibility logic.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from profile_store import load_profile_bundle
from profile_store.models import ProfileBundle
from shared.job_parsing import _contains_token
from shared.resume_analysis import (
    _ALL_KNOWN_TECH_TOKENS,
    _RESP_PROSE_FLUFF,
    _STOPWORDS,
    _extract_meaningful_terms,
    _is_concrete_tech_requirement,
    _parse_resume_sections,
    _score_skill_expression,
    _sync_skills_taxonomies,
    _term_present_in,
    build_jd_evidence_map,
    check_term_against_profile_corpus,
)

# Common cross-entity misattributions observed in real generated PDFs:
# specific technologies/cloud providers that exist in the global profile
# (so a global allowlist allows them) but do NOT belong to a specific project or system.
_CROSS_ENTITY_FORBIDDEN_MAP: Dict[str, Tuple[str, ...]] = {
    "jobora": ("mongodb", "cassandra", "firebase", "spring boot", "hibernate", "mysql", "mssql", "qdrant", "faiss", "aws", "gcp", "azure", "snowflake"),
    "fuse": ("mongodb", "cassandra", "firebase", "spring boot", "hibernate", "mysql", "mssql", "qdrant", "faiss", "redis streams", "aws", "gcp", "azure"),
    "consent management": ("mongodb", "cassandra", "node.js", "express.js", "fastapi", "redis streams", "langgraph", "aws", "gcp", "snowflake"),
    "customer 360": ("mongodb", "cassandra", "mysql", "mssql", "qdrant", "aws", "gcp", "spring boot", "hibernate"),
    "mira": ("mongodb", "cassandra", "mysql", "mssql", "faiss", "snowflake", "spring boot", "hibernate", "aws", "gcp"),
    "satyamark": ("mongodb", "cassandra", "mysql", "mssql", "spring boot", "hibernate", "qdrant", "faiss", "snowflake"),
    "pdf & ppt export": ("mongodb", "postgresql", "mysql", "redis", "spring boot", "fastapi", "langgraph", "aws", "gcp"),
    "pipelinex": ("mongodb", "postgresql", "spring boot", "node.js", "express.js", "redis streams", "aws", "gcp"),
    "puzzlechallenge": ("mongodb", "redis streams", "fastapi", "langgraph", "spring boot", "aws", "gcp"),
    "db wiki": ("mongodb", "cassandra", "aws s3", "cloud run", "gcp", "spring boot", "hibernate", "fastapi", "react 18", "module federation", "faster-whisper"),
    "universal document extraction": ("mongodb", "spring boot", "hibernate", "aws s3", "redis streams", "langgraph"),
    "ude": ("mongodb", "spring boot", "hibernate", "aws s3", "redis streams"),
}

_SECTION_HEADING_CANON = (
    "SKILLS",
    "WORK EXPERIENCE",
    "PROJECTS",
    "ACHIEVEMENTS",
    "EDUCATION",
)

_METRIC_HINT_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*(?:%|x\b|ms\b|min\b|k\+|m\+|\+)|\b2,500\+|\b1,100\+|\b2,012\b|\bsub-\d+ms\b|\bunder\s+\d+\s*min\b)",
    re.IGNORECASE,
)

_BOILERPLATE_CUT_RE = re.compile(
    r"\b(?:equal\s+opportunity|eeo\s+employer|benefits\s+include|about\s+the\s+company|"
    r"without\s+regard\s+to|reasonable\s+accommodation|dental\s+and\s+vision|401\(k\))\b",
    re.IGNORECASE,
)


def _clean_unique_list(items: List[Any], *, limit: int = 40) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for raw in items:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;:")
        key = s.lower()
        if not s or key in seen or key in ("not provided", "none", "n/a"):
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _extract_jd_prose_lines(job_info: Dict[str, Any]) -> List[str]:
    raw_text = str(
        job_info.get("description_text")
        or job_info.get("cleaned_description")
        or job_info.get("raw_description")
        or ""
    ).strip()
    if not raw_text:
        return []
    lines: List[str] = []
    for ln in raw_text[:9000].splitlines():
        s = ln.strip()
        if not s or _BOILERPLATE_CUT_RE.search(s):
            continue
        lines.append(s)
    return lines


def _infer_role_archetype(job_info: Dict[str, Any]) -> str:
    blob = " ".join([
        str(job_info.get("role") or ""),
        str(job_info.get("domain") or ""),
        " ".join(str(x) for x in (job_info.get("required_core_skills") or [])),
        " ".join(str(x) for x in (job_info.get("preferred_skills") or [])),
    ]).lower()
    ai_hits = sum(1 for k in ("llm", "genai", "gen ai", "agentic", "ai agent", "rag", "langgraph", "mcp", "nlp", "evals", "prompt") if k in blob)
    java_hits = sum(1 for k in ("java", "spring boot", "spring security", "hibernate", "jpa", "j2ee", "microservices", "grpc") if k in blob)
    fe_hits = sum(1 for k in ("react", "next.js", "typescript", "frontend", "front-end", "tailwind", "ui ", "redux", "module federation") if k in blob)
    node_hits = sum(1 for k in ("node.js", "nodejs", "express", "nestjs", "mern", "full-stack", "full stack", "fullstack") if k in blob)
    data_hits = sum(1 for k in ("sql", "postgresql", "postgres", "snowflake", "data pipeline", "nl2sql", "etl", "analytics") if k in blob)

    scores = [
        ("ai_agentic", ai_hits),
        ("java_backend", java_hits),
        ("fullstack_mern", fe_hits + node_hits),
        ("data_sql", data_hits),
    ]
    scores.sort(key=lambda pair: -pair[1])
    top_name, top_val = scores[0]
    second_name, second_val = scores[1]
    if top_val == 0:
        return "software_engineer_general"
    if second_val >= 2 and second_val >= top_val * 0.65:
        return f"hybrid_{top_name}_{second_name}"
    return top_name


def _extract_action_themes(responsibilities: List[str], prose_lines: List[str]) -> List[str]:
    source = responsibilities if responsibilities else [
        ln for ln in prose_lines
        if re.match(r"^(?:[-*•]\s*)?(?:build|design|develop|architect|implement|create|lead|own|optimize|scale|deploy|integrate|maintain|evaluate)\b", ln, re.IGNORECASE)
    ][:10]
    return [re.sub(r"^[-*•]\s*", "", s).strip()[:180] for s in source[:10] if len(s.strip()) >= 15]


def analyze_jd_requirements(job_info: Dict[str, Any]) -> Dict[str, Any]:
    """Thoroughly extract structured requirements, keywords, and themes from a target JD."""
    _sync_skills_taxonomies()
    role = str(job_info.get("role") or "Software Engineer").strip()
    company = str(job_info.get("company") or "").strip()
    domain = str(job_info.get("domain") or "").strip()
    if domain.lower() in ("not provided", "none", "n/a"):
        domain = ""

    required_skills = _clean_unique_list(list(job_info.get("required_core_skills") or []), limit=30)
    preferred_skills = _clean_unique_list(list(job_info.get("preferred_skills") or []), limit=25)
    secondary_skills = _clean_unique_list(list(job_info.get("secondary_skills") or []), limit=20)
    responsibilities = _clean_unique_list(list(job_info.get("responsibilities") or []), limit=14)
    prose_lines = _extract_jd_prose_lines(job_info)
    extra_notes = _clean_unique_list(list(job_info.get("extra") or []), limit=10)

    # Mine additional technical tokens directly from JD prose & responsibilities so sparse
    # structured_data never hides crucial technologies mentioned in the full description.
    already_low = {s.lower() for s in required_skills + preferred_skills + secondary_skills}
    prose_blob = "\n".join([role, domain] + responsibilities + prose_lines + extra_notes)
    prose_low = prose_blob.lower()
    mined_tech: List[str] = []
    seen_mined: Set[str] = set()
    sorted_known = sorted(
        (tok for tok in _ALL_KNOWN_TECH_TOKENS if len(tok) >= 3 and tok not in _STOPWORDS),
        key=lambda t: (-len(t), t),
    )
    for tok in sorted_known:
        if tok in already_low or tok in seen_mined:
            continue
        if _contains_token(prose_low, tok):
            # Skip shorter tokens already covered as substring of a previously mined multi-word token
            if any(tok != prev and tok in prev for prev in seen_mined):
                continue
            mined_tech.append(tok)
            seen_mined.add(tok)
            if len(mined_tech) >= 22:
                break

    resp_keywords = [
        t for t in _extract_meaningful_terms(" ".join([role, domain] + responsibilities))
        if t not in _RESP_PROSE_FLUFF and len(t) >= 3 and (t in _ALL_KNOWN_TECH_TOKENS or t in (
            "observability", "evaluation", "evals", "benchmarking", "guardrails", "reliability",
            "scalability", "latency", "throughput", "distributed", "microservices", "streaming",
            "orchestration", "automation", "testing", "security", "compliance", "privacy",
            "frontend", "backend", "fullstack", "full-stack", "api", "apis", "architecture",
            "multimodal", "document", "indexing", "search", "caching", "retrieval", "deployment",
        ))
    ][:24]

    # Collect every concrete JD keyword (used to protect bullets during condensation)
    all_jd_keywords: Set[str] = {
        s.lower()
        for s in required_skills + preferred_skills + secondary_skills + mined_tech + resp_keywords
        if s.strip()
    }
    if domain:
        for tok in _extract_meaningful_terms(domain):
            if len(tok) >= 3 and tok not in _STOPWORDS:
                all_jd_keywords.add(tok)

    return {
        "role": role,
        "company": company,
        "domain": domain,
        "role_archetype": _infer_role_archetype(job_info),
        "experience": str(job_info.get("experience") or "").strip(),
        "required_min_exp_years": job_info.get("required_min_exp_years"),
        "required_max_exp_years": job_info.get("required_max_exp_years"),
        "education": str(job_info.get("education") or "").strip(),
        "required_skills": required_skills,
        "preferred_skills": preferred_skills,
        "secondary_skills": secondary_skills,
        "additional_jd_technologies": mined_tech,
        "responsibilities": responsibilities,
        "action_themes": _extract_action_themes(responsibilities, prose_lines),
        "responsibility_keywords": resp_keywords,
        "all_keywords_lower": sorted(all_jd_keywords),
    }


def _rank_projects_for_jd(
    bundle: ProfileBundle,
    jd_analysis: Dict[str, Any],
    *,
    preferred_titles: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Rank ALL projects in profile/core/projects.json strictly by full JD overlap
    (title + summary + ALL highlights + ALL tech_labels + skill_ids + metric proof)."""
    req_terms = list(jd_analysis.get("required_skills") or [])
    pref_terms = list(jd_analysis.get("preferred_skills") or []) + list(jd_analysis.get("secondary_skills") or [])
    extra_terms = list(jd_analysis.get("additional_jd_technologies") or [])
    resp_blob = " ".join(
        [str(jd_analysis.get("role") or ""), str(jd_analysis.get("domain") or "")]
        + list(jd_analysis.get("responsibilities") or [])
    ).lower()
    resp_tokens = set(_extract_meaningful_terms(resp_blob)) - _RESP_PROSE_FLUFF
    pref_set = {t.lower() for t in (preferred_titles or set())}

    ranked: List[Dict[str, Any]] = []
    for proj in bundle.projects.projects:
        all_h_texts = [h.text for h in proj.highlights]
        blob = " ".join(
            [proj.title, proj.subtitle or "", proj.summary, proj.default_tech_stack]
            + list(proj.tech_labels)
            + all_h_texts
        )
        blob_low = blob.lower()
        proj_tokens = set(_extract_meaningful_terms(blob_low))

        req_hits: List[str] = []
        pref_hits: List[str] = []
        score = 0.0

        for term in req_terms:
            if not _is_concrete_tech_requirement(term):
                continue
            st, _, cr = _score_skill_expression(
                term, blob_low, blob_low, "", full_raw=blob, exp_proj_raw=blob, skills_raw=""
            )
            if st in ("EXACT_EXP", "EXACT_SKILLS"):
                score += 4.0
                req_hits.append(term)
            elif st in ("PARTIAL", "ADJACENT") and cr > 0:
                score += 1.5

        for term in pref_terms:
            if not _is_concrete_tech_requirement(term):
                continue
            st, _, cr = _score_skill_expression(
                term, blob_low, blob_low, "", full_raw=blob, exp_proj_raw=blob, skills_raw=""
            )
            if st in ("EXACT_EXP", "EXACT_SKILLS"):
                score += 2.0
                pref_hits.append(term)
            elif st in ("PARTIAL", "ADJACENT") and cr > 0:
                score += 0.75

        for tok in extra_terms:
            if _contains_token(blob_low, tok):
                score += 1.0

        resp_overlap = len(proj_tokens & resp_tokens)
        score += min(5.0, resp_overlap * 0.4)

        # Favor substantive multi-highlight projects with quantified metrics (1-highlight stubs
        # like BaliLore/PocketMoney should only win if directly required by the JD stack).
        if len(proj.highlights) >= 5:
            score += 1.5
        elif len(proj.highlights) <= 2:
            score -= 2.0
        score += min(2.0, len(proj.metric_refs) * 0.8)
        if proj.year.isdigit() and int(proj.year) >= 2026:
            score += 0.8
        if proj.title.lower() in pref_set:
            score += 0.3

        ranked.append({
            "id": proj.id,
            "title": proj.title,
            "year": proj.year,
            "score": round(score, 2),
            "highlight_count": len(proj.highlights),
            "matched_required": req_hits[:10],
            "matched_preferred": pref_hits[:8],
            "tech_stack": proj.default_tech_stack,
            "priority": proj.priority,
        })

    ranked.sort(key=lambda r: (-r["score"], r["priority"], r["title"]))
    return ranked


def rank_project_highlights_for_jd(
    highlights: List[str],
    jd_analysis: Dict[str, Any],
) -> List[str]:
    """Order a project's verified highlights by JD relevance + quantified metric richness."""
    if not highlights:
        return []
    req_low = [s.lower() for s in (jd_analysis.get("required_skills") or []) if s.strip()]
    pref_low = [
        s.lower()
        for s in list(jd_analysis.get("preferred_skills") or [])
        + list(jd_analysis.get("additional_jd_technologies") or [])
        if s.strip()
    ]
    resp_low = [s.lower() for s in (jd_analysis.get("responsibility_keywords") or []) if s.strip()]

    def _score(idx: int, text: str) -> Tuple[float, int]:
        plain = re.sub(r"\*\*", "", str(text or "")).strip()
        low = plain.lower()
        sc = 0.0
        sc += sum(3.0 for t in req_low if _term_present_in(low, t, plain))
        sc += sum(1.5 for t in pref_low if _term_present_in(low, t, plain))
        sc += sum(0.6 for t in resp_low if _contains_token(low, t))
        if _METRIC_HINT_RE.search(plain):
            sc += 2.2
        if "npm" in low or "downloads" in low or "faithfulness" in low or "sub-850ms" in low:
            sc += 1.5
        return (round(sc, 2), -idx)

    indexed = [(i, h) for i, h in enumerate(highlights)]
    indexed.sort(key=lambda pair: _score(pair[0], pair[1]), reverse=True)
    return [h for _, h in indexed]


def _extract_recommended_skills_order(
    evidenced_required: List[str],
    evidenced_preferred: List[str],
    evidenced_extra: List[str],
) -> List[str]:
    """Deduplicated JD-priority list of verified skills to place FIRST in SKILLS & bullets."""
    return _clean_unique_list(evidenced_required + evidenced_preferred + evidenced_extra, limit=30)


def map_jd_to_verified_profile(
    jd_analysis: Dict[str, Any],
    job_info: Dict[str, Any],
    *,
    bundle: Optional[ProfileBundle] = None,
) -> Dict[str, Any]:
    """Map every extracted JD requirement against the complete verified user profile."""
    b = bundle or load_profile_bundle()
    base_ev_map = build_jd_evidence_map(job_info) if job_info else {}

    evidenced_required: Dict[str, Dict[str, Any]] = {}
    evidenced_preferred: Dict[str, Dict[str, Any]] = {}
    evidenced_extra: Dict[str, Dict[str, Any]] = {}
    transferable_adjacent: Dict[str, Dict[str, Any]] = {}
    do_not_claim_gaps: List[str] = list(base_ev_map.get("genuine_gaps_do_not_fabricate") or [])
    seen_gaps = {g.lower() for g in do_not_claim_gaps}

    base_evidenced = base_ev_map.get("evidenced_skills") or {}
    base_partial = base_ev_map.get("partial_or_adjacent") or {}

    for term, info in base_evidenced.items():
        prio = info.get("priority", "")
        if prio == "required":
            evidenced_required[term] = info
        elif prio in ("preferred", "secondary"):
            evidenced_preferred[term] = info
        else:
            evidenced_extra[term] = info

    for term, info in base_partial.items():
        transferable_adjacent[term] = info

    # Also verify additional prose-mined JD technologies so exact JD wording gets surfaced
    known_ev_low = {k.lower() for k in (*evidenced_required, *evidenced_preferred, *evidenced_extra)}
    for tok in (jd_analysis.get("additional_jd_technologies") or []):
        if tok.lower() in known_ev_low or tok.lower() in seen_gaps:
            continue
        v_status, v_adj, _ = check_term_against_profile_corpus(tok)
        if v_status in ("EXACT_EXP", "EXACT_SKILLS"):
            evidenced_extra[tok] = {
                "priority": "jd_prose",
                "status": "EXACT" if v_status == "EXACT_EXP" else "SKILLS_ONLY",
                "sources": [],
            }
            known_ev_low.add(tok.lower())
        elif v_status in ("PARTIAL", "ADJACENT") and v_adj:
            transferable_adjacent.setdefault(tok, {
                "priority": "jd_prose",
                "status": v_status,
                "adjacent_owned": v_adj[:4],
            })
        elif v_status == "MISSING":
            do_not_claim_gaps.append(tok)
            seen_gaps.add(tok.lower())

    ranked_projects = _rank_projects_for_jd(
        b,
        jd_analysis,
        preferred_titles=set(base_ev_map.get("top_matching_projects") or []),
    )

    priority_terms = _extract_recommended_skills_order(
        list(evidenced_required.keys()),
        list(evidenced_preferred.keys()),
        list(evidenced_extra.keys()),
    )

    return {
        "evidenced_required": evidenced_required,
        "evidenced_preferred": evidenced_preferred,
        "evidenced_jd_prose": evidenced_extra,
        "transferable_adjacent": transferable_adjacent,
        "do_not_claim_gaps": _clean_unique_list(do_not_claim_gaps, limit=25),
        "priority_verified_terms": priority_terms,
        "ranked_projects": ranked_projects,
        "top_matching_projects": [p["title"] for p in ranked_projects[:4]],
    }


def build_resume_tailoring_profile_digest(
    bundle: Optional[ProfileBundle] = None,
    *,
    jd_analysis: Optional[Dict[str, Any]] = None,
    mapped: Optional[Dict[str, Any]] = None,
) -> str:
    """Build a compact, ZERO-omission factual profile digest specifically for resume tailoring.

    Preserves 100% of verified roles, dates, Infosys systems, ALL bullets, ALL metrics,
    ALL resume-eligible achievements/links, education, and clean non-redundant skill lists —
    while shrinking repetitive prose synonyms by ~40% vs raw `build_full_evidence_profile()`.
    """
    b = bundle or load_profile_bundle()
    lines: List[str] = [f"# {b.identity.display_name} — Verified Profile Facts"]

    # Verified skills (compact: drop redundant bold sub-prose descriptions, keep every real skill)
    lines.append("\n## VERIFIED SKILLS (ONLY claim skills listed here or in roles/projects)")
    for cat in b.skills.categories:
        merged_items: List[str] = []
        for ln in cat.lines:
            clean_ln = re.sub(r"^\*\*[^*]+:\*\*\s*", "", ln.strip())
            if clean_ln:
                merged_items.append(clean_ln)
        if merged_items:
            lines.append(f"- {cat.title}: " + "; ".join(merged_items))

    # Verified work experience (ALL systems & ALL verified bullets + per-system tech boundaries!)
    lines.append("\n## VERIFIED WORK EXPERIENCE (keep each tool/metric strictly inside its own system!)")
    for role in b.experience.roles:
        end_lbl = "Present" if role.is_current else (role.end_date or "")
        lines.append(f"\n### {role.company} | {role.base_title} | {role.start_date} to {end_lbl} | {role.resume_location}")
        for sys in role.systems:
            lines.append(f"#### System: {sys.name}")
            if sys.overview and not sys.bullets:
                ov_clean = re.sub(r"\s+", " ", sys.overview).strip()
                lines.append(f"Overview: {ov_clean[:320]}")
            for bl in sys.bullets:
                lines.append(f"- {bl.text}")
            if not sys.bullets and sys.evidence_blocks:
                for eb in sys.evidence_blocks:
                    lines.append(f"- {eb.text}")
            if sys.tech_stack_labels:
                lines.append(f"Verified tech for {sys.name}: {', '.join(sys.tech_stack_labels)}")

    # Verified metrics quick-reference
    if b.achievements.metrics:
        metric_strs = [f"{k}={m.display}" for k, m in b.achievements.metrics.items() if k != "cgpa"]
        lines.append("\n## VERIFIED METRICS (exact values only — never invent new numbers)")
        lines.append(", ".join(metric_strs))

    # Resume-eligible achievements (exclude low-signal participant-only hackathons to save tokens)
    lines.append("\n## VERIFIED ACHIEVEMENTS & CERTIFICATIONS")
    for item in sorted(b.achievements.items, key=lambda x: x.highlight_priority):
        if item.resume_include or item.participation_level in ("certified", "winner", "finalist", "selected", "ranked", "published"):
            lines.append(f"- {item.text}")

    # Locked education
    lines.append("\n## LOCKED EDUCATION")
    for edu in b.education.entries:
        lines.append(f"- {edu.degree_full}, {edu.institution}, {edu.location} ({edu.university}), {edu.start_date[:4]} - {edu.end_date[:4]}, CGPA: {edu.grade.display}")

    return "\n".join(lines).strip()


def build_project_evidence_payload(
    all_catalog: List[Dict[str, Any]],
    ranked_projects: List[Dict[str, Any]],
    jd_analysis: Dict[str, Any],
    *,
    always_include_titles: Optional[Set[str]] = None,
    max_detailed: int = 6,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Build FULL non-truncated project payload for top JD-matching projects + concise index for others.

    Unlike the legacy `highlights[:6]` and `[:200]` slicer, this preserves EVERY highlight
    in full (so MIRA's Faster-Whisper sub-850ms Voice AI, Customer 360's LLM Gateway/LangSmith,
    Jobora's Node.js/Express.js dashboard, and SatyaMark's 4K+ npm SDK are NEVER hidden) AND
    exposes the complete `tech_labels` list for accurate per-project attribution.
    """
    by_title = {str(p.get("title") or "").strip().lower(): p for p in all_catalog}
    ordered_titles: List[str] = []
    seen: Set[str] = set()
    for rp in ranked_projects:
        tk = str(rp.get("title") or "").strip().lower()
        if tk in by_title and tk not in seen:
            ordered_titles.append(tk)
            seen.add(tk)
    # Include baseline titles only if they have strong highlights (>2) and space remains after top 4 JD matches
    if always_include_titles:
        top_jd = ordered_titles[:4]
        rest = ordered_titles[4:]
        injected: List[str] = []
        for t in always_include_titles:
            tl = t.strip().lower()
            if tl in by_title and tl not in top_jd and tl not in injected:
                injected.append(tl)
        ordered_titles = top_jd + injected + [t for t in rest if t not in injected]
    for tk in by_title:
        if tk not in seen and tk not in ordered_titles:
            ordered_titles.append(tk)

    detailed: List[Dict[str, Any]] = []
    others: List[str] = []
    for idx, tk in enumerate(ordered_titles):
        p = by_title[tk]
        raw_highlights = [str(h) for h in list(p.get("highlights") or []) if str(h).strip()]
        tech_labels = [str(t) for t in list(p.get("tech_labels") or []) if str(t).strip()]
        if idx < max_detailed:
            ranked_h = rank_project_highlights_for_jd(raw_highlights, jd_analysis)
            detailed.append({
                "title": p.get("title", ""),
                "year": p.get("year", ""),
                "tech": p.get("default_tech_stack", ""),
                "verified_tech_only": tech_labels,
                "summary": str(p.get("summary", "")),
                "highlights": ranked_h,
            })
        else:
            tech_preview = ", ".join(tech_labels[:12]) if tech_labels else str(p.get("default_tech_stack", ""))
            others.append(f"{p.get('title', '')} ({p.get('year', '')}): {tech_preview}")
    return detailed, others


def find_cross_entity_misattributions(plain_text: str) -> List[str]:
    """Detect known technologies attributed to the wrong verified project or Infosys system."""
    if not plain_text:
        return []
    issues: List[str] = []
    sections = _parse_resume_sections(plain_text)

    # Check PROJECTS blocks individually
    proj_text = sections.get("projects", "")
    if proj_text:
        cur_proj = ""
        cur_lines: List[str] = []

        def _check_block(name: str, lines_acc: List[str]) -> None:
            if not name or not lines_acc:
                return
            name_low = name.lower()
            block_raw = "\n".join(lines_acc)
            block_low = block_raw.lower()
            for entity_key, forbidden_terms in _CROSS_ENTITY_FORBIDDEN_MAP.items():
                if entity_key not in name_low:
                    continue
                for ft in forbidden_terms:
                    if ft in ("aws", "gcp"):
                        hit = bool(re.search(rf"(?<![A-Za-z0-9]){ft.upper()}(?![A-Za-z0-9])", block_raw))
                    else:
                        hit = _contains_token(block_low, ft)
                    if hit:
                        issues.append(f"Project '{name}' inaccurately mentions '{ft}' (not verified for {name}).")
                break

        for raw_ln in proj_text.splitlines():
            s = raw_ln.strip()
            if s.startswith("### ") or re.search(r"\(\d{4}\)\s*-", s):
                _check_block(cur_proj, cur_lines)
                cur_proj = re.sub(r"^###\s*", "", s).split("(", 1)[0].strip()
                cur_lines = [s]
            else:
                cur_lines.append(s)
        _check_block(cur_proj, cur_lines)

    # Check WORK EXPERIENCE bullets mentioning a specific Infosys system
    exp_text = sections.get("experience", "")
    if exp_text:
        for raw_ln in exp_text.splitlines():
            s = raw_ln.strip()
            if not s.startswith("- "):
                continue
            low = s.lower()
            # Only enforce single-system bullets (skip bullets combining multiple systems)
            for sys_key in ("db wiki", "universal document extraction"):
                if sys_key in low and "transcript-to-pdd" not in low and "pdd" not in low and "java" not in low and "cloud" not in low[:35]:
                    for ft in _CROSS_ENTITY_FORBIDDEN_MAP.get(sys_key, ()):
                        if ft in ("aws", "gcp"):
                            hit = bool(re.search(rf"(?<![A-Za-z0-9]){ft.upper()}(?![A-Za-z0-9])", s))
                        else:
                            hit = _contains_token(low, ft)
                        if hit:
                            issues.append(f"WORK EXPERIENCE bullet for '{sys_key}' inaccurately mentions '{ft}'.")
    return list(dict.fromkeys(issues))


def audit_generated_resume_quality(
    *,
    latex_source: str,
    plain_text: str,
    jd_analysis: Dict[str, Any],
    mapped: Dict[str, Any],
    baseline_plain_text: str = "",
    page_fill_pct: Optional[float] = None,
    bottom_gap_in: Optional[float] = None,
) -> Dict[str, Any]:
    """Non-scoring post-generation audit of ATS readiness, completeness, keyword coverage,
    double-placement, cross-entity accuracy, and layout fullness."""
    sections = _parse_resume_sections(plain_text)
    full_raw = plain_text or ""
    full_low = full_raw.lower()
    exp_proj_raw = f"{sections.get('experience', '')}\n{sections.get('projects', '')}"
    exp_proj_low = exp_proj_raw.lower()
    skills_raw = sections.get("skills", "")
    skills_low = skills_raw.lower()

    evidenced_req = list((mapped.get("evidenced_required") or {}).keys())
    evidenced_pref = list((mapped.get("evidenced_preferred") or {}).keys())
    evidenced_prose = list((mapped.get("evidenced_jd_prose") or {}).keys())

    def _coverage(terms: List[str]) -> Tuple[List[str], List[str], List[str]]:
        hit_any: List[str] = []
        hit_double: List[str] = []
        missed: List[str] = []
        for t in terms:
            in_sk = bool(skills_low) and _term_present_in(skills_low, t, skills_raw)
            in_ep = bool(exp_proj_low) and _term_present_in(exp_proj_low, t, exp_proj_raw)
            if in_sk or in_ep:
                hit_any.append(t)
                if in_sk and in_ep:
                    hit_double.append(t)
            else:
                missed.append(t)
        return hit_any, hit_double, missed

    req_hit, req_double, req_missed = _coverage(evidenced_req)
    pref_hit, _, pref_missed = _coverage(evidenced_pref)
    prose_hit, _, prose_missed = _coverage(evidenced_prose)

    bullets_exp = sum(1 for ln in (sections.get("experience", "")).splitlines() if ln.strip().startswith("- "))
    bullets_proj = sum(1 for ln in (sections.get("projects", "")).splitlines() if ln.strip().startswith("- "))
    bullets_ach = sum(1 for ln in (sections.get("achievements", "")).splitlines() if ln.strip().startswith("- "))
    skill_words = len(skills_raw.split())
    word_count = len(full_raw.split())
    char_count = len(full_raw)
    missing_sections = [s for s in _SECTION_HEADING_CANON if s.lower() not in full_low]

    cross_entity_issues = find_cross_entity_misattributions(plain_text)

    # Check whether key enterprise impact metrics were retained
    metric_hits = set(m.lower().replace(" ", "") for m in _METRIC_HINT_RE.findall(exp_proj_raw))
    warnings: List[str] = []
    if char_count < 4550 or (bullets_exp + bullets_proj) < 13:
        warnings.append(f"Resume is shorter than ideal 1-page density ({char_count} chars, {bullets_exp} exp + {bullets_proj} proj bullets).")
    if skill_words < 80:
        warnings.append(f"SKILLS section is sparse ({skill_words} words; target ~90-145).")
    if req_missed:
        warnings.append(f"Supported required JD keyword(s) omitted: {', '.join(req_missed[:8])}.")
    if bottom_gap_in is not None and bottom_gap_in > 0.65:
        warnings.append(f"Excessive bottom whitespace ({bottom_gap_in:.2f} in empty; target <= 0.45 in).")
    if cross_entity_issues:
        warnings.append(f"Cross-entity misattribution(s): {'; '.join(cross_entity_issues[:4])}")
    if missing_sections:
        warnings.append(f"Missing required section(s): {', '.join(missing_sections)}.")

    req_cov_pct = round((len(req_hit) / len(evidenced_req)) * 100, 1) if evidenced_req else 100.0
    pref_cov_pct = round((len(pref_hit) / len(evidenced_pref)) * 100, 1) if evidenced_pref else 100.0
    all_ev_total = len(evidenced_req) + len(evidenced_pref) + len(evidenced_prose)
    all_ev_hit = len(req_hit) + len(pref_hit) + len(prose_hit)
    supported_cov_pct = round((all_ev_hit / all_ev_total) * 100, 1) if all_ev_total else 100.0

    # Measure differentiation vs baseline template
    differentiated = True
    if baseline_plain_text:
        norm_new = re.sub(r"\s+", " ", full_low).strip()
        norm_base = re.sub(r"\s+", " ", baseline_plain_text.lower()).strip()
        differentiated = norm_new != norm_base

    return {
        "char_count": char_count,
        "word_count": word_count,
        "skill_words": skill_words,
        "bullets_experience": bullets_exp,
        "bullets_projects": bullets_proj,
        "bullets_achievements": bullets_ach,
        "total_bullets": bullets_exp + bullets_proj + bullets_ach,
        "metric_tokens_in_experience_projects": len(metric_hits),
        "supported_required_coverage_pct": req_cov_pct,
        "supported_preferred_coverage_pct": pref_cov_pct,
        "supported_overall_coverage_pct": supported_cov_pct,
        "required_double_placed_count": len(req_double),
        "missing_supported_required": req_missed,
        "missing_supported_preferred": pref_missed,
        "missing_supported_prose": prose_missed[:10],
        "missing_sections": missing_sections,
        "cross_entity_issues": cross_entity_issues,
        "differentiated_from_baseline": differentiated,
        "page_fill_pct": round(page_fill_pct, 1) if page_fill_pct is not None else None,
        "bottom_gap_in": round(bottom_gap_in, 2) if bottom_gap_in is not None else None,
        "warnings": warnings,
    }

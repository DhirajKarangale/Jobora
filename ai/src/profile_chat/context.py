"""Dynamic, live, unredacted profile context builder for the owner's Profile Chat."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from profile_store.loader import get_all_resume_template_paths, get_master_resume_template_path, load_profile_bundle
from profile_store.models import ProfileBundle
from profile_store.paths import get_profile_root
from profile_store.validator import validate_profile


_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "what", "when", "where", "which", "who",
    "how", "why", "can", "you", "your", "our", "all", "any", "are", "was", "were", "have", "has",
    "had", "will", "would", "could", "should", "into", "about", "please", "update", "edit", "add",
    "remove", "delete", "change", "set", "show", "list", "tell", "give", "find", "check", "profile",
    "file", "json", "make", "also", "just", "now", "currently", "current", "existing", "new", "to",
    "in", "on", "of", "at", "by", "as", "is", "it", "be", "my", "me", "do", "does", "did", "not",
}


def _extract_query_terms(text: str) -> List[str]:
    raw = re.findall(r"[a-zA-Z0-9+#._-]{2,}", (text or "").lower())
    out: List[str] = []
    seen: set[str] = set()
    for t in raw:
        if t in _STOP or len(t) < 2:
            continue
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:24]


def _dump_compact(obj: Any, max_chars: int = 3500) -> str:
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if len(txt) <= max_chars:
        return txt
    return txt[:max_chars] + "... [truncated]"


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _match_score(obj: Any, terms: List[str]) -> int:
    if not terms:
        return 0
    blob = json.dumps(obj, ensure_ascii=False).lower()
    return sum(1 for t in terms if t in blob)


def _rank_matches(items: List[Any], terms: List[str]) -> List[Any]:
    scored = [(idx, _match_score(item, terms), item) for idx, item in enumerate(items)]
    matched = [x for x in scored if x[1] > 0]
    matched.sort(key=lambda x: (-x[1], x[0]))
    return [x[2] for x in matched]


def build_profile_chat_context(
    user_message: str,
    *,
    history: Optional[List[Dict[str, Any]]] = None,
    created_resumes: Optional[List[Dict[str, Any]]] = None,
    bundle: Optional[ProfileBundle] = None,
) -> Tuple[str, str, List[str]]:
    """
    Build a concise, accurate, live context string for the LLM covering every profile file.
    Includes recent history terms so follow-ups ("update its tech stack") resolve exact records.
    Returns (context_text, profile_hash, loaded_full_files).
    """
    b = bundle or load_profile_bundle()
    root = get_profile_root()
    history_tail = " ".join(
        str(m.get("content") or "")[:300]
        for m in (history or [])[-2:]
    )
    combined_query = f"{user_message or ''} {history_tail}".strip()
    q_low = combined_query.lower()
    terms = _extract_query_terms(user_message)
    if len(terms) < 3 and history_tail:
        for t in _extract_query_terms(history_tail):
            if t not in terms:
                terms.append(t)
        terms = terms[:24]
    loaded_sections: List[str] = []

    sections: List[str] = []
    health = validate_profile()

    # 1. File inventory & health summary
    tpl_paths = get_all_resume_template_paths(b)
    master_path = get_master_resume_template_path(b)
    tpl_list = [
        {
            "path": master_path.relative_to(root).as_posix(),
            "role": "master_template",
            "bytes": master_path.stat().st_size if master_path.is_file() else 0,
        }
    ]
    for tid, tp in tpl_paths.items():
        if tp.is_file():
            tpl_list.append(
                {
                    "path": tp.relative_to(root).as_posix(),
                    "track": tid,
                    "bytes": tp.stat().st_size,
                }
            )

    summary_file = root / "generated" / "profile_summary.md"
    sections.append(
        "LIVE PROFILE OVERVIEW:\n"
        f"- profile_hash: {b.profile_hash}\n"
        f"- health_ok: {health.get('ok')} | errors: {len(health.get('errors') or [])} | warnings: {len(health.get('warnings') or [])}\n"
        f"- generated/profile_summary.md exists: {summary_file.is_file()}\n"
        f"- resume_templates: {json.dumps(tpl_list)}\n"
        f"- created_resumes_count: {len(created_resumes or [])}\n"
        + (f"- validation_errors: {json.dumps((health.get('errors') or [])[:8])}\n" if health.get("errors") else "")
        + (f"- validation_warnings: {json.dumps((health.get('warnings') or [])[:8])}\n" if health.get("warnings") else "")
    )

    # 2. Always include small authoritative files IN FULL (zero redaction — owner's own workspace)
    for rel, max_c in (
        ("core/identity.json", 5000),
        ("core/private.json", 5000),
        ("core/preferences.json", 3000),
        ("core/education.json", 2500),
        ("rules/workflow_policies.json", 2800),
        ("rules/communication_rules.json", 6000),
        ("rules/resume_layout_rules.json", 5000),
    ):
        data = _read_json(root / rel)
        sections.append(f"FILE {rel} (FULL):\n{_dump_compact(data, max_c)}")
        loaded_sections.append(rel)

    # 3. Always include compact structured indexes of large files
    exp_doc = _read_json(root / "core/experience.json")
    exp_index = [
        {
            "id": r.get("id"),
            "company": r.get("company"),
            "base_title": r.get("base_title"),
            "employment_type": r.get("employment_type"),
            "is_current": r.get("is_current"),
            "start_date": r.get("start_date"),
            "end_date": r.get("end_date"),
            "location": r.get("location"),
            "systems": [
                {"id": s.get("id"), "name": s.get("name"), "bullet_count": len(s.get("bullets") or []), "evidence_count": len(s.get("evidence_blocks") or [])}
                for s in (r.get("systems") or [])
            ],
        }
        for r in (exp_doc.get("roles") or [])
    ]
    sections.append(f"INDEX core/experience.json:\n{_dump_compact(exp_index, 3000)}")

    proj_doc = _read_json(root / "core/projects.json")
    proj_index = [
        {
            "id": p.get("id"),
            "title": p.get("title"),
            "year": p.get("year"),
            "priority": p.get("priority"),
            "primary_url": (p.get("urls") or {}).get(p.get("primary_url_key") or "", ""),
            "default_tech_stack": p.get("default_tech_stack"),
            "track_tags": p.get("track_tags"),
            "highlight_ids": [h.get("id") for h in (p.get("highlights") or [])],
            "summary": (p.get("summary") or "")[:180],
        }
        for p in (proj_doc.get("projects") or [])
    ]
    sections.append(f"INDEX core/projects.json:\n{_dump_compact(proj_index, 4000)}")

    ach_doc = _read_json(root / "core/achievements.json")
    sections.append(
        f"INDEX core/achievements.json (metrics + highlights + items):\n"
        f"superseded_metrics: {json.dumps(ach_doc.get('superseded_metrics') or [])}\n"
        f"metrics: {_dump_compact(ach_doc.get('metrics') or {}, 3000)}\n"
        f"signature_highlights: {json.dumps(ach_doc.get('signature_highlights') or [])}\n"
        f"items: {_dump_compact([{'id': it.get('id'), 'kind': it.get('kind'), 'title': it.get('title'), 'year': it.get('year'), 'issuer': it.get('issuer'), 'text': (it.get('text') or '')[:180], 'resume_include': it.get('resume_include'), 'email_include': it.get('email_include')} for it in (ach_doc.get('items') or [])], 4000)}"
    )

    skills_doc = _read_json(root / "core/skills.json")
    skills_index = {
        "categories": [{"id": c.get("id"), "title": c.get("title"), "line_count": len(c.get("lines") or [])} for c in (skills_doc.get("categories") or [])],
        "owned_skill_count": len(skills_doc.get("owned_skills") or []),
        "known_non_owned_skills": skills_doc.get("known_non_owned_skills") or [],
        "jd_skill_catalog_count": len(skills_doc.get("jd_skill_catalog") or []),
    }
    sections.append(f"INDEX core/skills.json:\n{_dump_compact(skills_index, 2500)}")

    tracks_doc = _read_json(root / "rules/tracks.json")
    tracks_index = {
        "fallback_track": tracks_doc.get("fallback_track"),
        "tracks": {
            tid: {
                "display_name": spec.get("display_name"),
                "priority": spec.get("priority"),
                "resume_template": spec.get("resume_template"),
                "default_headline": spec.get("default_headline"),
                "allow_contract": spec.get("allow_contract"),
                "default_proof_link_ids": spec.get("default_proof_link_ids"),
                "preferred_projects": spec.get("preferred_projects"),
            }
            for tid, spec in (tracks_doc.get("tracks") or {}).items()
        },
    }
    sections.append(f"INDEX rules/tracks.json:\n{_dump_compact(tracks_index, 2500)}")

    jr_doc = _read_json(root / "rules/job_rules.json")
    jr_ps = jr_doc.get("portal_search") or {}
    jr_index = {
        "experience_policy": jr_doc.get("experience_policy"),
        "expected_ctc": jr_ps.get("expected_ctc"),
        "cutshort_min_salary_inr": (jr_ps.get("cutshort") or {}).get("min_salary_inr"),
        "naukri_ctc_filters": (jr_ps.get("naukri") or {}).get("ctc_filters"),
        "blacklisted_companies": jr_doc.get("blacklisted_companies"),
        "seniority_hard_reject": jr_doc.get("seniority_hard_reject"),
        "core_skill_match_min_ratio": jr_doc.get("core_skill_match_min_ratio"),
        "employment_type_catalog_keys": list((jr_doc.get("employment_type_catalog") or {}).keys()),
    }
    sections.append(f"INDEX rules/job_rules.json:\n{_dump_compact(jr_index, 3000)}")

    aar_doc = _read_json(root / "rules/auto_apply_rules.json")
    aar_index = {
        "unmatched_policy": aar_doc.get("unmatched_policy"),
        "rule_count": len(aar_doc.get("rules") or []),
        "rules_summary": [
            {"id": r.get("id"), "category": r.get("category"), "policy": r.get("verification_policy")}
            for r in (aar_doc.get("rules") or [])
        ],
    }
    sections.append(f"INDEX rules/auto_apply_rules.json:\n{_dump_compact(aar_index, 3000)}")

    # 4. Dynamic targeted FULL details based on user intent and entity matching
    def wants(*kws: str) -> bool:
        return any(k in q_low for k in kws)

    # Experience details
    all_roles = exp_doc.get("roles") or []
    ranked_roles = _rank_matches(all_roles, terms)
    if wants("experience", "role", "job", "company", "employer", "bullet", "system", "intern", "work history", "career", "evidence", "currently employed", "resign") or any(
        _match_score({"c": r.get("company"), "t": r.get("base_title"), "id": r.get("id")}, terms) > 0
        for r in all_roles
    ):
        payload = ranked_roles[:3] if (ranked_roles and len(ranked_roles) < len(all_roles)) else all_roles
        sections.append(f"DETAILED core/experience.json (roles):\n{_dump_compact(payload, 10000)}")
        loaded_sections.append("core/experience.json")

    # Projects details
    all_projs = proj_doc.get("projects") or []
    ranked_projs = _rank_matches(all_projs, terms)
    if wants("project", "portfolio", "repo", "github", "highlight", "proof", "pitch", "demo", "live url", "tech stack") or any(
        _match_score({"id": p.get("id"), "t": p.get("title"), "s": p.get("default_tech_stack")}, terms) > 0
        for p in all_projs
    ):
        if ranked_projs:
            sections.append(f"DETAILED core/projects.json (ranked matching projects):\n{_dump_compact(ranked_projs[:4], 10000)}")
        else:
            sections.append(f"DETAILED core/projects.json (all compact):\n{_dump_compact(all_projs, 10000)}")
        loaded_sections.append("core/projects.json")

    # Skills details (ranked owned/non-owned/categories/aliases/synonyms/catalog)
    matched_owned = _rank_matches(skills_doc.get("owned_skills") or [], terms)
    matched_cats = _rank_matches(skills_doc.get("categories") or [], terms)
    matched_aliases = {
        k: v for k, v in (skills_doc.get("skill_aliases") or {}).items()
        if any(t in k.lower() or any(t in str(a).lower() for a in (v or [])) for t in terms)
    }
    matched_synonyms = {
        k: v for k, v in (skills_doc.get("strict_synonyms") or {}).items()
        if any(t in k.lower() or any(t in str(a).lower() for a in (v or [])) for t in terms)
    }
    matched_catalog = _rank_matches(skills_doc.get("jd_skill_catalog") or [], terms)
    if wants("skill", "tech", "stack", "language", "framework", "alias", "synonym", "non-owned", "non owned", "don't know", "do i know", "catalog") or matched_owned or matched_aliases:
        skill_slice: Dict[str, Any] = {
            "sample_owned_skill_schema": (skills_doc.get("owned_skills") or [{}])[0],
            "matching_owned_skills": matched_owned[:20] if matched_owned else (skills_doc.get("owned_skills") or [])[:20],
            "matching_categories": matched_cats[:5] if matched_cats else [
                {"id": c.get("id"), "title": c.get("title"), "lines": c.get("lines")}
                for c in (skills_doc.get("categories") or [])
            ],
            "known_non_owned_skills": skills_doc.get("known_non_owned_skills") or [],
            "matching_skill_aliases": dict(list(matched_aliases.items())[:15]),
            "matching_strict_synonyms": dict(list(matched_synonyms.items())[:10]),
            "matching_jd_skill_catalog": matched_catalog[:15],
        }
        sections.append(f"DETAILED core/skills.json (filtered slice):\n{_dump_compact(skill_slice, 9000)}")
        loaded_sections.append("core/skills.json")

    # Achievements full
    if wants("achievement", "metric", "award", "cert", "certification", "hackathon", "open source", "oss", "superseded", "highlight", "rating", "rank"):
        sections.append(f"FILE core/achievements.json (FULL):\n{_dump_compact(ach_doc, 10000)}")
        loaded_sections.append("core/achievements.json")

    # Job rules full
    if wants("job rule", "job_rule", "filter", "blacklist", "blocked", "expected ctc", "salary", "ctc", "lpa", "compensation", "seniority", "domain", "triage", "classifier", "portal", "cutshort", "naukri", "linkedin", "instahyre", "wellfound", "location catalog"):
        sections.append(f"FILE rules/job_rules.json (FULL):\n{_dump_compact(jr_doc, 10000)}")
        loaded_sections.append("rules/job_rules.json")

    # Tracks full
    if wants("track", "headline", "fallback", "priority", "template path", "proof link") or any(
        tid.lower() in q_low or str(spec.get("display_name") or "").lower() in q_low
        for tid, spec in (tracks_doc.get("tracks") or {}).items()
    ):
        sections.append(f"FILE rules/tracks.json (FULL):\n{_dump_compact(tracks_doc, 9000)}")
        loaded_sections.append("rules/tracks.json")

    # Auto-apply rules matched
    if wants("auto-apply", "auto apply", "auto_apply", "form", "application question", "regex", "unmatched", "notice", "immediate", "serving", "last working day", "lwd", "relocat", "salary", "ctc"):
        all_aar = aar_doc.get("rules") or []
        matched_aar = _rank_matches(all_aar, terms)
        sections.append(
            f"DETAILED rules/auto_apply_rules.json:\n"
            f"unmatched_policy: {aar_doc.get('unmatched_policy')}\n"
            f"rules: {_dump_compact(matched_aar[:15] if matched_aar else all_aar[:12], 8000)}"
        )
        loaded_sections.append("rules/auto_apply_rules.json")

    # Resume creation markdown rules
    if wants("resume creation", "resume_creation", "latex rule", "lualatex", "formatting guide", "writing rule"):
        md_path = root / "rules" / "resume_creation_rules.md"
        if md_path.is_file():
            sections.append(f"FILE rules/resume_creation_rules.md:\n{md_path.read_text(encoding='utf-8')[:6000]}")
            loaded_sections.append("rules/resume_creation_rules.md")

    # Resume templates (.tex) — include full content for targeted template(s) so bottom sections aren't truncated
    if wants("template", ".tex", "latex", "tex", "master_template", "preamble", "margin", "font", "resume"):
        for tp in [master_path, *tpl_paths.values()]:
            rel = tp.relative_to(root).as_posix()
            stem = tp.stem.lower()
            if not tp.is_file():
                continue
            targeted = stem in q_low or "master" in q_low or "all template" in q_low or "all resume" in q_low
            if targeted or (wants("template", ".tex", "latex", "tex", "preamble", "margin", "font") and len(tpl_paths) <= 4):
                sections.append(f"FILE {rel} (FULL):\n{tp.read_text(encoding='utf-8')[:12000]}")
                loaded_sections.append(rel)

    # Created resumes on disk + DB links
    if created_resumes is not None and (wants("resume", "pdf", "generated", "created", "download", "external", "pipeline") or len(created_resumes) <= 15):
        compact_resumes = [
            {
                "fileName": r.get("fileName"),
                "relativePath": r.get("relativePath"),
                "category": r.get("category"),
                "sizeBytes": r.get("sizeBytes"),
                "updatedAt": r.get("updatedAt"),
                "isReferenced": r.get("isReferenced"),
                "linkedJob": {
                    "id": (r.get("linkedJob") or {}).get("id"),
                    "company": (r.get("linkedJob") or {}).get("company"),
                    "role": (r.get("linkedJob") or {}).get("role"),
                    "status": (r.get("linkedJob") or {}).get("status"),
                    "fitResume": (r.get("linkedJob") or {}).get("fitResume"),
                } if r.get("linkedJob") else None,
                "linkedWorkflow": {
                    "id": (r.get("linkedWorkflow") or {}).get("id"),
                    "title": (r.get("linkedWorkflow") or {}).get("title"),
                    "company": (r.get("linkedWorkflow") or {}).get("company"),
                    "role": (r.get("linkedWorkflow") or {}).get("role"),
                    "selectedProfile": (r.get("linkedWorkflow") or {}).get("selectedProfile"),
                    "finalMatchScore": (r.get("linkedWorkflow") or {}).get("finalMatchScore"),
                    "status": (r.get("linkedWorkflow") or {}).get("status"),
                } if r.get("linkedWorkflow") else None,
            }
            for r in (created_resumes[:40] if wants("resume", "pdf", "generated", "created") else created_resumes[:10])
        ]
        sections.append(f"LIVE CREATED RESUMES (ai/resumes/ + DB links):\n{_dump_compact(compact_resumes, 7000)}")
        loaded_sections.append("ai/resumes")

    # Manifest / README if asked
    if wants("manifest", "readme", "schema", "structure", "architecture"):
        mf = _read_json(root / "manifest.json")
        sections.append(f"FILE manifest.json:\n{_dump_compact(mf, 2500)}")
        loaded_sections.append("manifest.json")

    return "\n\n---\n\n".join(sections), b.profile_hash, sorted(set(loaded_sections))

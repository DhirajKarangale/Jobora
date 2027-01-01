"""Verified evidence-block selector and zero-token outreach pitch generator backed by `profile_store`."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from profile_store import load_profile_bundle
from shared.resume_analysis import _term_present_in


def load_evidence_library(path: Optional[str] = None) -> Dict[str, Any]:
    """Assemble the evidence library dynamically from `profile/core/{experience,projects,achievements}.json`."""
    bundle = load_profile_bundle()

    infosys_blocks: List[Dict[str, Any]] = []
    saral_blocks: List[Dict[str, Any]] = []
    for role in bundle.experience.roles:
        for sys_item in role.systems:
            for eb in sys_item.evidence_blocks:
                metrics_display = [
                    bundle.achievements.metrics[mk].display
                    for mk in eb.metric_refs
                    if mk in bundle.achievements.metrics
                ]
                entry = {
                    "id": eb.id,
                    "system": eb.system,
                    "parent_system": sys_item.name,
                    "lenses": list(eb.lenses),
                    "skills": list(eb.skills),
                    "metrics": metrics_display,
                    "text": eb.text,
                }
                if role.is_internship:
                    saral_blocks.append(entry)
                else:
                    infosys_blocks.append(entry)

    proof_links: List[Dict[str, Any]] = []
    for proj in sorted(bundle.projects.projects, key=lambda p: p.priority):
        if proj.proof_pitch and proj.urls:
            url = proj.urls.get(proj.primary_url_key) or next(iter(proj.urls.values()))
            proof_links.append({
                "id": proj.id,
                "name": proj.proof_name or proj.title,
                "url": url,
                "tags": list(proj.proof_tags),
                "pitch": proj.proof_pitch,
            })

    return {
        "version": bundle.manifest.get("schema_version", "1.0.0"),
        "template_style": bundle.resume_layout_rules.template_style,
        "canonical_phone": bundle.identity.phone.display_hyphenated,
        "recommended_section_order": list(bundle.resume_layout_rules.recommended_section_order),
        "signature_highlights": list(bundle.achievements.signature_highlights),
        "infosys_blocks": infosys_blocks,
        "saral_blocks": saral_blocks,
        "proof_links": proof_links,
    }


def _infer_active_lenses(job_info: Dict[str, Any]) -> Tuple[set[str], str, float]:
    role = str(job_info.get("role") or "").lower()
    domain = str(job_info.get("domain") or "").lower()
    skills_str = " ".join(
        str(x)
        for field_name in ("required_core_skills", "preferred_skills", "secondary_skills")
        for x in (job_info.get(field_name) or [])
    ).lower()
    resp_str = " ".join(str(x) for x in (job_info.get("responsibilities") or [])).lower()
    desc_excerpt = str(job_info.get("description_text") or "")[:1800].lower()
    blob = f"{role} {domain} {skills_str} {resp_str} {desc_excerpt}"

    raw_cat = str(
        job_info.get("role_category")
        or (job_info.get("structured_data") or {}).get("role_category")
        or job_info.get("fit_resume")
        or ""
    ).strip()

    lenses: set[str] = set()
    if raw_cat == "AI" or any(k in blob for k in ("llm", "genai", "agent", "rag", "ai engineer", "langgraph", "mcp", "ocr", "nlp")):
        lenses.update({"ai_agentic", "rag_evals"})
    if raw_cat == "Java" or any(k in blob for k in ("java", "spring", "grpc", "microservice", "distributed", "backend")):
        lenses.add("backend_distributed")
    if raw_cat == "MERN" or any(k in blob for k in ("react", "next.js", "frontend", "front-end", "typescript", "ui", "tailwind", "javascript")):
        lenses.add("frontend_ui")
    if any(k in blob for k in ("full-stack", "full stack", "fullstack", "mern", "node.js", "express")):
        lenses.add("fullstack")
    if any(k in blob for k in ("sql", "postgres", "mysql", "database", "data", "indexing", "query", "analytics")):
        lenses.add("data_sql")
    if any(k in blob for k in ("aws", "gcp", "cloud", "docker", "kubernetes", "ci/cd", "jenkins", "platform", "devops")):
        lenses.add("cloud_platform")
    if not lenses:
        lenses.add("backend_distributed")

    req_min = job_info.get("required_min_exp_years")
    try:
        req_min_f = float(req_min) if req_min is not None else 0.0
    except (TypeError, ValueError):
        req_min_f = 0.0
    return lenses, blob, req_min_f


def select_evidence_blocks(
    job_info: Dict[str, Any],
    *,
    max_infosys: int = 10,
    library: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deterministically rank verified evidence blocks with system diversity for a target JD."""
    bundle = load_profile_bundle()
    lib = library or load_evidence_library()
    lenses, blob, req_min_f = _infer_active_lenses(job_info)

    req_skills = [str(s).strip() for s in (job_info.get("required_core_skills") or []) if str(s).strip()]
    pref_skills = [str(s).strip() for s in (job_info.get("preferred_skills") or []) if str(s).strip()]
    sec_skills = [str(s).strip() for s in (job_info.get("secondary_skills") or []) if str(s).strip()]

    def _score_block(blk: Dict[str, Any]) -> Tuple[float, int, str]:
        score = 0.0
        blk_lenses = set(blk.get("lenses") or [])
        score += len(blk_lenses & lenses) * 2.5

        blk_skills = [str(s).lower() for s in (blk.get("skills") or [])]
        for rs in req_skills:
            if any(_term_present_in(rs.lower(), bs, rs) or _term_present_in(bs, rs.lower(), bs) for bs in blk_skills):
                score += 4.0
        for ps in pref_skills:
            if any(_term_present_in(ps.lower(), bs, ps) or _term_present_in(bs, ps.lower(), bs) for bs in blk_skills):
                score += 2.0
        for ss in sec_skills:
            if any(_term_present_in(ss.lower(), bs, ss) or _term_present_in(bs, ss.lower(), bs) for bs in blk_skills):
                score += 1.0
        for bs in blk_skills:
            if _term_present_in(blob, bs, blob):
                score += 1.0

        metric_count = len(blk.get("metrics") or [])
        score += metric_count * 1.4
        return (round(score, 2), metric_count, str(blk.get("id") or ""))

    ranked_infosys = sorted(
        list(lib.get("infosys_blocks") or []),
        key=_score_block,
        reverse=True,
    )
    target_count = max(8, min(12, max_infosys))

    # Diversity-first pass: pick the top-scoring block from each distinct enterprise system first
    # so one multi-block system (e.g. DB Wiki) never crowds out UDE, Transcript-to-PDD,
    # Java Microservices, React MFEs, or pdf-ppt-export-react.
    selected_infosys: List[Dict[str, Any]] = []
    selected_ids: set[str] = set()
    seen_systems: set[str] = set()
    for blk in ranked_infosys:
        sys_key = str(blk.get("system") or "").strip().lower()
        if sys_key and sys_key not in seen_systems:
            selected_infosys.append(blk)
            selected_ids.add(blk["id"])
            seen_systems.add(sys_key)
        if len(selected_infosys) >= target_count:
            break

    # Fill remaining capacity strictly by highest relevance score
    for blk in ranked_infosys:
        if len(selected_infosys) >= target_count:
            break
        if blk["id"] not in selected_ids:
            selected_infosys.append(blk)
            selected_ids.add(blk["id"])

    # Guarantee strong quantified proof density (>= 4 metric-bearing blocks when available)
    cur_metrics = sum(1 for b in selected_infosys if b.get("metrics"))
    if cur_metrics < 4:
        for cand in ranked_infosys:
            if cand["id"] in selected_ids or not cand.get("metrics"):
                continue
            # Swap out the lowest-scoring non-metric block at the tail
            replace_idx = next(
                (i for i in range(len(selected_infosys) - 1, -1, -1) if not selected_infosys[i].get("metrics")),
                None,
            )
            if replace_idx is None:
                break
            selected_ids.discard(selected_infosys[replace_idx]["id"])
            selected_infosys[replace_idx] = cand
            selected_ids.add(cand["id"])
            cur_metrics += 1
            if cur_metrics >= 4:
                break

    intern_pol = bundle.resume_layout_rules.internship_inclusion_policy
    include_saral = (
        req_min_f >= intern_pol.min_jd_years
        or bool(lenses & {"frontend_ui", "fullstack"})
        or any(k in blob for k in intern_pol.keywords)
    )

    proof_scored: List[Tuple[int, Dict[str, Any]]] = []
    for pl in (lib.get("proof_links") or []):
        hits = sum(2 for tag in (pl.get("tags") or []) if tag.lower() in blob)
        proof_scored.append((hits, pl))
    proof_scored.sort(key=lambda pair: (-pair[0], pair[1].get("name", "")))
    top_proofs = [pl for _, pl in proof_scored[:2]]

    return {
        "template_style": lib.get("template_style", "focused_curated_v2"),
        "canonical_phone": lib.get("canonical_phone", bundle.identity.phone.display_hyphenated),
        "recommended_section_order": list(lib.get("recommended_section_order")),
        "selected_infosys_blocks": selected_infosys,
        "include_saral": include_saral,
        "saral_blocks": list(lib.get("saral_blocks") or []) if include_saral else [],
        "top_proof_links": top_proofs,
        "active_lenses": sorted(lenses),
    }


def build_outreach_pitch(
    job_info: Dict[str, Any],
    *,
    evidence_selection: Optional[Dict[str, Any]] = None,
) -> str:
    """Zero-token deterministic 2-3 sentence outreach note built strictly from verified profile blocks."""
    bundle = load_profile_bundle()
    role = str(job_info.get("role") or "Software Engineer").strip()
    company = str(job_info.get("company") or "your team").strip()
    sel = evidence_selection or select_evidence_blocks(job_info)
    top_blocks = sel.get("selected_infosys_blocks") or []
    seen_sys = set()
    chosen_hooks: List[str] = []
    for blk in top_blocks:
        sys_name = str(blk.get("system") or "")
        if sys_name not in seen_sys:
            seen_sys.add(sys_name)
            chosen_hooks.append(blk["text"].replace("**", ""))
        if len(chosen_hooks) >= 2:
            break
    hook = " ".join(chosen_hooks) if chosen_hooks else bundle.identity.summary.short_neutral
    creds = [h for h in bundle.achievements.signature_highlights[:2]]
    cred_line = (" Highlights: " + "; ".join(creds) + ".") if creds else ""
    top_proofs = sel.get("top_proof_links") or []
    lead_proof = top_proofs[0] if top_proofs else None
    link_line = (
        f" Relevant proof: {lead_proof['name']} ({lead_proof['url']}) — {lead_proof['pitch']}."
        if lead_proof
        else ""
    )
    company_phrase = f"at {company}" if company.lower() not in ("company", "your team", "") else "with your team"
    return f"Hi — I am applying for the {role} role {company_phrase}. {hook}{cred_line}{link_line}"

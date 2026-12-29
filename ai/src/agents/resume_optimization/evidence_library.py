"""Verified evidence-block selector and zero-token outreach pitch generator."""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from shared.resume_analysis import _term_present_in

_CONFIG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "config"))
EVIDENCE_LIBRARY_PATH = os.path.join(_CONFIG_DIR, "evidence_library.json")


@lru_cache(maxsize=1)
def load_evidence_library(path: str = EVIDENCE_LIBRARY_PATH) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _infer_active_lenses(job_info: Dict[str, Any]) -> Tuple[set[str], str, float]:
    role = str(job_info.get("role") or "").lower()
    domain = str(job_info.get("domain") or "").lower()
    skills_str = " ".join(
        str(x)
        for field_name in ("required_core_skills", "preferred_skills", "secondary_skills")
        for x in (job_info.get(field_name) or [])
    ).lower()
    resp_str = " ".join(str(x) for x in (job_info.get("responsibilities") or [])).lower()
    blob = f"{role} {domain} {skills_str} {resp_str}"

    raw_cat = str(
        job_info.get("role_category")
        or (job_info.get("structured_data") or {}).get("role_category")
        or job_info.get("fit_resume")
        or ""
    ).strip()

    lenses: set[str] = set()
    if raw_cat == "AI" or any(k in blob for k in ("llm", "genai", "agent", "rag", "ai engineer", "langgraph", "mcp", "ocr")):
        lenses.update({"ai_agentic", "rag_evals"})
    if raw_cat == "Java" or any(k in blob for k in ("java", "spring", "grpc", "microservice", "distributed", "backend")):
        lenses.add("backend_distributed")
    if raw_cat == "MERN" or any(k in blob for k in ("react", "next.js", "frontend", "front-end", "typescript", "ui", "tailwind")):
        lenses.add("frontend_ui")
    if any(k in blob for k in ("full-stack", "full stack", "fullstack", "mern", "node.js", "express")):
        lenses.add("fullstack")
    if any(k in blob for k in ("sql", "postgres", "mysql", "database", "data", "indexing", "query")):
        lenses.add("data_sql")
    if any(k in blob for k in ("aws", "gcp", "cloud", "docker", "kubernetes", "ci/cd", "jenkins", "platform")):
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
    max_infosys: int = 8,
    library: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deterministically rank verified Infosys/Saral evidence blocks and proof links for a target JD."""
    lib = library or load_evidence_library()
    lenses, blob, req_min_f = _infer_active_lenses(job_info)

    req_skills = [str(s).strip() for s in (job_info.get("required_core_skills") or []) if str(s).strip()]
    pref_skills = [str(s).strip() for s in (job_info.get("preferred_skills") or []) if str(s).strip()]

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
        for bs in blk_skills:
            if _term_present_in(blob, bs, blob):
                score += 1.0

        # Strongly favor quantified metric-bearing proof blocks
        metric_count = len(blk.get("metrics") or [])
        score += metric_count * 1.2
        return (round(score, 2), metric_count, str(blk.get("id") or ""))

    ranked_infosys = sorted(
        list(lib.get("infosys_blocks") or []),
        key=_score_block,
        reverse=True,
    )
    selected_infosys = ranked_infosys[:max(6, min(10, max_infosys))]

    # Ensure at least 3 quantified metric blocks are retained whenever available
    selected_ids = {b["id"] for b in selected_infosys}
    cur_metrics = sum(len(b.get("metrics") or []) for b in selected_infosys)
    if cur_metrics < 3:
        for cand in ranked_infosys[len(selected_infosys):]:
            if cand.get("metrics") and cand["id"] not in selected_ids:
                selected_infosys[-1] = cand
                selected_ids.add(cand["id"])
                cur_metrics = sum(len(b.get("metrics") or []) for b in selected_infosys)
                if cur_metrics >= 3:
                    break

    # Include Saral Group internship visibly whenever YOE >= 2y or frontend/full-stack/Node/OAuth signals apply
    include_saral = (
        req_min_f >= 2.0
        or bool(lenses & {"frontend_ui", "fullstack"})
        or any(k in blob for k in ("oauth", "websocket", "node.js", "nodejs", "jwt", "session"))
    )

    proof_scored: List[Tuple[int, Dict[str, Any]]] = []
    for pl in (lib.get("proof_links") or []):
        hits = sum(2 for tag in (pl.get("tags") or []) if tag.lower() in blob)
        proof_scored.append((hits, pl))
    proof_scored.sort(key=lambda pair: (-pair[0], pair[1].get("name", "")))
    top_proofs = [pl for _, pl in proof_scored[:2]]

    return {
        "template_style": lib.get("template_style", "focused_curated_v2"),
        "canonical_phone": lib.get("canonical_phone", "+91-7620320595"),
        "recommended_section_order": list(
            lib.get("recommended_section_order")
            or ["SKILLS", "WORK EXPERIENCE", "PROJECTS", "ACHIEVEMENTS", "EDUCATION"]
        ),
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
    """Zero-token deterministic 2-3 sentence recruiter/hiring-manager outreach note."""
    role = str(job_info.get("role") or "Software Engineer").strip()
    company = str(job_info.get("company") or "your team").strip()
    sel = evidence_selection or select_evidence_blocks(job_info)
    lenses = set(sel.get("active_lenses") or [])
    top_proofs = sel.get("top_proof_links") or []
    lead_proof = top_proofs[0] if top_proofs else None

    if lenses & {"ai_agentic", "rag_evals"}:
        hook = (
            "At Infosys, I architected DB Wiki (LangGraph NL2SQL over 2,500+ tables, cutting latency 40% and token cost 50%) "
            "and Universal Document Extraction (Google Buildathon Winner, 80% faster IDP)."
        )
        cred = "I am also Claude Certified (Architect & Developer) and was selected 1 of 100 globally for Anthropic Push to Prod 2026."
    elif "frontend_ui" in lenses:
        hook = (
            "At Infosys, I own React 18/TypeScript Micro-Frontends (Module Federation) and built pdf-ppt-export-react "
            "(1.1K+ npm downloads, adopted across 7+ enterprise projects by 3 teams)."
        )
        cred = "Previously, I built real-time React + Node.js OAuth/WebSocket features at Saral Group and hold 1.5M+ Play Store downloads."
    else:
        hook = (
            "At Infosys, I build Java 17/21 Spring Boot & gRPC microservices and distributed Redis Streams workers "
            "(boosting peak API throughput 25% via PostgreSQL B-Tree & HikariCP tuning)."
        )
        cred = "I am a LeetCode Knight (2,012 rating, top 2.45%) and HackWithInfy Finalist focused on reliable, scalable backend systems."

    link_line = (
        f" Relevant proof: {lead_proof['name']} ({lead_proof['url']}) — {lead_proof['pitch']}."
        if lead_proof
        else ""
    )
    company_phrase = f"at {company}" if company.lower() not in ("company", "your team", "") else "with your team"
    return f"Hi — I am applying for the {role} role {company_phrase}. {hook} {cred}{link_line}"

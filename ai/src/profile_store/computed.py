"""Derived facts computed deterministically from the centralized `profile/` bundle."""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from profile_store.loader import load_profile_bundle
from profile_store.models import ProfileBundle


def _parse_ym(value: str) -> Tuple[int, int]:
    year_s, mon_s = value.strip().split("-")
    return int(year_s), int(mon_s)


def _inclusive_months(start_ym: str, end_ym: Optional[str], as_of: datetime.date) -> int:
    sy, sm = _parse_ym(start_ym)
    if end_ym:
        ey, em = _parse_ym(end_ym)
    else:
        ey, em = as_of.year, as_of.month
    months = (ey - sy) * 12 + (em - sm) + 1
    return max(0, months)


def compute_experience_summary(
    bundle: Optional[ProfileBundle] = None,
    as_of: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Compute canonical full-time, internship, and weighted effective experience years.

    Matches `test_scoring_v2.py`: primary full-time role (29 months on 2026-12-29, 1.0x)
    + internship role (6 months, 0.5x) = 32 weighted months = 2.67 effective years.
    """
    b = bundle or load_profile_bundle()
    ref_date = as_of or datetime.date.today()

    full_time_months = 0
    internship_months = 0
    effective_months = 0.0
    roles_out: List[Dict[str, Any]] = []

    for role in b.experience.roles:
        end_ym = None if role.is_current else role.end_date
        months = _inclusive_months(role.start_date, end_ym, ref_date)
        weighted = months * float(role.yoe_weight)
        effective_months += weighted
        if role.is_internship:
            internship_months += months
        else:
            full_time_months += months
        roles_out.append({
            "id": role.id,
            "company": role.company,
            "base_title": role.base_title,
            "start": role.start_date,
            "end": end_ym,
            "is_current": role.is_current,
            "is_internship": role.is_internship,
            "months": months,
            "yoe_weight": role.yoe_weight,
            "weighted_months": round(weighted, 2),
        })

    full_time_years = round(full_time_months / 12.0, 2)
    internship_years = round(internship_months / 12.0, 2)
    effective_years = round(effective_months / 12.0, 2)

    return {
        "as_of": ref_date.isoformat(),
        "full_time_months": full_time_months,
        "full_time_years": full_time_years,
        "full_time_years_int": int(full_time_months // 12),
        "additional_months": int(full_time_months % 12),
        "internship_months": internship_months,
        "internship_years": internship_years,
        "effective_months": round(effective_months, 2),
        "effective_years": effective_years,
        "roles": roles_out,
    }


def compute_current_employer(bundle: Optional[ProfileBundle] = None) -> Optional[str]:
    b = bundle or load_profile_bundle()
    for role in b.experience.roles:
        if role.is_current:
            return role.company
    return b.experience.roles[0].company if b.experience.roles else None


def compute_compensation_displays(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    b = bundle or load_profile_bundle()
    cur = b.private.compensation_current
    exp = b.job_rules.portal_search.get("expected_ctc") or {}
    currency = (cur.currency or exp.get("currency") or "INR").upper()
    is_inr = currency == "INR"
    sym = "₹" if is_inr else f"{currency} "

    annual = cur.annual_ctc_inr
    fixed = cur.fixed_inr
    variable = cur.variable_inr

    cur_lpa = round(annual / 100000.0, 2) if (is_inr and annual is not None) else None
    fixed_lpa = round(fixed / 100000.0, 2) if (is_inr and fixed is not None) else None
    var_lpa = round(variable / 100000.0, 2) if (is_inr and variable is not None) else None
    exp_lpa_min = exp.get("lpa_min")
    exp_lpa_max = exp.get("lpa_max")

    breakdown = None
    if is_inr and cur_lpa is not None and fixed_lpa is not None and var_lpa is not None:
        breakdown = f"Total CTC: {sym}{cur_lpa:.2f} LPA | Fixed: {sym}{fixed_lpa:.2f} LPA | Variable: {sym}{var_lpa:.2f} LPA"
    elif annual is not None and fixed is not None and variable is not None:
        breakdown = f"Total: {sym}{annual:,.0f} | Fixed: {sym}{fixed:,.0f} | Variable: {sym}{variable:,.0f}"

    cur_and_exp = None
    if is_inr and cur_lpa is not None and exp_lpa_min is not None:
        exp_lbl = f"{exp_lpa_min}-{exp_lpa_max} LPA" if (exp_lpa_max is not None and exp_lpa_max != exp_lpa_min) else f"{exp_lpa_min} LPA"
        cur_and_exp = f"Current: {cur_lpa:.2f} LPA, Expected: {exp_lbl}"
    elif annual is not None and exp.get("annual_min_inr"):
        cur_and_exp = f"Current: {sym}{annual:,.0f}, Expected: {sym}{exp.get('annual_min_inr'):,.0f}"

    qa_range = None
    if is_inr and exp_lpa_min is not None and exp_lpa_max is not None:
        qa_range = b.communication_rules.qa.expected_ctc_format.format(
            lpa_min=exp_lpa_min,
            lpa_max=exp_lpa_max,
        )
    elif exp.get("display_range_qa"):
        qa_range = str(exp.get("display_range_qa"))

    return {
        "currency": currency,
        "current_lpa": cur_lpa,
        "fixed_lpa": fixed_lpa,
        "variable_lpa": var_lpa,
        "breakdown_display": breakdown,
        "current_and_expected_display": cur_and_exp,
        "expected_qa_display": qa_range,
    }


def compute_owned_skill_index(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    b = bundle or load_profile_bundle()
    canonical_set: Set[str] = set()
    alias_set: Set[str] = set()
    by_token: Dict[str, str] = {}

    for sk in b.skills.owned_skills:
        cl = sk.canonical.lower().strip()
        canonical_set.add(cl)
        alias_set.add(cl)
        by_token[cl] = sk.id
        for al in sk.aliases:
            all_l = al.lower().strip()
            if all_l:
                alias_set.add(all_l)
                by_token.setdefault(all_l, sk.id)

    for canon, aliases in b.skills.skill_aliases.items():
        cl = canon.lower().strip()
        aliases_l = [a.lower().strip() for a in aliases if a.strip()]
        if cl in alias_set or any(a in alias_set for a in aliases_l):
            alias_set.add(cl)
            alias_set.update(aliases_l)

    non_owned = {s.lower().strip() for s in b.skills.known_non_owned_skills if s.strip()}
    conflicts = sorted(canonical_set & non_owned)

    return {
        "canonical": canonical_set,
        "aliases": alias_set,
        "by_token": by_token,
        "non_owned": non_owned,
        "conflicts": conflicts,
    }


def format_email_signature(bundle: Optional[ProfileBundle] = None) -> str:
    b = bundle or load_profile_bundle()
    links_md = []
    for key in b.communication_rules.email.signature_link_order:
        entry = b.identity.links.get(key)
        if entry and entry.include_in_email_signature:
            links_md.append(f"[{entry.label}]({entry.url})")
    return b.communication_rules.email.signature_template.format(
        display_name=b.identity.display_name,
        phone_spaced=b.identity.phone.display_spaced,
        signature_links=" | ".join(links_md),
    )


def format_resume_contact_line(bundle: Optional[ProfileBundle] = None) -> str:
    b = bundle or load_profile_bundle()
    parts = [
        b.identity.phone.display_hyphenated,
        b.identity.email,
    ]
    seen: Set[str] = set()
    ordered_keys = list(b.communication_rules.email.signature_link_order) + list(b.identity.links.keys())
    for key in ordered_keys:
        if key in seen:
            continue
        seen.add(key)
        entry = b.identity.links.get(key)
        if entry and entry.include_in_resume_header:
            parts.append(entry.url)
    return " | ".join(parts)


def is_blacklisted_company(company_name: Optional[str], bundle: Optional[ProfileBundle] = None) -> bool:
    import re
    if not company_name:
        return False
    b = bundle or load_profile_bundle()
    normalized = re.sub(r"[-_]", " ", str(company_name).lower()).strip()
    for entry in b.job_rules.blacklisted_companies:
        candidates = [entry.name, *entry.aliases]
        for alias in candidates:
            clean = alias.lower().strip()
            if not clean:
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(clean)}(?![a-z0-9])", normalized, re.IGNORECASE):
                return True
    return False


def expand_city_aliases(terms: List[str], bundle: Optional[ProfileBundle] = None) -> List[str]:
    b = bundle or load_profile_bundle()
    alias_map = (b.job_rules.location_catalog.city_aliases if b.job_rules.location_catalog else None) or {}
    out: List[str] = []
    seen: Set[str] = set()
    for raw in terms:
        t = (raw or "").strip().lower()
        if not t:
            continue
        if t not in seen:
            seen.add(t)
            out.append(t)
        for al in alias_map.get(t, []):
            al_c = al.strip().lower()
            if al_c and al_c not in seen:
                seen.add(al_c)
                out.append(al_c)
    return out


def get_employment_type_policy(
    bundle: Optional[ProfileBundle] = None,
    track: Optional[str] = None,
) -> Dict[str, Any]:
    """Return dynamic allowed/disallowed employment types derived from `preferences` + `job_rules` + `tracks`."""
    b = bundle or load_profile_bundle()
    catalog = b.job_rules.employment_type_catalog or {}
    allowed_names: Set[str] = {t.strip().lower() for t in b.preferences.employment_types if t.strip()}
    allow_contract_for_track = False
    if track and track in b.tracks.tracks:
        allow_contract_for_track = bool(b.tracks.tracks[track].allow_contract)
    elif track is None:
        allow_contract_for_track = any(bool(sp.allow_contract) for sp in b.tracks.tracks.values())

    allowed_types: List[str] = []
    allowed_aliases: Set[str] = set()
    disallowed_types: Dict[str, Dict[str, Any]] = {}
    contract_relaxed_types: Dict[str, Dict[str, Any]] = {}

    for canonical, spec in catalog.items():
        c_low = canonical.strip().lower()
        aliases_l = {a.strip().lower() for a in spec.aliases if a.strip()} | {c_low}
        is_allowed = c_low in allowed_names or bool(aliases_l & allowed_names)
        if is_allowed:
            allowed_types.append(canonical)
            allowed_aliases.update(aliases_l)
        elif spec.category == "contract" and allow_contract_for_track:
            contract_relaxed_types[canonical] = {
                "category": spec.category,
                "aliases": sorted(aliases_l),
                "selection_prob_multiplier": spec.selection_prob_multiplier if spec.selection_prob_multiplier is not None else 0.9,
            }
        else:
            disallowed_types[canonical] = {
                "category": spec.category,
                "aliases": sorted(aliases_l),
                "selection_prob_multiplier": spec.selection_prob_multiplier if spec.selection_prob_multiplier is not None else 0.5,
            }

    return {
        "allowed_types": allowed_types or list(b.preferences.employment_types),
        "allowed_aliases": sorted(allowed_aliases | allowed_names),
        "disallowed_types": disallowed_types,
        "contract_relaxed_types": contract_relaxed_types,
        "allow_contract_for_track": allow_contract_for_track,
    }


def compute_education_summary(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    b = bundle or load_profile_bundle()
    entries = sorted(b.education.entries, key=lambda e: e.end_date or "", reverse=True)
    latest = entries[0] if entries else None
    levels = {e.degree_level for e in entries}
    return {
        "latest": latest,
        "graduation_year": latest.end_date.split("-")[0] if (latest and latest.end_date) else None,
        "degree_option_default": (latest.degree_options[0] if latest.degree_options else latest.degree_short) if latest else None,
        "has_bachelor": bool(levels & {"bachelor", "master", "phd"}),
        "has_postgrad": bool(levels & {"master", "phd"}),
    }


def compute_work_authorized_home(bundle: Optional[ProfileBundle] = None) -> bool:
    b = bundle or load_profile_bundle()
    home = (b.identity.current_location.country or "").strip().lower()
    auth = {c.strip().lower() for c in b.private.declarations.work_authorized_countries}
    return bool(home and home in auth)


def compute_featured_project(bundle: Optional[ProfileBundle] = None) -> Dict[str, Optional[str]]:
    b = bundle or load_profile_bundle()
    projs = sorted(b.projects.projects, key=lambda p: p.priority)
    if not projs:
        return {"title": None, "summary": None, "short": None}
    p = projs[0]
    short_text = f"{p.title}: {p.summary} Tech: {p.default_tech_stack}."
    highlights = " ".join(h.text.replace("**", "") for h in p.highlights[:4])
    full_text = f"{p.title}: {p.summary}" + (f" {highlights}" if highlights else "")
    return {"title": p.title, "summary": full_text, "short": short_text}


def compute_tech_stack_summary(bundle: Optional[ProfileBundle] = None) -> Dict[str, Optional[str]]:
    b = bundle or load_profile_bundle()
    prod = [sk.canonical for sk in b.skills.owned_skills if sk.evidence_level == "production"]
    seen: Set[str] = set()
    uniq: List[str] = []
    for name in prod + [sk.canonical for sk in b.skills.owned_skills]:
        k = name.lower().strip()
        if k and k not in seen:
            seen.add(k)
            uniq.append(name)
    if not uniq:
        return {"summary": None, "short": None, "top": None}
    top18 = ", ".join(uniq[:18])
    top10 = ", ".join(uniq[:10])
    return {"summary": f"Tech Stack: {top18}.", "short": top10, "top": uniq[0]}


def compute_skill_evidence_graph(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    """Build a derived, read-only relational index connecting skills, experience, projects, metrics, and achievements.

    Avoids duplicating state into a separate persistent graph DB while giving Q&A, matching,
    resume selection, and validation exact reverse-lookup queries from the single source of truth.
    """
    b = bundle or load_profile_bundle()
    by_skill: Dict[str, Dict[str, Any]] = {}
    for sk in b.skills.owned_skills:
        by_skill[sk.id] = {
            "id": sk.id,
            "canonical": sk.canonical,
            "category": sk.category,
            "declared_evidence_level": sk.evidence_level,
            "derived_evidence_level": "listed_only",
            "experience_systems": [],
            "experience_bullets": [],
            "projects": [],
            "project_highlights": [],
            "metrics": [],
        }

    by_metric: Dict[str, Dict[str, List[str]]] = {
        mk: {
            "experience_bullets": [],
            "evidence_blocks": [],
            "projects": [],
            "achievements": [],
        }
        for mk in b.achievements.metrics
    }

    def _add_unique(target: List[str], value: str) -> None:
        if value not in target:
            target.append(value)

    for role in b.experience.roles:
        for sys_item in role.systems:
            for sid in sys_item.skill_ids:
                if sid in by_skill:
                    _add_unique(by_skill[sid]["experience_systems"], sys_item.id)
            for bl in sys_item.bullets:
                for sid in bl.skill_ids:
                    if sid in by_skill:
                        _add_unique(by_skill[sid]["experience_bullets"], bl.id)
                        for mk in bl.metric_refs:
                            _add_unique(by_skill[sid]["metrics"], mk)
                for mk in bl.metric_refs:
                    if mk in by_metric:
                        _add_unique(by_metric[mk]["experience_bullets"], bl.id)
            for eb in sys_item.evidence_blocks:
                for mk in eb.metric_refs:
                    if mk in by_metric:
                        _add_unique(by_metric[mk]["evidence_blocks"], eb.id)

    for proj in b.projects.projects:
        for sid in proj.skill_ids:
            if sid in by_skill:
                _add_unique(by_skill[sid]["projects"], proj.id)
                for mk in proj.metric_refs:
                    _add_unique(by_skill[sid]["metrics"], mk)
        for mk in proj.metric_refs:
            if mk in by_metric:
                _add_unique(by_metric[mk]["projects"], proj.id)
        for h in proj.highlights:
            for sid in h.skill_ids:
                if sid in by_skill:
                    _add_unique(by_skill[sid]["project_highlights"], h.id)
                    for mk in h.metric_refs:
                        _add_unique(by_skill[sid]["metrics"], mk)

    for ach in b.achievements.items:
        for mk in ach.metric_refs:
            if mk in by_metric:
                _add_unique(by_metric[mk]["achievements"], ach.id)

    for node in by_skill.values():
        if node["experience_systems"] or node["experience_bullets"]:
            node["derived_evidence_level"] = "production"
        elif node["projects"] or node["project_highlights"]:
            node["derived_evidence_level"] = "project"

    return {
        "by_skill": by_skill,
        "by_metric": by_metric,
    }

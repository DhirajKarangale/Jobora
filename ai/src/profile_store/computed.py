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

    annual = cur.annual_ctc_inr
    fixed = cur.fixed_inr
    variable = cur.variable_inr

    cur_lpa = round(annual / 100000.0, 2) if annual is not None else None
    fixed_lpa = round(fixed / 100000.0, 2) if fixed is not None else None
    var_lpa = round(variable / 100000.0, 2) if variable is not None else None
    exp_lpa_min = exp.get("lpa_min")
    exp_lpa_max = exp.get("lpa_max")

    breakdown = None
    if cur_lpa is not None and fixed_lpa is not None and var_lpa is not None:
        breakdown = f"Total CTC: ₹{cur_lpa:.2f} LPA | Fixed: ₹{fixed_lpa:.2f} LPA | Variable: ₹{var_lpa:.2f} LPA"

    cur_and_exp = None
    if cur_lpa is not None and exp_lpa_min is not None:
        cur_and_exp = f"Current: {cur_lpa:.2f} LPA, Expected: {exp_lpa_min} LPA"

    qa_range = None
    if exp_lpa_min is not None and exp_lpa_max is not None:
        qa_range = b.communication_rules.qa.expected_ctc_format.format(
            lpa_min=exp_lpa_min,
            lpa_max=exp_lpa_max,
        )

    return {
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
    for key in ("linkedin", "github", "portfolio"):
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
        for alias in entry.aliases:
            clean = alias.lower().strip()
            if not clean:
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(clean)}(?![a-z0-9])", normalized, re.IGNORECASE):
                return True
    return False

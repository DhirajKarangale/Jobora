"""Per-module budgeted context builders enforcing sharing policies and zero fabrication."""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional

from profile_store.computed import (
    compute_compensation_displays,
    compute_experience_summary,
)
from profile_store.loader import load_profile_bundle
from profile_store.models import ProfileBundle


def build_compact_profile_summary(
    bundle: Optional[ProfileBundle] = None,
    as_of: Optional[datetime.date] = None,
) -> str:
    """Build a lean, token-efficient candidate summary derived purely from `profile/`."""
    b = bundle or load_profile_bundle()
    exp = compute_experience_summary(b, as_of=as_of)
    comp = compute_compensation_displays(b)
    edu_entries = sorted(b.education.entries, key=lambda e: e.end_date or "", reverse=True)
    edu = edu_entries[0] if edu_entries else None

    role_lines = []
    for r in b.experience.roles:
        end_lbl = "Present" if r.is_current else (r.end_date or "")
        role_lines.append(f"{r.base_title} at {r.company} ({r.start_date} to {end_lbl}, {r.employment_type})")

    tracks_ordered = sorted(b.tracks.tracks.values(), key=lambda t: t.priority)
    priority_str = " > ".join(f"{t.priority}. {t.display_name}" for t in tracks_ordered) + " > All other roles (ignore)"

    highlights = "; ".join(b.achievements.signature_highlights)
    pref_cities = ", ".join(c.title() for c in b.preferences.locations.preferred_cities)
    exp_ctc = comp.get("expected_qa_display") or ""
    wm = b.preferences.work_modes
    remote_modes = []
    if wm.remote_india:
        remote_modes.append(b.identity.current_location.country)
    if wm.remote_international:
        remote_modes.append("International")
    onsite_modes = []
    if wm.hybrid:
        onsite_modes.append("Hybrid")
    if wm.onsite:
        onsite_modes.append("On-site")
    mode_bits = []
    if remote_modes:
        mode_bits.append(f"Remote ({'/'.join(remote_modes)})")
    if onsite_modes:
        mode_bits.append(f"{'/'.join(onsite_modes)} ({pref_cities}; open to {b.identity.current_location.country}={b.preferences.locations.open_to_anywhere_in_india})")
    edu_line = ""
    if edu:
        grade_lbl = "CGPA" if edu.grade.scale <= 10 else "Score"
        edu_line = f"- Education: {edu.degree_short}, {edu.university} ({edu.start_date[:4]} - {edu.end_date[:4]}), {grade_lbl} {edu.grade.display}.\n"

    sections: List[str] = [
        "## Snapshot\n"
        f"- Experience: {exp['full_time_years']} yrs full-time + {exp['internship_months']} months internship "
        f"(effective {exp['effective_years']} yrs). Roles: {'; '.join(role_lines)}.\n"
        + edu_line
        + f"- Credentials: {highlights}.\n"
        f"- Role Priorities: {priority_str}.\n"
        f"- Preferences: {', '.join(b.preferences.employment_types)} | {' or '.join(mode_bits) if mode_bits else wm.preferred}"
        + (f" | Expected CTC: {exp_ctc}." if exp_ctc else ".")
    ]

    # Core skills by category
    cat_lines = []
    for cat in b.skills.categories:
        preview = "; ".join(cat.lines)
        cat_lines.append(f"- **{cat.title}:** {preview}")
    if cat_lines:
        sections.append("## Core Verified Skills\n" + "\n".join(cat_lines))

    # Key production & project evidence from structured evidence_blocks + top projects
    ev_lines: List[str] = []
    for role in b.experience.roles:
        for sys in role.systems:
            if sys.evidence_blocks:
                for eb in sys.evidence_blocks:
                    ev_lines.append(f"- {eb.text.replace('**', '')}")
            elif sys.overview:
                ev_lines.append(f"- {sys.name} ({role.company}): {sys.overview}")
    top_projs = sorted(b.projects.projects, key=lambda p: p.priority)[:6]
    for p in top_projs:
        ev_lines.append(f"- {p.title} ({p.year}): {p.summary} Tech: {p.default_tech_stack}.")
    if ev_lines:
        sections.append("## Key Production & Project Evidence\n" + "\n".join(ev_lines))

    # Target roles by track
    role_sec = []
    for t in tracks_ordered:
        role_sec.append(f"### {t.display_name}\n" + ", ".join(t.target_roles))
    sections.append("## Target Roles\n" + "\n\n".join(role_sec))

    return "\n\n".join(sections)


def build_full_evidence_profile(bundle: Optional[ProfileBundle] = None) -> str:
    """Complete, non-redundant factual candidate evidence (zero private PII, zero truncation)."""
    b = bundle or load_profile_bundle()
    blocks: List[str] = [
        f"# {b.identity.display_name}",
        f"## Professional Summary\n\n{b.identity.summary.master}",
    ]

    sk_lines = ["## Core Technical Skills"]
    for cat in b.skills.categories:
        sk_lines.append(f"\n### {cat.title}")
        for ln in cat.lines:
            sk_lines.append(f"- {ln}")
    blocks.append("\n".join(sk_lines))

    exp_lines = ["## Professional Experience"]
    for role in b.experience.roles:
        end_lbl = "Present" if role.is_current else (role.end_date or "")
        exp_lines.append(f"\n### {role.company} — {role.base_title}")
        exp_lines.append(f"**Duration:** {role.start_date} – {end_lbl} | **Employment:** {role.employment_type} | **Location:** {role.resume_location}")
        for sys in role.systems:
            exp_lines.append(f"\n#### {sys.name}")
            if sys.overview:
                exp_lines.append(sys.overview)
            for bl in sys.bullets:
                exp_lines.append(f"- {bl.text}")
            if sys.tech_stack_labels:
                exp_lines.append(f"**Tech Stack:** {', '.join(sys.tech_stack_labels)}.")
    blocks.append("\n".join(exp_lines))

    edu_lines = ["## Education"]
    for edu in b.education.entries:
        edu_lines.append(
            f"\n### {edu.institution} — {edu.degree_short}\n"
            f"**University:** {edu.university} | **Duration:** {edu.start_date} – {edu.end_date} | **CGPA:** {edu.grade.display}"
        )
    blocks.append("\n".join(edu_lines))

    ach_lines = ["## Achievements & Recognition"]
    for item in sorted(b.achievements.items, key=lambda x: x.highlight_priority):
        ach_lines.append(f"- {item.text}")
    blocks.append("\n".join(ach_lines))

    return "\n\n".join(blocks).strip()


def build_qa_sharing_slice(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    """Enforce `private.sharing_policy.expose_to_qa` (A5) for Question Answering."""
    b = bundle or load_profile_bundle()
    policy = b.private.sharing_policy.expose_to_qa
    comp = compute_compensation_displays(b)

    allowed: Dict[str, Any] = {}
    restricted: List[str] = []

    if policy.expected_ctc and comp.get("expected_qa_display"):
        allowed["expected_ctc"] = comp["expected_qa_display"]
    else:
        restricted.append("expected_ctc")

    if policy.current_city:
        allowed["current_city"] = b.identity.current_location.city
    else:
        restricted.append("current_city")

    # Private fields NEVER exposed unless explicitly toggled on by user
    for field_name, is_allowed in (
        ("current_ctc", policy.current_ctc),
        ("notice_period", policy.notice_period),
        ("last_working_day", policy.last_working_day),
        ("address", policy.address),
        ("date_of_birth", policy.date_of_birth),
        ("eeo_demographics", policy.eeo_demographics),
    ):
        if is_allowed:
            if field_name == "current_ctc" and comp.get("current_lpa") is not None:
                allowed["current_ctc"] = f"{comp['current_lpa']:.2f} LPA"
            elif field_name == "current_ctc" and b.private.compensation_current.annual_ctc_inr is not None:
                allowed["current_ctc"] = f"{b.private.compensation_current.currency} {b.private.compensation_current.annual_ctc_inr:,.0f}"
            elif field_name == "notice_period" and b.private.availability.notice_period_days is not None:
                allowed["notice_period"] = f"{b.private.availability.notice_period_days} days"
            elif field_name == "last_working_day" and b.private.availability.last_working_day:
                allowed["last_working_day"] = b.private.availability.last_working_day
            elif field_name == "address" and b.private.address.line1:
                allowed["address"] = ", ".join(
                    p for p in (b.private.address.line1, b.private.address.city, b.private.address.state, b.private.address.postal_code, b.private.address.country) if p
                )
            elif field_name == "date_of_birth" and b.private.date_of_birth:
                allowed["date_of_birth"] = b.private.date_of_birth
            elif field_name == "eeo_demographics":
                eeo_vals = {
                    k: getattr(b.private.eeo_demographics, k).value
                    for k in type(b.private.eeo_demographics).model_fields
                    if getattr(b.private.eeo_demographics, k).value
                }
                if eeo_vals:
                    allowed["eeo_demographics"] = eeo_vals
        else:
            restricted.append(field_name)

    return {
        "allowed_fields": allowed,
        "restricted_or_missing": restricted,
        "fallback_text": b.communication_rules.qa.restricted_field_fallback,
    }


def build_public_profile_markdown(bundle: Optional[ProfileBundle] = None) -> str:
    """Render clean public profile Markdown (with NO private PII) for legacy markdown-consuming builders."""
    b = bundle or load_profile_bundle()
    comp = compute_compensation_displays(b)
    parts: List[str] = [f"# {b.identity.display_name}"]

    parts.append(
        "## Contact Information\n\n"
        f"- **Email:** {b.identity.email}\n"
        f"- **Phone:** {b.identity.phone.display_spaced}\n"
        + "\n".join(f"- **{entry.label}:** {entry.url}" for entry in b.identity.links.values())
    )

    parts.append(f"## Professional Summary\n\n{b.identity.summary.master}")

    sk = ["## Core Technical Skills"]
    for cat in b.skills.categories:
        sk.append(f"\n### {cat.title}")
        for ln in cat.lines:
            sk.append(f"- {ln}")
    parts.append("\n".join(sk))

    exp = ["## Professional Experience"]
    for role in b.experience.roles:
        end_lbl = "Present" if role.is_current else (role.end_date or "")
        exp.append(f"\n### {role.company} — {role.base_title}")
        exp.append(f"**Duration:** {role.start_date} – {end_lbl}\n**Employment:** {role.employment_type} | **Location:** {role.resume_location}")
        for sys in role.systems:
            exp.append(f"\n#### {sys.name}")
            if sys.overview:
                exp.append(sys.overview)
            if sys.bullets:
                exp.append("**Key Technical Contributions:**")
                for bl in sys.bullets:
                    exp.append(f"- {bl.text}")
            if sys.tech_stack_labels:
                exp.append(f"\n**Tech Stack:** {', '.join(sys.tech_stack_labels)}.")
    parts.append("\n".join(exp))

    proj = ["## Notable Projects"]
    for p in sorted(b.projects.projects, key=lambda x: x.priority):
        lbl_date = f" ({p.date_label})" if p.date_label else ""
        sub = f" — {p.subtitle}" if p.subtitle else ""
        proj.append(f"\n### {p.title}{sub}{lbl_date}\n\n{p.summary}")
        if p.highlights:
            proj.append("\n**Highlights:**")
            for h in p.highlights:
                proj.append(f"- {h.text}")
        if p.tech_labels:
            proj.append(f"\n**Tech:** {', '.join(p.tech_labels)}.")
        if p.urls:
            link_items = [f"[{k.title()}]({v})" for k, v in p.urls.items()]
            proj.append(f"\n**Links:** {' · '.join(link_items)}")
    parts.append("\n".join(proj))

    edu = ["## Education"]
    for e in b.education.entries:
        edu.append(
            f"\n### {e.institution} — {e.degree_short}\n"
            f"**University:** {e.university}\n**Duration:** {e.start_date} – {e.end_date}\n**CGPA:** {e.grade.display}"
        )
    parts.append("\n".join(edu))

    ach = ["## Achievements & Recognition"]
    kind_headers = [
        ("certification", "Certifications"),
        ("award", "Awards & Honors"),
        ("open_source", "Open-Source Impact"),
        ("hackathon", "Additional Hackathons & Engineering Challenges"),
    ]
    for kind, title in kind_headers:
        items = [x for x in sorted(b.achievements.items, key=lambda a: a.highlight_priority) if x.kind == kind]
        if not items:
            continue
        ach.append(f"\n### {title}")
        for it in items:
            ach.append(f"- {it.text}")
    parts.append("\n".join(ach))

    tr = ["## Target Roles"]
    for t in sorted(b.tracks.tracks.values(), key=lambda x: x.priority):
        tr.append(f"\n### {t.display_name}\n" + ", ".join(t.target_roles) + ".")
    parts.append("\n".join(tr))

    pref_cities = ", ".join(c.title() for c in b.preferences.locations.preferred_cities)
    qa_ctc = comp.get("expected_qa_display") or ""
    parts.append(
        "## Employment Preferences\n\n"
        f"- **Employment Type:** {', '.join(b.preferences.employment_types)}\n"
        + (f"- **Expected CTC:** {qa_ctc}\n" if qa_ctc else "")
        + f"- **Remote:** India={b.preferences.work_modes.remote_india}, International={b.preferences.work_modes.remote_international}\n"
        f"- **On-site / Hybrid:** {pref_cities}; open to anywhere in India={b.preferences.locations.open_to_anywhere_in_india}"
    )

    return "\n\n---\n\n".join(parts) + "\n"


def build_public_snapshot(bundle: Optional[ProfileBundle] = None) -> Dict[str, Any]:
    """Safe API snapshot exposed to the frontend (zero private PII)."""
    b = bundle or load_profile_bundle()
    return {
        "display_name": b.identity.display_name,
        "preferred_first_name": b.identity.preferred_first_name,
        "initials": b.identity.initials,
        "current_location": b.identity.current_location.display,
        "resume_download_filename": b.identity.resume_download_filename,
        "links": {
            k: {"url": v.url, "display": v.display, "label": v.label}
            for k, v in b.identity.links.items()
            if v.include_in_resume_header or v.include_in_email_signature
        },
        "tracks": [
            {
                "id": t.id,
                "display_name": t.display_name,
                "priority": t.priority,
                "is_fallback": t.id == b.tracks.fallback_track,
            }
            for t in sorted(b.tracks.tracks.values(), key=lambda x: x.priority)
        ],
        "fallback_track": b.tracks.fallback_track,
        "profile_hash": b.profile_hash,
    }

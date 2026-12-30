"""Comprehensive schema + cross-file semantic validator for `profile/` (CLI: `python -m profile_store.validator`)."""

from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from profile_store.computed import compute_owned_skill_index
from profile_store.loader import get_all_resume_template_paths, load_profile_bundle
from profile_store.paths import get_core_dir, get_profile_root, get_schemas_dir
from profile_store.resolver import MISSING_FIELD, resolve_ref
from profile_store.schema_check import validate_against_schema

_BLIND_YES_PAT_SUBSTRINGS = (
    "bayesian",
    "rare-event",
    "sparse",
    "have\\s+you\\s+(?:worked|used|developed",
    "do\\s+you\\s+(?:know|possess",
    "hands-on\\s+experience",
    "external\\s+help",
    "qualification|requirement|criteria",
)


def _expand_rule_pattern_for_check(pattern: str, bundle) -> str:
    from profile_store.computed import expand_city_aliases
    city = bundle.identity.current_location.city
    state = bundle.identity.current_location.state
    country = bundle.identity.current_location.country
    cur_terms = expand_city_aliases([city, state], bundle)
    no_cities = expand_city_aliases(list(bundle.preferences.locations.explicit_no_cities), bundle)
    no_states = [s.strip().lower() for s in bundle.preferences.locations.explicit_no_states if s.strip()]
    repl = {
        "{current_city_state_regex}": "|".join(re.escape(x) for x in cur_terms) or "$^",
        "{home_country_regex}": re.escape(country.lower()) if country else "$^",
        "{explicit_no_cities_regex}": "|".join(re.escape(x) for x in no_cities) or "$^",
        "{explicit_no_states_regex}": "|".join(re.escape(x) for x in no_states) or "$^",
    }
    out = pattern
    for k, v in repl.items():
        if k in out:
            out = out.replace(k, v)
    return out


def validate_profile(as_of: datetime.date | None = None) -> Dict[str, Any]:
    """Run all structural, cross-file, provenance, consistency, bounds, honesty & staleness checks."""
    errors: List[str] = []
    warnings: List[str] = []
    ref_date = as_of or datetime.date.today()

    # 1. Load & Pydantic-validate all files
    try:
        bundle = load_profile_bundle(force_reload=True)
    except Exception as exc:
        return {"ok": False, "errors": [f"Schema/load failure: {exc}"], "warnings": [], "profile_hash": None}

    # 2. Validate ALL JSON schema files AND validate every profile JSON against its Draft 2020-12 schema
    root_path = get_profile_root()
    files_map = bundle.manifest.get("files") or {}
    file_rel_by_name: Dict[str, str] = {}
    for grp in ("core", "rules"):
        for k, rel in (files_map.get(grp) or {}).items():
            if isinstance(rel, str) and rel.endswith(".json"):
                file_rel_by_name[k] = rel
    for name, rel in (bundle.manifest.get("schemas") or {}).items():
        sp = root_path / rel
        if not sp.is_file():
            errors.append(f"Missing schema file for '{name}': {sp}")
            continue
        try:
            schema_obj = json.loads(sp.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid JSON in schema '{sp.name}': {exc}")
            continue
        data_rel = file_rel_by_name.get(name)
        if data_rel:
            data_path = root_path / data_rel
            if data_path.is_file():
                try:
                    data_obj = json.loads(data_path.read_text(encoding="utf-8"))
                    schema_errs = validate_against_schema(data_obj, schema_obj, label=name)
                    for se in schema_errs[:20]:
                        errors.append(f"JSON Schema violation ({data_rel}): {se}")
                except Exception as exc:
                    errors.append(f"Failed validating '{data_rel}' against schema '{sp.name}': {exc}")

    # 3. Cross-file integrity: tracks, templates, proof links, metric_refs, skill_ids, $refs
    if bundle.tracks.fallback_track not in bundle.tracks.tracks:
        errors.append(f"tracks.fallback_track '{bundle.tracks.fallback_track}' not found in tracks.tracks.")

    project_ids = {p.id for p in bundle.projects.projects}
    metric_keys = set(bundle.achievements.metrics.keys())
    owned_skill_ids = {s.id for s in bundle.skills.owned_skills}

    for tid, spec in bundle.tracks.tracks.items():
        tpl = Path(bundle.root) / spec.resume_template
        if not tpl.is_file():
            errors.append(f"Track '{tid}' resume_template missing: {tpl}")
        for pid in spec.default_proof_link_ids:
            if pid not in project_ids:
                errors.append(f"Track '{tid}' references unknown default_proof_link_id '{pid}'.")

    for p in bundle.projects.projects:
        if p.primary_url_key not in p.urls:
            errors.append(f"Project '{p.id}' primary_url_key '{p.primary_url_key}' missing from urls.")
        for mk in p.metric_refs:
            if mk not in metric_keys:
                errors.append(f"Project '{p.id}' references unknown metric '{mk}'.")
        for sid in p.skill_ids:
            if sid not in owned_skill_ids:
                errors.append(f"Project '{p.id}' references unknown skill_id '{sid}'.")
        for h in p.highlights:
            for sid in h.skill_ids:
                if sid not in owned_skill_ids:
                    errors.append(f"Project highlight '{h.id}' references unknown skill_id '{sid}'.")

    for ach in bundle.achievements.items:
        for mk in ach.metric_refs:
            if mk not in metric_keys:
                errors.append(f"Achievement '{ach.id}' references unknown metric '{mk}'.")
            else:
                tokens = bundle.achievements.metrics[mk].anchor_tokens or []
                if tokens and not any(
                    re.search(rf"(?<![0-9a-z,]){re.escape(tok.lower())}(?![0-9a-z,])", ach.text.lower())
                    for tok in tokens
                ):
                    errors.append(
                        f"Achievement '{ach.id}' metric_ref '{mk}' (tokens={tokens}) not found in achievement text."
                    )

    for role in bundle.experience.roles:
        for sys_item in role.systems:
            for sid in sys_item.skill_ids:
                if sid not in owned_skill_ids:
                    errors.append(f"Experience system '{sys_item.id}' references unknown skill_id '{sid}'.")
            for bl in sys_item.bullets:
                for mk in bl.metric_refs:
                    if mk not in metric_keys:
                        errors.append(f"Experience bullet '{bl.id}' references unknown metric '{mk}'.")
                for sid in bl.skill_ids:
                    if sid not in owned_skill_ids:
                        errors.append(f"Experience bullet '{bl.id}' references unknown skill_id '{sid}'.")
            for eb in sys_item.evidence_blocks:
                for mk in eb.metric_refs:
                    if mk not in metric_keys:
                        errors.append(f"Evidence block '{eb.id}' references unknown metric '{mk}'.")

    for rule in bundle.auto_apply_rules.rules:
        # Validate regex compiles cleanly (expanding dynamic template placeholders first)
        expanded_pat = _expand_rule_pattern_for_check(rule.pattern, bundle)
        try:
            re.compile(expanded_pat, re.IGNORECASE)
        except re.error as exc:
            errors.append(f"auto_apply rule '{rule.id}' has invalid regex: {exc}")
        if rule.value_ref:
            val = resolve_ref(rule.value_ref, bundle, as_of=ref_date)
            if val is MISSING_FIELD:
                errors.append(f"auto_apply rule '{rule.id}' value_ref '{rule.value_ref}' resolved to MISSING_FIELD.")
        if rule.fallback_ref:
            fval = resolve_ref(rule.fallback_ref, bundle, as_of=ref_date)
            if fval is MISSING_FIELD:
                errors.append(f"auto_apply rule '{rule.id}' fallback_ref '{rule.fallback_ref}' resolved to MISSING_FIELD.")

    # 4. Owned vs non-owned skill conflict check + parser-artifact guard
    skill_idx = compute_owned_skill_index(bundle)
    if skill_idx["conflicts"]:
        errors.append(f"Owned skills conflict with known_non_owned_skills: {skill_idx['conflicts']}")
    for sk in bundle.skills.owned_skills:
        c = sk.canonical.strip()
        if c.isdigit() or c in ("17 / 21",) or c.startswith("100+ LeetCode"):
            errors.append(f"Suspicious parser-artifact owned_skill detected: id='{sk.id}', canonical='{c}'.")

    # 5. Metric parity & stale-metric scan across core files & templates (sourced from achievements.superseded_metrics)
    stale_metrics = list(bundle.achievements.superseded_metrics or [])
    for core_json in sorted(get_core_dir().glob("*.json")):
        if core_json.name.endswith(".example.json"):
            continue
        raw = core_json.read_text(encoding="utf-8")
        for stale in stale_metrics:
            if stale in raw and core_json.name != "achievements.json":
                errors.append(f"Stale superseded metric '{stale}' found in {core_json.name}.")

    # 6. Date / CTC / notice / immediate-joiner consistency (A4)
    avail = bundle.private.availability
    if avail.is_immediate_joiner is True and (avail.notice_period_days or 0) > 0:
        errors.append("Contradiction: is_immediate_joiner=true while notice_period_days > 0.")
    if avail.serving_notice is True and not avail.last_working_day:
        warnings.append("serving_notice=true but last_working_day is null.")

    comp = bundle.private.compensation_current
    if (
        comp.annual_ctc_inr is not None
        and comp.fixed_inr is not None
        and comp.variable_inr is not None
        and abs((comp.fixed_inr + comp.variable_inr) - comp.annual_ctc_inr) > 1.0
    ):
        errors.append(
            f"Compensation mismatch: fixed ({comp.fixed_inr}) + variable ({comp.variable_inr}) != annual_ctc_inr ({comp.annual_ctc_inr})."
        )

    # Check experience role dates valid
    for role in bundle.experience.roles:
        if not role.is_current and role.end_date and role.end_date < role.start_date:
            errors.append(f"Role '{role.id}' end_date ({role.end_date}) precedes start_date ({role.start_date}).")

    # 7. Geo consistency (A7)
    pref_cities = {c.lower() for c in bundle.preferences.locations.preferred_cities}
    no_cities = {c.lower() for c in bundle.preferences.locations.explicit_no_cities}
    overlap = pref_cities & no_cities
    if overlap:
        errors.append(f"Geo contradiction: cities in both preferred_cities and explicit_no_cities: {sorted(overlap)}")

    blocked_city_rule = next((r for r in bundle.auto_apply_rules.rules if r.id == "geo_explicit_no_cities"), None)
    blocked_state_rule = next((r for r in bundle.auto_apply_rules.rules if r.id == "geo_explicit_no_states"), None)
    if blocked_city_rule and blocked_state_rule and blocked_city_rule.text_value != blocked_state_rule.text_value:
        errors.append(f"Geo rule contradiction: geo_explicit_no_cities='{blocked_city_rule.text_value}' vs geo_explicit_no_states='{blocked_state_rule.text_value}'.")

    # Employment type catalog parity check
    emp_cat = bundle.job_rules.employment_type_catalog or {}
    emp_alias_set = {k.lower() for k in emp_cat} | {
        a.lower() for sp in emp_cat.values() for a in sp.aliases
    }
    for emp_t in bundle.preferences.employment_types:
        if emp_cat and emp_t.strip().lower() not in emp_alias_set:
            errors.append(f"preferences.employment_types entry '{emp_t}' is missing from job_rules.employment_type_catalog.")

    # Enabled portals parity check
    for portal_key in bundle.workflow_policies.portal_automation.enabled_portals:
        if portal_key not in bundle.job_rules.portal_search:
            errors.append(f"workflow_policies.portal_automation.enabled_portals entry '{portal_key}' missing from job_rules.portal_search.")

    # 8. URL & phone canonicality (A7)
    linkedin = bundle.identity.links.get("linkedin")
    if linkedin and linkedin.url != linkedin.url.lower():
        warnings.append(f"LinkedIn URL is not lowercase canonical: {linkedin.url}")
    portfolio = bundle.identity.links.get("portfolio")
    if portfolio and portfolio.url.endswith("/"):
        warnings.append(f"Portfolio URL has trailing slash: {portfolio.url}")
    if bundle.identity.phone.display_hyphenated != f"{bundle.identity.phone.country_code}-{bundle.identity.phone.national}":
        errors.append("identity.phone.display_hyphenated does not match country_code-national.")

    # 9. Master template + track resume template parity & A8 bounds check
    from profile_store.loader import get_master_resume_template_path

    def _preamble_skeleton(tex_src: str) -> str:
        pre = tex_src.split(r"\begin{document}")[0]
        pre = re.sub(r"pdftitle=\{[^}]*\}", "pdftitle={}", pre)
        pre = re.sub(r"pdfauthor=\{[^}]*\}", "pdfauthor={}", pre)
        pre = re.sub(r"^%.*$", "", pre, flags=re.MULTILINE)
        return re.sub(r"\s+", " ", pre).strip()

    bounds = bundle.resume_layout_rules.bounds
    edu0 = bundle.education.entries[0]
    master_tpl_path = get_master_resume_template_path(bundle)
    master_skel = ""
    if not master_tpl_path.is_file():
        errors.append(f"Master resume template missing: {master_tpl_path}")
    else:
        master_tex = master_tpl_path.read_text(encoding="utf-8")
        master_skel = _preamble_skeleton(master_tex)
        if bundle.identity.phone.display_hyphenated not in master_tex:
            errors.append(f"Master template {master_tpl_path.name} missing canonical phone.")
        if bundle.identity.email not in master_tex:
            errors.append(f"Master template {master_tpl_path.name} missing canonical email.")
        if edu0.degree_full not in master_tex:
            errors.append(f"Master template {master_tpl_path.name} missing canonical degree.")
        if edu0.grade.display not in master_tex:
            errors.append(f"Master template {master_tpl_path.name} missing canonical grade.")
        for dkey, dval in (bundle.resume_layout_rules.default_lengths or {}).items():
            if f"\\{dkey}" not in master_tex or dval not in master_tex:
                errors.append(f"Master template {master_tpl_path.name} missing default length \\{dkey}={dval}.")

    for tid, tpl_path in get_all_resume_template_paths(bundle).items():
        if not tpl_path.is_file():
            continue
        tex = tpl_path.read_text(encoding="utf-8")
        if master_skel and _preamble_skeleton(tex) != master_skel:
            errors.append(
                f"Template {tpl_path.name} (track '{tid}') preamble/formatting differs from master template {master_tpl_path.name}."
            )
        for stale in stale_metrics:
            if stale in tex:
                errors.append(f"Stale metric '{stale}' found in template {tpl_path.name}.")
        if bundle.identity.phone.display_hyphenated not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical phone '{bundle.identity.phone.display_hyphenated}'.")
        if bundle.identity.email not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical email '{bundle.identity.email}'.")
        if linkedin and linkedin.url not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical LinkedIn URL '{linkedin.url}'.")
        if portfolio and portfolio.url not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical Portfolio URL '{portfolio.url}'.")
        if edu0.degree_full not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical degree '{edu0.degree_full}'.")
        if edu0.grade.display not in tex:
            errors.append(f"Template {tpl_path.name} missing canonical grade '{edu0.grade.display}'.")

        for m in re.finditer(r"Summary:\s*(.*?)\}", tex):
            s = "Summary: " + m.group(1)
            if len(s) > bounds.summary_max_chars:
                errors.append(f"Template {tpl_path.name} Summary exceeds {bounds.summary_max_chars} chars ({len(s)}): {s[:60]}...")
        for m in re.finditer(r"\\subsection\{\\href\{[^}]+\}\{\\underLine\{([^}]+)\}\}\s*\\normalfont\\small\s*\((\d{4})\)\s*-\s*([^}]+)\}", tex):
            stack = m.group(3).strip()
            if len(stack) > bounds.tech_stack_max_chars:
                errors.append(f"Template {tpl_path.name} project '{m.group(1)}' tech_stack exceeds {bounds.tech_stack_max_chars} chars ({len(stack)}).")
        am = re.search(r"\\section\{ACHIEVEMENTS\}(.*?)\\section\{", tex, re.S)
        if am:
            for line in re.findall(r"\\item\s+(.*)", am.group(1)):
                vis = re.sub(r"\\href\{[^}]+\}\{([^}]+)\}", r"\1", line)
                vis = re.sub(r"\\(?:textbf|underLine|emph|textit)\{([^}]+)\}", r"\1", vis)
                vis = re.sub(r"\\(?:textbf|underLine|emph|textit)\{([^}]+)\}", r"\1", vis)
                vis = vis.replace(r"\%", "%").replace(r"\&", "&").strip()
                if len(vis) > bounds.achievement_max_chars:
                    errors.append(f"Template {tpl_path.name} achievement exceeds {bounds.achievement_max_chars} chars ({len(vis)}): {vis[:60]}...")

    # 10. Auto-apply honesty, ordering & dynamic location guard (A6/A7)
    rule_ids = [r.id for r in bundle.auto_apply_rules.rules]
    if "pref_comfortable_generic" in rule_ids:
        c_idx = rule_ids.index("pref_comfortable_generic")
        for must_precede in ("geo_explicit_no_cities", "geo_explicit_no_states", "geo_willing_to_relocate", "ctc_within_budget_range"):
            if must_precede in rule_ids and rule_ids.index(must_precede) > c_idx:
                errors.append(
                    f"Auto-apply rule ordering bug: 'pref_comfortable_generic' (idx {c_idx}) shadows '{must_precede}' (idx {rule_ids.index(must_precede)})."
                )
    notice_rule = next((r for r in bundle.auto_apply_rules.rules if r.id == "availability_notice_period_days"), None)
    if notice_rule and avail.is_immediate_joiner is False:
        if any("immediate" in str(opt).lower() for opt in (notice_rule.preferred_options or [])):
            errors.append("availability_notice_period_days.preferred_options must not include 'Immediate' when is_immediate_joiner=false.")
    cur_loc_rule = next((r for r in bundle.auto_apply_rules.rules if r.id == "geo_current_city_state"), None)
    if cur_loc_rule:
        expanded_cur = _expand_rule_pattern_for_check(cur_loc_rule.pattern, bundle).lower()
        if bundle.identity.current_location.city.lower() not in expanded_cur:
            warnings.append(
                f"geo_current_city_state expanded pattern does not mention identity.current_location.city ('{bundle.identity.current_location.city}')."
            )
    for rule in bundle.auto_apply_rules.rules:
        if rule.verification_policy in ("static_policy", "verified_fact"):
            if str(rule.text_value or "").strip().lower() == "yes":
                pat_low = rule.pattern.lower()
                for bad_sub in _BLIND_YES_PAT_SUBSTRINGS:
                    if bad_sub in pat_low:
                        errors.append(
                            f"Auto-apply honesty violation: rule '{rule.id}' blindly returns 'Yes' for broad pattern matching '{bad_sub}'."
                        )

    # 11. Check example templates contain no real email/phone/DOB
    for ex_file in sorted(get_core_dir().glob("*.example.json")):
        raw = ex_file.read_text(encoding="utf-8")
        if bundle.identity.email in raw:
            errors.append(f"PII leak in example template {ex_file.name}: contains real email.")
        if bundle.identity.phone.national in raw:
            errors.append(f"PII leak in example template {ex_file.name}: contains real phone.")
        if bundle.private.date_of_birth and bundle.private.date_of_birth in raw:
            errors.append(f"PII leak in example template {ex_file.name}: contains real DOB.")
        if bundle.private.address.postal_code and bundle.private.address.postal_code in raw:
            errors.append(f"PII leak in example template {ex_file.name}: contains real postal_code.")

    # 12. Staleness & LWD alerts
    max_age = bundle.workflow_policies.staleness_thresholds.max_verified_age_days
    warn_lwd_days = bundle.workflow_policies.staleness_thresholds.warn_lwd_days_before
    for section_name in (
        "identity", "private", "experience", "projects", "skills", "education",
        "achievements", "preferences", "job_rules", "tracks",
        "auto_apply_rules", "communication_rules", "resume_layout_rules", "workflow_policies",
    ):
        meta = getattr(bundle, section_name).meta
        try:
            lv = datetime.date.fromisoformat(meta.last_verified)
            age = (ref_date - lv).days
            if age > max_age:
                warnings.append(f"Section '{section_name}' last_verified {meta.last_verified} is {age} days old (> {max_age}).")
        except ValueError:
            errors.append(f"Section '{section_name}' has invalid last_verified date: {meta.last_verified}")

    if avail.last_working_day:
        try:
            lwd = datetime.date.fromisoformat(avail.last_working_day)
            days_left = (lwd - ref_date).days
            if days_left < 0:
                warnings.append(f"last_working_day ({avail.last_working_day}) has passed ({abs(days_left)} days ago). Update experience.json and private.json.")
            elif days_left <= warn_lwd_days:
                warnings.append(f"last_working_day ({avail.last_working_day}) is in {days_left} days.")
        except ValueError:
            errors.append(f"Invalid last_working_day: {avail.last_working_day}")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "profile_hash": bundle.profile_hash,
    }


def main(argv: List[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    strict = "--strict" in args
    result = validate_profile()
    print(f"profile_hash={result['profile_hash']}")
    for w in result["warnings"]:
        print(f"[WARN] {w}")
    for e in result["errors"]:
        print(f"[ERROR] {e}")
    if result["ok"] and (not strict or not result["warnings"]):
        print(f"Profile validation PASSED ({len(result['warnings'])} warning(s)).")
        return 0
    print(f"Profile validation FAILED ({len(result['errors'])} error(s), {len(result['warnings'])} warning(s)).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

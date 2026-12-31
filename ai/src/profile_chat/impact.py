"""Deterministic cross-file dependency sync and full-text reference scanner."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from profile_chat.operations import (
    ImpactedRef,
    ProfileOperation,
    find_array_element_index,
    get_at_path,
    normalize_rel_path,
)
from profile_store.models import ProfileBundle


def _load_json_safe(path: Path) -> Optional[Dict[str, Any]]:
    try:
        if path.is_file():
            obj = json.loads(path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
    except Exception:
        return None
    return None


def _iter_searchable_profile_files(root: Path) -> List[Tuple[str, Path]]:
    results: List[Tuple[str, Path]] = []
    for sub, patterns in (
        ("core", ("*.json",)),
        ("rules", ("*.json", "*.md")),
        ("templates/resume", ("*.tex",)),
    ):
        d = root / sub
        if not d.is_dir():
            continue
        for pat in patterns:
            for p in sorted(d.glob(pat)):
                if ".example." in p.name:
                    continue
                results.append((p.relative_to(root).as_posix(), p))
    return results


def _find_text_occurrences(
    root: Path,
    needle: str,
    *,
    exclude_files: set[str] | None = None,
    max_hits: int = 12,
) -> List[ImpactedRef]:
    clean = (needle or "").strip()
    if len(clean) < 4:
        return []
    excluded = {normalize_rel_path(x) for x in (exclude_files or set())}
    hits: List[ImpactedRef] = []
    low_needle = clean.lower()
    for rel, path in _iter_searchable_profile_files(root):
        if rel in excluded:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        if low_needle not in text.lower():
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            if low_needle in line.lower():
                hits.append(
                    ImpactedRef(
                        location=f"{rel}:L{line_no}",
                        file=rel,
                        snippet=line.strip()[:180],
                        note=f"Contains reference to '{clean[:60]}'",
                        severity="warning",
                    )
                )
                if len(hits) >= max_hits:
                    return hits
    return hits


def _op_dedup_key(op: ProfileOperation) -> Tuple[Any, ...]:
    return (
        op.op,
        normalize_rel_path(op.file),
        (op.path or "").strip(),
        (op.match_key or "").strip(),
        (op.match_value or "").strip().lower(),
        op.old_text or "",
        json.dumps(op.value, sort_keys=True, default=str) if op.value is not None else "",
    )


def _add_unique(ops: List[ProfileOperation], seen: set[Tuple[Any, ...]], new_op: ProfileOperation) -> None:
    key = _op_dedup_key(new_op)
    if key in seen:
        return
    seen.add(key)
    ops.append(new_op)


def _list_active_templates(root: Path, bundle: ProfileBundle) -> List[str]:
    rels: List[str] = []
    seen: set[str] = set()
    master_rel = (
        bundle.resume_layout_rules.master_template
        or (bundle.manifest.get("files", {}).get("templates") or {}).get("master_template")
        or "templates/resume/master_template.tex"
    )
    for rel in [master_rel, *(spec.resume_template for spec in bundle.tracks.tracks.values())]:
        clean = normalize_rel_path(rel)
        if clean and clean not in seen and (root / clean).is_file():
            seen.add(clean)
            rels.append(clean)
    return rels


def _queue_template_replacements(
    root: Path,
    bundle: ProfileBundle,
    old_val: str,
    new_val: str,
    reason: str,
    expanded: List[ProfileOperation],
    seen: set[Tuple[Any, ...]],
) -> None:
    old_clean = (old_val or "").strip()
    new_clean = (new_val or "").strip()
    if not old_clean or old_clean == new_clean:
        return
    for tpl_rel in _list_active_templates(root, bundle):
        tpl_path = root / tpl_rel
        try:
            content = tpl_path.read_text(encoding="utf-8")
        except Exception:
            continue
        if old_clean in content:
            _add_unique(
                expanded,
                seen,
                ProfileOperation(
                    op="replace_text",
                    file=tpl_rel,
                    old_text=old_clean,
                    new_text=new_clean,
                    replace_all=True,
                    reason=reason,
                    auto_generated=True,
                ),
            )


def expand_and_sync_operations(
    ops: List[ProfileOperation],
    bundle: ProfileBundle,
    root: Path,
    *,
    created_resumes: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[ProfileOperation], List[ImpactedRef]]:
    """
    Expand LLM-planned operations with deterministic cross-file synchronization
    and scan all profile files + resume DB references for impacts.
    """
    expanded: List[ProfileOperation] = []
    seen: set[Tuple[Any, ...]] = set()
    impacted: List[ImpactedRef] = []
    touched_core = False
    touched_files: set[str] = set()
    today_iso = datetime.date.today().isoformat()
    resume_map: Dict[str, Dict[str, Any]] = {}
    for item in created_resumes or []:
        rel = normalize_rel_path(str(item.get("relativePath") or ""))
        if rel:
            resume_map[rel.lower()] = item

    # Seed original operations
    for op in ops:
        op_copy = op.model_copy(deep=True)
        op_copy.file = normalize_rel_path(op_copy.file)
        _add_unique(expanded, seen, op_copy)
        touched_files.add(op_copy.file)
        if op_copy.file.startswith("core/") and op_copy.file.endswith(".json"):
            touched_core = True

    json_cache: Dict[str, Optional[Dict[str, Any]]] = {}

    def get_json(rel: str) -> Optional[Dict[str, Any]]:
        if rel not in json_cache:
            json_cache[rel] = _load_json_safe(root / rel)
        return json_cache[rel]

    def bump_meta_verified(rel: str) -> None:
        doc = get_json(rel)
        if not doc or not isinstance(doc.get("meta"), dict):
            return
        if doc["meta"].get("last_verified") == today_iso:
            return
        _add_unique(
            expanded,
            seen,
            ProfileOperation(
                op="set",
                file=rel,
                path="meta.last_verified",
                value=today_iso,
                reason=f"Auto-update verification date after modifying {rel}",
                sensitivity="normal",
                auto_generated=True,
            ),
        )

    # Track effective values for invariants that depend on multiple ops in the same file
    pending_identity_phone: Dict[str, str] = {}
    pending_comp: Dict[str, Any] = {}
    pending_expected_ctc: Dict[str, Any] = {}
    pending_avail: Dict[str, Any] = {}

    for op in list(ops):
        rel = normalize_rel_path(op.file)
        path = (op.path or "").strip()

        # ---------- 1. Resume PDF deletion safety check ----------
        if op.op == "delete_resume_file":
            meta = resume_map.get(rel.lower())
            if meta:
                linked_job = meta.get("linkedJob")
                linked_wf = meta.get("linkedWorkflow")
                if linked_job:
                    impacted.append(
                        ImpactedRef(
                            location=f"db:jobs/{linked_job.get('id')}",
                            file=rel,
                            snippet=f"{linked_job.get('company') or 'Unknown'} — {linked_job.get('role') or 'Unknown'} ({linked_job.get('status') or 'unknown'})",
                            note="This resume PDF is linked to a job record in PostgreSQL.",
                            severity="warning",
                        )
                    )
                if linked_wf:
                    impacted.append(
                        ImpactedRef(
                            location=f"db:resume_creation_workflows/{linked_wf.get('id')}",
                            file=rel,
                            snippet=f"{linked_wf.get('title') or ''} ({linked_wf.get('status') or ''})",
                            note="This resume PDF is linked to a resume creation workflow in PostgreSQL.",
                            severity="warning",
                        )
                    )
            continue

        # ---------- 2. core/identity.json ----------
        if rel == "core/identity.json" and op.op in ("set", "replace_text"):
            ident = get_json(rel) or {}
            if path == "email" and isinstance(op.value, str):
                old_email = str(ident.get("email") or "").strip()
                new_email = op.value.strip()
                if old_email and old_email != new_email:
                    _queue_template_replacements(
                        root, bundle, old_email, new_email,
                        "Auto-sync canonical email in resume template",
                        expanded, seen,
                    )
                    impacted.extend(_find_text_occurrences(root, old_email, exclude_files={rel, *_list_active_templates(root, bundle)}))
            elif path.startswith("phone.") and isinstance(op.value, str):
                key = path.split(".", 1)[1]
                pending_identity_phone[key] = op.value.strip()
            elif re.fullmatch(r"links\.[^.]+\.url", path) and isinstance(op.value, str):
                found, old_url = get_at_path(ident, path)
                if found and isinstance(old_url, str) and old_url.strip() and old_url.strip() != op.value.strip():
                    _queue_template_replacements(
                        root, bundle, old_url.strip(), op.value.strip(),
                        f"Auto-sync {path} in resume template",
                        expanded, seen,
                    )
                    impacted.extend(_find_text_occurrences(root, old_url.strip(), exclude_files={rel, *_list_active_templates(root, bundle)}))
            elif path.startswith("current_location."):
                impacted.append(
                    ImpactedRef(
                        location="core/private.json:address",
                        file="core/private.json",
                        snippet=f"Current city/state/country updated in {rel}:{path}",
                        note="Verify whether your residential address in private.json or preferred_cities in preferences.json also need updating.",
                        severity="info",
                    )
                )

        # ---------- 3. core/private.json ----------
        if rel == "core/private.json":
            if path.startswith("availability.") and op.op == "set":
                pending_avail[path.split(".", 1)[1]] = op.value
            if path.startswith("compensation_current.") and op.op == "set":
                pending_comp[path.split(".", 1)[1]] = op.value

        # ---------- 4. core/education.json ----------
        if rel == "core/education.json":
            edu = get_json(rel)
            if edu and isinstance(edu.get("entries"), list):
                if op.op == "update_by_id" and isinstance(op.value, dict):
                    idx = find_array_element_index(edu["entries"], op.match_key or "id", op.match_value or "")
                    if idx is not None:
                        old_entry = edu["entries"][idx]
                        for field, label in (("degree_full", "degree"), ("institution", "institution")):
                            if field in op.value and isinstance(op.value[field], str):
                                old_s = str(old_entry.get(field) or "").strip()
                                if old_s and old_s != op.value[field].strip():
                                    _queue_template_replacements(
                                        root, bundle, old_s, op.value[field].strip(),
                                        f"Auto-sync education {label} in resume template",
                                        expanded, seen,
                                    )
                        if isinstance(op.value.get("grade"), dict) and op.value["grade"].get("display"):
                            old_g = str((old_entry.get("grade") or {}).get("display") or "").strip()
                            new_g = str(op.value["grade"]["display"]).strip()
                            if old_g and old_g != new_g:
                                _queue_template_replacements(
                                    root, bundle, old_g, new_g,
                                    "Auto-sync education grade display in resume template",
                                    expanded, seen,
                                )
                elif op.op == "set" and path.endswith("grade.display") and isinstance(op.value, str):
                    found, old_g = get_at_path(edu, path)
                    if found and isinstance(old_g, str) and old_g.strip() and old_g.strip() != op.value.strip():
                        _queue_template_replacements(
                            root, bundle, old_g.strip(), op.value.strip(),
                            "Auto-sync education grade display in resume template",
                            expanded, seen,
                        )
                elif op.op == "set" and path.endswith("degree_full") and isinstance(op.value, str):
                    found, old_d = get_at_path(edu, path)
                    if found and isinstance(old_d, str) and old_d.strip() and old_d.strip() != op.value.strip():
                        _queue_template_replacements(
                            root, bundle, old_d.strip(), op.value.strip(),
                            "Auto-sync education degree in resume template",
                            expanded, seen,
                        )

        # ---------- 5. core/achievements.json (metrics & superseded_metrics) ----------
        if rel == "core/achievements.json":
            ach = get_json(rel) or {}
            if op.op == "set" and path.startswith("metrics.") and isinstance(op.value, (dict, str, int, float)):
                parts = path.split(".")
                if len(parts) >= 2:
                    m_key = parts[1]
                    old_metric = (ach.get("metrics") or {}).get(m_key)
                    if isinstance(old_metric, dict):
                        old_disp = str(old_metric.get("display") or "").strip()
                        new_disp = (
                            str(op.value.get("display") or "").strip()
                            if isinstance(op.value, dict)
                            else str(op.value).strip()
                            if parts[-1] == "display"
                            else ""
                        )
                        if old_disp and new_disp and old_disp != new_disp:
                            superseded = [str(s) for s in (ach.get("superseded_metrics") or [])]
                            if old_disp not in superseded:
                                _add_unique(
                                    expanded,
                                    seen,
                                    ProfileOperation(
                                        op="append",
                                        file="core/achievements.json",
                                        path="superseded_metrics",
                                        value=old_disp,
                                        reason=f"Record replaced metric '{old_disp}' as superseded to prevent stale drift",
                                        auto_generated=True,
                                    ),
                                )
                            _queue_template_replacements(
                                root, bundle, old_disp, new_disp,
                                f"Auto-sync updated metric '{m_key}' in resume template",
                                expanded, seen,
                            )
                            impacted.extend(
                                _find_text_occurrences(
                                    root,
                                    old_disp,
                                    exclude_files={"core/achievements.json", *_list_active_templates(root, bundle)},
                                )
                            )

        # ---------- 6. core/skills.json (owned <-> non-owned conflict prevention) ----------
        if rel == "core/skills.json":
            sk_doc = get_json(rel) or {}
            if op.op == "append" and path == "owned_skills" and isinstance(op.value, dict):
                names = {str(op.value.get("canonical") or "").strip().lower()}
                for al in op.value.get("aliases") or []:
                    if str(al).strip():
                        names.add(str(al).strip().lower())
                for non_owned in sk_doc.get("known_non_owned_skills") or []:
                    if str(non_owned).strip().lower() in names:
                        _add_unique(
                            expanded,
                            seen,
                            ProfileOperation(
                                op="remove_by_id",
                                file="core/skills.json",
                                path="known_non_owned_skills",
                                match_value=str(non_owned),
                                reason=f"Auto-remove '{non_owned}' from known_non_owned_skills to avoid conflict with newly added owned skill",
                                auto_generated=True,
                            ),
                        )
            elif op.op == "append" and path == "known_non_owned_skills" and isinstance(op.value, str):
                target = op.value.strip().lower()
                for owned in sk_doc.get("owned_skills") or []:
                    tokens = {str(owned.get("canonical") or "").strip().lower()}
                    tokens.update(str(a).strip().lower() for a in (owned.get("aliases") or []))
                    if target in tokens:
                        impacted.append(
                            ImpactedRef(
                                location=f"core/skills.json:owned_skills[id={owned.get('id')}]",
                                file="core/skills.json",
                                snippet=str(owned.get("canonical")),
                                note=f"Conflict: '{op.value}' matches owned skill '{owned.get('canonical')}'. Remove it from owned_skills if you no longer claim it.",
                                severity="warning",
                            )
                        )
            elif op.op == "remove_by_id" and path == "owned_skills" and op.match_value:
                # Find exact skill id being removed and check experience/projects references
                removed_id = None
                idx = find_array_element_index(sk_doc.get("owned_skills") or [], op.match_key or "id", op.match_value)
                if idx is not None:
                    removed_id = str((sk_doc["owned_skills"][idx]).get("id") or "")
                if removed_id:
                    for ref_file in ("core/experience.json", "core/projects.json"):
                        hits = _find_text_occurrences(root, f'"{removed_id}"', exclude_files=set(), max_hits=10)
                        for h in hits:
                            if h.file == ref_file:
                                impacted.append(
                                    ImpactedRef(
                                        location=h.location,
                                        file=h.file,
                                        snippet=h.snippet,
                                        note=f"References skill_id '{removed_id}' — validator requires removing dangling references.",
                                        severity="warning",
                                    )
                                )

        # ---------- 7. core/projects.json (tracks default_proof_link_ids & preferred_projects) ----------
        if rel == "core/projects.json":
            proj_doc = get_json(rel) or {}
            if op.op == "remove_by_id" and path == "projects" and op.match_value:
                idx = find_array_element_index(proj_doc.get("projects") or [], op.match_key or "id", op.match_value)
                if idx is not None:
                    p_obj = proj_doc["projects"][idx]
                    p_id = str(p_obj.get("id") or "")
                    tracks_doc = get_json("rules/tracks.json") or {}
                    for tid, spec in (tracks_doc.get("tracks") or {}).items():
                        if isinstance(spec, dict):
                            if p_id in (spec.get("default_proof_link_ids") or []):
                                _add_unique(
                                    expanded,
                                    seen,
                                    ProfileOperation(
                                        op="remove_by_id",
                                        file="rules/tracks.json",
                                        path=f"tracks.{tid}.default_proof_link_ids",
                                        match_value=p_id,
                                        reason=f"Auto-remove deleted project '{p_id}' from track '{tid}' proof links",
                                        auto_generated=True,
                                    ),
                                )
                            if p_id in (spec.get("preferred_projects") or []):
                                _add_unique(
                                    expanded,
                                    seen,
                                    ProfileOperation(
                                        op="remove_by_id",
                                        file="rules/tracks.json",
                                        path=f"tracks.{tid}.preferred_projects",
                                        match_value=p_id,
                                        reason=f"Auto-remove deleted project '{p_id}' from track '{tid}' preferred projects",
                                        auto_generated=True,
                                    ),
                                )
                    p_title = str(p_obj.get("title") or "").strip()
                    if p_title:
                        impacted.extend(_find_text_occurrences(root, p_title, exclude_files={rel}))
            elif op.op == "update_by_id" and path == "projects" and isinstance(op.value, dict):
                idx = find_array_element_index(proj_doc.get("projects") or [], op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_p = proj_doc["projects"][idx]
                    if "title" in op.value and isinstance(op.value["title"], str):
                        old_t = str(old_p.get("title") or "").strip()
                        if old_t and old_t != op.value["title"].strip():
                            _queue_template_replacements(
                                root, bundle, old_t, op.value["title"].strip(),
                                "Auto-sync renamed project title in resume template",
                                expanded, seen,
                            )
                    if isinstance(op.value.get("urls"), dict) and isinstance(old_p.get("urls"), dict):
                        for uk, new_u in op.value["urls"].items():
                            old_u = str(old_p["urls"].get(uk) or "").strip()
                            if old_u and isinstance(new_u, str) and new_u.strip() and old_u != new_u.strip():
                                _queue_template_replacements(
                                    root, bundle, old_u, new_u.strip(),
                                    f"Auto-sync updated project URL '{uk}' in resume template",
                                    expanded, seen,
                                )

        # ---------- 8. core/preferences.json (geo overlap & employment catalog) ----------
        if rel == "core/preferences.json":
            prefs = get_json(rel) or {}
            locs = prefs.get("locations") or {}
            if op.op == "append" and path == "locations.preferred_cities" and isinstance(op.value, str):
                cand = op.value.strip().lower()
                for blocked in locs.get("explicit_no_cities") or []:
                    if str(blocked).strip().lower() == cand:
                        _add_unique(
                            expanded,
                            seen,
                            ProfileOperation(
                                op="remove_by_id",
                                file="core/preferences.json",
                                path="locations.explicit_no_cities",
                                match_value=str(blocked),
                                reason=f"Auto-remove '{blocked}' from explicit_no_cities to prevent geo contradiction",
                                auto_generated=True,
                            ),
                        )
            elif op.op == "append" and path == "locations.explicit_no_cities" and isinstance(op.value, str):
                cand = op.value.strip().lower()
                for pref in locs.get("preferred_cities") or []:
                    if str(pref).strip().lower() == cand:
                        _add_unique(
                            expanded,
                            seen,
                            ProfileOperation(
                                op="remove_by_id",
                                file="core/preferences.json",
                                path="locations.preferred_cities",
                                match_value=str(pref),
                                reason=f"Auto-remove '{pref}' from preferred_cities to prevent geo contradiction",
                                auto_generated=True,
                            ),
                        )
            elif op.op == "append" and path == "employment_types" and isinstance(op.value, str):
                cat = (get_json("rules/job_rules.json") or {}).get("employment_type_catalog") or {}
                alias_set = {k.lower() for k in cat}
                for spec in cat.values():
                    if isinstance(spec, dict):
                        alias_set.update(str(a).lower() for a in (spec.get("aliases") or []))
                if cat and op.value.strip().lower() not in alias_set:
                    impacted.append(
                        ImpactedRef(
                            location="rules/job_rules.json:employment_type_catalog",
                            file="rules/job_rules.json",
                            snippet=f"Missing entry for '{op.value}'",
                            note=f"'{op.value}' is not in job_rules.employment_type_catalog — validator will flag it unless added.",
                            severity="warning",
                        )
                    )

        # ---------- 9. rules/job_rules.json (expected_ctc sync) ----------
        if rel == "rules/job_rules.json" and op.op == "set" and path.startswith("portal_search.expected_ctc."):
            pending_expected_ctc[path.split(".")[-1]] = op.value

        # ---------- 10. rules/resume_layout_rules.json (default_lengths -> master_template.tex) ----------
        if rel == "rules/resume_layout_rules.json" and op.op == "set" and path.startswith("default_lengths."):
            len_key = path.split(".", 1)[1]
            lr_doc = get_json(rel) or {}
            old_val = (lr_doc.get("default_lengths") or {}).get(len_key)
            if isinstance(old_val, str) and isinstance(op.value, str) and old_val != op.value:
                master_rel = normalize_rel_path(
                    bundle.resume_layout_rules.master_template or "templates/resume/master_template.tex"
                )
                tpl_path = root / master_rel
                if tpl_path.is_file():
                    tex = tpl_path.read_text(encoding="utf-8")
                    pat = re.compile(rf"(\\{re.escape(len_key)}\{{?[^}}\n]*?){re.escape(old_val)}")
                    m = pat.search(tex)
                    if m:
                        _add_unique(
                            expanded,
                            seen,
                            ProfileOperation(
                                op="replace_text",
                                file=master_rel,
                                old_text=m.group(0),
                                new_text=f"{m.group(1)}{op.value}",
                                reason=f"Auto-sync default length \\{len_key} in master template",
                                auto_generated=True,
                            ),
                        )

    # ---------- Aggregate invariant synchronizations ----------
    # A. identity.phone formatting parity
    if pending_identity_phone:
        ident = get_json("core/identity.json") or {}
        old_phone = dict(ident.get("phone") or {})
        new_cc = pending_identity_phone.get("country_code", old_phone.get("country_code", ""))
        new_nat = pending_identity_phone.get("national", old_phone.get("national", ""))
        if new_cc and new_nat and ("country_code" in pending_identity_phone or "national" in pending_identity_phone):
            new_hyph = f"{new_cc}-{new_nat}"
            new_spaced = f"{new_cc} {new_nat}"
            new_e164 = f"{new_cc}{new_nat}"
            if old_phone.get("display_hyphenated") != new_hyph and "display_hyphenated" not in pending_identity_phone:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/identity.json", path="phone.display_hyphenated",
                        value=new_hyph, reason="Auto-sync hyphenated phone format", auto_generated=True,
                    ),
                )
            if old_phone.get("display_spaced") != new_spaced and "display_spaced" not in pending_identity_phone:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/identity.json", path="phone.display_spaced",
                        value=new_spaced, reason="Auto-sync spaced phone format", auto_generated=True,
                    ),
                )
            if old_phone.get("e164") != new_e164 and "e164" not in pending_identity_phone:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/identity.json", path="phone.e164",
                        value=new_e164, reason="Auto-sync E.164 phone format", auto_generated=True,
                    ),
                )
            for fmt_key, new_fmt in (("display_hyphenated", new_hyph), ("display_spaced", new_spaced), ("e164", new_e164)):
                old_fmt = str(old_phone.get(fmt_key) or "").strip()
                if old_fmt and old_fmt != new_fmt:
                    _queue_template_replacements(
                        root, bundle, old_fmt, new_fmt,
                        "Auto-sync canonical phone number in resume template",
                        expanded, seen,
                    )

    # B. private.availability invariants (is_immediate_joiner <-> notice_period_days <-> auto_apply_rules)
    if pending_avail:
        priv = get_json("core/private.json") or {}
        avail = dict(priv.get("availability") or {})
        eff_imm = pending_avail.get("is_immediate_joiner", avail.get("is_immediate_joiner"))
        eff_days = pending_avail.get("notice_period_days", avail.get("notice_period_days"))
        if eff_imm is True and eff_days not in (0, None) and "notice_period_days" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set", file="core/private.json", path="availability.notice_period_days",
                    value=0, reason="Auto-sync: immediate joiner requires notice_period_days = 0",
                    auto_generated=True,
                ),
            )
            eff_days = 0
        elif isinstance(eff_days, (int, float)) and eff_days > 0 and eff_imm is True and "is_immediate_joiner" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set", file="core/private.json", path="availability.is_immediate_joiner",
                    value=False, reason="Auto-sync: notice_period_days > 0 implies is_immediate_joiner = false",
                    auto_generated=True,
                ),
            )
            eff_imm = False

        if eff_imm is False:
            aar = get_json("rules/auto_apply_rules.json") or {}
            rules = aar.get("rules") or []
            for r in rules:
                if isinstance(r, dict) and r.get("id") == "availability_notice_period_days":
                    opts = r.get("preferred_options") or []
                    bad_opts = [o for o in opts if "immediate" in str(o).lower()]
                    if bad_opts:
                        cleaned = [o for o in opts if "immediate" not in str(o).lower()]
                        _add_unique(
                            expanded, seen,
                            ProfileOperation(
                                op="update_by_id",
                                file="rules/auto_apply_rules.json",
                                path="rules",
                                match_key="id",
                                match_value="availability_notice_period_days",
                                value={"preferred_options": cleaned},
                                reason="Auto-sync: remove 'Immediate' option when is_immediate_joiner is false",
                                auto_generated=True,
                            ),
                        )

    # C. private.compensation_current sum invariant (fixed + variable == annual_ctc_inr)
    if pending_comp:
        priv = get_json("core/private.json") or {}
        comp = dict(priv.get("compensation_current") or {})
        eff_total = pending_comp.get("annual_ctc_inr", comp.get("annual_ctc_inr"))
        eff_fix = pending_comp.get("fixed_inr", comp.get("fixed_inr"))
        eff_var = pending_comp.get("variable_inr", comp.get("variable_inr"))
        if (
            isinstance(eff_total, (int, float))
            and isinstance(eff_fix, (int, float))
            and isinstance(eff_var, (int, float))
            and abs((eff_fix + eff_var) - eff_total) > 1.0
        ):
            if ("fixed_inr" in pending_comp or "variable_inr" in pending_comp) and "annual_ctc_inr" not in pending_comp:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/private.json", path="compensation_current.annual_ctc_inr",
                        value=round(eff_fix + eff_var, 2),
                        reason="Auto-sync: keep annual_ctc_inr equal to fixed_inr + variable_inr",
                        auto_generated=True,
                    ),
                )
            else:
                impacted.append(
                    ImpactedRef(
                        location="core/private.json:compensation_current",
                        file="core/private.json",
                        snippet=f"fixed ({eff_fix}) + variable ({eff_var}) != annual_ctc_inr ({eff_total})",
                        note="Validator requires fixed_inr + variable_inr == annual_ctc_inr. Please specify how fixed/variable should be split.",
                        severity="warning",
                    )
                )

    # D. job_rules.portal_search.expected_ctc unit parity (LPA <-> INR)
    if pending_expected_ctc:
        jr = get_json("rules/job_rules.json") or {}
        cur_ctc = dict(((jr.get("portal_search") or {}).get("expected_ctc")) or {})
        currency = str(pending_expected_ctc.get("currency", cur_ctc.get("currency", "INR"))).upper()
        if currency == "INR":
            lpa_min = pending_expected_ctc.get("lpa_min", cur_ctc.get("lpa_min"))
            lpa_max = pending_expected_ctc.get("lpa_max", cur_ctc.get("lpa_max"))
            if "lpa_min" in pending_expected_ctc and isinstance(lpa_min, (int, float)) and "annual_min_inr" not in pending_expected_ctc:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_min_inr",
                        value=int(round(lpa_min * 100000)),
                        reason="Auto-sync expected CTC annual_min_inr from lpa_min",
                        auto_generated=True,
                    ),
                )
            if "lpa_max" in pending_expected_ctc and isinstance(lpa_max, (int, float)) and "annual_max_inr" not in pending_expected_ctc:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_max_inr",
                        value=int(round(lpa_max * 100000)),
                        reason="Auto-sync expected CTC annual_max_inr from lpa_max",
                        auto_generated=True,
                    ),
                )
            if ("lpa_min" in pending_expected_ctc or "lpa_max" in pending_expected_ctc) and "display_range_qa" not in pending_expected_ctc:
                if isinstance(lpa_min, (int, float)) and isinstance(lpa_max, (int, float)):
                    fmt_min = int(lpa_min) if float(lpa_min).is_integer() else lpa_min
                    fmt_max = int(lpa_max) if float(lpa_max).is_integer() else lpa_max
                    disp = f"{fmt_min}-{fmt_max} LPA" if fmt_min != fmt_max else f"{fmt_min} LPA"
                    _add_unique(
                        expanded, seen,
                        ProfileOperation(
                            op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.display_range_qa",
                            value=disp,
                            reason="Auto-sync Q&A expected CTC display range",
                            auto_generated=True,
                        ),
                    )
            old_disp = str(cur_ctc.get("display_range_qa") or "").strip()
            if old_disp:
                impacted.extend(_find_text_occurrences(root, old_disp, exclude_files={"rules/job_rules.json"}))

    # Update meta.last_verified on any modified JSON file with a meta object
    for op in list(expanded):
        rel = normalize_rel_path(op.file)
        if op.op not in ("regenerate_summary", "delete_resume_file", "create_template", "delete_template"):
            if rel.endswith(".json") and (rel.startswith("core/") or rel.startswith("rules/")):
                if op.path != "meta.last_verified":
                    bump_meta_verified(rel)

    # Regenerate generated/profile_summary.md if any core JSON changed and summary file exists
    summary_path = root / "generated" / "profile_summary.md"
    if touched_core and summary_path.is_file():
        _add_unique(
            expanded,
            seen,
            ProfileOperation(
                op="regenerate_summary",
                file="generated/profile_summary.md",
                reason="Auto-regenerate exported PII-free profile summary after core data change",
                sensitivity="normal",
                auto_generated=True,
            ),
        )

    # Deduplicate impacted refs
    dedup_refs: List[ImpactedRef] = []
    seen_refs: set[Tuple[str, str]] = set()
    for r in impacted:
        rk = (r.location, r.note)
        if rk not in seen_refs:
            seen_refs.add(rk)
            dedup_refs.append(r)

    return expanded, dedup_refs

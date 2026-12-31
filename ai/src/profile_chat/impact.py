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
    coerce_number,
    escape_latex_text,
    find_array_element_index,
    get_at_path,
    latex_text_variants,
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
    note_prefix: str = "Contains reference to",
) -> List[ImpactedRef]:
    clean = (needle or "").strip()
    if len(clean) < 3:
        return []
    excluded = {normalize_rel_path(x) for x in (exclude_files or set())}
    variants = [clean.lower()]
    esc = escape_latex_text(clean).lower()
    if esc != variants[0]:
        variants.append(esc)

    hits: List[ImpactedRef] = []
    for rel, path in _iter_searchable_profile_files(root):
        if rel in excluded:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        low_text = text.lower()
        if not any(v in low_text for v in variants):
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            low_line = line.lower()
            if any(v in low_line for v in variants):
                hits.append(
                    ImpactedRef(
                        location=f"{rel}:L{line_no}",
                        file=rel,
                        snippet=line.strip()[:180],
                        note=f"{note_prefix} '{clean[:60]}'",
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
) -> int:
    """Replace raw and LaTeX-escaped variants of old_val -> new_val across all active templates."""
    old_clean = (old_val or "").strip()
    new_clean = (new_val or "").strip()
    if not old_clean or old_clean == new_clean:
        return 0
    variants = latex_text_variants(old_clean, new_clean)
    queued = 0
    for tpl_rel in _list_active_templates(root, bundle):
        tpl_path = root / tpl_rel
        try:
            content = tpl_path.read_text(encoding="utf-8")
        except Exception:
            continue
        for o_var, n_var in variants:
            if o_var in content:
                _add_unique(
                    expanded,
                    seen,
                    ProfileOperation(
                        op="replace_text",
                        file=tpl_rel,
                        old_text=o_var,
                        new_text=n_var,
                        replace_all=True,
                        reason=reason,
                        auto_generated=True,
                    ),
                )
                queued += 1
                break
    return queued


def _format_expected_ctc_display(lpa_min: float, lpa_max: float, bundle: ProfileBundle) -> str:
    fmt_min: Any = int(lpa_min) if float(lpa_min).is_integer() else round(float(lpa_min), 2)
    fmt_max: Any = int(lpa_max) if float(lpa_max).is_integer() else round(float(lpa_max), 2)
    template = (bundle.communication_rules.qa.expected_ctc_format or "").strip()
    if fmt_min == fmt_max:
        return f"{fmt_min} LPA"
    if template and "{lpa_min}" in template and "{lpa_max}" in template:
        return template.format(lpa_min=fmt_min, lpa_max=fmt_max)
    return f"{fmt_min}-{fmt_max} LPA"


def _extract_array_selector_id(path: str, array_name: str) -> Optional[Tuple[str, str]]:
    m = re.match(rf"^{re.escape(array_name)}\[([^=\]]+)=([^\]]+)\]", path.strip())
    if not m:
        return None
    return m.group(1).strip(), m.group(2).strip().strip("\"'")


def _cleanup_skill_id_references(
    root: Path,
    skill_id: str,
    expanded: List[ProfileOperation],
    seen: set[Tuple[Any, ...]],
) -> None:
    """Auto-remove dangling `skill_id` references from experience.json and projects.json."""
    if not skill_id:
        return
    exp_doc = _load_json_safe(root / "core/experience.json") or {}
    for role in exp_doc.get("roles") or []:
        rid = role.get("id")
        if not rid:
            continue
        for sys_item in role.get("systems") or []:
            sid = sys_item.get("id")
            if not sid:
                continue
            if skill_id in (sys_item.get("skill_ids") or []):
                _add_unique(
                    expanded,
                    seen,
                    ProfileOperation(
                        op="remove_by_id",
                        file="core/experience.json",
                        path=f"roles[id={rid}].systems[id={sid}].skill_ids",
                        match_value=skill_id,
                        reason=f"Auto-remove deleted skill_id '{skill_id}' from experience system '{sid}'",
                        auto_generated=True,
                    ),
                )
            for bl in sys_item.get("bullets") or []:
                bid = bl.get("id")
                if bid and skill_id in (bl.get("skill_ids") or []):
                    _add_unique(
                        expanded,
                        seen,
                        ProfileOperation(
                            op="remove_by_id",
                            file="core/experience.json",
                            path=f"roles[id={rid}].systems[id={sid}].bullets[id={bid}].skill_ids",
                            match_value=skill_id,
                            reason=f"Auto-remove deleted skill_id '{skill_id}' from experience bullet '{bid}'",
                            auto_generated=True,
                        ),
                    )

    proj_doc = _load_json_safe(root / "core/projects.json") or {}
    for proj in proj_doc.get("projects") or []:
        pid = proj.get("id")
        if not pid:
            continue
        if skill_id in (proj.get("skill_ids") or []):
            _add_unique(
                expanded,
                seen,
                ProfileOperation(
                    op="remove_by_id",
                    file="core/projects.json",
                    path=f"projects[id={pid}].skill_ids",
                    match_value=skill_id,
                    reason=f"Auto-remove deleted skill_id '{skill_id}' from project '{pid}'",
                    auto_generated=True,
                ),
            )
        for hl in proj.get("highlights") or []:
            hid = hl.get("id")
            if hid and skill_id in (hl.get("skill_ids") or []):
                _add_unique(
                    expanded,
                    seen,
                    ProfileOperation(
                        op="remove_by_id",
                        file="core/projects.json",
                        path=f"projects[id={pid}].highlights[id={hid}].skill_ids",
                        match_value=skill_id,
                        reason=f"Auto-remove deleted skill_id '{skill_id}' from project highlight '{hid}'",
                        auto_generated=True,
                    ),
                )


def _queue_metric_reference_syncs(
    root: Path,
    m_key: str,
    old_disp: str,
    new_disp: str,
    expanded: List[ProfileOperation],
    seen: set[Tuple[Any, ...]],
) -> None:
    """Propagate an updated canonical metric display across anchor_tokens, achievements, experience, and projects."""
    if not old_disp or not new_disp or old_disp == new_disp:
        return

    ident_doc = _load_json_safe(root / "core/identity.json") or {}
    summary_obj = ident_doc.get("summary")
    if isinstance(summary_obj, dict):
        for skey in ("master", "short_neutral"):
            stxt = summary_obj.get(skey)
            if isinstance(stxt, str) and old_disp in stxt:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="replace_text",
                        file="core/identity.json",
                        path=f"summary.{skey}",
                        old_text=old_disp,
                        new_text=new_disp,
                        replace_all=True,
                        reason=f"Auto-sync metric '{m_key}' in identity summary.{skey}",
                        auto_generated=True,
                    ),
                )

    ach = _load_json_safe(root / "core/achievements.json") or {}
    metric_obj = (ach.get("metrics") or {}).get(m_key)
    if isinstance(metric_obj, dict):
        old_tokens = list(metric_obj.get("anchor_tokens") or [])
        if old_tokens:
            new_tokens = [new_disp if str(t).strip() == old_disp else t for t in old_tokens]
            if new_tokens != old_tokens:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set",
                        file="core/achievements.json",
                        path=f"metrics.{m_key}.anchor_tokens",
                        value=new_tokens,
                        reason=f"Auto-sync anchor_tokens for metric '{m_key}'",
                        auto_generated=True,
                    ),
                )

    for idx, sh in enumerate(ach.get("signature_highlights") or []):
        if isinstance(sh, str) and old_disp in sh:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="replace_text",
                    file="core/achievements.json",
                    path=f"signature_highlights[{idx}]",
                    old_text=old_disp,
                    new_text=new_disp,
                    replace_all=True,
                    reason=f"Auto-sync metric '{m_key}' in signature_highlights",
                    auto_generated=True,
                ),
            )

    for it in ach.get("items") or []:
        if not isinstance(it, dict):
            continue
        it_id = it.get("id")
        txt = str(it.get("text") or "")
        if it_id and old_disp in txt and (m_key in (it.get("metric_refs") or []) or old_disp in txt):
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="replace_text",
                    file="core/achievements.json",
                    path=f"items[id={it_id}].text",
                    old_text=old_disp,
                    new_text=new_disp,
                    replace_all=True,
                    reason=f"Auto-sync metric '{m_key}' in achievement '{it_id}'",
                    auto_generated=True,
                ),
            )

    exp_doc = _load_json_safe(root / "core/experience.json") or {}
    for role in exp_doc.get("roles") or []:
        rid = role.get("id")
        if not rid:
            continue
        for sys_item in role.get("systems") or []:
            sid = sys_item.get("id")
            if not sid:
                continue
            for bl in sys_item.get("bullets") or []:
                bid = bl.get("id")
                btxt = str(bl.get("text") or "")
                if bid and old_disp in btxt and (m_key in (bl.get("metric_refs") or []) or old_disp in btxt):
                    _add_unique(
                        expanded, seen,
                        ProfileOperation(
                            op="replace_text",
                            file="core/experience.json",
                            path=f"roles[id={rid}].systems[id={sid}].bullets[id={bid}].text",
                            old_text=old_disp,
                            new_text=new_disp,
                            replace_all=True,
                            reason=f"Auto-sync metric '{m_key}' in experience bullet '{bid}'",
                            auto_generated=True,
                        ),
                    )
            for eb in sys_item.get("evidence_blocks") or []:
                eid = eb.get("id")
                etxt = str(eb.get("text") or "")
                if eid and old_disp in etxt and (m_key in (eb.get("metric_refs") or []) or old_disp in etxt):
                    _add_unique(
                        expanded, seen,
                        ProfileOperation(
                            op="replace_text",
                            file="core/experience.json",
                            path=f"roles[id={rid}].systems[id={sid}].evidence_blocks[id={eid}].text",
                            old_text=old_disp,
                            new_text=new_disp,
                            replace_all=True,
                            reason=f"Auto-sync metric '{m_key}' in evidence block '{eid}'",
                            auto_generated=True,
                        ),
                    )

    proj_doc = _load_json_safe(root / "core/projects.json") or {}
    for proj in proj_doc.get("projects") or []:
        pid = proj.get("id")
        if not pid:
            continue
        ptxt = str(proj.get("summary") or "")
        if old_disp in ptxt and (m_key in (proj.get("metric_refs") or []) or old_disp in ptxt):
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="replace_text",
                    file="core/projects.json",
                    path=f"projects[id={pid}].summary",
                    old_text=old_disp,
                    new_text=new_disp,
                    replace_all=True,
                    reason=f"Auto-sync metric '{m_key}' in project '{pid}' summary",
                    auto_generated=True,
                ),
            )
        for hl in proj.get("highlights") or []:
            hid = hl.get("id")
            htxt = str(hl.get("text") or "")
            if hid and old_disp in htxt and (m_key in (hl.get("metric_refs") or []) or old_disp in htxt):
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="replace_text",
                        file="core/projects.json",
                        path=f"projects[id={pid}].highlights[id={hid}].text",
                        old_text=old_disp,
                        new_text=new_disp,
                        replace_all=True,
                        reason=f"Auto-sync metric '{m_key}' in project highlight '{hid}'",
                        auto_generated=True,
                    ),
                )


def _sync_length_in_templates(
    root: Path,
    bundle: ProfileBundle,
    len_key: str,
    old_val: str,
    new_val: str,
    expanded: List[ProfileOperation],
    seen: set[Tuple[Any, ...]],
) -> None:
    """Sync \\setlength{\\key}{val} or \\def\\key{val} across master + all track templates to preserve preamble parity."""
    patterns = [
        re.compile(rf"(\\setlength\{{\\{re.escape(len_key)}\}}\{{){re.escape(old_val)}(\}})"),
        re.compile(rf"(\\def\\{re.escape(len_key)}\{{){re.escape(old_val)}(\}})"),
    ]
    for tpl_rel in _list_active_templates(root, bundle):
        tpl_path = root / tpl_rel
        try:
            tex = tpl_path.read_text(encoding="utf-8")
        except Exception:
            continue
        for pat in patterns:
            m = pat.search(tex)
            if m:
                _add_unique(
                    expanded,
                    seen,
                    ProfileOperation(
                        op="replace_text",
                        file=tpl_rel,
                        old_text=m.group(0),
                        new_text=f"{m.group(1)}{new_val}{m.group(2)}",
                        replace_all=False,
                        reason=f"Auto-sync layout length \\{len_key} ({old_val} -> {new_val}) to keep template parity",
                        auto_generated=True,
                    ),
                )
                break


def expand_and_sync_operations(
    ops: List[ProfileOperation],
    bundle: ProfileBundle,
    root: Path,
    *,
    created_resumes: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[ProfileOperation], List[ImpactedRef]]:
    """
    Expand LLM-planned operations with reusable, deterministic cross-file synchronization
    and scan all profile files + resume DB references for impacts & contradictions.
    """
    expanded: List[ProfileOperation] = []
    seen: set[Tuple[Any, ...]] = set()
    impacted: List[ImpactedRef] = []
    touched_core = False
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

    pending_identity_phone: Dict[str, str] = {}
    pending_identity_loc: Dict[str, str] = {}
    pending_comp: Dict[str, Any] = {}
    pending_expected_ctc: Dict[str, Any] = {}
    pending_avail: Dict[str, Any] = {}
    pending_role_current_flip: Dict[str, bool] = {}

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
            if path == "display_name" and isinstance(op.value, str):
                old_name = str(ident.get("display_name") or "").strip()
                new_name = op.value.strip()
                if old_name and new_name and old_name != new_name:
                    _queue_template_replacements(
                        root, bundle, old_name, new_name,
                        "Auto-sync display name in resume templates (header & PDF metadata)",
                        expanded, seen,
                    )
                    impacted.append(
                        ImpactedRef(
                            location="core/identity.json:preferred_first_name / initials",
                            file=rel,
                            snippet=f"'{old_name}' -> '{new_name}'",
                            note="Verify whether preferred_first_name, initials, or resume_download_filename should also be updated.",
                            severity="info",
                        )
                    )
            elif path == "email" and isinstance(op.value, str):
                old_email = str(ident.get("email") or "").strip()
                new_email = op.value.strip()
                if old_email and old_email != new_email:
                    _queue_template_replacements(
                        root, bundle, old_email, new_email,
                        "Auto-sync canonical email in resume templates",
                        expanded, seen,
                    )
                    impacted.extend(_find_text_occurrences(root, old_email, exclude_files={rel, *_list_active_templates(root, bundle)}))
            elif path.startswith("phone.") and isinstance(op.value, str):
                pending_identity_phone[path.split(".", 1)[1]] = op.value.strip()
            elif path == "phone" and isinstance(op.value, dict):
                for pk, pv in op.value.items():
                    if isinstance(pv, str):
                        pending_identity_phone[pk] = pv.strip()
            elif re.fullmatch(r"links\.[^.]+\.url", path) and isinstance(op.value, str):
                found, old_url = get_at_path(ident, path)
                if found and isinstance(old_url, str) and old_url.strip() and old_url.strip() != op.value.strip():
                    _queue_template_replacements(
                        root, bundle, old_url.strip(), op.value.strip(),
                        f"Auto-sync {path} in resume templates",
                        expanded, seen,
                    )
                    impacted.extend(_find_text_occurrences(root, old_url.strip(), exclude_files={rel, *_list_active_templates(root, bundle)}))
                    link_key = path.split(".")[1]
                    impacted.append(
                        ImpactedRef(
                            location=f"core/identity.json:links.{link_key}.display",
                            file=rel,
                            snippet=f"URL updated to {op.value.strip()}",
                            note=f"Check whether links.{link_key}.display text should also be updated.",
                            severity="info",
                        )
                    )
            elif path.startswith("current_location.") and isinstance(op.value, str):
                pending_identity_loc[path.split(".", 1)[1]] = op.value.strip()
            elif path == "current_location" and isinstance(op.value, dict):
                for lk, lv in op.value.items():
                    if isinstance(lv, str):
                        pending_identity_loc[lk] = lv.strip()

        # ---------- 3. core/private.json ----------
        if rel == "core/private.json":
            if path.startswith("availability.") and op.op == "set":
                pending_avail[path.split(".", 1)[1]] = op.value
            elif path == "availability" and op.op == "set" and isinstance(op.value, dict):
                for ak, av in op.value.items():
                    pending_avail[ak] = av
            elif path.startswith("compensation_current.") and op.op == "set":
                pending_comp[path.split(".", 1)[1]] = op.value
            elif path == "compensation_current" and op.op == "set" and isinstance(op.value, dict):
                for ck, cv in op.value.items():
                    pending_comp[ck] = cv

        # ---------- 4. core/experience.json ----------
        if rel == "core/experience.json":
            exp_doc = get_json(rel) or {}
            roles = exp_doc.get("roles") or []
            if op.op == "update_by_id" and path == "roles" and isinstance(op.value, dict):
                idx = find_array_element_index(roles, op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_r = roles[idx]
                    rid = str(old_r.get("id") or "")
                    if "is_current" in op.value and isinstance(op.value["is_current"], bool):
                        pending_role_current_flip[rid] = op.value["is_current"]
                    for field, label in (
                        ("company", "company name"),
                        ("base_title", "job title"),
                        ("resume_location", "resume location"),
                        ("summary_default", "role summary"),
                    ):
                        if field in op.value and isinstance(op.value[field], str):
                            old_s = str(old_r.get(field) or "").strip()
                            new_s = op.value[field].strip()
                            if old_s and old_s != new_s:
                                _queue_template_replacements(
                                    root, bundle, old_s, new_s,
                                    f"Auto-sync experience {label} in resume templates",
                                    expanded, seen,
                                )
            elif op.op == "set" and path.startswith("roles["):
                sel = _extract_array_selector_id(path, "roles")
                if sel:
                    m_key, m_val = sel
                    idx = find_array_element_index(roles, m_key, m_val) if not m_key.isdigit() else None
                    if m_key == "id" and idx is not None:
                        rid = str(roles[idx].get("id") or "")
                        if path.endswith(".is_current") and isinstance(op.value, bool):
                            pending_role_current_flip[rid] = op.value
                        for field in (".company", ".base_title", ".resume_location", ".summary_default", ".text"):
                            if path.endswith(field) and isinstance(op.value, str):
                                found, old_s = get_at_path(exp_doc, path)
                                if found and isinstance(old_s, str) and old_s.strip() and old_s.strip() != op.value.strip():
                                    _queue_template_replacements(
                                        root, bundle, old_s.strip(), op.value.strip(),
                                        f"Auto-sync experience update ({path}) in resume templates",
                                        expanded, seen,
                                    )
            elif op.op == "remove_by_id" and path == "roles" and op.match_value:
                idx = find_array_element_index(roles, op.match_key or "id", op.match_value)
                if idx is not None:
                    old_r = roles[idx]
                    if old_r.get("is_current"):
                        pending_role_current_flip[str(old_r.get("id"))] = False
                    old_ids = {str(old_r.get("id") or "")}
                    for s in old_r.get("systems") or []:
                        if s.get("id"):
                            old_ids.add(str(s["id"]))
                        for b_item in s.get("bullets") or []:
                            if b_item.get("id"):
                                old_ids.add(str(b_item["id"]))
                    for oid in old_ids:
                        if oid:
                            impacted.extend(_find_text_occurrences(root, f'"{oid}"', exclude_files={rel}, note_prefix="Dangling experience reference to"))

        # ---------- 5. core/education.json ----------
        if rel == "core/education.json":
            edu = get_json(rel) or {}
            entries = edu.get("entries") or []
            if op.op == "update_by_id" and isinstance(op.value, dict):
                idx = find_array_element_index(entries, op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_entry = entries[idx]
                    for field, label in (("degree_full", "degree"), ("institution", "institution"), ("university", "university")):
                        if field in op.value and isinstance(op.value[field], str):
                            old_s = str(old_entry.get(field) or "").strip()
                            if old_s and old_s != op.value[field].strip():
                                _queue_template_replacements(
                                    root, bundle, old_s, op.value[field].strip(),
                                    f"Auto-sync education {label} in resume templates",
                                    expanded, seen,
                                )
                    if isinstance(op.value.get("grade"), dict) and op.value["grade"].get("display"):
                        old_g = str((old_entry.get("grade") or {}).get("display") or "").strip()
                        new_g = str(op.value["grade"]["display"]).strip()
                        if old_g and old_g != new_g:
                            _queue_template_replacements(
                                root, bundle, old_g, new_g,
                                "Auto-sync education grade display in resume templates",
                                expanded, seen,
                            )
            elif op.op == "set" and isinstance(op.value, str):
                for suffix, label in (
                    ("grade.display", "education grade display"),
                    ("degree_full", "education degree"),
                    ("institution", "education institution"),
                    ("university", "education university"),
                ):
                    if path.endswith(suffix):
                        found, old_s = get_at_path(edu, path)
                        if found and isinstance(old_s, str) and old_s.strip() and old_s.strip() != op.value.strip():
                            _queue_template_replacements(
                                root, bundle, old_s.strip(), op.value.strip(),
                                f"Auto-sync {label} in resume templates",
                                expanded, seen,
                            )

        # ---------- 6. core/achievements.json (metrics, superseded_metrics & items) ----------
        if rel == "core/achievements.json":
            ach = get_json(rel) or {}
            if op.op == "set" and path.startswith("metrics."):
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
                            _queue_metric_reference_syncs(root, m_key, old_disp, new_disp, expanded, seen)
                            _queue_template_replacements(
                                root, bundle, old_disp, new_disp,
                                f"Auto-sync updated metric '{m_key}' in resume templates (including LaTeX escapes)",
                                expanded, seen,
                            )
                            impacted.extend(
                                _find_text_occurrences(
                                    root,
                                    old_disp,
                                    exclude_files={"core/achievements.json", "core/experience.json", "core/projects.json", *_list_active_templates(root, bundle)},
                                    note_prefix="Contains old metric value",
                                )
                            )
            elif op.op == "update_by_id" and path == "items" and isinstance(op.value, dict):
                idx = find_array_element_index(ach.get("items") or [], op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_it = ach["items"][idx]
                    for field, label in (("text", "achievement text"), ("title", "achievement title")):
                        if field in op.value and isinstance(op.value[field], str):
                            old_s = str(old_it.get(field) or "").strip()
                            new_s = op.value[field].strip()
                            if old_s and old_s != new_s:
                                _queue_template_replacements(
                                    root, bundle, old_s, new_s,
                                    f"Auto-sync {label} in resume templates",
                                    expanded, seen,
                                )
            elif op.op == "remove_by_id" and path == "items" and op.match_value:
                idx = find_array_element_index(ach.get("items") or [], op.match_key or "id", op.match_value)
                if idx is not None:
                    old_it = ach["items"][idx]
                    aid = str(old_it.get("id") or "")
                    tracks_doc = get_json("rules/tracks.json") or {}
                    for tid, spec in (tracks_doc.get("tracks") or {}).items():
                        if isinstance(spec, dict) and aid in (spec.get("preferred_achievements") or []):
                            _add_unique(
                                expanded,
                                seen,
                                ProfileOperation(
                                    op="remove_by_id",
                                    file="rules/tracks.json",
                                    path=f"tracks.{tid}.preferred_achievements",
                                    match_value=aid,
                                    reason=f"Auto-remove deleted achievement '{aid}' from track '{tid}' preferred_achievements",
                                    auto_generated=True,
                                ),
                            )
                    if old_it.get("title"):
                        impacted.extend(_find_text_occurrences(root, str(old_it["title"]), exclude_files={rel}))

        # ---------- 7. core/skills.json (owned <-> non-owned & dangling skill_id cleanup) ----------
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
                                reason=f"Auto-remove '{non_owned}' from known_non_owned_skills to avoid conflict with owned skill",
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
                idx = find_array_element_index(sk_doc.get("owned_skills") or [], op.match_key or "id", op.match_value)
                if idx is not None:
                    removed_sk = sk_doc["owned_skills"][idx]
                    removed_id = str(removed_sk.get("id") or "")
                    _cleanup_skill_id_references(root, removed_id, expanded, seen)
                    canon = str(removed_sk.get("canonical") or "").strip()
                    if canon:
                        impacted.extend(
                            _find_text_occurrences(root, canon, exclude_files={rel}, note_prefix="Mentions removed skill")
                        )
            elif op.op == "update_by_id" and path == "owned_skills" and isinstance(op.value, dict):
                idx = find_array_element_index(sk_doc.get("owned_skills") or [], op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_sk = sk_doc["owned_skills"][idx]
                    if "canonical" in op.value and isinstance(op.value["canonical"], str):
                        old_c = str(old_sk.get("canonical") or "").strip()
                        new_c = op.value["canonical"].strip()
                        if old_c and new_c and old_c != new_c:
                            impacted.extend(
                                _find_text_occurrences(root, old_c, exclude_files={rel}, note_prefix="Contains previous skill name")
                            )

        # ---------- 8. core/projects.json (tracks + resume templates) ----------
        if rel == "core/projects.json":
            proj_doc = get_json(rel) or {}
            projects = proj_doc.get("projects") or []
            if op.op == "remove_by_id" and path == "projects" and op.match_value:
                idx = find_array_element_index(projects, op.match_key or "id", op.match_value)
                if idx is not None:
                    p_obj = projects[idx]
                    p_id = str(p_obj.get("id") or "")
                    tracks_doc = get_json("rules/tracks.json") or {}
                    for tid, spec in (tracks_doc.get("tracks") or {}).items():
                        if isinstance(spec, dict):
                            if p_id in (spec.get("default_proof_link_ids") or []):
                                _add_unique(
                                    expanded, seen,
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
                                    expanded, seen,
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
                        impacted.extend(_find_text_occurrences(root, p_title, exclude_files={rel}, note_prefix="Mentions deleted project"))
            elif op.op == "update_by_id" and path == "projects" and isinstance(op.value, dict):
                idx = find_array_element_index(projects, op.match_key or "id", op.match_value or "")
                if idx is not None:
                    old_p = projects[idx]
                    for field, label in (
                        ("title", "project title"),
                        ("default_tech_stack", "project tech stack"),
                    ):
                        if field in op.value and isinstance(op.value[field], str):
                            old_s = str(old_p.get(field) or "").strip()
                            new_s = op.value[field].strip()
                            if old_s and old_s != new_s:
                                _queue_template_replacements(
                                    root, bundle, old_s, new_s,
                                    f"Auto-sync updated {label} in resume templates",
                                    expanded, seen,
                                )
                    if "year" in op.value and str(op.value["year"]).strip() != str(old_p.get("year") or "").strip():
                        p_title = str(op.value.get("title") or old_p.get("title") or "").strip()
                        old_yr = str(old_p.get("year") or "").strip()
                        new_yr = str(op.value["year"]).strip()
                        if p_title and old_yr and new_yr:
                            impacted.append(
                                ImpactedRef(
                                    location="templates/resume/*.tex",
                                    file="templates/resume/master_template.tex",
                                    snippet=f"{p_title} ({old_yr}) -> ({new_yr})",
                                    note="Verify project year in resume templates if this project appears there.",
                                    severity="info",
                                )
                            )
                    if isinstance(op.value.get("urls"), dict) and isinstance(old_p.get("urls"), dict):
                        for uk, new_u in op.value["urls"].items():
                            old_u = str(old_p["urls"].get(uk) or "").strip()
                            if old_u and isinstance(new_u, str) and new_u.strip() and old_u != new_u.strip():
                                _queue_template_replacements(
                                    root, bundle, old_u, new_u.strip(),
                                    f"Auto-sync updated project URL '{uk}' in resume templates",
                                    expanded, seen,
                                )
            elif op.op == "set" and path.startswith("projects[") and isinstance(op.value, str):
                for suffix, label in (
                    (".title", "project title"),
                    (".default_tech_stack", "project tech stack"),
                    (".text", "project highlight text"),
                ):
                    if path.endswith(suffix):
                        found, old_s = get_at_path(proj_doc, path)
                        if found and isinstance(old_s, str) and old_s.strip() and old_s.strip() != op.value.strip():
                            _queue_template_replacements(
                                root, bundle, old_s.strip(), op.value.strip(),
                                f"Auto-sync updated {label} in resume templates",
                                expanded, seen,
                            )
                if ".urls." in path:
                    found, old_u = get_at_path(proj_doc, path)
                    if found and isinstance(old_u, str) and old_u.strip() and old_u.strip() != op.value.strip():
                        _queue_template_replacements(
                            root, bundle, old_u.strip(), op.value.strip(),
                            f"Auto-sync updated project URL ({path}) in resume templates",
                            expanded, seen,
                        )

        # ---------- 9. core/preferences.json (geo overlap & employment catalog) ----------
        if rel == "core/preferences.json":
            prefs = get_json(rel) or {}
            locs = prefs.get("locations") or {}
            if op.op == "append" and path == "locations.preferred_cities" and isinstance(op.value, str):
                cand = op.value.strip().lower()
                for blocked in locs.get("explicit_no_cities") or []:
                    if str(blocked).strip().lower() == cand:
                        _add_unique(
                            expanded, seen,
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
                            expanded, seen,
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

        # ---------- 10. rules/job_rules.json (expected_ctc sync) ----------
        if rel == "rules/job_rules.json" and op.op == "set":
            if path.startswith("portal_search.expected_ctc."):
                pending_expected_ctc[path.split(".")[-1]] = op.value
            elif path == "portal_search.expected_ctc" and isinstance(op.value, dict):
                for ek, ev in op.value.items():
                    pending_expected_ctc[ek] = ev

        # ---------- 11. rules/resume_layout_rules.json (default_lengths -> ALL templates) ----------
        if rel == "rules/resume_layout_rules.json" and op.op == "set" and path.startswith("default_lengths."):
            len_key = path.split(".", 1)[1]
            lr_doc = get_json(rel) or {}
            old_val = (lr_doc.get("default_lengths") or {}).get(len_key)
            if isinstance(old_val, str) and isinstance(op.value, str) and old_val != op.value:
                _sync_length_in_templates(root, bundle, len_key, old_val, op.value, expanded, seen)

    # ==================== AGGREGATE INVARIANT SYNCHRONIZATIONS ====================

    # A. identity.phone formatting parity (any subfield drives siblings & templates)
    if pending_identity_phone:
        ident = get_json("core/identity.json") or {}
        old_phone = dict(ident.get("phone") or {})
        new_cc = pending_identity_phone.get("country_code", old_phone.get("country_code", ""))
        new_nat = pending_identity_phone.get("national", old_phone.get("national", ""))
        if "country_code" not in pending_identity_phone and "national" not in pending_identity_phone:
            raw_alt = (
                pending_identity_phone.get("display_hyphenated")
                or pending_identity_phone.get("display_spaced")
                or pending_identity_phone.get("e164")
                or ""
            )
            m = re.fullmatch(r"(\+\d{1,4})[\s-]?(\d{6,14})", raw_alt.strip())
            if m:
                new_cc, new_nat = m.group(1), m.group(2)
                pending_identity_phone["country_code"] = new_cc
                pending_identity_phone["national"] = new_nat
                _add_unique(expanded, seen, ProfileOperation(op="set", file="core/identity.json", path="phone.country_code", value=new_cc, reason="Auto-sync phone country code", auto_generated=True))
                _add_unique(expanded, seen, ProfileOperation(op="set", file="core/identity.json", path="phone.national", value=new_nat, reason="Auto-sync national phone digits", auto_generated=True))

        if new_cc and new_nat:
            new_hyph = f"{new_cc}-{new_nat}"
            new_spaced = f"{new_cc} {new_nat}"
            new_e164 = f"{new_cc}{new_nat}"
            for key, new_val, label in (
                ("display_hyphenated", new_hyph, "Auto-sync hyphenated phone format"),
                ("display_spaced", new_spaced, "Auto-sync spaced phone format"),
                ("e164", new_e164, "Auto-sync E.164 phone format"),
            ):
                if old_phone.get(key) != new_val and key not in pending_identity_phone:
                    _add_unique(
                        expanded, seen,
                        ProfileOperation(op="set", file="core/identity.json", path=f"phone.{key}", value=new_val, reason=label, auto_generated=True),
                    )
                old_fmt = str(old_phone.get(key) or "").strip()
                if old_fmt and old_fmt != new_val:
                    _queue_template_replacements(
                        root, bundle, old_fmt, new_val,
                        "Auto-sync canonical phone number in resume templates",
                        expanded, seen,
                    )

    # B. identity.current_location display parity & template sync
    if pending_identity_loc:
        ident = get_json("core/identity.json") or {}
        old_loc = dict(ident.get("current_location") or {})
        city = pending_identity_loc.get("city", old_loc.get("city", ""))
        state = pending_identity_loc.get("state", old_loc.get("state", ""))
        country = pending_identity_loc.get("country", old_loc.get("country", ""))
        if city and country and "display" not in pending_identity_loc:
            new_disp = f"{city}, {country}"
            if old_loc.get("display") != new_disp:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(op="set", file="core/identity.json", path="current_location.display", value=new_disp, reason="Auto-sync location display string", auto_generated=True),
                )
                if old_loc.get("display"):
                    _queue_template_replacements(root, bundle, str(old_loc["display"]), new_disp, "Auto-sync current location in resume templates", expanded, seen)
        if city and state and country and "region_display" not in pending_identity_loc:
            new_reg = f"{city}, {state}, {country}"
            if old_loc.get("region_display") != new_reg:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(op="set", file="core/identity.json", path="current_location.region_display", value=new_reg, reason="Auto-sync region display string", auto_generated=True),
                )
        impacted.append(
            ImpactedRef(
                location="core/private.json:address",
                file="core/private.json",
                snippet=f"Location updated to {city}, {state}, {country}",
                note="Verify whether private.json residential address or preferences.json preferred_cities also need updating.",
                severity="info",
            )
        )

    # C. experience.roles[*].is_current -> private.availability.currently_employed
    if pending_role_current_flip:
        exp_doc = get_json("core/experience.json") or {}
        any_current = False
        for role in exp_doc.get("roles") or []:
            rid = str(role.get("id") or "")
            eff = pending_role_current_flip.get(rid, bool(role.get("is_current")))
            if eff:
                any_current = True
                break
        priv = get_json("core/private.json") or {}
        cur_emp = (priv.get("availability") or {}).get("currently_employed")
        if cur_emp != any_current and "currently_employed" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set",
                    file="core/private.json",
                    path="availability.currently_employed",
                    value=any_current,
                    reason="Auto-sync currently_employed with active experience roles",
                    auto_generated=True,
                ),
            )
            pending_avail["currently_employed"] = any_current

    # D. private.availability FULL bidirectional invariants + auto_apply_rules sync
    if pending_avail:
        priv = get_json("core/private.json") or {}
        avail = dict(priv.get("availability") or {})
        eff_imm = pending_avail.get("is_immediate_joiner", avail.get("is_immediate_joiner"))
        raw_days = pending_avail.get("notice_period_days", avail.get("notice_period_days"))
        eff_days_num = coerce_number(raw_days)
        eff_days_int = int(round(eff_days_num)) if eff_days_num is not None else None
        eff_serving = pending_avail.get("serving_notice", avail.get("serving_notice"))
        eff_lwd = pending_avail.get("last_working_day", avail.get("last_working_day"))

        # Normalize numeric string like "0" -> 0 on notice_period_days
        if "notice_period_days" in pending_avail and eff_days_int is not None and not isinstance(pending_avail["notice_period_days"], int):
            for e_op in expanded:
                if e_op.file == "core/private.json" and e_op.path == "availability.notice_period_days":
                    e_op.value = eff_days_int

        # Bidirectional rule 1: notice_period_days == 0 -> is_immediate_joiner = True
        if "notice_period_days" in pending_avail and eff_days_int == 0 and eff_imm is not True and "is_immediate_joiner" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set", file="core/private.json", path="availability.is_immediate_joiner",
                    value=True, reason="Auto-sync: notice_period_days = 0 means immediate joiner",
                    auto_generated=True,
                ),
            )
            eff_imm = True

        # Bidirectional rule 2: notice_period_days > 0 -> is_immediate_joiner = False
        elif "notice_period_days" in pending_avail and eff_days_int is not None and eff_days_int > 0 and eff_imm is not False and "is_immediate_joiner" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set", file="core/private.json", path="availability.is_immediate_joiner",
                    value=False, reason="Auto-sync: notice_period_days > 0 means not an immediate joiner",
                    auto_generated=True,
                ),
            )
            eff_imm = False

        # Bidirectional rule 3: is_immediate_joiner == True -> notice_period_days = 0
        elif "is_immediate_joiner" in pending_avail and eff_imm is True and eff_days_int not in (0, None) and "notice_period_days" not in pending_avail:
            _add_unique(
                expanded, seen,
                ProfileOperation(
                    op="set", file="core/private.json", path="availability.notice_period_days",
                    value=0, reason="Auto-sync: immediate joiner requires notice_period_days = 0",
                    auto_generated=True,
                ),
            )
            eff_days_int = 0

        # Bidirectional rule 4: is_immediate_joiner == False with notice_period_days == 0 -> warn user!
        elif "is_immediate_joiner" in pending_avail and eff_imm is False and eff_days_int == 0 and "notice_period_days" not in pending_avail:
            impacted.append(
                ImpactedRef(
                    location="core/private.json:availability.notice_period_days",
                    file="core/private.json",
                    snippet="is_immediate_joiner=false while notice_period_days=0",
                    note="Please specify your actual notice_period_days (e.g. 15, 30, 60, or 90) so availability fields stay consistent.",
                    severity="warning",
                )
            )

        # Serving notice consistency warnings
        if "serving_notice" in pending_avail:
            if eff_serving is True and not eff_lwd:
                impacted.append(
                    ImpactedRef(
                        location="core/private.json:availability.last_working_day",
                        file="core/private.json",
                        snippet="serving_notice=true while last_working_day is null",
                        note="Validator recommends setting last_working_day (YYYY-MM-DD) when serving notice.",
                        severity="warning",
                    )
                )
            elif eff_serving is False and eff_lwd:
                impacted.append(
                    ImpactedRef(
                        location="core/private.json:availability.last_working_day",
                        file="core/private.json",
                        snippet=f"serving_notice=false while last_working_day is '{eff_lwd}'",
                        note="Consider clearing last_working_day if you are no longer serving notice.",
                        severity="info",
                    )
                )

        # Sync rules/auto_apply_rules.json preferred_options for availability rules
        aar = get_json("rules/auto_apply_rules.json") or {}
        aar_rules = aar.get("rules") or []
        for r in aar_rules:
            if not isinstance(r, dict):
                continue
            rid = r.get("id")
            if rid == "availability_notice_period_days" and eff_imm is False:
                opts = r.get("preferred_options") or []
                cleaned = [o for o in opts if "immediate" not in str(o).lower()]
                if len(cleaned) != len(opts):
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
            elif rid == "availability_serving_notice" and "serving_notice" in pending_avail and isinstance(eff_serving, bool):
                desired_opts = (
                    ["Yes", "Currently serving notice period", "Serving notice period", "Yes, serving notice period"]
                    if eff_serving
                    else ["No", "Not serving notice"]
                )
                if r.get("preferred_options") != desired_opts:
                    _add_unique(
                        expanded, seen,
                        ProfileOperation(
                            op="update_by_id",
                            file="rules/auto_apply_rules.json",
                            path="rules",
                            match_key="id",
                            match_value="availability_serving_notice",
                            value={"preferred_options": desired_opts},
                            reason=f"Auto-sync serving notice form options for serving_notice={eff_serving}",
                            auto_generated=True,
                        ),
                    )

    # E. private.compensation_current 3-way invariant solver (fixed + variable == annual_ctc_inr)
    if pending_comp:
        priv = get_json("core/private.json") or {}
        comp = dict(priv.get("compensation_current") or {})
        eff_total = coerce_number(pending_comp.get("annual_ctc_inr", comp.get("annual_ctc_inr")))
        eff_fix = coerce_number(pending_comp.get("fixed_inr", comp.get("fixed_inr")))
        eff_var = coerce_number(pending_comp.get("variable_inr", comp.get("variable_inr")))

        has_total = "annual_ctc_inr" in pending_comp
        has_fix = "fixed_inr" in pending_comp
        has_var = "variable_inr" in pending_comp

        if eff_fix is not None and eff_var is not None and not has_total and (has_fix or has_var):
            derived_total = round(eff_fix + eff_var, 2)
            if eff_total is None or abs(derived_total - eff_total) > 1.0:
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/private.json", path="compensation_current.annual_ctc_inr",
                        value=int(derived_total) if derived_total.is_integer() else derived_total,
                        reason="Auto-sync: annual_ctc_inr = fixed_inr + variable_inr",
                        auto_generated=True,
                    ),
                )
        elif eff_total is not None and eff_fix is not None and has_total and has_fix and not has_var:
            derived_var = round(eff_total - eff_fix, 2)
            if derived_var >= 0 and (eff_var is None or abs(derived_var - eff_var) > 1.0):
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/private.json", path="compensation_current.variable_inr",
                        value=int(derived_var) if derived_var.is_integer() else derived_var,
                        reason="Auto-sync: variable_inr = annual_ctc_inr - fixed_inr",
                        auto_generated=True,
                    ),
                )
        elif eff_total is not None and eff_var is not None and has_total and has_var and not has_fix:
            derived_fix = round(eff_total - eff_var, 2)
            if derived_fix >= 0 and (eff_fix is None or abs(derived_fix - eff_fix) > 1.0):
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="core/private.json", path="compensation_current.fixed_inr",
                        value=int(derived_fix) if derived_fix.is_integer() else derived_fix,
                        reason="Auto-sync: fixed_inr = annual_ctc_inr - variable_inr",
                        auto_generated=True,
                    ),
                )
        elif (
            eff_total is not None
            and eff_fix is not None
            and eff_var is not None
            and abs((eff_fix + eff_var) - eff_total) > 1.0
        ):
            impacted.append(
                ImpactedRef(
                    location="core/private.json:compensation_current",
                    file="core/private.json",
                    snippet=f"fixed ({eff_fix:,.0f}) + variable ({eff_var:,.0f}) != annual_ctc_inr ({eff_total:,.0f})",
                    note="Validator requires fixed_inr + variable_inr == annual_ctc_inr. Please specify how fixed and variable should be split.",
                    severity="warning",
                )
            )

    # F. job_rules.portal_search.expected_ctc (bidirectional LPA <-> INR + dynamic format from communication_rules)
    if pending_expected_ctc:
        jr = get_json("rules/job_rules.json") or {}
        ps = jr.get("portal_search") or {}
        cur_ctc = dict(ps.get("expected_ctc") or {})
        currency = str(pending_expected_ctc.get("currency", cur_ctc.get("currency", "INR"))).upper()

        if currency == "INR":
            lpa_min = coerce_number(pending_expected_ctc.get("lpa_min", cur_ctc.get("lpa_min")))
            lpa_max = coerce_number(pending_expected_ctc.get("lpa_max", cur_ctc.get("lpa_max")))
            ann_min = coerce_number(pending_expected_ctc.get("annual_min_inr", cur_ctc.get("annual_min_inr")))
            ann_max = coerce_number(pending_expected_ctc.get("annual_max_inr", cur_ctc.get("annual_max_inr")))

            has_lpa_min = "lpa_min" in pending_expected_ctc
            has_lpa_max = "lpa_max" in pending_expected_ctc
            has_ann_min = "annual_min_inr" in pending_expected_ctc
            has_ann_max = "annual_max_inr" in pending_expected_ctc

            if has_lpa_min and not has_ann_min and lpa_min is not None:
                ann_min = float(int(round(lpa_min * 100000)))
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_min_inr",
                        value=int(ann_min), reason="Auto-sync expected CTC annual_min_inr from lpa_min", auto_generated=True,
                    ),
                )
            elif has_ann_min and not has_lpa_min and ann_min is not None:
                raw_lpa = round(ann_min / 100000.0, 2)
                lpa_min = float(int(raw_lpa)) if raw_lpa.is_integer() else raw_lpa
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.lpa_min",
                        value=int(lpa_min) if lpa_min.is_integer() else lpa_min,
                        reason="Auto-sync expected CTC lpa_min from annual_min_inr", auto_generated=True,
                    ),
                )

            if has_lpa_max and not has_ann_max and lpa_max is not None:
                ann_max = float(int(round(lpa_max * 100000)))
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.annual_max_inr",
                        value=int(ann_max), reason="Auto-sync expected CTC annual_max_inr from lpa_max", auto_generated=True,
                    ),
                )
            elif has_ann_max and not has_lpa_max and ann_max is not None:
                raw_lpa = round(ann_max / 100000.0, 2)
                lpa_max = float(int(raw_lpa)) if raw_lpa.is_integer() else raw_lpa
                _add_unique(
                    expanded, seen,
                    ProfileOperation(
                        op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.lpa_max",
                        value=int(lpa_max) if lpa_max.is_integer() else lpa_max,
                        reason="Auto-sync expected CTC lpa_max from annual_max_inr", auto_generated=True,
                    ),
                )

            # Update display_range_qa using configured format in communication_rules.qa.expected_ctc_format
            if (has_lpa_min or has_lpa_max or has_ann_min or has_ann_max) and "display_range_qa" not in pending_expected_ctc:
                if lpa_min is not None and lpa_max is not None:
                    disp = _format_expected_ctc_display(lpa_min, lpa_max, bundle)
                    if cur_ctc.get("display_range_qa") != disp:
                        _add_unique(
                            expanded, seen,
                            ProfileOperation(
                                op="set", file="rules/job_rules.json", path="portal_search.expected_ctc.display_range_qa",
                                value=disp, reason="Auto-sync Q&A expected CTC display range using communication_rules format", auto_generated=True,
                            ),
                        )

            cutshort_min = coerce_number((ps.get("cutshort") or {}).get("min_salary_inr"))
            if cutshort_min is not None and ann_max is not None and cutshort_min > ann_max:
                impacted.append(
                    ImpactedRef(
                        location="rules/job_rules.json:portal_search.cutshort.min_salary_inr",
                        file="rules/job_rules.json",
                        snippet=f"Cutshort min_salary_inr ({cutshort_min:,.0f}) > expected max ({ann_max:,.0f})",
                        note="Cutshort minimum salary filter is above your new expected CTC ceiling — consider updating it.",
                        severity="warning",
                    )
                )
            elif cutshort_min is not None and ann_min is not None and abs(cutshort_min - ann_min) >= 200000:
                impacted.append(
                    ImpactedRef(
                        location="rules/job_rules.json:portal_search.cutshort.min_salary_inr",
                        file="rules/job_rules.json",
                        snippet=f"Cutshort min_salary_inr={cutshort_min:,.0f} vs expected_ctc min={ann_min:,.0f}",
                        note="Review whether Cutshort's min_salary_inr or Naukri's ctc_filters should also be updated.",
                        severity="info",
                    )
                )
            old_disp = str(cur_ctc.get("display_range_qa") or "").strip()
            if old_disp:
                impacted.extend(_find_text_occurrences(root, old_disp, exclude_files={"rules/job_rules.json"}))

    # G. Bump meta.last_verified on modified JSON files (once per file)
    modified_json_files = {
        normalize_rel_path(op.file)
        for op in list(expanded)
        if op.op not in ("regenerate_summary", "delete_resume_file", "create_template", "delete_template")
        and normalize_rel_path(op.file).endswith(".json")
        and (normalize_rel_path(op.file).startswith("core/") or normalize_rel_path(op.file).startswith("rules/"))
        and op.path != "meta.last_verified"
    }
    for rel in sorted(modified_json_files):
        bump_meta_verified(rel)

    # H. Always regenerate generated/profile_summary.md last when any core JSON changed and it exists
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

    dedup_refs: List[ImpactedRef] = []
    seen_refs: set[Tuple[str, str]] = set()
    for r in impacted:
        rk = (r.location, r.note)
        if rk not in seen_refs:
            seen_refs.add(rk)
            dedup_refs.append(r)

    return expanded, dedup_refs

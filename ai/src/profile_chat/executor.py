"""Dry-run change planning, atomic application, rollback, and post-write verification."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from profile_chat.operations import (
    ChangeAction,
    ChangeItem,
    ProfileOperation,
    VerificationReport,
    classify_operation_sensitivity,
    deep_merge_dicts,
    find_array_element_index,
    get_at_path,
    is_allowed_profile_path,
    is_allowed_resume_path,
    normalize_rel_path,
    resolve_inside,
    resolve_parent_for_set,
)
from profile_store.exporter import export_profile_summary
from profile_store.loader import get_master_resume_template_path, load_profile_bundle
from profile_store.paths import get_profile_root, get_repo_root
from profile_store.schema_check import validate_against_schema
from profile_store.validator import validate_profile


def _preview_value(val: Any, max_len: int = 240) -> Any:
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, str):
        return val if len(val) <= max_len else val[:max_len] + "…"
    try:
        dumped = json.dumps(val, ensure_ascii=False)
        if len(dumped) <= max_len:
            return val
        return dumped[:max_len] + "…"
    except Exception:
        s = str(val)
        return s if len(s) <= max_len else s[:max_len] + "…"


def _atomic_write_bytes(abs_path: Path, data: bytes) -> None:
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{abs_path.name}.", suffix=".tmp", dir=str(abs_path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, abs_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _apply_json_op(doc: Dict[str, Any], op: ProfileOperation) -> Tuple[ChangeAction, str, Any, Any]:
    """Mutate `doc` in memory according to `op`. Returns (action, location, before, after)."""
    path = (op.path or "").strip()

    if op.op == "set":
        if not path:
            raise ValueError(f"'set' operation on {op.file} requires 'path'.")
        existed, before = get_at_path(doc, path)
        container, key = resolve_parent_for_set(doc, path)
        container[key] = copy.deepcopy(op.value)
        action: ChangeAction = "sync" if op.auto_generated else ("update" if existed else "add")
        return action, path, _preview_value(before) if existed else None, _preview_value(op.value)

    if op.op == "delete":
        if not path:
            raise ValueError(f"'delete' operation on {op.file} requires 'path'.")
        existed, before = get_at_path(doc, path)
        if not existed:
            raise ValueError(f"Path '{path}' does not exist in {op.file}.")
        container, key = resolve_parent_for_set(doc, path)
        if isinstance(container, list) and isinstance(key, int):
            container.pop(key)
        elif isinstance(container, dict):
            container.pop(str(key), None)
        return "remove", path, _preview_value(before), None

    if op.op == "append":
        if not path:
            raise ValueError(f"'append' operation on {op.file} requires 'path'.")
        existed, target = get_at_path(doc, path)
        if not existed:
            container, key = resolve_parent_for_set(doc, path)
            container[key] = []
            target = container[key]
        if not isinstance(target, list):
            raise ValueError(f"Target '{path}' in {op.file} is not an array.")

        # Deduplicate cleanly for primitives and dicts with id/canonical/name
        val = copy.deepcopy(op.value)
        already_exists = False
        if isinstance(val, str):
            low = val.strip().lower()
            already_exists = any(isinstance(x, str) and x.strip().lower() == low for x in target)
        elif isinstance(val, dict):
            for id_field in ("id", "canonical", "name", "label"):
                if id_field in val and val[id_field] is not None:
                    needle = str(val[id_field]).strip().lower()
                    if any(isinstance(x, dict) and str(x.get(id_field, "")).strip().lower() == needle for x in target):
                        already_exists = True
                        break
        else:
            already_exists = val in target

        if not already_exists:
            target.append(val)
        return ("sync" if op.auto_generated else "add"), path, None if not already_exists else _preview_value(val), _preview_value(val)

    if op.op == "update_by_id":
        if not path or op.match_value is None:
            raise ValueError(f"'update_by_id' on {op.file} requires 'path' and 'match_value'.")
        existed, target = get_at_path(doc, path)
        if not existed or not isinstance(target, list):
            raise ValueError(f"Array '{path}' not found in {op.file}.")
        match_key = op.match_key or "id"
        idx = find_array_element_index(target, match_key, op.match_value)
        if idx is None:
            raise ValueError(f"No element in '{path}' with {match_key}='{op.match_value}' in {op.file}.")
        before = copy.deepcopy(target[idx])
        if isinstance(target[idx], dict) and isinstance(op.value, dict):
            target[idx] = deep_merge_dicts(target[idx], op.value)
        else:
            target[idx] = copy.deepcopy(op.value)
        loc = f"{path}[{match_key}={op.match_value}]"
        return ("sync" if op.auto_generated else "update"), loc, _preview_value(before), _preview_value(target[idx])

    if op.op == "remove_by_id":
        if not path or op.match_value is None:
            raise ValueError(f"'remove_by_id' on {op.file} requires 'path' and 'match_value'.")
        existed, target = get_at_path(doc, path)
        if not existed or not isinstance(target, list):
            raise ValueError(f"Array '{path}' not found in {op.file}.")
        match_key = op.match_key or "id"
        idx = find_array_element_index(target, match_key, op.match_value)
        if idx is None:
            raise ValueError(f"No element in '{path}' with {match_key}='{op.match_value}' in {op.file}.")
        removed = target.pop(idx)
        loc = f"{path}[{match_key}={op.match_value}]"
        return ("sync" if op.auto_generated else "remove"), loc, _preview_value(removed), None

    if op.op == "replace_text":
        if not op.old_text:
            raise ValueError(f"'replace_text' on {op.file} requires 'old_text'.")
        new_text = op.new_text if op.new_text is not None else ""
        if path:
            existed, cur = get_at_path(doc, path)
            if not existed or not isinstance(cur, str):
                raise ValueError(f"String path '{path}' not found in {op.file}.")
            if op.old_text not in cur:
                raise ValueError(f"Text '{op.old_text[:60]}' not found at '{path}' in {op.file}.")
            updated = cur.replace(op.old_text, new_text) if op.replace_all else cur.replace(op.old_text, new_text, 1)
            container, key = resolve_parent_for_set(doc, path)
            container[key] = updated
            return ("sync" if op.auto_generated else "replace"), path, _preview_value(cur), _preview_value(updated)
        raise ValueError(f"'replace_text' on JSON file {op.file} requires a string 'path'.")

    raise ValueError(f"Unsupported JSON operation: {op.op}")


def _validate_staged_json(rel: str, data: Dict[str, Any], root: Path) -> List[str]:
    base = Path(rel).name
    if not (rel.startswith("core/") or rel.startswith("rules/")) or not base.endswith(".json"):
        return []
    key = base.replace(".example.json", "").replace(".json", "")
    schema_path = root / "schemas" / f"{key}.schema.json"
    if not schema_path.is_file():
        return []
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        return validate_against_schema(data, schema, label=rel)
    except Exception:
        return []


def build_change_plan(
    ops: List[ProfileOperation],
    root: Optional[Path] = None,
) -> Tuple[List[ChangeItem], List[str], List[str]]:
    """
    Dry-run all operations in memory without modifying disk.
    Returns (change_items, planning_errors, staged_schema_errors).
    """
    profile_root = root or get_profile_root()
    repo_root = get_repo_root()
    changes: List[ChangeItem] = []
    plan_errors: List[str] = []
    schema_errors: List[str] = []

    staged_json: Dict[str, Dict[str, Any]] = {}
    staged_text: Dict[str, str] = {}

    for op in ops:
        rel = normalize_rel_path(op.file)
        sens, _ = classify_operation_sensitivity(op)

        try:
            if op.op == "regenerate_summary":
                changes.append(
                    ChangeItem(
                        file="generated/profile_summary.md",
                        location="generated summary export",
                        action="regenerate",
                        before="existing summary",
                        after="regenerated from updated core/*.json",
                        reason=op.reason,
                        sensitivity="normal",
                        auto_synced=op.auto_generated,
                    )
                )
                continue

            if op.op == "delete_resume_file":
                if not is_allowed_resume_path(rel):
                    raise ValueError(f"Disallowed resume path: '{rel}'.")
                abs_resume = resolve_inside(repo_root, rel)
                if not abs_resume or not abs_resume.is_file():
                    raise ValueError(f"Resume PDF not found: '{rel}'.")
                changes.append(
                    ChangeItem(
                        file=rel,
                        location="PDF file on disk",
                        action="delete_file",
                        before=f"{abs_resume.name} ({abs_resume.stat().st_size:,} bytes)",
                        after=None,
                        reason=op.reason,
                        sensitivity="destructive",
                        auto_synced=op.auto_generated,
                    )
                )
                continue

            if op.op == "create_template":
                allowed, writable, kind = is_allowed_profile_path(rel)
                if not allowed or not writable or kind != "latex":
                    raise ValueError(f"Invalid template path: '{rel}'.")
                abs_tpl = resolve_inside(profile_root, rel)
                if not abs_tpl:
                    raise ValueError(f"Invalid template path: '{rel}'.")
                if abs_tpl.exists():
                    raise ValueError(f"Template '{rel}' already exists.")
                content = op.value if isinstance(op.value, str) else ""
                changes.append(
                    ChangeItem(
                        file=rel,
                        location="new LaTeX template",
                        action="create_file",
                        before=None,
                        after=f"{len(content)} chars" if content else "cloned from master_template.tex",
                        reason=op.reason,
                        sensitivity=sens,
                        auto_synced=op.auto_generated,
                    )
                )
                continue

            if op.op == "delete_template":
                allowed, writable, kind = is_allowed_profile_path(rel)
                if not allowed or not writable or kind != "latex" or rel.endswith(".example.tex"):
                    raise ValueError(f"Cannot delete template '{rel}'.")
                abs_tpl = resolve_inside(profile_root, rel)
                if not abs_tpl or not abs_tpl.is_file():
                    raise ValueError(f"Template '{rel}' not found.")
                changes.append(
                    ChangeItem(
                        file=rel,
                        location="LaTeX template file",
                        action="delete_file",
                        before=f"{abs_tpl.name} ({abs_tpl.stat().st_size:,} bytes)",
                        after=None,
                        reason=op.reason,
                        sensitivity="destructive",
                        auto_synced=op.auto_generated,
                    )
                )
                continue

            allowed, writable, kind = is_allowed_profile_path(rel)
            if not allowed or not writable:
                raise ValueError(f"File '{rel}' is not writable.")
            abs_path = resolve_inside(profile_root, rel)
            if not abs_path or not abs_path.is_file():
                raise ValueError(f"Profile file not found: '{rel}'.")

            if kind == "json":
                if rel not in staged_json:
                    staged_json[rel] = json.loads(abs_path.read_text(encoding="utf-8"))
                action, loc, before, after = _apply_json_op(staged_json[rel], op)
                changes.append(
                    ChangeItem(
                        file=rel,
                        location=loc,
                        action=action,
                        before=before,
                        after=after,
                        reason=op.reason,
                        sensitivity=sens,
                        auto_synced=op.auto_generated,
                    )
                )
            else:
                if op.op != "replace_text":
                    if op.op == "set" and isinstance(op.value, str):
                        if rel not in staged_text:
                            staged_text[rel] = abs_path.read_text(encoding="utf-8")
                        before = _preview_value(staged_text[rel])
                        staged_text[rel] = op.value
                        changes.append(
                            ChangeItem(
                                file=rel,
                                location="full file",
                                action="update",
                                before=before,
                                after=_preview_value(op.value),
                                reason=op.reason,
                                sensitivity=sens,
                                auto_synced=op.auto_generated,
                            )
                        )
                        continue
                    raise ValueError(f"Unsupported operation '{op.op}' for {kind} file '{rel}'.")
                if not op.old_text:
                    raise ValueError(f"'replace_text' on {rel} requires 'old_text'.")
                if rel not in staged_text:
                    staged_text[rel] = abs_path.read_text(encoding="utf-8")
                cur = staged_text[rel]
                if op.old_text not in cur:
                    raise ValueError(f"Text '{op.old_text[:60]}' not found in {rel}.")
                new_text = op.new_text if op.new_text is not None else ""
                staged_text[rel] = cur.replace(op.old_text, new_text) if op.replace_all else cur.replace(op.old_text, new_text, 1)
                changes.append(
                    ChangeItem(
                        file=rel,
                        location="text replacement",
                        action="sync" if op.auto_generated else "replace",
                        before=_preview_value(op.old_text),
                        after=_preview_value(new_text),
                        reason=op.reason,
                        sensitivity=sens,
                        auto_synced=op.auto_generated,
                    )
                )
        except Exception as err:
            plan_errors.append(f"{rel}: {err}")

    for rel, doc in staged_json.items():
        errs = _validate_staged_json(rel, doc, profile_root)
        for e in errs[:8]:
            schema_errors.append(f"{rel}: {e}")

    return changes, plan_errors, schema_errors


def _values_match(actual: Any, expected: Any) -> bool:
    if isinstance(actual, dict) and isinstance(expected, dict):
        return all(k in actual and _values_match(actual[k], v) for k, v in expected.items())
    if isinstance(actual, (int, float)) and not isinstance(actual, bool) and isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return abs(float(actual) - float(expected)) < 1e-6
    return actual == expected


def _verify_readback(ops: List[ProfileOperation], profile_root: Path, repo_root: Path) -> Tuple[int, List[str]]:
    checks = 0
    failures: List[str] = []
    for op in ops:
        rel = normalize_rel_path(op.file)
        if op.op == "regenerate_summary":
            checks += 1
            if not (profile_root / "generated" / "profile_summary.md").is_file():
                failures.append("generated/profile_summary.md missing after regeneration.")
            continue
        if op.op == "delete_resume_file":
            checks += 1
            abs_r = resolve_inside(repo_root, rel)
            if abs_r and abs_r.exists():
                failures.append(f"Resume PDF still exists after deletion: {rel}")
            continue
        if op.op == "delete_template":
            checks += 1
            abs_t = resolve_inside(profile_root, rel)
            if abs_t and abs_t.exists():
                failures.append(f"Template still exists after deletion: {rel}")
            continue
        if op.op == "create_template":
            checks += 1
            abs_t = resolve_inside(profile_root, rel)
            if not abs_t or not abs_t.is_file():
                failures.append(f"Created template missing on disk: {rel}")
            continue

        abs_path = resolve_inside(profile_root, rel)
        if not abs_path or not abs_path.is_file():
            checks += 1
            failures.append(f"Modified file missing after write: {rel}")
            continue

        _, _, kind = is_allowed_profile_path(rel)
        if kind == "json":
            checks += 1
            try:
                doc = json.loads(abs_path.read_text(encoding="utf-8"))
            except Exception as err:
                failures.append(f"{rel}: invalid JSON after write ({err})")
                continue
            path = (op.path or "").strip()
            if op.op == "set" and path:
                found, actual = get_at_path(doc, path)
                if not found or not _values_match(actual, op.value):
                    failures.append(f"{rel}:{path} readback mismatch after set.")
            elif op.op == "delete" and path:
                found, _ = get_at_path(doc, path)
                if found:
                    failures.append(f"{rel}:{path} still present after delete.")
            elif op.op == "append" and path:
                found, arr = get_at_path(doc, path)
                if not found or not isinstance(arr, list):
                    failures.append(f"{rel}:{path} not an array after append.")
                elif isinstance(op.value, str):
                    low = op.value.strip().lower()
                    if not any(isinstance(x, str) and x.strip().lower() == low for x in arr):
                        failures.append(f"{rel}:{path} missing appended value '{op.value}'.")
                elif isinstance(op.value, dict):
                    matched = any(isinstance(x, dict) and _values_match(x, op.value) for x in arr)
                    if not matched:
                        for id_field in ("id", "canonical", "name", "label"):
                            if op.value.get(id_field) is not None:
                                needle = str(op.value[id_field]).strip().lower()
                                matched = any(
                                    isinstance(x, dict) and str(x.get(id_field, "")).strip().lower() == needle
                                    for x in arr
                                )
                                break
                    if not matched:
                        failures.append(f"{rel}:{path} missing appended object.")
                elif op.value not in arr:
                    failures.append(f"{rel}:{path} missing appended element.")
            elif op.op == "remove_by_id" and path and op.match_value is not None:
                found, arr = get_at_path(doc, path)
                if found and isinstance(arr, list):
                    idx = find_array_element_index(arr, op.match_key or "id", op.match_value)
                    if idx is not None:
                        failures.append(f"{rel}:{path}[{op.match_key or 'id'}={op.match_value}] still exists after remove.")
            elif op.op == "update_by_id" and path and op.match_value is not None:
                found, arr = get_at_path(doc, path)
                if not found or not isinstance(arr, list):
                    failures.append(f"{rel}:{path} missing after update_by_id.")
                else:
                    idx = find_array_element_index(arr, op.match_key or "id", op.match_value)
                    if idx is None:
                        failures.append(f"{rel}:{path}[{op.match_key or 'id'}={op.match_value}] not found after update.")
                    elif isinstance(op.value, dict) and isinstance(arr[idx], dict):
                        if not _values_match(arr[idx], op.value):
                            failures.append(f"{rel}:{path}[{op.match_key or 'id'}={op.match_value}] updated fields did not match on disk.")
                    elif not _values_match(arr[idx], op.value):
                        failures.append(f"{rel}:{path}[{op.match_key or 'id'}={op.match_value}] value mismatch on disk.")
        else:
            checks += 1
            text = abs_path.read_text(encoding="utf-8")
            if op.op == "replace_text":
                if op.new_text and op.new_text not in text:
                    failures.append(f"{rel}: expected replacement text not found after write.")
                elif not op.new_text and op.replace_all and op.old_text and op.old_text in text:
                    failures.append(f"{rel}: removed text still present after replace_all deletion.")

    return checks, failures


def apply_change_plan(
    ops: List[ProfileOperation],
    root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Atomically apply operations to disk, verify readback & full profile validation,
    and roll back ALL modified files if new validation errors are introduced.
    """
    profile_root = root or get_profile_root()
    repo_root = get_repo_root()

    baseline_validation = validate_profile()
    baseline_errors = set(baseline_validation.get("errors") or [])
    hash_before = baseline_validation.get("profile_hash")

    # Stage & dry-run first
    changes, plan_errors, _ = build_change_plan(ops, root=profile_root)
    if plan_errors:
        return {
            "applied": False,
            "changes": [c.model_dump() for c in changes],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "error": "Could not apply changes: " + " | ".join(plan_errors),
            "verification": VerificationReport(
                ok=False,
                readback_verified=False,
                validation_ok=False,
                validation_errors=plan_errors,
                new_validation_errors=plan_errors,
                profile_hash_before=hash_before,
                profile_hash_after=hash_before,
            ).model_dump(),
        }

    # Snapshot every file we might touch for rollback (profile files only; resume deletions guarded explicitly)
    backups: Dict[Path, Optional[bytes]] = {}
    def backup_path(abs_path: Path) -> None:
        if abs_path not in backups:
            backups[abs_path] = abs_path.read_bytes() if abs_path.is_file() else None

    def rollback_all() -> None:
        for abs_path, old_bytes in backups.items():
            try:
                if old_bytes is None:
                    if abs_path.exists():
                        abs_path.unlink()
                else:
                    _atomic_write_bytes(abs_path, old_bytes)
            except Exception:
                pass
        load_profile_bundle(force_reload=True)

    modified_files: List[str] = []
    deleted_resume_paths: List[str] = []
    wants_summary = False
    pending_resume_deletes: List[Tuple[str, Path]] = []

    try:
        # Apply profile file edits in memory per file, then write atomically
        loaded_json: Dict[str, Tuple[Path, Dict[str, Any]]] = {}
        loaded_text: Dict[str, Tuple[Path, str]] = {}

        for op in ops:
            rel = normalize_rel_path(op.file)
            if op.op == "regenerate_summary":
                wants_summary = True
                continue
            if op.op == "delete_resume_file":
                if not is_allowed_resume_path(rel):
                    raise ValueError(f"Disallowed resume path: '{rel}'.")
                abs_resume = resolve_inside(repo_root, rel)
                if not abs_resume or not abs_resume.is_file():
                    raise ValueError(f"Resume PDF not found: '{rel}'.")
                pending_resume_deletes.append((rel, abs_resume))
                continue
            if op.op == "create_template":
                allowed, writable, kind = is_allowed_profile_path(rel)
                if not allowed or not writable or kind != "latex":
                    raise ValueError(f"Invalid template path: '{rel}'.")
                abs_tpl = resolve_inside(profile_root, rel)
                if not abs_tpl:
                    raise ValueError(f"Invalid template path: '{rel}'.")
                if abs_tpl.exists():
                    raise ValueError(f"Template '{rel}' already exists.")
                backup_path(abs_tpl)
                content = op.value if isinstance(op.value, str) and op.value.strip() else ""
                if not content:
                    master = get_master_resume_template_path()
                    content = master.read_text(encoding="utf-8") if master.is_file() else ""
                _atomic_write_bytes(abs_tpl, content.encode("utf-8"))
                modified_files.append(rel)
                continue
            if op.op == "delete_template":
                allowed, writable, kind = is_allowed_profile_path(rel)
                if not allowed or not writable or kind != "latex":
                    raise ValueError(f"Invalid template path: '{rel}'.")
                abs_tpl = resolve_inside(profile_root, rel)
                if not abs_tpl or not abs_tpl.is_file():
                    raise ValueError(f"Template '{rel}' not found.")
                backup_path(abs_tpl)
                abs_tpl.unlink()
                modified_files.append(rel)
                continue

            allowed, writable, kind = is_allowed_profile_path(rel)
            if not allowed or not writable:
                raise ValueError(f"File '{rel}' is not writable.")
            abs_path = resolve_inside(profile_root, rel)
            if not abs_path or not abs_path.is_file():
                raise ValueError(f"Profile file not found: '{rel}'.")
            backup_path(abs_path)

            if kind == "json":
                if rel not in loaded_json:
                    loaded_json[rel] = (abs_path, json.loads(abs_path.read_text(encoding="utf-8")))
                _apply_json_op(loaded_json[rel][1], op)
            else:
                if rel not in loaded_text:
                    loaded_text[rel] = (abs_path, abs_path.read_text(encoding="utf-8"))
                cur_abs, cur_txt = loaded_text[rel]
                if op.op == "set" and isinstance(op.value, str):
                    loaded_text[rel] = (cur_abs, op.value)
                elif op.op == "replace_text" and op.old_text:
                    new_txt = op.new_text if op.new_text is not None else ""
                    updated = cur_txt.replace(op.old_text, new_txt) if op.replace_all else cur_txt.replace(op.old_text, new_txt, 1)
                    loaded_text[rel] = (cur_abs, updated)

        # Write staged JSON & text files atomically
        for rel, (abs_path, data) in loaded_json.items():
            encoded = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            _atomic_write_bytes(abs_path, encoded)
            modified_files.append(rel)

        for rel, (abs_path, content) in loaded_text.items():
            _atomic_write_bytes(abs_path, content.encode("utf-8"))
            modified_files.append(rel)

        # Validate profile BEFORE deleting any resume PDFs (so rollback is 100% clean if validation fails)
        profile_ops_only = [o for o in ops if o.op not in ("delete_resume_file", "regenerate_summary")]
        if profile_ops_only:
            load_profile_bundle(force_reload=True)
            post_validation = validate_profile()
            post_errors = list(post_validation.get("errors") or [])
            new_errors = [e for e in post_errors if e not in baseline_errors]
            if new_errors:
                rollback_all()
                return {
                    "applied": False,
                    "changes": [c.model_dump() for c in changes],
                    "modifiedFiles": [],
                    "deletedResumePaths": [],
                    "error": "Changes were rolled back because validation failed: " + " | ".join(new_errors[:6]),
                    "verification": VerificationReport(
                        ok=False,
                        readback_verified=False,
                        validation_ok=False,
                        validation_errors=post_errors,
                        new_validation_errors=new_errors,
                        warnings=list(post_validation.get("warnings") or []),
                        rolled_back=True,
                        profile_hash_before=hash_before,
                        profile_hash_after=load_profile_bundle(force_reload=True).profile_hash,
                    ).model_dump(),
                }
        else:
            post_validation = baseline_validation

        # Regenerate profile_summary.md if requested
        summary_regenerated = False
        if wants_summary:
            summary_abs = profile_root / "generated" / "profile_summary.md"
            backup_path(summary_abs)
            export_profile_summary(summary_abs)
            summary_regenerated = True
            modified_files.append("generated/profile_summary.md")

        # Execute resume PDF deletions only after profile validation succeeds
        for rel, abs_resume in pending_resume_deletes:
            abs_resume.unlink()
            deleted_resume_paths.append(rel)
            modified_files.append(rel)

        # Post-write readback verification across all operations
        readback_checks, readback_failures = _verify_readback(ops, profile_root, repo_root)
        reloaded = load_profile_bundle(force_reload=True)
        hash_after = reloaded.profile_hash

        verification = VerificationReport(
            ok=len(readback_failures) == 0 and bool(post_validation.get("ok", True) or not [e for e in (post_validation.get("errors") or []) if e not in baseline_errors]),
            readback_verified=len(readback_failures) == 0,
            readback_checks=readback_checks,
            readback_failures=readback_failures,
            validation_ok=bool(post_validation.get("ok", False)),
            validation_errors=list(post_validation.get("errors") or []),
            new_validation_errors=[e for e in (post_validation.get("errors") or []) if e not in baseline_errors],
            warnings=list(post_validation.get("warnings") or []),
            rolled_back=False,
            summary_regenerated=summary_regenerated,
            profile_hash_before=hash_before,
            profile_hash_after=hash_after,
        )

        return {
            "applied": True,
            "changes": [c.model_dump() for c in changes],
            "modifiedFiles": sorted(set(modified_files)),
            "deletedResumePaths": deleted_resume_paths,
            "error": None,
            "verification": verification.model_dump(),
        }
    except Exception as err:
        rollback_all()
        return {
            "applied": False,
            "changes": [c.model_dump() for c in changes],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "error": f"Failed to apply changes (rolled back): {err}",
            "verification": VerificationReport(
                ok=False,
                readback_verified=False,
                validation_ok=False,
                validation_errors=[str(err)],
                new_validation_errors=[str(err)],
                rolled_back=True,
                profile_hash_before=hash_before,
                profile_hash_after=load_profile_bundle(force_reload=True).profile_hash,
            ).model_dump(),
        }

"""Structured operation schemas, path validation, and sensitivity classification."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


OperationType = Literal[
    "set",
    "delete",
    "append",
    "update_by_id",
    "remove_by_id",
    "replace_text",
    "regenerate_summary",
    "create_template",
    "delete_template",
    "delete_resume_file",
]

SensitivityLevel = Literal["normal", "sensitive", "destructive"]
ChangeAction = Literal["add", "update", "remove", "replace", "sync", "regenerate", "create_file", "delete_file"]
ProposalStatus = Literal["answered", "pending_confirmation", "applied", "cancelled", "failed"]


class ProfileOperation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    op: OperationType
    file: str = Field(description="Path relative to profile/ (e.g. core/private.json), or ai/resumes/... for delete_resume_file")
    path: Optional[str] = Field(default=None, description="Dot/bracket JSON path (supports array[0] and array[id=foo])")
    match_key: Optional[str] = Field(default=None, description="Field used to locate an array element for update_by_id/remove_by_id (default: 'id')")
    match_value: Optional[str] = Field(default=None, description="Value of match_key identifying the element")
    value: Any = Field(default=None, description="Value to set, append, or merge (for update_by_id)")
    old_text: Optional[str] = Field(default=None, description="Text to match for replace_text")
    new_text: Optional[str] = Field(default=None, description="Replacement text for replace_text")
    replace_all: bool = Field(default=False)
    reason: str = Field(default="Direct user request")
    sensitivity: Optional[SensitivityLevel] = Field(default=None)
    auto_generated: bool = Field(default=False, description="True when added by deterministic cross-file sync")
    force: bool = Field(default=False, description="Allow deleting a referenced resume PDF after explicit confirmation")


class ChangeItem(BaseModel):
    file: str
    location: str
    action: ChangeAction
    before: Any = None
    after: Any = None
    reason: str
    sensitivity: SensitivityLevel = "normal"
    auto_synced: bool = False


class ImpactedRef(BaseModel):
    location: str
    file: Optional[str] = None
    snippet: str = ""
    note: str = ""
    severity: Literal["info", "warning"] = "info"


class VerificationReport(BaseModel):
    ok: bool
    readback_verified: bool
    readback_checks: int = 0
    readback_failures: List[str] = Field(default_factory=list)
    validation_ok: bool = True
    validation_errors: List[str] = Field(default_factory=list)
    new_validation_errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    rolled_back: bool = False
    summary_regenerated: bool = False
    profile_hash_before: Optional[str] = None
    profile_hash_after: Optional[str] = None


class PlannedLLMOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    intent: Literal["answer", "modify", "confirm", "cancel", "clarify"]
    reply: str = Field(description="Clear, concise markdown reply to the user grounded strictly in live profile data")
    change_summary: Optional[str] = Field(default=None, description="One-line summary of the planned changes")
    operations: List[ProfileOperation] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    needs_confirmation_reason: Optional[str] = Field(default=None)


def normalize_rel_path(raw: str) -> str:
    return (raw or "").replace("\\", "/").lstrip("/").strip()


def is_allowed_profile_path(rel_path: str) -> tuple[bool, bool, str]:
    """Return (allowed, writable, kind) matching backend/src/routes/profileManagement.ts."""
    clean = normalize_rel_path(rel_path)
    if not clean or "\x00" in clean or ".." in clean.split("/"):
        return False, False, "invalid"
    if clean == "manifest.json":
        return True, True, "json"
    if clean == "README.md":
        return True, True, "markdown"
    if re.fullmatch(r"core/[a-zA-Z0-9._-]+\.json", clean):
        return True, True, "json"
    if re.fullmatch(r"rules/[a-zA-Z0-9._-]+\.(json|md)", clean):
        return True, True, "json" if clean.endswith(".json") else "markdown"
    if re.fullmatch(r"templates/resume/[a-zA-Z0-9._-]+\.tex", clean):
        return True, True, "latex"
    if re.fullmatch(r"schemas/[a-zA-Z0-9._-]+\.json", clean):
        return True, False, "json"
    if clean == "generated/profile_summary.md":
        return True, False, "markdown"
    return False, False, "invalid"


def is_allowed_resume_path(rel_path: str) -> bool:
    clean = normalize_rel_path(rel_path)
    if not clean or "\x00" in clean or ".." in clean.split("/"):
        return False
    return bool(re.fullmatch(r"ai/resumes/(?:external/)?[^/\\]+\.pdf", clean, re.IGNORECASE))


def resolve_inside(base_dir: Path, rel_path: str) -> Optional[Path]:
    clean = normalize_rel_path(rel_path)
    if not clean or "\x00" in clean:
        return None
    try:
        base_resolved = base_dir.resolve()
        candidate = (base_resolved / clean).resolve()
        candidate.relative_to(base_resolved)
        return candidate
    except (ValueError, OSError):
        return None


_SENSITIVE_RULES: List[tuple[str, Optional[str], str]] = [
    ("core/private.json", None, "Private PII, salary, availability, or legal declaration"),
    ("core/identity.json", "email", "Primary contact email"),
    ("core/identity.json", "secondary_email", "Secondary contact email"),
    ("core/identity.json", "phone", "Contact phone number"),
    ("core/identity.json", "links", "Public profile links"),
    ("rules/job_rules.json", "portal_search.expected_ctc", "Expected compensation (CTC)"),
    ("rules/job_rules.json", "portal_search.cutshort.min_salary_inr", "Minimum salary filter"),
    ("rules/job_rules.json", "blacklisted_companies", "Company blacklist"),
    ("rules/communication_rules.json", "sharing_policy", "Data sharing / redaction policy"),
    ("rules/workflow_policies.json", "portal_automation", "Portal automation policy"),
    ("rules/workflow_policies.json", "resume_creation", "Resume creation policy"),
    ("rules/auto_apply_rules.json", None, "Auto-apply rule behavior"),
    ("manifest.json", None, "Profile manifest registry"),
]


def classify_operation_sensitivity(op: ProfileOperation) -> tuple[SensitivityLevel, Optional[str]]:
    """Deterministically enforce sensitivity/destructive levels independent of LLM judgment."""
    clean_file = normalize_rel_path(op.file)
    clean_path = (op.path or "").strip()

    if op.op in ("delete", "remove_by_id", "delete_template", "delete_resume_file"):
        return "destructive", f"Destructive operation ({op.op}) on {clean_file}"

    if op.op == "replace_text" and (op.new_text is None or op.new_text.strip() == ""):
        return "destructive", f"Removing text from {clean_file}"

    if op.op == "regenerate_summary":
        return "normal", None

    for rule_file, prefix, label in _SENSITIVE_RULES:
        if clean_file != rule_file:
            continue
        if prefix is None:
            return "sensitive", f"{label} ({clean_file})"
        if clean_path == prefix or clean_path.startswith(prefix + ".") or clean_path.startswith(prefix + "["):
            return "sensitive", f"{label} ({clean_file}:{clean_path})"

    # Overwriting an entire top-level array/object or template file is treated carefully.
    if op.op == "set" and clean_file.endswith(".json") and (not clean_path or "." not in clean_path):
        if isinstance(op.value, (list, dict)):
            return "destructive", f"Replacing entire top-level section '{clean_path}' in {clean_file}"

    return "normal", None


def compute_confirmation_requirement(
    ops: List[ProfileOperation],
    *,
    always_confirm: bool = False,
    impacted_refs: Optional[List[ImpactedRef]] = None,
    llm_reason: Optional[str] = None,
    validation_errors: Optional[List[str]] = None,
) -> tuple[bool, List[str]]:
    """Return (requires_confirmation, reasons)."""
    reasons: List[str] = []
    has_destructive = False
    has_sensitive = False
    modified_files = set()

    for op in ops:
        if op.op == "regenerate_summary":
            continue
        modified_files.add(normalize_rel_path(op.file))
        level, reason = classify_operation_sensitivity(op)
        if level == "destructive":
            has_destructive = True
            if reason and reason not in reasons:
                reasons.append(reason)
        elif level == "sensitive":
            has_sensitive = True
            if reason and reason not in reasons:
                reasons.append(reason)

    if validation_errors:
        reasons.append(f"Staged changes triggered {len(validation_errors)} validation issue(s) to review.")

    if impacted_refs and any(r.severity == "warning" for r in impacted_refs):
        reasons.append("Related files or linked database records may be affected.")

    if len(modified_files) >= 4 and not has_destructive and not has_sensitive:
        reasons.append(f"Multi-file update affects {len(modified_files)} files.")

    if always_confirm and ops:
        reasons.append("'Always confirm changes' mode is enabled.")

    if llm_reason and (has_destructive or has_sensitive or always_confirm):
        if llm_reason not in reasons:
            reasons.append(llm_reason)

    requires = bool(
        ops
        and (
            has_destructive
            or has_sensitive
            or always_confirm
            or bool(validation_errors)
            or len(modified_files) >= 4
            or any(r.severity == "warning" for r in (impacted_refs or []))
        )
    )
    return requires, reasons


# ---------- JSON Path helpers ----------
_TOKEN_RE = re.compile(r"([a-zA-Z0-9_$-]+)(?:\[([^\]]+)\])?")


def parse_json_path(path_str: str) -> List[tuple[str, Optional[str]]]:
    """Parse paths like `roles[id=infosys].systems[0].bullets[id=b1].text`."""
    clean = (path_str or "").strip()
    if not clean:
        return []
    tokens: List[tuple[str, Optional[str]]] = []
    for part in clean.split("."):
        part = part.strip()
        if not part:
            continue
        m = _TOKEN_RE.fullmatch(part)
        if m:
            tokens.append((m.group(1), m.group(2)))
        else:
            # Support bare key with unusual chars (e.g. hyphenated metric keys)
            if "[" in part and part.endswith("]"):
                key, idx = part.split("[", 1)
                tokens.append((key, idx[:-1]))
            else:
                tokens.append((part, None))
    return tokens


def _match_array_index(arr: List[Any], selector: str) -> Optional[int]:
    sel = selector.strip()
    if sel.isdigit():
        idx = int(sel)
        return idx if 0 <= idx < len(arr) else None
    if "=" in sel:
        k, v = sel.split("=", 1)
        k = k.strip()
        v = v.strip().strip("\"'")
        v_low = v.lower()
        for idx, item in enumerate(arr):
            if isinstance(item, dict) and str(item.get(k, "")).strip().lower() == v_low:
                return idx
    return None


def get_at_path(root: Any, path_str: str) -> tuple[bool, Any]:
    tokens = parse_json_path(path_str)
    cur = root
    for key, sel in tokens:
        if not isinstance(cur, dict) or key not in cur:
            return False, None
        cur = cur[key]
        if sel is not None:
            if not isinstance(cur, list):
                return False, None
            idx = _match_array_index(cur, sel)
            if idx is None:
                return False, None
            cur = cur[idx]
    return True, cur


def resolve_parent_for_set(root: Any, path_str: str) -> tuple[Any, str | int]:
    """Return (container, key_or_index) for assigning at path_str, creating intermediate dicts if needed."""
    tokens = parse_json_path(path_str)
    if not tokens:
        raise ValueError("JSON path cannot be empty.")
    cur = root
    for key, sel in tokens[:-1]:
        if not isinstance(cur, dict):
            raise ValueError(f"Expected object while traversing '{key}' in '{path_str}'.")
        if key not in cur or cur[key] is None:
            if sel is not None:
                raise ValueError(f"Cannot traverse selector '[{sel}]' on missing array '{key}' in '{path_str}'.")
            cur[key] = {}
        cur = cur[key]
        if sel is not None:
            if not isinstance(cur, list):
                raise ValueError(f"Expected array at '{key}' in '{path_str}'.")
            idx = _match_array_index(cur, sel)
            if idx is None:
                raise ValueError(f"Element matching '{key}[{sel}]' not found in '{path_str}'.")
            cur = cur[idx]

    last_key, last_sel = tokens[-1]
    if not isinstance(cur, dict):
        raise ValueError(f"Parent container is not an object for '{path_str}'.")
    if last_sel is None:
        return cur, last_key
    arr = cur.get(last_key)
    if not isinstance(arr, list):
        raise ValueError(f"Expected array at '{last_key}' in '{path_str}'.")
    idx = _match_array_index(arr, last_sel)
    if idx is None:
        raise ValueError(f"Element matching '{last_key}[{last_sel}]' not found in '{path_str}'.")
    return arr, idx


def find_array_element_index(arr: List[Any], match_key: str, match_value: str) -> Optional[int]:
    target = str(match_value).strip().lower()
    for idx, item in enumerate(arr):
        if isinstance(item, dict):
            val = item.get(match_key)
            if val is not None and str(val).strip().lower() == target:
                return idx
        elif isinstance(item, str) and item.strip().lower() == target:
            return idx
    return None


def deep_merge_dicts(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge `patch` into a copy of `base` so nested updates preserve sibling fields."""
    import copy as _copy

    result = _copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge_dicts(result[k], v)
        else:
            result[k] = _copy.deepcopy(v)
    return result


def escape_latex_text(text: str) -> str:
    """Escape common special characters as they appear in LuaLaTeX resume body text."""
    out = text
    for raw, escaped in (
        ("%", r"\%"),
        ("&", r"\&"),
        ("_", r"\_"),
        ("#", r"\#"),
        ("$", r"\$"),
    ):
        # Avoid double-escaping already escaped tokens
        out = re.sub(rf"(?<!\\){re.escape(raw)}", lambda _m, e=escaped: e, out)
    return out


def latex_text_variants(old_text: str, new_text: str) -> List[tuple[str, str]]:
    """Return unique (old_variant, new_variant) pairs covering raw and LaTeX-escaped forms."""
    pairs: List[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for o, n in (
        (escape_latex_text(old_text), escape_latex_text(new_text)),
        (old_text, new_text),
    ):
        if o and o != n and (o, n) not in seen:
            seen.add((o, n))
            pairs.append((o, n))
    # Also handle URLs with/without trailing slash
    if old_text.startswith(("http://", "https://")):
        o_no = old_text.rstrip("/")
        n_no = new_text.rstrip("/")
        if o_no and o_no != n_no and (o_no, n_no) not in seen:
            pairs.append((o_no, n_no))
    return pairs


def coerce_number(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip().replace(",", "")
        if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
            return float(s)
    return None


"""LLM-orchestrated Profile Management Chat agent with cross-file sync, confirmation & verification."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from llm.manager import get_default_manager
from profile_chat.context import build_profile_chat_context
from profile_chat.executor import apply_change_plan, build_change_plan
from profile_chat.impact import expand_and_sync_operations
from profile_chat.operations import (
    PlannedLLMOutput,
    ProfileOperation,
    compute_confirmation_requirement,
)
from profile_store.loader import load_profile_bundle
from profile_store.paths import get_profile_root

logger = logging.getLogger(__name__)

_CONFIRM_RE = re.compile(
    r"^\s*(?:yes|yep|yeah|sure|ok|okay|confirm|confirmed|apply|go\s+ahead|do\s+it|proceed|save\s+it|looks\s+good|approved?)(?:\s+(?:the\s+|all\s+)?changes?)?(?:\s+now|\s+please)?[.!]*\s*$",
    re.IGNORECASE,
)
_CANCEL_RE = re.compile(
    r"^\s*(?:no|nope|cancel|cancelled|stop|abort|never\s*mind|don'?t\s+(?:do|apply)\s+it|skip|discard)(?:\s+(?:the\s+|all\s+)?changes?)?(?:\s+please)?[.!]*\s*$",
    re.IGNORECASE,
)


_FAKE_COMPLETION_RE = re.compile(
    r"(?<!\bno\s)\b(?:i(?:'ve|\s+have)\s+(?:updated|changed|added|removed|deleted|saved|modified|synced|replaced|renamed)|(?<!no\s)changes?\s+(?:have\s+been|are)\s+(?:applied|saved|completed))\b",
    re.IGNORECASE,
)

_SYSTEM_PROMPT = """You are Jobora's Profile Management Assistant — an accurate, careful AI assistant inside the authenticated owner's private Profile Management module.

Unlike external job-application Q&A, the user IS the profile owner and has FULL access to every field, including private info (salary/CTC, notice period, DOB, address, EEO, declarations), experience, projects, skills, education, achievements, metrics, preferences, job rules, tracks, auto-apply rules, communication rules, resume layout rules, workflow policies, LaTeX resume templates, and created resume PDFs.

STRICT GROUNDING & TRUTHFULNESS RULES:
1. Answer ONLY from the LIVE PROFILE DATA provided below. Never invent facts, IDs, paths, metrics, URLs, or resume filenames.
2. The LIVE PROFILE DATA (with its current `profile_hash`) is the ABSOLUTE source of truth. If earlier assistant messages in CONVERSATION HISTORY mention outdated values, ALWAYS trust the LIVE PROFILE DATA over history.
3. If the requested file/entity detail is truncated, ambiguous, or missing required information, set `intent="clarify"` and ask specifically what is needed — NEVER fabricate IDs, splits, or schemas.
4. NEVER claim a change is already saved or completed in `reply`! When returning `intent="modify"`, write in proposed/future tense (e.g. "I'll update..."). Our executor applies changes and appends the authoritative verification result ONLY after disk write + readback + validation pass.
5. Keep replies concise, clear, and well-structured using GitHub-flavored Markdown. Reference exact file paths when helpful (e.g. `core/private.json`, `rules/job_rules.json`).

PLANNING MODIFICATION OPERATIONS (`intent="modify"`):
Use exact JSON operations against the real profile files:
- `op="set"`: Set `path` (supports dot paths & selectors like `roles[id=infosys].systems[0].name`, `portal_search.expected_ctc.lpa_max`) to `value`.
- `op="delete"`: Remove a key or array element at `path`.
- `op="append"`: Append `value` to array at `path` (automatically deduplicated).
- `op="update_by_id"`: Deep-merge dict `value` into element of array at `path` where `match_key` (default `"id"`) equals `match_value`.
- `op="remove_by_id"`: Remove element from array at `path` where `match_key` (default `"id"`) equals `match_value`.
- `op="replace_text"`: Replace `old_text` with `new_text` in `.tex`/`.md` files (or at string JSON `path`). Set `replace_all=true` if needed. Preserve LaTeX formatting and escaping (`\\%`, `\\&`, etc.).
- `op="create_template"`: Create `templates/resume/<slug>.tex` (omit `value` to clone `master_template.tex`).
- `op="delete_template"`: Delete a non-master, unreferenced `templates/resume/<name>.tex`.
- `op="delete_resume_file"`: Delete a generated PDF at `ai/resumes/...pdf`.
- `op="regenerate_summary"`: Regenerate `generated/profile_summary.md`.

IMPORTANT CONSISTENCY RULES:
- Emit the exact primary operations needed. Our deterministic sync engine will automatically add cross-file syncs:
  * `private.availability`: `notice_period_days = 0` ↔ `is_immediate_joiner = true`, `notice_period_days > 0` ↔ `is_immediate_joiner = false`, `serving_notice` ↔ `auto_apply_rules.json` options.
  * `private.compensation_current`: 3-way invariant solver (`fixed_inr + variable_inr == annual_ctc_inr`). If user changes only total CTC without giving the split, set `intent="clarify"` and ask how fixed/variable should be split!
  * `job_rules.portal_search.expected_ctc`: bidirectional LPA ↔ INR + `display_range_qa` using `communication_rules.qa.expected_ctc_format`.
  * `identity`: phone format parity (`country_code`/`national`/`display_hyphenated`/`display_spaced`/`e164`), location display parity, email/URL/name synced into all active `templates/resume/*.tex`.
  * `education`, `projects`, `experience`, `achievements`, `metrics`: raw AND LaTeX-escaped replacements across active `templates/resume/*.tex`, `superseded_metrics`, `tracks.json` refs, and `currently_employed` sync.
  * `skills`: `owned_skills` ↔ `known_non_owned_skills` conflict removal and dangling `skill_ids` cleanup in `experience.json` & `projects.json`.
  * `preferences.locations`: mutual exclusion between `preferred_cities` and `explicit_no_cities`.
  * `resume_layout_rules.default_lengths`: synced across master + all track templates preserving preamble parity.
  * `meta.last_verified` bumped & `generated/profile_summary.md` regenerated when `core/*.json` changes.
- Still include related operations yourself when the user explicitly requests updates across multiple fields or files (e.g., adding a skill to both `owned_skills` and a `categories` line, or updating both `expected_ctc` and `cutshort.min_salary_inr`, or editing a specific `.tex` resume section).
- When adding objects to `owned_skills`, `projects`, `experience`, `achievements`, `education`, `auto_apply_rules`, etc., match the EXACT existing object schema visible in the file.
- When changing anything destructive or sensitive (salary, PII, email, phone, notice period, blacklist, workflow policies, resume PDFs, auto-apply rules), our system previews every exact before/after diff and requires user confirmation before applying.

INTENT SELECTION:
- `"answer"`: Pure question, health audit, or listing. Return `operations: []`.
- `"modify"`: Any add, edit, update, remove, rename, sync, or delete request. Return `operations: [...]` and a concise `change_summary`.
- `"confirm"`: User confirms a pending change proposal shown in the previous assistant message. Return `operations: []`.
- `"cancel"`: User cancels/declines a pending change proposal. Return `operations: []`.
- `"clarify"`: Ambiguous request, missing required details (e.g. fixed vs variable CTC split, notice days when setting `is_immediate_joiner=false`, or which item to edit/delete). Ask clearly with `operations: []`.

Return strictly valid JSON matching the required schema."""


def _format_history(history: List[Dict[str, Any]]) -> str:
    if not history:
        return "None (start of conversation)."
    lines: List[str] = []
    for entry in history[-12:]:
        role = str(entry.get("role") or "user").upper()
        content = str(entry.get("content") or "").strip()
        if len(content) > 1200:
            content = content[:1200] + "…"
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        status = meta.get("status")
        suffix = ""
        if status and status != "answered":
            summary = meta.get("changeSummary") or meta.get("change_summary") or ""
            files = sorted({str(c.get("file")) for c in (meta.get("changes") or []) if isinstance(c, dict) and c.get("file")})
            suffix = f"\n[STATUS={status}" + (f", files={files}" if files else "") + (f", summary={summary}" if summary else "") + "]"
            if status == "pending_confirmation" and meta.get("operations"):
                suffix += f"\n[PENDING_OPERATIONS_COUNT={len(meta['operations'])}]"
        lines.append(f"{role}: {content}{suffix}")
    return "\n\n".join(lines)


def _find_latest_pending_proposal(history: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for entry in reversed(history):
        if str(entry.get("role") or "").lower() != "assistant":
            continue
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        if meta.get("status") == "pending_confirmation" and isinstance(meta.get("operations"), list) and meta.get("operations"):
            return {"messageId": entry.get("id"), "metadata": meta}
        # Only consider the most recent assistant turn to avoid accidentally confirming an old proposal.
        break
    return None


def _build_applied_markdown(summary: str, result: Dict[str, Any], impacted_count: int) -> str:
    if not result.get("applied"):
        err = result.get("error") or "Unknown error."
        return f"I could not apply those changes:\n\n> {err}\n\nNo changes were persisted."
    files = result.get("modifiedFiles") or []
    ver = result.get("verification") or {}
    lines = [
        f"Changes applied and verified{f': **{summary}**' if summary else '.'}",
        "",
        f"- **Files updated ({len(files)}):** " + ", ".join(f"`{f}`" for f in files) if files else "- No files modified.",
        f"- **Readback verification:** {'Passed' if ver.get('readback_verified') else 'Issues detected'} ({ver.get('readback_checks', 0)} check(s))",
        f"- **Profile validation:** {'Passed' if ver.get('validation_ok') else 'Errors present'} ({len(ver.get('warnings') or [])} warning(s))",
    ]
    if ver.get("summary_regenerated"):
        lines.append("- **Exported summary:** `generated/profile_summary.md` regenerated.")
    if impacted_count > 0:
        lines.append(f"- **Related references flagged:** {impacted_count} (see card below for details).")
    return "\n".join(lines)


def apply_stored_operations(
    raw_operations: List[Dict[str, Any]],
    *,
    summary: Optional[str] = None,
    created_resumes: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Deterministically apply a previously previewed change plan (zero LLM call)."""
    ops = [ProfileOperation.model_validate(o) for o in raw_operations]
    bundle = load_profile_bundle(force_reload=True)
    root = get_profile_root()
    result = apply_change_plan(ops, root=root)
    status = "applied" if result.get("applied") else "failed"
    return {
        "status": status,
        "reply": _build_applied_markdown(summary or "", result, 0),
        "changeSummary": summary or "",
        "operations": [o.model_dump() for o in ops],
        "changes": result.get("changes") or [],
        "modifiedFiles": result.get("modifiedFiles") or [],
        "deletedResumePaths": result.get("deletedResumePaths") or [],
        "verification": result.get("verification"),
        "error": result.get("error"),
        "profileHash": (result.get("verification") or {}).get("profile_hash_after") or bundle.profile_hash,
    }


def process_profile_chat_message(
    message: str,
    *,
    history: Optional[List[Dict[str, Any]]] = None,
    created_resumes: Optional[List[Dict[str, Any]]] = None,
    always_confirm: bool = False,
) -> Dict[str, Any]:
    """Handle one user turn: answer, plan & preview/apply edits, or confirm/cancel pending proposal."""
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    hist = list(history or [])
    bundle = load_profile_bundle(force_reload=True)
    root = get_profile_root()

    # Fast deterministic path for direct confirm / cancel of the latest pending proposal
    pending = _find_latest_pending_proposal(hist)
    if pending:
        if _CONFIRM_RE.match(clean_msg):
            raw_ops = pending["metadata"]["operations"]
            applied = apply_stored_operations(
                raw_ops,
                summary=pending["metadata"].get("changeSummary"),
                created_resumes=created_resumes,
            )
            return {
                "intent": "confirm",
                "resolvedPendingMessageId": pending.get("messageId"),
                "provider": "deterministic",
                "model": "executor",
                **applied,
            }
        if _CANCEL_RE.match(clean_msg):
            return {
                "intent": "cancel",
                "status": "cancelled",
                "resolvedPendingMessageId": pending.get("messageId"),
                "reply": "Cancelled the pending change proposal. No files were modified.",
                "changeSummary": pending["metadata"].get("changeSummary") or "",
                "operations": [],
                "changes": [],
                "impactedReferences": [],
                "modifiedFiles": [],
                "deletedResumePaths": [],
                "verification": None,
                "confirmationReasons": [],
                "profileHash": bundle.profile_hash,
                "provider": "deterministic",
                "model": "executor",
            }

    context_text, current_hash, loaded_files = build_profile_chat_context(
        clean_msg,
        history=hist,
        created_resumes=created_resumes,
        bundle=bundle,
    )

    prompt = (
        f"CURRENT PROFILE HASH: {current_hash}\n"
        f"LOADED FULL/DETAILED SOURCES: {', '.join(loaded_files) if loaded_files else 'overview + indexes'}\n"
        f"USER PREFERENCE — always_confirm_changes: {always_confirm}\n\n"
        f"=== LIVE PROFILE DATA (AUTHORITATIVE) ===\n{context_text}\n\n"
        f"=== CONVERSATION HISTORY ===\n{_format_history(hist)}\n\n"
        f"=== USER MESSAGE ===\n{clean_msg}\n\n"
        "Respond with strictly valid JSON matching PlannedLLMOutput."
    )

    manager = get_default_manager()
    plan: PlannedLLMOutput = manager.generate_structured(
        prompt,
        PlannedLLMOutput,
        system_prompt=_SYSTEM_PROMPT,
        temperature=0.1,
        max_tokens=2600,
        timeout=55.0,
        tier="balanced",
        metadata={"module": "profile_chat"},
        max_validation_retries=1,
    )

    # Handle LLM-classified confirm/cancel against pending proposal
    if pending and plan.intent == "confirm":
        raw_ops = pending["metadata"]["operations"]
        applied = apply_stored_operations(
            raw_ops,
            summary=pending["metadata"].get("changeSummary"),
            created_resumes=created_resumes,
        )
        return {
            "intent": "confirm",
            "resolvedPendingMessageId": pending.get("messageId"),
            "provider": "llm+executor",
            "model": "structured",
            **applied,
        }
    if pending and plan.intent == "cancel":
        return {
            "intent": "cancel",
            "status": "cancelled",
            "resolvedPendingMessageId": pending.get("messageId"),
            "reply": plan.reply or "Cancelled the pending change proposal. No files were modified.",
            "changeSummary": pending["metadata"].get("changeSummary") or "",
            "operations": [],
            "changes": [],
            "impactedReferences": [],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "verification": None,
            "confirmationReasons": [],
            "profileHash": current_hash,
            "provider": "llm+executor",
            "model": "structured",
        }

    # Pure answer / clarify (with truthfulness guard against fake completion claims)
    if plan.intent in ("answer", "clarify") or not plan.operations:
        reply_text = plan.reply
        if plan.intent == "answer" and not plan.operations and _FAKE_COMPLETION_RE.search(reply_text or ""):
            logger.warning("[profile-chat] Truthfulness guard triggered: LLM claimed update with zero operations.")
            reply_text = (
                "No changes have been saved yet because no concrete file operations were generated for that request.\n\n"
                "Please rephrase with the exact field or value you'd like to update (for example, the target skill, project, salary split, or notice period days) and I'll prepare a verified change plan."
            )
            plan.intent = "clarify"
        return {
            "intent": plan.intent,
            "status": "answered",
            "reply": reply_text,
            "changeSummary": "",
            "operations": [],
            "changes": [],
            "impactedReferences": [],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "verification": None,
            "confirmationReasons": [],
            "warnings": plan.warnings,
            "profileHash": current_hash,
            "provider": "llm",
            "model": "balanced",
        }

    # Modification request: expand with cross-file sync + reference scan + dry-run validation
    expanded_ops, impacted_refs = expand_and_sync_operations(
        plan.operations,
        bundle,
        root,
        created_resumes=created_resumes,
    )
    changes, plan_errors, schema_errors = build_change_plan(expanded_ops, root=root)

    if plan_errors:
        err_list = "\n".join(f"- {e}" for e in plan_errors)
        return {
            "intent": "modify",
            "status": "failed",
            "reply": (
                "I planned an update, but one or more target paths or values could not be matched safely "
                f"so no changes were made:\n\n{err_list}\n\nPlease clarify or adjust the request and I'll try again."
            ),
            "changeSummary": plan.change_summary or "",
            "operations": [],
            "changes": [c.model_dump() for c in changes],
            "impactedReferences": [r.model_dump() for r in impacted_refs],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "verification": None,
            "confirmationReasons": [],
            "warnings": [*plan.warnings, *plan_errors],
            "profileHash": current_hash,
            "provider": "llm",
            "model": "balanced",
        }

    requires_confirm, confirm_reasons = compute_confirmation_requirement(
        expanded_ops,
        always_confirm=always_confirm,
        impacted_refs=impacted_refs,
        llm_reason=plan.needs_confirmation_reason,
        validation_errors=schema_errors,
    )

    if requires_confirm:
        touched_files = sorted({c.file for c in changes})
        # Never show premature completion wording in a confirmation prompt
        intro_text = plan.reply.strip()
        if _FAKE_COMPLETION_RE.search(intro_text):
            intro_text = ""
        reply_lines = [
            intro_text or f"I prepared {len(changes)} change(s) across {len(touched_files)} file(s). **Nothing has been saved yet.**",
            "",
            "**Please review the proposed changes below and confirm before I apply them:**",
            *(f"- {reason}" for reason in confirm_reasons[:6]),
        ]
        if schema_errors:
            reply_lines.append("")
            reply_lines.append("**Validation warnings to review:**")
            reply_lines.extend(f"- `{se}`" for se in schema_errors[:5])
        reply_lines.append("")
        reply_lines.append('Click **Confirm & Apply** below (or reply `"yes"` to confirm, `"cancel"` to discard).')

        return {
            "intent": "modify",
            "status": "pending_confirmation",
            "reply": "\n".join(reply_lines),
            "changeSummary": plan.change_summary or f"Update {len(touched_files)} file(s) ({len(changes)} change(s))",
            "operations": [o.model_dump() for o in expanded_ops],
            "changes": [c.model_dump() for c in changes],
            "impactedReferences": [r.model_dump() for r in impacted_refs],
            "modifiedFiles": [],
            "deletedResumePaths": [],
            "verification": None,
            "confirmationReasons": confirm_reasons,
            "warnings": [*plan.warnings, *schema_errors],
            "profileHash": current_hash,
            "provider": "llm",
            "model": "balanced",
        }

    # Safe, non-destructive, non-sensitive edit -> apply atomically & verify!
    result = apply_change_plan(expanded_ops, root=root)
    status = "applied" if result.get("applied") else "failed"
    summary = plan.change_summary or f"Update {len(result.get('modifiedFiles') or [])} file(s)"
    reply_md = _build_applied_markdown(summary, result, len(impacted_refs))

    return {
        "intent": "modify",
        "status": status,
        "reply": reply_md,
        "changeSummary": summary,
        "operations": [o.model_dump() for o in expanded_ops],
        "changes": result.get("changes") or [c.model_dump() for c in changes],
        "impactedReferences": [r.model_dump() for r in impacted_refs],
        "modifiedFiles": result.get("modifiedFiles") or [],
        "deletedResumePaths": result.get("deletedResumePaths") or [],
        "verification": result.get("verification"),
        "confirmationReasons": [],
        "warnings": plan.warnings,
        "error": result.get("error"),
        "profileHash": (result.get("verification") or {}).get("profile_hash_after") or current_hash,
        "provider": "llm",
        "model": "balanced",
    }

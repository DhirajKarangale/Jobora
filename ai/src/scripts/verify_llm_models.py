"""Live smoke-test utility for configured LLM providers and free models.

Tests each model with a short prompt ("Tell me a joke."), checks API key rotation
and model fallback behavior, and prints a structured working/failed/skipped report.
Never prints raw API keys.

Usage:
    python ai/src/scripts/verify_llm_models.py
    python ai/src/scripts/verify_llm_models.py --providers horde openrouter
    python ai/src/scripts/verify_llm_models.py --include-disabled
    python ai/src/scripts/verify_llm_models.py --prompt "Tell me a joke." --timeout 45
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.abspath(os.path.join(_SCRIPTS_DIR, ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from llm.config import DEFAULT_CONFIG_PATH, load_llm_manager_config, parse_api_keys
from llm.key_manager import KeyManager
from llm.manager import LLMManager
from llm.models import LLMManagerConfig, LLMRequest, ProviderConfig
from llm.providers import DEFAULT_PROVIDER_REGISTRY

_HORDE_ANON_KEY = "0000000000"


def _build_provider(p_cfg: ProviderConfig):
    cls = DEFAULT_PROVIDER_REGISTRY.get(p_cfg.adapter)
    if cls is None:
        return None
    return cls(p_cfg)


def _preview_text(text: str, limit: int = 120) -> str:
    compact = " ".join((text or "").split())
    return (compact[:limit] + "...") if len(compact) > limit else compact


def _resolve_keys(p_cfg: ProviderConfig, allow_horde_anon: bool) -> tuple[list[str], str]:
    keys = parse_api_keys(p_cfg.api_key_env)
    if keys:
        return keys, f"{len(keys)} key(s) from {p_cfg.api_key_env}"
    if allow_horde_anon and p_cfg.name == "horde":
        return [_HORDE_ANON_KEY], "anonymous public key (0000000000)"
    return [], f"no API key in {p_cfg.api_key_env}"


def _test_model(
    provider,
    model: Any,
    api_key: str,
    known_secrets: list[str],
    prompt: str,
    timeout: float,
) -> dict[str, Any]:
    model_id = provider.model_display_name(model)
    req = LLMRequest(prompt=prompt, temperature=0.0, timeout=timeout)
    try:
        resp = provider.invoke(req, model, api_key, timeout)
        if not resp.text or not resp.text.strip():
            return {
                "model": model_id,
                "status": "FAILED",
                "error_category": "empty_response",
                "detail": "Empty response text",
            }
        return {
            "model": model_id,
            "status": "WORKING",
            "latency_ms": resp.latency_ms,
            "finish_reason": resp.finish_reason,
            "usage": resp.usage,
            "preview": _preview_text(resp.text),
        }
    except Exception as err:
        info = provider.classify_error(err, known_secrets=known_secrets)
        return {
            "model": model_id,
            "status": "FAILED",
            "error_category": info.category.value,
            "status_code": info.status_code,
            "detail": info.safe_message,
        }


def _test_rotation_and_fallback(
    p_cfg: ProviderConfig,
    working_model: Any,
    valid_key: str,
    prompt: str,
    timeout: float,
) -> dict[str, Any]:
    """Verifies live key rotation (bad key -> valid key) and model fallback (fake model -> working model)."""
    working_id = working_model.get("model_id") if isinstance(working_model, dict) else str(working_model)
    # 1. Key rotation test: prepend a deliberately invalid key before the valid key.
    #    Note: AI Horde accepts anonymous fallback on bad keys in some gateways, so treat
    #    key_index==2 as verified rotation; report exact key_index observed.
    rot_cfg = ProviderConfig(
        name=f"{p_cfg.name}_rot_test",
        adapter=p_cfg.adapter,
        api_keys=["invalid_test_key_do_not_use", valid_key],
        models=[working_model],
        timeout_seconds=timeout,
        extra=dict(p_cfg.extra),
    )
    rot_mgr = LLMManager(
        config=LLMManagerConfig(provider_priority=[rot_cfg.name], providers={rot_cfg.name: rot_cfg}),
        key_manager=KeyManager(redis_url=""),
    )
    try:
        rot_resp = rot_mgr.complete(LLMRequest(prompt=prompt, temperature=0.0, timeout=timeout))
        rot_result = {
            "ok": True,
            "key_index_used": rot_resp.key_index,
            "rotated_past_invalid": rot_resp.key_index == 2,
            "latency_ms": rot_resp.latency_ms,
        }
    except Exception as err:
        rot_result = {"ok": False, "error": str(err)[:200]}

    # 2. Model fallback test: prepend a non-existent model ID before the working model.
    fb_cfg = ProviderConfig(
        name=f"{p_cfg.name}_fb_test",
        adapter=p_cfg.adapter,
        api_keys=[valid_key],
        models=[{"model_id": "nonexistent/jobora-fallback-check"}, working_model],
        timeout_seconds=timeout,
        extra=dict(p_cfg.extra),
    )
    fb_mgr = LLMManager(
        config=LLMManagerConfig(provider_priority=[fb_cfg.name], providers={fb_cfg.name: fb_cfg}),
        key_manager=KeyManager(redis_url=""),
    )
    try:
        fb_resp = fb_mgr.complete(LLMRequest(prompt=prompt, temperature=0.0, timeout=timeout))
        fb_result = {
            "ok": True,
            "model_used": fb_resp.model,
            "fell_back_to_working": fb_resp.model == working_id,
            "latency_ms": fb_resp.latency_ms,
        }
    except Exception as err:
        fb_result = {"ok": False, "error": str(err)[:200]}

    return {"key_rotation": rot_result, "model_fallback": fb_result}


def main() -> int:
    parser = argparse.ArgumentParser(description="Live-verify configured free LLM models.")
    parser.add_argument("--config", default=DEFAULT_CONFIG_PATH, help="Path to llm_config.json")
    parser.add_argument("--providers", nargs="*", help="Subset of provider names to test")
    parser.add_argument("--prompt", default="Tell me a joke.", help="Prompt to send to each model")
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-request timeout in seconds")
    parser.add_argument("--no-horde-anon", action="store_true", help="Do not use anonymous key for AI Horde")
    parser.add_argument("--skip-rotation-check", action="store_true", help="Skip live rotation/fallback probe")
    parser.add_argument("--include-disabled", action="store_true", help="Include disabled providers in report")
    parser.add_argument("--json-out", help="Optional path to write full JSON results")
    args = parser.parse_args()

    cfg = load_llm_manager_config(args.config)
    requested = [p.strip().lower() for p in args.providers] if args.providers else list(cfg.providers.keys())

    report: dict[str, Any] = {"prompt": args.prompt, "providers": {}}

    for name in requested:
        p_cfg = cfg.providers.get(name)
        if p_cfg is None:
            report["providers"][name] = {"status": "MISSING", "models": []}
            print(f"\n[{name}] MISSING from config")
            continue

        if not p_cfg.enabled and not args.include_disabled:
            reason = p_cfg.extra.get("disabled_reason", "disabled in config")
            report["providers"][name] = {"status": "DISABLED", "reason": reason, "models": []}
            print(f"\n[{name}] DISABLED ({reason})")
            continue

        keys, key_note = _resolve_keys(p_cfg, allow_horde_anon=not args.no_horde_anon)
        if not keys:
            model_ids = [
                (m.get("model_id") if isinstance(m, dict) else str(m)) for m in p_cfg.models
            ]
            report["providers"][name] = {
                "status": "SKIPPED_NO_KEY",
                "reason": key_note,
                "models": [{"model": mid, "status": "UNTESTED"} for mid in model_ids],
            }
            print(f"\n[{name}] SKIPPED ({key_note}) — {len(model_ids)} configured model(s) untested")
            continue

        provider = _build_provider(p_cfg)
        if provider is None:
            report["providers"][name] = {"status": "NO_ADAPTER", "models": []}
            print(f"\n[{name}] NO ADAPTER ({p_cfg.adapter})")
            continue

        available, avail_reason = provider.is_available()
        if not available:
            report["providers"][name] = {"status": "UNAVAILABLE", "reason": avail_reason, "models": []}
            print(f"\n[{name}] UNAVAILABLE ({avail_reason})")
            continue

        timeout = float(p_cfg.timeout_seconds or args.timeout)
        print(f"\n[{name}] Testing {len(p_cfg.models)} model(s) ({key_note}, timeout={timeout:.0f}s)...")
        model_results: list[dict[str, Any]] = []
        first_working_model = None
        first_working_key = None

        for model in p_cfg.models:
            mid = provider.model_display_name(model)
            last_res: dict[str, Any] = {}
            for key_idx, api_key in enumerate(keys, start=1):
                res = _test_model(provider, model, api_key, keys, args.prompt, timeout)
                res["key_index"] = key_idx
                last_res = res
                if res["status"] == "WORKING":
                    if first_working_model is None:
                        first_working_model = model
                        first_working_key = api_key
                    break
                # Stop rotating keys for model-specific 404/unavailable errors
                if res.get("error_category") == "model_unavailable":
                    break
            model_results.append(last_res)
            if last_res["status"] == "WORKING":
                print(
                    f"  WORKING  {mid} (key {last_res['key_index']}/{len(keys)}, "
                    f"{last_res['latency_ms']:.0f}ms): {last_res['preview']}"
                )
            else:
                print(
                    f"  FAILED   {mid} (key {last_res.get('key_index', '-')}/{len(keys)}, "
                    f"{last_res.get('error_category')}, status={last_res.get('status_code')}): "
                    f"{last_res.get('detail')}"
                )

        p_entry: dict[str, Any] = {
            "status": "TESTED",
            "key_source": key_note,
            "working_count": sum(1 for r in model_results if r["status"] == "WORKING"),
            "failed_count": sum(1 for r in model_results if r["status"] == "FAILED"),
            "models": model_results,
        }

        if not args.skip_rotation_check and first_working_model is not None and first_working_key is not None:
            print(f"  Probing key rotation & model fallback on {name}...")
            rf = _test_rotation_and_fallback(p_cfg, first_working_model, first_working_key, args.prompt, timeout)
            p_entry["rotation_and_fallback"] = rf
            print(f"    key_rotation:   {rf['key_rotation']}")
            print(f"    model_fallback: {rf['model_fallback']}")

        report["providers"][name] = p_entry

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(f"\nSaved report to {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

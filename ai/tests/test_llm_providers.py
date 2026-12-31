from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from llm.config import load_llm_manager_config, parse_api_keys
from llm.errors import classify_llm_error, redact_secrets
from llm.key_manager import KeyManager
from llm.manager import LLMManager
from llm.models import ErrorCategory, LLMManagerConfig, LLMRequest, ProviderConfig
from llm.providers.openai_compat import OpenAICompatibleProvider


class _FakeAPIError(Exception):
    def __init__(self, message: str, status_code: int, headers: dict | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = SimpleNamespace(status_code=status_code, headers=headers or {})


def _make_completion(content: str, model: str = "m", prompt_tokens: int = 10, completion_tokens: int = 20):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
        model=model,
    )


class TestLLMConfigAndProviders(unittest.TestCase):
    def test_all_11_new_providers_loaded_and_existing_preserved(self):
        cfg = load_llm_manager_config()
        expected_existing = {"gemini", "groq", "huggingface", "anthropic"}
        expected_new = {
            "vaaya",
            "clod",
            "openrouter",
            "kenari",
            "inferbase",
            "agnes",
            "bazaarlink",
            "nararouter",
            "sealion",
            "tokenreply",
            "horde",
        }
        self.assertTrue(expected_existing.issubset(cfg.providers.keys()))
        self.assertTrue(expected_new.issubset(cfg.providers.keys()))

        # Existing default providers stay at the top of priority order
        self.assertEqual(cfg.provider_priority[:3], ["gemini", "groq", "huggingface"])

        # Exact env var names match ai/.env (case-sensitive for Linux compatibility)
        expected_envs = {
            "vaaya": "VAAYA_API_KEY",
            "clod": "CLOD_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "kenari": "KENARI_API_KEY",
            "inferbase": "INFERBASE_API_KEY",
            "agnes": "AGNES_AI_API_KEY",
            "bazaarlink": "BAZAARLINK_API_KEY",
            "nararouter": "NARAROUTER_API_KEY",
            "sealion": "SEALION_API_KEY",
            "tokenreply": "TOKENREPLY_API_KEY",
            "horde": "Horde_API_KEY",
        }
        for name, env_var in expected_envs.items():
            self.assertEqual(cfg.providers[name].api_key_env, env_var, f"Wrong api_key_env for {name}")
            self.assertLessEqual(
                float(cfg.providers[name].extra.get("max_temperature", 1.0)),
                0.1,
                f"max_temperature > 0.1 for {name}",
            )

        # Providers without verified permanent free models remain disabled and excluded from routing
        for disabled_name in ("anthropic",):
            self.assertFalse(cfg.providers[disabled_name].enabled)
            self.assertNotIn(disabled_name, cfg.provider_priority)
            for tier_name, tier_list in cfg.task_tiers.items():
                self.assertNotIn(disabled_name, tier_list, f"{disabled_name} should not be in tier {tier_name}")

        # Safety header on BazaarLink prevents paid rollover
        self.assertEqual(
            cfg.providers["bazaarlink"].extra.get("default_headers", {}).get("X-Free-Fallback"),
            "false",
        )
        # CLOD enforces documented free-tier input/output limits
        self.assertEqual(cfg.providers["clod"].extra.get("max_input_tokens"), 8000)
        self.assertEqual(cfg.providers["clod"].extra.get("max_response_tokens"), 2000)
        # Quality tier keeps fast flash-lite first to avoid gemini-3.5-flash 504 timeouts,
        # falling back to gemini-3.5-flash and then other providers.
        self.assertEqual(
            cfg.task_tier_models.get("quality", {}).get("gemini"),
            ["gemini-3.5-flash-lite", "gemini-3.5-flash"],
        )

    def test_multi_key_parsing_dedupes_and_preserves_order(self):
        with patch.dict(os.environ, {"TEST_MULTI_KEY": ' "key1, key2, key1,key3\nkey4" '}):
            self.assertEqual(parse_api_keys("TEST_MULTI_KEY"), ["key1", "key2", "key3", "key4"])

    def test_secret_redaction_covers_new_prefixes(self):
        raw = "auth failed for vaaya_sk_abcdefghijkl123456 and kn-1234567890abcdef and sk-1234567890abcdefghij"
        redacted = redact_secrets(raw)
        self.assertNotIn("vaaya_sk_", redacted)
        self.assertNotIn("kn-1234567890", redacted)
        self.assertNotIn("sk-1234567890", redacted)

    def test_error_classification_for_key_rotation(self):
        self.assertTrue(
            classify_llm_error(_FakeAPIError("Token not provided", 401)).permanent_key_failure
        )
        self.assertEqual(
            classify_llm_error(_FakeAPIError("Insufficient balance", 402)).category,
            ErrorCategory.BILLING_EXHAUSTED,
        )
        self.assertTrue(
            classify_llm_error(_FakeAPIError("Insufficient balance", 402)).permanent_key_failure
        )
        self.assertEqual(
            classify_llm_error(_FakeAPIError("Daily limit reached", 429)).category,
            ErrorCategory.RATE_LIMIT,
        )
        self.assertEqual(
            classify_llm_error(_FakeAPIError("model not found", 404)).category,
            ErrorCategory.MODEL_UNAVAILABLE,
        )
        # SeaLion 403 mentions "api key" but means invalid/unavailable model (must NOT kill key)
        sealion_403 = classify_llm_error(
            _FakeAPIError(
                "The requested model 'foo' is not available for this API key, or the model name is invalid.",
                403,
            )
        )
        self.assertEqual(sealion_403.category, ErrorCategory.MODEL_UNAVAILABLE)
        self.assertFalse(sealion_403.permanent_key_failure)
        self.assertTrue(sealion_403.skip_model)
        # Retired model (410), unknown catalog (400), and tier-gated free model (403)
        self.assertTrue(
            classify_llm_error(_FakeAPIError("model has been retired", 410)).skip_model
        )
        self.assertTrue(
            classify_llm_error(_FakeAPIError("Unknown model: foo. This model is not in our catalog.", 400)).skip_model
        )
        self.assertTrue(
            classify_llm_error(_FakeAPIError("foo is not available on your usage tier.", 403)).skip_model
        )
        self.assertTrue(
            classify_llm_error(_FakeAPIError("foo is not available for your account.", 403)).skip_model
        )

    def test_key_rotation_on_auth_billing_and_quota_errors(self):
        calls: list[tuple[str, str]] = []

        class _MockProvider(OpenAICompatibleProvider):
            adapter_name = "mock_rot"
            default_base_url = "https://example.test/v1"

            def invoke(self, request, model, api_key, timeout):
                mid = self.model_display_name(model)
                calls.append((mid, api_key))
                if api_key == "bad_auth":
                    raise _FakeAPIError("Invalid API key", 401)
                if api_key == "no_credit":
                    raise _FakeAPIError("Insufficient balance", 402)
                if api_key == "rate_lim":
                    raise _FakeAPIError("Daily limit reached", 429)
                from llm.models import LLMResponse

                return LLMResponse(
                    text="ok",
                    provider=self.name,
                    model=mid,
                    key_index=0,
                    latency_ms=10.0,
                )

        p_cfg = ProviderConfig(
            name="mock_rot",
            adapter="mock_rot",
            api_keys=["bad_auth", "no_credit", "rate_lim", "good_key"],
            models=[{"model_id": "free-model-1"}],
        )
        m_cfg = LLMManagerConfig(provider_priority=["mock_rot"], providers={"mock_rot": p_cfg})
        km = KeyManager(redis_url="")
        mgr = LLMManager(config=m_cfg, provider_registry={"mock_rot": _MockProvider}, key_manager=km)

        resp = mgr.complete(LLMRequest(prompt="hello"))
        self.assertEqual(resp.text, "ok")
        self.assertEqual(resp.key_index, 4)
        self.assertEqual(
            calls,
            [
                ("free-model-1", "bad_auth"),
                ("free-model-1", "no_credit"),
                ("free-model-1", "rate_lim"),
                ("free-model-1", "good_key"),
            ],
        )

    def test_model_fallback_and_dict_metadata_preservation(self):
        attempts: list[tuple[str, int | None]] = []

        class _MockFallback(OpenAICompatibleProvider):
            adapter_name = "mock_fb"
            default_base_url = "https://example.test/v1"

            def invoke(self, request, model, api_key, timeout):
                mid = self.model_display_name(model)
                max_out = model.get("max_output_tokens") if isinstance(model, dict) else None
                attempts.append((mid, max_out))
                if mid == "model-a":
                    raise _FakeAPIError("model not found", 404)
                from llm.models import LLMResponse

                return LLMResponse(text="fallback-ok", provider=self.name, model=mid, key_index=0, latency_ms=5.0)

        p_cfg = ProviderConfig(
            name="mock_fb",
            adapter="mock_fb",
            api_keys=["k1"],
            models=[
                {"model_id": "model-a", "max_output_tokens": 1111},
                {"model_id": "model-b", "max_output_tokens": 2222},
            ],
        )
        # Verify resolve_models keeps dict metadata when model_names matches a configured model
        prov = _MockFallback(p_cfg)
        resolved = prov.resolve_models(["model-a", "nonexistent_alias"])
        self.assertIsInstance(resolved[0], dict)
        self.assertEqual(resolved[0]["max_output_tokens"], 1111)

        m_cfg = LLMManagerConfig(provider_priority=["mock_fb"], providers={"mock_fb": p_cfg})
        mgr = LLMManager(config=m_cfg, provider_registry={"mock_fb": _MockFallback}, key_manager=KeyManager(redis_url=""))
        resp = mgr.complete(LLMRequest(prompt="hi", model_names=["model-a"]))
        self.assertEqual(resp.text, "fallback-ok")
        self.assertEqual(resp.model, "model-b")
        self.assertEqual(attempts, [("model-a", 1111), ("model-b", 2222)])

    def test_temperature_clamp_headers_extra_body_and_think_stripping(self):
        captured: dict = {}

        class _FakeCompletions:
            def create(self, **kwargs):
                captured["kwargs"] = kwargs
                return _make_completion("<think>internal reasoning</think>{\"ok\": true}")

        class _FakeClient:
            chat = SimpleNamespace(completions=_FakeCompletions())

        p_cfg = ProviderConfig(
            name="openrouter_test",
            adapter="openai_compat",
            api_keys=["sk-test-key"],
            models=[
                {
                    "model_id": "test/reasoning:free",
                    "context_length": 100000,
                    "max_output_tokens": 65536,
                    "extra_body": {"reasoning": {"effort": "medium"}},
                }
            ],
            extra={
                "base_url": "https://openrouter.ai/api/v1",
                "max_temperature": 0.1,
                "thinking_min_output_tokens": 2048,
                "default_headers": {"X-Title": "Jobora AI"},
            },
        )
        prov = OpenAICompatibleProvider(p_cfg)
        with patch.object(prov, "_get_client", return_value=_FakeClient()):
            # High caller temperature clamped to 0.1; short max_tokens bumped to thinking_min_output_tokens
            resp = prov.invoke(
                LLMRequest(prompt="test", temperature=0.7, max_tokens=400),
                p_cfg.models[0],
                "sk-test-key",
                30.0,
            )
            self.assertEqual(resp.text, '{"ok": true}')
            self.assertEqual(captured["kwargs"]["temperature"], 0.1)
            self.assertEqual(captured["kwargs"]["max_tokens"], 2048)
            self.assertEqual(captured["kwargs"]["extra_body"], {"reasoning": {"effort": "medium"}})

            # When max_tokens is None, uses highest verified max_output_tokens
            prov.invoke(LLMRequest(prompt="test", temperature=0.0), p_cfg.models[0], "sk-test-key", 30.0)
            self.assertEqual(captured["kwargs"]["temperature"], 0.0)
            self.assertEqual(captured["kwargs"]["max_tokens"], 65536)

    def test_clod_input_preflight_skips_oversized_prompt(self):
        cfg = load_llm_manager_config()
        clod_prov = OpenAICompatibleProvider(cfg.providers["clod"])
        big_prompt = "x" * 40000  # ~10,180 est tokens > 8000 limit
        self.assertIsNotNone(clod_prov.preflight_check(LLMRequest(prompt=big_prompt)))
        self.assertIsNone(clod_prov.preflight_check(LLMRequest(prompt="short prompt")))

    def test_param_rejection_retries_without_optional_reasoning_and_format(self):
        calls: list[dict] = []

        class _FakeCompletions:
            def create(self, **kwargs):
                calls.append(dict(kwargs))
                if len(calls) == 1:
                    raise _FakeAPIError("400 UnsupportedChatParameter: extra_body reasoning", 400)
                return _make_completion("recovered")

        class _FakeClient:
            chat = SimpleNamespace(completions=_FakeCompletions())

        p_cfg = ProviderConfig(
            name="horde_test",
            adapter="openai_compat",
            models=[{"model_id": "Qwen/Qwen4-35B-A3B", "max_output_tokens": 4096}],
            extra={
                "base_url": "https://oai.aihorde.net/v1",
                "max_temperature": 0.1,
                "extra_body": {"horde": {"include_reasoning": False}},
            },
        )
        prov = OpenAICompatibleProvider(p_cfg)
        with patch.object(prov, "_get_client", return_value=_FakeClient()):
            resp = prov.invoke(LLMRequest(prompt="hi"), p_cfg.models[0], "0000000000", 30.0)
        self.assertEqual(resp.text, "recovered")
        self.assertEqual(len(calls), 2)
        self.assertIn("extra_body", calls[0])
        self.assertNotIn("extra_body", calls[1])


if __name__ == "__main__":
    unittest.main()

import json
import logging
import os
import re
import sys
import threading
import warnings
from typing import Any, Optional

from dotenv import load_dotenv

# Ensure ai/src is importable when running generic_llm.py directly as a script.
_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from utils.parser import clean_text, extract_json

# Load environment variables from .env in the ai/ directory
_ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(_ENV_PATH)

_LLMS_JSON_PATH = os.path.join(os.path.dirname(__file__), "LLMs.json")

if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

_DEFAULT_LLM_TIMEOUT_SECONDS = 60.0
_LLM_CONFIG_CACHE: dict[str, Any] = {"mtime": None, "configs": {}}

_DEFAULT_HF_MODELS = ["qwen2_5", "llama3_3_70b", "deepseek_v3", "llama3"]
_GROQ_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")
_GROQ_TPM_LIMIT = 8000
_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash")
_PERMANENT_KEY_ERROR_MARKERS = (
    "401 unauthorized",
    "402 payment required",
    "error code: 401",
    "error code: 402",
    "invalid_api_key",
    "invalid api key",
    "api_key_invalid",
    "api key not valid",
    "organization has been restricted",
    "account_deactivated",
    "account has been suspended",
    "billing_not_active",
    "payment required",
    "purchase pre-paid credits",
    "pre-paid credits",
    "depleted",
)
_HF_MODEL_ERROR_MARKERS = (
    "not supported by any provider",
    "model_not_found",
    "does not exist",
    "is not a chat model",
    "404 not found",
    "stopiteration",
)

_STATE_LOCK = threading.Lock()
_permanent_exhausted_keys: dict[str, set[int]] = {
    "groq": set(),
    "gemini": set(),
    "hf": set(),
}
_key_cursors: dict[str, int] = {
    "groq": 0,
    "gemini": 0,
    "hf": 0,
}


class AllTokensExhaustedException(Exception):
    """Raised when all LLM providers and tokens are exhausted."""


def _parse_keys(env_var_name: str) -> list[str]:
    """Parses comma or newline separated keys from environment variables."""
    val = os.getenv(env_var_name)
    if not val:
        return []
    cleaned = val.replace("\n", ",").replace('"', "").replace("'", "")
    return [k.strip() for k in cleaned.split(",") if k.strip()]


def _get_llm_timeout_seconds() -> float:
    """Returns per-request LLM timeout from LLM_TIMEOUT_SECONDS, defaulting to 60s."""
    raw = os.getenv("LLM_TIMEOUT_SECONDS")
    if not raw:
        return _DEFAULT_LLM_TIMEOUT_SECONDS
    try:
        val = float(raw)
        return val if val > 0 else _DEFAULT_LLM_TIMEOUT_SECONDS
    except ValueError:
        logger.warning("Invalid LLM_TIMEOUT_SECONDS=%r; falling back to %.0fs.", raw, _DEFAULT_LLM_TIMEOUT_SECONDS)
        return _DEFAULT_LLM_TIMEOUT_SECONDS


def _load_llm_configs() -> dict[str, dict[str, Any]]:
    """Loads HuggingFace model definitions from LLMs.json keyed by name (mtime-cached)."""
    if not os.path.exists(_LLMS_JSON_PATH):
        return {}
    try:
        mtime = os.path.getmtime(_LLMS_JSON_PATH)
    except OSError:
        return {}
    with _STATE_LOCK:
        if _LLM_CONFIG_CACHE["mtime"] == mtime:
            return _LLM_CONFIG_CACHE["configs"]
        with open(_LLMS_JSON_PATH, "r", encoding="utf-8") as f:
            items = json.load(f)
        configs = {item["name"]: item for item in items if isinstance(item, dict) and "name" in item}
        _LLM_CONFIG_CACHE["mtime"] = mtime
        _LLM_CONFIG_CACHE["configs"] = configs
        return configs


def _extract_message_text(response: Any) -> str:
    """Extracts plain string text from a LangChain message or raw provider response."""
    content = response.content if hasattr(response, "content") else response
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and "text" in part:
                parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        text = "".join(parts)
    else:
        text = "" if content is None else str(content)
    return text


def _get_http_status_code(err: Exception) -> Optional[int]:
    """Extracts an HTTP status code from SDK exceptions when available."""
    status = getattr(err, "status_code", None)
    if isinstance(status, int):
        return status
    resp = getattr(err, "response", None)
    resp_status = getattr(resp, "status_code", None)
    return resp_status if isinstance(resp_status, int) else None


def _is_permanent_key_error(err: Exception) -> bool:
    """Returns True if an error indicates an invalid or credit-depleted key."""
    if _get_http_status_code(err) in (401, 402):
        return True
    msg = str(err).lower()
    return any(marker in msg for marker in _PERMANENT_KEY_ERROR_MARKERS)


def _is_hf_model_error(err: Exception) -> bool:
    """Returns True if an error indicates the HF model/provider itself is unavailable."""
    if _get_http_status_code(err) == 404:
        return True
    msg = f"{type(err).__name__}: {err}".lower()
    return any(marker in msg for marker in _HF_MODEL_ERROR_MARKERS)


def _iter_active_key_indices(provider: str, total_keys: int) -> list[int]:
    """Returns active key indices in round-robin order and advances cursor thread-safely."""
    if total_keys <= 0:
        return []
    with _STATE_LOCK:
        start = _key_cursors.get(provider, 0) % total_keys
        exhausted = _permanent_exhausted_keys.setdefault(provider, set())
        ordered = [(start + offset) % total_keys for offset in range(total_keys)]
        active = [idx for idx in ordered if idx not in exhausted]
        if active:
            _key_cursors[provider] = (active[0] + 1) % total_keys
        return active


def _record_key_outcome(provider: str, idx: int, total_keys: int, permanent_fail: bool = False) -> None:
    with _STATE_LOCK:
        if permanent_fail:
            _permanent_exhausted_keys.setdefault(provider, set()).add(idx)
        if total_keys > 0:
            _key_cursors[provider] = (idx + 1) % total_keys


def _resolve_hf_models(model_names: Optional[list[str]]) -> list[dict[str, Any]]:
    """Resolves requested model names (or defaults) to HF model configs."""
    configs = _load_llm_configs()
    requested = model_names if model_names else _DEFAULT_HF_MODELS
    resolved: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for name in requested:
        if name in configs:
            cfg = configs[name]
            model_id = cfg["model_id"]
            if model_id not in seen_ids:
                seen_ids.add(model_id)
                resolved.append(cfg)
        elif "/" in name and name not in seen_ids:
            seen_ids.add(name)
            resolved.append({"name": name, "model_id": name, "task": "conversational", "provider": "auto"})

    # Append known reliable defaults if none of the requested names matched or as tail fallback
    for fallback_name in _DEFAULT_HF_MODELS:
        cfg = configs.get(fallback_name)
        if cfg and cfg["model_id"] not in seen_ids:
            seen_ids.add(cfg["model_id"])
            resolved.append(cfg)

    return resolved


def _try_groq(query: str, temperature: float) -> Optional[str]:
    """Attempts completion via Groq keys across available high-quality Groq models."""
    groq_keys = _parse_keys("GROQ_API_KEY")
    active_indices = _iter_active_key_indices("groq", len(groq_keys))
    if not active_indices:
        return None

    # Estimate tokens conservatively (Groq on_demand models enforce 8,000 TPM per request).
    est_prompt_tokens = max(1, len(query) // 3) + 180
    if est_prompt_tokens > _GROQ_TPM_LIMIT - 1200:
        logger.info(
            "Prompt (~%d est tokens, %d chars) too close to Groq %d TPM limit; falling back to Gemini directly.",
            est_prompt_tokens,
            len(query),
            _GROQ_TPM_LIMIT,
        )
        return None

    try:
        from langchain_groq import ChatGroq
    except ImportError:
        logger.warning("langchain_groq is not installed, skipping Groq.")
        return None

    logger.info("Trying Groq provider...")
    timeout = _get_llm_timeout_seconds()
    max_tokens = min(2800, max(1100, _GROQ_TPM_LIMIT - est_prompt_tokens - 150))

    for model_name in _GROQ_MODELS:
        active_indices = _iter_active_key_indices("groq", len(groq_keys))
        if not active_indices:
            break

        payload_too_large = False
        for idx in active_indices:
            logger.info("Trying Groq key %d/%d (%s)", idx + 1, len(groq_keys), model_name)
            try:
                kwargs: dict[str, Any] = {
                    "model_name": model_name,
                    "groq_api_key": groq_keys[idx],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "max_retries": 0,
                    "request_timeout": timeout,
                }
                if "gpt-oss" in model_name:
                    kwargs["reasoning_effort"] = "low"
                llm = ChatGroq(**kwargs)
                text = _extract_message_text(llm.invoke(query))
                if not text.strip():
                    raise ValueError("Empty response returned by Groq.")
                _record_key_outcome("groq", idx, len(groq_keys), permanent_fail=False)
                return text
            except Exception as e:
                logger.warning("Error with Groq key %d (%s): %s", idx + 1, model_name, e)
                _record_key_outcome("groq", idx, len(groq_keys), permanent_fail=_is_permanent_key_error(e))

                err_lower = str(e).lower()
                req_limit_match = re.search(r"limit\s+(\d+).*?requested\s+(\d+)", err_lower)
                exceeds_tpm_limit = bool(
                    req_limit_match and int(req_limit_match.group(2)) > int(req_limit_match.group(1))
                )
                if _get_http_status_code(e) == 413 or "request too large" in err_lower or exceeds_tpm_limit:
                    logger.info("Prompt exceeds Groq payload/TPM limit on %s; falling back immediately.", model_name)
                    payload_too_large = True
                    break
                if _get_http_status_code(e) == 404 or "model_not_found" in err_lower or "does not exist" in err_lower:
                    break
        if payload_too_large:
            break
    return None


def _try_gemini(query: str, temperature: float) -> Optional[str]:
    """Attempts completion via Gemini keys across fast/pro fallback models."""
    gemini_keys = _parse_keys("GEMINI_API_KEY")
    active_indices = _iter_active_key_indices("gemini", len(gemini_keys))
    if not active_indices:
        return None

    logger.info("Trying Gemini provider...")
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError:
        logger.warning("langchain_google_genai is not installed, skipping Gemini.")
        return None

    timeout = _get_llm_timeout_seconds()
    for model_name in _GEMINI_MODELS:
        active_indices = _iter_active_key_indices("gemini", len(gemini_keys))
        if not active_indices:
            break

        for idx in active_indices:
            logger.info("Trying Gemini key %d/%d (%s)", idx + 1, len(gemini_keys), model_name)
            try:
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message=r".*uses fixed sampling defaults.*",
                        category=UserWarning,
                    )
                    llm = ChatGoogleGenerativeAI(
                        model=model_name,
                        google_api_key=gemini_keys[idx],
                        temperature=temperature,
                        max_retries=0,
                        timeout=timeout,
                    )
                    text = _extract_message_text(llm.invoke(query))
                if not text.strip():
                    raise ValueError("Empty response returned by Gemini.")
                _record_key_outcome("gemini", idx, len(gemini_keys), permanent_fail=False)
                return text
            except Exception as e:
                logger.warning("Error with Gemini key %d (%s): %s", idx + 1, model_name, e)
                _record_key_outcome("gemini", idx, len(gemini_keys), permanent_fail=_is_permanent_key_error(e))
    return None


def _invoke_hf_with_langchain(cfg: dict[str, Any], token: str, query: str, temperature: float) -> str:
    """Invokes a HuggingFace model using ChatHuggingFace + HuggingFaceEndpoint."""
    from langchain_huggingface import ChatHuggingFace, HuggingFaceEndpoint

    task = cfg.get("task", "conversational")
    provider = cfg.get("provider")
    max_new_tokens = max(int(cfg.get("max_new_tokens", 512)), 2048)

    endpoint_kwargs: dict[str, Any] = {
        "repo_id": cfg["model_id"],
        "huggingfacehub_api_token": token,
        "temperature": temperature,
        "max_new_tokens": max_new_tokens,
        "task": task,
        "timeout": int(_get_llm_timeout_seconds()),
    }
    if provider and provider not in ("auto", "huggingface"):
        endpoint_kwargs["provider"] = provider

    endpoint = HuggingFaceEndpoint(**endpoint_kwargs)
    if task == "conversational":
        # Conversational HF Inference Providers require ChatHuggingFace (chat_completion API);
        # omitting repetition_penalty prevents ChatHuggingFace from mapping it to frequency_penalty.
        llm = ChatHuggingFace(llm=endpoint, temperature=temperature)
        return _extract_message_text(llm.invoke(query))
    return _extract_message_text(endpoint.invoke(query))


def _invoke_hf_with_hub_client(cfg: dict[str, Any], token: str, query: str, temperature: float) -> str:
    """Fallback invocation using huggingface_hub.InferenceClient directly."""
    from huggingface_hub import InferenceClient

    provider = cfg.get("provider") or "auto"
    max_tokens = max(int(cfg.get("max_new_tokens", 512)), 2048)
    client = InferenceClient(api_key=token, provider=provider, timeout=_get_llm_timeout_seconds())
    completion = client.chat_completion(
        model=cfg["model_id"],
        messages=[{"role": "user", "content": query}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return completion.choices[0].message.content or ""


def _try_huggingface(
    query: str, temperature: float, model_names: Optional[list[str]] = None
) -> Optional[str]:
    """Attempts completion via HuggingFace Inference Providers across configured models and tokens."""
    hf_keys = _parse_keys("HF_TOKENS")
    if not _iter_active_key_indices("hf", len(hf_keys)):
        return None

    try:
        import langchain_huggingface  # noqa: F401
        invoker = _invoke_hf_with_langchain
    except ImportError:
        try:
            import huggingface_hub  # noqa: F401
            invoker = _invoke_hf_with_hub_client
        except ImportError:
            logger.warning("langchain_huggingface and huggingface_hub not installed, skipping HuggingFace.")
            return None

    logger.info("Trying HuggingFace provider...")
    models = _resolve_hf_models(model_names)

    for cfg in models:
        active_indices = _iter_active_key_indices("hf", len(hf_keys))
        if not active_indices:
            break

        model_id = cfg["model_id"]
        logger.info(f"Trying HuggingFace model '{model_id}'")

        for idx in active_indices:
            logger.info(f"Trying HuggingFace key {idx + 1}/{len(hf_keys)} on '{model_id}'")
            try:
                text = invoker(cfg, hf_keys[idx], query, temperature)
                if not text.strip():
                    raise ValueError("Empty response returned by HuggingFace.")
                _record_key_outcome("hf", idx, len(hf_keys), permanent_fail=False)
                return text
            except Exception as e:
                logger.warning(f"Error with HuggingFace key {idx + 1} on '{model_id}': {e}")
                if _is_hf_model_error(e):
                    # Model/provider unavailable: try the next model without penalizing this token.
                    break
                _record_key_outcome("hf", idx, len(hf_keys), permanent_fail=_is_permanent_key_error(e))

    return None


def get_llm_response(
    query: str, temperature: float = 0.0, model_names: Optional[list[str]] = None
) -> str:
    """
    Tries to get a response from an LLM by cycling through providers and their keys.
    Priority: 1. Groq, 2. Gemini, 3. HuggingFace.
    If all keys for a provider fail, it moves to the next provider.
    """
    for attempt in (
        lambda: _try_groq(query, temperature),
        lambda: _try_gemini(query, temperature),
        lambda: _try_huggingface(query, temperature, model_names=model_names),
    ):
        result = attempt()
        if result is not None:
            return result

    raise AllTokensExhaustedException(
        "All LLM providers and keys exhausted (Groq, Gemini, HuggingFace). Could not get a response."
    )


def invoke_llm(model_names: list[str], prompt: str, parse_as_json: bool = False):
    """
    Invokes the LLM using the generic_llm cascade (Groq -> Gemini -> HuggingFace)
    and parses/cleans the output according to parse_as_json.
    """
    response = get_llm_response(prompt, model_names=model_names)
    if parse_as_json:
        return extract_json(response)
    return clean_text(response)


if __name__ == "__main__":
    # If run as a script, take the query from command line args or use a default
    user_query = (
        " ".join(sys.argv[1:])
        if len(sys.argv) > 1
        else "Hi, who are you and what model are you based on?"
    )

    print(f"--- Sending Query --- \n{user_query}\n")
    try:
        final_response = get_llm_response(user_query)
        print("\n--- LLM Response ---")
        try:
            print(final_response)
        except UnicodeEncodeError:
            print(final_response.encode("ascii", "replace").decode("ascii"))
    except Exception as err:
        print(f"\n--- Error --- \n{err}")

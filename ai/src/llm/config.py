import json
import logging
import os
import threading
from typing import Any, Optional

from dotenv import load_dotenv

from llm.models import LLMManagerConfig, ProviderConfig

logger = logging.getLogger(__name__)

_LLM_DIR = os.path.dirname(os.path.abspath(__file__))
_ENV_PATH = os.path.abspath(os.path.join(_LLM_DIR, "..", "..", ".env"))
load_dotenv(_ENV_PATH, override=False)

DEFAULT_CONFIG_PATH = os.path.abspath(os.path.join(_LLM_DIR, "..", "config", "llm_config.json"))
DEFAULT_PROVIDER_PRIORITY: tuple[str, ...] = ("gemini", "groq", "huggingface")
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_TIMEOUTS_PER_PROVIDER = 2

_RESERVED_PROVIDER_KEYS = frozenset(
    {
        "adapter",
        "enabled",
        "api_key_env",
        "models",
        "timeout_seconds",
        "max_timeouts",
        "model_catalog_file",
        "model_catalog",
    }
)

_CACHE_LOCK = threading.Lock()
_CONFIG_CACHE: dict[str, Any] = {
    "key": None,
    "data": None,
}
_CATALOG_CACHE: dict[str, dict[str, Any]] = {}


def parse_api_keys(env_var_name: str) -> list[str]:
    """Parses comma/newline separated API keys from an environment variable, deduplicated in order."""
    if not env_var_name:
        return []
    val = os.getenv(env_var_name)
    if not val:
        return []
    cleaned = val.replace("\n", ",").replace('"', "").replace("'", "")
    keys: list[str] = []
    seen: set[str] = set()
    for part in cleaned.split(","):
        key = part.strip()
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def parse_provider_priority(raw_value: Any) -> list[str]:
    """Normalizes a provider priority array (list or comma-separated string), preserving order."""
    if isinstance(raw_value, str):
        items = raw_value.replace("\n", ",").split(",")
    elif isinstance(raw_value, (list, tuple)):
        items = [str(item) for item in raw_value]
    else:
        return []

    priority: list[str] = []
    seen: set[str] = set()
    for item in items:
        name = item.strip().lower()
        if name and name not in seen:
            seen.add(name)
            priority.append(name)
    return priority


def get_llm_timeout_seconds(default: float = DEFAULT_TIMEOUT_SECONDS) -> float:
    """Returns per-request LLM timeout from LLM_TIMEOUT_SECONDS env var or the given default."""
    raw = os.getenv("LLM_TIMEOUT_SECONDS")
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        logger.warning("Invalid LLM_TIMEOUT_SECONDS=%r; falling back to %.0fs.", raw, default)
        return default


def _load_json_cached(path: str) -> Any:
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    with _CACHE_LOCK:
        entry = _CATALOG_CACHE.get(path)
        if entry and entry["mtime"] == mtime:
            return entry["data"]
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        _CATALOG_CACHE[path] = {"mtime": mtime, "data": data}
        return data


def _load_model_catalog(raw_cfg: dict[str, Any], config_dir: str) -> dict[str, dict[str, Any]]:
    catalog: dict[str, dict[str, Any]] = {}
    catalog_file = raw_cfg.get("model_catalog_file")
    if catalog_file:
        resolved_path = catalog_file if os.path.isabs(catalog_file) else os.path.join(config_dir, catalog_file)
        items = _load_json_cached(resolved_path)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and "name" in item:
                    catalog[str(item["name"])] = item
        elif isinstance(items, dict):
            for name, item in items.items():
                if isinstance(item, dict):
                    catalog[str(name)] = item

    inline_catalog = raw_cfg.get("model_catalog")
    if isinstance(inline_catalog, list):
        for item in inline_catalog:
            if isinstance(item, dict) and "name" in item:
                catalog[str(item["name"])] = item
    elif isinstance(inline_catalog, dict):
        for name, item in inline_catalog.items():
            if isinstance(item, dict):
                catalog[str(name)] = item
    return catalog


def _parse_provider_config(name: str, raw_cfg: dict[str, Any], config_dir: str) -> ProviderConfig:
    normalized_name = name.strip().lower()
    adapter = str(raw_cfg.get("adapter") or normalized_name).strip().lower()
    models = raw_cfg.get("models")
    model_list = list(models) if isinstance(models, list) else []
    extra = {k: v for k, v in raw_cfg.items() if k not in _RESERVED_PROVIDER_KEYS}

    timeout_val: Optional[float] = None
    if raw_cfg.get("timeout_seconds") is not None:
        try:
            parsed_timeout = float(raw_cfg["timeout_seconds"])
            if parsed_timeout > 0:
                timeout_val = parsed_timeout
        except (TypeError, ValueError):
            logger.warning("Invalid timeout_seconds for provider '%s'; ignoring.", normalized_name)

    max_timeouts_val: Optional[int] = None
    if raw_cfg.get("max_timeouts") is not None:
        try:
            parsed_max = int(raw_cfg["max_timeouts"])
            if parsed_max >= 1:
                max_timeouts_val = parsed_max
        except (TypeError, ValueError):
            logger.warning("Invalid max_timeouts for provider '%s'; ignoring.", normalized_name)

    return ProviderConfig(
        name=normalized_name,
        adapter=adapter,
        api_key_env=str(raw_cfg.get("api_key_env") or "").strip(),
        enabled=bool(raw_cfg.get("enabled", True)),
        models=model_list,
        timeout_seconds=timeout_val,
        max_timeouts=max_timeouts_val,
        model_catalog=_load_model_catalog(raw_cfg, config_dir),
        extra=extra,
    )


def _read_raw_config(config_path: str) -> dict[str, Any]:
    try:
        mtime = os.path.getmtime(config_path)
    except OSError:
        logger.warning("LLM config file not found at '%s'; using built-in defaults.", config_path)
        return {}

    cache_key = (config_path, mtime)
    with _CACHE_LOCK:
        if _CONFIG_CACHE["key"] == cache_key and _CONFIG_CACHE["data"] is not None:
            return _CONFIG_CACHE["data"]
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError(f"LLM config file '{config_path}' must contain a JSON object.")
        _CONFIG_CACHE["key"] = cache_key
        _CONFIG_CACHE["data"] = data
        return data


def load_llm_manager_config(config_path: Optional[str] = None) -> LLMManagerConfig:
    """
    Loads LLMManagerConfig from config.json (mtime-cached) and applies environment overrides:
    - LLM_CONFIG_PATH: alternate JSON config path
    - LLM_PROVIDER_PRIORITY: comma-separated priority order override
    - LLM_TIMEOUT_SECONDS: per-request timeout override in seconds
    """
    resolved_path = config_path or os.getenv("LLM_CONFIG_PATH") or DEFAULT_CONFIG_PATH
    config_dir = os.path.dirname(os.path.abspath(resolved_path))
    raw = _read_raw_config(resolved_path)

    providers: dict[str, ProviderConfig] = {}
    raw_providers = raw.get("providers")
    if isinstance(raw_providers, dict):
        for name, cfg in raw_providers.items():
            if isinstance(cfg, dict):
                parsed = _parse_provider_config(str(name), cfg, config_dir)
                providers[parsed.name] = parsed

    raw_priority = raw.get("provider_priority")
    priority = parse_provider_priority(raw_priority) if raw_priority is not None else list(DEFAULT_PROVIDER_PRIORITY)

    env_priority = os.getenv("LLM_PROVIDER_PRIORITY")
    if env_priority and env_priority.strip():
        parsed_env_priority = parse_provider_priority(env_priority)
        if parsed_env_priority:
            priority = parsed_env_priority

    if not priority and providers:
        priority = list(providers.keys())
    elif not priority:
        priority = list(DEFAULT_PROVIDER_PRIORITY)

    raw_timeout = raw.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    try:
        file_timeout = float(raw_timeout)
        if file_timeout <= 0:
            file_timeout = DEFAULT_TIMEOUT_SECONDS
    except (TypeError, ValueError):
        logger.warning("Invalid timeout_seconds=%r in LLM config; falling back to %.0fs.", raw_timeout, DEFAULT_TIMEOUT_SECONDS)
        file_timeout = DEFAULT_TIMEOUT_SECONDS
    timeout_seconds = get_llm_timeout_seconds(default=file_timeout)

    raw_max_timeouts = raw.get("max_timeouts_per_provider", DEFAULT_MAX_TIMEOUTS_PER_PROVIDER)
    try:
        max_timeouts = int(raw_max_timeouts)
        if max_timeouts < 1:
            max_timeouts = DEFAULT_MAX_TIMEOUTS_PER_PROVIDER
    except (TypeError, ValueError):
        max_timeouts = DEFAULT_MAX_TIMEOUTS_PER_PROVIDER

    raw_tiers = raw.get("task_tiers")
    task_tiers: dict[str, list[str]] = {}
    if isinstance(raw_tiers, dict):
        for tier_name, tier_val in raw_tiers.items():
            parsed_tier = parse_provider_priority(tier_val)
            if parsed_tier:
                task_tiers[str(tier_name).strip().lower()] = parsed_tier

    raw_tier_models = raw.get("task_tier_models")
    task_tier_models: dict[str, dict[str, list[str]]] = {}
    if isinstance(raw_tier_models, dict):
        for tier_name, prov_map in raw_tier_models.items():
            if not isinstance(prov_map, dict):
                continue
            tier_key = str(tier_name).strip().lower()
            parsed_prov_map: dict[str, list[str]] = {}
            for prov_name, model_list in prov_map.items():
                if not isinstance(model_list, (list, tuple)):
                    continue
                cleaned_models = [str(m).strip() for m in model_list if str(m).strip()]
                if cleaned_models:
                    parsed_prov_map[str(prov_name).strip().lower()] = cleaned_models
            if parsed_prov_map:
                task_tier_models[tier_key] = parsed_prov_map

    return LLMManagerConfig(
        provider_priority=priority,
        timeout_seconds=timeout_seconds,
        max_timeouts_per_provider=max_timeouts,
        providers=providers,
        task_tiers=task_tiers,
        task_tier_models=task_tier_models,
    )

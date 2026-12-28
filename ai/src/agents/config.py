from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional

from agents.base import AgentConfig

logger = logging.getLogger(__name__)

_AGENTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_AGENTS_CONFIG_PATH = os.path.join(_AGENTS_DIR, "config.json")

_CACHE_LOCK = threading.Lock()
_CONFIG_CACHE: Dict[str, Any] = {"key": None, "data": None}


@dataclass
class CoordinatorConfig:
    """Top-level configuration for the multi-agent coordinator and its agents."""

    agents: Dict[str, AgentConfig] = field(default_factory=dict)
    default_pipeline: List[str] = field(
        default_factory=lambda: ["eligibility", "resume_selection", "resume_creation"]
    )
    record_messages: bool = True

    def get_agent_config(self, name: str) -> AgentConfig:
        if name in self.agents:
            return self.agents[name]
        return AgentConfig(name=name, enabled=True, options={})


def _read_raw_config(path: str) -> Dict[str, Any]:
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    cache_key = (path, mtime)
    with _CACHE_LOCK:
        if _CONFIG_CACHE["key"] == cache_key and _CONFIG_CACHE["data"] is not None:
            return _CONFIG_CACHE["data"]
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Agents config at '{path}' must be a JSON object.")
        _CONFIG_CACHE["key"] = cache_key
        _CONFIG_CACHE["data"] = data
        return data


def load_coordinator_config(
    config_path: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> CoordinatorConfig:
    """Load `CoordinatorConfig` from `config.json` (or `AGENT_CONFIG_PATH`) with optional overrides."""
    resolved_path = config_path or os.getenv("AGENT_CONFIG_PATH") or DEFAULT_AGENTS_CONFIG_PATH
    raw = dict(_read_raw_config(resolved_path))
    if overrides:
        raw.update(overrides)

    raw_agents = raw.get("agents") if isinstance(raw.get("agents"), dict) else {}
    agents_cfg: Dict[str, AgentConfig] = {}
    for agent_name, entry in raw_agents.items():
        if isinstance(entry, dict):
            agents_cfg[agent_name] = AgentConfig(
                name=agent_name,
                enabled=bool(entry.get("enabled", True)),
                options=dict(entry.get("options") or {}),
            )

    raw_wf = raw.get("workflow") if isinstance(raw.get("workflow"), dict) else {}
    pipeline = list(
        raw_wf.get("default_pipeline") or ["eligibility", "resume_selection", "resume_creation"]
    )
    record_messages = bool(raw_wf.get("record_messages", True))

    return CoordinatorConfig(
        agents=agents_cfg,
        default_pipeline=pipeline,
        record_messages=record_messages,
    )

from __future__ import annotations

import threading
from typing import Dict, List, Optional

from agents.core.base import BaseAgent


class AgentRegistry:
    """Thread-safe registry for discovering and resolving specialized agents by name or capability."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._agents: Dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent, *, replace: bool = True) -> None:
        name = agent.name.strip()
        if not name:
            raise ValueError("Agent name must be non-empty.")
        with self._lock:
            if not replace and name in self._agents:
                raise ValueError(f"Agent '{name}' is already registered.")
            self._agents[name] = agent

    def unregister(self, name: str) -> Optional[BaseAgent]:
        with self._lock:
            return self._agents.pop(name, None)

    def get(self, name: str) -> Optional[BaseAgent]:
        with self._lock:
            return self._agents.get(name)

    def require(self, name: str) -> BaseAgent:
        agent = self.get(name)
        if agent is None:
            raise KeyError(f"Agent '{name}' is not registered.")
        return agent

    def find_by_capability(self, capability: str) -> List[BaseAgent]:
        with self._lock:
            return [
                agent
                for agent in self._agents.values()
                if capability in getattr(agent, "capabilities", ())
            ]

    def find_by_message_type(self, message_type: str) -> List[BaseAgent]:
        with self._lock:
            return [
                agent
                for agent in self._agents.values()
                if agent.can_handle(message_type)
            ]

    def list_names(self) -> List[str]:
        with self._lock:
            return list(self._agents.keys())

    def all_agents(self) -> Dict[str, BaseAgent]:
        with self._lock:
            return dict(self._agents)

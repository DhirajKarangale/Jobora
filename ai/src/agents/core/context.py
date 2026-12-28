from __future__ import annotations

import threading
from typing import Any, Callable, Dict, List, Optional
import uuid

from agents.core.messages import AgentMessage


class SharedAgentContext:
    """
    Thread-safe shared blackboard enabling agents to exchange structured artifacts
    and observe correlated messages without coupling to each other's internals.
    """

    def __init__(
        self,
        *,
        correlation_id: Optional[str] = None,
        job_id: str = "",
        initial_artifacts: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.correlation_id: str = correlation_id or uuid.uuid4().hex
        self.job_id: str = str(job_id or "")
        self._lock = threading.RLock()
        self._artifacts: Dict[str, Any] = dict(initial_artifacts or {})
        self._metadata: Dict[str, Any] = dict(metadata or {})
        self._messages: List[AgentMessage] = []
        self._on_event: Optional[Callable[[Dict[str, Any]], None]] = on_event

    def set_event_callback(self, on_event: Optional[Callable[[Dict[str, Any]], None]]) -> None:
        with self._lock:
            self._on_event = on_event

    def emit_event(self, event: Dict[str, Any]) -> None:
        with self._lock:
            cb = self._on_event
        if cb is not None:
            try:
                cb(dict(event))
            except Exception:
                pass

    def set_artifact(self, key: str, value: Any) -> None:
        with self._lock:
            self._artifacts[key] = value

    def get_artifact(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._artifacts.get(key, default)

    def has_artifact(self, key: str) -> bool:
        with self._lock:
            return key in self._artifacts

    def update_metadata(self, **kwargs: Any) -> None:
        with self._lock:
            self._metadata.update(kwargs)

    def get_metadata(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._metadata.get(key, default)

    def record_message(self, message: AgentMessage) -> None:
        with self._lock:
            self._messages.append(message)

    def get_messages(
        self,
        *,
        sender: Optional[str] = None,
        recipient: Optional[str] = None,
        message_type: Optional[str] = None,
    ) -> List[AgentMessage]:
        with self._lock:
            return [
                m
                for m in self._messages
                if (sender is None or m.sender == sender)
                and (recipient is None or m.recipient == recipient)
                and (message_type is None or m.message_type == message_type)
            ]

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "correlation_id": self.correlation_id,
                "job_id": self.job_id,
                "artifacts": dict(self._artifacts),
                "metadata": dict(self._metadata),
                "message_count": len(self._messages),
            }

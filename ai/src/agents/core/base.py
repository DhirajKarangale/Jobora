from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import logging
import time
from typing import Any, ClassVar, Dict, Generic, Optional, Tuple, TypeVar

from agents.core.context import SharedAgentContext
from agents.core.messages import AgentMessage, AgentResult, AgentStatus
from agents.core.protocols import MessageBusProtocol
from llm import AllTokensExhaustedException

InputT = TypeVar("InputT")
OutputT = TypeVar("OutputT")

logger = logging.getLogger(__name__)


@dataclass
class AgentConfig:
    """Configuration envelope for any specialized agent."""

    name: str
    enabled: bool = True
    options: Dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.options.get(key, default)


class BaseAgent(ABC, Generic[InputT, OutputT]):
    """
    Abstract base class for all specialized agents.

    Each agent owns an independent responsibility, exposes a typed `run()` interface
    for standalone use, and supports `handle_message()` for coordinator-managed
    structured message passing.
    """

    default_name: ClassVar[str] = "base_agent"
    capabilities: ClassVar[Tuple[str, ...]] = ()
    handled_message_types: ClassVar[Tuple[str, ...]] = ()

    def __init__(
        self,
        config: Optional[AgentConfig] = None,
        *,
        message_bus: Optional[MessageBusProtocol] = None,
    ) -> None:
        self.config: AgentConfig = config or AgentConfig(name=self.default_name)
        if not self.config.name:
            self.config.name = self.default_name
        self._message_bus: Optional[MessageBusProtocol] = message_bus

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    def attach_message_bus(self, bus: MessageBusProtocol) -> None:
        """Attach a coordinator message bus so this agent can communicate without tight coupling."""
        self._message_bus = bus

    def can_handle(self, message_type: str) -> bool:
        return message_type in self.handled_message_types

    def communicate(
        self,
        recipient: str,
        message_type: str,
        payload: Any,
        context: Optional[SharedAgentContext] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AgentMessage:
        """Send a structured message to another agent through the attached coordinator."""
        if self._message_bus is None:
            raise RuntimeError(
                f"Agent '{self.name}' cannot message '{recipient}' because no coordinator/message bus is attached."
            )
        return self._message_bus.send(
            sender=self.name,
            recipient=recipient,
            message_type=message_type,
            payload=payload,
            context=context,
            metadata=metadata,
        )

    @abstractmethod
    def run(self, request: InputT, context: Optional[SharedAgentContext] = None) -> OutputT:
        """Execute this agent's core responsibility synchronously."""

    def handle_message(
        self,
        message: AgentMessage,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentMessage:
        """Handle an incoming `AgentMessage` and return a correlated reply message."""
        if not self.can_handle(message.message_type):
            raise ValueError(
                f"Agent '{self.name}' does not handle message_type '{message.message_type}'."
            )
        output = self.run(message.payload, context=context)
        reply = message.reply(sender=self.name, payload=output)
        if context is not None:
            context.record_message(reply)
        return reply

    def execute(
        self,
        request: InputT,
        context: Optional[SharedAgentContext] = None,
    ) -> AgentResult:
        """Execute the agent with timing, status wrapping, and token-exhaustion propagation."""
        if not self.enabled:
            return AgentResult(
                agent_name=self.name,
                status=AgentStatus.SKIPPED,
                data=None,
                metadata={"reason": "Agent disabled by configuration."},
            )

        start = time.perf_counter()
        try:
            output = self.run(request, context=context)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return AgentResult(
                agent_name=self.name,
                status=AgentStatus.SUCCESS,
                data=output,
                messages=context.get_messages(sender=self.name) if context else [],
                latency_ms=latency_ms,
            )
        except AllTokensExhaustedException:
            raise
        except Exception as err:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.exception("[%s] Execution error: %s", self.name, err)
            return AgentResult(
                agent_name=self.name,
                status=AgentStatus.FAILED,
                data=None,
                errors=[str(err)],
                latency_ms=latency_ms,
            )

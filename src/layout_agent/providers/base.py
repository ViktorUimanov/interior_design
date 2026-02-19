from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import AgentReasoningResult, ProviderContext, ProviderKind


class MultimodalLayoutProvider(ABC):
    """Interface for providers that reason on image+text and emit tool actions."""

    kind: ProviderKind

    @abstractmethod
    def plan_actions(self, context: ProviderContext) -> AgentReasoningResult:
        raise NotImplementedError

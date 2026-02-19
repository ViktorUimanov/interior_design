from __future__ import annotations

from ..models import ProviderKind
from .base import MultimodalLayoutProvider
from .claude import ClaudeLayoutProvider
from .codex import CodexLayoutProvider


class ProviderRouter:
    """Routes layout jobs to selected provider; defaults to Codex."""

    def __init__(self) -> None:
        self._providers: dict[ProviderKind, MultimodalLayoutProvider] = {
            ProviderKind.CODEX: CodexLayoutProvider(),
            ProviderKind.CLAUDE: ClaudeLayoutProvider(),
        }

    def resolve(self, preferred: ProviderKind | None) -> tuple[MultimodalLayoutProvider, list[str]]:
        if preferred is None:
            return self._providers[ProviderKind.CODEX], []

        provider = self._providers.get(preferred)
        if provider is None:
            warning = f"Unknown provider '{preferred}'. Falling back to codex."
            return self._providers[ProviderKind.CODEX], [warning]

        return provider, []

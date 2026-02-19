from __future__ import annotations

from ..models import AgentAction, AgentReasoningResult, ProviderContext, ProviderKind
from .base import MultimodalLayoutProvider


class ClaudeLayoutProvider(MultimodalLayoutProvider):
    """Secondary provider option routed on request."""

    kind = ProviderKind.CLAUDE

    def plan_actions(self, context: ProviderContext) -> AgentReasoningResult:
        actions: list[AgentAction] = []
        warnings: list[str] = []
        confidence = 0.83

        if (
            context.reference_measurement_m is not None
            and context.reference_length_px is not None
            and context.reference_length_px > 0
        ):
            scale = context.reference_measurement_m / context.reference_length_px
            actions.append(AgentAction(name="set_scale", arguments={"scale_m_per_px": scale}))
        else:
            confidence -= 0.18
            warnings.append("Claude draft generated without metric scale lock.")

        actions.extend(
            [
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 0, "y": 0}, "end": {"x": 900, "y": 0}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 900, "y": 0}, "end": {"x": 900, "y": 650}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 900, "y": 650}, "end": {"x": 0, "y": 650}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 0, "y": 650}, "end": {"x": 0, "y": 0}},
                ),
                AgentAction(
                    name="add_room",
                    arguments={
                        "name": "Primary Space",
                        "vertices": [
                            {"x": 0, "y": 0},
                            {"x": 900, "y": 0},
                            {"x": 900, "y": 650},
                            {"x": 0, "y": 650},
                        ],
                    },
                ),
                AgentAction(
                    name="add_opening",
                    arguments={"wall_id": "wall-2", "kind": "door", "width_m": 0.85, "offset_m": 1.2},
                ),
            ]
        )

        return AgentReasoningResult(actions=actions, confidence=max(0.0, confidence), warnings=warnings)

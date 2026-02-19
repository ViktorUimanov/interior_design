import unittest

from layout_agent.models import AgentAction, AgentReasoningResult, PipelineInput, PipelineStatus, ProviderKind
from layout_agent.pipeline import LayoutPipeline
from layout_agent.providers.codex import CodexLayoutProvider


class StubRouter:
    def __init__(self, provider) -> None:
        self._provider = provider

    def resolve(self, preferred):
        return self._provider, []


class RepairingProvider:
    kind = ProviderKind.CODEX

    def __init__(self) -> None:
        self.calls = 0

    def plan_actions(self, context) -> AgentReasoningResult:
        self.calls += 1
        if self.calls == 1:
            # Bad action shape on first call triggers tool execution errors and retry feedback.
            return AgentReasoningResult(
                actions=[AgentAction(name="add_room", arguments={"name": "Broken Room"})],
                confidence=0.9,
                warnings=[],
            )

        return AgentReasoningResult(
            actions=[
                AgentAction(name="set_scale", arguments={"scale_m_per_px": 0.01}),
                AgentAction(name="add_wall", arguments={"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 0}}),
                AgentAction(name="add_wall", arguments={"start": {"x": 100, "y": 0}, "end": {"x": 100, "y": 80}}),
                AgentAction(name="add_wall", arguments={"start": {"x": 100, "y": 80}, "end": {"x": 0, "y": 80}}),
                AgentAction(name="add_wall", arguments={"start": {"x": 0, "y": 80}, "end": {"x": 0, "y": 0}}),
                AgentAction(
                    name="add_room",
                    arguments={
                        "name": "Recovered Room",
                        "vertices": [{"x": 0, "y": 0}, {"x": 100, "y": 0}, {"x": 100, "y": 80}, {"x": 0, "y": 80}],
                    },
                ),
            ],
            confidence=0.85,
            warnings=[],
        )


class LayoutPipelineTests(unittest.TestCase):
    def test_default_provider_is_codex_and_requests_scale_when_missing(self) -> None:
        pipeline = LayoutPipeline()

        result = pipeline.run(PipelineInput(image_path="/tmp/floorplan.png"))

        self.assertEqual(result.provider_used, ProviderKind.CODEX)
        self.assertEqual(result.status, PipelineStatus.NEEDS_USER_INPUT)
        self.assertIsNotNone(result.cad_representation)
        self.assertGreater(len(result.cad_representation.layers), 0)
        self.assertTrue(any(req.field_key == "reference_measurement_m" for req in result.correction_requests))

    def test_codex_ready_when_reference_measurement_is_supplied(self) -> None:
        pipeline = LayoutPipeline()

        result = pipeline.run(
            PipelineInput(
                image_path="/tmp/floorplan.png",
                preferred_provider=ProviderKind.CODEX,
                reference_measurement_m=4.2,
                reference_length_px=380,
                minimum_confidence=0.6,
            )
        )

        self.assertEqual(result.status, PipelineStatus.READY)
        self.assertIsNotNone(result.layout)
        self.assertIsNotNone(result.layout.scale_m_per_px)
        self.assertGreaterEqual(result.confidence, 0.6)

    def test_claude_router_path_is_available(self) -> None:
        pipeline = LayoutPipeline()

        result = pipeline.run(
            PipelineInput(
                image_path="/tmp/floorplan.png",
                preferred_provider=ProviderKind.CLAUDE,
                reference_measurement_m=5.0,
                reference_length_px=400,
                minimum_confidence=0.6,
            )
        )

        self.assertEqual(result.provider_used, ProviderKind.CLAUDE)
        self.assertEqual(result.status, PipelineStatus.READY)
        self.assertIsNotNone(result.cad_representation)
        self.assertGreater(len(result.editable_snapshot), 0)

    def test_pipeline_retries_after_tool_errors_and_recovers(self) -> None:
        provider = RepairingProvider()
        pipeline = LayoutPipeline(router=StubRouter(provider))

        result = pipeline.run(
            PipelineInput(
                image_path="/tmp/floorplan.png",
                minimum_confidence=0.6,
                max_agent_rounds=2,
            )
        )

        self.assertEqual(provider.calls, 2)
        self.assertEqual(result.status, PipelineStatus.READY)
        self.assertTrue(any("agent_round:2" in item for item in result.audit_trail))

    def test_codex_can_derive_walls_from_room_polygon(self) -> None:
        provider = CodexLayoutProvider()
        actions = [
            AgentAction(
                name="add_room",
                arguments={
                    "name": "Shell",
                    "vertices": [{"x": 0, "y": 0}, {"x": 100, "y": 0}, {"x": 100, "y": 60}, {"x": 0, "y": 60}],
                },
            )
        ]
        derived = provider._derive_walls_from_room_actions(actions)
        self.assertGreaterEqual(len(derived), 4)
        self.assertTrue(all(a.name == "add_wall" for a in derived))


if __name__ == "__main__":
    unittest.main()

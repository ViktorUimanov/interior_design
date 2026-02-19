from __future__ import annotations

from .models import (
    CorrectionRequest,
    PipelineInput,
    PipelineOutput,
    PipelineStatus,
    ProviderContext,
    ProviderKind,
)
from .providers.router import ProviderRouter
from .representation import CadRepresentationBuilder
from .tooling import LayoutToolExecutor
from .validation import LayoutValidator


class LayoutPipeline:
    """Orchestrates image -> agent reasoning -> tools -> validation -> correction loop."""

    def __init__(self, router: ProviderRouter | None = None, validator: LayoutValidator | None = None) -> None:
        self.router = router or ProviderRouter()
        self.validator = validator or LayoutValidator()
        self.representation_builder = CadRepresentationBuilder()

    def run(self, request: PipelineInput) -> PipelineOutput:
        audit: list[str] = []
        warnings: list[str] = [
            "Ideation output only. Dimensions, structure, and code compliance require licensed professional verification."
        ]

        try:
            provider, route_warnings = self.router.resolve(request.preferred_provider)
            warnings.extend(route_warnings)
            audit.append(f"provider:{provider.kind.value}")
            feedback_notes: list[str] = []
            max_rounds = max(1, request.max_agent_rounds)
            latest_output: PipelineOutput | None = None

            for round_index in range(1, max_rounds + 1):
                audit.append(f"agent_round:{round_index}")
                context = ProviderContext(
                    image_path=request.image_path,
                    user_prompt=request.user_prompt,
                    reference_measurement_m=request.reference_measurement_m,
                    reference_length_px=request.reference_length_px,
                    agent_log_path=request.agent_log_path,
                    feedback_notes=feedback_notes.copy(),
                    attempt_index=round_index,
                )

                reasoning = provider.plan_actions(context)
                warnings.extend(reasoning.warnings)
                audit.append(f"agent_actions:{len(reasoning.actions)}")

                executor = LayoutToolExecutor(source_image=request.image_path)
                for action in reasoning.actions:
                    executor.execute(action)

                layout = executor.build()
                validation = self.validator.validate(layout)
                confidence = max(0.0, min(1.0, reasoning.confidence - validation.confidence_penalty))
                correction_requests = self._build_correction_requests(validation, confidence, request.minimum_confidence)

                status = PipelineStatus.NEEDS_USER_INPUT if correction_requests else PipelineStatus.READY
                audit.extend(executor.audit)
                audit.append(f"tool_errors:{len(executor.errors)}")
                audit.append(f"validation_issues:{len(validation.issues)}")
                audit.append(f"confidence:{confidence:.2f}")

                latest_output = PipelineOutput(
                    status=status,
                    provider_used=provider.kind,
                    confidence=confidence,
                    layout=layout,
                    cad_representation=self.representation_builder.build(layout),
                    editable_snapshot=executor.snapshot(),
                    validation=validation,
                    warnings=warnings.copy(),
                    correction_requests=correction_requests,
                    audit_trail=audit.copy(),
                )

                retry_feedback = self._build_retry_feedback(
                    tool_errors=executor.errors,
                    validation=validation,
                    confidence=confidence,
                    minimum_confidence=request.minimum_confidence,
                )
                can_retry = round_index < max_rounds and bool(retry_feedback)

                if can_retry:
                    feedback_notes = retry_feedback
                    warnings.append("Agent retry requested due to execution/validation issues; attempting self-repair.")
                    continue

                return latest_output

            if latest_output is not None:
                return latest_output

        except Exception as exc:
            warnings.append(str(exc))
            audit.append("pipeline_exception")
            return PipelineOutput(
                status=PipelineStatus.FAILED,
                provider_used=request.preferred_provider or ProviderKind.CODEX,
                confidence=0.0,
                layout=None,
                cad_representation=None,
                editable_snapshot=[],
                validation=self.validator.validate(LayoutToolExecutor(request.image_path).build()),
                warnings=warnings,
                correction_requests=[
                    CorrectionRequest(
                        field_key="retry",
                        question="The pipeline failed unexpectedly. Please retry with a clearer layout image.",
                    )
                ],
                audit_trail=audit,
            )

        return PipelineOutput(
            status=PipelineStatus.FAILED,
            provider_used=request.preferred_provider or ProviderKind.CODEX,
            confidence=0.0,
            layout=None,
            cad_representation=None,
            editable_snapshot=[],
            validation=self.validator.validate(LayoutToolExecutor(request.image_path).build()),
            warnings=warnings + ["No pipeline output produced."],
            correction_requests=[
                CorrectionRequest(
                    field_key="retry",
                    question="The pipeline ended without a result. Please retry with a clearer layout image.",
                )
            ],
            audit_trail=audit + ["pipeline_no_output"],
        )

    def _build_correction_requests(self, validation, confidence: float, minimum_confidence: float) -> list[CorrectionRequest]:
        requests: list[CorrectionRequest] = []

        if any(issue.code == "missing_scale" for issue in validation.issues):
            requests.append(
                CorrectionRequest(
                    field_key="reference_measurement_m",
                    question="Provide one known real-world distance in meters from the layout.",
                )
            )
            requests.append(
                CorrectionRequest(
                    field_key="reference_length_px",
                    question="Provide the matching pixel distance for that same segment in the image.",
                )
            )

        if confidence < minimum_confidence:
            requests.append(
                CorrectionRequest(
                    field_key="manual_layout_review",
                    question=(
                        "Confidence is below threshold. Review wall/room geometry in the editor and adjust before finalizing."
                    ),
                )
            )

        return requests

    def _build_retry_feedback(
        self,
        *,
        tool_errors: list[str],
        validation,
        confidence: float,
        minimum_confidence: float,
    ) -> list[str]:
        feedback: list[str] = []

        for error in tool_errors:
            feedback.append(f"Tool execution error: {error}")

        for issue in validation.issues:
            if issue.code == "missing_scale":
                continue
            if issue.severity.value == "error":
                feedback.append(f"Validation error [{issue.code}]: {issue.message}")

        if not feedback and confidence < minimum_confidence:
            feedback.append(
                f"Confidence {confidence:.2f} is below threshold {minimum_confidence:.2f}. Return a simpler, valid action plan."
            )

        return feedback

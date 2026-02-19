from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ProviderKind(str, Enum):
    CODEX = "codex"
    CLAUDE = "claude"


class PipelineStatus(str, Enum):
    READY = "ready"
    NEEDS_USER_INPUT = "needs_user_input"
    FAILED = "failed"


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(slots=True)
class Point2D:
    x: float
    y: float


@dataclass(slots=True)
class WallSegment:
    id: str
    start: Point2D
    end: Point2D
    thickness_m: float = 0.12


@dataclass(slots=True)
class Opening:
    id: str
    wall_id: str
    kind: str
    width_m: float
    offset_m: float


@dataclass(slots=True)
class RoomPolygon:
    id: str
    name: str
    vertices: list[Point2D]


@dataclass(slots=True)
class Annotation:
    id: str
    level: Severity
    text: str
    target_id: str | None = None


@dataclass(slots=True)
class CanonicalLayoutV1:
    schema_version: str = "1.0.0"
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    units: str = "metric"
    scale_m_per_px: float | None = None
    walls: list[WallSegment] = field(default_factory=list)
    openings: list[Opening] = field(default_factory=list)
    rooms: list[RoomPolygon] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AgentAction:
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ProviderContext:
    image_path: str
    user_prompt: str = ""
    reference_measurement_m: float | None = None
    reference_length_px: float | None = None
    agent_log_path: str | None = None
    feedback_notes: list[str] = field(default_factory=list)
    attempt_index: int = 1


@dataclass(slots=True)
class AgentReasoningResult:
    actions: list[AgentAction]
    confidence: float
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ValidationIssue:
    code: str
    severity: Severity
    message: str


@dataclass(slots=True)
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)
    confidence_penalty: float = 0.0


@dataclass(slots=True)
class CorrectionRequest:
    field_key: str
    question: str


@dataclass(slots=True)
class EditableEntity:
    id: str
    entity_type: str
    payload: dict[str, Any]


@dataclass(slots=True)
class CadLayer:
    name: str
    color_index: int
    line_type: str = "CONTINUOUS"


@dataclass(slots=True)
class CadLineEntity:
    id: str
    layer: str
    start: Point2D
    end: Point2D
    source_id: str
    entity_type: str


@dataclass(slots=True)
class CadPolylineEntity:
    id: str
    layer: str
    closed: bool
    vertices: list[Point2D]
    source_id: str
    entity_type: str
    label: str | None = None


@dataclass(slots=True)
class CadReferenceEntity:
    id: str
    layer: str
    source_id: str
    entity_type: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CadRepresentationV1:
    schema_version: str = "1.0.0"
    coordinate_space: str = "image_px"
    units: str = "metric"
    scale_m_per_px: float | None = None
    layers: list[CadLayer] = field(default_factory=list)
    lines: list[CadLineEntity] = field(default_factory=list)
    polylines: list[CadPolylineEntity] = field(default_factory=list)
    references: list[CadReferenceEntity] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PipelineInput:
    image_path: str
    user_prompt: str = ""
    preferred_provider: ProviderKind | None = None
    minimum_confidence: float = 0.75
    reference_measurement_m: float | None = None
    reference_length_px: float | None = None
    agent_log_path: str | None = None
    max_agent_rounds: int = 2


@dataclass(slots=True)
class PipelineOutput:
    status: PipelineStatus
    provider_used: ProviderKind
    confidence: float
    layout: CanonicalLayoutV1 | None
    cad_representation: CadRepresentationV1 | None
    editable_snapshot: list[EditableEntity]
    validation: ValidationReport
    warnings: list[str]
    correction_requests: list[CorrectionRequest]
    audit_trail: list[str]

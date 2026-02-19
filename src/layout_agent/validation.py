from __future__ import annotations

from .models import CanonicalLayoutV1, Severity, ValidationIssue, ValidationReport


class LayoutValidator:
    """Ensures canonical plan integrity and computes confidence penalties."""

    def validate(self, layout: CanonicalLayoutV1) -> ValidationReport:
        issues: list[ValidationIssue] = []

        if layout.scale_m_per_px is None:
            issues.append(
                ValidationIssue(
                    code="missing_scale",
                    severity=Severity.ERROR,
                    message="Scale could not be inferred. Request one reference measurement.",
                )
            )

        if len(layout.walls) < 3:
            issues.append(
                ValidationIssue(
                    code="too_few_walls",
                    severity=Severity.ERROR,
                    message="Layout has too few walls for a usable floorplan draft.",
                )
            )

        for room in layout.rooms:
            if len(room.vertices) < 3:
                issues.append(
                    ValidationIssue(
                        code="invalid_room_polygon",
                        severity=Severity.ERROR,
                        message=f"Room '{room.name}' has fewer than 3 vertices.",
                    )
                )

        for opening in layout.openings:
            if not any(wall.id == opening.wall_id for wall in layout.walls):
                issues.append(
                    ValidationIssue(
                        code="opening_wall_missing",
                        severity=Severity.WARNING,
                        message=f"Opening {opening.id} references missing wall {opening.wall_id}.",
                    )
                )

        confidence_penalty = self._penalty(issues)
        return ValidationReport(issues=issues, confidence_penalty=confidence_penalty)

    def _penalty(self, issues: list[ValidationIssue]) -> float:
        penalty = 0.0
        for issue in issues:
            if issue.severity == Severity.ERROR:
                penalty += 0.22
            elif issue.severity == Severity.WARNING:
                penalty += 0.08
        return min(penalty, 0.7)

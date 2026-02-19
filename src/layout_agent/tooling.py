from __future__ import annotations

from dataclasses import asdict

from .models import (
    AgentAction,
    Annotation,
    CanonicalLayoutV1,
    EditableEntity,
    Opening,
    Point2D,
    RoomPolygon,
    Severity,
    WallSegment,
)


class LayoutToolExecutor:
    """Executes geometry/edit actions issued by the multimodal agent."""

    def __init__(self, source_image: str) -> None:
        self._layout = CanonicalLayoutV1(metadata={"source_image": source_image})
        self._entity_counter = 0
        self._audit: list[str] = []
        self._errors: list[str] = []

    @property
    def audit(self) -> list[str]:
        return self._audit

    @property
    def errors(self) -> list[str]:
        return self._errors

    def execute(self, action: AgentAction) -> None:
        name = action.name
        args = action.arguments
        try:
            if name == "set_scale":
                self._set_scale(args["scale_m_per_px"])
            elif name == "add_wall":
                self._add_wall(args["start"], args["end"], args.get("thickness_m", 0.12))
            elif name == "add_room":
                self._add_room(args["name"], args["vertices"])
            elif name == "add_opening":
                self._add_opening(
                    wall_id=args["wall_id"],
                    kind=args.get("kind", "door"),
                    width_m=args["width_m"],
                    offset_m=args.get("offset_m", 0.0),
                )
            elif name == "add_annotation":
                self._add_annotation(
                    text=args["text"],
                    level=args.get("level", Severity.INFO.value),
                    target_id=args.get("target_id"),
                )
            elif name == "mark_uncertainty":
                self._add_annotation(
                    text=args["reason"],
                    level=Severity.WARNING.value,
                    target_id=args.get("target_id"),
                )
            else:
                self._record_error(f"Unsupported action ignored: {name}")

            self._audit.append(f"executed:{name}")
        except Exception as exc:
            self._record_error(f"Action '{name}' failed: {exc}")
            self._audit.append(f"failed:{name}")

    def build(self) -> CanonicalLayoutV1:
        return self._layout

    def snapshot(self) -> list[EditableEntity]:
        entities: list[EditableEntity] = []

        for wall in self._layout.walls:
            entities.append(
                EditableEntity(
                    id=wall.id,
                    entity_type="wall",
                    payload={
                        "start": asdict(wall.start),
                        "end": asdict(wall.end),
                        "thickness_m": wall.thickness_m,
                    },
                )
            )

        for room in self._layout.rooms:
            entities.append(
                EditableEntity(
                    id=room.id,
                    entity_type="room",
                    payload={
                        "name": room.name,
                        "vertices": [asdict(p) for p in room.vertices],
                    },
                )
            )

        for opening in self._layout.openings:
            entities.append(
                EditableEntity(
                    id=opening.id,
                    entity_type="opening",
                    payload={
                        "wall_id": opening.wall_id,
                        "kind": opening.kind,
                        "width_m": opening.width_m,
                        "offset_m": opening.offset_m,
                    },
                )
            )

        return entities

    def _next_id(self, prefix: str) -> str:
        self._entity_counter += 1
        return f"{prefix}-{self._entity_counter}"

    def _set_scale(self, scale_m_per_px: float) -> None:
        self._layout.scale_m_per_px = float(scale_m_per_px)

    def _add_wall(
        self,
        start: dict[str, float],
        end: dict[str, float],
        thickness_m: float,
    ) -> None:
        wall = WallSegment(
            id=self._next_id("wall"),
            start=Point2D(x=float(start["x"]), y=float(start["y"])),
            end=Point2D(x=float(end["x"]), y=float(end["y"])),
            thickness_m=float(thickness_m),
        )
        self._layout.walls.append(wall)

    def _add_room(self, name: str, vertices: list[dict[str, float]]) -> None:
        room = RoomPolygon(
            id=self._next_id("room"),
            name=name,
            vertices=[Point2D(x=float(v["x"]), y=float(v["y"])) for v in vertices],
        )
        self._layout.rooms.append(room)

    def _add_opening(self, wall_id: str, kind: str, width_m: float, offset_m: float) -> None:
        wall_exists = any(w.id == wall_id for w in self._layout.walls)
        if not wall_exists:
            self._record_error(f"Opening references unknown wall: {wall_id}")
            return

        opening = Opening(
            id=self._next_id("opening"),
            wall_id=wall_id,
            kind=kind,
            width_m=float(width_m),
            offset_m=float(offset_m),
        )
        self._layout.openings.append(opening)

    def _add_annotation(self, text: str, level: str, target_id: str | None = None) -> None:
        parsed_level = Severity(level)
        annotation = Annotation(
            id=self._next_id("annotation"),
            level=parsed_level,
            text=text,
            target_id=target_id,
        )
        self._layout.annotations.append(annotation)

    def _record_error(self, message: str) -> None:
        self._errors.append(message)
        self._add_annotation(text=message, level=Severity.WARNING.value)

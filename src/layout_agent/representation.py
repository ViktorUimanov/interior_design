from __future__ import annotations

from .models import (
    CadLayer,
    CadLineEntity,
    CadPolylineEntity,
    CadReferenceEntity,
    CadRepresentationV1,
    CanonicalLayoutV1,
)


class CadRepresentationBuilder:
    """Builds a CAD-like view model from canonical layout for production-style editors."""

    def build(self, layout: CanonicalLayoutV1) -> CadRepresentationV1:
        layers = [
            CadLayer(name="A-WALL", color_index=7),
            CadLayer(name="A-ROOM", color_index=3),
            CadLayer(name="A-OPENING", color_index=2),
            CadLayer(name="A-ANNO", color_index=1),
        ]

        lines: list[CadLineEntity] = []
        polylines: list[CadPolylineEntity] = []
        references: list[CadReferenceEntity] = []

        for wall in layout.walls:
            lines.append(
                CadLineEntity(
                    id=f"cad-line-{wall.id}",
                    layer="A-WALL",
                    start=wall.start,
                    end=wall.end,
                    source_id=wall.id,
                    entity_type="wall",
                )
            )

        for room in layout.rooms:
            polylines.append(
                CadPolylineEntity(
                    id=f"cad-poly-{room.id}",
                    layer="A-ROOM",
                    closed=True,
                    vertices=room.vertices,
                    source_id=room.id,
                    entity_type="room",
                    label=room.name,
                )
            )

        for opening in layout.openings:
            references.append(
                CadReferenceEntity(
                    id=f"cad-ref-{opening.id}",
                    layer="A-OPENING",
                    source_id=opening.id,
                    entity_type="opening",
                    payload={
                        "wall_id": opening.wall_id,
                        "kind": opening.kind,
                        "width_m": opening.width_m,
                        "offset_m": opening.offset_m,
                    },
                )
            )

        for annotation in layout.annotations:
            references.append(
                CadReferenceEntity(
                    id=f"cad-ref-{annotation.id}",
                    layer="A-ANNO",
                    source_id=annotation.id,
                    entity_type="annotation",
                    payload={
                        "level": annotation.level.value,
                        "text": annotation.text,
                        "target_id": annotation.target_id,
                    },
                )
            )

        return CadRepresentationV1(
            scale_m_per_px=layout.scale_m_per_px,
            layers=layers,
            lines=lines,
            polylines=polylines,
            references=references,
            metadata={
                "schema_source": layout.schema_version,
                "generated_from": "canonical_layout_v1",
            },
        )

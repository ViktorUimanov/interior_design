from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from .models import CadRepresentationV1, Point2D


@dataclass(slots=True)
class Bounds:
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        return max(1.0, self.max_x - self.min_x)

    @property
    def height(self) -> float:
        return max(1.0, self.max_y - self.min_y)


class CadPreviewRenderer:
    """Renders CAD representation to SVG/HTML for visual inspection."""

    _LAYER_COLORS = {
        "A-WALL": "#f5f5f5",
        "A-ROOM": "#42f58d",
        "A-OPENING": "#ffbf47",
        "A-ANNO": "#ff5e5e",
    }

    def to_svg(self, cad: CadRepresentationV1) -> str:
        bounds = self._compute_bounds(cad)
        pad = 60.0
        view_min_x = bounds.min_x - pad
        view_min_y = bounds.min_y - pad
        view_w = bounds.width + pad * 2
        view_h = bounds.height + pad * 2

        parts: list[str] = []
        parts.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_min_x:.2f} {view_min_y:.2f} {view_w:.2f} {view_h:.2f}" role="img" aria-label="CAD preview">'
        )
        parts.append('<rect x="-100000" y="-100000" width="200000" height="200000" fill="#111317"/>')
        parts.extend(self._grid(bounds, pad))

        for poly in cad.polylines:
            color = self._layer_color(poly.layer)
            points = " ".join(f"{v.x:.2f},{v.y:.2f}" for v in poly.vertices)
            fill = self._alpha(color, 0.08)
            parts.append(
                f'<polygon points="{points}" stroke="{color}" stroke-width="2.2" fill="{fill}" vector-effect="non-scaling-stroke"/>'
            )
            if poly.label:
                cx, cy = self._centroid(poly.vertices)
                parts.append(
                    f'<text x="{cx:.2f}" y="{cy:.2f}" fill="#d7f6e2" font-size="14" text-anchor="middle" dominant-baseline="middle">{escape(poly.label)}</text>'
                )

        for line in cad.lines:
            color = self._layer_color(line.layer)
            parts.append(
                f'<line x1="{line.start.x:.2f}" y1="{line.start.y:.2f}" x2="{line.end.x:.2f}" y2="{line.end.y:.2f}" '
                f'stroke="{color}" stroke-width="5" stroke-linecap="round" vector-effect="non-scaling-stroke"/>'
            )

        parts.extend(self._legend(cad, view_min_x, view_min_y))
        parts.append("</svg>")
        return "\n".join(parts)

    def to_html(self, cad: CadRepresentationV1) -> str:
        svg = self.to_svg(cad)
        return "\n".join(
            [
                "<!doctype html>",
                "<html lang=\"en\">",
                "<head>",
                "<meta charset=\"utf-8\"/>",
                "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"/>",
                "<title>Layout CAD Preview</title>",
                "<style>",
                "html, body { margin: 0; height: 100%; background: #0b0d11; color: #e6edf3; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }",
                ".frame { height: 100%; display: grid; grid-template-rows: auto 1fr; }",
                ".bar { padding: 10px 14px; border-bottom: 1px solid #242936; font-size: 12px; letter-spacing: 0.02em; }",
                ".canvas { overflow: auto; padding: 8px; }",
                "svg { width: 100%; height: calc(100vh - 52px); border: 1px solid #242936; border-radius: 6px; }",
                "</style>",
                "</head>",
                "<body>",
                "<div class=\"frame\">",
                "<div class=\"bar\">Layout CAD Preview | Scroll to pan | Browser zoom for detail</div>",
                f"<div class=\"canvas\">{svg}</div>",
                "</div>",
                "</body>",
                "</html>",
            ]
        )

    def write_html(self, cad: CadRepresentationV1, path: str) -> None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_html(cad), encoding="utf-8")

    def write_svg(self, cad: CadRepresentationV1, path: str) -> None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.to_svg(cad), encoding="utf-8")

    def _compute_bounds(self, cad: CadRepresentationV1) -> Bounds:
        points: list[Point2D] = []

        for line in cad.lines:
            points.append(line.start)
            points.append(line.end)
        for poly in cad.polylines:
            points.extend(poly.vertices)

        if not points:
            return Bounds(min_x=0.0, min_y=0.0, max_x=1000.0, max_y=700.0)

        min_x = min(p.x for p in points)
        min_y = min(p.y for p in points)
        max_x = max(p.x for p in points)
        max_y = max(p.y for p in points)
        return Bounds(min_x=min_x, min_y=min_y, max_x=max_x, max_y=max_y)

    def _grid(self, bounds: Bounds, pad: float) -> list[str]:
        lines: list[str] = []
        grid = max(50.0, round(max(bounds.width, bounds.height) / 18.0, -1))

        start_x = int((bounds.min_x - pad) // grid) * int(grid)
        end_x = int((bounds.max_x + pad) // grid + 1) * int(grid)
        start_y = int((bounds.min_y - pad) // grid) * int(grid)
        end_y = int((bounds.max_y + pad) // grid + 1) * int(grid)

        for x in range(start_x, end_x + 1, int(grid)):
            lines.append(
                f'<line x1="{x}" y1="{bounds.min_y - pad:.2f}" x2="{x}" y2="{bounds.max_y + pad:.2f}" stroke="#1b202b" stroke-width="1"/>'
            )
        for y in range(start_y, end_y + 1, int(grid)):
            lines.append(
                f'<line x1="{bounds.min_x - pad:.2f}" y1="{y}" x2="{bounds.max_x + pad:.2f}" y2="{y}" stroke="#1b202b" stroke-width="1"/>'
            )
        return lines

    def _legend(self, cad: CadRepresentationV1, x: float, y: float) -> list[str]:
        parts = [f'<g transform="translate({x + 14:.2f},{y + 18:.2f})">']
        parts.append('<rect x="0" y="0" width="255" height="108" rx="6" fill="#0f131a" stroke="#2a3240"/>')
        parts.append('<text x="10" y="18" fill="#cfd9e5" font-size="12">Layers</text>')

        row_y = 36
        for layer in cad.layers[:4]:
            color = self._layer_color(layer.name)
            parts.append(f'<line x1="10" y1="{row_y}" x2="26" y2="{row_y}" stroke="{color}" stroke-width="3"/>')
            parts.append(
                f'<text x="32" y="{row_y + 4}" fill="#9fb0c3" font-size="11">{escape(layer.name)}</text>'
            )
            row_y += 18

        parts.append("</g>")
        return parts

    def _layer_color(self, layer: str) -> str:
        return self._LAYER_COLORS.get(layer, "#9fb0c3")

    def _alpha(self, hex_color: str, alpha: float) -> str:
        alpha_byte = max(0, min(255, int(alpha * 255)))
        return f"{hex_color}{alpha_byte:02x}"

    def _centroid(self, points: list[Point2D]) -> tuple[float, float]:
        if not points:
            return 0.0, 0.0
        return sum(p.x for p in points) / len(points), sum(p.y for p in points) / len(points)

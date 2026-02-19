import os
import tempfile
import unittest

from layout_agent.models import CadLayer, CadLineEntity, CadPolylineEntity, CadRepresentationV1, Point2D
from layout_agent.preview import CadPreviewRenderer


class CadPreviewRendererTests(unittest.TestCase):
    def test_renderer_outputs_svg_and_html(self) -> None:
        cad = CadRepresentationV1(
            layers=[CadLayer(name="A-WALL", color_index=7), CadLayer(name="A-ROOM", color_index=3)],
            lines=[
                CadLineEntity(
                    id="line-1",
                    layer="A-WALL",
                    start=Point2D(0.0, 0.0),
                    end=Point2D(120.0, 0.0),
                    source_id="wall-1",
                    entity_type="wall",
                )
            ],
            polylines=[
                CadPolylineEntity(
                    id="poly-1",
                    layer="A-ROOM",
                    closed=True,
                    vertices=[Point2D(0.0, 0.0), Point2D(120.0, 0.0), Point2D(120.0, 80.0), Point2D(0.0, 80.0)],
                    source_id="room-1",
                    entity_type="room",
                    label="Test Room",
                )
            ],
        )

        renderer = CadPreviewRenderer()
        svg = renderer.to_svg(cad)
        html = renderer.to_html(cad)

        self.assertIn("<svg", svg)
        self.assertIn("Test Room", svg)
        self.assertIn("Layout CAD Preview", html)

        with tempfile.TemporaryDirectory() as tmp_dir:
            svg_path = os.path.join(tmp_dir, "preview.svg")
            html_path = os.path.join(tmp_dir, "preview.html")
            renderer.write_svg(cad, svg_path)
            renderer.write_html(cad, html_path)

            self.assertTrue(os.path.exists(svg_path))
            self.assertTrue(os.path.exists(html_path))


if __name__ == "__main__":
    unittest.main()

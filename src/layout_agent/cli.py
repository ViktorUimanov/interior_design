from __future__ import annotations

import argparse
import os
from pathlib import Path

from .models import PipelineInput, ProviderKind
from .pipeline import LayoutPipeline
from .preview import CadPreviewRenderer
from .utils import to_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Layout Agent pipeline runner")
    parser.add_argument("--image", required=True, help="Path to layout/floorplan image")
    parser.add_argument("--prompt", default="", help="User design constraints and preferences")
    parser.add_argument("--provider", choices=["codex", "claude"], default="codex")
    parser.add_argument("--min-confidence", type=float, default=0.75)
    parser.add_argument("--reference-m", type=float, default=None)
    parser.add_argument("--reference-px", type=float, default=None)
    parser.add_argument("--max-agent-rounds", type=int, default=2, help="Max agent self-repair rounds before stopping")
    parser.add_argument("--agent-log", default=None, help="Path for raw/parsed agent response logs")
    parser.add_argument("--output", default=None, help="Optional path to save pipeline JSON output")
    parser.add_argument("--preview-svg", default=None, help="Optional path to save SVG preview from CAD representation")
    parser.add_argument("--preview-html", default=None, help="Optional path to save HTML preview from CAD representation")
    return parser.parse_args()


def load_env_file(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> None:
    load_env_file()
    args = parse_args()

    request = PipelineInput(
        image_path=args.image,
        user_prompt=args.prompt,
        preferred_provider=ProviderKind(args.provider),
        minimum_confidence=args.min_confidence,
        reference_measurement_m=args.reference_m,
        reference_length_px=args.reference_px,
        agent_log_path=args.agent_log,
        max_agent_rounds=args.max_agent_rounds,
    )

    pipeline = LayoutPipeline()
    result = pipeline.run(request)
    payload = to_json(result)
    preview_renderer = CadPreviewRenderer()

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")

    if result.cad_representation is not None and args.preview_svg:
        preview_renderer.write_svg(result.cad_representation, args.preview_svg)

    if result.cad_representation is not None and args.preview_html:
        preview_renderer.write_html(result.cad_representation, args.preview_html)

    print(payload)


if __name__ == "__main__":
    main()

# Layout Agent Foundation

This repository contains the first implementation of the layout pipeline:

`layout image -> multimodal agent -> geometry tools -> validation -> versioned canonical output -> human correction loop`

## What this version includes

- Canonical 2D representation for downstream furnishing/rendering systems
- Editable plan snapshot suitable for UI/CAD-like editors
- Tool-based geometry construction (`add_wall`, `add_room`, `set_scale`, etc.)
- Provider router with:
- OpenAI Codex provider as default
  - Claude provider as optional target
- Validation and confidence gating
- Human correction requests when confidence is low or scale is missing
- Agent self-repair loop when execution/validation issues are detected

## Quick start

```bash
python -m layout_agent.cli --image ./sample_floorplan.png --prompt "Scandinavian style, keep circulation clear"
```

Use Claude routing:

```bash
python -m layout_agent.cli --image ./sample_floorplan.png --provider claude
```

Supply scale reference so the pipeline can finalize without scale warnings:

```bash
python -m layout_agent.cli \
  --image ./sample_floorplan.png \
  --max-agent-rounds 3 \
  --reference-m 4.2 \
  --reference-px 380
```

Model selection:

- Default OpenAI model is `gpt-5`
- Override with `OPENAI_LAYOUT_MODEL` (preferred) or `OPENAI_CODEX_MODEL`

Generate visual preview files from CAD representation:

```bash
python -m layout_agent.cli \
  --image ./sample_floorplan.png \
  --provider claude \
  --preview-svg ./logs/layout_preview.svg \
  --preview-html ./logs/layout_preview.html \
  --output ./logs/pipeline_output.json
```

## Output contract

The CLI prints JSON with:

- `status`: `ready`, `needs_user_input`, or `failed`
- `layout`: canonical versioned layout object
- `cad_representation`: CAD-style layers/linework/polylines for production-like editors
- `editable_snapshot`: entities for UI editing
- `validation`: issues and penalty
- `correction_requests`: questions for the user when blocking uncertainties exist
- `provider_used`: `codex` or `claude`

## Agent Action Format

Codex is instructed to return strict pipeline-ready JSON:

```json
{
  "confidence": 0.0,
  "warnings": [],
  "actions": [
    {
      "name": "add_wall",
      "arguments": {
        "start": {"x": 0, "y": 0},
        "end": {"x": 100, "y": 0}
      }
    }
  ]
}
```

## Current scope and next work

This is the foundation layer. It intentionally includes uncertainty markers and user correction gates instead of overconfident guessing. Next milestones:

- Replace mocked provider reasoning with real multimodal API calls
- Add richer geometry extraction from image segmentation/CV outputs
- Add DXF/DWG export bridge
- Add version diffing and plan edit history persistence
# interior_design

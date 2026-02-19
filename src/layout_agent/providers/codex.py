from __future__ import annotations

import base64
import json
import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

from ..models import AgentAction, AgentReasoningResult, ProviderContext, ProviderKind
from .base import MultimodalLayoutProvider


class CodexLayoutProvider(MultimodalLayoutProvider):
    """Default layout agent provider using Codex, with self-repair and fallback."""

    kind = ProviderKind.CODEX

    _ACTION_FORMAT = (
        '{\"confidence\":0.0,\"warnings\":[],\"actions\":['
        '{"name":"add_wall","arguments":{"start":{"x":0,"y":0},"end":{"x":100,"y":0}}},'
        '{"name":"add_room","arguments":{"name":"Main Room","vertices":[{"x":0,"y":0},{"x":100,"y":0},{"x":100,"y":80},{"x":0,"y":80}]}}'
        "]}"
    )
    _FORMAT_SCHEMA = {
        "type": "object",
        "$defs": {
            "point": {
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                },
                "required": ["x", "y"],
                "additionalProperties": False,
            },
            "set_scale_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "set_scale"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "scale_m_per_px": {"type": "number"},
                        },
                        "required": ["scale_m_per_px"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
            "add_wall_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "add_wall"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "start": {"$ref": "#/$defs/point"},
                            "end": {"$ref": "#/$defs/point"},
                            "thickness_m": {"type": "number"},
                        },
                        "required": ["start", "end", "thickness_m"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
            "add_room_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "add_room"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "vertices": {
                                "type": "array",
                                "items": {"$ref": "#/$defs/point"},
                            },
                        },
                        "required": ["name", "vertices"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
            "add_opening_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "add_opening"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "wall_id": {"type": "string"},
                            "kind": {"type": "string"},
                            "width_m": {"type": "number"},
                            "offset_m": {"type": "number"},
                        },
                        "required": ["wall_id", "kind", "width_m", "offset_m"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
            "add_annotation_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "add_annotation"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "level": {"type": "string"},
                        },
                        "required": ["text", "level"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
            "mark_uncertainty_action": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "const": "mark_uncertainty"},
                    "arguments": {
                        "type": "object",
                        "properties": {
                            "reason": {"type": "string"},
                        },
                        "required": ["reason"],
                        "additionalProperties": False,
                    },
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            },
        },
        "properties": {
            "confidence": {"type": "number"},
            "warnings": {"type": "array", "items": {"type": "string"}},
            "actions": {
                "type": "array",
                "items": {
                    "oneOf": [
                        {"$ref": "#/$defs/set_scale_action"},
                        {"$ref": "#/$defs/add_wall_action"},
                        {"$ref": "#/$defs/add_room_action"},
                        {"$ref": "#/$defs/add_opening_action"},
                        {"$ref": "#/$defs/add_annotation_action"},
                        {"$ref": "#/$defs/mark_uncertainty_action"},
                    ]
                },
            },
        },
        "required": ["confidence", "warnings", "actions"],
        "additionalProperties": False,
    }

    _SYSTEM_PROMPT = (
        "You are a layout extraction agent for interior design ideation. "
        "Return JSON only with EXACT top-level keys: confidence, warnings, actions. "
        "Allowed action names: set_scale, add_wall, add_room, add_opening, add_annotation, mark_uncertainty. "
        "CAD-style output order is required: first add outer shell walls (>=4), then major interior walls, then rooms, then openings. "
        "Do not collapse rich layouts to one simple square room if interior partitions are visible. "
        "For add_room use {name, vertices:[{x,y},...]}. "
        "For add_wall use {start:{x,y}, end:{x,y}}. "
        "For add_opening use {wall_id, kind, width_m, offset_m}. "
        "If a field is unknown, use add_annotation or mark_uncertainty instead of guessing. "
        "Do not include any prose or markdown. "
        f"Required JSON shape example: { _ACTION_FORMAT }"
    )

    def plan_actions(self, context: ProviderContext) -> AgentReasoningResult:
        api_key = os.getenv("OPENAI_API_KEY") or os.getenv("open_ai_key")
        if not api_key:
            result = self._heuristic_plan(context)
            result.warnings.append("OpenAI API key not found in OPENAI_API_KEY or open_ai_key; using heuristic fallback.")
            self._write_agent_log(
                context.agent_log_path,
                {
                    "provider": self.kind.value,
                    "mode": "heuristic_no_key",
                    "image_path": context.image_path,
                    "warnings": result.warnings,
                    "actions": [self._action_to_dict(a) for a in result.actions],
                    "confidence": result.confidence,
                },
            )
            return result

        feedback_notes = list(context.feedback_notes)
        payload: dict[str, Any] | None = None
        raw_text = ""
        last_error: Exception | None = None

        for api_attempt in range(1, 4):
            try:
                payload = self._call_openai(
                    context=context,
                    api_key=api_key,
                    feedback_notes=feedback_notes,
                    api_attempt=api_attempt,
                )
                raw_text = self._extract_output_text(payload)
                parsed = self._parse_agent_json(raw_text)
                result = self._result_from_parsed(parsed, context)

                self._write_agent_log(
                    context.agent_log_path,
                    {
                        "provider": self.kind.value,
                        "mode": "openai_api",
                        "image_path": context.image_path,
                        "attempt_index": context.attempt_index,
                        "api_attempt": api_attempt,
                        "feedback_notes": feedback_notes,
                        "raw_output_text": raw_text,
                        "parsed": parsed,
                        "warnings": result.warnings,
                        "actions": [self._action_to_dict(a) for a in result.actions],
                        "confidence": result.confidence,
                    },
                )
                return result

            except Exception as exc:
                last_error = exc
                feedback_notes.append(
                    f"Previous response was invalid ({exc}). Return compact strict JSON only with valid action arguments."
                )

        result = self._heuristic_plan(context)
        if last_error is not None:
            result.warnings.append(f"Codex API call failed; using heuristic fallback: {last_error}")

        self._write_agent_log(
            context.agent_log_path,
            {
                "provider": self.kind.value,
                "mode": "heuristic_after_error",
                "image_path": context.image_path,
                "attempt_index": context.attempt_index,
                "feedback_notes": feedback_notes,
                "error": str(last_error) if last_error else "unknown",
                "raw_output_text": raw_text,
                "raw_payload": payload,
                "warnings": result.warnings,
                "actions": [self._action_to_dict(a) for a in result.actions],
                "confidence": result.confidence,
            },
        )
        return result

    def _call_openai(
        self,
        *,
        context: ProviderContext,
        api_key: str,
        feedback_notes: list[str],
        api_attempt: int,
    ) -> dict[str, Any]:
        image_data_url = self._build_image_data_url(context.image_path)
        model_name = (
            os.getenv("OPENAI_LAYOUT_MODEL")
            or os.getenv("OPENAI_CODEX_MODEL")
            or "gpt-5"
        )

        user_lines = [
            "Extract a practical 2D floorplan draft from this image.",
            f"User preferences: {context.user_prompt or 'none provided'}.",
            f"Reference measurement meters: {context.reference_measurement_m}.",
            f"Reference measurement pixels: {context.reference_length_px}.",
            "Return actions directly executable by the layout pipeline parser.",
            "Include visible interior partitions and major room boundaries.",
            f"Action format contract: {self._ACTION_FORMAT}",
            "If scale is unknown, include mark_uncertainty and continue with pixel geometry.",
        ]

        if feedback_notes:
            user_lines.append("Fix these issues from prior attempt:")
            for note in feedback_notes:
                user_lines.append(f"- {note}")

        user_lines.append(f"This is API attempt {api_attempt}. Return strict JSON only.")
        user_text = "\n".join(user_lines)

        base_payload = {
            "model": model_name,
            "input": [
                {
                    "role": "system",
                    "content": [{"type": "input_text", "text": self._SYSTEM_PROMPT}],
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": user_text},
                        {"type": "input_image", "image_url": image_data_url},
                    ],
                },
            ],
            "reasoning": {"effort": "low"},
            "text": {"verbosity": "medium"},
            "max_output_tokens": 2200,
        }

        first_response = self._post_openai(base_payload, api_key=api_key)
        if self._has_output_text(first_response):
            return first_response

        response = first_response
        for continuation_idx in range(1, 3):
            if response.get("status") != "incomplete":
                break
            if response.get("incomplete_details", {}).get("reason") != "max_output_tokens":
                break
            previous_id = response.get("id")
            if not previous_id:
                break

            continuation_payload = {
                "model": model_name,
                "previous_response_id": previous_id,
                "input": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_text",
                                "text": (
                                    "Return the final JSON action bundle now. "
                                    "No prose, no markdown, no commentary."
                                ),
                            }
                        ],
                    }
                ],
                "reasoning": {"effort": "low"},
                "text": {"verbosity": "medium"},
                "max_output_tokens": 1800,
            }
            response = self._post_openai(continuation_payload, api_key=api_key)
            if self._has_output_text(response):
                return response

        return response

    def _post_openai(self, payload: dict[str, Any], *, api_key: str) -> dict[str, Any]:
        req = request.Request(
            url="https://api.openai.com/v1/responses",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=120) as resp:
                body = resp.read().decode("utf-8")
        except error.HTTPError as http_err:
            body = http_err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenAI HTTP {http_err.code}: {body}") from http_err
        return json.loads(body)

    def _has_output_text(self, payload: dict[str, Any]) -> bool:
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return True

        output_items = payload.get("output", [])
        if not isinstance(output_items, list):
            return False
        for item in output_items:
            if not isinstance(item, dict):
                continue
            content = item.get("content", [])
            if not isinstance(content, list):
                continue
            for chunk in content:
                if not isinstance(chunk, dict):
                    continue
                text = chunk.get("text")
                if isinstance(text, str) and text.strip():
                    return True
        return False

    def _build_image_data_url(self, image_path: str) -> str:
        path = Path(image_path)
        image_bytes = path.read_bytes()
        encoded = base64.b64encode(image_bytes).decode("ascii")
        mime, _ = mimetypes.guess_type(path.name)
        mime = mime or "image/png"
        return f"data:{mime};base64,{encoded}"

    def _extract_output_text(self, payload: dict[str, Any]) -> str:
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text.strip()

        chunks: list[str] = []
        output_items = payload.get("output", [])
        if isinstance(output_items, list):
            for item in output_items:
                if not isinstance(item, dict):
                    continue
                contents = item.get("content", [])
                if not isinstance(contents, list):
                    continue
                for content in contents:
                    if not isinstance(content, dict):
                        continue
                    text = content.get("text")
                    if isinstance(text, str) and text.strip():
                        chunks.append(text.strip())

        joined = "\n".join(chunks).strip()
        if not joined:
            raise ValueError("OpenAI response did not include textual output.")
        return joined

    def _parse_agent_json(self, text: str) -> dict[str, Any]:
        candidate = self._strip_code_fences(text).strip()

        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

        start = candidate.find("{")
        if start == -1:
            raise ValueError("Failed to parse JSON from Codex output: no JSON object found.")

        cropped = candidate[start:]
        end = cropped.rfind("}")
        if end != -1:
            try:
                return json.loads(cropped[: end + 1])
            except json.JSONDecodeError:
                pass

        repaired = self._repair_truncated_json(cropped)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass

        salvaged = self._salvage_truncated_json(cropped)
        return json.loads(salvaged)

    def _strip_code_fences(self, text: str) -> str:
        candidate = text.strip()
        if candidate.startswith("```"):
            candidate = candidate.strip("`").strip()
            if candidate.startswith("json"):
                candidate = candidate[4:].strip()
        return candidate

    def _repair_truncated_json(self, text: str) -> str:
        out: list[str] = []
        stack: list[str] = []
        in_string = False
        escape = False

        for ch in text:
            out.append(ch)
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
            elif ch == "{":
                stack.append("}")
            elif ch == "[":
                stack.append("]")
            elif ch in ("}", "]"):
                if stack and stack[-1] == ch:
                    stack.pop()

        repaired = "".join(out).rstrip()

        while repaired.endswith(","):
            repaired = repaired[:-1].rstrip()

        if in_string:
            repaired += '"'

        for closer in reversed(stack):
            repaired = repaired.rstrip()
            while repaired.endswith(","):
                repaired = repaired[:-1].rstrip()
            repaired += closer

        return repaired

    def _salvage_truncated_json(self, text: str) -> str:
        candidate = text
        for _ in range(120):
            try:
                repaired = self._repair_truncated_json(candidate)
                json.loads(repaired)
                return repaired
            except json.JSONDecodeError:
                pass

            cut_candidates = [candidate.rfind(","), candidate.rfind("{"), candidate.rfind("[")]
            cut = max(cut_candidates)
            if cut <= 0:
                break
            candidate = candidate[:cut].rstrip()

        raise ValueError("Failed to salvage truncated JSON from model output.")

    def _result_from_parsed(self, parsed: dict[str, Any], context: ProviderContext) -> AgentReasoningResult:
        confidence_raw = parsed.get("confidence", 0.65)
        try:
            confidence = float(confidence_raw)
        except (TypeError, ValueError):
            confidence = 0.65
        confidence = max(0.0, min(1.0, confidence))

        warnings_raw = parsed.get("warnings", [])
        warnings: list[str] = []
        if isinstance(warnings_raw, list):
            warnings = [str(item) for item in warnings_raw]

        actions_raw = parsed.get("actions", [])
        actions: list[AgentAction] = []
        if isinstance(actions_raw, list):
            for raw in actions_raw:
                normalized = self._normalize_action(raw)
                if normalized is not None:
                    actions.append(normalized)

        if not actions:
            raise ValueError("Codex returned no valid actions.")

        has_walls = any(action.name == "add_wall" for action in actions)
        if not has_walls:
            derived_walls = self._derive_walls_from_room_actions(actions)
            if derived_walls:
                actions = derived_walls + actions
                warnings.append("Provider omitted wall segments; derived shell walls from first room polygon.")

        if (
            context.reference_measurement_m is not None
            and context.reference_length_px is not None
            and context.reference_length_px > 0
            and not any(action.name == "set_scale" for action in actions)
        ):
            scale = context.reference_measurement_m / context.reference_length_px
            actions.insert(0, AgentAction(name="set_scale", arguments={"scale_m_per_px": scale}))
            warnings.append("Codex omitted set_scale; injected from supplied reference measurement.")

        return AgentReasoningResult(actions=actions, confidence=confidence, warnings=warnings)

    def _derive_walls_from_room_actions(self, actions: list[AgentAction]) -> list[AgentAction]:
        for action in actions:
            if action.name != "add_room":
                continue

            vertices = action.arguments.get("vertices")
            if not isinstance(vertices, list) or len(vertices) < 4:
                continue

            points = [self._normalize_point(v) for v in vertices]
            if any(point is None for point in points):
                continue

            cast_points = [point for point in points if point is not None]
            derived: list[AgentAction] = []
            for idx in range(len(cast_points)):
                start = cast_points[idx]
                end = cast_points[(idx + 1) % len(cast_points)]
                derived.append(
                    AgentAction(
                        name="add_wall",
                        arguments={
                            "start": start,
                            "end": end,
                            "thickness_m": 0.12,
                        },
                    )
                )
            return derived[:8]

        return []

    def _normalize_action(self, raw: Any) -> AgentAction | None:
        if not isinstance(raw, dict):
            return None

        name = raw.get("name")
        arguments = raw.get("arguments", {})
        if not isinstance(name, str):
            return None
        if not isinstance(arguments, dict):
            arguments = {}

        if name == "set_scale":
            scale_value = arguments.get("scale_m_per_px")
            if scale_value is None:
                scale_value = arguments.get("meters_per_pixel")
            try:
                scale = float(scale_value)
            except (TypeError, ValueError):
                return None
            return AgentAction(name="set_scale", arguments={"scale_m_per_px": scale})

        if name == "add_wall":
            start = self._normalize_point(arguments.get("start"))
            end = self._normalize_point(arguments.get("end"))
            if start is None and isinstance(arguments.get("points"), list):
                points = arguments["points"]
                if len(points) >= 2:
                    start = self._normalize_point(points[0])
                    end = self._normalize_point(points[1])
            if start is None or end is None:
                return None
            thickness = arguments.get("thickness_m", 0.12)
            try:
                thickness_m = float(thickness)
            except (TypeError, ValueError):
                thickness_m = 0.12
            return AgentAction(
                name="add_wall",
                arguments={"start": start, "end": end, "thickness_m": thickness_m},
            )

        if name == "add_room":
            room_name = arguments.get("name") or arguments.get("label") or "Room"
            vertices = arguments.get("vertices")
            if vertices is None:
                vertices = arguments.get("polygon")
            parsed_vertices = self._normalize_vertices(vertices)
            if parsed_vertices is None or len(parsed_vertices) < 3:
                return None
            return AgentAction(name="add_room", arguments={"name": str(room_name), "vertices": parsed_vertices})

        if name == "add_opening":
            wall_id = arguments.get("wall_id")
            width_raw = arguments.get("width_m", arguments.get("width"))
            offset_raw = arguments.get("offset_m", 0.0)
            kind = str(arguments.get("kind", arguments.get("type", "door")))
            if wall_id is None:
                # If wall mapping is unknown, keep information as annotation instead of invalid geometry action.
                endpoints = arguments.get("endpoints")
                return AgentAction(
                    name="add_annotation",
                    arguments={
                        "text": f"Opening detected but wall mapping unknown: {endpoints}",
                        "level": "warning",
                    },
                )
            try:
                width_m = float(width_raw)
            except (TypeError, ValueError):
                return None
            try:
                offset_m = float(offset_raw)
            except (TypeError, ValueError):
                offset_m = 0.0
            return AgentAction(
                name="add_opening",
                arguments={
                    "wall_id": str(wall_id),
                    "kind": kind,
                    "width_m": width_m,
                    "offset_m": offset_m,
                },
            )

        if name == "mark_uncertainty":
            reason = (
                arguments.get("reason")
                or arguments.get("text")
                or arguments.get("detail")
                or arguments.get("issue")
                or "Unspecified layout uncertainty."
            )
            return AgentAction(name="mark_uncertainty", arguments={"reason": str(reason), "target_id": None})

        if name == "add_annotation":
            text = arguments.get("text") or "Annotation"
            level = str(arguments.get("level", "info"))
            return AgentAction(name="add_annotation", arguments={"text": str(text), "level": level})

        return AgentAction(
            name="add_annotation",
            arguments={"text": f"Unsupported provider action: {name}", "level": "warning"},
        )

    def _normalize_point(self, value: Any) -> dict[str, float] | None:
        if isinstance(value, dict):
            if "x" in value and "y" in value:
                try:
                    return {"x": float(value["x"]), "y": float(value["y"])}
                except (TypeError, ValueError):
                    return None

        if isinstance(value, list) and len(value) == 2:
            try:
                return {"x": float(value[0]), "y": float(value[1])}
            except (TypeError, ValueError):
                return None

        return None

    def _normalize_vertices(self, value: Any) -> list[dict[str, float]] | None:
        if not isinstance(value, list):
            return None

        normalized: list[dict[str, float]] = []
        for item in value:
            point = self._normalize_point(item)
            if point is None:
                return None
            normalized.append(point)
        return normalized

    def _heuristic_plan(self, context: ProviderContext) -> AgentReasoningResult:
        actions: list[AgentAction] = []
        warnings: list[str] = []
        confidence = 0.86

        if (
            context.reference_measurement_m is not None
            and context.reference_length_px is not None
            and context.reference_length_px > 0
        ):
            scale = context.reference_measurement_m / context.reference_length_px
            actions.append(AgentAction(name="set_scale", arguments={"scale_m_per_px": scale}))
        else:
            confidence -= 0.16
            warnings.append("Scale unknown. Reference measurement required for finalization.")
            actions.append(
                AgentAction(
                    name="mark_uncertainty",
                    arguments={
                        "reason": "Scale was not inferable from source image.",
                        "target_id": None,
                    },
                )
            )

        actions.extend(
            [
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 0, "y": 0}, "end": {"x": 1000, "y": 0}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 1000, "y": 0}, "end": {"x": 1000, "y": 700}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 1000, "y": 700}, "end": {"x": 0, "y": 700}},
                ),
                AgentAction(
                    name="add_wall",
                    arguments={"start": {"x": 0, "y": 700}, "end": {"x": 0, "y": 0}},
                ),
                AgentAction(
                    name="add_room",
                    arguments={
                        "name": "Main Room",
                        "vertices": [
                            {"x": 0, "y": 0},
                            {"x": 1000, "y": 0},
                            {"x": 1000, "y": 700},
                            {"x": 0, "y": 700},
                        ],
                    },
                ),
                AgentAction(
                    name="add_opening",
                    arguments={"wall_id": "wall-2", "kind": "door", "width_m": 0.9, "offset_m": 1.4},
                ),
            ]
        )

        if context.user_prompt:
            actions.append(
                AgentAction(
                    name="add_annotation",
                    arguments={
                        "text": f"User preferences captured: {context.user_prompt}",
                        "level": "info",
                    },
                )
            )

        return AgentReasoningResult(actions=actions, confidence=max(0.0, confidence), warnings=warnings)

    def _write_agent_log(self, log_path: str | None, entry: dict[str, Any]) -> None:
        if not log_path:
            return

        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        stamped = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            **entry,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(stamped, ensure_ascii=True) + "\n")

    def _action_to_dict(self, action: AgentAction) -> dict[str, Any]:
        return {"name": action.name, "arguments": action.arguments}

"""Schema v2: conversations, calls and executed environment steps are distinct."""
import base64
import copy
import hashlib
import io
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

FORMAT_VERSION = 2


def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat()


def plain(value):
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if hasattr(value, "tolist"):
        return plain(value.tolist())
    if hasattr(value, "item"):
        return value.item()
    return value


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2,
                                    allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def jpeg_bytes(rgb):
    output = io.BytesIO()
    image = rgb if isinstance(rgb, Image.Image) else Image.fromarray(rgb)
    image.convert("RGB").save(output, format="JPEG", quality=85)
    return output.getvalue()


class EpisodeRecorder:
    def __init__(self, folder, context):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.context = dict(context, format_version=FORMAT_VERSION,
                            execution_status="running", started_at=now())
        self.conversations = []
        self.calls = {}
        self.next_call = 0
        self.steps = {}
        write_json(self.folder / "episode.json", self.context)
        write_json(self.folder / "conversations.json", self.conversations)

    def step_folder(self, step):
        path = self.folder / "steps" / f"step_{step:03d}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def observe(self, step, rgb, state):
        path = self.step_folder(step)
        (path / "observation.jpg").write_bytes(jpeg_bytes(rgb))
        self.steps[step] = dict(step=step, observation="observation.jpg",
                                observation_timing="before_action", before=plain(state),
                                execution_status="observed", calls=[])
        write_json(path / "step.json", self.steps[step])

    def begin_call(self, step, payload, history, conversation_id=None, image_labels=None):
        if step not in self.steps:
            raise ValueError("Record the observation before starting a call")
        call_id = f"call_{self.next_call:04d}"
        self.next_call += 1
        if conversation_id is None:
            conversation_id = f"conversation_{len(self.conversations):04d}"
        conversation = next((c for c in self.conversations if c["id"] == conversation_id), None)
        if conversation is None:
            conversation = {"id": conversation_id, "calls": []}
            self.conversations.append(conversation)
        folder = self.step_folder(step) / "calls" / call_id
        folder.mkdir(parents=True, exist_ok=True)
        request = copy.deepcopy(payload)
        images, text, image_index = [], [], 0
        for message in request["messages"]:
            text.append("[" + message["role"] + "]")
            content = message.get("content", "")
            if content is None:
                continue
            if isinstance(content, str):
                text.append(content)
                continue
            for block in content:
                if block.get("type") == "text":
                    text.append(block["text"])
                elif block.get("type") == "image_url":
                    url = block["image_url"]["url"]
                    match = re.fullmatch(r"data:(image/(?:jpeg|png|webp|gif));base64,(.*)", url, re.S)
                    if not match:
                        raise ValueError("Evidence recording requires inline image bytes")
                    data = base64.b64decode(match[2], validate=True)
                    extension = {"image/jpeg": "jpg", "image/png": "png",
                                 "image/webp": "webp", "image/gif": "gif"}[match[1]]
                    relative = f"inputs/image_{image_index:03d}.{extension}"
                    target = folder / relative
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(data)
                    label = (image_labels or [])[image_index] if image_index < len(image_labels or []) else {}
                    images.append(dict(index=image_index, file=relative, mime_type=match[1],
                                       sha256=hashlib.sha256(data).hexdigest(), **label))
                    block["image_url"].pop("url")
                    block["image_url"]["file"] = relative
                    text.append(f"[Image {image_index + 1}: {relative}]")
                    image_index += 1
        write_json(folder / "request.json", request)
        (folder / "prompt.txt").write_text("\n\n".join(text) + "\n", encoding="utf-8")
        call = dict(id=call_id, conversation_id=conversation_id, step=step,
                    path=str(folder.relative_to(self.folder)), started_at=now(), status="running",
                    input_history=plain(history), images=images, http_attempts=[])
        self.calls[call_id] = call
        conversation["calls"].append({"id": call_id, "path": call["path"]})
        self.steps[step]["calls"].append(call_id)
        write_json(self.folder / "conversations.json", self.conversations)
        write_json(self.step_folder(step) / "step.json", self.steps[step])
        self._write_call(call)
        return call_id

    def _write_call(self, call):
        write_json(self.folder / call["path"] / "call.json", call)

    def http_attempt(self, call_id, number, started_at, status_code=None, response=None,
                     error=None, response_text=None, duration_s=None):
        call = self.calls[call_id]
        item = dict(attempt=number, started_at=started_at, finished_at=now(),
                    status_code=status_code, duration_s=duration_s, error=error)
        folder = self.folder / call["path"] / "http_attempts"
        filename = f"attempt_{number:02d}.json"
        if error is None and response is not None:
            # Persist the successful response first, then reference it instead of duplicating it.
            write_json(self.folder / call["path"] / "response.json", response)
            write_json(folder / filename, dict(item, response_file="../response.json"))
        else:
            write_json(folder / filename, dict(item, response=response, response_text=response_text))
        call["http_attempts"].append(dict(item, file="http_attempts/" + filename))
        self._write_call(call)

    def finish_call(self, call_id, response, actions, reason, parse_method, status="completed", extra=None,
                    output_actions=None, executable_actions=None):
        call = self.calls[call_id]
        call.update(finished_at=now(), status=status, actions=actions, reason=reason,
                    parse_method=parse_method, extra=plain(extra or {}))
        call["output_actions"] = plain(output_actions if output_actions is not None else actions)
        call["executable_actions"] = executable_actions if executable_actions is not None else actions
        write_json(self.folder / call["path"] / "response.json", response)
        self._write_call(call)

    def executing(self, step, action, source, call_id=None, action_index=None):
        row = self.steps[step]
        row.update(action=action, action_source=source, call_id=call_id,
                   action_index_in_call=action_index, execution_status="executing")
        write_json(self.step_folder(step) / "step.json", row)

    def executed(self, step, after):
        row = self.steps[step]
        row.update(after=plain(after), execution_status="completed")
        write_json(self.step_folder(step) / "step.json", row)

    def finish(self, result, termination_reason, status="completed", terminal_rgb=None):
        value = dict(self.context, **result)
        value.update(execution_status=status, termination_reason=termination_reason, finished_at=now())
        if terminal_rgb is not None and self.steps:
            step = max(self.steps)
            (self.step_folder(step) / "after_observation.jpg").write_bytes(jpeg_bytes(terminal_rgb))
            self.steps[step]["after_observation"] = "after_observation.jpg"
            write_json(self.step_folder(step) / "step.json", self.steps[step])
        write_json(self.folder / "episode.json", value)

    def save_map(self, step, info):
        top = info.get("top_down_map")
        if not top or top.get("map") is None:
            return None
        data = top["map"]
        raw = Image.fromarray(data.astype("uint8"))
        output = io.BytesIO()
        raw.save(output, format="PNG")
        content = output.getvalue()
        relative = "map/" + hashlib.sha256(content).hexdigest() + ".png"
        path = self.folder / relative
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            path.write_bytes(content)
        fog = top.get("fog_of_war_mask")
        coordinate = plain(top.get("agent_map_coord"))
        while isinstance(coordinate, list) and len(coordinate) == 1 and isinstance(coordinate[0], list):
            coordinate = coordinate[0]
        angle = plain(top.get("agent_angle"))
        while isinstance(angle, list) and len(angle) == 1:
            angle = angle[0]
        result = {"background": relative, "agent_map_coord": coordinate,
                  "agent_angle": angle, "meters_per_px": plain(top.get("meters_per_px")),
                  "provenance": "runtime_evaluation_overlay"}
        if fog is not None:
            Image.fromarray(fog.astype("uint8")).save(self.step_folder(step) / "fog.png")
            result["fog"] = f"steps/step_{step:03d}/fog.png"
        return result

"""Copy of eval_spatial plus an ordered sub-instruction list.

Episode start: one text-only extract. Each later step: one image call that
extends the passed prefix, then one walk call. If the prefix covers every
span, the walk call is skipped and the policy returns STOP.
"""
from __future__ import annotations

import json
import re

from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy


class V1SubinstructionPolicy(BaseVLNPolicy):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reset_state()

    def _reset_state(self):
        self._instruction = ""
        self._items = []
        self._passed = 0
        self._observations = []
        self._parse_audit = None

    def build_turn(self, instruction, rgb, action_history, step_id, **ctx) -> ModelTurn:
        return self._build_walk_turn(instruction, rgb, action_history, step_id)

    def predict_turn(self, instruction, rgb, action_history, step_id, **ctx):
        if step_id == 0:
            self._reset_episode(instruction)
        if not self._items:
            turn = self.execute_turn(self._build_walk_turn(
                instruction, rgb, action_history, step_id,
            ))
            turn.extra = self._extra(None, self._passed, step_id, walked=True)
            return turn
        if self._passed >= len(self._items):
            return self._system_stop_turn(step_id, None, self._passed)
        before = self._passed
        progress, progress_images = self._run_progress(rgb, step_id)
        if self._passed >= len(self._items):
            return self._system_stop_turn(step_id, progress, before, progress_images)
        turn = self.execute_turn(self._build_walk_turn(
            instruction, rgb, action_history, step_id,
        ))
        turn.reason = self._tag(before) + (turn.reason or "")
        turn.extra = self._extra(progress, before, step_id, walked=True)
        return turn

    def _reset_episode(self, instruction: str):
        self._reset_state()
        self._instruction = instruction or ""
        items, audit = self._parse_instruction(self._instruction)
        self._parse_audit = audit
        self._items = items
        self._passed = 0
        print(f"[v1_subinstruction] parsed {len(items)} sub-instruction(s)", flush=True)
        for item in items:
            nouns = ", ".join(item["nouns"]) if item["nouns"] else "(none)"
            print(f"  [{item['id'] + 1}] {item['span']!r} nouns={nouns}", flush=True)

    def _build_walk_turn(self, instruction, rgb, action_history, step_id) -> ModelTurn:
        images = [ImageSlot("current", rgb, "current first-person view")]
        text = self._spatial_body(instruction, action_history, step_id)
        marker = "\nReturn format examples:"
        block = "\n" + self._list_block() + "\n"
        text = text.replace(marker, block + marker, 1)
        text += self.image_legend(images)
        return ModelTurn(text=text, images=images, step_id=step_id)

    def _spatial_body(self, instruction, action_history, step_id) -> str:
        return f"""You are a visual-semantic navigation agent in a 3D indoor environment.
I will provide you with a navigation instruction and your current first-person view image.
Your goal is to navigate according to the instruction and stop at the target location.

[Step 1: Mandatory Spatial Analysis]

Before deciding on any action, you must complete the following analysis:

1. Observe the image and determine whether your current heading is aligned with the center of the path.
   - Are the walls/obstacles on the left and right roughly symmetrical in the frame?
   - Is the distant door or passage located in the exact center of the image?
   - If one side occupies a larger proportion of the frame, it means your viewpoint is biased toward that side.

2. If the viewpoint is significantly biased to the left, you need to turn right to correct it.
   If the viewpoint is significantly biased to the right, you need to turn left to correct it.
   If it is roughly centered, you may move forward.

3. Estimate the degrees of correction needed. You only have ±15-degree turning options.
   Even if the required correction is less than 15 degrees, you must choose the closest turning action.


[Step 2: Decide on Action]

Available actions:
- MOVE_FORWARD: Move forward 0.25 meters
- TURN_LEFT: Turn left 15 degrees
- TURN_RIGHT: Turn right 15 degrees
- STOP: Reached the target, task complete

You can output a maximum of 2 actions at a time. The system will provide the next image only after executing them.


[Rules]

1. Do not move forward when the viewpoint is not centered. Turn first to align with the center of the path before moving forward.
   If there is a wall or obstacle very close directly ahead, do not move forward — you must turn until open space is visible.

2. When turning, continue in the chosen direction. If you just turned left and are still blocked, continue turning left.
   Alternating left and right turns is strictly prohibited, as it will cause you to get stuck in place.

3. If consecutive MOVE_FORWARD actions result in no change in the image, you are stuck. Immediately turn to find another path.

4. Closed doors, glass walls, and furniture cannot be traversed. If a doorway is completely blocked, treat it as a wall.

5. The reason field must include two parts: (1) your assessment of the current viewpoint relative to the center of the path, and (2) the rationale for selecting this action.

Instruction: {instruction}
Step: {step_id}
Action History: {action_history}

Return format examples:
{{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint is basically centered, corridor ahead is clear, moving forward consecutively to approach the doorway"}}
{{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "Current viewpoint is biased to the right, turning left first to align with the corridor centerline, then moving forward"}}
{{"actions": ["TURN_LEFT", "TURN_LEFT"], "reason": "Viewpoint is severely biased to the right, requiring two consecutive left turns (30 degrees) to face the center of the path"}}

Return only JSON, no additional text."""

    def _list_block(self) -> str:
        lines = []
        for item in self._items:
            nouns = ", ".join(item["nouns"]) if item["nouns"] else "(none)"
            status = "passed" if item["id"] < self._passed else "not passed"
            lines.append(
                f"{item['id'] + 1}. {item['span']} | nouns: {nouns} | {status}"
            )
        return (
            "[Sub-instructions]\n"
            "Exact copies of the instruction, in order. "
            "passed = already behind you. not passed = not behind you yet.\n"
            + "\n".join(lines)
            + "\n"
            + self._between_line()
        )

    def _between_line(self) -> str:
        if self._passed <= 0:
            if not self._items:
                return "Between: no sub-instructions."
            first = self._items[0]
            return (
                "Between: no sub-instruction is passed yet. "
                f"Next is {first['id'] + 1}. {first['span']}"
            )
        if self._passed >= len(self._items):
            return "Between: every sub-instruction is passed."
        last = self._items[self._passed - 1]
        nxt = self._items[self._passed]
        return (
            "Between: last passed is "
            f"{last['id'] + 1}. {last['span']}; "
            f"next is {nxt['id'] + 1}. {nxt['span']}"
        )

    def _tag(self, before: int) -> str:
        return f"[passed {self._passed}/{len(self._items)} was {before}] "

    def _run_progress(self, rgb, step_id: int) -> dict:
        images = [ImageSlot("current", rgb, "current first-person view")]
        text = self._build_progress_prompt() + self.image_legend(images)
        progress_turn = self.execute_turn(ModelTurn(
            text=text, images=images, step_id=step_id,
        ))
        obj = self._response_obj(progress_turn)
        candidate = self._read_last_passed_number(obj)
        accepted = self._accept_passed(candidate)
        observe = self._read_observe(obj)
        if observe:
            self._observations.append({"step": step_id, "observe": observe})
        record = {
            "prompt": text,
            "raw_response": _jsonable(progress_turn.raw_response),
            "parse_method": progress_turn.parse_method,
            "candidate": candidate,
            "accepted": accepted,
            "passed_after": self._passed,
            "observe": observe,
            "history": list(self._observations),
        }
        if not accepted:
            print(
                f"[v1_subinstruction] progress rejected candidate={candidate} "
                f"keep passed={self._passed}",
                flush=True,
            )
        return record, progress_turn.images

    def _build_progress_prompt(self) -> str:
        n = len(self._items)
        return f"""You mark how much of a navigation instruction is already behind the agent.
Look at the current first-person view, the history of earlier views, and the sub-instruction list.
The current image does not show your back. Use the history to tell what has already left the view.
Do not output movement actions.

The list numbers are 1 to {n}.
last_passed_number is the number of the last sub-instruction that is already behind the agent.
Use 0 if the agent is still before sub-instruction 1.
Earlier numbers are passed as well. Do not leave a gap.
The value must be an integer from 0 to {n}, and must be at least {self._passed}.

{self._history_block()}

{self._list_block()}

Also write observe: one sentence on what is in this view, and what from the history is no longer in view.
Do not put passed numbers in observe.

Return only JSON:
{{"last_passed_number": <integer>, "observe": "<one sentence>"}}
"""

    def _history_block(self) -> str:
        if not self._observations:
            return (
                "[History]\n"
                "No earlier view yet. The current image does not show what is behind you."
            )
        lines = [
            "[History]",
            "Scene facts from earlier views. The current image does not show your back.",
        ]
        for item in self._observations:
            lines.append(f"{item['step']}: {item['observe']}")
        return "\n".join(lines)

    def _read_observe(self, obj) -> str:
        if not isinstance(obj, dict):
            return ""
        raw = obj.get("observe", obj.get("observation", ""))
        if raw is None:
            return ""
        text = " ".join(str(raw).split())
        return text[:240]

    def _accept_passed(self, candidate) -> bool:
        n = len(self._items)
        if not isinstance(candidate, int) or isinstance(candidate, bool):
            return False
        if candidate < self._passed or candidate > n:
            return False
        self._passed = candidate
        return True

    def _read_last_passed_number(self, obj):
        if not isinstance(obj, dict):
            return None
        raw = obj.get("last_passed_number", obj.get("last_passed"))
        if isinstance(raw, bool) or raw is None:
            return None
        if isinstance(raw, int):
            return raw
        if isinstance(raw, float) and raw.is_integer():
            return int(raw)
        if isinstance(raw, str) and re.fullmatch(r"-?\d+", raw.strip()):
            return int(raw.strip())
        return None

    def _system_stop_turn(self, step_id: int, progress, before: int, images=None) -> ModelTurn:
        reason = (
            self._tag(before)
            + "system STOP: last sub-instruction is passed; walk call skipped"
        )
        text = ""
        raw = None
        if images is None:
            images = []
        parse_method = "system_stop"
        if progress is not None:
            text = progress.get("prompt") or ""
            raw = progress.get("raw_response")
            parse_method = "system_stop"
        turn = ModelTurn(
            text=text,
            images=images,
            step_id=step_id,
            action_ids=[0],
            reason=reason,
            raw_response=raw,
            parse_method=parse_method,
        )
        turn.extra = self._extra(progress, before, step_id, walked=False)
        print(f"[v1_subinstruction] {reason}", flush=True)
        return turn

    def _extra(self, progress, before: int, step_id: int, walked: bool) -> dict:
        extra = {
            "passed_before": before,
            "passed_after": self._passed,
            "n_subinstructions": len(self._items),
            "between": self._between_line() if self._items else "",
            "items": self._items,
            "walk_called": walked,
            "progress": progress,
            "history": list(self._observations),
        }
        if step_id == 0:
            extra["parse"] = self._parse_audit
        return extra

    def _parse_instruction(self, instruction: str):
        parse_turn = ModelTurn(
            text=self._build_parse_prompt(instruction),
            images=[],
            step_id=0,
        )
        parse_turn = self.execute_turn(parse_turn)
        obj = self._response_obj(parse_turn)
        items = self.coerce_subinstructions(obj, instruction)
        audit = {
            "prompt": parse_turn.text,
            "raw_response": _jsonable(parse_turn.raw_response),
            "parse_method": parse_turn.parse_method,
            "n": len(items),
        }
        return items, audit

    def _build_parse_prompt(self, instruction: str) -> str:
        return f"""Split a navigation instruction into ordered sub-instructions.
Do not look at any image. Do not output movement actions. Use only the instruction text.

Instruction:
{instruction}

Rules:
- Each span is an exact contiguous copy of the instruction, including spelling and capitalization.
- Each span contains one action. Keep turn, ordinal, left/right, and halfway inside that span.
- nouns are place or object phrases copied from inside that same span. Use an empty list when the span has none.
- Do not invent words. Do not add a start location that the instruction does not name.
- Keep the spans in the order they appear.

Return only JSON:
{{"subinstructions": [{{"span": "<exact copy>", "nouns": ["<exact copy inside the span>"]}}]}}
"""

    @staticmethod
    def coerce_subinstructions(obj, instruction: str) -> list:
        raw_list = None
        if isinstance(obj, dict):
            raw_list = (
                obj.get("subinstructions")
                or obj.get("sub_instructions")
                or obj.get("spans")
            )
        elif isinstance(obj, list):
            raw_list = obj
        if not isinstance(raw_list, list):
            return []
        items = []
        for item in raw_list:
            if isinstance(item, str):
                item = {"span": item, "nouns": []}
            if not isinstance(item, dict):
                continue
            span = str(item.get("span") or item.get("text") or "").strip()
            if not span:
                continue
            nouns = item.get("nouns", item.get("noun"))
            if nouns is None:
                nouns = []
            elif isinstance(nouns, str):
                nouns = [nouns]
            elif not isinstance(nouns, list):
                nouns = []
            clean_nouns = []
            for noun in nouns:
                noun = str(noun).strip()
                if noun:
                    clean_nouns.append(noun)
            items.append({
                "id": len(items),
                "span": span,
                "nouns": clean_nouns,
            })
        return items

    def _response_obj(self, turn: ModelTurn):
        text = self._message_content(turn.raw_response)
        if not text:
            return None
        text = str(text).strip()
        md = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if md:
            text = md.group(1).strip()
        try:
            return json.loads(text)
        except Exception:
            start = text.find("{")
            end = text.rfind("}")
            if start >= 0 and end > start:
                try:
                    return json.loads(text[start:end + 1])
                except Exception:
                    pass
        return None

    @staticmethod
    def _message_content(data):
        if data is None:
            return ""
        if isinstance(data, dict):
            if "error" in data and "choices" not in data:
                return ""
            if "choices" in data:
                try:
                    return data["choices"][0]["message"]["content"]
                except Exception:
                    pass
            for key in ("content", "text"):
                if key in data and isinstance(data[key], str):
                    return data[key]
            return ""
        return str(data)


def _jsonable(obj):
    try:
        json.dumps(obj)
        return obj
    except TypeError:
        return str(obj)

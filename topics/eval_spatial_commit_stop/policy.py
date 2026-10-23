"""eval_spatial plus commit-then-blind-STOP.

Approach uses the same spatial-alignment rules. The model must never STOP
on a look. When the last landmark looks close ahead, it outputs the remaining
actions in one JSON; the system executes them with no further images, then STOP.
"""
from __future__ import annotations

import json
import re

from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy

COMMIT_MAX_ACTIONS = 16  # 4.0 m at 0.25 m / FORWARD


class EvalSpatialCommitStopPolicy(BaseVLNPolicy):
    def predict_turn(self, instruction, rgb, action_history, step_id, **ctx):
        turn = self.build_turn(instruction, rgb, action_history, step_id, **ctx)
        turn = self.execute_turn(turn)
        return self._apply_mode(turn)

    def build_turn(self, instruction, rgb, action_history, step_id, **ctx) -> ModelTurn:
        images = [ImageSlot("current", rgb, "current first-person view")]
        text = self._build_prompt_body(instruction, action_history, step_id)
        text += self.image_legend(images)
        return ModelTurn(text=text, images=images, step_id=step_id)

    def _build_prompt_body(self, instruction, action_history, step_id) -> str:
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

You must NEVER output STOP. Finishing is done only by mode "commit" (see below).


[Approach vs commit]

Every reply must include "mode": "approach" or "commit".

mode="approach" — the last stop landmark (archway, doorway, rug, furniture named as the stop place) is still far or mid-range.
- Output at most 2 actions.
- Keep using the spatial-alignment rules above.
- Do not finish just because you can see the landmark.

mode="commit" — the last stop landmark is roughly close ahead: still in front of you, clearly recognizable, remaining distance looks like a few meters or less.
- From THIS image only, estimate the remaining actions needed to stand at / in that place.
- Output ALL of those remaining actions in "actions" (you may output more than 2).
- Do not include STOP. After this call the system will NOT send another image; it will execute your remaining actions blindly, then STOP.

How to estimate remaining actions:
- MOVE_FORWARD = 0.25 m. Convert remaining meters to steps and round up (1 m ≈ 4 FORWARD, 2 m ≈ 8 FORWARD).
- Large openings (archway, doorway, hall entrance) look near while you are still several meters away. If walkable floor is still visible between you and the opening, you are NOT there — count that floor into remaining FORWARD steps.
- Do not commit with an empty action list unless the landmark is already beside you or behind you.
- If you commit too early with too few FORWARD steps, you will stop short of the place.


[Rules]

1. Do not move forward when the viewpoint is not centered. Turn first to align with the center of the path before moving forward.
   If there is a wall or obstacle very close directly ahead, do not move forward — you must turn until open space is visible.

2. When turning, continue in the chosen direction. If you just turned left and are still blocked, continue turning left.
   Alternating left and right turns is strictly prohibited, as it will cause you to get stuck in place.

3. If consecutive MOVE_FORWARD actions result in no change in the image, you are stuck. Immediately turn to find another path.

4. Closed doors, glass walls, and furniture cannot be traversed. If a doorway is completely blocked, treat it as a wall.

5. The reason field must include: (1) viewpoint vs path center, (2) mode, (3) if commit, the remaining-distance estimate in meters and step count.

Instruction: {instruction}
Step: {step_id}
Action History: {action_history}

Return format examples:
{{"mode": "approach", "actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Viewpoint centered; archway visible but still mid-range with walkable floor ahead, approach"}}
{{"mode": "approach", "actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "Viewpoint biased right; last landmark not yet close, approach"}}
{{"mode": "commit", "actions": ["MOVE_FORWARD", "MOVE_FORWARD", "MOVE_FORWARD", "MOVE_FORWARD", "MOVE_FORWARD", "MOVE_FORWARD"], "reason": "Archway close ahead, about 1.5 m of floor left ≈ 6 FORWARD; locking remaining actions"}}

Return only JSON, no additional text."""

    def _apply_mode(self, turn: ModelTurn) -> ModelTurn:
        if turn.parse_method == "api_error":
            turn.action_ids = [0]
            turn.reason = "[api_error] " + (turn.reason or "")
            turn.extra = {"mode": "api_error"}
            return turn
        obj = self._response_obj(turn)
        mode = self._read_mode(obj, turn)
        names = self._read_action_names(obj, turn)

        if mode == "commit":
            ids = []
            for name in names:
                idx = self.actions2idx.get(self.normalize_action(name))
                if idx is None or idx == 0:
                    continue
                ids.append(idx)
                if len(ids) >= COMMIT_MAX_ACTIONS:
                    break
            remaining_names = [
                {1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"}.get(i, str(i))
                for i in ids
            ]
            action_ids = list(ids) + [0]
            prefix = f"[commit remaining={len(ids)}] "
            extra = {
                "mode": "commit",
                "remaining_actions": remaining_names,
                "appended_stop": True,
                "blind_steps": len(ids),
            }
            print(
                f"[eval_spatial_commit_stop] COMMIT remaining={remaining_names} then STOP",
                flush=True,
            )
        else:
            ids = []
            for name in names:
                idx = self.actions2idx.get(self.normalize_action(name))
                if idx is None or idx == 0:
                    continue
                ids.append(idx)
                if len(ids) >= self.max_actions:
                    break
            if not ids:
                ids = [1]
            action_ids = ids
            prefix = "[approach] "
            extra = {"mode": "approach", "stripped_stop": True}

        turn.action_ids = action_ids
        turn.reason = prefix + (turn.reason or "")
        turn.extra = extra
        return turn

    def _read_mode(self, obj, turn: ModelTurn) -> str:
        raw = ""
        if isinstance(obj, dict):
            raw = str(obj.get("mode") or obj.get("phase") or "").strip().lower()
        if raw in ("commit", "lock", "preview", "forecast"):
            return "commit"
        if raw in ("approach", "navigate", "continue"):
            return "approach"
        reason = (turn.reason or "").lower()
        if "commit" in reason or "locking remaining" in reason:
            return "commit"
        return "approach"

    def _read_action_names(self, obj, turn: ModelTurn):
        if isinstance(obj, dict):
            for key in ("actions", "remaining_actions", "remaining"):
                val = obj.get(key)
                if isinstance(val, list) and val:
                    return val
                if isinstance(val, str) and val.strip():
                    return [val]
        names = []
        for idx in turn.action_ids or []:
            if idx == 0:
                names.append("STOP")
            elif idx == 1:
                names.append("MOVE_FORWARD")
            elif idx == 2:
                names.append("TURN_LEFT")
            elif idx == 3:
                names.append("TURN_RIGHT")
        return names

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
                if key in data:
                    return data[key]
            return ""
        return str(data)

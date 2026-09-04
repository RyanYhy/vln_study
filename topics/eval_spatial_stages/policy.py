"""Parse instruction once (text-only), then navigate with the current stage only."""
from __future__ import annotations

import json
import re

from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy


class EvalSpatialStagesPolicy(BaseVLNPolicy):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reset_state()

    def _reset_state(self):
        self._stages = []
        self._stage_idx = 0
        self._parse_audit = None
        self._instruction = ""

    def predict_turn(self, instruction, rgb, action_history, step_id, **ctx):
        if step_id == 0:
            self._reset_episode(instruction)
        turn = self.build_turn(instruction, rgb, action_history, step_id, **ctx)
        turn = self.execute_turn(turn)
        self._apply_stage_event(turn)
        return turn

    def _reset_episode(self, instruction: str):
        self._reset_state()
        self._instruction = instruction or ""
        self._stages = self._parse_instruction(self._instruction)
        n = len(self._stages)
        print(f"[eval_spatial_stages] parsed {n} stage(s)", flush=True)
        for stage in self._stages:
            print(
                f"  [{stage['id']}] until={stage['until']!r} "
                f"then={stage['then_heading']!r} stop={stage['stop_cue']!r}",
                flush=True,
            )

    def build_turn(self, instruction, rgb, action_history, step_id, **ctx) -> ModelTurn:
        images = [ImageSlot("current", rgb, "current first-person view")]
        text = self._build_prompt_body(action_history, step_id)
        text += self.image_legend(images)
        return ModelTurn(text=text, images=images, step_id=step_id)

    def _current_stage(self) -> dict:
        if not self._stages:
            return self._fallback_stage(self._instruction)
        idx = min(max(self._stage_idx, 0), len(self._stages) - 1)
        return self._stages[idx]

    def _next_stage(self) -> dict | None:
        nxt = self._stage_idx + 1
        if 0 <= nxt < len(self._stages):
            return self._stages[nxt]
        return None

    def _is_final_stage(self) -> bool:
        return self._stage_idx >= len(self._stages) - 1

    def _build_prompt_body(self, action_history, step_id) -> str:
        cur = self._current_stage()
        nxt = self._next_stage()
        n = max(len(self._stages), 1)
        idx = cur.get("id", self._stage_idx)
        stop_cue = cur.get("stop_cue") or "none (do not STOP on this stage)"
        next_block = (
            "None — this is the FINAL stage. STOP is allowed only if the stop_cue is in the near field."
            if nxt is None
            else (
                f"until: {nxt.get('until', '')}\n"
                f"then_heading: {nxt.get('then_heading', '')}\n"
                f"stop_cue: {nxt.get('stop_cue') or 'none'}\n"
                "Do NOT execute this preview. Do NOT STOP for its landmarks. "
                "Do NOT set stage_event=arrived because you can already see a later landmark."
            )
        )
        stop_gate = (
            "This is the FINAL stage. STOP is allowed only when the current stop_cue is in the near field "
            "(foreground, lower half, one or two more steps would put you beside it). "
            "A similar object from an earlier place (the window you started at, a distant archway) is not the stop_cue."
            if self._is_final_stage()
            else (
                "This is NOT the final stage. Do not output STOP. "
                "Even if you see a rug / window / sofa / archway / TV from a later stage, keep navigating the current until. "
                "The only valid arrival tag on this stage is \"still approaching\"."
            )
        )
        return f"""You are a visual-semantic navigation agent in a 3D indoor environment.
I will provide a CURRENT STAGE (not the full original instruction) and your current first-person view.
Work only on the current stage. The next stage is a preview you must not execute yet.

[Current stage] ({idx + 1} of {n}; this is the only stage you may execute)
until: {cur.get('until', '')}
then_heading: {cur.get('then_heading', '')}
stop_cue: {stop_cue}

[Next stage] (preview only)
{next_block}

[Stage event]
After choosing actions, also output stage_event:
- "continue" if the current `until` is not yet satisfied in THIS image.
- "arrived" only if the current `until` is clearly satisfied now. If then_heading is a one-shot turn (turn left/right once at a doorway or junction), output that turn this step and set arrived only after that turn is done.
Never skip a stage. You cannot choose a later stage_id; arrived only advances by one.

[Step 1: Mandatory Spatial Analysis]

Before deciding on any action, you must complete the following analysis from the image only:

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
- STOP: Reached the target, task complete (final stage + stop_cue only)

You can output a maximum of 2 actions at a time. The system will provide the next image only after executing them.


[When to STOP]

{stop_gate}

Seeing a landmark is not enough. On the FINAL stage, decide arrival from the image as follows:

1. STOP is allowed only when the stop_cue place is in the foreground: it sits in the lower half of the frame, looks large, and one or two more steps would put you beside it or bump it.
   Do not STOP if that place is still far / in the background / a small object in the middle of the frame.

2. If there is still walkable floor between you and the stop_cue, do not STOP — use MOVE_FORWARD.
   Large structures (doors, archways) must not count as arrived just because they fill the center of the image.
   Furniture: STOP when you are beside it in the foreground. Doorways/archways: STOP when you are at the threshold, not when the opening is merely centered in the distance.

3. If you have already gone past the stop_cue (it is to the side or behind, or another MOVE_FORWARD would leave the area), STOP immediately.

Every reason must include one arrival tag: "still approaching" or "in the near field, STOP" or "already beside or past, STOP". Do not output STOP without that tag.


[Rules]

1. Do not move forward when the viewpoint is not centered. Turn first to align with the center of the path before moving forward.
   If there is a wall or obstacle very close directly ahead, do not move forward — you must turn until open space is visible.

2. When turning to center on the path, continue in the chosen direction. If you just turned left and are still blocked, continue turning left.
   Alternating left and right turns is strictly prohibited, as it will cause you to get stuck in place.
   Image centering turns are not the instruction's one-shot then_heading.

3. If consecutive MOVE_FORWARD actions result in no change in the image, you are stuck. Immediately turn to find another path.

4. Closed doors, glass walls, and furniture cannot be traversed. If a doorway is completely blocked, treat it as a wall.

5. The reason field must include: (1) viewpoint vs path center, (2) the arrival tag, (3) whether stage_event is continue or arrived and why.

Step: {step_id}
Action History: {action_history}

Return format examples:
{{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "stage_event": "continue", "reason": "Viewpoint centered; still in the bedroom, until=doorway not yet reached; still approaching"}}
{{"actions": ["TURN_LEFT", "TURN_LEFT"], "stage_event": "arrived", "reason": "At the hallway doorway; executing then_heading turn-left once; still approaching the later sofa, not stopping"}}
{{"actions": ["STOP"], "stage_event": "arrived", "reason": "Final stage; rug in the foreground at the bottom of the frame; in the near field, STOP"}}

Return only JSON, no additional text."""

    def _apply_stage_event(self, turn: ModelTurn):
        event = self._extract_stage_event(turn)
        before = self._stage_idx
        if event == "arrived" and self._stage_idx < len(self._stages) - 1:
            self._stage_idx += 1
        tag = f"[stage {before + 1}/{max(len(self._stages), 1)} {event}"
        if self._stage_idx != before:
            tag += f" -> {self._stage_idx + 1}"
        tag += "] "
        turn.reason = tag + (turn.reason or "")
        extra = {
            "stage_idx_before": before,
            "stage_idx_after": self._stage_idx,
            "stage_event": event,
            "current_stage": self._stages[before] if self._stages else None,
            "stages": self._stages,
        }
        if turn.step_id == 0:
            extra["parse"] = self._parse_audit
        turn.extra = extra

    def _extract_stage_event(self, turn: ModelTurn) -> str:
        obj = self._response_obj(turn)
        raw = ""
        if isinstance(obj, dict):
            raw = obj.get("stage_event") or obj.get("stageEvent") or ""
        event = str(raw).strip().lower()
        if event in ("arrived", "arrive", "done", "complete", "completed"):
            return "arrived"
        return "continue"

    def _parse_instruction(self, instruction: str) -> list:
        parse_turn = ModelTurn(
            text=self._build_parse_prompt(instruction),
            images=[],
            step_id=0,
        )
        parse_turn = self.execute_turn(parse_turn)
        obj = self._response_obj(parse_turn)
        stages = self._coerce_stages(obj, instruction)
        fallback = not stages
        if fallback:
            stages = [self._fallback_stage(instruction)]
        self._parse_audit = {
            "prompt": parse_turn.text,
            "raw_response": parse_turn.raw_response,
            "parse_method": parse_turn.parse_method,
            "fallback": fallback,
        }
        return stages

    def _build_parse_prompt(self, instruction: str) -> str:
        return f"""You split a vision-and-language navigation instruction into ordered stages.
Do not look at any image. Do not output navigation actions. Use only the instruction text.

Instruction:
{instruction}

Write a short sequential plan the agent will follow later, one stage at a time.

Rules:
- Each stage is a local subgoal the agent can finish before starting the next.
- Typical split: reach a place (doorway, junction, landmark) → if the instruction says turn left/right there, that heading change is its own one-shot then_heading → walk toward the next landmark → final stop.
- "turn left/right" in the instruction is NOT a standing order to keep rotating. Put it as then_heading of the stage where that place is reached, or as its own stage after arriving there.
- The FINAL stage is the stop location. Its stop_cue must name the specific destination and how to tell it from a similar object seen earlier (e.g. the window at the opposite end of the room, not a window already in front of you; the archway you walk into, not one seen across the room).
- Non-final stages: stop_cue must be null or "".
- Use 3 to 6 stages. Do not copy the whole instruction into one stage. Do not invent rooms or objects that the instruction does not mention.
- until: what must be true before this stage is done (in later images).
- then_heading: what to do at that moment (go straight / turn left once / turn right once / STOP).

Return only JSON:
{{"stages": [{{"id": 0, "until": "...", "then_heading": "...", "stop_cue": ""}}, ...]}}
"""

    @staticmethod
    def _fallback_stage(instruction: str) -> dict:
        return {
            "id": 0,
            "until": instruction or "reach the destination",
            "then_heading": "follow the instruction",
            "stop_cue": "stop at the destination described in the instruction",
        }

    def _coerce_stages(self, obj, instruction: str) -> list:
        raw_list = None
        if isinstance(obj, dict):
            raw_list = obj.get("stages") or obj.get("plan") or obj.get("subgoals")
        elif isinstance(obj, list):
            raw_list = obj
        if not isinstance(raw_list, list) or not raw_list:
            return []
        stages = []
        for i, item in enumerate(raw_list):
            if isinstance(item, str):
                item = {"until": item}
            if not isinstance(item, dict):
                continue
            until = str(
                item.get("until")
                or item.get("goal")
                or item.get("description")
                or ""
            ).strip()
            if not until:
                continue
            stop_cue = item.get("stop_cue")
            if stop_cue is None:
                stop_cue = item.get("stopCue") or ""
            stop_cue = str(stop_cue).strip()
            if stop_cue.lower() in ("none", "null", "n/a"):
                stop_cue = ""
            stages.append({
                "id": i,
                "until": until,
                "then_heading": str(
                    item.get("then_heading")
                    or item.get("thenHeading")
                    or item.get("heading")
                    or "go straight"
                ).strip(),
                "stop_cue": stop_cue,
            })
        if not stages:
            return []
        last = len(stages) - 1
        for i, stage in enumerate(stages):
            if i != last:
                stage["stop_cue"] = ""
            elif not stage["stop_cue"]:
                stage["stop_cue"] = (
                    "the destination in the instruction, in the near field; "
                    "not a similar landmark seen earlier"
                )
        return stages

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
            start = text.find("[")
            end = text.rfind("]")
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

"""Same spatial prompt as eval_spatial; model outputs A-D instead of TURN_LEFT etc."""
import json
import re

from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy

HISTORY_TO_ALIAS = {
    "MOVE_FORWARD": "A",
    "TURN_LEFT": "B",
    "TURN_RIGHT": "C",
    "STOP": "D",
}

ALIAS_TO_HABITAT = {
    "A": "MOVE_FORWARD",
    "B": "TURN_LEFT",
    "C": "TURN_RIGHT",
    "D": "STOP",
}


class EvalSpatialAliasPolicy(BaseVLNPolicy):
    def build_turn(
        self,
        instruction: str,
        rgb,
        action_history,
        step_id: int,
        **ctx,
    ) -> ModelTurn:
        images = [
            ImageSlot("current", rgb, "current first-person view"),
        ]
        aliased_history = [
            HISTORY_TO_ALIAS.get(a, a) for a in (action_history or [])
        ]
        text = self._build_prompt_body(instruction, aliased_history, step_id)
        text += self.image_legend(images)
        return ModelTurn(text=text, images=images, step_id=step_id)

    def normalize_action(self, action: str) -> str:
        if action is None:
            return ""
        token = str(action).strip().upper().replace(" ", "")
        if token in ALIAS_TO_HABITAT:
            return ALIAS_TO_HABITAT[token]
        # Do not map bare LEFT/RIGHT — that is the confound this topic avoids.
        return ""

    def parse_text_actions(self, text: str):
        if text is None:
            return [], "", "regex"
        text = str(text).strip()
        md_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if md_match:
            text = md_match.group(1).strip()
        try:
            obj = json.loads(text)
            actions, reason, _ = self.parse_api_response(obj)
            return actions, reason, "json"
        except Exception:
            pass
        matches = re.findall(r"""["']([ABCD])["']""", text.upper())
        return matches, "", "regex"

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
- A: move forward 0.25 meters
- B: turn left 15 degrees
- C: turn right 15 degrees
- D: arrive at the target, task complete

You can output a maximum of 2 actions at a time. The system will provide the next image only after executing them.


[Rules]

1. Do not use A when the viewpoint is not centered. Use B or C first to align with the center of the path before using A.
   If there is a wall or obstacle very close directly ahead, do not use A — you must use B or C until open space is visible.

2. When turning, continue in the chosen direction. If you just used B and are still blocked, continue using B.
   Alternating B and C is strictly prohibited, as it will cause you to get stuck in place.

3. If consecutive A actions result in no change in the image, you are stuck. Immediately use B or C to find another path.

4. Closed doors, glass walls, and furniture cannot be traversed. If a doorway is completely blocked, treat it as a wall.

5. The reason field must include two parts: (1) your assessment of the current viewpoint relative to the center of the path, and (2) the rationale for selecting this action.

Instruction: {instruction}
Step: {step_id}
Action History: {action_history}

Return format examples:
{{"actions": ["A", "A"], "reason": "Viewpoint is basically centered, corridor ahead is clear, moving forward consecutively to approach the doorway"}}
{{"actions": ["B", "A"], "reason": "Current viewpoint is biased to the right, turning left first to align with the corridor centerline, then moving forward"}}
{{"actions": ["B", "B"], "reason": "Viewpoint is severely biased to the right, requiring two consecutive left turns (30 degrees) to face the center of the path"}}

Return only JSON, no additional text."""

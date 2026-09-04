"""Spatial alignment policy with English prompt (same rules as spatial_cn)."""
from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy


class EvalSpatialPolicy(BaseVLNPolicy):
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

"""Baseline policy: single RGB frame + action history."""
from src.model_turn import ImageSlot, ModelTurn
from src.policy_base import BaseVLNPolicy


class BaselinePolicy(BaseVLNPolicy):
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
        return f"""You are a visual semantic navigation agent in a 3D indoor environment.
I will give you a navigation instruction and your current first-person view image.
Your goal is to follow the instruction and stop at the target location.

First, analyze the image: identify walkable paths (hallways, doorways, open spaces),
obstacles (walls, furniture), and landmarks relevant to the instruction.

Available actions:
- MOVE_FORWARD: move forward 0.25 meters
- TURN_LEFT: turn left 15 degrees
- TURN_RIGHT: turn right 15 degrees
- STOP: arrive at the target, task complete

You can output up to 2 actions at once, for example:
{{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "clear hallway ahead"}}
{{"actions": ["TURN_LEFT", "MOVE_FORWARD"], "reason": "turn to face doorway, then enter"}}
The system will execute up to 2 actions before showing you the next image.

Rules:
1. Before moving forward, check if the path ahead is clear and centered.
If the camera is facing a wall or obstacle up close, do NOT move forward —
turn first until open space is visible. Think: will this step take me somewhere
walkable, or straight into a wall?
2. When you need to turn (blocked, intersection, or reorienting), pick ONE
direction and stick with it for several turns. Check your action history:
if you just turned left and are still blocked, keep turning left. Do NOT
alternate left-right-left-right — this gets you stuck.
3. If the image does not change after repeated MOVE_FORWARD, you are blocked.
Turn to find another path.
4. The environment is static: closed doors, glass walls, and furniture cannot
be moved or opened. If a doorway appears blocked, treat it as a wall and
find another route.
5. Respond with ONLY the JSON. Include a brief "reason" field (one sentence) explaining
what you see and why you chose this action.

Instruction: {instruction}
Step: {step_id}
Action history: {action_history}

Return format:
{{"actions": ["MOVE_FORWARD", "MOVE_FORWARD"], "reason": "the doorway is centered and clear ahead, moving forward twice to approach it"}}"""

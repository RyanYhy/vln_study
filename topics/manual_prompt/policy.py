"""Only the instruction is manually replaced; spatial prompt and API stay fixed."""
import base64

from src.model_turn import ModelTurn, ImageSlot, save_turn_audit
from topics.manual_prompt.spatial_policy import EvalSpatialPolicy


class ManualPromptPolicy(EvalSpatialPolicy):
    controller = None

    def build_turn(self, instruction, rgb, action_history, step_id, **ctx):
        if self.controller is None:
            raise RuntimeError("ManualPromptPolicy requires the interactive controller")
        self._api_rgb = rgb
        self._api_encoding = super().rgb2base64(rgb)
        baseline_build = super().build_turn
        edit = self.controller.choose(
            instruction, base64.b64decode(self._api_encoding), action_history, step_id,
            lambda text: baseline_build(text, rgb, action_history, step_id, **ctx).text,
        )
        if edit.get("manual_stop"):
            return ModelTurn(text="Human requested STOP; no model call was made.",
                             images=[ImageSlot("current", rgb, "current first-person view")],
                             step_id=step_id, action_ids=[0], reason="人工强制 STOP",
                             parse_method="manual_stop", raw_response={"source": "manual_stop"},
                             extra={"manual_stop": self.controller.state["manual_stop"]})
        turn = baseline_build(edit["instruction"], rgb, action_history, step_id, **ctx)
        turn.extra = {"manual_input": edit}
        return turn

    def rgb2base64(self, rgb):
        if rgb is getattr(self, "_api_rgb", None):
            return self._api_encoding
        return super().rgb2base64(rgb)

    def predict_turn(self, instruction, rgb, action_history, step_id, **ctx):
        turn = self.build_turn(instruction, rgb, action_history, step_id, **ctx)
        self.controller.check_cancelled()
        if turn.parse_method != "manual_stop":
            turn = self.execute_turn(turn)
        # Always save the full turn, including for output_tier=minimal.
        turn_dir = self.controller.folder / "steps" / f"step_{step_id:03d}" / "turn"
        save_turn_audit(str(turn_dir), turn, {0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"})
        self.controller.response(turn)
        return turn

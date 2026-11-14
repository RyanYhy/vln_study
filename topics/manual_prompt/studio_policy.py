"""Pause, edit one user message, request once, then execute the returned batch."""
from src.model_turn import ModelTurn
from tools.experiment_io.transport import RecordedPolicyMixin
from topics.manual_prompt.spatial_policy import EvalSpatialPolicy


class StudioPolicy(RecordedPolicyMixin, EvalSpatialPolicy):
    controller = None

    def predict_turn(self, instruction, rgb, action_history, step_id, **ctx):
        jpeg, _ = self.controller.asset_bytes(f"step_{step_id:03d}")
        template = self._build_prompt_body("{{instruction}}", "{{history}}", "{{step}}")
        edit = self.controller.choose_input(instruction, jpeg, action_history, step_id, template)
        if edit.get("manual_stop"):
            self.last_call_id = None
            return ModelTurn(text="", images=[], step_id=step_id, action_ids=[0], reason="人工强制 STOP",
                             parse_method="manual_stop", raw_response={"source":"manual_stop"})
        self.controller.check_cancelled()
        compiled, record = edit["compiled"], edit["record"]
        self.input_history, self.last_call_id = compiled["input_history"], None
        try:
            data, ids, reason, method = self.execute_messages(compiled["messages"], step_id, image_labels=compiled["image_labels"])
        finally:
            if self.last_call_id is not None:
                call = self.recorder.calls[self.last_call_id]
                self.controller.link_call(record["id"], call)
                call["extra"] = dict(submission_id=record["id"],
                    submission_file=f"interventions/submissions/{record['id']}.json",
                    input_history_source=compiled["input_history_source"],
                    viewer=dict(instruction=record["instruction"], instruction_used=record["instruction_used"],
                        note=record["note"], changed_plugins=record["changed_plugins"], image_bindings=compiled["image_labels"]))
                self.recorder._write_call(call)
        turn = ModelTurn(text="", images=[], step_id=step_id, action_ids=ids, reason=reason, parse_method=method, raw_response=data)
        self.controller.response(turn)
        return turn

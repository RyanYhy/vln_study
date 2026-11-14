"""Recorded transport mixin; reuses a policy's prompt and action parser."""
import time

import requests

from .recording import now


class RecordedPolicyMixin:
    recorder = None
    input_history = None
    last_call_id = None

    def execute_messages(self, messages, step_id, conversation_id=None, parameters=None, image_labels=None):
        """One logical invocation; callers can supply actual multi-round messages."""
        if self.recorder is None:
            raise RuntimeError("Attach an EpisodeRecorder before calling the recorded policy")
        payload = {"model": self.api_model, "messages": messages, "temperature": 0,
                   "max_tokens": 1280, "enable_thinking": False}
        payload.update(parameters or {})
        call_id = self.recorder.begin_call(step_id, payload, self.input_history or [],
                                           conversation_id, image_labels)
        self.last_call_id = call_id
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        post = getattr(self, "http_post", requests.post)
        last_error = None
        for attempt in range(self.retry + 1):
            started_at, start = now(), time.monotonic()
            response, data = None, None
            try:
                response = post(self.api_url, headers=headers, json=payload, timeout=self.timeout)
                try:
                    data = response.json()
                except ValueError:
                    pass
                response.raise_for_status()
                if data is None:
                    raise ValueError("API response is not JSON")
                actions, reason, method = self.parse_api_response(data)
                ids = self.actions2ids(actions)
            except Exception as error:
                last_error = error
                self.recorder.http_attempt(call_id, attempt, started_at,
                    status_code=getattr(response, "status_code", None), response=data,
                    response_text=getattr(response, "text", None) if data is None else None,
                    error=str(error), duration_s=time.monotonic() - start)
                if attempt < self.retry:
                    time.sleep(1.0)
                continue
            self.recorder.http_attempt(call_id, attempt, started_at,
                status_code=response.status_code, response=data, duration_s=time.monotonic() - start)
            names = [{0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"}[a] for a in ids]
            all_names = [self.normalize_action(a) for a in actions if self.normalize_action(a)]
            valid = any(self.normalize_action(a) for a in actions)
            self.recorder.finish_call(call_id, data, all_names, reason, method,
                status="completed" if valid else "parse_error", output_actions=actions, executable_actions=names)
            return data, ids, reason, method
        data = {"error": str(last_error)}
        self.recorder.finish_call(call_id, data, [], "", "api_error", status="api_error", executable_actions=["STOP"])
        return data, [0], "", "api_error"

    def execute_turn(self, turn):
        labels = [{"slot_id": s.slot_id, "label": s.label} for s in turn.images]
        messages = [{"role": "user", "content": turn.to_api_content(self.rgb2base64)}]
        data, ids, reason, method = self.execute_messages(messages, turn.step_id, image_labels=labels)
        turn.raw_response, turn.action_ids = data, ids
        turn.reason, turn.parse_method = reason, method
        call = self.recorder.calls[self.last_call_id]
        call["extra"] = getattr(turn, "extra", None) or {}
        self.recorder._write_call(call)
        return turn

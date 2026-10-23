"""Thread-safe human handoff and durable records; no Habitat dependencies."""
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import threading
import time
import uuid

from topics.manual_prompt.resume import atomic_json, atomic_text


class ManualAbort(KeyboardInterrupt):
    """Human cancellation must bypass the shared evaluator's API-error fallback."""


class Conflict(ValueError):
    pass


def timestamp():
    return datetime.now().astimezone().isoformat()


def image_url(jpeg):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii") if jpeg else None


class ManualController:
    def __init__(self, branch, output_path):
        self.condition = threading.Condition()
        self.branch = branch
        self.output_path = str(Path(output_path).resolve())
        self.cancelled = False
        self.stop_requested = False
        self.closed = threading.Event()
        self.folder = None
        self.submission = None
        self.preview_builder = None
        self.jpeg = None
        self.wait_started = None
        self.state = {"phase": "starting", "branch": branch, "output_path": self.output_path,
                      "request_id": None, "image": None, "result": None,
                      "previous_reply": None, "can_next": False}

    def snapshot(self):
        with self.condition:
            return json.loads(json.dumps(self.state, ensure_ascii=False))

    def check_cancelled(self):
        if self.cancelled:
            raise ManualAbort("人工暂停退出")

    def _event(self, event, **fields):
        if self.folder is None:
            return
        entry = {"event": event, "time": timestamp(), "branch": self.branch,
                 "episode_id": self.state.get("episode_id"),
                 "repeat": self.state.get("repeat"), **fields}
        self._append(self.folder / "manual_events.jsonl", entry)

    @staticmethod
    def _append(path, entry):
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def begin_episode(self, folder, scene_id, episode_id, repeat, original, max_actions):
        with self.condition:
            self.check_cancelled()
            self.folder = Path(folder)
            self.folder.mkdir(parents=True, exist_ok=True)
            self.submission = None
            self.stop_requested = False
            self.state.update(phase="preparing", scene_id=scene_id, episode_id=episode_id,
                              repeat=repeat, original_instruction=original,
                              previous_instruction=None, draft_instruction=original, draft_note="",
                              draft_revision=0, step=0, round=0, max_actions=max_actions,
                              request_id=None, image=None, diagnostic_image=None,
                              previous_reply=None, result=None, summary=None, can_next=False,
                              action_history=[], preview="", manual_stop=None)
            self._event("episode_started", original_instruction=original)

    def choose(self, original, jpeg, history, step, preview_builder):
        with self.condition:
            self.check_cancelled()
            self.jpeg = jpeg
            self.preview_builder = preview_builder
            self.submission = None
            self.wait_started = time.monotonic()
            marker = "__MANUAL_INSTRUCTION_" + uuid.uuid4().hex + "__"
            before, after = preview_builder(marker).split(marker, 1)
            self.state.update(phase="waiting", request_id=uuid.uuid4().hex,
                              step=step, round=self.state["round"] + 1,
                              original_instruction=original, image=image_url(jpeg),
                              action_history=list(history), draft_note="", draft_revision=0,
                              preview_before=before, preview_after=after,
                              preview=preview_builder(self.state["draft_instruction"]))
            self._save_draft()
            self.condition.notify_all()
            while self.submission is None and not self.stop_requested:
                self.check_cancelled()
                self.condition.wait()
            self.check_cancelled()
            if self.stop_requested:
                return {"manual_stop": True}
            return self.submission

    def request_stop(self, request_id, note=""):
        if not isinstance(note, str) or len(note) > 10000:
            raise ValueError("备注必须是文本且不超过 10000 个字符")
        with self.condition:
            self.check_cancelled()
            if (self.state["phase"] not in {"waiting", "calling", "executing"}
                    or request_id != self.state["request_id"] or self.stop_requested):
                raise Conflict("当前 episode 不可强制停止，或页面已过期")
            request = {"requested_at": timestamp(), "step": self.state["step"],
                       "model_round": self.state["round"], "note": note,
                       "source": "manual_stop"}
            if self.jpeg:
                (self.folder / "manual_stop_view.jpg").write_bytes(self.jpeg)
                request["request_image_file"] = "manual_stop_view.jpg"
            atomic_json(self.folder / "manual_stop.json", request)
            self._event("manual_stop_requested", **request)
            self.stop_requested = True
            self.state.update(phase="stopping", manual_stop=request)
            self.condition.notify_all()

    def _waiting(self, request_id):
        self.check_cancelled()
        if self.state["phase"] != "waiting" or request_id != self.state["request_id"]:
            raise Conflict("这一轮已经提交或页面已过期，请等待当前画面刷新。")

    @staticmethod
    def _validate_text(instruction, note):
        if not isinstance(instruction, str) or not isinstance(note, str):
            raise ValueError("instruction 和备注必须是文本")
        if len(instruction) > 50000 or len(note) > 10000:
            raise ValueError("输入文本过长")

    def _save_draft(self):
        atomic_json(self.folder / "manual_state.json", {
            key: self.state.get(key) for key in
            ("request_id", "phase", "episode_id", "repeat", "step", "round",
             "draft_instruction", "draft_note", "draft_revision", "previous_instruction")
        })

    def save_draft(self, request_id, instruction, note, revision):
        self._validate_text(instruction, note)
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ValueError("草稿版本必须为整数")
        with self.condition:
            self._waiting(request_id)
            if revision <= self.state["draft_revision"]:
                return
            self.state.update(draft_instruction=instruction, draft_note=note, draft_revision=revision,
                              preview=self.preview_builder(instruction))
            self._save_draft()

    def submit(self, request_id, instruction, note):
        self._validate_text(instruction, note)
        if not instruction.strip():
            raise ValueError("instruction 不能为空")
        with self.condition:
            self._waiting(request_id)
            previous = self.state["previous_instruction"]
            turn_dir = self.folder / "steps" / f"step_{self.state['step']:03d}" / "turn"
            (turn_dir / "inputs").mkdir(parents=True, exist_ok=True)
            prompt = self.preview_builder(instruction)
            atomic_text(turn_dir / "prompt.txt", prompt)
            # These bytes are also displayed in the browser and sent to the API.
            (turn_dir / "inputs" / "api_current.jpg").write_bytes(self.jpeg)
            record = {
                "branch": self.branch, "scene_id": self.state["scene_id"],
                "episode_id": self.state["episode_id"], "repeat": self.state["repeat"],
                "step": self.state["step"], "model_round": self.state["round"],
                "request_id": request_id, "original_instruction": self.state["original_instruction"],
                "previous_instruction": previous, "instruction": instruction,
                "changed_from_previous": instruction != (previous if previous is not None else self.state["original_instruction"]),
                "changed_from_original": instruction != self.state["original_instruction"],
                "note": note, "submitted_at": timestamp(),
                "human_wait_seconds": time.monotonic() - self.wait_started,
                "image_file": str((turn_dir / "inputs/api_current.jpg").relative_to(self.folder)),
                "prompt_file": str((turn_dir / "prompt.txt").relative_to(self.folder)),
                "response_file": str((turn_dir / "response.json").relative_to(self.folder)),
            }
            self._append(self.folder / "manual_edits.jsonl", record)
            atomic_json(turn_dir / "manual_input.json", record)
            self.state.update(phase="calling", previous_instruction=instruction,
                              draft_instruction=instruction, draft_note=note, preview=prompt)
            self._save_draft()
            self.submission = record
            self.condition.notify_all()

    def response(self, turn):
        with self.condition:
            self.check_cancelled()
            names = {0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT"}
            self.state.update(phase="stopping" if self.stop_requested else "executing", previous_reply={
                "step": turn.step_id, "actions": [names.get(a, str(a)) for a in (turn.action_ids or [])],
                "reason": turn.reason, "parse_method": turn.parse_method, "raw_response": turn.raw_response,
            })
            self._event("manual_stop_action" if turn.parse_method == "manual_stop" else "model_response", step=turn.step_id,
                        actions=self.state["previous_reply"]["actions"], parse_method=turn.parse_method)

    def action_executed(self, action, total_steps):
        with self.condition:
            self.state["step"] = total_steps
            self._event("action_executed", step=total_steps - 1, action=action)

    def finish_episode(self, record, jpeg, diagnostic_jpeg, can_next):
        with self.condition:
            self.check_cancelled()
            self.state.update(phase="episode_finished", result=record, image=image_url(jpeg),
                              diagnostic_image=image_url(diagnostic_jpeg),
                              step=record["total_steps"], can_next=can_next,
                              request_id=uuid.uuid4().hex)
            self._event("episode_finished", termination_source=record["termination_source"],
                        total_steps=record["total_steps"], success=record["success"])
            self.condition.notify_all()
            while self.state["can_next"]:
                self.check_cancelled()
                self.condition.wait()

    def next_episode(self, request_id):
        with self.condition:
            self.check_cancelled()
            if self.state["phase"] != "episode_finished" or not self.state["can_next"] or request_id != self.state["request_id"]:
                raise Conflict("当前没有等待确认的下一条 episode")
            self.state.update(can_next=False, phase="preparing")
            self.condition.notify_all()

    def finished(self, summary):
        with self.condition:
            self.state.update(phase="finished", summary=summary, can_next=False)

    def interrupted(self, source, message):
        with self.condition:
            self._event("interrupted", termination_source=source, message=message,
                        step=self.state.get("step"), model_round=self.state.get("round"))
            if self.folder:
                atomic_json(self.folder / "manual_interruption.json", {
                    "termination_source": source, "message": message, "time": timestamp(),
                    "step": self.state.get("step"), "model_round": self.state.get("round"),
                })
            self.state.update(phase="interrupted", error=message, can_next=False)

    def abort(self):
        with self.condition:
            self.cancelled = True
            self.state["phase"] = "aborting"
            self.condition.notify_all()
            self.closed.set()

"""Durable intervention evidence and separately disposable web state."""
import base64
import copy
import hashlib
import io
from pathlib import Path
import re
import time
import uuid

from PIL import Image
from topics.manual_prompt.controller import ManualController, Conflict, timestamp
from topics.manual_prompt.resume import atomic_json
from topics.manual_prompt.inputs import PLUGINS, compile_input, defaults, preview, text


class StudioController(ManualController):
    def __init__(self, branch, output_path, plugin_ids=None):
        super().__init__(branch, output_path)
        self.plugin_ids = list(PLUGINS) if plugin_ids is None else plugin_ids
        if not self.plugin_ids or len(set(self.plugin_ids)) != len(self.plugin_ids) or any(k not in PLUGINS for k in self.plugin_ids):
            raise ValueError("编辑插件 ID 无效或重复")
        self.assets, self.context, self.previous_editor, self.web_folder = {}, None, None, None
        self.state.update(editor_version=3, plugins=[PLUGINS[key].manifest() for key in self.plugin_ids])

    @property
    def evidence(self):
        return self.folder / "interventions"

    def _event(self, event, **fields):
        if self.folder is not None:
            self.evidence.mkdir(parents=True, exist_ok=True)
            self._append(self.evidence / "events.jsonl", dict(event=event, time=timestamp(), branch=self.branch,
                episode_id=self.state.get("episode_id"), repeat=self.state.get("repeat"), **fields))

    def begin_episode(self, folder, scene_id, episode_id, repeat, original, max_actions):
        with self.condition:
            self.web_folder = (Path(self.output_path) / "web" / "episodes" / f"{scene_id}_{episode_id}" /
                               f"repeat_{repeat:02d}" / uuid.uuid4().hex[:12])
            self.web_folder.mkdir(parents=True, exist_ok=True)
            self.assets, self.previous_editor, self.context = {}, None, None
            super().begin_episode(folder, scene_id, episode_id, repeat, original, max_actions)
            self.state.update(assets=[], editor=None, preview_messages=[], draft_note="", editor_version=3, replay=None)

    def observe(self, step, path):
        with self.condition:
            asset_id, path = f"step_{step:03d}", Path(path)
            self.assets[asset_id] = dict(id=asset_id, path=path, mime_type="image/jpeg", step=step,
                source_kind="observation", sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            self._publish_assets()

    def _publish_assets(self):
        self.state["assets"] = [{k:v for k,v in asset.items() if k != "path"} for asset in self.assets.values()]
        atomic_json(self.web_folder / "assets.json", self.state["assets"])

    def asset_bytes(self, asset_id):
        asset = self.assets.get(asset_id)
        if asset is None:
            raise ValueError("未知图片")
        return asset["path"].read_bytes(), asset["mime_type"]

    def asset_url(self, asset_id):
        data, mime = self.asset_bytes(asset_id)
        return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")

    def choose_input(self, original, jpeg, history, step, template):
        with self.condition:
            self.check_cancelled()
            self.jpeg = jpeg
            previous_step = self.context["step"] if self.context else None
            self.context = dict(instruction=original, history=list(history), step=step, template=template,
                current_asset=f"step_{step:03d}", assets=self.assets, image_url=self.asset_url)
            editor = defaults(self.context)
            if self.previous_editor is not None:
                old = copy.deepcopy(self.previous_editor)
                for key in editor:
                    if key != "images":
                        editor[key] = old.get(key, editor[key])
                editor["images"]["items"] = [
                    dict(asset_id=f"step_{step:03d}", description="Current first-person observation.")
                    if (item["asset_id"] != f"step_{step:03d}" and (item["asset_id"] == self.state.get("current_asset")
                        or (self.assets[item["asset_id"]].get("follow_current") and previous_step is not None))) else item
                    for item in old["images"]["items"] if item["asset_id"] in self.assets]
            self.submission, self.wait_started = None, time.monotonic()
            self.state.update(phase="waiting", request_id=uuid.uuid4().hex, step=step,
                current_asset=f"step_{step:03d}", original_instruction=original, image=self.asset_url(f"step_{step:03d}"),
                action_history=list(history), editor=editor, baseline_editor=defaults(self.context),
                draft_note="", draft_revision=0, preview_messages=preview(compile_input(editor, self.context)))
            self._save_draft()
            self.condition.notify_all()
            while self.submission is None and not self.stop_requested:
                self.check_cancelled()
                self.condition.wait()
            self.check_cancelled()
            return {"manual_stop": True} if self.stop_requested else self.submission

    def _save_draft(self):
        atomic_json(self.web_folder / "draft.json", {k:self.state.get(k) for k in
            ("request_id", "phase", "episode_id", "repeat", "step", "round", "editor", "draft_note", "draft_revision")})
        atomic_json(self.web_folder / "preview.json", self.state.get("preview_messages", []))

    def save_editor(self, request_id, editor, note, revision):
        text(note, "备注", 10000)
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise ValueError("草稿版本必须为非负整数")
        with self.condition:
            self._waiting(request_id)
            if revision > self.state["draft_revision"]:
                compiled = compile_input(editor, self.context)
                self.state.update(editor=copy.deepcopy(editor), draft_note=note, draft_revision=revision,
                                  preview_messages=preview(compiled))
                self._save_draft()
            return self.state["preview_messages"]

    def submit_editor(self, request_id, editor, note):
        text(note, "备注", 10000)
        with self.condition:
            self._waiting(request_id)
            compiled = compile_input(editor, self.context)
            previous = self.previous_editor or defaults(self.context)
            record = dict(id=request_id, branch=self.branch, scene_id=self.state["scene_id"],
                episode_id=self.state["episode_id"], repeat=self.state["repeat"], step=self.state["step"],
                model_round=self.state["round"] + 1, submitted_at=timestamp(), original_instruction=self.state["original_instruction"],
                instruction=compiled["instruction"], instruction_used=compiled["instruction_used"],
                changed_from_previous=editor["instruction"] != previous["instruction"],
                changed_plugins=[key for key in PLUGINS if editor[key] != previous[key]],
                edited_plugins=[key for key, value in defaults(self.context).items() if editor[key] != value],
                editor=copy.deepcopy(editor), note=note, human_wait_seconds=time.monotonic() - self.wait_started)
            atomic_json(self.evidence / "submissions" / f"{request_id}.json", record)
            self._append(self.evidence / "edits.jsonl", {k:v for k,v in record.items() if k != "editor"})
            self._event("input_submitted", submission_id=request_id, step=self.state["step"])
            self.previous_editor = copy.deepcopy(editor)
            self.state.update(phase="calling", editor=copy.deepcopy(editor), draft_note=note,
                              round=record["model_round"],
                              previous_instruction=compiled["instruction"], preview_messages=preview(compiled))
            self._save_draft()
            self.submission = dict(record=record, compiled=compiled)
            self.condition.notify_all()
            return self.state["preview_messages"]

    def link_call(self, submission_id, call):
        with self.condition:
            self._append(self.evidence / "call_links.jsonl",
                         dict(submission_id=submission_id, call_id=call["id"], call_file=call["path"] + "/call.json"))

    def upload(self, request_id, data_url, name):
        text(name, "图片名称", 200)
        with self.condition:
            self._waiting(request_id)
            if not isinstance(data_url, str) or len(data_url) > 9_000_000:
                raise ValueError("图片过大（最多 6 MB）")
            match = re.fullmatch(r"data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)", data_url)
            if not match:
                raise ValueError("仅支持 JPEG / PNG / WebP")
            try:
                data = base64.b64decode(match[2], validate=True)
                with Image.open(io.BytesIO(data)) as image:
                    if image.width * image.height > 32_000_000 or image.format not in {"JPEG", "PNG", "WEBP"}:
                        raise ValueError("图片尺寸或格式无效")
                    mime = Image.MIME[image.format]
                    image.verify()
            except (OSError, ValueError) as error:
                raise ValueError("无法读取上传图片") from error
            if len(data) > 6_000_000:
                raise ValueError("图片过大（最多 6 MB）")
            asset_id = "upload_" + uuid.uuid4().hex[:16]
            path = self.web_folder / "uploads" / asset_id
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)
            self.assets[asset_id] = dict(id=asset_id, path=path, mime_type=mime, source_kind="upload",
                step=None, name=name, sha256=hashlib.sha256(data).hexdigest())
            self._publish_assets()
            return next(item for item in self.state["assets"] if item["id"] == asset_id)

    def request_stop(self, request_id, note=""):
        text(note, "备注", 10000)
        with self.condition:
            self.check_cancelled()
            if self.state["phase"] not in {"waiting", "calling", "executing"} or request_id != self.state["request_id"] or self.stop_requested:
                raise Conflict("当前 episode 不可强制停止，或页面已过期")
            request = dict(requested_at=timestamp(), step=self.state["step"], model_round=self.state["round"], note=note, source="manual_stop")
            if self.jpeg:
                (self.evidence / "stop_view.jpg").write_bytes(self.jpeg)
                request["request_image_file"] = "interventions/stop_view.jpg"
            atomic_json(self.evidence / "stop.json", request)
            self._event("manual_stop_requested", **request)
            self.stop_requested = True
            self.state.update(phase="stopping", manual_stop=request)
            self.condition.notify_all()

    def interrupted(self, source, message):
        with self.condition:
            self._event("interrupted", termination_source=source, message=message, step=self.state.get("step"))
            if self.folder:
                atomic_json(self.evidence / "interruption.json", dict(termination_source=source, message=message,
                    time=timestamp(), step=self.state.get("step"), model_round=self.state.get("round")))
            self.state.update(phase="interrupted", error=message, can_next=False)
            self.condition.notify_all()

    def finished(self, summary):
        with self.condition:
            super().finished(summary)
            self.condition.notify_all()

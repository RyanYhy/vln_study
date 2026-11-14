"""Read-only source selection and deterministic prefix replay for a new diagnostic run."""
import copy
import hashlib
import json
from pathlib import Path

import numpy as np
from tools.experiment_io.recording import jpeg_bytes

ACTIONS = {"STOP":0, "MOVE_FORWARD":1, "TURN_LEFT":2, "TURN_RIGHT":3}


def read(path):
    return json.loads(Path(path).read_text())


def inside(root, relative):
    path = (root / relative).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        raise ValueError("源记录包含越界文件路径")
    return path


class ReplaySource:
    def __init__(self, source, episode_id, step, repeat=1):
        self.source = Path(source).expanduser().resolve()
        if not isinstance(step, int) or step < 0 or step >= 100:
            raise ValueError("--replay_step 必须为 0–99，表示执行动作前的 step")
        self.step, self.repeat = step, repeat
        if (self.source / "episode.json").is_file():
            folders = [self.source]
        else:
            folders = [p.parent for p in (self.source / "episodes").glob("*/episode.json")]
            folders += [p.parent for p in (self.source / "episodes").glob("*/repeat_*/episode.json")]
        matches = [p for p in folders if int(read(p / "episode.json").get("episode_id",-1)) == episode_id
                   and int(read(p / "episode.json").get("repeat",1)) == repeat]
        if len(matches) != 1:
            raise ValueError("源跑次中未找到唯一的 episode/repeat；也可直接指定 episode 目录")
        self.folder, self.episode = matches[0], read(matches[0] / "episode.json")
        if self.episode.get("format_version") != 2:
            raise ValueError("指定 step 复跑需要 v2 原始记录，旧数据请从起点重跑")
        self.run = next((p for p in [self.folder] + list(self.folder.parents) if (p / "meta.json").is_file()), None)
        if self.run is None:
            raise ValueError("源跑次缺少 meta.json")
        self.meta = read(self.run / "meta.json")
        self.rows = []
        files = [self.run / "meta.json", self.folder / "episode.json"]
        for number in range(step + 1):
            path = self.folder / "steps" / f"step_{number:03d}"
            try:
                row = read(path / "step.json")
                (path / "observation.jpg").read_bytes()
            except (OSError, ValueError) as error:
                raise ValueError(f"源记录缺少 step {number} 的状态或观察图") from error
            if number < step and (row.get("execution_status") != "completed" or row.get("action") not in ACTIONS or row.get("action") == "STOP"):
                raise ValueError(f"源记录 step {number} 无可重放的已执行导航动作")
            if not row.get("before", {}).get("position") or not row["before"].get("rotation_wxyz"):
                raise ValueError(f"源记录 step {number} 缺少恢复核对所需的位姿")
            self.rows.append(row)
            files += [path / "step.json", path / "observation.jpg"]
        self.call_folder = None
        calls = self.folder / "steps" / f"step_{step:03d}" / "calls"
        # Use the call that actually supplied this step, if it began here; otherwise this is a new decision inside a batch.
        call_id = self.rows[-1].get("call_id")
        if call_id:
            origins = list((self.folder / "steps").glob("*/calls/" + call_id + "/call.json"))
            if len(origins) == 1:self.call_folder = origins[0].parent
        elif self.rows[-1].get("calls"):
            candidate = calls / self.rows[-1]["calls"][-1]
            if (candidate / "call.json").is_file():self.call_folder = candidate
        if self.call_folder:
            files += [p for p in self.call_folder.rglob('*') if p.is_file()]
            extra = read(self.call_folder / "call.json").get("extra", {})
            if extra.get("submission_file"):
                submission = inside(self.folder,extra["submission_file"])
                if submission.is_file():files.append(submission)
        self.hashes = {str(p.relative_to(self.run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}
        digest = hashlib.sha256(json.dumps(self.hashes,sort_keys=True).encode()).hexdigest()
        self.metadata = dict(source_run=str(self.run),source_episode=str(self.folder),source_episode_id=episode_id,
            source_repeat=repeat,start_step=step,source_sha256=digest,source_model=self.meta.get("api_model",self.meta.get("model")),
            prefix_actions=[row["action"] for row in self.rows[:-1]], diagnostic=True)

    def validate(self, args):
        destination = Path(args.output_path).resolve()
        if destination == self.run or self.run in destination.parents or destination in self.run.parents:
            raise ValueError("复跑必须使用独立输出目录，不能写入或包含源跑次")
        if self.meta.get("split") != args.eval_split:
            raise ValueError("复跑 split 必须与源跑次相同")
        config = self.run / "config_snapshot" / "habitat_source.yaml"
        expected = hashlib.sha256(config.read_bytes()).hexdigest() if config.is_file() else self.meta.get("config_sha256")
        if expected and hashlib.sha256(Path(args.habitat_config_path).read_bytes()).hexdigest() != expected:
            raise ValueError("Habitat 配置与源跑次不同，无法保证同一起点")

    def assert_unchanged(self):
        for relative, expected in self.hashes.items():
            path = inside(self.run,relative)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError("源跑次在复跑期间发生变化，请停止并重新选择源记录")

    def verify(self, step, rgb, current):
        row = self.rows[step]
        expected = row["before"]
        checks = dict(position=bool(np.allclose(current["position"],expected["position"],atol=1e-6,rtol=0)),
            rotation=bool(np.allclose(current["rotation_wxyz"],expected["rotation_wxyz"],atol=1e-6,rtol=0)),
            observation=jpeg_bytes(rgb) == (self.folder/"steps"/f"step_{step:03d}"/"observation.jpg").read_bytes(),
            metrics=current.get("metrics") == expected.get("metrics"))
        return dict(step=step,verified=all(checks.values()),checks=checks)

    def seed_editor(self, controller):
        if not self.call_folder:return
        call = read(self.call_folder / "call.json")
        extra = call.get("extra",{})
        submission_file = extra.get("submission_file")
        editor = None
        if submission_file:
            submission = inside(self.folder,submission_file)
            if submission.is_file():editor=read(submission).get("editor")
        if editor:
            seed = {key:copy.deepcopy(editor[key]) for key in ("instruction","prompt","images")}
            if seed["prompt"].get("system","").strip():
                raise ValueError("源请求包含非空 System prompt；精简版无法无损载入，请选择无 system 的源 step")
            seed["prompt"].pop("system",None)
            if "{{history}}" in seed["prompt"]["template"] and "history" in editor and not editor["history"].get("follow_actual",True):
                seed["prompt"]["template"] = seed["prompt"]["template"].replace("{{history}}",repr(call.get("input_history",[])))
        else:
            request = read(self.call_folder/"request.json")
            if any(m.get("role")=="system" and m.get("content") for m in request.get("messages",[])):
                raise ValueError("源请求包含 System prompt，精简版不做静默删减")
            messages=[m for m in request["messages"] if m.get("role")=="user"]
            content=messages[-1]["content"]
            body=content if isinstance(content,str) else next((b["text"] for b in content if b.get("type")=="text"),"")
            original=self.episode["instruction"]
            body=body.replace("Instruction: "+original,"Instruction: {{instruction}}",1)
            body=body.replace("Step: "+str(call["step"]),"Step: {{step}}",1)
            body=body.replace("Action History: "+repr(call.get("input_history",[])),"Action History: {{history}}",1)
            seed=dict(instruction={"text":original},prompt={"template":body},images={"items":[]})
        # Load exact sent images with their saved labels; observations use the newly replayed local step image.
        cards=[]
        for index,image in enumerate(call.get("images",[])):
            source_step=image.get("source_step")
            if source_step is None and image.get("slot_id")=="current":source_step=call["step"]
            asset_id=f"step_{source_step:03d}" if source_step is not None else None
            if asset_id not in controller.assets or controller.assets[asset_id]["sha256"]!=image["sha256"]:
                asset_id=f"replay_image_{index:03d}"
                source=inside(self.call_folder,image["file"])
                path=controller.web_folder/"uploads"/asset_id;path.parent.mkdir(exist_ok=True);path.write_bytes(source.read_bytes())
                controller.assets[asset_id]=dict(id=asset_id,path=path,mime_type=image["mime_type"],step=source_step,follow_current=image.get("slot_id")=="current",
                    source_kind="replay_input",name="源请求图片 "+str(index+1),sha256=image["sha256"])
            label=image.get("description") or image.get("label") or "Image from source request."
            if image.get("slot_id")=="current" and call["step"] < self.step:
                asset_id=f"step_{self.step:03d}"
            cards.append(dict(asset_id=asset_id,description=label))
        seed["images"]["items"]=cards
        controller._publish_assets()
        controller.previous_editor=seed
        controller.state["current_asset"]=f"step_{call['step']:03d}"

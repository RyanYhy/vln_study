"""Read-only adapters expose display fields, never raw API requests/responses."""
import ast
import io
import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .floor_map import SceneCache, build_layers, scene_glb


def read_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def local_file(root, relative):
    path = (Path(root) / relative).resolve()
    path.relative_to(Path(root).resolve())
    return path


class Assets:
    def __init__(self, destination):
        self.destination = Path(destination)
        self.index = 0
        self._scenes = SceneCache()
        self._floors = {}
        self._map_notice = None

    def close(self):
        self._scenes.close()

    def save(self, source, crop=None):
        source = Path(source)
        if not source.is_file():
            return None
        relative = f"assets/images/{self.index:06d}" + (".jpg" if crop else source.suffix.lower())
        self.index += 1
        path = self.destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if crop:
            with Image.open(source) as image:
                image.crop(crop).convert("RGB").save(path, quality=90)
        else:
            path.write_bytes(source.read_bytes())
        return relative

    def map_image(self, folder, info, position=None):
        if not info or not info.get("background"):
            return None
        source = local_file(folder, info["background"])
        if not source.exists():
            return None
        picture = self._floor_picture(folder, source, info, position)
        if picture is None:
            picture = self._legacy_map(folder, source, info)
        return self._store_map(picture)

    def _floor_picture(self, folder, source, info, position):
        layers = self._floor_layers(folder)
        if layers is None:
            return None
        raw = np.array(Image.open(source))
        coord = info.get("agent_map_coord")
        while isinstance(coord, list) and len(coord) == 1 and isinstance(coord[0], list):
            coord = coord[0]
        row = col = angle = None
        if coord and len(coord) >= 2:
            row, col = int(coord[0]), int(coord[1])
            angle = info.get("agent_angle")
            while isinstance(angle, list) and len(angle) == 1:
                angle = angle[0]
        height = layers.h0 if position is None or len(position) < 2 else float(position[1])
        try:
            return layers.render(raw, height, row, col, angle)
        except Exception as error:
            self._say("这一条改用原来的单层地图：" + str(error))
            return None

    def _floor_layers(self, folder):
        folder = Path(folder)
        if folder in self._floors:
            return self._floors[folder]
        episode = read_json(folder / "episode.json", {})
        glb = scene_glb(episode.get("scene_id")) if episode.get("start_position") and episode.get("goal_position") else None
        layers = None
        if glb is not None:
            try:
                layers = build_layers(folder, episode, self._scenes.pathfinder(glb))
                if layers is None:
                    self._say("有一条的楼层网格和保存的地图对不上，那一条仍用原来的单层地图。")
                else:
                    self._say("新报告的地图按楼层高度画：出发层随高度变淡，目标层的墙和连接楼梯逐渐出现。")
            except ImportError:
                self._say("当前 Python 没有 Habitat，地图仍用原来的单层上色。要用新画法，请用 habitat 环境生成报告。")
            except Exception as error:
                self._say("楼层地图没有建成，仍用原来的单层上色：" + str(error))
        self._floors[folder] = layers
        return layers

    def _say(self, text):
        if text != self._map_notice:
            self._map_notice = text
            print(text)

    def _store_map(self, image):
        relative = f"assets/images/{self.index:06d}.png"
        self.index += 1
        path = self.destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return relative

    def _legacy_map(self, folder, source, info):
        with Image.open(source) as image:
            image = image.convert("L")
            palette = [v for _ in range(256) for v in (140, 167, 172)]
            colors = {0: (250, 248, 241), 1: (205, 212, 207), 2: (57, 72, 68),
                      4: (37, 99, 235), 6: (194, 65, 53), 10: (36, 45, 43), 11: (36, 45, 43)}
            for k, color in colors.items():
                palette[k * 3:k * 3 + 3] = color
            image = image.convert("P")
            image.putpalette(palette)
            image = image.convert("RGB")
        if info.get("fog"):
            path = local_file(folder, info["fog"])
            if path.exists():
                with Image.open(path) as mask:
                    mask = mask.convert("L").point(lambda p: 255 if p else 0)
                    shaded = Image.blend(image, Image.new("RGB", image.size, "#243c38"), 0.35)
                    image = Image.composite(image, shaded, mask)
        position = info.get("agent_map_coord")
        while isinstance(position, list) and len(position) == 1 and isinstance(position[0], list):
            position = position[0]
        if position and len(position) >= 2:
            row, col = position[:2]
            draw = ImageDraw.Draw(image)
            radius = max(3, image.width // 100)
            draw.ellipse((col-radius, row-radius, col+radius, row+radius), fill="#e08b23", outline="white", width=2)
        return image


def episode_folder(run, record):
    folder = Path(run) / "episodes" / f"{record['scene_id']}_{record['episode_id']}"
    if int(read_json(Path(run) / "meta.json", {}).get("repeat", 1)) > 1:
        folder /= f"repeat_{int(record.get('repeat', 1)):02d}"
    return folder


def public_result(record):
    keys = ("scene_id", "episode_id", "repeat", "instruction", "success", "spl", "oracle_success",
            "distance_to_goal", "total_steps", "api_failures", "execution_status")
    value = {k: record[k] for k in keys if k in record}
    value.setdefault("repeat", 1)
    value.setdefault("execution_status", "completed")
    return value


def history_from_prompt(path):
    if not path.exists():
        return None
    match = re.search(r"(?m)^Action History:\s*(\[[^\n]*\])", path.read_text(encoding="utf-8"))
    if match:
        try:
            value = ast.literal_eval(match[1])
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                return value
        except (ValueError, SyntaxError):
            pass
    return None


class LegacyAdapter:
    name, version = "legacy", 1

    def load(self, run, record, assets):
        folder = episode_folder(run, record)
        original = read_json(folder / "episode_summary.json", {})
        result = dict(public_result(record), steps=[], calls=[], warnings=[])
        if not original:
            result["warnings"].append("该条记录未保存完整 episode 文件。")
            return result
        actions = original.get("actions", [])
        details = {int(d["step"]): d for d in original.get("step_details", [])}
        prior_call = None
        initial = folder / "init_rgb.jpg"
        first = folder / "steps/step_000/turn/inputs/00_current.jpg"
        rgb_size = None
        if first.exists() or initial.exists():
            with Image.open(first if first.exists() else initial) as image:
                rgb_size = image.size
        for number, action in enumerate(actions):
            step_folder = folder / "steps" / f"step_{number:03d}"
            turn_folder = step_folder / "turn"
            manifest = read_json(turn_folder / "manifest.json", {})
            detail = details.get(number, {})
            current_call = None
            if manifest:
                call_id = f"call_{len(result['calls']):04d}"
                current_call = dict(id=call_id, conversation_id=f"conversation_{len(result['calls']):04d}",
                    step=number, actions=manifest.get("parsed_actions", []), reason=manifest.get("reason") or "",
                    parse_method=manifest.get("parse_method"), input_history=history_from_prompt(turn_folder / "prompt.txt"),
                    status="api_error" if manifest.get("parse_method") == "api_error" else "completed", images=[], extensions={})
                for image in manifest.get("images", []):
                    current_call["images"].append(dict(label=image.get("label") or image.get("slot_id"),
                        src=assets.save(local_file(turn_folder, image["file"])), slot_id=image.get("slot_id"),
                        provenance="legacy_saved_input_jpeg"))
                result["calls"].append(current_call)
                prior_call = current_call
            forced_stop = number == 50 and action == "STOP" and not manifest and number not in details
            missing_call = detail.get("from_api_call") and not manifest
            call = None if forced_stop or missing_call else prior_call
            src, provenance = None, "missing"
            if current_call:
                candidate = next((i for i in current_call["images"] if i.get("slot_id") == "current"), None)
                if candidate:
                    src, provenance = candidate["src"], "legacy_saved_input_jpeg"
            frame = step_folder / "frame.jpg"
            map_src = None
            if frame.exists() and rgb_size:
                w, h = rgb_size
                if not src:
                    src = assets.save(frame, (0, 0, w, h))
                    provenance = "legacy_frame_rgb_crop"
                with Image.open(frame) as image:
                    if image.width > w:
                        map_src = assets.save(frame, (w, int(h * 0.35), image.width, h))
            source = "system" if forced_stop else "unrecorded_call" if missing_call else "model"
            if call and call["status"] == "api_error":
                source = "api_error_fallback"
            index = number - call["step"] if call else None
            result["steps"].append(dict(step=number, action=action, action_source=source,
                execution_status="completed", call_id=call["id"] if call else None,
                action_index_in_call=index, calls=[current_call["id"]] if current_call else [],
                observation=src, observation_provenance=provenance, map=map_src,
                executed_history=actions[:number], before=None, after=None))
        result["termination_reason"] = "max_steps" if actions and len(actions) == 51 and actions[-1] == "STOP" else "recorded_stop"
        result["warnings"].append("历史格式：逐步位姿未记录；输入 JPG 非实际请求图片字节的完整归档；地图是评测覆盖图。")
        return result


class V2Adapter:
    name, version = "v2", 6

    def load(self, run, record, assets):
        folder = episode_folder(run, record)
        original = read_json(folder / "episode.json", {})
        result = dict(public_result(record), steps=[], calls=[], warnings=[],
                      termination_reason=original.get("termination_reason"),
                      navigation_step_limit=original.get("navigation_step_limit"))
        if original.get("replay"):
            replay=original["replay"]
            result["replay"]={key:replay.get(key) for key in ("start_step","source_episode_id","prefix_steps","new_steps","verified","diagnostic")}
            result["replay"]["source_run"]=Path(replay["source_run"]).name
        executed = []
        for path in sorted((folder / "steps").glob("step_*/step.json")):
            row = read_json(path)
            for call_folder in sorted((path.parent / "calls").glob("call_*")):
                call = read_json(call_folder / "call.json")
                if not call:
                    result["warnings"].append("有调用未写完记录。")
                    continue
                public = {k: call.get(k) for k in ("id", "conversation_id", "step", "actions", "reason",
                          "parse_method", "status", "input_history")}
                public["images"] = [dict(label=i.get("label") or i.get("slot_id") or f"Image {i['index']}",
                    slot_id=i.get("slot_id"), src=assets.save(local_file(call_folder, i["file"])),
                    provenance="request_bytes") for i in call.get("images", [])]
                # Plugins opt into display fields explicitly; arbitrary audit extras stay private.
                public["extensions"] = call.get("extra", {}).get("viewer", {})
                result["calls"].append(public)
            before = row.get("before") or {}
            public = {k: row.get(k) for k in ("step", "action", "action_source", "call_id",
                      "action_index_in_call", "execution_status", "calls", "before", "after")}
            public.update(observation=assets.save(path.parent / row.get("observation", "observation.jpg")),
                          observation_provenance="runtime_before_action", executed_history=list(executed),
                          map=assets.map_image(folder, before.get("map"), before.get("position")))
            comparison = read_json(path.parent / "comparison.json")
            if comparison:
                exposed = {key:comparison.get(key) for key in ("version", "id", "step", "selected_call_id",
                    "selection_status", "selected_at", "selected_by", "observation_sha256")}
                exposed["candidates"] = []
                for candidate in comparison.get("candidates", []):
                    item = {key:candidate.get(key) for key in ("id", "label", "mode", "status", "actions",
                        "executable_actions", "reason", "edited_plugins", "image_count", "input_history",
                        "input_sha256", "note", "started_at", "finished_at")}
                    trial = candidate.get("trial")
                    if trial:
                        item["trial"] = {key:trial.get(key) for key in
                            ("status", "actions", "displacement_m", "collision_count", "restored", "error")}
                        if trial.get("final_observation"):
                            item["trial"]["image"] = assets.save(local_file(path.parent,
                                "trials/" + candidate["id"] + "/" + trial["final_observation"]))
                    exposed["candidates"].append(item)
                public["comparison"] = exposed
            result["steps"].append(public)
            if row.get("execution_status") == "completed":
                executed.append(row["action"])
        if not original:
            result["warnings"].append("该条记录尚未保存 episode 信息。")
        return result


ADAPTERS = {"legacy": LegacyAdapter, "v2": V2Adapter}


def register_adapter(name, adapter):
    ADAPTERS[name] = adapter

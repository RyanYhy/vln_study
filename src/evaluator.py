"""Shared Habitat evaluation loop with run_id output and ModelTurn audit."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

import cv2
import habitat
import numpy as np
import tqdm
from PIL import Image, ImageDraw, ImageFont

from habitat import Env
from habitat.config.default_structured_configs import (
    CollisionsMeasurementConfig,
    FogOfWarConfig,
    TopDownMapMeasurementConfig,
)
from habitat.utils.visualizations import maps as habitat_maps
from habitat.utils.visualizations.utils import images_to_video
from habitat_baselines.config.default import get_config as get_habitat_config

# Ensure src/ is importable when launched from topics/*/run.py
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_SRC_DIR, ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from habitat_extensions import measures  # noqa: F401  register custom metrics
from habitat_extensions import maps as vln_maps
from src.model_turn import save_turn_audit

PROJECT_ROOT = _PROJECT_ROOT


def build_arg_parser(topic_name: str = "baseline") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=f"VLN topic: {topic_name}")
    parser.add_argument("--habitat_config_path", default="config/vln_r2r.yaml")
    parser.add_argument("--eval_split", default="val_unseen")
    parser.add_argument(
        "--output_path", default="",
        help="Leave empty to auto-create topics/<topic>/results/<run_id>/",
    )
    parser.add_argument("--tag", default="", help="Optional run tag appended to run_id")
    parser.add_argument(
        "--output_tier", default="standard",
        choices=["standard", "video", "minimal"],
        help="standard: frames + turn audit (+ mp4 if --save_video); "
             "video: same and force mp4; minimal: metrics only",
    )
    parser.add_argument(
        "--api_model", default=os.environ.get("API_MODEL", "qwen3-vl-plus"),
    )
    parser.add_argument(
        "--api_url",
        default=os.environ.get(
            "API_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        ),
    )
    parser.add_argument("--api_key", default=os.environ.get("API_KEY", ""))
    parser.add_argument("--api_timeout", type=int, default=120)
    parser.add_argument("--api_retry", type=int, default=2)
    parser.add_argument("--api_max_actions", type=int, default=2)
    parser.add_argument("--api_history_len", type=int, default=10)
    parser.add_argument("--max_episodes", type=int, default=1)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument(
        "--episode_ids", type=str, default="",
        help="Episode ids: comma list and/or ranges, e.g. '1,3,7' or '1-10' or '1-5,8,12-14'",
    )
    parser.add_argument(
        "--episode_range", nargs=2, type=int, metavar=("FROM", "TO"),
        help="Inclusive id range, e.g. --episode_range 1 10 (same as --episode_ids 1-10)",
    )
    parser.add_argument(
        "--save_video", action=argparse.BooleanOptionalAction, default=True,
        help="Write navigation.mp4 from frame.jpg sequence (default: on; use --no-save_video to disable)",
    )
    parser.add_argument(
        "--chinese_font", action="store_true", default=False,
        help="Use Chinese font for text panel (spatial_cn topics)",
    )
    return parser


def parse_episode_id_spec(spec: str) -> set:
    """Parse '1,3,7' / '1-10' / '1-5,8,12-14' into a set of ints."""
    ids = set()
    if not spec:
        return ids
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            start, end = int(left.strip()), int(right.strip())
            if start > end:
                start, end = end, start
            ids.update(range(start, end + 1))
        else:
            ids.add(int(part))
    return ids


def make_run_id(tag: str = "") -> str:
    run_id = datetime.now().strftime("%Y-%m-%d_%H%M")
    if tag:
        run_id = f"{run_id}_{tag}"
    return run_id


def get_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return ""


class VLNEvaluator:
    def __init__(
        self,
        policy_cls,
        topic_name: str,
        topic_dir: str,
        args,
    ):
        self.policy_cls = policy_cls
        self.topic_name = topic_name
        self.topic_dir = topic_dir
        self.args = args
        self.split = args.eval_split
        self.env_num = 1
        self.output_path = args.output_path
        self.config_path = args.habitat_config_path
        self.output_tier = args.output_tier
        self.save_video = args.save_video or args.output_tier == "video"
        self.save_steps = args.output_tier != "minimal"
        self.max_episodes = args.max_episodes
        self.repeat = args.repeat
        self.api_history_len = args.api_history_len
        self.chinese_font = args.chinese_font

        self.episode_ids = parse_episode_id_spec(getattr(args, "episode_ids", "") or "")
        episode_range = getattr(args, "episode_range", None)
        if episode_range:
            start, end = int(episode_range[0]), int(episode_range[1])
            if start > end:
                start, end = end, start
            self.episode_ids.update(range(start, end + 1))

        self.config = get_habitat_config(self.config_path)
        with habitat.config.read_write(self.config):
            self.config.habitat.dataset.split = self.split
            self.config.habitat.task.measurements.update({
                "top_down_map": TopDownMapMeasurementConfig(
                    map_padding=3, map_resolution=1024,
                    draw_source=True, draw_border=True,
                    draw_shortest_path=True, draw_view_points=True,
                    draw_goal_positions=True, draw_goal_aabbs=True,
                    fog_of_war=FogOfWarConfig(draw=True, visibility_dist=5.0, fov=90),
                ),
                "collisions": CollisionsMeasurementConfig(),
            })

        if not args.api_url:
            raise ValueError("请提供 args.api_url")

        self.api_policy = policy_cls(
            api_url=args.api_url,
            api_key=args.api_key,
            api_model=args.api_model,
            timeout=args.api_timeout,
            max_actions=args.api_max_actions,
            retry=args.api_retry,
        )

        self.id_to_action_name = {
            0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT",
        }

    def _font_candidates(self):
        return [
            "simhei.ttf",
            os.path.join(PROJECT_ROOT, "assets", "fonts", "SourceHanSansSC-Regular.otf"),
        ]

    def _get_font(self, font_size: int):
        if self.chinese_font:
            for font_path in self._font_candidates():
                if os.path.exists(font_path):
                    try:
                        return ImageFont.truetype(font_path, font_size)
                    except Exception:
                        continue
        try:
            return ImageFont.truetype("simhei.ttf", font_size)
        except Exception:
            return ImageFont.load_default()

    @staticmethod
    def _sanitize_text(text):
        if text is None:
            return ""
        text = str(text)
        text = text.replace("—", "--").replace("–", "-")
        text = text.replace("‘", "'").replace("’", "'")
        text = text.replace(""", '"').replace(""", '"')
        return text

    def _build_frame(self, rgb, info, action_name, reason, episode_id=None, instruction=None):
        h, w = rgb.shape[:2]
        panel_w = max(int(w * 0.75), 480)
        text_h = int(h * 0.35)
        map_h = h - text_h
        text_panel = self._draw_text_panel(panel_w, text_h, action_name, reason,
                                           episode_id, instruction)
        map_panel = self._draw_map_panel(info, panel_w, map_h)
        return np.hstack([rgb, np.vstack([text_panel, map_panel])])

    def _draw_text_panel(self, w, h, action_name, reason, episode_id=None, instruction=None):
        panel = Image.new("RGB", (w, h), (0, 0, 0))
        draw = ImageDraw.Draw(panel)
        font_info = self._get_font(int(h * 0.09))
        font_action = self._get_font(int(h * 0.14))
        font_reason = self._get_font(int(h * 0.10))

        action_name = action_name or "ERROR"
        reason = reason or "ERROR: no reason returned"
        reason = self._sanitize_text(reason)
        if instruction:
            instruction = self._sanitize_text(instruction)

        line_h = int(h * 0.10)
        chars_per_line = max(w // (int(h * 0.09) // 2), 25)
        y = 4

        ep_text = f"Ep {episode_id}" if episode_id is not None else "Ep N/A"
        draw.text((6, y), ep_text, fill=(160, 160, 160), font=font_info)
        y += line_h

        if instruction:
            for line in self._wrap_text(f"Inst: {instruction}", chars_per_line)[:2]:
                draw.text((6, y), line, fill=(220, 220, 220), font=font_info)
                y += line_h

        draw.line([(6, y), (w - 6, y)], fill=(60, 60, 60), width=1)
        y += 3
        draw.text((6, y), f"Action: {action_name}", fill=(0, 255, 0), font=font_action)
        y += int(h * 0.15)
        for line in self._wrap_text(f"Reason: {reason}", chars_per_line)[:2]:
            if y > h - line_h:
                break
            draw.text((6, y), line, fill=(200, 200, 200), font=font_reason)
            y += line_h
        return np.array(panel)

    @staticmethod
    def _draw_map_panel(info, w, h):
        top_down = info.get("top_down_map")
        if top_down is None:
            return np.zeros((h, w, 3), dtype=np.uint8)
        map_data = top_down["map"]
        fog_mask = top_down.get("fog_of_war_mask")
        agent_pos_flat = np.array(top_down.get("agent_map_coord", (0, 0))).flatten()
        agent_pos = (int(agent_pos_flat[0]), int(agent_pos_flat[1]))
        agent_angle = float(np.array(top_down.get("agent_angle", 0)).flatten()[0])
        meters_per_px = top_down.get("meters_per_px", 0.01)
        map_img = vln_maps.colorize_top_down_map(map_data, fog_mask).copy()
        agent_radius = max(3, int(0.15 / meters_per_px))
        habitat_maps.draw_agent(map_img, agent_pos, agent_angle, agent_radius)
        return cv2.resize(map_img, (w, h))

    @staticmethod
    def _wrap_text(text, max_chars):
        words = text.split()
        lines, cur = [], ""
        for word in words:
            if len(cur) + len(word) + 1 <= max_chars or not cur:
                cur = cur + " " + word if cur else word
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines if lines else [text]

    def config_env(self):
        env = Env(config=self.config)
        if not self.episode_ids:
            env.episodes = env.episodes[0:self.max_episodes]
        return env

    def _write_meta(self):
        meta = {
            "run_id": os.path.basename(self.output_path.rstrip("/")),
            "topic": self.topic_name,
            "timestamp": datetime.now().isoformat(),
            "command": " ".join(sys.argv),
            "git_commit": get_git_commit(),
            "split": self.split,
            "output_tier": self.output_tier,
            "save_video": self.save_video,
            "api_model": self.args.api_model,
            "api_url": self.args.api_url,
            "api_max_actions": self.args.api_max_actions,
            "api_history_len": self.api_history_len,
            "max_episodes": self.max_episodes,
            "repeat": self.repeat,
            "episode_ids": sorted(self.episode_ids) if self.episode_ids else None,
        }
        os.makedirs(self.output_path, exist_ok=True)
        with open(os.path.join(self.output_path, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

    def _append_episode_jsonl(self, record: dict):
        path = os.path.join(self.output_path, "episodes.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _should_skip_episode(self, scene_id, episode_id, run):
        return False

    def _turn_failed(self, turn):
        return turn.parse_method == "api_error"

    def _summarize_results(self, summary):
        return summary

    def _episode_dir(self, scene_id, episode_id, run: int):
        base = os.path.join(
            self.output_path, "episodes", f"{scene_id}_{episode_id}",
        )
        if self.repeat > 1:
            return os.path.join(base, f"repeat_{run:02d}")
        return base

    def eval_action(self, idx: int = 0):
        os.makedirs(self.output_path, exist_ok=True)
        self._write_meta()
        env = self.config_env()

        scene_episode_dict = {}
        for ep in env.episodes:
            scene_episode_dict.setdefault(ep.scene_id, []).append(ep)

        sucs, spls, oss, ones = [], [], [], []
        selected_ids = {str(ep_id) for ep_id in self.episode_ids}
        total_runs = sum(
            1
            for scene, episodes in scene_episode_dict.items()
            for ep in episodes[idx::self.env_num]
            if not selected_ids or str(ep.episode_id) in selected_ids
            for run in range(1, self.repeat + 1)
            if not self._should_skip_episode(scene.split("/")[-2], ep.episode_id, run)
        )
        global_bar = tqdm.tqdm(total=total_runs, desc="总进度")

        for scene in sorted(scene_episode_dict.keys()):
            episodes = scene_episode_dict[scene]
            scene_id = scene.split("/")[-2]

            for ep in episodes[idx::self.env_num]:
                if self.episode_ids:
                    try:
                        ep_id = int(ep.episode_id)
                    except (TypeError, ValueError):
                        ep_id = ep.episode_id
                    if ep_id not in self.episode_ids:
                        continue

                episode_instruction = (
                    ep.instruction.instruction_text
                    if "objectnav" not in self.config_path else ep.object_category
                )
                episode_id = ep.episode_id

                for run in range(1, self.repeat + 1):
                    if self._should_skip_episode(scene_id, episode_id, run):
                        continue
                    print("\n" + "=" * 80, flush=True)
                    print(
                        f"Episode {episode_id} | scene={scene_id} | "
                        f"run={run}/{self.repeat}",
                        flush=True,
                    )
                    print(f"instruction: {episode_instruction}", flush=True)
                    print("=" * 80, flush=True)

                    ep_dir = self._episode_dir(scene_id, episode_id, run)
                    os.makedirs(ep_dir, exist_ok=True)

                    env.current_episode = ep
                    observations = env.reset()

                    if self.save_steps:
                        Image.fromarray(observations["rgb"]).save(
                            os.path.join(ep_dir, "init_rgb.jpg"))

                    vis_frames = []
                    step_id = 0
                    action_seq = []
                    action_history = []
                    api_failures = 0
                    step_records = []
                    current_reason = ""

                    while not env.episode_over:
                        if step_id >= 50:
                            print(f"[step {step_id}] max 50, STOP", flush=True)
                            action_history.append("STOP")
                            if self.save_steps:
                                step_dir = os.path.join(ep_dir, "steps", f"step_{step_id:03d}")
                                os.makedirs(step_dir, exist_ok=True)
                                try:
                                    frame = self._build_frame(
                                        observations["rgb"], env.get_metrics(),
                                        "STOP", "max steps reached",
                                        episode_id, episode_instruction,
                                    )
                                    if self.save_video:
                                        vis_frames.append(frame)
                                    Image.fromarray(frame).save(
                                        os.path.join(step_dir, "frame.jpg"))
                                except Exception as e:
                                    print(f"[step {step_id}] frame save error: {e}", flush=True)
                            observations = env.step(0)
                            step_id += 1
                            break

                        rgb = observations["rgb"]
                        info = env.get_metrics()
                        step_dir = None
                        if self.save_steps:
                            step_dir = os.path.join(ep_dir, "steps", f"step_{step_id:03d}")
                            os.makedirs(step_dir, exist_ok=True)

                        new_api_call = False
                        turn = None
                        if len(action_seq) == 0:
                            new_api_call = True
                            try:
                                turn = self.api_policy.predict_turn(
                                    instruction=episode_instruction,
                                    rgb=rgb,
                                    action_history=action_history[-self.api_history_len:],
                                    step_id=step_id,
                                )
                                action_seq = list(turn.action_ids or [0])
                            except Exception as e:
                                api_failures += 1
                                print(f"[step {step_id}] API error: {e}", flush=True)
                                action_seq = [0]
                                turn = None

                            if len(action_seq) == 0:
                                action_seq = [0]

                            if turn is not None:
                                if self._turn_failed(turn):
                                    api_failures += 1
                                current_reason = turn.reason or ""
                                if self.save_steps and step_dir:
                                    save_turn_audit(
                                        os.path.join(step_dir, "turn"),
                                        turn,
                                        self.id_to_action_name,
                                    )
                                print(f"[step {step_id}] reason: {current_reason}", flush=True)

                        action = action_seq.pop(0)
                        if isinstance(action, list):
                            action = action[0]
                        action = int(action)
                        action_name = self.id_to_action_name.get(action, str(action))
                        action_history.append(action_name)

                        if self.save_steps and step_dir:
                            try:
                                frame = self._build_frame(
                                    rgb, info, action_name, current_reason,
                                    episode_id, episode_instruction,
                                )
                                if self.save_video:
                                    vis_frames.append(frame)
                                Image.fromarray(frame).save(
                                    os.path.join(step_dir, "frame.jpg"))
                            except Exception as e:
                                print(f"[step {step_id}] frame save error: {e}", flush=True)

                        record = {
                            "step": step_id,
                            "action": action_name,
                            "from_api_call": new_api_call,
                        }
                        if new_api_call:
                            record["reason"] = current_reason
                            record["actions_batch"] = list(action_seq)
                        step_records.append(record)

                        print(f"[step {step_id}] exec: {action_name}", flush=True)
                        observations = env.step(action)
                        step_id += 1

                    metrics = env.get_metrics()
                    if self.save_video and vis_frames:
                        try:
                            images_to_video(vis_frames, ep_dir, "navigation", fps=6, quality=9)
                            print(f"[video] saved {os.path.join(ep_dir, 'navigation.mp4')} "
                                  f"({len(vis_frames)} frames)", flush=True)
                        except Exception as e:
                            print(f"[video] failed to write navigation.mp4: {e}", flush=True)
                    elif self.save_video and not vis_frames:
                        print("[video] skipped: no frames collected", flush=True)

                    success = metrics.get("success", 0)
                    spl = metrics.get("spl", 0)
                    os_ = metrics.get("oracle_success", 0)
                    ne = metrics.get("distance_to_goal", 0)
                    sucs.append(success)
                    spls.append(spl)
                    oss.append(os_)
                    ones.append(ne)

                    episode_summary = {
                        "scene_id": scene_id,
                        "episode_id": episode_id,
                        "repeat": run,
                        "instruction": episode_instruction,
                        "success": success,
                        "spl": spl,
                        "oracle_success": os_,
                        "distance_to_goal": ne,
                        "total_steps": step_id,
                        "api_failures": api_failures,
                        "actions": action_history,
                    }

                    if self.save_steps:
                        with open(os.path.join(ep_dir, "episode_summary.json"), "w",
                                  encoding="utf-8") as f:
                            json.dump({
                                **episode_summary,
                                "start_position": ep.start_position,
                                "goal_position": ep.goals[0].position,
                                "geodesic_distance": ep.info.get("geodesic_distance"),
                                "step_details": step_records,
                            }, f, ensure_ascii=False, indent=2)

                    self._append_episode_jsonl(episode_summary)
                    print(
                        f"结果: succ={success} spl={spl} os={os_} "
                        f"dist={ne:.2f}m steps={step_id}",
                        flush=True,
                    )
                    global_bar.update(1)

        env.close()
        total = len(sucs)
        summary_all = {
            "split": self.split,
            "topic": self.topic_name,
            "episodes_completed": total,
            "success_rate": sum(sucs) / total if total > 0 else 0,
            "avg_spl": sum(spls) / total if total > 0 else 0,
            "avg_oracle_success": sum(oss) / total if total > 0 else 0,
            "avg_distance_to_goal": sum(ones) / total if total > 0 else 0,
        }
        summary_all = self._summarize_results(summary_all)
        with open(os.path.join(self.output_path, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary_all, f, ensure_ascii=False, indent=2)

        print("\n" + json.dumps(summary_all, ensure_ascii=False, indent=2))
        return summary_all

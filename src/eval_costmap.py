"""
eval_costmap.py — costmap 实验（RGB + 局部可通行图）
每个 step 保存: RGB 图像 / prompt 文本 / API 返回 (action + reason)
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tqdm
import json
import numpy as np
import traceback
import habitat
import argparse
import cv2

from PIL import Image, ImageDraw, ImageFont
from omegaconf import OmegaConf
from api.costmap import ApiVLNPolicy
from api.dotenv_util import load_project_env

load_project_env()

from habitat import Env
from habitat_extensions import measures
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat.utils.visualizations.utils import images_to_video
from habitat.utils.visualizations import maps as habitat_maps
from habitat_extensions import maps as vln_maps
from habitat.config.default_structured_configs import (
    CollisionsMeasurementConfig,
    FogOfWarConfig,
    TopDownMapMeasurementConfig,
)


class VLNEvaluatorTest:

    def __init__(self, config_path, split="val_unseen", env_num=1,
                 output_path=None, args=None):
        self.args = args
        self.split = split
        self.env_num = env_num
        self.output_path = output_path
        self.config_path = config_path
        self.save_video = args.save_video
        self.max_episodes = args.max_episodes
        self.repeat = args.repeat
        self.episode_ids = set()
        if getattr(args, "episode_ids", ""):
            self.episode_ids = set(int(x.strip()) for x in args.episode_ids.split(",") if x.strip())

        self.config = get_habitat_config(config_path)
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

        self.api_policy = ApiVLNPolicy(
            api_url=args.api_url, api_key=args.api_key, api_model=args.api_model,
            timeout=args.api_timeout, max_actions=args.api_max_actions,
            retry=args.api_retry,
        )
        self.api_history_len = args.api_history_len

        self.id_to_action_name = {
            0: "STOP", 1: "MOVE_FORWARD", 2: "TURN_LEFT", 3: "TURN_RIGHT",
        }

    # ─── 生成局部 costmap（agent 周围 10m，无最短路径）───
    @staticmethod
    def _generate_costmap(sim):
        """生成 agent 周围 10m×10m 的可通行区域地图，200×200 像素
        白色=墙壁，灰色=可通行地面，三角形=agent 位置+朝向"""
        from habitat_extensions.maps import get_top_down_map
        from habitat.utils.visualizations import maps as hmaps
        from habitat.utils.geometry_utils import quaternion_rotate_vector

        agent_state = sim.get_agent(0).get_state()
        pos = agent_state.position

        meters_per_pixel = 0.05     # 10m / 200px
        half_size = 5.0
        half_px = int(half_size / meters_per_pixel)

        td_map = get_top_down_map(sim, map_resolution=2048,
                                  meters_per_pixel=meters_per_pixel)
        a_x, a_y = hmaps.to_grid(pos[2], pos[0], td_map.shape[:2], sim)

        h, w = td_map.shape
        x1 = max(0, a_x - half_px)
        x2 = min(h, a_x + half_px)
        y1 = max(0, a_y - half_px)
        y2 = min(w, a_y + half_px)
        cropped = td_map[x1:x2, y1:y2]

        # 上色：0=墙(白), 1=地面(灰)
        out_h, out_w = 200, 200
        result = np.full((out_h, out_w, 3), 0, dtype=np.uint8)
        scaled = cv2.resize(
            cropped.astype(np.uint8),
            (out_w, out_h), interpolation=cv2.INTER_NEAREST
        )
        result[scaled == 0] = [255, 255, 255]   # 墙
        result[scaled == 1] = [150, 150, 150]   # 地面

        # 视场锥表示 agent 朝向
        cx, cy = out_w // 2, out_h // 2
        forward = quaternion_rotate_vector(
            agent_state.rotation, np.array([0, 0, -1])
        )
        angle = np.arctan2(forward[0], -forward[2])  # 地图坐标系 0°=向上

        fov_deg = 79  # 和传感器配置一致
        cone_len = int(1.5 / meters_per_pixel)  # 1.5m 长度

        # 画扇形
        overlay = result.copy()
        angles_deg = np.linspace(
            np.rad2deg(angle) - fov_deg / 2,
            np.rad2deg(angle) + fov_deg / 2, 20
        )
        pts = [(cx, cy)]
        for a in angles_deg:
            r = np.deg2rad(a)
            pts.append((
                int(cx + cone_len * np.sin(r)),
                int(cy - cone_len * np.cos(r))
            ))
        cv2.fillPoly(overlay, [np.array(pts)], (255, 0, 0))
        # 半透明叠加
        alpha = 0.35
        result = cv2.addWeighted(overlay, alpha, result, 1 - alpha, 0)

        # 小蓝点标记 agent 中心
        cv2.circle(result, (cx, cy), 1, (0, 0, 255), -1)

        return result

    # ─── 自定义视频帧：RGB + 文字面板 + 地图 ───
    def _build_frame(self, rgb, info, action_name, reason,
                     episode_id=None, instruction=None):
        """拼接: RGB(左) | 文字面板(右上) + 地图(右下)"""
        h, w = rgb.shape[:2]
        panel_w = max(int(w * 0.75), 480)
        text_h = int(h * 0.35)            # 文字面板占 35%
        map_h = h - text_h                 # 地图占 65%

        text_panel = self._draw_text_panel(panel_w, text_h, action_name, reason,
                                           episode_id, instruction)
        map_panel = self._draw_map_panel(info, panel_w, map_h)
        right_panel = np.vstack([text_panel, map_panel])
        return np.hstack([rgb, right_panel])

    def _draw_text_panel(self, w, h, action_name, reason,
                         episode_id=None, instruction=None):
        """黑底 + episode/instruction + action + reason"""
        panel = Image.new("RGB", (w, h), (0, 0, 0))
        draw = ImageDraw.Draw(panel)

        try:
            font_info = ImageFont.truetype("simhei.ttf", int(h * 0.09))
            font_action = ImageFont.truetype("simhei.ttf", int(h * 0.14))
            font_reason = ImageFont.truetype("simhei.ttf", int(h * 0.10))
        except Exception:
            font_info = font_action = font_reason = ImageFont.load_default()

        if not action_name:
            action_name = "ERROR"
        if not reason:
            reason = "ERROR: no reason returned"
        # 清理特殊 Unicode 字符，避免 PIL 字体编码报错
        reason = reason.replace('—', '--').replace('–', '-').replace('‘', "'").replace('’', "'").replace('“', '"').replace('”', '"')
        if instruction:
            instruction = instruction.replace('—', '--').replace('–', '-')

        line_h = int(h * 0.10)
        chars_per_line = max(w // (int(h * 0.09) // 2), 25)
        y = 4

        # ── 第 1 行: Episode ID ──
        ep_text = f"Ep {episode_id}" if episode_id is not None else "Ep N/A"
        draw.text((6, y), ep_text, fill=(160, 160, 160), font=font_info)
        y += line_h

        # ── 第 2-3 行: Instruction ──
        if instruction:
            inst_lines = self._wrap_text(f"Inst: {instruction}", chars_per_line)
            for line in inst_lines[:2]:
                draw.text((6, y), line, fill=(220, 220, 220), font=font_info)
                y += line_h

        # ── 分隔线 ──
        draw.line([(6, y), (w - 6, y)], fill=(60, 60, 60), width=1)
        y += 3

        # ── Action ──
        draw.text((6, y), f"Action: {action_name}", fill=(0, 255, 0), font=font_action)
        y += int(h * 0.15)

        # ── Reason ──
        reason_lines = self._wrap_text(f"Reason: {reason}", chars_per_line)
        for line in reason_lines[:2]:
            if y > h - line_h:
                break
            draw.text((6, y), line, fill=(200, 200, 200), font=font_reason)
            y += line_h

        return np.array(panel)

    @staticmethod
    def _draw_map_panel(info, w, h):
        """从 info 取地图，上色，缩放"""
        top_down = info.get("top_down_map")
        if top_down is None:
            return np.zeros((h, w, 3), dtype=np.uint8)

        map_data = top_down["map"]
        fog_mask = top_down.get("fog_of_war_mask")
        agent_pos_raw = top_down.get("agent_map_coord", (0, 0))
        # 安全展平为两个 int
        agent_pos_flat = np.array(agent_pos_raw).flatten()
        agent_pos = (int(agent_pos_flat[0]), int(agent_pos_flat[1]))
        agent_angle_raw = top_down.get("agent_angle", 0)
        agent_angle = float(np.array(agent_angle_raw).flatten()[0])
        meters_per_px = top_down.get("meters_per_px", 0.01)

        # 上色 + 战争迷雾
        map_img = vln_maps.colorize_top_down_map(map_data, fog_mask)
        map_img = map_img.copy()  # 避免修改原图

        # 画 agent
        agent_radius = max(3, int(0.15 / meters_per_px))
        habitat_maps.draw_agent(map_img, agent_pos, agent_angle, agent_radius)

        map_img = cv2.resize(map_img, (w, h))
        return map_img

    @staticmethod
    def _wrap_text(text, max_chars):
        """简单等宽换行"""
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

    def load_done_results(self):
        done_res = []
        sucs, spls, oss, ones = [], [], [], []
        result_path = os.path.join(self.output_path, "result.json")
        if not os.path.exists(result_path):
            return done_res, sucs, spls, oss, ones
        with open(result_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    res = json.loads(line)
                except Exception:
                    continue
                if "episode_id" not in res:
                    continue
                done_res.append([res.get("scene_id"), res.get("episode_id"),
                                 res.get("episode_instruction")])
                sucs.append(res.get("success", 0))
                spls.append(res.get("spl", 0))
                oss.append(res.get("os", 0))
                ones.append(res.get("ne", 0))
        return done_res, sucs, spls, oss, ones

    def save_episode_result(self, scene_id, episode_id, episode_instruction,
                            metrics, step_id, action_history, api_failures, run):
        result = {
            "scene_id": scene_id, "episode_id": episode_id, "run": run,
            "success": metrics.get("success", 0),
            "spl": metrics.get("spl", 0),
            "os": metrics.get("oracle_success", 0),
            "ne": metrics.get("distance_to_goal", 0),
            "steps": step_id, "api_failures": api_failures,
            "episode_instruction": episode_instruction,
            "actions": action_history,
        }
        os.makedirs(self.output_path, exist_ok=True)
        with open(os.path.join(self.output_path, "result.json"), "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")

    def eval_action(self, idx):
        os.makedirs(self.output_path, exist_ok=True)
        env = self.config_env()

        scene_episode_dict = {}
        for ep in env.episodes:
            scene_episode_dict.setdefault(ep.scene_id, []).append(ep)

        sucs, spls, oss, ones = [], [], [], []
        done_res, old_sucs, old_spls, old_oss, old_ones = self.load_done_results()
        sucs.extend(old_sucs); spls.extend(old_spls)
        oss.extend(old_oss); ones.extend(old_ones)

        total_runs = sum(len(v) for v in scene_episode_dict.values()) * self.repeat
        global_bar = tqdm.tqdm(total=total_runs, desc="总进度")

        for scene in sorted(scene_episode_dict.keys()):
            episodes = scene_episode_dict[scene]
            scene_id = scene.split('/')[-2]

            for ep in episodes[idx::self.env_num]:
                # 按 episode_id 筛选
                if self.episode_ids and ep.episode_id not in self.episode_ids:
                    continue

                episode_instruction = (
                    ep.instruction.instruction_text
                    if 'objectnav' not in self.config_path else ep.object_category
                )
                episode_id = ep.episode_id

                # ─── 重复跑 ───
                for run in range(1, self.repeat + 1):
                    print("\n" + "=" * 80, flush=True)
                    print(f"Episode {episode_id} | scene={scene_id} | "
                          f"run={run}/{self.repeat}", flush=True)
                    print(f"instruction: {episode_instruction}", flush=True)
                    print("=" * 80, flush=True)

                    ep_dir = os.path.join(self.output_path, "episodes",
                                          f"{scene_id}_{episode_id}",
                                          f"run_{run:02d}")
                    os.makedirs(ep_dir, exist_ok=True)

                    # 重置
                    env.current_episode = ep
                    observations = env.reset()

                    Image.fromarray(observations["rgb"]).save(
                        os.path.join(ep_dir, "init_rgb.jpg"))

                    vis_frames = []
                    step_id = 0
                    action_seq = []
                    action_history = []
                    api_failures = 0
                    step_records = []
                    current_reason = ""  # 最近一次 API 返回的 reason

                    # 导航循环
                    while not env.episode_over:
                        if step_id >= 50:
                            print(f"[step {step_id}] max 50, STOP", flush=True)
                            action_history.append("STOP")
                            if self.save_video:
                                step_dir = os.path.join(ep_dir, f"step_{step_id:03d}")
                                os.makedirs(step_dir, exist_ok=True)
                                try:
                                    frame = self._build_frame(
                                        observations["rgb"], env.get_metrics(),
                                        "STOP", "max steps reached",
                                        episode_id, episode_instruction)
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
                        sim = env._sim

                        # 每步都建目录
                        step_dir = os.path.join(ep_dir, f"step_{step_id:03d}")
                        os.makedirs(step_dir, exist_ok=True)

                        # 调 API
                        new_api_call = False
                        if len(action_seq) == 0:
                            new_api_call = True
                            try:
                                costmap = self._generate_costmap(sim)
                                action_seq, reason, prompt_text, raw_response, parse_method = \
                                    self.api_policy.predict(
                                        instruction=episode_instruction,
                                        rgb=rgb,
                                        action_history=action_history[-self.api_history_len:],
                                        step_id=step_id,
                                        costmap=costmap,
                                    )
                            except Exception as e:
                                api_failures += 1
                                print(f"[step {step_id}] API error: {e}", flush=True)
                                prompt_text = ""
                                reason = ""
                                raw_response = {"error": str(e)}
                                action_seq = [0]

                            if len(action_seq) == 0:
                                reason = reason or "WARNING: empty action list"
                                action_seq = [0]

                            current_reason = reason

                            # API 调用时保存输入输出
                            Image.fromarray(rgb).save(os.path.join(step_dir, "rgb.jpg"))
                            Image.fromarray(costmap).save(os.path.join(step_dir, "costmap.jpg"))
                            with open(os.path.join(step_dir, "prompt.txt"), "w") as f:
                                f.write(prompt_text)
                            with open(os.path.join(step_dir, "response.json"), "w") as f:
                                json.dump({
                                    "step": step_id, "action_ids": list(action_seq),
                                    "reason": reason, "parse_method": parse_method,
                                    "raw_response": raw_response,
                                }, f, ensure_ascii=False, indent=2)

                            print(f"[step {step_id}] reason: {reason}", flush=True)

                        # 执行动作 — 每一步都记录
                        action = action_seq.pop(0)
                        if isinstance(action, list):
                            action = action[0]
                        action = int(action)
                        action_name = self.id_to_action_name.get(action, str(action))
                        action_history.append(action_name)

                        # 生成帧（在执行前，用当前画面 + 即将执行的动作）
                        if self.save_video:
                            try:
                                frame = self._build_frame(
                                    rgb, info, action_name, current_reason,
                                    episode_id, episode_instruction)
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

                    # Episode 结束
                    metrics = env.get_metrics()

                    if self.save_video and vis_frames:
                        try:
                            images_to_video(vis_frames, ep_dir, "navigation",
                                            fps=6, quality=9)
                        except Exception:
                            pass

                    success = metrics.get("success", 0)
                    spl = metrics.get("spl", 0)
                    os_ = metrics.get("oracle_success", 0)
                    ne = metrics.get("distance_to_goal", 0)
                    sucs.append(success); spls.append(spl)
                    oss.append(os_); ones.append(ne)

                    # Episode summary
                    with open(os.path.join(ep_dir, "summary.json"), "w") as f:
                        json.dump({
                            "scene_id": scene_id, "episode_id": episode_id,
                            "run": run,
                            "instruction": episode_instruction,
                            "start_position": ep.start_position,
                            "goal_position": ep.goals[0].position,
                            "geodesic_distance": ep.info.get("geodesic_distance"),
                            "result": {
                                "success": success, "spl": spl,
                                "oracle_success": os_, "distance_to_goal": ne,
                                "total_steps": step_id, "api_failures": api_failures,
                            },
                            "full_action_history": action_history,
                            "step_details": step_records,
                        }, f, ensure_ascii=False, indent=2)

                    print(f"结果: succ={success} spl={spl} os={os_} "
                          f"dist={ne:.2f}m steps={step_id}", flush=True)

                    self.save_episode_result(
                        scene_id, episode_id, episode_instruction,
                        metrics, step_id, action_history, api_failures, run,
                    )
                    global_bar.update(1)

        env.close()

        total = len(sucs)
        summary_all = {
            "split": self.split, "episodes_completed": total,
            "success_rate": sum(sucs) / total if total > 0 else 0,
            "avg_spl": sum(spls) / total if total > 0 else 0,
            "avg_oracle_success": sum(oss) / total if total > 0 else 0,
            "avg_distance_to_goal": sum(ones) / total if total > 0 else 0,
        }
        with open(os.path.join(self.output_path, "summary.json"), "w") as f:
            json.dump(summary_all, f, ensure_ascii=False, indent=2)

        print("\n" + json.dumps(summary_all, ensure_ascii=False, indent=2))
        return summary_all


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--habitat_config_path", default='config/vln_r2r.yaml')
    parser.add_argument("--eval_split", default='val_unseen')
    parser.add_argument("--output_path", default='./results/val_unseen/costmap')
    parser.add_argument("--api_model",
                        default=os.environ.get("API_MODEL", "qwen3-vl-plus"))
    parser.add_argument("--api_url",
                        default=os.environ.get(
                            "API_URL",
                            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"))
    parser.add_argument("--api_key",
                        default=os.environ.get("API_KEY", ""))
    parser.add_argument("--api_timeout", type=int, default=120)
    parser.add_argument("--api_retry", type=int, default=2)
    parser.add_argument("--api_max_actions", type=int, default=2,
                        help="最多执行模型返回的前几个动作")
    parser.add_argument("--api_history_len", type=int, default=10)
    parser.add_argument("--max_episodes", type=int, default=1,
                        help="最多跑几个不同的 episode")
    parser.add_argument("--repeat", type=int, default=1,
                        help="每个 episode 重复跑几次")
    parser.add_argument("--episode_ids", type=str, default="",
                        help="指定跑哪些 episode_id，逗号分隔，如 '1,3,7'。留空则按顺序取前 N 个")
    parser.add_argument("--save_video", action="store_true", default=True)
    args = parser.parse_args()

    evaluator = VLNEvaluatorTest(
        config_path=args.habitat_config_path,
        split=args.eval_split, env_num=1,
        output_path=args.output_path, args=args,
    )
    evaluator.eval_action(0)


if __name__ == "__main__":
    main()

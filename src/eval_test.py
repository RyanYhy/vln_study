"""
eval_test.py — 带完整过程记录的评估脚本，支持重复跑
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

from PIL import Image
from omegaconf import OmegaConf
from api.ApiVLNPolicy import ApiVLNPolicy

from habitat import Env
from habitat_extensions import measures
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat.utils.visualizations.utils import images_to_video, observations_to_image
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

                    # 导航循环
                    while not env.episode_over:
                        if step_id >= 50:
                            print(f"[step {step_id}] max 50, STOP", flush=True)
                            action_history.append("STOP")
                            observations = env.step(0)
                            step_id += 1
                            break

                        rgb = observations["rgb"]
                        info = env.get_metrics()

                        if self.save_video:
                            try:
                                frame = observations_to_image({"rgb": rgb}, info)
                                vis_frames.append(frame)
                            except Exception:
                                pass

                        # 调 API
                        new_api_call = False
                        if len(action_seq) == 0:
                            new_api_call = True
                            try:
                                action_seq, reason, prompt_text, raw_response, parse_method = \
                                    self.api_policy.predict(
                                        instruction=episode_instruction,
                                        rgb=rgb,
                                        action_history=action_history[-self.api_history_len:],
                                        step_id=step_id,
                                    )
                            except Exception as e:
                                api_failures += 1
                                print(f"[step {step_id}] API error: {e}", flush=True)
                                prompt_text = ""
                                reason = ""
                                raw_response = {"error": str(e)}
                                action_seq = [0]

                            if len(action_seq) == 0:
                                action_seq = [0]

                            # 保存 API 调用的输入输出
                            step_dir = os.path.join(ep_dir, f"step_{step_id:03d}")
                            os.makedirs(step_dir, exist_ok=True)
                            Image.fromarray(rgb).save(os.path.join(step_dir, "rgb.jpg"))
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

                        record = {
                            "step": step_id,
                            "action": action_name,
                            "from_api_call": new_api_call,
                        }
                        if new_api_call:
                            record["reason"] = reason
                            record["actions_batch"] = list(action_seq)  # pop 之后剩下的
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
    parser.add_argument("--output_path", default='./results/val_unseen/eval_test')
    parser.add_argument("--api_model", default="qwen3-vl-plus")
    parser.add_argument("--api_url",
                        default="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
    parser.add_argument("--api_key",
                        default="REMOVED_API_KEY")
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

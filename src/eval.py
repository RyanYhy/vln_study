import sys
import os
# 将上级目录添加到系统路径，便于导入自定义模块
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import tqdm
import torch
import json
import numpy as np
import traceback
import habitat
import argparse

from collections import OrderedDict
from PIL import Image, ImageDraw, ImageFont
from typing import Any
from rich import prompt
from omegaconf import OmegaConf
from api.ApiVLNPolicy import ApiVLNPolicy

from habitat import logger, Env
from habitat_extensions import measures
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat.config.default import get_agent_config
from habitat.utils.visualizations.utils import images_to_video, observations_to_image
from habitat.config.default_structured_configs import (
    CollisionsMeasurementConfig,
    FogOfWarConfig,
    TopDownMapMeasurementConfig,
)
#API策略类

class VLNEvaluator:
    def __init__(
            self,
            config_path: str,
            split: str = "val_unseen",
            env_num: int = 8,
            output_path: str = None,
            epoch: int = 0,
            args: argparse.Namespace = None,
    ):
        #基础配置
        self.args = args  # 命令行参数
        self.split = split  # 评估数据集分割（如val_seen/val_unseen）
        self.env_num = env_num  # 环境数量
        self.output_path = output_path  # 结果输出路径
        self.epoch = epoch  # 当前训练轮次
        self.config_path = config_path  # Habitat配置文件路径

        #GPU配置用于habitat
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

        self.save_video = args.save_video

        #加载habitat配置
        self.config = get_habitat_config(config_path)
        self.agent_config = get_agent_config(self.config.habitat.simulator)
        self.sim_sensors_config = self.config.habitat.simulator.agents.main_agent.sim_sensors

        # 修改Habitat配置（读写模式）
        with habitat.config.read_write(self.config):
            self.config.habitat.dataset.split = self.split  # 设置数据集分割
            # 更新任务测量指标（添加顶视图地图和碰撞检测）
            self.config.habitat.task.measurements.update(
                {
                    "top_down_map": TopDownMapMeasurementConfig(
                        map_padding=3,  # 地图填充
                        map_resolution=1024,  # 地图分辨率
                        draw_source=True,  # 绘制起点
                        draw_border=True,  # 绘制边界
                        draw_shortest_path=True,  # 绘制最短路径
                        draw_view_points=True,  # 绘制视角点
                        draw_goal_positions=True,  # 绘制目标位置
                        draw_goal_aabbs=True,  # 绘制目标包围盒
                        fog_of_war=FogOfWarConfig(  # 战争迷雾配置
                            draw=True,
                            visibility_dist=5.0,  # 可见距离
                            fov=90,  # 视野角
                        ),
                    ),
                    "collisions": CollisionsMeasurementConfig(),  # 碰撞测量配置
                }
            )

        print(f"config类型 = {type(self.config)}")
        print(OmegaConf.to_yaml(self.config))  # 打印配置信息

        # 提取相机参数
        self._camera_height = self.sim_sensors_config.rgb_sensor.position[1]  # 相机高度
        self._min_depth = self.sim_sensors_config.depth_sensor.min_depth  # 最小深度
        self._max_depth = self.sim_sensors_config.depth_sensor.max_depth  # 最大深度

        # 计算相机内参（视场角转弧度，计算fx/fy）
        camera_fov_rad = np.deg2rad(self.sim_sensors_config.depth_sensor.hfov)
        self._camera_fov = camera_fov_rad
        self._fx = self._fy = self.sim_sensors_config.depth_sensor.width / (2 * np.tan(camera_fov_rad / 2))

        #初始化API服务
        if not args.api_url:
            raise ValueError("请提供args.api_url 或设置 VLN_API_URL")

        self.api_policy = ApiVLNPolicy(
            api_url=args.api_url,
            api_key=args.api_key,
            api_model=args.api_model,
            timeout=args.api_timeout,
            max_actions=args.api_max_actions,
            retry=args.api_retry,
        )
        self.api_history_len = args.api_history_len
        #动作映射
        # self.actions2idx = OrderedDict({
        #     "STOP": [0],
        #     "↑": [1],
        #     "←": [2],
        #     "→": [3],
        #     "MOVE_FORWARD": [1],
        #     "TURN_LEFT": [2],
        #     "TURN_RIGHT": [3],
        # })
        self.id_to_action_name = {
            0: "STOP",
            1: "MOVE_FORWARD",
            2: "TURN_LEFT",
            3: "TURN_RIGHT",
        }
        # 把数字动作 ID 转回人类可读的字符串，用于记录 action_history（传给 VLM 的最近 10 步历史）和打印日志。

    #初始化config环境
    def config_env(self) -> Env:
        env = Env(config=self.config) # 创建 Habitat 环境，自动加载数据集里所有 episode
        # 用于调试单episode
        env.episodes = env.episodes[0:1]
        return env

    #保存每一步的图像帧
    def draw_video_frame(
        self,
        observations,
        info,
        scene_id,
        episode_id,
        episode_instruction,
    ):

        if info.get("top_down_map", None) is None:
            return None

        frame = observations_to_image({"rgb": observations["rgb"]}, info)
        frame_pil = Image.fromarray(frame)
        draw = ImageDraw.Draw(frame_pil)
        img_width, img_height = frame_pil.size

        metrics = info

        task_text = f"## Task: {episode_instruction}"
        result_text = (
            f"scene_episode ID: {scene_id}_{episode_id}\n"
            f"oracle_success = {metrics.get('oracle_success', 0):.1f}\n"
            f"distance_to_goal = {metrics.get('distance_to_goal', 0):.2f}"
        )
        full_text = f"{task_text}\n{result_text}"

        base_font_size = int(img_height * 0.04)
        margin = int(img_height * 0.015)
        line_spacing = int(base_font_size * 0.3)
        text_color = (255, 255, 255)
        bg_color = (0, 0, 0, 200)

        try:
            font = ImageFont.truetype("simhei.ttf", base_font_size)
        except Exception:
            font = ImageFont.load_default()

        max_line_width = int(img_width * 0.4)

        def wrap_text(text, font, max_width):
            lines = []
            current_line = ""

            for char in text:
                if char == "\n":
                    lines.append(current_line)
                    current_line = ""
                    continue

                test_line = current_line + char
                bbox = draw.textbbox((0, 0), test_line, font=font)

                if (bbox[2] - bbox[0]) > max_width:
                    lines.append(current_line)
                    current_line = char
                else:
                    current_line = test_line

            if current_line:
                lines.append(current_line)

            return lines

        wrapped_lines = wrap_text(full_text, font, max_line_width)

        line_height = base_font_size + line_spacing
        total_text_height = (len(wrapped_lines) * line_height) - line_spacing

        max_line_width_actual = 0
        for line in wrapped_lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            line_width = bbox[2] - bbox[0]
            max_line_width_actual = max(max_line_width_actual, line_width)

        bg_x1 = margin
        bg_y1 = margin
        bg_x2 = bg_x1 + max_line_width_actual + 2 * margin
        bg_y2 = bg_y1 + total_text_height + 2 * margin

        if bg_y2 > img_height - margin:
            bg_y2 = img_height - margin

        if bg_x2 > img_width * 0.4 + margin:
            bg_x2 = int(img_width * 0.4) + margin

        draw.rectangle([bg_x1, bg_y1, bg_x2, bg_y2], fill=bg_color)

        text_x = bg_x1 + margin
        text_y = bg_y1 + margin

        for line in wrapped_lines:
            if text_y + base_font_size > bg_y2 - margin:
                break

            draw.text((text_x, text_y), line, font=font, fill=text_color)
            text_y += line_height

        return np.array(frame_pil)

    #加载已经完成的 result.json
    def load_done_results(self):
        done_res = []
        sucs, spls, oss, ones = [], [], [], []

        result_path = os.path.join(self.output_path, "result.json")

        if not os.path.exists(result_path):
            return done_res, sucs, spls, oss, ones

        with open(result_path, "r", encoding="utf-8") as f:
            for line in f.readlines():
                line = line.strip()
                if not line:
                    continue

                try:
                    res = json.loads(line)
                except Exception:
                    # 最后一行可能是汇总 JSON，或者异常写入，跳过即可
                    continue

                if "episode_id" not in res:
                    continue

                done_res.append([
                    res.get("scene_id"),
                    res.get("episode_id"),
                    res.get("episode_instruction"),
                ])

                sucs.append(res.get("success", 0))
                spls.append(res.get("spl", 0))
                oss.append(res.get("os", 0))
                ones.append(res.get("ne", 0))

        return done_res, sucs, spls, oss, ones

    #保存单个结果
    def save_episode_result(
            self,
            scene_id,
            episode_id,
            episode_instruction,
            metrics,
            step_id,
            action_history,
            api_failures,
    ):
        """保存单个 episode 结果"""
        result = {
            "scene_id": scene_id,
            "episode_id": episode_id,
            "success": metrics.get("success", 0),
            "spl": metrics.get("spl", 0),
            "os": metrics.get("oracle_success", 0),
            "ne": metrics.get("distance_to_goal", 0),
            "steps": step_id,
            "api_failures": api_failures,
            "episode_instruction": episode_instruction,
            "actions": action_history,
        }

        os.makedirs(self.output_path, exist_ok=True)

        with open(os.path.join(self.output_path, "result.json"), "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")

    #转化为python_list
    def safe_to_list(self, value):
        if value is None:
            return None

        if hasattr(value, "detach"):
            value = value.detach().cpu().numpy()

        if hasattr(value, "tolist"):
            return value.tolist()

        if isinstance(value, (list, tuple)):
            return list(value)

        try:
            return float(value)
        except Exception:
            return str(value)

    #取出gps和compass信息
    def get_gps_compass_for_api(self, observations):
        gps_for_api = None
        compass_for_api = None

        if "gps" in observations:
            gps_for_api = self.safe_to_list(observations["gps"])

        if "compass" in observations:
            compass_for_api = self.safe_to_list(observations["compass"])
            if isinstance(compass_for_api, list) and len(compass_for_api) > 0:
                compass_for_api = compass_for_api[0]

        return gps_for_api, compass_for_api

    #核心评估函数
    def eval_action(self, idx):
        os.makedirs(self.output_path, exist_ok=True)

        #环境初始化
        env = self.config_env()

        #按照场景分组，减少渲染开销
        scene_episode_dict = {}
        for episode in env.episodes:
            if episode.scene_id not in scene_episode_dict:
                scene_episode_dict[episode.scene_id] = []
            scene_episode_dict[episode.scene_id].append(episode)

        # 存储评估指标：成功率、SPL、 oracle成功率、到目标距离
        sucs, spls, oss, ones = [], [], [], []

        #读取之前的json文件，跳过已经完成的任务
        done_res, old_sucs, old_spls, old_oss, old_ones = self.load_done_results()
        sucs.extend(old_sucs)
        spls.extend(old_spls)
        oss.extend(old_oss)
        ones.extend(old_ones)

        #遍历场景
        for scene in sorted(scene_episode_dict.keys()):
            episodes = scene_episode_dict[scene]
            scene_id = scene.split('/')[-2]#提取场景ID
            print(f"当前场景ID = {scene_id}")
            # 进度条：处理当前进程负责的episode（分布式拆分）
            process_bar = tqdm.tqdm(range(len(episodes[idx::self.env_num])), desc=f"场景 {scene_id}")
            # 遍历当前进程负责的episode
            for episode in episodes[idx::self.env_num]:
                # 获取导航指令（普通导航为文本，目标导航为物体类别）
                episode_instruction = episode.instruction.instruction_text if 'objectnav' not in self.config_path else episode.object_category
                episode_id = episode.episode_id

                print("=" * 80, flush=True)
                print("开始 episode:", flush=True)
                print("scene_id:", scene_id, flush=True)
                print("episode_id:", episode_id, flush=True)
                print("instruction:", episode_instruction, flush=True)
                print("=" * 80, flush=True)

                if [scene_id, episode_id, episode_instruction] in done_res:
                    print("该 episode 已完成，跳过。", flush=True)
                    process_bar.update(1)
                    continue

                # 设置当前episode并重置环境
                env.current_episode = episode
                observations = env.reset()

                #保存初始RGB图像用于调试
                check_dir = os.path.join(self.output_path, f"check_sim_{self.epoch}")
                os.makedirs(check_dir, exist_ok=True)
                try:
                    Image.fromarray(observations["rgb"]).save(
                        os.path.join(check_dir, f"rgb_{idx}.jpg")
                    )
                except Exception as e:
                    print(f"保存初始 RGB 失败: {e}", flush=True)

                # 若保存视频，创建目录
                if self.save_video:
                    os.makedirs(os.path.join(self.output_path, f'vis_{self.epoch}', f'{scene_id}_{episode_id}'),
                                exist_ok=True)
                vis_frames = [] #可视化帧
                step_id = 0 #步数计数器
                action_seq = [] #动作序列
                action_history = [] #历史画面
                api_failures = 0 #API调用失败的次数

                # 导航循环：直到episode结束
                while not env.episode_over:
                    if step_id >= 50:
                        print(f"[step {step_id}] reach max step 50, execute STOP.", flush=True)
                        action_history.append("STOP")
                        observations = env.step(0)
                        step_id += 1
                        break
                    rgb = observations["rgb"]  # RGB图像
                    depth = observations["depth"]  # 深度图像
                    x, y = observations["gps"]  # GPS坐标
                    camera_yaw = observations["compass"][0]  # 指南针（偏航角）
                    gps_for_api, compass_for_api = self.get_gps_compass_for_api(observations)
                    info = env.get_metrics() #可视化帧，只用于保存视频

                    #保存视频
                    if self.save_video:
                        try:
                            frame = self.draw_video_frame(
                                observations=observations,
                                info=info,
                                scene_id=scene_id,
                                episode_id=episode_id,
                                episode_instruction=episode_instruction,
                            )
                            if frame is not None:
                                vis_frames.append(frame)
                        except Exception as e:
                            print(f"生成视频帧失败: {e}", flush=True)

                    #如果没有待执行动作，则调用 API 大模型
                    if len(action_seq) == 0:
                        try:
                            action_seq, raw_api_response = self.api_policy.predict(
                                instruction=episode_instruction,
                                rgb=rgb,
                                action_history=action_history[-self.api_history_len:],
                                step_id=step_id,
                                gps=gps_for_api,
                                compass=compass_for_api,
                            )

                            print(f"[step {step_id}] API raw response: {raw_api_response}", flush=True)
                            print(f"[step {step_id}] parsed action_seq: {action_seq}", flush=True)

                        except Exception as e:
                            api_failures += 1
                            print(f"[step {step_id}] API 推理失败,STOP。错误: {e}", flush=True)
                            print(traceback.format_exc(), flush=True)
                            action_seq = [0]

                        if len(action_seq) == 0:
                            print(f"[step {step_id}] API 未返回合法动作,STOP。", flush=True)
                            action_seq = [0]

                    action = action_seq.pop(0)
                    if isinstance(action, list):
                        action = action[0]

                    action = int(action)
                    action_name = self.id_to_action_name.get(action, str(action))
                    action_history.append(action_name)

                    print(f"[step {step_id}] execute action: {action_name} ({action})", flush=True)

                    observations = env.step(action)
                    step_id += 1

                metrics = env.get_metrics()
                if self.save_video:
                    try:
                        images_to_video(
                            vis_frames,
                            os.path.join(self.output_path, f"vis_{self.epoch}"),
                            f"{scene_id}_{episode_id}",
                            fps=6,
                            quality=9,
                        )
                    except Exception as e:
                        print(f"保存视频失败: {e}", flush=True)

                vis_frames.clear()
                success = metrics.get("success", 0)
                spl = metrics.get("spl", 0)
                oracle_success = metrics.get("oracle_success", 0)
                distance_to_goal = metrics.get("distance_to_goal", 0)

                sucs.append(success)
                spls.append(spl)
                oss.append(oracle_success)
                ones.append(distance_to_goal)

                print(
                    f"场景-episode {scene_id}_{episode_id} 结果："
                    f"成功={success}, "
                    f"SPL={spl}, "
                    f"Oracle成功={oracle_success}, "
                    f"到目标距离={distance_to_goal}, "
                    f"steps={step_id}, "
                    f"api_failures={api_failures}",
                    flush=True,
                )

                self.save_episode_result(
                    scene_id=scene_id,
                    episode_id=episode_id,
                    episode_instruction=episode_instruction,
                    metrics=metrics,
                    step_id=step_id,
                    action_history=action_history,
                    api_failures=api_failures,
                )

                process_bar.update(1)

        env.close()

        return (
            torch.tensor(sucs, dtype=torch.float32).to(self.device),
            torch.tensor(spls, dtype=torch.float32).to(self.device),
            torch.tensor(oss, dtype=torch.float32).to(self.device),
            torch.tensor(ones, dtype=torch.float32).to(self.device),
            torch.tensor(len(sucs), dtype=torch.long).to(self.device),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--habitat_config_path", type=str, default='config/vln_r2r.yaml', help="Habitat配置文件路径")
    parser.add_argument("--eval_split", type=str, default='val_unseen', help="评估数据集分割")
    parser.add_argument("--output_path", type=str, default='./results/val_unseen/streamvln', help="结果输出路径")
    parser.add_argument("--api_model", type=str, default="qwen3-vl-plus", help="模型名称") # qwen3-vl-plus
    parser.add_argument("--api_url", type=str, default="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", help="模型地址")
    parser.add_argument("--api_key", type=str, default="REMOVED_API_KEY", help="api_key")
    parser.add_argument("--api_timeout", type=int, default=120)
    parser.add_argument("--api_retry", type=int, default=2)
    parser.add_argument("--api_max_actions", type=int, default=4)
    parser.add_argument("--api_history_len", type=int, default=10)

    parser.add_argument("--save_video", action="store_true", default=True)
    args = parser.parse_args()
    #print(args.eval_split)
    evaluator = VLNEvaluator(
        config_path=args.habitat_config_path,
        split=args.eval_split,
        env_num=1,
        output_path=args.output_path,
        epoch=0,
        args=args,
    )
    sucs, spls, oss, ones, ep_num = evaluator.eval_action(0)

    result_all = {
        "平均成功率": sucs.mean().item() if len(sucs) > 0 else 0,
        "平均SPL": spls.mean().item() if len(spls) > 0 else 0,
        "平均Oracle成功率": oss.mean().item() if len(oss) > 0 else 0,
        "平均到目标距离": ones.mean().item() if len(ones) > 0 else 0,
        "总episode数": int(ep_num.item()),
    }

    print(result_all)

    os.makedirs(args.output_path, exist_ok=True)
    with open(os.path.join(args.output_path, "result.json"), "a", encoding="utf-8") as f:
        f.write(json.dumps(result_all, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
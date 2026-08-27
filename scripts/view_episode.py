"""
Habitat 可视化查看器 — 键盘控制，走 YAML 配置的离散动作
W=前进  A=左转  D=右转  S=STOP  SPACE=保存当前图  N=下一个  Q=退出
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import habitat
import cv2
import numpy as np
from PIL import Image
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat_extensions import measures

MAX_STEPS = 500
SAVE_DIR = "assets/view_episode_frames"
JPEG_QUALITY = 85

ACTION_MAP = {
    ord('w'): 1,  # MOVE_FORWARD  (步长、转角由 YAML 决定)
    ord('a'): 2,  # TURN_LEFT
    ord('d'): 3,  # TURN_RIGHT
    ord('s'): 0,  # STOP
}

config = get_habitat_config("config/vln_r2r.yaml")
with habitat.config.read_write(config):
    config.habitat.dataset.split = "val_unseen"

env = habitat.Env(config=config)
episodes = list(env.episodes)

print(f"共 {len(episodes)} 个 episode")
print("W=前进  A=左转  D=右转  S=STOP  SPACE=保存当前图  N=下一个  Q=退出\n")

TARGET_EPISODE_ID = 11  # None 表示跑所有，设数字则只跑指定 episode

ep_idx = 0
while ep_idx < len(episodes):
    episode = episodes[ep_idx]

    # 按 episode_id 筛选
    if TARGET_EPISODE_ID is not None and episode.episode_id != TARGET_EPISODE_ID:
        ep_idx += 1
        continue

    env.current_episode = episode
    observations = env.reset()

    scene_id = episode.scene_id.split("/")[-2]
    instruction = episode.instruction.instruction_text

    print(f"\n=== Episode {ep_idx+1}/{len(episodes)} ===")
    print(f"场景: {scene_id}")
    print(f"指令: {instruction}")

    step = 0
    episode_over = False

    while not episode_over and step < MAX_STEPS:
        rgb_bgr = cv2.cvtColor(observations["rgb"], cv2.COLOR_RGB2BGR)

        metrics = env.get_metrics()
        dist = metrics.get("distance_to_goal", 0)

        lines = [
            f"Scene: {scene_id}  Ep: {episode.episode_id}  Step: {step}",
            f"Dist: {dist:.2f}m {'(SUCCESS!)' if dist < 3.0 else ''}",
            f"Instruction: {instruction[:80]}",
            f"W=fwd A=left D=right S=stop SPACE=save N=next Q=quit",
        ]
        for i, line in enumerate(lines):
            cv2.putText(rgb_bgr, line, (10, 22 + i * 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)

        cv2.imshow("Habitat VLN Viewer", rgb_bgr)
        key = cv2.waitKey(0) & 0xFF

        if key == ord('q'):
            env.close()
            cv2.destroyAllWindows()
            sys.exit(0)
        if key == ord('n'):
            break
        if key == ord(' '):
            os.makedirs(SAVE_DIR, exist_ok=True)
            filename = f"ep{episode.episode_id}_step{step:03d}.jpg"
            save_path = os.path.join(SAVE_DIR, filename)
            image = Image.fromarray(observations["rgb"].astype(np.uint8)).convert("RGB")
            image.save(save_path, format="JPEG", quality=JPEG_QUALITY)
            print(f"\n  saved current API image: {save_path}")
            continue

        action = ACTION_MAP.get(key, -1)
        if action < 0:
            continue

        observations = env.step(action)
        step += 1
        episode_over = env.episode_over

        names = {0: "STOP", 1: "FWD", 2: "LEFT", 3: "RIGHT"}
        print(f"\r  step {step}: {names[action]}, dist={dist:.2f}"
              + (" ←" if dist < 3.0 else ""), end="")

    if key != ord('n'):
        metrics = env.get_metrics()
        print(f"\n  Done. steps={step} succ={metrics.get('success',0)} dist={metrics.get('distance_to_goal',0):.2f}m")
        ep_idx += 1

env.close()
cv2.destroyAllWindows()

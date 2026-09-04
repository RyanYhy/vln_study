"""
测试 VLM API 单步调用，查看原始返回 JSON
用 Habitat 跑一个 episode 的第一帧作为输入
"""
import json
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import habitat
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat_extensions import measures  # 注册自定义指标（OracleSuccess等）
from api.baseline import ApiVLNPolicy
from api.dotenv_util import load_project_env

load_project_env()

# ===== 通过环境变量 / .env 配置（不要把 key 写进源码）=====
API_URL = os.environ.get(
    "API_URL",
    "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
)
API_KEY = os.environ.get("API_KEY", "")
API_MODEL = os.environ.get("API_MODEL", "qwen3-vl-plus")
# =================================================

# 1. 初始化 Habitat，取第一个 episode 的第一帧
print("初始化 Habitat 环境...")
config = get_habitat_config("config/vln_r2r.yaml")
with habitat.config.read_write(config):
    config.habitat.dataset.split = "val_unseen"

env = habitat.Env(config=config)
env.episodes = env.episodes[0:1]  # 只取第一个

episode = env.episodes[0]
env.current_episode = episode
observations = env.reset()

episode_instruction = episode.instruction.instruction_text
scene_id = episode.scene_id.split("/")[-2]
episode_id = episode.episode_id

print(f"场景: {scene_id}")
print(f"Episode: {episode_id}")
print(f"指令: {episode_instruction}")
print(f"RGB 图像尺寸: {observations['rgb'].shape}")

# 2. 初始化 API 策略
policy = ApiVLNPolicy(
    api_url=API_URL,
    api_key=API_KEY,
    api_model=API_MODEL,
    timeout=120,
    max_actions=1,
    retry=1,
)

# 3. 单步调用
print("\n" + "=" * 60)
print("发送请求...")
print("=" * 60)

action_ids, reason, raw_response = policy.predict(
    instruction=episode_instruction,
    rgb=observations["rgb"],
    action_history=[],
    step_id=0,
)

print()
print("=" * 60)
print("原始返回 JSON（格式化）:")
print("=" * 60)
print(json.dumps(raw_response, ensure_ascii=False, indent=2))

print()
print("=" * 60)
print("解析结果:")
print(f"  reason:      {reason}")
print(f"  action_ids:  {action_ids}")
print("=" * 60)

env.close()

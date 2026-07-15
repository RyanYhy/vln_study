"""
验证每个离散动作的实际物理效果
读取 agent 的 position 和 rotation，计算 step 前后的精确变化
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import numpy as np
import habitat
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat.utils.geometry_utils import quaternion_rotate_vector
from habitat_extensions import measures


def _quat_angle_diff(q1, q2):
    """计算两个四元数之间的旋转角度差（弧度）"""
    dot = abs(_quat_dot(q1, q2))
    dot = min(dot, 1.0)
    return 2.0 * np.arccos(dot)


def _quat_dot(q1, q2):
    """四元数点积"""
    if hasattr(q1, 'x'):
        return q1.x * q2.x + q1.y * q2.y + q1.z * q2.z + q1.w * q2.w
    else:
        return sum(a * b for a, b in zip(q1, q2))


config = get_habitat_config("config/vln_r2r.yaml")
with habitat.config.read_write(config):
    config.habitat.dataset.split = "val_unseen"

env = habitat.Env(config=config)
sim = env._sim
agent = sim.get_agent(0)

# 取第一个 episode 作为测试
env.episodes = env.episodes[0:1]
episode = env.episodes[0]
env.current_episode = episode
env.reset()

print(f"YAML 配置:")
print(f"  forward_step_size = {config.habitat.simulator.forward_step_size} m")
print(f"  turn_angle        = {config.habitat.simulator.turn_angle} deg")
print()

# ─── 测试 MOVE_FORWARD ───
print("=" * 60)
print("测试 MOVE_FORWARD (action=1)")
print("=" * 60)

for i in range(5):
    state_before = agent.get_state()
    pos_before = state_before.position.copy()
    rot_before = state_before.rotation

    # 计算前方方向
    forward = quaternion_rotate_vector(rot_before, np.array([0, 0, -1]))

    env.step(1)

    state_after = agent.get_state()
    pos_after = state_after.position.copy()
    rot_after = state_after.rotation

    actual_delta = np.linalg.norm(pos_after - pos_before)
    # 实际移动方向是否与朝向一致
    move_dir = pos_after - pos_before
    if actual_delta > 1e-6:
        cos_angle = np.dot(move_dir / actual_delta, forward)
    else:
        cos_angle = -1

    rot_change = _quat_angle_diff(rot_before, rot_after)
    print(f"  第{i+1}次: 位移={actual_delta:.4f}m  "
          f"与朝向夹角={np.rad2deg(np.arccos(np.clip(cos_angle,-1,1))):.1f}°  "
          f"旋转变化={np.rad2deg(rot_change):.2f}°  "
          f"{'← 撞墙!' if actual_delta < 1e-6 else ''}")

# ─── 测试 TURN_LEFT ───
print()
print("=" * 60)
print("测试 TURN_LEFT (action=2)")
print("=" * 60)

expected_angle = np.deg2rad(config.habitat.simulator.turn_angle)
for i in range(5):
    state_before = agent.get_state()
    pos_before = state_before.position.copy()
    rot_before = state_before.rotation

    env.step(2)

    state_after = agent.get_state()
    pos_after = state_after.position.copy()
    rot_after = state_after.rotation

    pos_delta = np.linalg.norm(pos_after - pos_before)
    rot_change = _quat_angle_diff(rot_before, rot_after)
    error = np.rad2deg(rot_change - expected_angle)

    print(f"  第{i+1}次: 旋转={np.rad2deg(rot_change):.4f}°  "
          f"误差={error:.4f}°  位移={pos_delta:.6f}m  "
          f"{'✅' if abs(error) < 0.1 else '❌ 偏差!'}")

# ─── 测试 TURN_RIGHT ───
print()
print("=" * 60)
print("测试 TURN_RIGHT (action=3)")
print("=" * 60)

for i in range(5):
    state_before = agent.get_state()
    pos_before = state_before.position.copy()
    rot_before = state_before.rotation

    env.step(3)

    state_after = agent.get_state()
    pos_after = state_after.position.copy()
    rot_after = state_after.rotation

    pos_delta = np.linalg.norm(pos_after - pos_before)
    rot_change = _quat_angle_diff(rot_before, rot_after)
    error = np.rad2deg(rot_change - expected_angle)

    print(f"  第{i+1}次: 旋转={np.rad2deg(rot_change):.4f}°  "
          f"误差={error:.4f}°  位移={pos_delta:.6f}m  "
          f"{'✅' if abs(error) < 0.1 else '❌ 偏差!'}")

# ─── 测试 STOP ───
print()
print("=" * 60)
print("测试 STOP (action=0)")
state_before = agent.get_state()
env.step(0)
state_after = agent.get_state()
print(f"  episode_over = {env.episode_over}")
print(f"  位移 = {np.linalg.norm(state_after.position - state_before.position):.6f}m")


env.close()
print("\n验证完成。")

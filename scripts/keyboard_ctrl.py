"""
Habitat 可视化查看器 — 双模式

按 M 切换模式:

离散模式:  每按一次键执行一个固定动作
  W=前进0.25m  A=左转15°  D=右转15°  S=STOP

连续模式:  按住键持续移动，实时速度控制
  W=前进  S=后退  A=左转  D=右转
  速度:  线速度 m/s  |  角速度 deg/s

其他按键:
  N = 下一个 episode    Q = 退出    +/- = 调速度
  R = 重置当前 episode
"""
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import habitat
import habitat_sim
import numpy as np
import cv2
import time
from habitat_baselines.config.default import get_config as get_habitat_config
from habitat.utils.geometry_utils import quaternion_rotate_vector
from habitat_extensions import measures

# ===== 连续模式速度（按键 +/- 实时调整）=====
linear_vel = 0.5        # m/s
angular_vel_deg = 60.0  # deg/s
# ===========================================

MAX_STEPS = 500

# 初始化 Habitat
config = get_habitat_config("config/vln_r2r.yaml")
with habitat.config.read_write(config):
    config.habitat.dataset.split = "val_unseen"

env = habitat.Env(config=config)
sim = env._sim           # 底层模拟器引用
agent = sim.get_agent(0) # agent 对象引用
episodes = list(env.episodes)

print(f"共 {len(episodes)} 个 episode")
print("W/A/S/D=移动  N=下一个  Q=退出  M=切换模式  +/-=调速度  R=重置\n")

# ─── 离散模式：执行一个 env.step() ───
def discrete_step(observations, key):
    actions = {ord('w'): 1, ord('a'): 2, ord('d'): 3, ord('s'): 0}
    if key in actions:
        return env.step(actions[key]), actions[key]
    return observations, -1

# ─── 连续模式：直接写 agent 状态 ───
def continuous_update(dt, pressed_keys):
    """dt: 秒, pressed_keys: 当前按下的键 set"""
    v = 0.0
    omega = 0.0
    if ord('w') in pressed_keys: v += linear_vel
    if ord('s') in pressed_keys: v -= linear_vel
    if ord('a') in pressed_keys: omega += np.deg2rad(angular_vel_deg)
    if ord('d') in pressed_keys: omega -= np.deg2rad(angular_vel_deg)

    state = agent.get_state()

    # 位置: position += forward_vector * v * dt
    forward = quaternion_rotate_vector(state.rotation, np.array([0, 0, -1]))
    state.position += forward * v * dt

    # 朝向: 绕 Y 轴旋转 omega*dt 弧度
    if omega != 0:
        rot_delta = habitat_sim.utils.common.quat_from_angle_axis(
            omega * dt, np.array([0, 1, 0])
        )
        state.rotation = rot_delta * state.rotation

    agent.set_state(state)

    # 重新渲染传感器
    obs = sim.get_sensor_observations()

    # 更新任务指标
    env._task.measurements.update_measures(
        episode=env.current_episode, task=env._task, action=0
    )

    return obs, v, omega

# ─── 显示叠加文字 ───
def render_display(observations, scene_id, episode_id, instruction, step, dist, mode_label):
    rgb_bgr = cv2.cvtColor(observations["rgb"], cv2.COLOR_RGB2BGR)
    lines = [
        f"[{mode_label}] Scene: {scene_id}  Ep: {episode_id}  Step: {step}",
        f"Dist: {dist:.2f}m {'(SUCCESS!)' if dist < 3.0 else ''}",
        f"v={linear_vel:.1f} m/s  w={angular_vel_deg:.0f} deg/s  +/-=adjust",
        f"Inst: {instruction[:80]}",
        f"W/A/S/D=move  N=next  Q=quit  M=mode  R=reset",
    ]
    for i, line in enumerate(lines):
        cv2.putText(rgb_bgr, line, (10, 22 + i * 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)
    cv2.imshow("Habitat VLN Viewer", rgb_bgr)


# ─── 主循环 ───
discrete_mode = True
ep_idx = 0
last_time = time.time()

while ep_idx < len(episodes):
    episode = episodes[ep_idx]
    env.current_episode = episode
    observations = env.reset()

    scene_id = episode.scene_id.split("/")[-2]
    instruction = episode.instruction.instruction_text

    print(f"\n=== Episode {ep_idx+1}/{len(episodes)} ===")
    print(f"场景: {scene_id}")
    print(f"指令: {instruction}")
    print(f"模式: {'离散' if discrete_mode else f'连续({linear_vel:.1f}m/s,{angular_vel_deg:.0f}deg/s)'}")
    print("-------------------------------")

    step = 0
    episode_over = False
    last_time = time.time()

    while not episode_over and step < MAX_STEPS:
        dt = time.time() - last_time
        last_time = time.time()
        if dt > 0.1:
            dt = 0.1

        # 按键读取
        if discrete_mode:
            key = cv2.waitKey(0) & 0xFF   # 阻塞等按键
        else:
            key = cv2.waitKey(1) & 0xFF   # 非阻塞轮询

        # ── 通用控制 ──
        if key == ord('q'):
            env.close()
            cv2.destroyAllWindows()
            sys.exit(0)

        if key == ord('r'):
            print("  重置当前 episode")
            break  # 跳出内循环 → 重新 reset 同一个 episode

        if key == ord('n'):
            print(f"\n  跳到下一个 episode")
            ep_idx += 1
            break

        if key == ord('m'):
            discrete_mode = not discrete_mode
            last_time = time.time()
            print(f"  切换到: {'离散' if discrete_mode else '连续'}模式")
            break

        if key == ord('+') or key == ord('='):
            linear_vel = min(linear_vel + 0.1, 3.0)
            print(f"\r  线速度: {linear_vel:.1f} m/s", end="")
        if key == ord('-'):
            linear_vel = max(linear_vel - 0.1, 0.1)
            print(f"\r  线速度: {linear_vel:.1f} m/s", end="")

        # ── 模式相关逻辑 ──
        if discrete_mode:
            # 离散模式：每按一次键执行一个固定动作
            if key in (ord('w'), ord('a'), ord('d'), ord('s')):
                observations, action = discrete_step(observations, key)
                if action >= 0:
                    step += 1
                    episode_over = env.episode_over
        else:
            # 连续模式：按住键持续移动
            pressed = set()
            if key == ord('w'): pressed.add(ord('w'))
            if key == ord('a'): pressed.add(ord('a'))
            if key == ord('s'): pressed.add(ord('s'))
            if key == ord('d'): pressed.add(ord('d'))
            observations, v, omega = continuous_update(dt, pressed)
            if v != 0 or omega != 0:
                step += 1

        # 渲染显示
        metrics = env.get_metrics()
        dist = metrics.get("distance_to_goal", 0)
        mode_label = "DISCRETE" if discrete_mode else f"CONT({linear_vel:.1f}m/s)"
        render_display(observations, scene_id, episode.episode_id,
                       instruction, step, dist, mode_label)

        # 打印状态
        action_str = ""
        if discrete_mode and key in (ord('w'), ord('a'), ord('d'), ord('s')):
            names = {ord('w'): "FWD", ord('a'): "LEFT", ord('d'): "RIGHT", ord('s'): "STOP"}
            action_str = names[key]
        elif not discrete_mode and (v != 0 or omega != 0):
            action_str = f"v={v:.1f} w={np.rad2deg(omega):.0f}"

        if action_str:
            print(f"\r  step {step}: {action_str}, dist={dist:.2f}"
                  + (" ←" if dist < 3.0 else ""), end="")

    # episode 结束
    if key not in (ord('n'), ord('m'), ord('r')):
        metrics = env.get_metrics()
        print(f"\n  Done. steps={step} succ={metrics.get('success',0)} dist={metrics.get('distance_to_goal',0):.2f}m")
        ep_idx += 1

env.close()
cv2.destroyAllWindows()
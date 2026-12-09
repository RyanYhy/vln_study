"""Handback rules for one walker leg. No simulator and no model calls."""
import math

ACTION_BUDGET = 50
LEG_ACTION_LIMIT = 10
BLOCKED_LIMIT = 3
BLOCKED_DISTANCE_M = 0.02
YAW_DIRECTION_CHANGES = 2
ZERO_ACTION_LEG_LIMIT = 3
TURNS = ("TURN_LEFT", "TURN_RIGHT")

REASON_TEXT = {
    "walker_stop": "走路模型输出 STOP，未执行",
    "blocked_forward": "连续 3 次前进的三维位移都小于 2 厘米",
    "leg_step_limit": "本段已执行 10 个动作",
    "yaw_oscillation": "连续转向且方向至少改变两次",
    "walker_call_failed": "走路模型这次调用失败",
    "planner_turn": "按 Planner 的 turn_left 或 turn_right 转了 30°",
    "planner_face_90": "按左视图转了 90°",
    "planner_face_180": "按后视图转了 180°",
    "planner_face_-90": "按右视图转了 90°",
    "planner_turn_around": "指令要求掉头，转了 180°",
    "opening": "开局，身体还没动",
    "start": "开局，身体还没动",
    "look_around": "Planner 要求看前、左、后、右（只看，不解锁大角度）",
    "stop_check": "Planner 说了 STOP，原地用四向图再确认",
    "escape_maneuver": "卡住脱困：按 ±60° 选边转了 60° 并前进一次",
    "zero_action_loop": "连续三段没有动作，停止再请求模型",
}


def displacement(before, after):
    return math.dist(tuple(float(v) for v in before), tuple(float(v) for v in after))


def yaw_oscillation(actions):
    """Trailing turn run, with no forward inside it, changed direction at least twice."""
    run = []
    for action in actions:
        if action in TURNS:
            run.append(action)
        else:
            run = []
    changes = sum(run[i] != run[i - 1] for i in range(1, len(run)))
    return changes >= YAW_DIRECTION_CHANGES


def sample_indices(count, k=4):
    """Evenly spaced indexes that always keep the first and last frame."""
    if count <= 0:
        return []
    if count <= k:
        return list(range(count))
    chosen = {0, count - 1}
    for i in range(1, k - 1):
        chosen.add(round(i * (count - 1) / (k - 1)))
    cursor = 0
    while len(chosen) < k and cursor < count:
        chosen.add(cursor)
        cursor += 1
    return sorted(chosen)[:k]


class Leg:
    def __init__(self, start_position):
        self.start = tuple(float(v) for v in start_position)
        self.end = self.start
        self.actions = []
        self.frames = []
        self.path_length = 0.0
        self.invalid_forwards = 0
        self.blocked_streak = 0
        self.walker_stop = False
        self.call_failed = False
        self.forced = None

    def add_frame(self, rgb):
        self.frames.append(rgb)

    def add_action(self, name, before, after):
        moved = displacement(before, after)
        self.path_length += moved
        self.end = tuple(float(v) for v in after)
        self.actions.append(name)
        if name == "MOVE_FORWARD" and moved < BLOCKED_DISTANCE_M:
            self.blocked_streak += 1
            self.invalid_forwards += 1
        else:
            self.blocked_streak = 0

    def reasons(self):
        found = []
        if self.forced:
            found.append(self.forced)
        if self.call_failed:
            found.append("walker_call_failed")
        if self.walker_stop:
            found.append("walker_stop")
        if self.blocked_streak >= BLOCKED_LIMIT:
            found.append("blocked_forward")
        if len(self.actions) >= LEG_ACTION_LIMIT:
            found.append("leg_step_limit")
        if yaw_oscillation(self.actions):
            found.append("yaw_oscillation")
        return found

    def status(self, end_position=None):
        end = self.end if end_position is None else tuple(float(v) for v in end_position)
        return {
            "actions": len(self.actions),
            "action_names": list(self.actions),
            "path_length_m": round(self.path_length, 2),
            "net_displacement_m": round(displacement(self.start, end), 2),
            "invalid_forwards": self.invalid_forwards,
            "reasons": self.reasons(),
            "walker_stop": self.walker_stop,
        }

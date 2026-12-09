"""Four RGB views at one pose, plus ±60° escape cameras.

Extra cameras do not move the agent or spend the step budget.
"""
import math

import numpy as np

# Same sign as Habitat TURN_LEFT, which rotates the body about +Y.
# Left is where the body looks after a 90° left turn. Back is 180°.
VIEW_ORDER = ("front", "left", "back", "right")
YAW = {
    "front": 0.0,
    "left": math.pi / 2,
    "back": math.pi,
    "right": -math.pi / 2,
}
SENSOR = {
    "front": "rgb",
    "left": "rgb_left",
    "back": "rgb_back",
    "right": "rgb_right",
}
CAPTION = {
    "front": "Front view. This is the direction the body will walk.",
    "left": "Left view. 90° to the left of the front view.",
    "back": "Back view. 180° from the front view. next_motion 180 faces this view.",
    "right": "Right view. 90° to the right of the front view.",
}
LABEL = {
    "front": "前视",
    "left": "左侧 90°",
    "back": "后视 180°",
    "right": "右侧 90°",
}

# Escape-only cameras: body stays put; planner picks left or right 60°.
ESCAPE_ORDER = ("escape_left", "escape_right")
ESCAPE_YAW = {
    "escape_left": math.pi / 3,
    "escape_right": -math.pi / 3,
}
ESCAPE_SENSOR = {
    "escape_left": "rgb_escape_left",
    "escape_right": "rgb_escape_right",
}
ESCAPE_CAPTION = {
    "escape_left": (
        "Left escape view. 60° to the left of the blocked front. "
        "Choosing left turns the body 60° this way, then one forward step."
    ),
    "escape_right": (
        "Right escape view. 60° to the right of the blocked front. "
        "Choosing right turns the body 60° this way, then one forward step."
    ),
}
ESCAPE_LABEL = {
    "escape_left": "左侧 60°（脱困）",
    "escape_right": "右侧 60°（脱困）",
}
TURN_STEPS = 2
ESCAPE_TURN_STEPS = 4  # 60° / 15°


def attach_views(config):
    """Add look_around and escape RGB sensors that match the front camera."""
    from omegaconf import OmegaConf
    from habitat.config import read_write

    with read_write(config):
        sensors = config.habitat.simulator.agents.main_agent.sim_sensors
        if "rgb_left" in sensors and "rgb_escape_left" in sensors:
            return
        base = OmegaConf.to_container(sensors.rgb_sensor, resolve=True)
        for name in VIEW_ORDER:
            if name == "front":
                continue
            if SENSOR[name] in sensors:
                continue
            node = OmegaConf.create(base)
            OmegaConf.set_struct(node, False)
            node.uuid = SENSOR[name]
            node.orientation = [0.0, float(YAW[name]), 0.0]
            sensors[SENSOR[name]] = node
        for name in ESCAPE_ORDER:
            if ESCAPE_SENSOR[name] in sensors:
                continue
            node = OmegaConf.create(base)
            OmegaConf.set_struct(node, False)
            node.uuid = ESCAPE_SENSOR[name]
            node.orientation = [0.0, float(ESCAPE_YAW[name]), 0.0]
            sensors[ESCAPE_SENSOR[name]] = node


def read_views(observation):
    missing = [name for name in VIEW_ORDER if SENSOR[name] not in observation]
    if missing:
        raise KeyError("缺少四向图传感器: " + ", ".join(missing))
    views = {name: np.array(observation[SENSOR[name]], copy=True) for name in VIEW_ORDER}
    if views["front"].shape != views["left"].shape:
        raise ValueError("四向图分辨率不一致")
    return views


def read_escape_views(observation):
    missing = [name for name in ESCAPE_ORDER if ESCAPE_SENSOR[name] not in observation]
    if missing:
        raise KeyError("缺少脱困图传感器: " + ", ".join(missing))
    views = {
        name: np.array(observation[ESCAPE_SENSOR[name]], copy=True) for name in ESCAPE_ORDER
    }
    if views["escape_left"].shape != views["escape_right"].shape:
        raise ValueError("脱困图分辨率不一致")
    return views

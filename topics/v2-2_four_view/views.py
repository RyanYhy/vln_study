"""Four RGB views at one pose. Extra cameras do not move the agent or spend the step budget."""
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
TURN_STEPS = 2


def attach_views(config):
    """Add left, back, and right RGB sensors that match the front camera."""
    from omegaconf import OmegaConf
    from habitat.config import read_write

    with read_write(config):
        sensors = config.habitat.simulator.agents.main_agent.sim_sensors
        if "rgb_left" in sensors:
            return
        base = OmegaConf.to_container(sensors.rgb_sensor, resolve=True)
        for name in VIEW_ORDER:
            if name == "front":
                continue
            node = OmegaConf.create(base)
            OmegaConf.set_struct(node, False)
            node.uuid = SENSOR[name]
            node.orientation = [0.0, float(YAW[name]), 0.0]
            sensors[SENSOR[name]] = node


def read_views(observation):
    missing = [name for name in VIEW_ORDER if SENSOR[name] not in observation]
    if missing:
        raise KeyError("缺少四向图传感器: " + ", ".join(missing))
    views = {name: np.array(observation[SENSOR[name]], copy=True) for name in VIEW_ORDER}
    if views["front"].shape != views["left"].shape:
        raise ValueError("四向图分辨率不一致")
    return views

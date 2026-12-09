"""Checkpoint settings for v2-1_next_motion. Completion rules match new_baseline."""
import hashlib
from pathlib import Path

from leg import (
    ACTION_BUDGET,
    BLOCKED_DISTANCE_M,
    BLOCKED_LIMIT,
    LEG_ACTION_LIMIT,
    YAW_DIRECTION_CHANGES,
)
from topics.new_baseline.resume import Checkpoint as BaselineCheckpoint
from topics.new_baseline.resume import find_previous_run, parse_ids, settings_match


class Checkpoint(BaselineCheckpoint):
    def summary(self):
        data = super().summary()
        data["topic"] = "v2-1_next_motion"
        return data


def run_settings(args, topic_dir):
    ids = parse_ids(args.episode_ids)
    if args.episode_range:
        start, end = args.episode_range
        ids.update(range(min(start, end), max(start, end) + 1))
    root = Path(topic_dir).parents[1]
    sources = [root / relative for relative in (
        "topics/v2-1_next_motion/leg.py", "topics/v2-1_next_motion/planner_text.py",
        "topics/v2-1_next_motion/loop.py", "topics/v2-1_next_motion/policy.py",
        "topics/v2-1_next_motion/evaluator.py", "topics/v2-1_next_motion/run.py",
        "topics/new_baseline/policy.py", "src/policy_base.py", "src/model_turn.py",
        "tools/experiment_io/recording.py", "tools/experiment_io/transport.py",
    )]
    return {
        "topic": "v2-1_next_motion",
        "split": args.eval_split,
        "episode_ids": sorted(ids),
        "repeat": args.repeat,
        "api_model": args.api_model,
        "api_url": args.api_url,
        "api_max_actions": args.api_max_actions,
        "api_history_len": args.api_history_len,
        "record_format": "v2",
        "delegation": {
            "action_budget": ACTION_BUDGET,
            "leg_action_limit": LEG_ACTION_LIMIT,
            "blocked_limit": BLOCKED_LIMIT,
            "blocked_distance_m": BLOCKED_DISTANCE_M,
            "yaw_direction_changes": YAW_DIRECTION_CHANGES,
        },
        "policy_sha256": hashlib.sha256((root / "topics/new_baseline/policy.py").read_bytes()).hexdigest(),
        "planner_sha256": hashlib.sha256((Path(topic_dir) / "planner_text.py").read_bytes()).hexdigest(),
        "config_sha256": hashlib.sha256(Path(args.habitat_config_path).read_bytes()).hexdigest(),
        "recording_sha256": hashlib.sha256(b"".join(path.read_bytes() for path in sources)).hexdigest(),
    }

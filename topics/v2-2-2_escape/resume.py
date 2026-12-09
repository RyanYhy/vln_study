"""Checkpoint settings for v2-2-2_escape. Completion rules match new_baseline."""
import hashlib
from pathlib import Path

from topics.new_baseline.resume import Checkpoint as BaselineCheckpoint
from topics.new_baseline.resume import find_previous_run, parse_ids, settings_match

TOPIC_NAME = "v2-2-2_escape"


class Checkpoint(BaselineCheckpoint):
    def summary(self):
        data = super().summary()
        data["topic"] = TOPIC_NAME
        return data


def run_settings(args, topic_dir):
    ids = parse_ids(args.episode_ids)
    if args.episode_range:
        start, end = args.episode_range
        ids.update(range(min(start, end), max(start, end) + 1))
    root = Path(topic_dir).parents[1]
    sources = [root / relative for relative in (
        "topics/v2-2-2_escape/leg.py", "topics/v2-2-2_escape/planner_text.py",
        "topics/v2-2-2_escape/views.py", "topics/v2-2-2_escape/loop.py",
        "topics/v2-2-2_escape/policy.py", "topics/v2-2-2_escape/evaluator.py",
        "topics/v2-2-2_escape/run.py", "topics/v2-2-2_escape/resume.py",
        "topics/new_baseline/policy.py", "src/policy_base.py", "src/model_turn.py",
        "tools/experiment_io/recording.py", "tools/experiment_io/transport.py",
    )]
    return {
        "topic": TOPIC_NAME,
        "split": args.eval_split,
        "episode_ids": sorted(ids),
        "repeat": args.repeat,
        "api_model": args.api_model,
        "api_url": args.api_url,
        "api_max_actions": args.api_max_actions,
        "api_history_len": args.api_history_len,
        "record_format": "v2",
        "delegation": {
            "action_budget": 50, "leg_action_limit": 10, "blocked_limit": 3,
            "blocked_distance_m": 0.02, "yaw_direction_changes": 2,
            "stop_check": False,
            "turn_around": "instruction_gated_once",
            "face_angles_after_look_around": False,
            "escape": {
                "trigger": "blocked_forward",
                "views_deg": 60,
                "turn_deg": 60,
                "forward_steps": 1,
                "cooldown_steps": 5,
                "max_per_episode": 5,
            },
        },
        "policy_sha256": hashlib.sha256((root / "topics/new_baseline/policy.py").read_bytes()).hexdigest(),
        "planner_sha256": hashlib.sha256((Path(topic_dir) / "planner_text.py").read_bytes()).hexdigest(),
        "config_sha256": hashlib.sha256(Path(args.habitat_config_path).read_bytes()).hexdigest(),
        "recording_sha256": hashlib.sha256(b"".join(path.read_bytes() for path in sources)).hexdigest(),
    }

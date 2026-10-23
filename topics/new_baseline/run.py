"""Eval spatial baseline with one instruction from each of 50 episode groups."""
import argparse
import os
import sys

TOPIC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(TOPIC_DIR, "..", ".."))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
sys.path.insert(0, TOPIC_DIR)

from api.dotenv_util import load_project_env
from policy import EvalSpatialPolicy
from topics.new_baseline.evaluator import ResumableEvaluator
from topics.new_baseline.resume import find_previous_run, run_settings
from src.evaluator import build_arg_parser, make_run_id

load_project_env()

DEFAULT_EPISODE_IDS = ",".join(str(i) for i in range(1, 150, 3))


def main():
    parser = build_arg_parser(topic_name="new_baseline")
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True,
                        help="Resume the latest matching run with the same tag (default: on)")
    parser.add_argument("--rerun_episode_ids", default="",
                        help="Force selected episodes to run again, e.g. 4,7 or 4-10")
    parser.set_defaults(max_episodes=50)
    args = parser.parse_args()

    if not args.episode_ids and not args.episode_range:
        args.episode_ids = DEFAULT_EPISODE_IDS

    if not args.output_path:
        results_dir = os.path.join(TOPIC_DIR, "results")
        previous = find_previous_run(results_dir, args.tag, run_settings(args, TOPIC_DIR)) if args.resume else None
        if previous:
            args.output_path = str(previous)
        else:
            run_id = make_run_id(args.tag)
            args.output_path = os.path.join(results_dir, run_id)
            suffix = 2
            while os.path.exists(args.output_path):
                args.output_path = os.path.join(results_dir, f"{run_id}_{suffix}")
                suffix += 1

    evaluator = ResumableEvaluator(
        policy_cls=EvalSpatialPolicy,
        topic_name="new_baseline",
        topic_dir=TOPIC_DIR,
        args=args,
    )
    evaluator.eval_action(0)


if __name__ == "__main__":
    main()

"""Delegation topic: new_baseline walker, planner reviews each leg."""
import os
import sys

TOPIC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(TOPIC_DIR, "..", ".."))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
sys.path.insert(0, TOPIC_DIR)

from api.dotenv_util import load_project_env
from src.evaluator import build_arg_parser, make_run_id
from topics.v2_delegation.evaluator import ResumableEvaluator
from topics.v2_delegation.policy import RecordedWalker
from topics.v2_delegation.resume import find_previous_run, run_settings

load_project_env()

BASELINE_FIFTY = ",".join(str(i) for i in range(1, 150, 3))


def main():
    parser = build_arg_parser(topic_name="v2_delegation")
    parser.add_argument("--resume", action=argparse_bool(), default=True,
                        help="Resume the latest matching run with the same tag (default: on)")
    parser.add_argument("--rerun_episode_ids", default="")
    parser.add_argument("--no-report", action="store_true")
    parser.add_argument("--description", default=None)
    parser.set_defaults(save_video=False)
    args = parser.parse_args()
    if args.output_tier == "minimal":
        parser.error("这个 topic 需要逐步证据，不能使用 minimal")
    if not args.episode_ids and not args.episode_range:
        parser.error(
            "请显式传入 --episode_ids。与 new_baseline 同一 50 条对照时使用: " + BASELINE_FIFTY)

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
        policy_cls=RecordedWalker, topic_name="v2_delegation", topic_dir=TOPIC_DIR, args=args)
    evaluator.eval_action(0)
    if not args.no_report:
        from tools.experiment_viewer.build import build_report, update_catalog
        reports = os.path.join(PROJECT_ROOT, "reports")
        report = build_report(args.output_path, reports, description=args.description)
        update_catalog(reports)
        print(f"[report] {report / 'index.html'}", flush=True)
        print("[report] 启动查看器: python3 -m tools.experiment_viewer serve", flush=True)


def argparse_bool():
    import argparse
    return argparse.BooleanOptionalAction


if __name__ == "__main__":
    main()

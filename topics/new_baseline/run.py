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
    parser.add_argument("--record_format", choices=["v2", "legacy"], default="v2",
                        help="v2: per-step images and conversation/call evidence; legacy: old output")
    parser.add_argument("--no-report", action="store_true", help="Skip generating the frozen HTML report")
    parser.add_argument("--description", default=None, help="本轮相对上一版改了什么，显示在实验目录和报告中")
    parser.set_defaults(max_episodes=50, save_video=False)
    parser._option_string_actions["--output_tier"].help = "v2 standard: per-step evidence; video: also export mp4; minimal: legacy only"
    parser._option_string_actions["--save_video"].help = "Explicitly export navigation.mp4 (default: off)"
    args = parser.parse_args()
    if args.record_format == "v2" and args.output_tier == "minimal":
        parser.error("v2 需要逐步证据；仅指标模式请使用 --record_format legacy")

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

    if args.record_format == "v2":
        from topics.new_baseline.recorded_policy import RecordedSpatialPolicy
        policy_cls = RecordedSpatialPolicy
    else:
        policy_cls = EvalSpatialPolicy
    evaluator = ResumableEvaluator(
        policy_cls=policy_cls,
        topic_name="new_baseline",
        topic_dir=TOPIC_DIR,
        args=args,
    )
    evaluator.eval_action(0)
    if not args.no_report:
        from tools.experiment_viewer.build import build_report, update_catalog
        reports = os.path.join(PROJECT_ROOT, "reports")
        report = build_report(args.output_path, reports, description=args.description)
        update_catalog(reports)
        print(f"[report] {report / 'index.html'}", flush=True)
        print("[report] 启动查看器: python3 -m tools.experiment_viewer serve", flush=True)


if __name__ == "__main__":
    main()

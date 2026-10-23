"""Eval spatial + commit remaining actions from last image, then blind STOP."""
import os
import sys

TOPIC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(TOPIC_DIR, "..", ".."))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
sys.path.insert(0, TOPIC_DIR)

from api.dotenv_util import load_project_env
from policy import EvalSpatialCommitStopPolicy
from src.evaluator import VLNEvaluator, build_arg_parser, make_run_id

load_project_env()


def main():
    parser = build_arg_parser(topic_name="eval_spatial_commit_stop")
    args = parser.parse_args()

    if not args.output_path:
        run_id = make_run_id(args.tag)
        args.output_path = os.path.join(TOPIC_DIR, "results", run_id)

    evaluator = VLNEvaluator(
        policy_cls=EvalSpatialCommitStopPolicy,
        topic_name="eval_spatial_commit_stop",
        topic_dir=TOPIC_DIR,
        args=args,
    )
    evaluator.eval_action(0)


if __name__ == "__main__":
    main()

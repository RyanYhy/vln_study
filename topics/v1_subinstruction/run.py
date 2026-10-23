"""v1_subinstruction: eval_spatial plus ordered sub-instructions and a passed prefix."""
import os
import sys

TOPIC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(TOPIC_DIR, "..", ".."))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))
sys.path.insert(0, TOPIC_DIR)

from api.dotenv_util import load_project_env
from policy import V1SubinstructionPolicy
from src.evaluator import VLNEvaluator, build_arg_parser, make_run_id

load_project_env()


def main():
    parser = build_arg_parser(topic_name="v1_subinstruction")
    args = parser.parse_args()

    if not args.output_path:
        run_id = make_run_id(args.tag)
        args.output_path = os.path.join(TOPIC_DIR, "results", run_id)

    evaluator = VLNEvaluator(
        policy_cls=V1SubinstructionPolicy,
        topic_name="v1_subinstruction",
        topic_dir=TOPIC_DIR,
        args=args,
    )
    evaluator.eval_action(0)


if __name__ == "__main__":
    main()

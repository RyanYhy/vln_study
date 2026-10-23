"""Isolated step-budget experiments; --dry_run never imports Habitat or calls API."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))

from api.dotenv_util import load_project_env
from topics.step_budget_test.experiment import prepare, public_plan


def build_parser():
    parser = argparse.ArgumentParser(description='只调整所选episode的步数预算，结果保存到独立topic')
    parser.add_argument('--episode_ids', default='', help='明确选择，如7或7,100或7-10')
    parser.add_argument('--episode_range', nargs=2, type=int, metavar=('START', 'END'))
    parser.add_argument('--mode', choices=('continue', 'fresh'), default='continue',
                        help='continue: 回放源动作前缀后继续；fresh: 从起点完整重跑')
    parser.add_argument('--source_run', default='', help='只读参考跑次；continue模式必填')
    parser.add_argument('--source_repeat', type=int, default=1)
    parser.add_argument('--max_steps', type=int, default=100,
                        help='总导航动作上限，包含回放前缀，不含系统强制STOP')
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--tag', default='')
    parser.add_argument('--output_path', default='', help='必须是本topic results下尚不存在的目录')
    parser.add_argument('--habitat_config_path', default='config/vln_r2r.yaml')
    parser.add_argument('--eval_split', default=None)
    parser.add_argument('--api_model', default=None)
    parser.add_argument('--api_url', default=None)
    parser.add_argument('--api_key', default=os.environ.get('API_KEY', ''))
    parser.add_argument('--api_timeout', type=int, default=120)
    parser.add_argument('--api_retry', type=int, default=2)
    parser.add_argument('--api_max_actions', type=int, default=None)
    parser.add_argument('--api_history_len', type=int, default=None)
    parser.add_argument('--output_tier', choices=('standard', 'video', 'minimal'), default='standard')
    parser.add_argument('--save_video', action='store_true', default=True)
    parser.add_argument('--no-save_video', action='store_false', dest='save_video')
    parser.add_argument('--dry_run', action='store_true', help='检查选择、源数据和输出隔离，不创建目录或调用模型')
    return parser


def main():
    load_project_env()
    parser = build_parser()
    args = parser.parse_args()
    try:
        experiment = prepare(args)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(public_plan(args, experiment), ensure_ascii=False, indent=2), flush=True)
    if args.dry_run:
        return
    from topics.step_budget_test.evaluator import StepBudgetEvaluator
    from topics.step_budget_test.policy import EvalSpatialPolicy
    evaluator = StepBudgetEvaluator(policy_cls=EvalSpatialPolicy, topic_name='step_budget_test',
                                    topic_dir=str(Path(__file__).resolve().parent), args=args)
    evaluator.experiment = experiment
    evaluator.eval_action()


if __name__ == '__main__':
    main()

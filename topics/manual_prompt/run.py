"""Interactive instruction-only navigation experiments selected by episode ID."""
import argparse
import os
from pathlib import Path
import sys

TOPIC_DIR = str(Path(__file__).resolve().parent)
PROJECT_ROOT = str(Path(TOPIC_DIR).parents[1])
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from api.dotenv_util import load_project_env
from topics.manual_prompt.controller import ManualController
from topics.manual_prompt.resume import parse_ids, tag_output_path
from topics.manual_prompt.web import LocalUI


def main():
    load_project_env()
    # Delay Habitat imports until after the dependency-free --help path.
    if "--help" in sys.argv or "-h" in sys.argv:
        print("Manual Prompt: 在原 Habitat Python 环境中运行。\n"
              "用法: python topics/manual_prompt/run.py --episode_ids 17 --tag window_v1\n"
              "必填: --episode_ids 编号或列表/范围，如 1,4,17\n"
              "交互: --ui_port 8765\n"
              "续跑: --resume（默认） / --no-resume / --rerun_episode_ids 17\n"
              "共用参数: --api_model --api_url --api_key --api_timeout --api_retry\n"
              "          --api_max_actions --api_history_len --eval_split --habitat_config_path\n"
              "          --output_path --output_tier --repeat --save_video / --no-save_video")
        return
    from src.evaluator import build_arg_parser
    from topics.manual_prompt.evaluator import ManualEvaluator
    from topics.manual_prompt.policy import ManualPromptPolicy

    parser = build_arg_parser(topic_name="manual_prompt")
    parser.add_argument("--ui_port", type=int, default=8765, help="Local browser UI port")
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--rerun_episode_ids", default="")
    args = parser.parse_args()
    if not args.episode_ids or not parse_ids(args.episode_ids):
        parser.error("必须显式指定 --episode_ids，例如 --episode_ids 17")
    if args.repeat < 1 or args.api_max_actions < 1 or args.api_history_len < 1:
        parser.error("--repeat、--api_max_actions 和 --api_history_len 必须为正数")
    if not 1 <= args.ui_port <= 65535:
        parser.error("--ui_port 必须在 1–65535 之间")
    if not args.tag:
        args.tag = "manual"
    if not args.output_path:
        try:
            args.output_path = str(tag_output_path(Path(TOPIC_DIR) / "results", args.tag))
        except ValueError as e:
            parser.error(str(e))
    controller = ManualController(args.tag, args.output_path)
    try:
        ui = LocalUI(controller, args.ui_port)
    except OSError as e:
        parser.error(f"本地页面启动失败：{e}；可通过 --ui_port 换端口")
    url = ui.start()
    print(f"[manual] 打开浏览器: {url}\n[manual] 结果目录: {args.output_path}", flush=True)
    try:
        evaluator = ManualEvaluator(policy_cls=ManualPromptPolicy, topic_name="manual_prompt",
                                    topic_dir=TOPIC_DIR, args=args, controller=controller)
        evaluator.eval_action()
        print("[manual] 本批已结束。页面保留供查看，按 Ctrl+C 或页面退出按钮关闭。", flush=True)
        controller.closed.wait()
    except KeyboardInterrupt:
        print("\n[manual] 已退出。未完成的 episode 可用相同命令从起点补跑。", flush=True)
    finally:
        ui.close()


if __name__ == "__main__":
    main()

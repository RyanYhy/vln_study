"""Edit instruction, user body and image captions; optionally replay an existing prefix."""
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


def run(console):
    # Delay Habitat imports until after the dependency-free --help path.
    if "--help" in sys.argv or "-h" in sys.argv:
        print("Manual Prompt: 在原 Habitat Python 环境中运行。\n"
              "用法: python topics/manual_prompt/run.py --episode_ids 17 --tag v4_manual_simple\n"
              "必填: --episode_ids 编号或列表/范围，如 1,4,17\n"
              "交互: --ui_port 8765\n"
              "续跑: --resume（默认） / --no-resume / --rerun_episode_ids 17\n"
              "共用参数: --api_model --api_url --api_key --api_timeout --api_retry\n"
              "          --api_max_actions --api_history_len --eval_split --habitat_config_path\n"
              "          --output_path --output_tier --repeat --save_video / --no-save_video\n"
              "v2（默认）: --description 本轮说明 --no-report\n"
              "            --editor_plugins instruction,prompt,images\n"
              "复跑: --replay_from 源跑次目录 --replay_step 12 [--replay_repeat 1]\n"
              "日志: 默认精简终端，完整日志存 logs/；--verbose 显示全部\n"
              "旧版续跑: --record_format legacy（保留旧网页与输出）")
        return
    from src.evaluator import build_arg_parser
    from topics.manual_prompt.evaluator import ManualEvaluator
    from topics.manual_prompt.policy import ManualPromptPolicy

    parser = build_arg_parser(topic_name="manual_prompt")
    original_error=parser.error
    def parameter_error(message):
        console.say("参数错误："+message)
        original_error(message)
    parser.error=parameter_error
    parser.add_argument("--ui_port", type=int, default=8765, help="Local browser UI port")
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--rerun_episode_ids", default="")
    parser.add_argument("--record_format", choices=["v2", "legacy"], default="v2")
    parser.add_argument("--description", default=None, help="跑次 / tag 累计组的改动说明")
    parser.add_argument("--no-report", action="store_true", help="跳过结束后的 HTML 报告")
    parser.add_argument("--editor_plugins", default="instruction,prompt,images", help="可见编辑插件")
    parser.add_argument("--replay_from", default=None, help="只读源跑次或 episode 目录；结果写入新 tag")
    parser.add_argument("--replay_step", type=int, default=None, help="执行前 step，从 0 开始")
    parser.add_argument("--replay_repeat", type=int, default=1, help="源 episode 的 repeat，默认 1")
    parser.add_argument("--verbose", action="store_true", help="终端显示 Habitat 完整日志")
    args = parser.parse_args()
    if args.record_format == "v2":
        if "--save_video" not in sys.argv and "--no-save_video" not in sys.argv:
            args.save_video = args.output_tier == "video"
        if args.output_tier == "minimal":
            parser.error("v2 始终保留逐步证据，请使用 --output_tier standard")
    if not args.episode_ids or not parse_ids(args.episode_ids):
        parser.error("必须显式指定 --episode_ids，例如 --episode_ids 17")
    if args.repeat < 1 or args.api_max_actions < 1 or args.api_history_len < 1:
        parser.error("--repeat、--api_max_actions 和 --api_history_len 必须为正数")
    if not 1 <= args.ui_port <= 65535:
        parser.error("--ui_port 必须在 1–65535 之间")
    if not args.tag:
        args.tag = "v4_manual_simple" if args.record_format == "v2" else "manual"
    if not args.output_path:
        try:
            args.output_path = str(tag_output_path(Path(TOPIC_DIR) / "results", args.tag))
        except ValueError as e:
            parser.error(str(e))
    if bool(args.replay_from) != (args.replay_step is not None):
        parser.error("--replay_from 与 --replay_step 必须一起使用")
    if args.replay_from:
        if args.record_format != "v2" or len(parse_ids(args.episode_ids)) != 1 or args.repeat != 1 or args.episode_range:
            parser.error("指定 step 复跑仅支持 v2、单个 episode、--repeat 1")
        from topics.manual_prompt.replay import ReplaySource
        try:
            source=ReplaySource(args.replay_from,next(iter(parse_ids(args.episode_ids))),args.replay_step,args.replay_repeat)
            source.validate(args)
        except (ValueError,OSError) as error:
            parser.error(str(error))
    ui_class, policy_class = LocalUI, ManualPromptPolicy
    if args.record_format == "v2":
        from topics.manual_prompt.studio import StudioController
        from topics.manual_prompt.studio_web import StudioUI
        from topics.manual_prompt.studio_policy import StudioPolicy
        try:
            controller = StudioController(args.tag, args.output_path, args.editor_plugins.split(","))
        except ValueError as error:
            parser.error(str(error))
        ui_class, policy_class = StudioUI, StudioPolicy
    else:
        controller = ManualController(args.tag, args.output_path)
    try:
        ui = ui_class(controller, args.ui_port)
    except OSError as e:
        parser.error(f"本地页面启动失败：{e}；可通过 --ui_port 换端口")
    url = ui.start()
    console.say(f"结果目录：{args.output_path}")
    if not args.verbose:console.say(f"详细日志：{console.log_path}")
    console.say(f"实验网页：{url}")
    try:
        evaluator = ManualEvaluator(policy_cls=policy_class, topic_name="manual_prompt",
                                    topic_dir=TOPIC_DIR, args=args, controller=controller)
        summary=evaluator.eval_action()
        console.say(f"本批已结束：完成 {summary['episodes_completed']}/{summary['episodes_expected']}，待补跑 {summary['episodes_pending']}。网页保留查看，Ctrl+C 关闭。")
        if getattr(evaluator,"report_path",None):
            # Serve only this generated report, through the already-running local UI.
            ui.report_folder=evaluator.report_path.parent
            console.say(f"HTML 报告：{url}/report/")
        if getattr(evaluator,"report_error",None):console.say(f"报告生成失败：{evaluator.report_error}")
        console.say(f"实验网页：{url}")
        controller.closed.wait()
    except KeyboardInterrupt:
        console.say("已退出；未完成的 episode 保留记录。")
    except Exception as error:
        import traceback
        traceback.print_exc()
        console.say(f"运行失败：{error}")
        console.say(f"详细日志：{console.log_path}")
        raise SystemExit(1)
    finally:
        ui.close()


def main():
    load_project_env()
    if "--help" in sys.argv or "-h" in sys.argv:
        run(None)
        return
    bootstrap=argparse.ArgumentParser(add_help=False)
    bootstrap.add_argument("--tag",default=None)
    bootstrap.add_argument("--output_path",default=None)
    bootstrap.add_argument("--record_format",default="v2")
    bootstrap.add_argument("--verbose",action="store_true")
    bootstrap.add_argument("--replay_from",default=None)
    known,_=bootstrap.parse_known_args()
    tag=known.tag or ("v4_manual_simple" if known.record_format=="v2" else "manual")
    try:
        output=Path(known.output_path) if known.output_path else tag_output_path(Path(TOPIC_DIR)/"results",tag)
        if known.replay_from:
            source=Path(known.replay_from).resolve();dest=output.resolve()
            if source==dest or source in dest.parents or dest in source.parents:
                raise ValueError("复跑必须使用独立输出目录，不能写入源跑次")
    except ValueError as error:
        raise SystemExit(str(error))
    from topics.manual_prompt.console import RunConsole
    console=RunConsole(output,known.verbose)
    try:
        with console.capture():
            try:
                run(console)
            except Exception as error:
                import traceback
                traceback.print_exc()
                console.say(f"启动失败：{error}；详情见 {console.log_path}")
                raise SystemExit(1)
    finally:
        console.close()


if __name__ == "__main__":
    main()

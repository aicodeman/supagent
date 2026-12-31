"""supagent 入口：默认 GUI；--cli/--task 终端模式；--import-models 一键导入通道"""
import argparse
import os
import sys


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="supagent",
                                description="supagent — 本机超级 Agent 客户端")
    p.add_argument("--import-models", action="store_true",
                   help="从 ~/.workbuddy/models.json 一键导入模型通道")
    p.add_argument("--list-models", action="store_true", help="列出模型通道")
    p.add_argument("--model", default=None, help="模型名称或 id（模糊匹配）")
    p.add_argument("--workspace", default=None, help="工作区目录（默认当前目录）")
    p.add_argument("--task", default=None, help="单任务模式：执行完退出")
    p.add_argument("--cli", action="store_true", help="终端交互模式（无 GUI）")
    p.add_argument("--yolo", action="store_true", help="关闭守卫确认（自担风险）")
    p.add_argument("--version", action="store_true", help="显示版本")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        from . import __version__
        print(f"supagent {__version__}")
        return 0
    if args.import_models:
        from .config import import_from_workbuddy
        n, path = import_from_workbuddy()
        print(f"已导入 {n} 条模型通道 -> {path}（权限 600）")
        if not (args.cli or args.task or args.list_models):
            return 0

    if args.task or args.cli or args.list_models:
        from .cli import run
        return run(args)

    # 默认 GUI
    from .config import load_models
    models = load_models()
    if not models:
        print("没有模型通道。先运行: supagent --import-models")
        return 1
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print("未检测到显示服务。无桌面环境请用: supagent --cli")
        return 1
    from .gui import run_gui
    return run_gui(models, args)


if __name__ == "__main__":
    sys.exit(main())

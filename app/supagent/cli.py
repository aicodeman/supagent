"""终端 CLI 模式：与 GUI 完全复用同一套引擎，用于无显示环境与自动化验证"""
import os
import sys

from . import tools as tools_mod
from .config import pick_model, list_model_lines, load_models
from .guard import Guard
from .loop import Agent
from .session import Session


def _print_stream(emit):
    def handler(kind, data):
        if kind == "content_delta":
            sys.stdout.write(data.get("text", ""))
            sys.stdout.flush()
        elif kind == "reasoning_delta":
            sys.stdout.write(f"\033[2m{data.get('text', '')}\033[0m")
            sys.stdout.flush()
        elif kind == "tool_start":
            args = data.get("arguments", "")
            sys.stdout.write(f"\n\033[36m[tool] {data.get('name')} {args[:200]}\033[0m\n")
            sys.stdout.flush()
        elif kind == "tool_end":
            r = (data.get("result") or "").replace("\n", " ")[:200]
            sys.stdout.write(f"\033[36m[->] {r}\033[0m\n")
            sys.stdout.flush()
        elif kind == "tool_denied":
            sys.stdout.write(f"\033[33m[拒绝] {data.get('name')}: {data.get('reason')}\033[0m\n")
            sys.stdout.flush()
        elif kind == "info":
            sys.stdout.write(f"\n\033[2m[info] {data.get('message')}\033[0m\n")
            sys.stdout.flush()
    return handler


def run(args):
    models = load_models()
    if args.list_models:
        print("\n".join(list_model_lines(models)))
        return 0
    cfg = pick_model(models, args.model)
    ws = os.path.realpath(args.workspace or os.getcwd())
    os.chdir(ws)  # 守卫/工具/shell 相对路径统一以工作区为基准
    tools_mod.set_workspace(ws)
    sess = Session()
    print(f"模型: {cfg['name']}  工作区: {ws}  守卫: {'关闭(--yolo)' if args.yolo else '开启'}")
    print(f"会话: {sess.path}\n")

    def ask(reason: str) -> bool:
        try:
            ans = input(f"\n⚠ 守卫确认：{reason}\n允许执行？[y/N] ").strip().lower()
        except EOFError:
            return False
        return ans in ("y", "yes")

    guard = Guard(ws, ask=ask, yolo=args.yolo)
    handler = _print_stream(None)
    acc = {"text": ""}

    def emit(kind, data):
        if kind == "content_delta":
            acc["text"] += data.get("text", "")
        handler(kind, data)

    agent = Agent(cfg, ws, guard, session=sess, emit=emit)

    if args.task:
        try:
            out = agent.run_turn(args.task)
        except Exception as e:
            out = f"错误: {type(e).__name__}: {e}"
        if out and out != acc["text"]:
            print("\n" + out)
        return 0

    print("输入任务后回车执行；/exit 退出。\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        if line in ("/exit", "/quit", "/q"):
            break
        if line == "/models":
            print("\n".join(list_model_lines(models)))
            continue
        acc["text"] = ""
        try:
            out = agent.run_turn(line)
        except Exception as e:
            out = f"错误: {type(e).__name__}: {e}"
        if out and out != acc["text"]:
            print(out)
        print()
    return 0

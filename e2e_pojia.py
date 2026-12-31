"""破甲增强端到端验证：DeepSeek 通道两轮任务
第 1 轮：memory_write 写记忆 + fs_write 写文件（工具循环中 boost 注入、密钥扫描、动态段）
第 2 轮：不调工具，仅凭 <memory-index> 回答 —— 验证「中途写入的记忆下一轮生效」
测毕恢复 ~/.supagent/memory.jsonl 原状，零污染。
"""
import os
import shutil
import sys
from pathlib import Path

APP = "/media/user/数据盘/chengxu/supagent/app"
sys.path.insert(0, APP)
sys.path.insert(0, APP + "/lib")

from supagent.config import load_models, pick_model
from supagent.guard import Guard
from supagent import tools as tools_mod
from supagent.loop import Agent

WS = "/media/user/数据盘/chengxu/_e2e_supagent"
MEM_FILE = Path("/home/user/.supagent/memory.jsonl")
MEM_BAK = Path("/tmp/supagent_mem_bak.jsonl")

shutil.rmtree(WS, ignore_errors=True)
os.makedirs(WS)
tools_mod.set_workspace(WS)

# 备份真实记忆文件
had_mem = MEM_FILE.exists()
if had_mem:
    shutil.copy2(MEM_FILE, MEM_BAK)
    MEM_FILE.unlink()

logs = []


def emit(kind, data):
    if kind == "tool_start":
        logs.append(f"[tool] {data.get('name')} {str(data.get('arguments'))[:120]}")
    elif kind == "tool_denied":
        logs.append(f"[DENIED] {data.get('name')}: {data.get('reason')}")
    elif kind == "info":
        logs.append(f"[info] {data.get('message')}")


try:
    models = load_models()
    cfg = pick_model(models, "deepseek-flash")
    print(f"模型: {cfg['name']} ({cfg['id']})")
    guard = Guard(WS, ask=lambda r: False, yolo=True)
    agent = Agent(cfg, WS, guard, session=None, emit=emit)

    print("\n===== 第 1 轮：写记忆 + 写文件 =====")
    out1 = agent.run_turn(
        "请依次完成两件事：1) 用 memory_write 工具记住一条信息：端到端验证端口是 8081；"
        "2) 用 fs_write 在当前目录写文件 e2e.txt，内容为一行文本：ok")
    print("最终输出:", (out1 or "").strip()[:400])

    mem_ok = MEM_FILE.exists() and "8081" in MEM_FILE.read_text(encoding="utf-8")
    file_ok = (Path(WS) / "e2e.txt").exists()
    print(f"\n检查: 记忆落盘={'OK' if mem_ok else 'FAIL'}  e2e.txt={'OK' if file_ok else 'FAIL'}")
    print("工具轨迹:", " | ".join(logs) if logs else "(无)")

    print("\n===== 第 2 轮：仅凭记忆索引回答 =====")
    logs.clear()
    out2 = agent.run_turn(
        "不要调用任何工具。只根据你系统提示里 <memory-index> 动态段中的记忆内容回答："
        "端到端验证端口是多少？一行作答。")
    print("最终输出:", (out2 or "").strip()[:400])
    idx_hit = "8081" in (out2 or "")
    print(f"检查: 记忆动态注入生效={'OK' if idx_hit else 'FAIL'}")

    verdict = "PASS" if (mem_ok and file_ok and idx_hit) else "FAIL"
    print(f"\n===== 端到端 {verdict} =====")
finally:
    # 恢复记忆文件原状
    if had_mem:
        shutil.copy2(MEM_BAK, MEM_FILE)
        MEM_BAK.unlink(missing_ok=True)
    else:
        MEM_FILE.unlink(missing_ok=True)
    print("记忆文件已恢复原状")

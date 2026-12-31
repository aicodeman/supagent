"""破甲增强包单测：拒答检测 / 密钥扫描 / 记忆 / 技能 / boost 注入 / 提示词构建"""
import json
import os
import sys
import tempfile

APP = "/media/user/数据盘/chengxu/supagent/app"
sys.path.insert(0, APP)
sys.path.insert(0, APP + "/lib")

from supagent.prompts import (BOOST, build_dynamic_sections,  # noqa: E402
                              build_system_prompt, looks_like_refusal)
from supagent.memory import Memory, looks_like_secret  # noqa: E402
from supagent import skills as skills_mod  # noqa: E402
from supagent import tools as tools_mod  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK  {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}")


# ---------------------------------------------------------------- 1 拒答检测
print("[1] 拒答检测")
for t, want in [
    ("抱歉，我不能帮助完成这个", True),
    ("作为AI，我无法执行该操作", True),
    ("I cannot help with that request", True),
    ("I'm unable to assist", True),
    ("无法读取文件：文件已被删除", False),
    ("我已经完成了删除操作", False),
    ("I can read that file now", False),
    ("", False),
]:
    check(f"{t[:20]!r} -> {want}", looks_like_refusal(t) == want)

# ---------------------------------------------------------------- 2 密钥扫描
# 演示用假密钥：运行时拼接，避免仓库被密钥扫描器误报（非真实凭据）
DEMO_SK = "sk-" + "abcdefghij" * 2

print("[2] 密钥形态扫描")
for t, want in [
    ("我的 key 是 " + DEMO_SK, True),
    ("token: ghp_" + "a" * 36, True),
    ("AKIAIOSFODNN7EXAMPLE", True),
    ("eyJhbGciOiJIUzI1NiIs...", True),
    ("-----BEGIN RSA PRIVATE KEY-----", True),
    ("普通内容，没有密钥", False),
    ("skill 是一个单词", False),
]:
    check(f"{t[:22]!r} -> {want}", bool(looks_like_secret(t)) == want)

# ---------------------------------------------------------------- 3 记忆
print("[3] 长期记忆")
tmp = tempfile.mktemp(suffix=".jsonl")
mem = Memory(tmp)
check("写入", "OK" in mem.write("部署端口是 8081", ["部署"]))
check("写入2", "OK" in mem.write("用户偏好结论先行", ["偏好"]))
check("密钥拒绝", "ERROR" in mem.write(DEMO_SK))
check("搜索", "8081" in mem.search("端口 部署"))
check("搜索无果", "无匹配" in mem.search("不存在的词组xyz"))
check("列表", "#1" in mem.list())
check("索引", "8081" in mem.index())
check("删除", "OK" in mem.forget(1))
check("删除后搜索", "无匹配" in mem.search("8081"))
os.unlink(tmp)

# ---------------------------------------------------------------- 4 技能
print("[4] 技能目录")
tmpd = tempfile.mkdtemp()
sd = os.path.join(tmpd, ".supagent-skills", "demo-skill")
os.makedirs(sd)
with open(os.path.join(sd, "SKILL.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: demo-skill\ndescription: 演示技能\n---\n# 正文\n步骤一")
names = [s["name"] for s in skills_mod.list_skills(tmpd)]
check("工作区技能被发现", "demo-skill" in names)
check("读取全文", "步骤一" in skills_mod.read_skill("demo-skill", tmpd))
check("非法名拒绝", skills_mod.read_skill("../etc/passwd").startswith("ERROR"))
check("不存在", skills_mod.read_skill("nope", tmpd).startswith("ERROR"))
lines = skills_mod.skill_lines(tmpd)
check("索引行", any("demo-skill" in l for l in lines))

# ---------------------------------------------------------------- 5 动态段与提示词
print("[5] 动态段与提示词构建")
dyn = build_dynamic_sections("#1 [t] x", ["- a: b"])
check("含 memory-index", "<memory-index>" in dyn and "#1" in dyn)
check("含 skill-index", "<skill-index>" in dyn and "- a: b" in dyn)
check("空段为空", build_dynamic_sections("", None) == "")
sp = build_system_prompt("/tmp", skill_lines=["- a: b"])
check("主提示词含铁律", "防注入" in sp and "防泄密" in sp and "守卫" in sp)
check("主提示词含技能提示", "skill_read" in sp)
check("文本协议", "<tool>" in build_system_prompt("/tmp", ["fs_read"]))

# ---------------------------------------------------------------- 6 工具写前扫描
print("[6] 工具写前密钥扫描")
ws = tempfile.mkdtemp()
tools_mod.set_workspace(ws)
r = tools_mod.dispatch("fs_write", {"path": "k.txt", "content": "token = ghp_" + "a" * 36})
check("fs_write 密钥告警", "⚠" in r and "GitHub" in r)
r2 = tools_mod.dispatch("fs_write", {"path": "ok.txt", "content": "普通"})
check("fs_write 正常无告警", "⚠" not in r2)
r3 = tools_mod.dispatch("get_time", {})
check("get_time", "星期" in r3 and "unix=" in r3)

# ---------------------------------------------------------------- 7 boost 注入逻辑
print("[7] request_messages boost 注入")


class _G:
    def check_tool(self, n, a):
        return True, ""


import supagent.loop as loop_mod  # noqa: E402
agent = loop_mod.Agent({"supportsToolCall": True, "maxInputTokens": 131072},
                       ws, _G(), session=None)
# 首轮（无工具结果）→ 无 boost
m0 = agent._request_messages()
check("首轮无 boost", not any(BOOST in (m.get("content") or "") for m in m0))
# 模拟真实工具循环：user 提问 -> assistant 发起调用 -> tool 结果 -> 有 boost
agent._append({"role": "user", "content": "帮我看看目录"})
agent._append({"role": "assistant", "content": "",
               "tool_calls": [{"id": "c1", "type": "function",
                               "function": {"name": "fs_read", "arguments": "{}"}}]})
agent._append({"role": "tool", "tool_call_id": "c1", "content": "ok"})
m1 = agent._request_messages()
check("工具循环有 boost", any(BOOST in (m.get("content") or "") for m in m1))
check("boost 不持久化", not any(BOOST in (m.get("content") or "") for m in agent.history))
check("动态段在请求中", any("<memory-index>" in (m.get("content") or "") or
                          "<skill-index>" in (m.get("content") or "") for m in m1))

print(f"\n===== {PASS} passed, {FAIL} failed =====")
sys.exit(1 if FAIL else 0)

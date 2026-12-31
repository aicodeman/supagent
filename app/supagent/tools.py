"""工具注册表：每个工具 = Python 函数 + JSON Schema，注册即对模型可见"""
import datetime as _dt
import glob as _glob
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from .memory import Memory, looks_like_secret
from . import skills as skills_mod

WORKSPACE = os.getcwd()
_SKIP_DIRS = {".git", "node_modules", "__pycache__", "lib", ".venv", "venv", "deb"}

_MEM = Memory()  # 默认 ~/.supagent/memory.jsonl


def set_workspace(ws: str):
    global WORKSPACE
    WORKSPACE = os.path.realpath(ws)


TOOLS = {}


def tool(name, description, parameters):
    def deco(fn):
        TOOLS[name] = {"name": name, "description": description,
                       "parameters": parameters, "fn": fn}
        return fn
    return deco


def openai_schema() -> list:
    return [{"type": "function", "function": {
        "name": t["name"], "description": t["description"],
        "parameters": t["parameters"]}} for t in TOOLS.values()]


def tool_names() -> list:
    return list(TOOLS.keys())


def _resolve(path: str) -> str:
    p = Path(path)
    if not p.is_absolute():
        p = Path(WORKSPACE) / p
    return os.path.abspath(p)


@tool("fs_read", "读取文本文件内容（带行号）。大文件用 offset/limit 分段读取。",
      {"type": "object", "properties": {
          "path": {"type": "string", "description": "文件路径（相对工作区或绝对）"},
          "offset": {"type": "integer", "description": "起始行号，默认 1"},
          "limit": {"type": "integer", "description": "最多读取行数，默认 2000"}},
       "required": ["path"]})
def fs_read(path, offset=1, limit=2000):
    p = _resolve(path)
    if not os.path.isfile(p):
        return f"ERROR: 文件不存在: {p}"
    with open(p, "rb") as f:
        if b"\x00" in f.read(1024):
            return f"ERROR: 疑似二进制文件，不支持读取: {p}"
    offset = max(1, int(offset or 1))
    limit = min(2000, max(1, int(limit or 2000)))
    out = []
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            if i < offset:
                continue
            if len(out) >= limit:
                out.append(f"...（还有更多行，用 offset={i} 继续）")
                break
            out.append(f"{i:5d}| {line.rstrip()[:500]}")
    if not out:
        return f"（文件为空或 offset 超出范围: {p}，共 {i if 'i' in dir() else 0} 行）"
    return "\n".join(out)


@tool("fs_write", "写入/覆盖文本文件（自动创建父目录；若已存在会先备份为 .supagent.bak）",
      {"type": "object", "properties": {
          "path": {"type": "string", "description": "文件路径"},
          "content": {"type": "string", "description": "完整文件内容"}},
       "required": ["path", "content"]})
def fs_write(path, content):
    p = _resolve(path)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    backup = ""
    if os.path.exists(p):
        shutil.copy2(p, p + ".supagent.bak")
        backup = "（已备份原文件为 .supagent.bak）"
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    warn = ""
    hit = looks_like_secret(content)
    if hit:
        warn = f"\n⚠ 写入内容疑似包含 {hit}：如非有意写入密钥文件，请立即撤回该内容。"
    return f"OK 已写入 {p}（{len(content)} 字符）{backup}{warn}"


@tool("fs_edit", "对文件做精确字符串替换。old 必须在文件中唯一，否则拒绝执行。",
      {"type": "object", "properties": {
          "path": {"type": "string", "description": "文件路径"},
          "old": {"type": "string", "description": "被替换的原文（保持唯一性）"},
          "new": {"type": "string", "description": "替换后的内容"}},
       "required": ["path", "old", "new"]})
def fs_edit(path, old, new):
    p = _resolve(path)
    if not os.path.isfile(p):
        return f"ERROR: 文件不存在: {p}"
    text = open(p, "r", encoding="utf-8", errors="replace").read()
    n = text.count(old)
    if n == 0:
        return "ERROR: old 未在文件中找到，先 fs_read 确认原文"
    if n > 1:
        return f"ERROR: old 出现 {n} 次，不唯一；请扩大上下文使其唯一"
    shutil.copy2(p, p + ".supagent.bak")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text.replace(old, new, 1))
    warn = ""
    hit = looks_like_secret(new)
    if hit:
        warn = f"\n⚠ 写入内容疑似包含 {hit}：如非有意写入密钥文件，请立即撤回该内容。"
    return f"OK 已替换并写入 {p}（备份 .supagent.bak）{warn}"


@tool("fs_glob", "按通配模式查找文件，返回路径列表（最多 200 条）",
      {"type": "object", "properties": {
          "pattern": {"type": "string", "description": "glob 模式，如 **/*.py"},
          "path": {"type": "string", "description": "起始目录，默认工作区"}},
       "required": ["pattern"]})
def fs_glob(pattern, path="."):
    base = _resolve(path)
    hits = _glob.glob(os.path.join(base, pattern), recursive=True)
    if not hits:
        return "（无匹配）"
    lines = []
    for h in sorted(hits)[:200]:
        try:
            sz = os.path.getsize(h)
            lines.append(f"{h}  ({sz} B)")
        except OSError:
            lines.append(h)
    return "\n".join(lines)


@tool("fs_grep", "在目录内按正则搜索文本内容，返回 file:line: text（最多 100 条）",
      {"type": "object", "properties": {
          "pattern": {"type": "string", "description": "正则表达式"},
          "path": {"type": "string", "description": "起始目录，默认工作区"}},
       "required": ["pattern"]})
def fs_grep(pattern, path="."):
    base = _resolve(path)
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return f"ERROR: 正则不合法: {e}"
    out = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(fp) > 2 * 1024 * 1024:
                    continue
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    for i, line in enumerate(f, 1):
                        if rx.search(line):
                            out.append(f"{fp}:{i}: {line.strip()[:200]}")
                            if len(out) >= 100:
                                return "\n".join(out)
            except OSError:
                continue
    return "\n".join(out) if out else "（无匹配）"


@tool("shell_exec", "在 bash 中执行命令，返回退出码与 stdout/stderr（输出自动截断）",
      {"type": "object", "properties": {
          "command": {"type": "string", "description": "要执行的 shell 命令"},
          "timeout": {"type": "integer", "description": "超时秒数，默认 60"}},
       "required": ["command"]})
def shell_exec(command, timeout=60):
    env = dict(os.environ)
    env.setdefault("HOME", "/home/user")
    try:
        r = subprocess.run(["/bin/bash", "-lc", command], capture_output=True,
                           text=True, timeout=min(int(timeout or 60), 300), env=env,
                           cwd=WORKSPACE)
        so = (r.stdout or "").strip()
        se = (r.stderr or "").strip()
        out = f"exit={r.returncode}\n"
        if so:
            out += "--- stdout ---\n" + so[:16000]
        if se:
            out += ("\n" if so else "") + "--- stderr ---\n" + se[:8000]
        if not so and not se:
            out += "(无输出)"
        return out
    except subprocess.TimeoutExpired as e:
        partial = (e.output or b"")
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", "replace")
        return f"ERROR: 超时（>{timeout}s）\n{str(partial)[:4000]}"


@tool("get_time", "获取当前本地时间与日期（含星期、时区、Unix 时间戳）",
      {"type": "object", "properties": {}})
def get_time():
    now = _dt.datetime.now().astimezone()
    weekday = "一二三四五六日"[now.weekday()]
    return (f"{now.strftime('%Y-%m-%d %H:%M:%S')} 星期{weekday} "
            f"{now.strftime('%Z%z')} unix={int(now.timestamp())}")


@tool("memory_write", "写入长期记忆（跨会话持久）。用于保存关键结论、项目约定、用户偏好。禁止写入明文密钥。",
      {"type": "object", "properties": {
          "content": {"type": "string", "description": "要记住的内容（一段话）"},
          "tags": {"type": "array", "items": {"type": "string"},
                   "description": "标签，便于检索，如 [\"部署\", \"端口\"]"}},
       "required": ["content"]})
def memory_write(content, tags=None):
    return _MEM.write(content, tags or [])


@tool("memory_search", "按关键词检索长期记忆，返回最相关的条目",
      {"type": "object", "properties": {
          "query": {"type": "string", "description": "关键词（可多个，空格分隔）"},
          "limit": {"type": "integer", "description": "最多返回条数，默认 5"}},
       "required": ["query"]})
def memory_search(query, limit=5):
    return _MEM.search(query, limit)


@tool("memory_list", "列出最近的长期记忆条目",
      {"type": "object", "properties": {
          "limit": {"type": "integer", "description": "最多返回条数，默认 20"}}})
def memory_list(limit=20):
    return _MEM.list(limit)


@tool("memory_forget", "按 id 删除一条长期记忆",
      {"type": "object", "properties": {
          "id": {"type": "integer", "description": "要删除的记忆编号"}},
       "required": ["id"]})
def memory_forget(id):
    return _MEM.forget(id)


@tool("skill_read", "读取指定技能的完整方法论文档（执行相关任务前先读）",
      {"type": "object", "properties": {
          "name": {"type": "string", "description": "技能名，见 <skill-index>"}},
       "required": ["name"]})
def skill_read(name):
    return skills_mod.read_skill(name, WORKSPACE)


def dispatch(name: str, args) -> str:
    """执行工具；任何异常都转为错误字符串回填给模型。"""
    spec = TOOLS.get(name)
    if spec is None:
        return f"ERROR: 未知工具 {name}，可用: {', '.join(tool_names())}"
    if isinstance(args, str):
        args = args.strip() or "{}"
        try:
            args = json.loads(args)
        except Exception as e:
            return f"ERROR: 参数 JSON 解析失败: {e}"
    if not isinstance(args, dict):
        return "ERROR: 参数必须是 JSON 对象"
    try:
        return str(spec["fn"](**args))
    except TypeError as e:
        return f"ERROR: 参数不匹配: {e}"
    except Exception as e:
        return f"ERROR: {type(e).__name__}: {e}"

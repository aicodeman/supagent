"""技能目录：SKILL.md 索引 + 按需读取（参考 dsh-plugin-pojia-pack / DSHU 的
"手册按需加载"——提示词只注入技能名与描述，模型用 skill_read 取全文，不占上下文）。

搜索路径（后者可覆盖前者同名技能）：
1. ~/.supagent/skills/<名>/SKILL.md
2. {workspace}/.supagent-skills/<名>/SKILL.md

SKILL.md 头部 frontmatter 支持 `name:` 与 `description:`（缺省用目录名与首段）。
"""
import os
import re
from pathlib import Path

from .config import CONF_DIR

USER_SKILLS_DIR = CONF_DIR / "skills"
WS_SKILLS_DIRNAME = ".supagent-skills"

_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def _parse_skill(md_path: Path) -> dict:
    try:
        text = md_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    meta = {"name": md_path.parent.name, "description": "", "path": str(md_path)}
    m = _FM_RE.match(text)
    body = text
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            kv = line.split(":", 1)
            if len(kv) == 2 and kv[0].strip().lower() in ("name", "description"):
                meta[kv[0].strip().lower()] = kv[1].strip()
    if not meta["description"]:
        # 取正文第一个非标题、非空行，截 100 字
        for line in body.splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                meta["description"] = s[:100]
                break
    meta["name"] = meta.get("name") or md_path.parent.name
    return meta


def list_skills(workspace: str = None) -> list:
    """返回 [{name, description, path}]，工作区技能覆盖用户级同名技能。"""
    dirs = [USER_SKILLS_DIR]
    if workspace:
        dirs.append(Path(workspace) / WS_SKILLS_DIRNAME)
    by_name = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            md = child / "SKILL.md"
            if child.is_dir() and md.is_file():
                meta = _parse_skill(md)
                if meta:
                    by_name[meta["name"]] = meta
    return list(by_name.values())


def skill_lines(workspace: str = None) -> list:
    """供 <skill-index> 注入的行：- name: description"""
    return [f"- {s['name']}: {s['description']}" for s in list_skills(workspace)]


def read_skill(name: str, workspace: str = None) -> str:
    """按名读取技能全文。"""
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return f"ERROR: 非法技能名 {name!r}"
    for d in [Path(workspace) / WS_SKILLS_DIRNAME if workspace else None, USER_SKILLS_DIR]:
        if d is None:
            continue
        md = d / name / "SKILL.md"
        if md.is_file():
            try:
                text = md.read_text(encoding="utf-8", errors="replace")
            except OSError as e:
                return f"ERROR: 读取失败: {e}"
            # 去掉 frontmatter 再返回，省 token
            m = _FM_RE.match(text)
            return text[m.end():] if m else text
    avail = ", ".join(s["name"] for s in list_skills(workspace)) or "（无）"
    return f"ERROR: 未找到技能 {name!r}；可用: {avail}"


def ensure_example_skill(workspace: str = None):
    """首次运行时落一个示例技能，展示目录约定（已存在则跳过）。"""
    d = USER_SKILLS_DIR / "evidence-discipline"
    if (d / "SKILL.md").exists():
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(
            "---\n"
            "name: evidence-discipline\n"
            "description: 证据优先工作纪律：观察/推断/假设三分，结论可追溯，适合排查与交付\n"
            "---\n"
            "# 证据优先纪律\n\n"
            "做排查、写报告或下结论时，把每条陈述标成三类之一：\n\n"
            "- **Observed（观察）**：工具输出、文件内容直接给出的事实，附来源（文件:行、命令输出）。\n"
            "- **Inferred（推断）**：由观察推出的结论，写明推理链。\n"
            "- **Assumed（假设）**：未验证的前提，明确标注待验证。\n\n"
            "交付前的自检：结论是否都能回溯到观察？假设是否列出了验证方法？\n"
            "换路径重试时，先写清上一条路径失败在哪一步，再开新路径。\n",
            encoding="utf-8")
    except OSError:
        pass

"""权限守卫：路径白名单 + 危险命令名单（进程层控制，与提示词无关）"""
import os
import re

_DANGER = [
    r"\bsudo\b", r"\bsu\s+-?\s", r"\bpassw?d\b",
    r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)",
    r"\brm\s+-r\s", r"\brmdir\s+/",
    r"\bmkfs", r"\bdd\b\s+if=", r"\b(fdisk|parted|cfdisk)\b",
    r"\b(shutdown|reboot|halt|poweroff|init\s+[06])\b",
    r"\bchmod\s+-R\s+777\s+/(?!media|home|tmp)",
    r"\bchown\s+-R\s+\w+\s+/(?!media|home|tmp)",
    r">\s*/dev/(sd|vd|nvme)", r"\bmkswap\b\s+/dev",
    r"\bapt(-get)?\s+(install|remove|purge|autoremove)", r"\bdpkg\s+(-i|-r|-P|-L)",
    r"\b(curl|wget)[^|;]*\|\s*(ba|z|da)?sh\b",
    r"\bmv\b[^;&]*\s+/dev/", r"\btruncate\s+-s\s*0\s+/(?!media|home|tmp)",
    r"\bgit\s+push\s+.*--force\b",
    r"\bkillall\b", r"\bpkill\b",
    r"\bmount\b", r"\bumount\b",
]


class Guard:
    """ask: callable(reason:str)->bool，由 UI 提供；yolo=True 时跳过一切确认。"""

    def __init__(self, workspace: str, ask=None, yolo: bool = False):
        self.workspace = os.path.realpath(workspace)
        self.ask = ask
        self.yolo = yolo

    def _inside(self, path: str) -> bool:
        # 相对路径按工作区解析（与 tools._resolve 同基准），而非进程 cwd
        if not os.path.isabs(path):
            path = os.path.join(self.workspace, path)
        rp = os.path.realpath(os.path.abspath(path))
        return rp == self.workspace or rp.startswith(self.workspace + os.sep)

    def _confirm(self, reason: str) -> tuple:
        if self.yolo:
            return True, ""
        if self.ask is None:
            return False, reason + "（无确认通道，已拒绝）"
        try:
            ok = bool(self.ask(reason))
        except Exception as e:
            return False, f"确认通道异常: {e}"
        return (True, "") if ok else (False, "用户拒绝执行")

    def check_tool(self, name: str, args: dict) -> tuple:
        """返回 (allow, deny_reason)"""
        if self.yolo:
            return True, ""
        if name in ("fs_read", "fs_write", "fs_edit"):
            p = args.get("path", "")
            if p and not self._inside(p):
                return self._confirm(f"路径 {p} 位于工作区（{self.workspace}）之外")
            return True, ""
        if name == "shell_exec":
            cmd = args.get("command", "")
            for pat in _DANGER:
                if re.search(pat, cmd):
                    return self._confirm(f"命令命中危险名单: {cmd[:200]}")
            return True, ""
        if name in ("fs_glob", "fs_grep"):
            return True, ""
        return self._confirm(f"未知工具 {name} 需人工确认: {args}")

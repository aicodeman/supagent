"""会话持久化：JSONL 追加写，可列出历史会话（恢复在 M2）"""
import json
import os
import time
from pathlib import Path

from .config import SESSIONS_DIR


class Session:
    def __init__(self, sessions_dir: Path = None):
        self.dir = Path(sessions_dir) if sessions_dir else SESSIONS_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        self.path = self.dir / f"{ts}.jsonl"

    def log(self, record: dict):
        record = dict(record)
        record.setdefault("t", time.strftime("%Y-%m-%dT%H:%M:%S"))
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass


def list_sessions(limit: int = 30) -> list:
    if not SESSIONS_DIR.exists():
        return []
    files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda p: p.name, reverse=True)
    out = []
    for p in files[:limit]:
        try:
            sz = p.stat().st_size
        except OSError:
            sz = 0
        out.append({"path": str(p), "name": p.stem, "size": sz})
    return out

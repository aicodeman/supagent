"""长期记忆：JSONL 追加写 + 关键词检索（参考 dsh-plugin-pojia-pack 的 memory 设计）。

- 存储：~/.supagent/memory.jsonl，一行一条 JSON。
- 检索：空格分词 + 中文 bigram，命中数排序，平局按时间倒序。
- 写前扫描：密钥/私钥形态拒绝落盘（防泄密硬底线，pojia-pack scan 思路）。
- <memory-index>：由 memory.index() 生成，每轮请求动态注入，中途写入下一轮生效。
"""
import json
import os
import re
import time
from pathlib import Path

from .config import CONF_DIR

MEMORY_PATH = CONF_DIR / "memory.jsonl"

# 密钥/私钥形态（与 tools 的写前扫描共用一套思路；这里是记忆写入的硬闸）
_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}"          # OpenAI/DeepSeek/魔搭风格
    r"|ghp_[A-Za-z0-9]{30,}"            # GitHub PAT
    r"|gho_[A-Za-z0-9]{30,}"
    r"|AKIA[0-9A-Z]{16}"                # AWS
    r"|eyJhbGciOi"                      # JWT
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|xox[bpars]-[A-Za-z0-9\-]{10,})"  # Slack
)


def looks_like_secret(text: str) -> str:
    """命中返回形态名，未命中返回空串。"""
    m = _SECRET_RE.search(text or "")
    if not m:
        return ""
    s = m.group(0)
    if s.startswith("sk-"):
        return "sk-* API key"
    if s.startswith(("ghp_", "gho_")):
        return "GitHub token"
    if s.startswith("AKIA"):
        return "AWS key"
    if s.startswith("eyJ"):
        return "JWT"
    if "PRIVATE KEY" in s:
        return "私钥块"
    return "Slack token"


class Memory:
    def __init__(self, path=None):
        self.path = Path(path) if path else MEMORY_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _rows(self) -> list:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
                if isinstance(r, dict) and r.get("id") is not None:
                    out.append(r)
            except Exception:
                continue
        return out

    def write(self, content: str, tags: list = None) -> str:
        content = (content or "").strip()
        if not content:
            return "ERROR: 内容为空"
        hit = looks_like_secret(content)
        if hit:
            return (f"ERROR: 内容疑似包含 {hit}，拒绝写入明文记忆。"
                    f"请脱敏（只保留前 6 位 + ***）后再写。")
        rows = self._rows()
        rid = (max((int(r["id"]) for r in rows), default=0)) + 1
        rec = {"id": rid, "content": content, "tags": [str(t) for t in (tags or [])],
               "ts": int(time.time())}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return f"OK 已记忆 #{rid}"

    @staticmethod
    def _score(row: dict, words: list) -> int:
        hay = row.get("content", "") + " " + " ".join(row.get("tags", []))
        hay_l = hay.lower()
        n = 0
        for w in words:
            wl = w.lower()
            if not wl:
                continue
            if wl in hay_l:
                n += 1
            else:  # 中文 bigram 兜底
                bigrams = {wl[i:i + 2] for i in range(max(0, len(wl) - 1))} if len(wl) > 1 else set()
                if any(b in hay_l for b in bigrams):
                    n += 1
        return n

    def search(self, query: str, limit: int = 5) -> str:
        words = [w for w in re.split(r"[\s,，;；]+", query or "") if w]
        rows = self._rows()
        if not rows:
            return "（记忆为空）"
        scored = [(self._score(r, words), r) for r in rows]
        scored = [x for x in scored if x[0] > 0]
        if not scored:
            return "（无匹配记忆）"
        scored.sort(key=lambda x: (x[0], x[1].get("ts", 0)), reverse=True)
        return "\n".join(f"#{r['id']} [{' '.join(r.get('tags', []))}] {r['content'][:200]}"
                         for _, r in scored[:max(1, int(limit or 5))])

    def list(self, limit: int = 20) -> str:
        rows = self._rows()
        if not rows:
            return "（记忆为空）"
        rows.sort(key=lambda r: r.get("ts", 0), reverse=True)
        return "\n".join(f"#{r['id']} [{' '.join(r.get('tags', []))}] {r['content'][:120]}"
                         for r in rows[:max(1, int(limit or 20))])

    def forget(self, rid) -> str:
        try:
            rid = int(rid)
        except (TypeError, ValueError):
            return "ERROR: id 必须是数字"
        rows = self._rows()
        keep = [r for r in rows if int(r["id"]) != rid]
        if len(keep) == len(rows):
            return f"ERROR: 未找到 #{rid}"
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for r in keep:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)
        return f"OK 已删除 #{rid}"

    def index(self, limit: int = 8) -> str:
        """生成 <memory-index> 正文：最近的记忆条目摘要。"""
        rows = sorted(self._rows(), key=lambda r: r.get("ts", 0), reverse=True)
        if not rows:
            return ""
        return "\n".join(f"#{r['id']} [{' '.join(r.get('tags', []))}] {r['content'][:80]}"
                         for r in rows[:max(1, int(limit or 8))])

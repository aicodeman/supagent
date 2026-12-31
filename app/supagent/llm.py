"""LLM 接入层：OpenAI 兼容 chat/completions，SSE 流式，function calling + 文本协议回退"""
import json
import threading

import httpx


class LLMError(Exception):
    pass


class StopRequested(Exception):
    pass


class LLMClient:
    def __init__(self, cfg: dict, stop_event: threading.Event = None):
        self.cfg = cfg
        self.stop_event = stop_event or threading.Event()

    def _endpoint(self) -> str:
        url = (self.cfg.get("url") or "").rstrip("/")
        if url.endswith("/chat/completions"):
            return url
        return url + "/chat/completions"

    def _headers(self) -> dict:
        h = {"Authorization": f"Bearer {self.cfg.get('apiKey', '')}",
             "Content-Type": "application/json"}
        h.update(self.cfg.get("headers") or {})
        return h

    def _timeout(self) -> httpx.Timeout:
        # 读取 180s：容忍 NVIDIA NIM 90-100s 冷启动
        return httpx.Timeout(connect=15.0, read=float(self.cfg.get("readTimeout", 180)),
                             write=30.0, pool=15.0)

    def chat_stream(self, messages: list, tools: list = None, temperature: float = None):
        """生成事件流: content_delta / reasoning_delta / tool_calls / done"""
        payload = {"model": self.cfg["id"], "messages": messages, "stream": True,
                   "temperature": temperature if temperature is not None
                   else self.cfg.get("temperature", 0.3)}
        if tools:
            payload["tools"] = tools
        calls = {}
        finish = None
        usage = None
        try:
            with httpx.Client(timeout=self._timeout()) as client:
                with client.stream("POST", self._endpoint(), headers=self._headers(),
                                   json=payload) as resp:
                    if resp.status_code != 200:
                        body = resp.read().decode("utf-8", "replace")[:2000]
                        raise LLMError(f"HTTP {resp.status_code}: {body}")
                    for line in resp.iter_lines():
                        if self.stop_event.is_set():
                            raise StopRequested()
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            obj = json.loads(data)
                        except Exception:
                            continue
                        choices = obj.get("choices") or [{}]
                        ch = choices[0] if choices else {}
                        d = ch.get("delta") or {}
                        if d.get("reasoning_content"):
                            yield {"type": "reasoning_delta", "text": d["reasoning_content"]}
                        if d.get("content"):
                            yield {"type": "content_delta", "text": d["content"]}
                        for tc in d.get("tool_calls") or []:
                            idx = tc.get("index", 0)
                            slot = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name") and not slot["name"]:
                                slot["name"] = fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
                        if ch.get("finish_reason"):
                            finish = ch["finish_reason"]
                        if obj.get("usage"):
                            usage = obj["usage"]
        except httpx.HTTPError as e:
            raise LLMError(f"网络错误: {type(e).__name__}: {e}")
        if calls:
            yield {"type": "tool_calls", "tool_calls": [
                {"id": s["id"] or f"call_{i}", "name": s["name"], "arguments": s["arguments"]}
                for i, s in sorted(calls.items())]}
        yield {"type": "done", "finish_reason": finish, "usage": usage}

    def collect_text(self, messages: list, temperature: float = 0.2) -> str:
        """无工具的一次性调用，返回全文（用于上下文摘要压缩）"""
        parts = []
        for ev in self.chat_stream(messages, tools=None, temperature=temperature):
            if ev["type"] == "content_delta":
                parts.append(ev["text"])
        return "".join(parts)


def looks_like_tools_unsupported(err_text: str) -> bool:
    t = err_text.lower()
    return ("400" in t or "422" in t or "invalid" in t or "not support" in t
            or "unsupported" in t) and ("tool" in t or "function" in t)

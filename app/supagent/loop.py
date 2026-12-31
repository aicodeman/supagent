"""Agent 核心循环：LLM <-> 工具，含上下文压缩与停止控制。

破甲增强（参考 dsh-purge / WorkBuddy-Prompt-Patcher / pojia-pack）：
- boost 注入：工具循环中每次请求在 messages 尾部追加强化段（不写入会话文件）；
- 动态段：<memory-index> / <skill-index> 每次请求重新生成，中途写入下一轮生效；
- 拒答自动重试：检测到拒答特征词后追加一次"继续执行"并重试（每轮最多一次）。
"""
import json
import os
import re
import threading

from . import tools as tools_mod
from .llm import LLMClient, LLMError, StopRequested, looks_like_tools_unsupported
from .prompts import (BOOST, REFUSAL_RETRY, build_dynamic_sections,
                      build_system_prompt, looks_like_refusal)
from . import skills as skills_mod
from .memory import Memory

MAX_STEPS = 30
TOOL_RESULT_CAP = 20000


class _SwitchProtocol(Exception):
    pass


def est_tokens(s: str) -> int:
    if not s:
        return 0
    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
    return int(cjk * 1.0 + (len(s) - cjk) / 3.5)


def parse_text_tools(text: str) -> list:
    out = []
    for i, m in enumerate(re.findall(r"<tool>\s*(\{.*?\})\s*</tool>", text, re.S)):
        try:
            obj = json.loads(m)
            if obj.get("name"):
                out.append({"id": f"call_{i}", "name": obj["name"],
                            "arguments": json.dumps(obj.get("arguments", {}), ensure_ascii=False)})
        except Exception:
            continue
    return out


class Agent:
    def __init__(self, cfg: dict, workspace: str, guard, session=None, emit=None):
        self.cfg = cfg
        self.workspace = workspace
        self.guard = guard
        self.session = session
        self.emit = emit or (lambda kind, data: None)
        self.stop_event = threading.Event()
        self.memory = Memory()
        self.use_text_protocol = cfg.get("supportsToolCall") is False
        self._refusal_retried = False
        skill_lines = skills_mod.skill_lines(workspace)
        skills_mod.ensure_example_skill()
        if not skill_lines:  # 首次运行刚落了示例技能
            skill_lines = skills_mod.skill_lines(workspace)
        self.history = [{"role": "system",
                         "content": build_system_prompt(workspace,
                                                        tools_mod.tool_names()
                                                        if cfg.get("supportsToolCall") is False else None,
                                                        skill_lines=skill_lines,
                                                        has_memory=True)}]
        self._compacting = False
        self.llm = LLMClient(cfg, self.stop_event)

    def _emit(self, kind: str, data: dict):
        try:
            self.emit(kind, data)
        except Exception:
            pass

    def request_stop(self):
        self.stop_event.set()

    def _append(self, msg: dict):
        self.history.append(msg)
        if self.session:
            self.session.log({"kind": "msg", "role": msg.get("role"),
                              "content": msg.get("content"),
                              "tool_calls": msg.get("tool_calls"),
                              "tool_call_id": msg.get("tool_call_id")})

    def _request_messages(self) -> list:
        """构造本次请求的 messages：history + 尾部动态段（不持久化）。"""
        msgs = list(self.history)
        extra = []
        # 动态段：记忆索引 + 技能索引（中途写入的记忆下一轮即生效）
        dyn = build_dynamic_sections(self.memory.index(),
                                     skills_mod.skill_lines(self.workspace))
        # boost：仅在工具循环中（历史里最近 4 条已出现工具结果）追加
        in_tool_loop = len(msgs) > 2 and any(
            m.get("role") == "tool" or
            (isinstance(m.get("content"), str) and m.get("content", "").startswith("[工具结果]"))
            for m in msgs[-4:])
        if in_tool_loop:
            dyn = (dyn + "\n\n" + BOOST).strip()
        if dyn:
            extra.append({"role": "system", "content": dyn})
        return msgs + extra

    def _maybe_compact(self):
        limit = int((self.cfg.get("maxInputTokens") or 131072) * 0.7)
        total = sum(est_tokens(str(m.get("content") or ""))
                    + est_tokens(json.dumps(m.get("tool_calls") or "", ensure_ascii=False))
                    for m in self.history)
        if total < limit or self._compacting or len(self.history) < 12:
            return
        self._compacting = True
        try:
            keep = 6
            old = self.history[1:-keep]
            if not old:
                return
            raw = json.dumps(old, ensure_ascii=False)[:60000]
            summary = self.llm.collect_text([
                {"role": "user", "content":
                 "把以下 agent 工作历史压缩为要点摘要，保留关键决定、文件路径、命令与结果，直接输出摘要：\n" + raw}])
            self.history = ([self.history[0],
                             {"role": "user", "content": "[前情摘要]\n" + summary}]
                            + self.history[-keep:])
            self._emit("info", {"message": f"上下文已压缩（{len(old)} 条历史 -> 摘要）"})
        finally:
            self._compacting = False

    def _chat_step(self):
        """一次模型调用。返回 (assistant_msg, tool_calls_or_None, via)"""
        tools_schema = None if self.use_text_protocol else tools_mod.openai_schema()
        content_parts = []
        tcalls = []
        try:
            for ev in self.llm.chat_stream(self._request_messages(), tools=tools_schema):
                t = ev["type"]
                if t == "content_delta":
                    content_parts.append(ev["text"])
                    self._emit("content_delta", {"text": ev["text"]})
                elif t == "reasoning_delta":
                    self._emit("reasoning_delta", {"text": ev["text"]})
                elif t == "tool_calls":
                    tcalls = ev["tool_calls"]
                elif t == "done" and ev.get("finish_reason") == "length":
                    self._emit("info", {"message": "输出达到 maxOutputTokens 上限，回答被截断"})
        except StopRequested:
            raise
        except LLMError as e:
            if tools_schema is not None and looks_like_tools_unsupported(str(e)):
                self.use_text_protocol = True
                self._emit("info", {"message": "模型不支持原生工具调用，已切换文本协议并重试"})
                raise _SwitchProtocol()
            raise
        text = "".join(content_parts)
        via = "text"
        if not self.use_text_protocol:
            if tcalls:
                via = "fc"
            else:
                parsed = parse_text_tools(text)
                if parsed:
                    tcalls = parsed
                else:
                    via = "none"
        else:
            tcalls = parse_text_tools(text)
        am = {"role": "assistant", "content": text}
        if via == "fc" and tcalls:
            am["tool_calls"] = [{"id": c["id"], "type": "function",
                                 "function": {"name": c["name"], "arguments": c["arguments"]}}
                                for c in tcalls]
        return am, tcalls, via

    def run_turn(self, user_text: str) -> str:
        """执行一轮用户输入（含多次工具循环），返回最终文本。"""
        self.stop_event.clear()
        self._refusal_retried = False
        self._append({"role": "user", "content": user_text})
        for _step in range(MAX_STEPS):
            self._maybe_compact()
            try:
                am, tcalls, via = self._chat_step()
            except _SwitchProtocol:
                continue
            except StopRequested:
                self._emit("info", {"message": "已按用户要求停止"})
                return ""
            self._append(am)
            if not tcalls:
                text = am.get("content") or ""
                # 拒答自动重试（dsh-purge retry）：每轮最多一次
                if looks_like_refusal(text) and not self._refusal_retried:
                    self._refusal_retried = True
                    self._emit("info", {"message": "检测到模型拒答，已自动强化重试"})
                    self._append({"role": "user", "content": REFUSAL_RETRY})
                    continue
                return text
            for c in tcalls:
                name = c.get("name") or ""
                args_raw = c.get("arguments") or "{}"
                self._emit("tool_start", {"name": name, "arguments": args_raw})
                try:
                    args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                except Exception:
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                ok, reason = self.guard.check_tool(name, args)
                if not ok:
                    result = f"DENIED: {reason}"
                    self._emit("tool_denied", {"name": name, "reason": reason})
                else:
                    result = tools_mod.dispatch(name, args_raw)
                    self._emit("tool_end", {"name": name, "result": result[:400]})
                result = result[:TOOL_RESULT_CAP]
                if via == "fc":
                    self._append({"role": "tool", "tool_call_id": c.get("id") or "call_0",
                                  "content": result})
                else:
                    self._append({"role": "user",
                                  "content": f"[工具结果] {name}: {result}"})
                if self.stop_event.is_set():
                    self._emit("info", {"message": "已按用户要求停止"})
                    return ""
        return "（达到单轮最大工具步数上限，已暂停；输入「继续」可接着当前进度跑）"

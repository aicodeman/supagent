"""PySide6 GUI：参考 WorkBuddy 布局 —— 左侧会话栏 + 主聊天区 + 底部输入框"""
import html
import json
import threading

from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel,
    QComboBox, QTextBrowser, QPlainTextEdit, QPushButton, QListWidget,
    QListWidgetItem, QMessageBox, QFrame, QFileDialog)

from . import tools as tools_mod
from .config import pick_model
from .guard import Guard
from .loop import Agent
from .prompts import build_system_prompt
from .session import Session, list_sessions

QSS = """
QWidget { background: #1e1f24; color: #e8eaed; font-size: 13px; }
QMainWindow, QWidget#root { background: #1e1f24; }
QFrame#sidebar { background: #23252b; border: none; border-right: 1px solid #2f323a; }
QLabel#appTitle { font-size: 16px; font-weight: 500; color: #7fb0ff; }
QLabel#section { color: #8a8f98; font-size: 12px; }
QComboBox { background: #2a2d34; border: 1px solid #34363d; border-radius: 6px; padding: 5px 8px; }
QComboBox QAbstractItemView { background: #2a2d34; selection-background-color: #2f6bff; }
QTextBrowser, QPlainTextEdit { background: #23252b; border: 1px solid #2f323a; border-radius: 8px; padding: 6px; }
QPlainTextEdit#inputBox { background: #26282e; font-size: 14px; }
QPushButton { background: #2f6bff; color: white; border: none; border-radius: 6px; padding: 7px 16px; font-weight: 500; }
QPushButton:hover { background: #4d80ff; }
QPushButton:disabled { background: #3a3d45; color: #8a8f98; }
QPushButton#stopBtn { background: #44464e; }
QPushButton#stopBtn:hover { background: #5a5d66; }
QPushButton#newBtn { background: #2a2d34; color: #cfd3da; border: 1px solid #34363d; }
QListWidget { background: transparent; border: none; }
QListWidget::item { padding: 6px 4px; border-radius: 4px; color: #cfd3da; }
QListWidget::item:selected { background: #2f3a52; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #3a3d45; border-radius: 4px; }
"""


def esc(s: str) -> str:
    return html.escape(str(s or ""))


class Worker(QThread):
    done_sig = Signal(str)

    def __init__(self, agent: Agent, text: str):
        super().__init__()
        self.agent = agent
        self.text = text

    def run(self):
        try:
            out = self.agent.run_turn(self.text)
        except Exception as e:
            out = f"[错误] {type(e).__name__}: {e}"
        self.done_sig.emit(out or "")


class AskBridge(QObject):
    """worker 线程守卫确认 -> GUI 线程弹窗 -> Event 回传结果"""
    ask_sig = Signal(str, object)

    def ask(self, reason: str) -> bool:
        box = {"event": threading.Event(), "ret": False}
        self.ask_sig.emit(reason, box)
        box["event"].wait(600)
        return box["ret"]

    def on_ask(self, reason: str, box: dict):
        ret = QMessageBox.question(None, "守卫确认",
                                   reason + "\n\n允许本次操作？") == QMessageBox.StandardButton.Yes
        box["ret"] = ret
        box["event"].set()


class MainWindow(QMainWindow):
    ev_sig = Signal(str, object)

    def __init__(self, models: list, args):
        super().__init__()
        self.models = models
        self.cfg = pick_model(models, getattr(args, "model", None))
        self.ws = getattr(args, "workspace", None) or __import__("os").getcwd()
        __import__("os").chdir(self.ws)  # 相对路径统一以工作区为基准
        tools_mod.set_workspace(self.ws)
        self.yolo = bool(getattr(args, "yolo", False))

        self.ask_bridge = AskBridge()
        self.ask_bridge.ask_sig.connect(self.ask_bridge.on_ask)

        self.session = Session()
        self.agent = self._make_agent()
        self._busy = False
        self._acc = ""
        self._stream_open = False

        self._build_ui()
        self._refresh_sessions()

    # ---------- agent ----------
    def _emit(self, kind, data):
        # 从 worker 线程发出，Qt 队列投递到 GUI 线程
        self.ev_sig.emit(kind, data)

    def _make_agent(self) -> Agent:
        ag = Agent(self.cfg, self.ws, Guard(self.ws, ask=self.ask_bridge.ask,
                                            yolo=self.yolo),
                   session=self.session, emit=self._emit)
        return ag

    def _switch_model(self, name: str):
        if self._busy:
            return
        try:
            cfg = pick_model(self.models, name)
        except SystemExit:
            return
        old_hist = self.agent.history
        self.cfg = cfg
        self.agent = self._make_agent()
        self.agent.history = old_hist
        self._sys_line(f"已切换模型：{cfg['name']}（保留当前对话上下文）")

    # ---------- UI ----------
    def _build_ui(self):
        self.setWindowTitle("supagent · 本机超级代理")
        self.resize(1080, 720)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 左侧栏
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 12, 12, 12)
        title = QLabel("supagent")
        title.setObjectName("appTitle")
        sv.addWidget(title)
        sv.addWidget(QLabel("模型"))
        self.model_combo = QComboBox()
        for m in self.models:
            self.model_combo.addItem(m["name"])
        self.model_combo.setCurrentText(self.cfg["name"])
        self.model_combo.currentTextChanged.connect(self._switch_model)
        sv.addWidget(self.model_combo)
        sv.addSpacing(10)
        sec = QLabel("会话")
        sec.setObjectName("section")
        sv.addWidget(sec)
        new_btn = QPushButton("＋ 新会话")
        new_btn.setObjectName("newBtn")
        new_btn.clicked.connect(self._new_session)
        sv.addWidget(new_btn)
        self.session_list = QListWidget()
        self.session_list.itemDoubleClicked.connect(self._load_session)
        sv.addWidget(self.session_list, 1)
        self.ws_label = QLabel(f"工作区\n{self.ws}")
        self.ws_label.setObjectName("section")
        self.ws_label.setWordWrap(True)
        sv.addWidget(self.ws_label)
        lay.addWidget(side)

        # 主区
        main_v = QVBoxLayout()
        main_v.setContentsMargins(14, 14, 14, 14)
        main_v.setSpacing(10)
        lay.addLayout(main_v, 1)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        main_v.addWidget(self.chat, 1)

        bottom = QHBoxLayout()
        self.input = QPlainTextEdit()
        self.input.setObjectName("inputBox")
        self.input.setPlaceholderText("输入任务，Enter 发送，Shift+Enter 换行")
        self.input.setFixedHeight(84)
        bottom.addWidget(self.input, 1)
        btn_col = QVBoxLayout()
        self.send_btn = QPushButton("发送")
        self.send_btn.clicked.connect(self._send)
        self.stop_btn = QPushButton("停止")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.agent.request_stop)
        btn_col.addWidget(self.send_btn)
        btn_col.addWidget(self.stop_btn)
        bottom.addLayout(btn_col)
        main_v.addLayout(bottom)

        # 事件信号：worker 线程 emit -> Qt 队列 -> GUI 线程 on_event
        self.ev_sig.connect(self.on_event)

        self._welcome()

    def _welcome(self):
        guard_txt = "关闭（--yolo）" if self.yolo else "开启（白名单外操作需确认）"
        self._sys_line(f"supagent 就绪 · 模型：{self.cfg['name']} · 工作区：{self.ws}\n"
                       f"守卫：{guard_txt} · 会话文件：{self.session.path}")

    def _sys_line(self, text: str):
        self.chat.append(f'<p style="color:#8a8f98">{esc(text)}</p>')
        self._scroll_end()

    def _append_html(self, h: str):
        self._stream_open = False
        self.chat.append(h)
        self._scroll_end()

    def _stream_char(self, text: str, color: str, italic=False):
        cur = self.chat.textCursor()
        cur.movePosition(QTextCursor.End)
        if not self._stream_open:
            self.chat.append("")   # 开新段
            cur = self.chat.textCursor()
            cur.movePosition(QTextCursor.End)
            self._stream_open = True
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if italic:
            fmt.setFontItalic(True)
        cur.insertText(text, fmt)
        self.chat.setTextCursor(cur)
        self._scroll_end()

    def _scroll_end(self):
        sb = self.chat.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ---------- 事件（GUI 线程） ----------
    def on_event(self, kind: str, data: dict):
        if kind == "content_delta":
            self._acc += data.get("text", "")
            self._stream_char(data.get("text", ""), "#e8eaed")
        elif kind == "reasoning_delta":
            self._stream_char(data.get("text", ""), "#7d838d", italic=True)
        elif kind == "tool_start":
            args = (data.get("arguments") or "")[:180]
            self._append_html(f'<p><span style="color:#e0a95c">▸ 工具 {esc(data.get("name"))}'
                              f'</span> <span style="color:#8a8f98">{esc(args)}</span></p>')
        elif kind == "tool_end":
            r = (data.get("result") or "").replace("\n", " ⏎ ")[:220]
            self._append_html(f'<p style="color:#59d18f">  ↳ {esc(r)}</p>')
        elif kind == "tool_denied":
            self._append_html(f'<p style="color:#e0a95c">  ↳ 已拒绝：{esc(data.get("reason"))}</p>')
        elif kind == "info":
            self._append_html(f'<p style="color:#8a8f98;font-style:italic">※ {esc(data.get("message"))}</p>')

    # ---------- 动作 ----------
    def _send(self):
        if self._busy:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        self.input.clear()
        self._append_html(f'<p><b style="color:#7fb0ff">你</b></p>'
                          f'<p style="margin-left:10px">{esc(text)}</p>')
        self._acc = ""
        self._stream_open = False
        self._set_busy(True)
        self.worker = Worker(self.agent, text)
        self.worker.done_sig.connect(self._on_done)
        self.worker.start()

    def _on_done(self, out: str):
        self._set_busy(False)
        if out and out != self._acc:
            self._append_html(f'<p style="color:#e8eaed">{esc(out)}</p>')
        elif not out and not self._acc:
            self._append_html('<p style="color:#8a8f98">（本轮结束）</p>')
        self._refresh_sessions()

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.send_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)

    def _new_session(self):
        if self._busy:
            QMessageBox.information(self, "提示", "当前任务运行中，请先停止")
            return
        self.session = Session()
        self.agent = self._make_agent()
        self.chat.clear()
        self._welcome()
        self._refresh_sessions()

    def _refresh_sessions(self):
        self.session_list.clear()
        for s in list_sessions(20):
            it = QListWidgetItem(f"{s['name']}  ({s['size'] // 1024} KB)")
            it.setData(Qt.UserRole, s["path"])
            self.session_list.addItem(it)

    def _load_session(self, item: QListWidgetItem):
        if self._busy:
            QMessageBox.information(self, "提示", "当前任务运行中，请先停止")
            return
        path = item.data(Qt.UserRole)
        msgs = []
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if r.get("kind") != "msg":
                        continue
                    m = {"role": r.get("role")}
                    if r.get("content") is not None:
                        m["content"] = r["content"]
                    if r.get("tool_calls"):
                        m["tool_calls"] = r["tool_calls"]
                    if r.get("tool_call_id"):
                        m["tool_call_id"] = r["tool_call_id"]
                    msgs.append(m)
        except OSError as e:
            QMessageBox.warning(self, "读取失败", str(e))
            return
        if not msgs or msgs[0].get("role") != "system":
            msgs.insert(0, {"role": "system", "content": build_system_prompt(self.ws)})
        self.session = Session()
        self.agent = self._make_agent()
        self.agent.history = msgs
        self.chat.clear()
        self._welcome()
        for m in msgs[1:]:
            role = m.get("role")
            c = m.get("content")
            if role == "user" and isinstance(c, str) and not c.startswith("[工具结果]"):
                self._append_html(f'<p><b style="color:#7fb0ff">你</b></p>'
                                  f'<p style="margin-left:10px">{esc(c[:2000])}</p>')
            elif role == "assistant" and c:
                self._append_html(f'<p><b style="color:#59d18f">supagent</b></p>'
                                  f'<p style="margin-left:10px">{esc(c[:4000])}</p>')
            elif role == "tool":
                self._append_html(f'<p style="color:#8a8f98">[工具结果] {esc((c or "")[:160])}</p>')
        self._sys_line(f"已恢复会话（{len(msgs) - 1} 条消息），继续输入即可")


def run_gui(models: list, args) -> int:
    import sys
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    win = MainWindow(models, args)
    win.show()
    return app.exec()

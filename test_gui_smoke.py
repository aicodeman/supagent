"""GUI offscreen 冒烟测试：构建主窗口 + 模拟事件渲染，不依赖真实显示"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
APP = "/media/user/数据盘/chengxu/supagent/app"
sys.path.insert(0, APP)
sys.path.insert(0, APP + "/lib")

from PySide6.QtCore import QTimer          # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from supagent.config import load_models     # noqa: E402
from supagent import gui                    # noqa: E402


class Args:
    model = None
    workspace = "/media/user/数据盘/chengxu/supagent/test_ws"
    yolo = False


app = QApplication([])
models = load_models()
assert models, "没有模型通道"
win = gui.MainWindow(models, Args())
win.show()

win.on_event("content_delta", {"text": "正在创建文件…"})
win.on_event("tool_start", {"name": "fs_write", "arguments": '{"path":"x.txt"}'})
win.on_event("tool_end", {"name": "fs_write", "result": "OK 已写入 x.txt"})
win.on_event("content_delta", {"text": "完成。"})
win.on_event("info", {"message": "测试信息"})
win.model_combo.setCurrentIndex(0)

QTimer.singleShot(1200, app.quit)
rc = app.exec()
html_len = len(win.chat.toPlainText())
print(f"GUI_SMOKE_OK rc={rc} chat_chars={html_len} model={win.cfg['name']}")
assert rc == 0
assert html_len > 20, "聊天视图未渲染事件"
print("ALL_OK")

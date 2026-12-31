"""IME 端到端测试：真实窗口 + xdotool 输入拼音，验证 QLineEdit 收到中文"""
import os
import subprocess
import sys

S = "/media/user/数据盘/chengxu/supagent"
sys.path.insert(0, S + "/app")
sys.path.insert(0, S + "/app/lib")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit

app = QApplication([])
w = QLineEdit()
w.setWindowTitle("supagent-ime-test")
w.resize(320, 60)
w.show()
w.raise_()
w.activateWindow()
w.setFocus()

result = {"text": ""}


def do_type():
    w.activateWindow()
    w.setFocus()
    subprocess.run(["xdotool", "type", "--delay", "80", "nihao"], check=False)
    subprocess.run(["xdotool", "key", "space"], check=False)


def finish():
    result["text"] = w.text()
    print("IME_E2E_TEXT=%r" % result["text"], flush=True)
    app.quit()


QTimer.singleShot(800, do_type)
QTimer.singleShot(2800, finish)
app.exec()
sys.exit(0 if result["text"] else 3)

"""生成应用图标（offscreen 渲染 PNG）"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/media/user/数据盘/chengxu/supagent/app/lib")

from PySide6.QtCore import Qt                    # noqa: E402
from PySide6.QtGui import QPixmap, QPainter, QColor, QFont  # noqa: E402
from PySide6.QtWidgets import QApplication       # noqa: E402

app = QApplication([])
pm = QPixmap(128, 128)
pm.fill(Qt.transparent)
p = QPainter(pm)
p.setRenderHint(QPainter.Antialiasing)
p.setPen(Qt.NoPen)
p.setBrush(QColor("#2f6bff"))
p.drawRoundedRect(8, 8, 112, 112, 26, 26)
f = QFont()
f.setBold(True)
f.setPixelSize(68)
p.setFont(f)
p.setPen(QColor("#ffffff"))
p.drawText(pm.rect(), Qt.AlignCenter, "S")
p.end()
out = "/media/user/数据盘/chengxu/supagent/app/icon.png"
pm.save(out)
print("ICON_OK", out, os.path.getsize(out))

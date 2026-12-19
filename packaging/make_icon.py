"""Erzeugt packaging/icon.png (1024x1024). Einmalig ausführen oder eigenes Icon ablegen."""
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen

app = QGuiApplication(sys.argv)
S = 1024
img = QImage(S, S, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing)
g = QLinearGradient(0, 0, S, S)
g.setColorAt(0, QColor("#3b82f6"))
g.setColorAt(1, QColor("#1e40af"))
p.setBrush(QBrush(g))
p.setPen(Qt.NoPen)
p.drawRoundedRect(QRectF(64, 64, S - 128, S - 128), 200, 200)
# Schallwelle links
p.setBrush(QColor("white"))
bars = [120, 260, 400, 260, 160]
for i, h in enumerate(bars):
    x = 190 + i * 70
    p.drawRoundedRect(QRectF(x, S / 2 - h / 2, 40, h), 20, 20)
# Textzeilen rechts
pen = QPen(QColor("white"), 44, Qt.SolidLine, Qt.RoundCap)
p.setPen(pen)
for i, w in enumerate([240, 200, 240, 150]):
    y = 360 + i * 100
    p.drawLine(600, y, 600 + w, y)
p.end()
out = Path(__file__).with_name("icon.png")
img.save(str(out))
print(out)

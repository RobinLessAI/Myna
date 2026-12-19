"""Erzeugt packaging/icon.png (1024 x 1024) aus myna/assets/logo.svg.

Aufruf aus dem Projektordner:  python packaging/make_icon.py
"""
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
app = QGuiApplication(sys.argv)
S, M = 1024, 64          # Größe und Rand (wie bei Mac-Programmsymbolen üblich)
img = QImage(S, S, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.Antialiasing)
QSvgRenderer(str(ROOT / "myna" / "assets" / "logo.svg")).render(p, QRectF(M, M, S - 2 * M, S - 2 * M))
p.end()
out = ROOT / "packaging" / "icon.png"
img.save(str(out))
print(out)

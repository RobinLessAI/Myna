"""Erzeugt die Programmsymbole aus myna/assets/logo.svg.

- packaging/icon.png      (1024 x 1024) für Windows und Linux
- packaging/icon_mac.png  (1024 x 1024) für den Mac nach Apples Vorlage: Kachel 824 x 824
  mittig mit weichem Schatten, damit Myna im Dock genauso groß wirkt wie andere Programme.

Aufruf aus dem Projektordner:  python packaging/make_icon.py
"""
import sys
from pathlib import Path

from PIL import Image, ImageFilter
from PySide6.QtCore import QBuffer, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
S = 1024


def render(margin: int) -> Image.Image:
    img = QImage(S, S, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(ROOT / "myna" / "assets" / "logo.svg")).render(
        p, QRectF(margin, margin, S - 2 * margin, S - 2 * margin))
    p.end()
    buf = QBuffer()
    buf.open(QBuffer.ReadWrite)
    img.save(buf, "PNG")
    from io import BytesIO
    return Image.open(BytesIO(bytes(buf.data()))).convert("RGBA")


app = QGuiApplication(sys.argv)

# Windows/Linux: schmaler Rand
render(64).save(ROOT / "packaging" / "icon.png")

# Mac: Apple-Raster (Kachel 824 px, 100 px Rand) mit Schatten wie bei den Systemprogrammen
tile = render(100)
alpha = tile.getchannel("A")
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
shadow.putalpha(alpha.point(lambda a: int(a * 0.30)))
shadow = shadow.transform((S, S), Image.AFFINE, (1, 0, 0, 0, 1, -12)).filter(ImageFilter.GaussianBlur(14))
mac = Image.alpha_composite(shadow, tile)
mac.save(ROOT / "packaging" / "icon_mac.png")
print("icon.png, icon_mac.png erstellt")

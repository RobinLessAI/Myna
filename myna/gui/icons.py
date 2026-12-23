"""Symbole (Linien-Icons) als SVG – werden in beliebiger Farbe gezeichnet."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .. import config

PATHS = {
    "sidebar": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "archive": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>'
               '<path d="M16 13H8M16 17H8M10 9H8"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v1a7 7 0 0 1-14 0v-1"/><path d="M12 18v4"/>',
    "chat": '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.5 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8A8.5 8.5 0 0 1 '
            '12.5 3h.5a8.5 8.5 0 0 1 8 8z"/>',
    "templates": '<rect x="3" y="3" width="18" height="7" rx="1.5"/><rect x="3" y="14" width="9" height="7" rx="1.5"/>'
                 '<rect x="16" y="14" width="5" height="7" rx="1.5"/>',
    "settings": '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "back": '<path d="m15 18-6-6 6-6"/>',
    "close": '<path d="M18 6 6 18M6 6l12 12"/>',
    "merge": '<path d="M5 4c0 6 7 5 7 11"/><path d="M19 4c0 6-7 5-7 11"/><path d="M12 13v7"/>'
             '<path d="m8.5 17 3.5 3.5 3.5-3.5"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "upload": '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    "download": '<path d="M12 4v12"/><path d="m7 11 5 5 5-5"/><path d="M4 20h16"/>',
    "wave": '<path d="M4 10v4M8 6v12M12 9v6M16 4v16M20 10v4"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 '
            '2 2v1"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "trash": '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
    "send": '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7"/>'
             '<path d="M18 14a6 6 0 0 1 3.5 6"/>',
}
FILLED = {
    "sparkle": '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
    "play": '<path d="M7 4.5v15l13-7.5z"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "dot": '<circle cx="12" cy="12" r="6"/>',
}


def svg(name: str, color: str, stroke: float = 1.8) -> bytes:
    if name in FILLED:
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{color}">'
                f'{FILLED[name]}</svg>').encode()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>').encode()


def _render(data: bytes, size: int, scale: float = 2.0) -> QPixmap:
    px = int(size * scale)
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(data)).render(p, QRectF(0, 0, px, px))
    p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(scale)
    return pm


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = "#374151", size: int = 18, stroke: float = 1.8) -> QPixmap:
    return _render(svg(name, color, stroke), size)


@lru_cache(maxsize=512)
def icon(name: str, color: str = "#374151", size: int = 18, active: str | None = None,
         stroke: float = 1.8) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke), QIcon.Normal, QIcon.Off)
    if active:
        ic.addPixmap(pixmap(name, active, size, stroke), QIcon.Normal, QIcon.On)
    ic.addPixmap(pixmap(name, "#c0c4cc", size, stroke), QIcon.Disabled)
    return ic


def asset(name: str):
    """Datei aus myna/assets – im Entwicklungsmodus und im fertigen Programm."""
    return config.resource_dir() / "myna" / "assets" / name


@lru_cache(maxsize=16)
def logo(size: int = 32) -> QPixmap:
    return _render(asset("logo.svg").read_bytes(), size, 3.0)


def logo_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_render(asset("logo.svg").read_bytes(), s, 1.0))
    return ic


ICON_SIZE = QSize(18, 18)

"""Farben, Schriften und Stylesheet (rotes Myna-Design)."""
from __future__ import annotations

ACCENT = "#e11d48"
ACCENT_HOVER = "#be123c"
ACCENT_DARK = "#9f1239"
ACCENT_LIGHT = "#fff1f2"
ACCENT_SOFT = "#ffe4e6"
ACCENT_LINE = "#fecdd3"
TEXT = "#111827"
TEXT_2 = "#374151"
MUTED = "#6b7280"
BORDER = "#e3e6ee"
BORDER_SOFT = "#eceef3"
SIDEBAR_BG = "#f7f8fa"
CONTENT_BG = "#fafbfc"
REC_RED = "#ef4444"
OK_GREEN = "#059669"
OK_BG = "#ecfdf5"

# Sprecherfarben: bewusst nicht rot, damit kein Sprecher wie eine Warnung aussieht
SPEAKER_COLORS = [
    ("#6366f1", "#4338ca", "#eef2ff"),   # Blau
    ("#14b8a6", "#0f766e", "#f0fdfa"),   # Türkis
    ("#f97316", "#c2410c", "#fff7ed"),   # Orange
    ("#8b5cf6", "#6d28d9", "#f5f3ff"),   # Violett
    ("#0ea5e9", "#0369a1", "#f0f9ff"),   # Hellblau
    ("#84cc16", "#4d7c0f", "#f7fee7"),   # Grün
    ("#eab308", "#a16207", "#fefce8"),   # Gelb
    ("#64748b", "#334155", "#f1f5f9"),   # Grau
]


def speaker_color(i: int | None) -> tuple[str, str, str]:
    """(Punktfarbe, Textfarbe, Hintergrund) für Sprecher i."""
    if i is None:
        return (MUTED, TEXT_2, "#f3f4f6")
    return SPEAKER_COLORS[i % len(SPEAKER_COLORS)]


STYLESHEET = f"""
* {{ font-size: 14px; color: {TEXT}; }}
QMainWindow, QDialog {{ background: #ffffff; }}
QToolTip {{ background: #111827; color: #ffffff; border: none; padding: 6px 8px; border-radius: 6px; }}

/* Seitenleiste */
#Sidebar {{ background: {SIDEBAR_BG}; border-right: 1px solid {BORDER_SOFT}; }}
#Sidebar QLabel#Brand {{ font-size: 16px; font-weight: 700; }}
#Sidebar QLabel#SectionLabel {{ font-size: 11px; font-weight: 700; color: {MUTED}; letter-spacing: 1px; }}
QPushButton#Nav {{ text-align: left; border: none; border-radius: 9px; padding: 9px 10px;
                   background: transparent; color: {TEXT_2}; }}
QPushButton#Nav:hover {{ background: #eef0f4; }}
QPushButton#Nav:checked {{ background: {ACCENT_SOFT}; color: {ACCENT_HOVER}; font-weight: 600; }}
QPushButton#Recent {{ text-align: left; border: none; border-radius: 8px; padding: 6px 10px;
                      background: transparent; }}
QPushButton#Recent:hover {{ background: #eef0f4; }}
QPushButton#Recent:checked {{ background: {ACCENT_SOFT}; }}
#OfflineCard {{ background: #ffffff; border: 1px solid {BORDER}; border-radius: 12px; }}

/* Schaltflächen */
QPushButton {{ border: 1px solid {BORDER}; background: #ffffff; border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover {{ background: #f3f4f6; }}
QPushButton:disabled {{ color: #9ca3af; background: #f9fafb; border-color: #eceef3; }}
QPushButton#Primary {{ border: none; background: {ACCENT}; color: #ffffff; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: #fda4af; color: #ffffff; }}
QPushButton#Danger {{ border: none; background: #1f2937; color: #ffffff; font-weight: 600; }}
QPushButton#Danger:hover {{ background: #111827; }}
QPushButton#Ghost {{ border: 1px solid transparent; background: transparent; }}
QPushButton#Ghost:hover {{ background: #f3f4f6; }}
QPushButton#Chip {{ border: 1px solid {BORDER}; background: #ffffff; border-radius: 15px; padding: 5px 12px;
                    font-size: 13px; }}
QPushButton#Chip:hover {{ border-color: #fda4af; color: {ACCENT_HOVER}; }}
QPushButton#Chip:checked {{ border-color: {ACCENT}; background: {ACCENT_LIGHT}; color: {ACCENT_HOVER}; }}
QPushButton#Seg {{ border: none; background: transparent; border-radius: 7px; padding: 6px 16px; color: {MUTED};
                   font-weight: 500; }}
QPushButton#Seg:checked {{ background: #ffffff; color: {TEXT}; font-weight: 600; }}
QPushButton#Seg:hover:!checked {{ color: {TEXT}; }}
#SegBar {{ background: #f1f2f6; border-radius: 10px; }}

/* Eingaben */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{ border: 1px solid {BORDER}; border-radius: 9px;
    padding: 7px 10px; background: #ffffff; selection-background-color: {ACCENT_LINE}; selection-color: {TEXT}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: #fb7185; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ border: 1px solid {BORDER}; selection-background-color: {ACCENT_LIGHT};
    selection-color: {TEXT}; outline: none; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #c4c9d4; border-radius: 4px; background: #fff; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
    image: url(:/myna/check.svg); }}
QTextBrowser {{ border: none; background: transparent; }}

/* Karten und Flächen */
#Card {{ background: #ffffff; border: 1px solid {BORDER_SOFT}; border-radius: 14px; }}
#CardSelected {{ background: {ACCENT_LIGHT}; border: 2px solid {ACCENT}; border-radius: 14px; }}
#Content {{ background: {CONTENT_BG}; }}
#Header {{ background: #ffffff; border-bottom: 1px solid {BORDER_SOFT}; }}
#DropZone {{ background: #ffffff; border: 1.5px dashed #f4c2cb; border-radius: 16px; }}
#DropZone[hover="true"] {{ background: {ACCENT_LIGHT}; border-color: {ACCENT}; }}
#Banner {{ background: {ACCENT_LIGHT}; border: 1px solid {ACCENT_LINE}; border-radius: 10px; }}
#Warn {{ background: #fef3c7; border-radius: 8px; color: #92400e; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Small {{ color: {MUTED}; font-size: 12px; }}
QLabel#H1 {{ font-size: 15px; font-weight: 650; }}
QLabel#H2 {{ font-size: 15px; font-weight: 650; }}
QLabel#Title {{ font-size: 20px; font-weight: 700; }}

QProgressBar {{ border: none; background: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; }}
QProgressBar#Meter {{ background: #eef0f4; border-radius: 4px; }}
QProgressBar#Meter::chunk {{ background: #22c55e; border-radius: 4px; }}
QSlider {{ min-height: 20px; }}
QSlider::groove:horizontal {{ height: 4px; background: #e5e7eb; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ height: 4px; background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: {ACCENT}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {ACCENT_LINE}; width: 12px; height: 12px; margin: -6px 0;
    border-radius: 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #d1d5db; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QMenu {{ background: #fff; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_LIGHT}; color: {TEXT}; }}
"""


def apply(app) -> None:
    """Farben und Stylesheet auf das ganze Programm anwenden."""
    from PySide6.QtGui import QColor, QFont, QPalette

    from .icons import asset

    check = asset("check.svg").as_posix()
    app.setStyleSheet(STYLESHEET.replace(":/myna/check.svg", check))
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#ffffff"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.Link, QColor(ACCENT_HOVER))
    app.setPalette(pal)
    f = app.font()
    if f.pointSizeF() < 10:
        f.setPointSizeF(10)
    f.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(f)

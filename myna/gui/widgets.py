"""Kleine, wiederverwendbare Bausteine der Oberfläche."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget, QWidgetItem)

from . import icons, theme


def label(text: str = "", obj: str | None = None, wrap: bool = False, rich: bool = False) -> QLabel:
    lbl = QLabel(text)
    if obj:
        lbl.setObjectName(obj)
    if wrap:
        lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.RichText if rich else Qt.PlainText)
    return lbl


def button(text: str = "", obj: str | None = None, icon: str | None = None, color: str | None = None,
           slot=None, tip: str | None = None, size: int = 16) -> QPushButton:
    b = QPushButton(text)
    if obj:
        b.setObjectName(obj)
    if icon:
        c = color or ("#ffffff" if obj in ("Primary", "Danger") else theme.TEXT_2)
        b.setIcon(icons.icon(icon, c, size))
        b.setIconSize(QSize(size, size))
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip if not text else text)
    b.setCursor(Qt.PointingHandCursor)
    return b


def icon_button(icon: str, tip: str, slot=None, color: str = theme.TEXT_2, size: int = 16,
                box: int = 34) -> QPushButton:
    b = button("", "Ghost", icon, color, slot, tip, size)
    b.setFixedSize(box, box)
    return b


def card(obj: str = "Card") -> QFrame:
    f = QFrame()
    f.setObjectName(obj)
    return f


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {theme.BORDER_SOFT};")
    return f


def hbox(*widgets, spacing: int = 8, margins=(0, 0, 0, 0), stretch_at: int | None = None) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for i, w in enumerate(widgets):
        if i == stretch_at:
            lay.addStretch(1)
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, QLayout):
            lay.addLayout(w)
        else:
            lay.addWidget(w)
    return lay


class SegBar(QFrame):
    """Umschalter in der Mitte oben (Transkript | Zusammenfassung | Download)."""

    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("SegBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in items:
            b = QPushButton(text)
            b.setObjectName("Seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        self.setAccessibleName("Ansicht wählen")

    def set_current(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def current(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return ""


class ElideLabel(QLabel):
    """Einzeiliger Text, der bei Platzmangel mit „…“ endet, statt das Fenster breiter zu machen."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._full = ""

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._fit()

    def _fit(self) -> None:
        self.ensurePolished()       # sonst rechnet Qt mit der Schrift ohne Stylesheet
        self.setText(elide(self._full, self, self.width()))

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self._fit()


class Toast(QLabel):
    """Kurze Meldung unten in der Mitte des Fensters."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setStyleSheet("background:#111827; color:#ffffff; border-radius:10px; padding:10px 16px; font-size:13px;")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.hide()
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self.setAccessibleName("Meldung")

    def show_text(self, text: str, ms: int = 3200, bottom: int = 0) -> None:
        """bottom: so viele Pixel am unteren Rand frei lassen (Abspielleiste)."""
        self.setText("✓  " + text if not text.startswith(("⚠", "✓")) else text)
        p = self.parentWidget()
        w = min(560, int(p.width() * 0.8))
        self.setFixedWidth(w)
        self.adjustSize()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 24 - bottom)
        self.raise_()
        self.show()
        self._timer.start(ms)


class FlowLayout(QLayout):
    """Ordnet Elemente nebeneinander an und bricht bei Platzmangel um (für Chips)."""

    def __init__(self, parent=None, spacing: int = 8):
        super().__init__(parent)
        self._items: list = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientations(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):  # noqa: N802
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, r: QRect, test: bool) -> int:
        x, y, line = r.x(), r.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            nx = x + hint.width() + self._sp
            if nx - self._sp > r.right() and line > 0:
                x, y = r.x(), y + line + self._sp
                nx = x + hint.width() + self._sp
                line = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line = max(line, hint.height())
        return y + line - r.y()


def clear_layout(lay: QLayout) -> None:
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            clear_layout(it.layout())


def elide(text: str, widget: QWidget, width: int) -> str:
    return QFontMetrics(widget.font()).elidedText(text, Qt.ElideRight, width)


def esc(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

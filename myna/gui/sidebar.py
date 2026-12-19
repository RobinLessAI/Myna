"""Seitenleiste mit Menü – ein- und ausklappbar."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import archive, config
from . import icons, theme
from .widgets import button, clear_layout, elide, label

OPEN_W, CLOSED_W = 248, 68

NAV = [
    ("archive", "Archiv", "archive"),
    ("record", "Aufnehmen", "mic"),
    ("chat", "Chatbot", "chat"),
    ("templates", "Vorlagen", "templates"),
    ("settings", "Einstellungen", "settings"),
]


class Sidebar(QFrame):
    navigate = Signal(str)          # Seite
    new_doc = Signal()
    open_entry = Signal(str)        # Archiv-ID
    show_info = Signal()
    toggled = Signal(bool)

    def __init__(self, open_: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.is_open = open_
        self._recents: list[tuple[str, str]] = []
        self._current_entry: str | None = None
        self._rec_text = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.addStretch(1)
        self.toggle_btn = QPushButton()
        self.toggle_btn.setObjectName("Ghost")
        self.toggle_btn.setIcon(icons.icon("sidebar", theme.MUTED, 18))
        self.toggle_btn.setFixedSize(32, 32)
        self.toggle_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle)
        top.addWidget(self.toggle_btn)
        lay.addLayout(top)

        brand = QHBoxLayout()
        brand.setContentsMargins(4, 4, 4, 10)
        brand.setSpacing(10)
        self.logo = QLabel()
        self.logo.setPixmap(icons.logo(32))
        self.logo.setFixedSize(32, 32)
        self.logo.setAccessibleName(config.APP_NAME)
        brand.addWidget(self.logo)
        self.brand = label(config.APP_NAME, "Brand")
        brand.addWidget(self.brand, 1)
        lay.addLayout(brand)

        self.new_btn = button("Neue Aufnahme", "Primary", "plus", slot=self.new_doc.emit, size=17)
        self.new_btn.setMinimumHeight(38)
        lay.addWidget(self.new_btn)
        lay.addSpacing(8)

        self.group = QButtonGroup(self)
        self.group.setExclusive(False)
        self.nav: dict[str, QPushButton] = {}
        for key, text, ic in NAV:
            b = QPushButton(text)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setIcon(icons.icon(ic, theme.TEXT_2, 18, active=theme.ACCENT_HOVER))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            b.setProperty("full", text)
            self.nav[key] = b
            lay.addWidget(b)

        lay.addSpacing(14)
        self.recent_label = label("ZULETZT", "SectionLabel")
        self.recent_label.setContentsMargins(10, 0, 0, 4)
        lay.addWidget(self.recent_label)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(2)
        lay.addLayout(self.recent_box)
        lay.addStretch(1)

        self.info_btn = QPushButton("Information")
        self.info_btn.setObjectName("Nav")
        self.info_btn.setIcon(icons.icon("info", theme.TEXT_2, 18))
        self.info_btn.setIconSize(QSize(18, 18))
        self.info_btn.setCursor(Qt.PointingHandCursor)
        self.info_btn.setProperty("full", "Information")
        self.info_btn.clicked.connect(self.show_info.emit)
        lay.addWidget(self.info_btn)
        lay.addSpacing(6)

        self.offline = QFrame()
        self.offline.setObjectName("OfflineCard")
        ol = QHBoxLayout(self.offline)
        ol.setContentsMargins(10, 10, 10, 10)
        ol.setSpacing(10)
        lock = QLabel()
        lock.setPixmap(icons.pixmap("lock", theme.OK_GREEN, 15, 2.2))
        lock.setFixedSize(26, 26)
        lock.setAlignment(Qt.AlignCenter)
        lock.setStyleSheet(f"background:{theme.OK_BG}; border-radius:7px;")
        ol.addWidget(lock, 0, Qt.AlignTop)
        self.offline_text = label("", wrap=True, rich=True)
        ol.addWidget(self.offline_text, 1)
        lay.addWidget(self.offline)
        self.offline_icon = QLabel()
        self.offline_icon.setPixmap(icons.pixmap("lock", theme.OK_GREEN, 15, 2.2))
        self.offline_icon.setFixedSize(36, 32)
        self.offline_icon.setAlignment(Qt.AlignCenter)
        self.offline_icon.setStyleSheet(f"background:{theme.OK_BG}; border-radius:8px;")
        self.offline_icon.setToolTip("Offline – alle Daten bleiben auf diesem Computer")
        lay.addWidget(self.offline_icon, 0, Qt.AlignHCenter)

        self.set_profile_name("")
        self._apply_open()

    # ------------------------------------------------------------------
    def toggle(self) -> None:
        self.is_open = not self.is_open
        self._apply_open()
        self.toggled.emit(self.is_open)

    def _apply_open(self) -> None:
        o = self.is_open
        self.setFixedWidth(OPEN_W if o else CLOSED_W)
        tip = "Seitenleiste einklappen" if o else "Seitenleiste ausklappen"
        self.toggle_btn.setToolTip(tip)
        self.toggle_btn.setAccessibleName(tip)
        self.brand.setVisible(o)
        self.new_btn.setText("Neue Aufnahme" if o else "")
        self.new_btn.setToolTip("" if o else "Neue Aufnahme")
        for b in list(self.nav.values()) + [self.info_btn]:
            full = b.property("full")
            b.setText(self._nav_text(b) if o else "")
            b.setToolTip("" if o else full)
            b.setAccessibleName(full)
        self.recent_label.setVisible(o)
        self.offline.setVisible(o)
        self.offline_icon.setVisible(not o)
        self._render_recents()

    def _nav_text(self, b: QPushButton) -> str:
        full = b.property("full")
        if b is self.nav.get("record") and self._rec_text:
            return f"{full}   ● {self._rec_text}"
        return full

    def set_current(self, page: str, entry_id: str | None = None) -> None:
        for k, b in self.nav.items():
            b.setChecked(k == page)
        self._current_entry = entry_id
        self._render_recents()

    def set_recording(self, text: str) -> None:
        """Zeigt beim Aufnehmen die Zeit neben „Aufnehmen“ (leer = keine Aufnahme)."""
        self._rec_text = text
        b = self.nav["record"]
        b.setIcon(icons.icon("mic", theme.REC_RED if text else theme.TEXT_2, 18,
                             active=theme.REC_RED if text else theme.ACCENT_HOVER))
        if self.is_open:
            b.setText(self._nav_text(b))
        b.setToolTip(f"Aufnahme läuft: {text}" if text else ("" if self.is_open else "Aufnehmen"))

    def set_profile_name(self, name: str) -> None:
        title = f"Offline · Profil {name}" if name else "Offline"
        self.offline_text.setText(f"<b>{title}</b><br><span style='color:{theme.MUTED}; font-size:12px'>"
                                  "Alle Daten bleiben auf diesem Computer.</span>")

    def set_recents(self, entries: list[archive.Entry]) -> None:
        self._recents = [(e.id, e.name, archive.rel_day(e.created_dt)) for e in entries[:3]]
        self._render_recents()

    def _render_recents(self) -> None:
        clear_layout(self.recent_box)
        if not self.is_open:
            return
        for eid, name, when in self._recents:
            b = QPushButton()
            b.setObjectName("Recent")
            b.setCheckable(True)
            b.setChecked(eid == self._current_entry)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(name)
            b.setAccessibleName(f"{name}, {when}")
            inner = QVBoxLayout(b)
            inner.setContentsMargins(10, 6, 10, 6)
            inner.setSpacing(0)
            n = QLabel(elide(name, b, OPEN_W - 60))
            n.setTextFormat(Qt.PlainText)   # Dateinamen nie als HTML deuten
            n.setStyleSheet("font-size:13px; background:transparent;")
            w = QLabel(when)
            w.setStyleSheet(f"font-size:11px; color:{theme.MUTED}; background:transparent;")
            for lbl in (n, w):
                lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
                inner.addWidget(lbl)
            b.setMinimumHeight(44)
            b.clicked.connect(lambda _=False, i=eid: self.open_entry.emit(i))
            self.recent_box.addWidget(b)

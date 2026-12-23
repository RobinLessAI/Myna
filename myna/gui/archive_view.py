"""Archiv: Liste aller Aufnahmen mit Anhören, Suche, Sortierung, Umbenennen und Löschen."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
                               QScrollArea, QVBoxLayout, QWidget)

from .. import archive
from . import icons, theme
from .widgets import button, card, clear_layout, esc, icon_button, label

if TYPE_CHECKING:
    from .main_window import MainWindow

SORTS = [("Neueste zuerst", "new"), ("Älteste zuerst", "old"), ("Name A–Z", "name"), ("Längste zuerst", "long")]
TPL_COLORS = {"Besprechungsprotokoll": ("#fff1f2", "#e11d48"), "Aufgabenliste": ("#fff7ed", "#c2410c"),
              "Kurzzusammenfassung": ("#f0f9ff", "#0369a1"), "Interview": ("#fdf4ff", "#a21caf"),
              "Lernzusammenfassung": ("#ecfdf5", "#047857"), "Kundengespräch": ("#f0fdfa", "#0f766e")}


class Row(QFrame):
    def __init__(self, view: "ArchiveView", e: archive.Entry, query: str, is_open: bool, renaming: bool):
        super().__init__()
        self.view, self.e = view, e
        self.setObjectName("CardSelected" if is_open else "Card")
        if is_open:
            self.setStyleSheet(f"#CardSelected {{ background:#fff; border:1px solid {theme.ACCENT_LINE}; border-radius:14px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 10, 12)
        lay.setSpacing(14)
        bg, self._fg = TPL_COLORS.get(e.summary_template, ("#f3f4f6", theme.TEXT_2))
        self.play = QPushButton()
        self.play.setFixedSize(40, 40)
        self.play.setCursor(Qt.PointingHandCursor)
        self.play.setStyleSheet(f"QPushButton {{ background:{bg}; border:none; border-radius:20px; }}"
                                f"QPushButton:hover {{ border:2px solid {self._fg}; }}")
        self.play.clicked.connect(lambda: view.ctrl.player_bar.toggle(e))
        self.play.setEnabled(not view.ctrl.recording)
        self.update_play()
        lay.addWidget(self.play, 0, Qt.AlignTop)

        if renaming:
            self.edit = QLineEdit(view.rename_text or e.name)
            self.edit.setAccessibleName("Neuer Name")
            self.edit.returnPressed.connect(self._commit)
            lay.addWidget(self.edit, 1)
            lay.addWidget(button("Speichern", "Primary", slot=self._commit))
            lay.addWidget(button("Abbrechen", slot=view.cancel_rename))
            QTimer.singleShot(0, lambda: (self.edit.setFocus(), self.edit.selectAll()))
            return

        main = QPushButton()
        main.setObjectName("Ghost")
        main.setCursor(Qt.PointingHandCursor)
        main.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)  # Höhe richtet sich nach dem Inhalt
        main.setStyleSheet("QPushButton { text-align:left; border:none; padding:0; background:transparent; }")
        main.setAccessibleName(f"{e.name} öffnen")
        main.clicked.connect(lambda: view.ctrl.open_entry(e.id))
        main.setEnabled(not view.ctrl.busy and not view.ctrl.recording)
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(3)
        title = f"<span style='font-weight:650; font-size:15px'>{esc(e.name)}</span>"
        if is_open:
            title += (f"&nbsp;&nbsp;<span style='font-size:11px; font-weight:600; color:{theme.ACCENT_HOVER}; "
                      f"background:{theme.ACCENT_SOFT}'>&nbsp;Geöffnet&nbsp;</span>")
        t = label(title, rich=True)
        spk = e.num_speakers
        meta = [e.created_dt.strftime("%d.%m.%Y, %H:%M"), archive.fmt_duration(e.duration)]
        if spk:
            meta.append(f"{spk} Sprecher")
        if e.summary_template:
            meta.append(e.summary_template)
        m = label(" · ".join(meta), "Small")
        pre, hit, post = archive.snippet(e, query)
        snip = esc(pre)
        if hit:
            snip += f"<span style='background:#fef08a'>{esc(hit)}</span>" + esc(post)
        if not (pre or hit):
            snip = f"<i style='color:{theme.MUTED}'>Noch kein Transkript</i>"
        s = label(f"<span style='color:#4b5563; font-size:13px'>{snip}</span>", wrap=True, rich=True)
        for w in (t, m, s):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            ml.addWidget(w)
        lay.addWidget(main, 1)
        busy = view.ctrl.busy or view.ctrl.recording
        rb = icon_button("edit", f"„{e.name}“ umbenennen", lambda: view.start_rename(e))
        db = icon_button("trash", f"„{e.name}“ löschen", lambda: view.ask_delete(e), color=theme.MUTED)
        for b in (rb, db):
            b.setEnabled(not busy)
            lay.addWidget(b, 0, Qt.AlignVCenter)

    def update_play(self) -> None:
        on = self.view.ctrl.player_bar.is_playing(self.e.id)
        self.play.setIcon(icons.icon("pause" if on else "play", self._fg, 18))
        self.play.setToolTip("Anhalten" if on else "Aufnahme anhören")
        self.play.setAccessibleName(f"„{self.e.name}“ {'anhalten' if on else 'anhören'}")

    def _commit(self) -> None:
        self.view.commit_rename(self.e, self.edit.text())


class DeleteDialog(QDialog):
    def __init__(self, e: archive.Entry, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Aufnahme löschen")
        self.setModal(True)
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        t = label(f"„{e.name}“ löschen?", "H1", wrap=True)
        t.setStyleSheet("font-size:17px; font-weight:650;")
        lay.addWidget(t)
        if e.owned_audio:
            text = ("Audiodatei, Transkript und Zusammenfassung werden von diesem Computer entfernt. "
                    "Das lässt sich nicht rückgängig machen.")
        else:
            text = ("Transkript und Zusammenfassung werden von diesem Computer entfernt. Deine "
                    "Originaldatei bleibt erhalten. Das lässt sich nicht rückgängig machen.")
        lay.addWidget(label(text, "Muted", wrap=True))
        lay.addSpacing(6)
        cancel = button("Abbrechen", slot=self.reject)
        ok = button("Endgültig löschen", "Danger", "trash", slot=self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        cancel.setDefault(True)
        cancel.setFocus()


class ArchiveView(QWidget):
    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self.renaming: str | None = None
        self.rename_text = ""
        self.rows: list[Row] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("Header")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(24, 14, 24, 14)
        hl.setSpacing(14)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(label("Archiv", "H1"))
        self.sub = label("", "Small")
        tl.addWidget(self.sub)
        hl.addLayout(tl, 1)
        sb = QFrame()
        sb.setStyleSheet(f"QFrame {{ border:1px solid {theme.BORDER}; border-radius:10px; background:#fff; }}")
        sl = QHBoxLayout(sb)
        sl.setContentsMargins(10, 0, 4, 0)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("search", theme.MUTED, 16))
        ic.setStyleSheet("border:none;")
        sl.addWidget(ic)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Suchen in Namen und Transkripten …")
        self.search.setAccessibleName("Archiv durchsuchen")
        self.search.setClearButtonEnabled(True)
        self.search.setStyleSheet("QLineEdit { border:none; padding:8px 4px; background:transparent; }")
        self.search.textChanged.connect(lambda: self._timer.start())
        sl.addWidget(self.search, 1)
        sb.setMinimumWidth(300)
        hl.addWidget(sb, 1)
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sortierung")
        for text, key in SORTS:
            self.sort.addItem(text, key)
        self.sort.currentIndexChanged.connect(self.refresh)
        hl.addWidget(self.sort)
        root.addWidget(head)

        self._timer = QTimer(self, singleShot=True, interval=180)
        self._timer.timeout.connect(self.refresh)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("Content")
        sa.setObjectName("Content")
        ol = QVBoxLayout(inner)
        ol.setContentsMargins(24, 18, 24, 18)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        cw = QWidget()
        self.list = QVBoxLayout(cw)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(10)
        cw.setMaximumWidth(900)
        wrap.addWidget(cw, 6)
        wrap.addStretch(1)
        ol.addLayout(wrap)
        ol.addStretch(1)
        sa.setWidget(inner)
        root.addWidget(sa, 1)

    # ------------------------------------------------------------------
    def entries(self) -> list[archive.Entry]:
        q = self.search.text()
        es = [e for e in self.ctrl.entries if archive.matches(e, q)]
        key = self.sort.currentData()
        if key == "old":
            es.sort(key=lambda e: e.created)
        elif key == "name":
            es.sort(key=lambda e: e.name.lower())
        elif key == "long":
            es.sort(key=lambda e: -(e.duration or 0))
        else:
            es.sort(key=lambda e: e.created, reverse=True)
        return es

    def refresh(self) -> None:
        q = self.search.text().strip()
        total = len(self.ctrl.entries)
        es = self.entries()
        if q:
            self.sub.setText(f"{len(es)} von {total} Aufnahmen passen zu „{q}“")
        else:
            self.sub.setText(f"{total} Aufnahme{'n' if total != 1 else ''} · gespeichert in Dokumente › Myna")
        clear_layout(self.list)
        self.rows = []
        if not es:
            box = card()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(28, 28, 28, 28)
            msg = (f"Keine Aufnahme passt zu „{q}“." if q and total else
                   "Noch keine Aufnahmen. Starte mit „Neue Aufnahme“.")
            lbl = label(msg, "Muted")
            lbl.setAlignment(Qt.AlignCenter)
            bl.addWidget(lbl)
            self.list.addWidget(box)
            return
        open_id = self.ctrl.entry.id if self.ctrl.entry else None
        for e in es:
            row = Row(self, e, q, e.id == open_id, e.id == self.renaming)
            self.rows.append(row)
            self.list.addWidget(row)

    def update_play(self) -> None:
        for row in self.rows:
            row.update_play()

    def start_rename(self, e: archive.Entry) -> None:
        self.renaming, self.rename_text = e.id, e.name
        self.refresh()

    def cancel_rename(self) -> None:
        self.renaming = None
        self.refresh()

    def commit_rename(self, e: archive.Entry, name: str) -> None:
        self.renaming = None
        if name.strip() and name.strip() != e.name:
            self.ctrl.rename_entry(e, name)
        else:
            self.refresh()

    def ask_delete(self, e: archive.Entry) -> None:
        if DeleteDialog(e, self).exec():
            self.ctrl.delete_entry(e)

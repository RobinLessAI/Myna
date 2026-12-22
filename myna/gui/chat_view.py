"""Chatbot: Fragen an das geöffnete Transkript stellen (lokales Sprachmodell)."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QTextDocument
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QStackedWidget, QTextBrowser,
                               QVBoxLayout, QWidget)

from .. import exporter
from . import icons, theme
from .widgets import FlowLayout, button, esc, label

if TYPE_CHECKING:
    from .main_window import MainWindow

EXAMPLES = ["Welche Aufgaben wurden verteilt?", "Was wurde entschieden?",
            "Welche Termine wurden genannt?", "Welche Fragen sind noch offen?"]


def md_to_html(md: str) -> str:
    doc = QTextDocument()
    doc.setMarkdown(exporter.qt_markdown(md))
    html = doc.toHtml()
    m = re.search(r"<body[^>]*>(.*)</body>", html, re.S)
    return m.group(1) if m else esc(md)


class ChatView(QWidget):
    ask = Signal(str, object)   # Frage, bisheriger Verlauf

    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self.history: list[tuple[str, str]] = []
        self.failed: set[int] = set()     # abgebrochene/fehlgeschlagene Fragen (Stelle im Verlauf)
        self.pending_q: str | None = None
        self.pending_a = ""
        self._timer = QTimer(self, singleShot=True, interval=150)
        self._timer.timeout.connect(self._render)
        self.setObjectName("Content")
        self.setAttribute(Qt.WA_StyledBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("Header")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(24, 14, 24, 14)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(label("Chatbot", "H1"))
        self.sub = label("", "Small")
        tl.addWidget(self.sub)
        hl.addLayout(tl, 1)
        self.copy_btn = button("Kopieren", icon="copy",
                               slot=lambda: (QGuiApplication.clipboard().setText(self.markdown()),
                                             self.ctrl.toast("Verlauf kopiert.")))
        self.clear_btn = button("Verlauf leeren", slot=self.clear)
        hl.addWidget(self.copy_btn)
        hl.addWidget(self.clear_btn)
        root.addWidget(head)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # leerer Zustand
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setAlignment(Qt.AlignCenter)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("chat", theme.ACCENT, 26))
        ic.setFixedSize(54, 54)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet(f"background:{theme.ACCENT_LIGHT}; border-radius:16px;")
        el.addWidget(ic, 0, Qt.AlignHCenter)
        t = label("Noch kein Transkript geöffnet", "H2")
        t.setAlignment(Qt.AlignCenter)
        el.addWidget(t)
        s = label("Öffne eine Aufnahme aus dem Archiv oder transkribiere eine Datei. Danach kannst du hier "
                  "Fragen dazu stellen.", "Muted", wrap=True)
        s.setAlignment(Qt.AlignCenter)
        s.setFixedWidth(420)
        el.addWidget(s, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Archiv öffnen", slot=lambda: ctrl.navigate("archive")))
        row.addWidget(button("Datei transkribieren", "Primary", slot=ctrl.new_doc))
        row.addStretch(1)
        el.addSpacing(8)
        el.addLayout(row)
        self.stack.addWidget(empty)

        # Gespräch
        conv = QWidget()
        cl = QVBoxLayout(conv)
        cl.setContentsMargins(24, 12, 24, 16)
        cl.setSpacing(10)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setAccessibleName("Gesprächsverlauf")
        self.view.setStyleSheet("QTextBrowser { background:transparent; }")
        cl.addWidget(self.view, 1)
        chips_w = QWidget()
        self.chips = FlowLayout(chips_w, 6)
        self.example_btns = []
        for q in EXAMPLES:
            b = button(q, "Chip", slot=lambda _=False, q=q: self._send(q))
            self.chips.addWidget(b)
            self.example_btns.append(b)
        cl.addWidget(chips_w)
        bar = QFrame()
        bar.setStyleSheet(f"QFrame {{ background:#fff; border:1px solid {theme.BORDER}; border-radius:12px; }}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 6, 6, 6)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Frage zum Transkript, z. B. „Was hat Anna zum Budget gesagt?“")
        self.input.setAccessibleName("Frage eingeben")
        self.input.setStyleSheet("QLineEdit { border:none; padding:8px; }")
        self.input.returnPressed.connect(lambda: self._send(self.input.text()))
        bl.addWidget(self.input, 1)
        self.send_btn = button("", "Primary", "send", slot=lambda: self._send(self.input.text()), tip="Senden")
        self.send_btn.setFixedSize(38, 38)
        bl.addWidget(self.send_btn)
        self.stop_btn = button("Abbrechen", slot=ctrl.cancel)
        self.stop_btn.hide()
        bl.addWidget(self.stop_btn)
        cl.addWidget(bar)
        self.stack.addWidget(conv)
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        has = self.ctrl.transcript is not None
        self.stack.setCurrentIndex(1 if has else 0)
        name = self.ctrl.doc_title() if has else ""
        self.sub.setText(f"Fragen an „{name}“ – die Antworten kommen vom lokalen Sprachmodell, ohne Internet"
                         if has else "Fragen an ein Transkript stellen")
        locked = self.ctrl.busy or self.ctrl.recording
        asking = self.ctrl.busy and self.ctrl.worker_kind == "ask"
        cancelling = asking and self.ctrl.worker.cancel_event.is_set()
        self.stop_btn.setVisible(asking)
        self.stop_btn.setEnabled(not cancelling)
        self.stop_btn.setText("Wird abgebrochen …" if cancelling else "Abbrechen")
        self.send_btn.setVisible(not asking)
        self.send_btn.setEnabled(not locked)
        self.input.setEnabled(not locked)
        for b in self.example_btns:
            b.setEnabled(not locked)
        self.copy_btn.setEnabled(bool(self.history))
        self.clear_btn.setEnabled(bool(self.history) and self.pending_q is None)
        self._render()

    def _send(self, q: str) -> None:
        q = q.strip()
        if not q or self.pending_q is not None or not self.send_btn.isEnabled():
            return
        self.input.clear()
        self.pending_q, self.pending_a = q, ""
        self._render()
        # „Abgebrochen“ und „Fehler“ sind keine Antworten: nicht als Verlauf an das Modell geben
        self.ask.emit(q, [h for i, h in enumerate(self.history) if i not in self.failed])

    def on_token(self, tok: str) -> None:
        self.pending_a += tok
        if not self._timer.isActive():
            self._timer.start()

    def on_answer(self, answer: str) -> None:
        if self.pending_q is not None:
            self.history.append((self.pending_q, answer))
        self.pending_q, self.pending_a = None, ""
        self.refresh()

    def on_aborted(self, note: str = "Abgebrochen.") -> None:
        if self.pending_q is not None:
            self.failed.add(len(self.history))
            self.history.append((self.pending_q, f"*{note}*"))
        self.pending_q, self.pending_a = None, ""
        self.refresh()

    def clear(self) -> None:
        if self.pending_q is None:
            self.history.clear()
            self.failed.clear()
            self.refresh()

    def markdown(self) -> str:
        parts = [f"**Frage:** {q}\n\n{a}" for q, a in self.history]
        if self.pending_q is not None:
            parts.append(f"**Frage:** {self.pending_q}\n\n{self.pending_a or '*… denkt nach …*'}")
        return "\n\n---\n\n".join(parts)

    def _bubble(self, text_html: str, user: bool) -> str:
        if user:
            return ("<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px'><tr>"
                    "<td width='25%'></td><td align='right'>"
                    f"<table cellpadding='10' style='background:{theme.ACCENT}; color:#ffffff'><tr><td>"
                    f"<span style='color:#ffffff'>{text_html}</span></td></tr></table></td></tr></table>")
        return ("<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px'><tr><td>"
                f"<table cellpadding='12' style='background:#ffffff; border:1px solid {theme.BORDER_SOFT}'><tr><td>"
                f"{text_html}</td></tr></table></td><td width='15%'></td></tr></table>")

    def _render(self) -> None:
        parts = []
        if not self.history and self.pending_q is None:
            parts.append(self._bubble(
                "Stell mir eine Frage zum Transkript. Ich antworte nur mit dem, was in der Aufnahme gesagt "
                "wurde, und nenne die Stelle mit Zeitstempel. Folgefragen beziehen sich auf den bisherigen "
                "Verlauf.", False))
        for q, a in self.history:
            parts.append(self._bubble(esc(q), True))
            parts.append(self._bubble(md_to_html(a), False))
        if self.pending_q is not None:
            parts.append(self._bubble(esc(self.pending_q), True))
            parts.append(self._bubble(md_to_html(self.pending_a) if self.pending_a else
                                      f"<i style='color:{theme.MUTED}'>… denkt nach …</i>", False))
        self.view.setHtml("".join(parts))
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

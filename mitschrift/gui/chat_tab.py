"""Reiter „Fragen“: Fragen an das Transkript stellen."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser,
                               QVBoxLayout, QWidget)

from .. import exporter

EXAMPLES = ["Welche Aufgaben wurden verteilt?", "Was wurde entschieden?",
            "Welche Zahlen oder Termine wurden genannt?"]


class ChatTab(QWidget):
    ask = Signal(str, object)  # Frage, bisheriger Verlauf [(frage, antwort), …]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.history: list[tuple[str, str]] = []
        self.pending_q: str | None = None
        self.pending_a = ""
        self._timer = QTimer(self, singleShot=True, interval=150)
        self._timer.timeout.connect(self._render)

        lay = QVBoxLayout(self)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        lay.addWidget(self.view, 1)

        ex = QHBoxLayout()
        ex.addWidget(QLabel("Beispiele:"))
        for q in EXAMPLES:
            b = QPushButton(q)
            b.setStyleSheet("QPushButton { border:1px solid #cbd5e1; border-radius:10px; padding:2px 8px;"
                            " background:#f8fafc; }")
            b.clicked.connect(lambda _=False, q=q: self._send(q))
            ex.addWidget(b)
        ex.addStretch(1)
        lay.addLayout(ex)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Frage zum Transkript eingeben, z. B. „Was hat Anna zum Budget gesagt?“")
        self.input.returnPressed.connect(lambda: self._send(self.input.text()))
        self.send_btn = QPushButton("Fragen")
        self.send_btn.clicked.connect(lambda: self._send(self.input.text()))
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.addStretch(1)
        clear = QPushButton("Verlauf leeren")
        clear.clicked.connect(self.clear)
        copy = QPushButton("Kopieren")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.markdown()))
        row.addWidget(clear)
        row.addWidget(copy)
        lay.addLayout(row)
        self._render()

    # ------------------------------------------------------------------
    def set_busy(self, busy: bool) -> None:
        self.send_btn.setEnabled(not busy)
        self.input.setEnabled(not busy)

    def _send(self, q: str) -> None:
        q = q.strip()
        if not q or self.pending_q is not None or not self.send_btn.isEnabled():
            return
        self.input.clear()
        self.pending_q, self.pending_a = q, ""
        self._render()
        self.ask.emit(q, list(self.history))

    def on_token(self, tok: str) -> None:
        self.pending_a += tok
        if not self._timer.isActive():
            self._timer.start()

    def on_answer(self, answer: str) -> None:
        if self.pending_q is not None:
            self.history.append((self.pending_q, answer))
        self.pending_q, self.pending_a = None, ""
        self._render()

    def on_aborted(self, note: str = "Abgebrochen.") -> None:
        if self.pending_q is not None:
            self.history.append((self.pending_q, f"*{note}*"))
        self.pending_q, self.pending_a = None, ""
        self._render()

    def clear(self) -> None:
        if self.pending_q is None:
            self.history.clear()
            self._render()

    def markdown(self) -> str:
        parts = []
        for q, a in self.history:
            parts.append(f"**Frage:** {q}\n\n{a}")
        if self.pending_q is not None:
            parts.append(f"**Frage:** {self.pending_q}\n\n{self.pending_a or '*… denkt nach …*'}")
        return "\n\n---\n\n".join(parts)

    def _render(self) -> None:
        md = self.markdown()
        if not md:
            md = ("*Stelle hier Fragen zum Transkript – die Antworten kommen vom lokalen "
                  "Sprachmodell, ohne Internet. Folgefragen beziehen sich auf den bisherigen Verlauf.*")
        self.view.setMarkdown(exporter.qt_markdown(md))
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

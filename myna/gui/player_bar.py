"""Abspielleiste unten im Fenster: eine komplette Aufnahme anhören, anhalten und darin springen."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSlider, QStyle

from .. import archive
from ..transcriber import fmt_time
from . import icons, theme
from .widgets import ElideLabel, icon_button, label

if TYPE_CHECKING:
    from .main_window import MainWindow

HANDLE = 14             # Breite des Griffs, siehe theme.py


class SeekSlider(QSlider):
    """Regler, der beim Klick direkt an die Stelle springt. `valueChanged` kommt erst beim Loslassen."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setTracking(False)
        self.setSingleStep(5000)        # Pfeiltasten: 5 Sekunden, Bild auf/ab: 30 Sekunden
        self.setPageStep(30000)
        self.setAccessibleName("Stelle in der Aufnahme")

    def _move(self, e) -> None:
        self.setSliderPosition(QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), round(e.position().x()) - HANDLE // 2, max(1, self.width() - HANDLE)))

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self._move(e)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.isSliderDown():
            self._move(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.LeftButton:
            self.setSliderDown(False)

    def show_value(self, ms: int) -> None:
        """Stand anzeigen, ohne dass es als Sprung des Nutzers gilt."""
        if not self.isSliderDown():
            self.blockSignals(True)
            self.setValue(ms)
            self.blockSignals(False)


class PlayerBar(QFrame):
    changed = Signal()              # andere Aufnahme, läuft jetzt oder angehalten
    _done = Signal(int, object)     # Nummer des Durchlaufs, Fehlertext (aus dem Abspiel-Thread)

    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self.entry_id: str | None = None
        self.path = ""
        self.name = ""
        self.duration = 0.0
        self.pos = 0.0
        self.playing = False
        self._run = 0
        self.setObjectName("PlayerBar")
        self.setStyleSheet(f"#PlayerBar {{ background:#fff; border-top:1px solid {theme.BORDER_SOFT}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 8, 14, 8)
        lay.setSpacing(12)
        self.btn = QPushButton()
        self.btn.setFixedSize(36, 36)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet(f"QPushButton {{ border:none; border-radius:18px; background:{theme.ACCENT}; }}"
                               f"QPushButton:hover {{ background:{theme.ACCENT_HOVER}; }}")
        self.btn.clicked.connect(lambda: self.pause() if self.playing else self._play())
        lay.addWidget(self.btn)
        self.title = ElideLabel()
        self.title.setStyleSheet("font-weight:600;")
        lay.addWidget(self.title, 1)
        self.slider = SeekSlider()
        self.slider.sliderMoved.connect(lambda ms: self._show_time(ms / 1000))
        self.slider.valueChanged.connect(lambda ms: self.seek(ms / 1000))
        lay.addWidget(self.slider, 2)
        self.time = label("", "Muted")
        lay.addWidget(self.time)
        lay.addWidget(icon_button("close", "Wiedergabe beenden", self.unload, color=theme.MUTED, box=30))
        self._timer = QTimer(self, interval=200)
        self._timer.timeout.connect(self._tick)
        self._done.connect(self._on_done)
        self.hide()

    # ------------------------------------------------------------- Bedienung
    def toggle(self, e: archive.Entry) -> None:
        """Abspielknopf einer Aufnahme: starten, anhalten oder weiterspielen."""
        if self.ctrl.recording:
            self.ctrl.toast("⚠  Während einer Aufnahme lässt sich nichts abspielen – es würde mit aufgenommen.")
            return
        if e.id != self.entry_id:
            self.pause()
            self.entry_id, self.path, self.name, self.duration = e.id, e.source, e.name, e.duration
            self.pos = 0.0
            self.slider.show_value(0)
            self.slider.setRange(0, max(1, int(self.duration * 1000)))
        if self.playing:
            self.pause()
        else:
            self._play()

    def is_playing(self, eid: str) -> bool:
        return self.playing and self.entry_id == eid

    def _play(self) -> None:
        if not self.path or not Path(self.path).exists():
            self.unload()
            self.ctrl.toast("⚠  Die Audiodatei wurde nicht gefunden. Wurde sie verschoben oder gelöscht?")
            return
        self.ctrl.stop_sample()
        self._run += 1
        self.playing = True
        self.ctrl.player.play(self.path, lambda err, n=self._run: self._done.emit(n, err), self.pos)
        self._update()

    def pause(self) -> None:
        if not self.playing:
            return
        self._run += 1
        self.ctrl.player.stop()
        self.pos = self.ctrl.player.position
        self.playing = False
        self._update()

    def seek(self, sec: float) -> None:
        playing = self.playing
        self.pause()
        self.pos = sec
        if playing:
            self._play()
        else:
            self._update()

    def unload(self) -> None:
        """Anhalten, Datei freigeben und die Leiste ausblenden."""
        self.pause()
        self.entry_id = None
        self._update()

    def rename(self, e: archive.Entry) -> None:
        if e.id == self.entry_id:
            self.name = e.name
            self._update()

    # --------------------------------------------------------------- Anzeige
    def _on_done(self, run: int, err) -> None:
        if run != self._run:        # inzwischen angehalten oder etwas anderes gestartet
            return
        self.playing = False
        self.pos = 0.0
        self._update()
        if err:
            self.ctrl.toast("⚠  " + err)

    def _tick(self) -> None:
        self.pos = self.ctrl.player.position
        self._show_position()

    def _show_position(self) -> None:
        self.slider.show_value(int(self.pos * 1000))
        if not self.slider.isSliderDown():
            self._show_time(self.pos)

    def _show_time(self, sec: float) -> None:
        self.time.setText(f"{fmt_time(min(sec, self.duration) if self.duration else sec)} / {fmt_time(self.duration)}")

    def _update(self) -> None:
        self.setVisible(self.entry_id is not None)
        if self.playing:
            self._timer.start()
        else:
            self._timer.stop()
        self.btn.setIcon(icons.icon("pause" if self.playing else "play", "#ffffff", 16))
        self.btn.setToolTip("Anhalten" if self.playing else "Weiterspielen" if self.pos else "Abspielen")
        self.btn.setAccessibleName(self.btn.toolTip())
        self._show_position()
        self.title.set_full_text(self.name)
        self.changed.emit()

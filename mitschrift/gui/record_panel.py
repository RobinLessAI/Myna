"""Aufnahme-Bereich: Mikrofon + Computer-Audio aufnehmen."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QToolButton, QVBoxLayout)

from .. import recorder


class _CompressWorker(QThread):
    done = Signal(str)

    def __init__(self, wav: Path, parent=None):
        super().__init__(parent)
        self.wav = wav

    def run(self) -> None:
        self.done.emit(str(recorder.compress(self.wav)))


def _meter() -> QProgressBar:
    b = QProgressBar()
    b.setRange(0, 100)
    b.setTextVisible(False)
    b.setFixedHeight(8)
    b.setStyleSheet("QProgressBar { border:1px solid #ccc; border-radius:3px; background:#fff; }"
                    "QProgressBar::chunk { background:#22c55e; border-radius:3px; }")
    return b


class RecordPanel(QFrame):
    """Signalisiert `finished(pfad)`, sobald eine Aufnahme gespeichert ist."""

    finished = Signal(str)
    started = Signal()

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.rec: recorder.Recorder | None = None
        self._compress: _CompressWorker | None = None
        self.setObjectName("recpanel")
        self.setStyleSheet("#recpanel { border:1px solid #d0d7de; border-radius:10px; background:#fafbfc; }")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(4)

        row = QHBoxLayout()
        row.addWidget(QLabel("<b>Aufnahme</b>"))
        row.addStretch(1)
        self.time_lbl = QLabel("")
        self.time_lbl.setStyleSheet("font-weight:bold; color:#dc2626;")
        row.addWidget(self.time_lbl)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Mikrofon:"))
        self.mic_box = QComboBox()
        self.mic_box.setMinimumWidth(150)
        row.addWidget(self.mic_box, 1)
        refresh = QToolButton()
        refresh.setText("↻")
        refresh.setToolTip("Mikrofonliste aktualisieren")
        refresh.clicked.connect(self.refresh_mics)
        row.addWidget(refresh)
        lay.addLayout(row)

        self.meters = QFrame()
        ml = QVBoxLayout(self.meters)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(2)
        self.mic_meter, self.sys_meter = _meter(), _meter()
        for label, m in (("Mikrofon", self.mic_meter), ("Computer-Ton", self.sys_meter)):
            r = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(90)
            lbl.setStyleSheet("color:#555")
            r.addWidget(lbl)
            r.addWidget(m, 1)
            ml.addLayout(r)
        self.meters.hide()
        lay.addWidget(self.meters)

        self.echo_lbl = QLabel("")
        self.echo_lbl.setStyleSheet("color:#555; font-size:11px;")
        self.echo_lbl.hide()
        lay.addWidget(self.echo_lbl)

        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet("color:#92400e; background:#fef3c7; border-radius:4px; padding:4px;")
        self.warn.hide()
        lay.addWidget(self.warn)

        self.btn = QPushButton("●  Aufnahme starten")
        self.btn.clicked.connect(self.toggle)
        self._style_button(False)
        lay.addWidget(self.btn)

        self.auto = QCheckBox("Danach automatisch transkribieren und zusammenfassen")
        self.auto.setChecked(bool(settings.get("auto_after_recording", True)))
        lay.addWidget(self.auto)
        self.echo = QCheckBox("Echo-Unterdrückung (automatisch bei Lautsprechern)")
        self.echo.setToolTip("Erkennt, wenn das Mikrofon den Ton aus den Lautsprechern mit aufnimmt, "
                             "und rechnet dieses Echo heraus. Mit Kopfhörern bleibt das Mikrofon unverändert.")
        self.echo.setChecked(bool(settings.get("echo_cancel", True)))
        lay.addWidget(self.echo)

        hint = QLabel("Nimmt Mikrofon <i>und</i> Computer-Ton auf (z. B. Online-Meetings). "
                      "Am besten mit Kopfhörern.<br>"
                      "<b>Bitte vorher alle Teilnehmenden um Einverständnis fragen.</b>")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#666; font-size:11px;")
        lay.addWidget(hint)

        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self._tick)
        QTimer.singleShot(0, self.refresh_mics)

    # ------------------------------------------------------------------
    def _style_button(self, recording: bool) -> None:
        color = "#dc2626" if not recording else "#374151"
        self.btn.setStyleSheet(f"QPushButton {{ background:{color}; color:white; padding:6px 12px;"
                               f" border-radius:6px; font-weight:bold; }}"
                               "QPushButton:disabled { background:#d1d5db; }")

    @property
    def recording(self) -> bool:
        return self.rec is not None

    def refresh_mics(self) -> None:
        current = self.mic_box.currentData() or self.settings.get("microphone")
        self.mic_box.clear()
        try:
            mics, default = recorder.list_microphones()
        except Exception as e:  # noqa: BLE001
            self.mic_box.addItem("Kein Mikrofon gefunden", None)
            self.btn.setEnabled(False)
            self.btn.setToolTip(str(e))
            return
        for m in mics:
            self.mic_box.addItem(m.name, m.id)
        idx = self.mic_box.findData(current) if current else -1
        if idx < 0 and default:
            idx = self.mic_box.findData(default)
        self.mic_box.setCurrentIndex(max(0, idx))
        self.btn.setEnabled(bool(mics))
        if not mics:
            self.mic_box.addItem("Kein Mikrofon gefunden", None)

    def toggle(self) -> None:
        if self.rec:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        mic_id = self.mic_box.currentData()
        self.settings["microphone"] = mic_id
        self.settings["auto_after_recording"] = self.auto.isChecked()
        self.settings["echo_cancel"] = self.echo.isChecked()
        rec = recorder.Recorder(mic_id, echo_cancel=self.echo.isChecked())
        try:
            rec.start()
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, "Aufnahme", str(e))
            return
        self.rec = rec
        self.warn.hide()
        self.meters.show()
        self.mic_box.setEnabled(False)
        self.echo.setEnabled(False)
        self.echo_lbl.setVisible(self.echo.isChecked())
        self.btn.setText("■  Aufnahme beenden")
        self._style_button(True)
        self.timer.start()
        self.started.emit()

    def stop(self) -> None:
        if not self.rec:
            return
        self.timer.stop()
        self.btn.setEnabled(False)
        self.btn.setText("Aufnahme wird gespeichert …")
        rec, self.rec = self.rec, None
        wav = rec.stop()
        if rec.seconds < 1:
            wav.unlink(missing_ok=True)
            self._reset()
            return
        self._compress = _CompressWorker(wav, self)
        self._compress.done.connect(self._on_saved)
        self._compress.start()

    def _on_saved(self, path: str) -> None:
        self._compress = None
        self._reset()
        self.finished.emit(path)

    def _reset(self) -> None:
        self.meters.hide()
        self.time_lbl.setText("")
        self.mic_box.setEnabled(True)
        self.echo.setEnabled(True)
        self.echo_lbl.hide()
        self.btn.setEnabled(True)
        self.btn.setText("●  Aufnahme starten")
        self._style_button(False)

    def _tick(self) -> None:
        r = self.rec
        if not r:
            return
        s = int(r.seconds)
        self.time_lbl.setText(f"● {s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}")
        self.mic_meter.setValue(int(r.mic_level * 100))
        self.sys_meter.setValue(int(r.sys_level * 100))
        if r.echo_cancel:
            self.echo_lbl.setText("Echo-Unterdrückung: <b>aktiv</b> – Lautsprecher-Echo erkannt"
                                  if r.echo_active else
                                  "Echo-Unterdrückung: bereit – kein Echo erkannt")
        if r.system_warning and self.warn.isHidden():
            self.warn.setText(r.system_warning)
            self.warn.show()
        if r.error:
            self.stop()
            QMessageBox.critical(self, "Aufnahme", r.error)

    def shutdown(self) -> None:
        """Beim Beenden des Programms: laufende Aufnahme sauber speichern."""
        if self.rec:
            rec, self.rec = self.rec, None
            self.timer.stop()
            rec.stop()
        if self._compress:
            self._compress.wait(60000)

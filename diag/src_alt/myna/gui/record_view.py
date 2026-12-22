"""Seite „Aufnehmen“: Mikrofon + Computer-Ton aufnehmen (z. B. Online-Meetings)."""
from __future__ import annotations

import sys
import time
import traceback
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from .. import recorder
from . import icons, theme
from .widgets import button, card, icon_button, label

if TYPE_CHECKING:
    from .main_window import MainWindow


MAC_MIC_SETTINGS = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
PERMISSION_HINT_AFTER = 3.0   # Sekunden ohne Antwort, bis der Hinweis zur Freigabe erscheint
CANCEL_AFTER_MS = 1000        # „Start abbrechen“ erst zeigen, wenn der Start ungewöhnlich lange dauert


class _SaveWorker(QThread):
    """Beendet die Aufnahme und komprimiert sie – im Hintergrund, damit nichts einfriert."""
    done = Signal(str)          # Pfad der Aufnahme, leer = zu kurz (nichts gespeichert)

    def __init__(self, rec: recorder.Recorder, parent=None):
        super().__init__(parent)
        self.rec = rec

    def run(self) -> None:
        path = self.rec.out_path
        try:
            path = self.rec.stop()
            if self.rec.seconds < 1:
                path.unlink(missing_ok=True)
                path = None
            else:
                path = recorder.compress(path)
        except Exception:  # noqa: BLE001 – die WAV-Datei bleibt dann erhalten
            traceback.print_exc()
        self.done.emit(str(path) if path else "")


class _StartWorker(QThread):
    """Startet die Aufnahme im Hintergrund – die Oberfläche (und auf dem Mac CoreAudio,
    das den Haupt-Thread nutzt) bleibt währenddessen ansprechbar."""
    def __init__(self, rec: recorder.Recorder, parent=None):
        super().__init__(parent)
        self.rec = rec
        self.error: str | None = None
        self.started_ok = False     # Aufnahme läuft und muss wieder beendet werden

    def run(self) -> None:
        try:
            self.rec.start()
            self.started_ok = True
        except recorder.StartCancelled:
            pass    # der Benutzer hat abgebrochen (rec.cancelled)
        except Exception as e:  # noqa: BLE001
            self.error = str(e) or type(e).__name__


def _meter() -> QProgressBar:
    b = QProgressBar()
    b.setObjectName("Meter")
    b.setRange(0, 100)
    b.setTextVisible(False)
    b.setFixedHeight(8)
    return b


class RecordView(QWidget):
    finished = Signal(str)      # Pfad der gespeicherten Aufnahme
    started = Signal()
    tick = Signal(str)          # Zeit für die Seitenleiste ("" = keine Aufnahme)

    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self.settings = ctrl.settings
        self.rec: recorder.Recorder | None = None
        self._saving: _SaveWorker | None = None
        self._starting: _StartWorker | None = None
        self.setObjectName("Content")
        self.setAttribute(Qt.WA_StyledBackground, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("Header")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(24, 14, 24, 14)
        hl.setSpacing(2)
        hl.addWidget(label("Aufnehmen", "H1"))
        hl.addWidget(label("Mikrofon und Computer-Ton gleichzeitig – ideal für Online-Meetings", "Small"))
        root.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(24, 28, 24, 28)
        body.addStretch(1)
        box = card()
        box.setMaximumWidth(560)
        box.setMinimumWidth(420)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(24, 22, 24, 22)
        bl.setSpacing(14)
        body.addWidget(box, 4)
        body.addStretch(1)
        col = QVBoxLayout()
        col.addLayout(body)
        col.addStretch(1)
        root.addLayout(col, 1)

        t = label("Mikrofon", "Small")
        t.setStyleSheet(f"color:{theme.TEXT_2}; font-size:12px; font-weight:500;")
        bl.addWidget(t)
        row = QHBoxLayout()
        self.mic_box = QComboBox()
        self.mic_box.setAccessibleName("Mikrofon")
        t.setBuddy(self.mic_box)
        row.addWidget(self.mic_box, 1)
        row.addWidget(icon_button("refresh", "Mikrofonliste aktualisieren", self.refresh_mics))
        bl.addLayout(row)

        self.btn = QPushButton()
        self.btn.setFixedSize(92, 92)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setIconSize(QSize(34, 34))
        self.btn.clicked.connect(self.toggle)
        bl.addSpacing(6)
        bl.addWidget(self.btn, 0, Qt.AlignHCenter)
        self.time_lbl = label("00:00:00")
        self.time_lbl.setAlignment(Qt.AlignCenter)
        self.time_lbl.setStyleSheet("font-size:26px; font-weight:600;")
        bl.addWidget(self.time_lbl)
        self.state_lbl = label("Bereit zum Aufnehmen", "Muted")
        self.state_lbl.setAlignment(Qt.AlignCenter)
        bl.addWidget(self.state_lbl)

        self.cancel_btn = button("Start abbrechen", slot=self.cancel_start)
        self.cancel_btn.hide()
        bl.addWidget(self.cancel_btn, 0, Qt.AlignHCenter)

        # Mac: Freigabe für das Mikrofon fehlt oder macOS antwortet nicht
        self.perm = QFrame()
        self.perm.setObjectName("Perm")
        self.perm.setStyleSheet("#Perm { background:#fef3c7; border-radius:8px; }")
        pl = QVBoxLayout(self.perm)
        pl.setContentsMargins(10, 8, 10, 10)
        pl.setSpacing(8)
        self.perm_lbl = label("", wrap=True)
        self.perm_lbl.setStyleSheet("color:#92400e;")
        pl.addWidget(self.perm_lbl)
        pr = QHBoxLayout()
        pr.addWidget(button("Mikrofon-Einstellungen öffnen",
                            slot=lambda: QDesktopServices.openUrl(QUrl(MAC_MIC_SETTINGS))))
        pr.addWidget(button("Freigabe zurücksetzen", slot=self.reset_permission,
                            tip="macOS vergisst die gespeicherte Freigabe für Myna und fragt neu"))
        pr.addStretch(1)
        pl.addLayout(pr)
        self.perm.hide()
        bl.addWidget(self.perm)

        self.meters = QFrame()
        ml = QVBoxLayout(self.meters)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        self.mic_meter, self.sys_meter = _meter(), _meter()
        for text, m in (("Mikrofon", self.mic_meter), ("Computer-Ton", self.sys_meter)):
            r = QHBoxLayout()
            lbl = label(text, "Small")
            lbl.setFixedWidth(100)
            r.addWidget(lbl)
            r.addWidget(m, 1)
            ml.addLayout(r)
        bl.addWidget(self.meters)

        self.echo_lbl = label("", rich=True)
        self.echo_lbl.setAlignment(Qt.AlignCenter)
        bl.addWidget(self.echo_lbl, 0, Qt.AlignHCenter)
        self.warn = label("", "Warn", wrap=True)
        self.warn.setStyleSheet("background:#fef3c7; color:#92400e; border-radius:8px; padding:8px 10px;")
        self.warn.hide()
        bl.addWidget(self.warn)

        self.auto = QCheckBox("Danach automatisch transkribieren und zusammenfassen")
        self.auto.setChecked(bool(self.settings.get("auto_after_recording", True)))
        self.auto.toggled.connect(lambda on: ctrl.set_option("auto_after_recording", on))
        self.echo = QCheckBox("Echo-Unterdrückung (automatisch bei Lautsprechern)")
        self.echo.setToolTip("Erkennt, wenn das Mikrofon den Ton aus den Lautsprechern mit aufnimmt, und rechnet "
                             "dieses Echo heraus. Mit Kopfhörern bleibt das Mikrofon unverändert.")
        self.echo.setChecked(bool(self.settings.get("echo_cancel", True)))
        self.echo.toggled.connect(lambda on: ctrl.set_option("echo_cancel", on))
        bl.addWidget(self.auto)
        bl.addWidget(self.echo)
        note = label("Bitte vorher alle Teilnehmenden um Einverständnis fragen. Am besten mit Kopfhörern "
                     "aufnehmen.", "Small", wrap=True)
        bl.addWidget(note)

        self._perm_timer = QTimer(self, interval=1000)
        self._perm_timer.timeout.connect(self.check_permission)
        self._perm_keep = 0.0       # bis dahin bleibt die Rückmeldung zum Zurücksetzen stehen
        self._cancel_timer = QTimer(self, interval=CANCEL_AFTER_MS, singleShot=True)
        self._cancel_timer.timeout.connect(self.cancel_btn.show)
        self._lost_seen = False
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self._tick)
        self._style_button()
        self.meters.setEnabled(False)
        QTimer.singleShot(0, self.refresh_mics)

    # ------------------------------------------------------------------
    @property
    def recording(self) -> bool:
        return self.rec is not None

    @property
    def active(self) -> bool:
        """Aufnahme läuft oder wird gerade gespeichert (dann darf nichts anderes starten)."""
        return self.rec is not None or self._saving is not None or self._starting is not None

    def sync(self) -> None:
        """Häkchen an die Einstellungen anpassen (können auch unter „Einstellungen“ geändert werden)."""
        for box, key in ((self.auto, "auto_after_recording"), (self.echo, "echo_cancel")):
            box.blockSignals(True)
            box.setChecked(bool(self.settings.get(key, True)))
            box.blockSignals(False)

    def _style_button(self) -> None:
        on = self.recording
        self.btn.setIcon(icons.icon("stop" if on else "mic", "#ffffff", 34, stroke=2.0))
        self.btn.setToolTip("Aufnahme beenden" if on else "Aufnahme starten")
        self.btn.setAccessibleName(self.btn.toolTip())
        bg = "#1f2937" if on else theme.REC_RED
        ring = "#e5e7eb" if on else "#fee2e2"
        self.btn.setStyleSheet(f"QPushButton {{ border-radius:46px; background:{bg}; border:6px solid {ring}; }}"
                               f"QPushButton:disabled {{ background:#d1d5db; border-color:#f3f4f6; }}")

    def refresh_mics(self) -> None:
        current = self.mic_box.currentData() or self.settings.get("microphone")
        self.mic_box.clear()
        try:
            mics, default = recorder.list_microphones()
        except Exception as e:  # noqa: BLE001
            self.mic_box.addItem("Kein Mikrofon gefunden", None)
            self.btn.setEnabled(False)
            self.state_lbl.setText(f"Kein Mikrofon gefunden ({type(e).__name__})")
            return
        for m in mics:
            self.mic_box.addItem(m.name, m.id)
        idx = self.mic_box.findData(current) if current else -1
        if idx < 0 and default:
            idx = self.mic_box.findData(default)
        self.mic_box.setCurrentIndex(max(0, idx))
        if not mics:
            self.mic_box.addItem("Kein Mikrofon gefunden", None)
        self.btn.setEnabled(bool(mics) and not self.ctrl.busy)

    def set_locked(self, busy: bool) -> None:
        """Während einer Verarbeitung kann keine neue Aufnahme starten."""
        if not self.active:
            self.btn.setEnabled(not busy and self.mic_box.currentData() is not None)
            self.state_lbl.setText("Bitte warten, bis die Verarbeitung fertig ist." if busy else "Bereit zum Aufnehmen")

    # ------------------------------------------------------- Freigabe (Mac)
    def prepare_permission(self) -> None:
        """Mikrofon-Freigabe schon vor der ersten Aufnahme anfragen, damit der Klick sofort aufnimmt."""
        recorder.mac_request_mic_access()
        self.check_permission()

    def check_permission(self) -> None:
        """Hinweis zeigen, wenn die Freigabe fehlt; verschwindet, sobald sie erteilt ist."""
        state = recorder.mac_mic_permission()
        text = ""
        if state == "verweigert":
            text = ("Myna darf das Mikrofon nicht benutzen. Bitte in den Mikrofon-Einstellungen „Myna“ einschalten und "
                    "Myna neu starten. Ist der Schalter schon an, hilft „Freigabe zurücksetzen“.")
        elif state == "offen" and recorder.mac_mic_request_age() > PERMISSION_HINT_AFTER:
            text = ("macOS hat das Mikrofon noch nicht für Myna freigegeben. Bitte im Fenster von macOS „Erlauben“ "
                    "wählen (es kann hinter anderen Fenstern liegen). Erscheint keines, hilft „Freigabe zurücksetzen“.")
        if state not in ("offen", "verweigert") or time.monotonic() >= self._perm_keep:
            self.perm_lbl.setText(text)
            self.perm.setVisible(bool(text))
        if state in ("offen", "verweigert"):
            self._perm_timer.start()
        else:
            self._perm_timer.stop()

    def reset_permission(self) -> None:
        if recorder.mac_reset_mic_access():
            self.perm_lbl.setText("Zurückgesetzt. macOS fragt jetzt neu, bitte „Erlauben“ wählen. Erscheint kein "
                                  "Fenster, Myna beenden und neu starten.")
        else:
            self.perm_lbl.setText("Das Zurücksetzen hat nicht geklappt. Die Anleitung beschreibt den Weg über das "
                                  "Terminal („Häufige Fragen“).")
        self._perm_keep = time.monotonic() + 10
        self._perm_timer.start()

    # --------------------------------------------------------------- Ablauf
    def toggle(self) -> None:
        if self._starting:
            return
        if self.rec:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        mic_id = self.mic_box.currentData()
        self.settings["microphone"] = mic_id
        mic_name = self.mic_box.currentText() if mic_id is not None else None
        rec = recorder.Recorder(mic_id, echo_cancel=self.echo.isChecked(), mic_name=mic_name)
        self.btn.setEnabled(False)
        self.mic_box.setEnabled(False)
        self.state_lbl.setText("Bitte den Zugriff auf das Mikrofon erlauben …"
                               if recorder.mac_mic_permission() == "offen" else "Aufnahme wird gestartet …")
        worker = self._starting = _StartWorker(rec, self)
        worker.finished.connect(self._started_or_failed)  # läuft im Haupt-Thread
        worker.start()
        self._cancel_timer.start()

    def cancel_start(self) -> None:
        if self._starting:
            self._cancel_timer.stop()
            self.cancel_btn.hide()
            self.state_lbl.setText("Start wird abgebrochen …")
            self._starting.rec.cancel()

    def _started_or_failed(self) -> None:
        worker, self._starting = self._starting, None
        if worker is None:
            return
        rec, error = worker.rec, worker.error
        self._cancel_timer.stop()
        self.cancel_btn.hide()
        self.btn.setEnabled(True)
        if error or rec.cancelled:
            if worker.started_ok:   # Abbruch genau in dem Moment, in dem die Aufnahme begann
                self._discard(rec)
            self.mic_box.setEnabled(True)
            self.state_lbl.setText("Bereit zum Aufnehmen")
            if recorder.mac_mic_permission() in ("offen", "verweigert"):
                self.check_permission()
            if error and not rec.cancelled:
                QMessageBox.critical(self, "Aufnahme", error)
            return
        self.rec = rec
        self._lost_seen = False
        self.warn.hide()
        self.meters.setEnabled(True)
        self.mic_box.setEnabled(False)
        self.echo.setEnabled(False)
        self.state_lbl.setText("Aufnahme läuft")
        self._style_button()
        self.timer.start()
        self.started.emit()

    @staticmethod
    def _discard(rec: recorder.Recorder) -> None:
        rec.stop().unlink(missing_ok=True)

    def stop(self) -> None:
        if not self.rec:
            return
        self.timer.stop()
        self.btn.setEnabled(False)
        self.state_lbl.setStyleSheet("")
        self.state_lbl.setText("Aufnahme wird gespeichert …")
        rec, self.rec = self.rec, None
        if rec.mic_lost:
            self.warn.setText("Das Mikrofon war bis zum Ende der Aufnahme ausgefallen.")
        self.tick.emit("")
        self._saving = _SaveWorker(rec, self)
        self._saving.done.connect(self._on_saved)
        self._saving.start()

    def _on_saved(self, path: str) -> None:
        self._saving = None
        self._reset()
        if path:
            self.finished.emit(path)

    def _reset(self) -> None:
        self.mic_meter.setValue(0)
        self.sys_meter.setValue(0)
        self.meters.setEnabled(False)
        self.time_lbl.setText("00:00:00")
        self.mic_box.setEnabled(True)
        self.echo.setEnabled(True)
        self.echo_lbl.setText("")
        self.btn.setEnabled(True)
        self.state_lbl.setText("Bereit zum Aufnehmen")
        self._style_button()

    def _tick(self) -> None:
        r = self.rec
        if not r:
            return
        s = int(r.seconds)
        t = f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
        self.time_lbl.setText(t)
        self.tick.emit(t)
        self.mic_meter.setValue(int(r.mic_level * 100))
        self.sys_meter.setValue(int(r.sys_level * 100))
        if r.echo_cancel:
            active = r.echo_active
            color, bg = ("#047857", theme.OK_BG) if active else (theme.MUTED, "#f3f4f6")
            text = "Echo-Unterdrückung aktiv – Lautsprecher-Echo erkannt" if active else \
                "Echo-Unterdrückung bereit – kein Echo erkannt"
            self.echo_lbl.setText(f"<span style='color:{color}; background:{bg}; font-size:12px'>&nbsp;{text}&nbsp;</span>")
        if r.mic_lost != self._lost_seen:
            self._lost_seen = r.mic_lost
            self.state_lbl.setText("Mikrofon ausgefallen" if r.mic_lost else "Aufnahme läuft")
            self.state_lbl.setStyleSheet(f"color:{theme.REC_RED}; font-weight:600;" if r.mic_lost else "")
            if r.mic_lost:
                QApplication.alert(self.window())   # Fenster ist im Meeting meist verdeckt: Symbol blinkt
        silent = (r.seconds > 3 and not r.mic_sound) or (r.seconds > 8 and r.mic_peak < 0.05)
        silence = ""
        if silent and not r.mic_warning:
            silence = ("Das Mikrofon liefert keinen Ton. Ist es stummgeschaltet oder das falsche Mikrofon gewählt? "
                       + ("Auf dem Mac: Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon → „Myna“ erlauben."
                          if sys.platform == "darwin" else
                          "Unter Windows: Einstellungen → Datenschutz → Mikrofon → Desktop-Apps den Zugriff erlauben."
                          if sys.platform == "win32" else ""))
        warning = "\n".join(w for w in (r.mic_warning, r.system_warning, silence) if w)
        if warning and (self.warn.isHidden() or self.warn.text() != warning):
            self.warn.setText(warning)
            self.warn.show()
        elif not warning and not self.warn.isHidden():
            self.warn.hide()
        if r.error:
            self.stop()
            QMessageBox.critical(self, "Aufnahme", r.error)

    def shutdown(self) -> None:
        """Beim Beenden des Programms: laufende Aufnahme sauber speichern."""
        if self._starting:
            worker, self._starting = self._starting, None
            worker.rec.cancel()
            worker.wait(15000)
            if worker.started_ok:
                self._discard(worker.rec)
        if self.rec:
            rec, self.rec = self.rec, None
            self.timer.stop()
            rec.stop()
        if self._saving:
            self._saving.wait(60000)

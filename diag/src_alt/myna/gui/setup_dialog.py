"""Einrichtungsassistent: Hardware erkennen, Profil wählen, Modelle einmalig laden."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QRadioButton, QVBoxLayout)

from .. import config, hardware, models
from .workers import DownloadWorker


def _gb(n: float) -> str:
    return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")


class SetupDialog(QDialog):
    def __init__(self, current_profile: str | None = None, parent=None, preselect: str | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"{config.APP_NAME} – Einrichtung")
        self.setMinimumWidth(560)
        self.worker: DownloadWorker | None = None
        self.selected_profile: str | None = None
        self._closing = False     # Abbruch läuft: Fenster schließt, sobald der Download steht

        hw = hardware.detect()
        recommended = hardware.recommend_profile(hw)
        preselect = preselect or current_profile or recommended

        lay = QVBoxLayout(self)
        title = QLabel(f"<h2>Willkommen bei {config.APP_NAME}</h2>" if not current_profile
                       else "<h2>Leistungsprofil ändern</h2>")
        lay.addWidget(title)
        intro = QLabel(
            "Für Transkription, Sprechererkennung und Zusammenfassungen braucht Myna KI-Modelle. "
            "Sie werden <b>einmalig</b> heruntergeladen. Danach arbeitet das Programm "
            "<b>vollständig offline</b>: Deine Aufnahmen verlassen nie deinen Computer.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        lay.addWidget(QLabel(f"<br><b>Dein Computer:</b> {hw.summary()}"))

        self.group = QButtonGroup(self)
        for p in models.list_profiles():
            installed = models.profile_installed(p)
            extra = " – <i>empfohlen</i>" if p.key == recommended else ""
            size = ("bereits installiert" if installed else
                    "ca. " + f"{p.total_size_gb:.1f}".replace(".", ",") + " GB Download")
            rb = QRadioButton()
            rb.setProperty("profile", p.key)
            names = f"{p.whisper.get('name', p.whisper_key)} + {p.llm.get('name', p.llm_key)}"
            lbl = QLabel(f"<b>{p.label}</b>{extra}<br><span style='color:#555'>{p.description}<br>"
                         f"{names} ({size})</span>")
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.NoTextInteraction)
            lbl.mousePressEvent = lambda _e, r=rb: r.setChecked(True)
            row = QHBoxLayout()
            row.addWidget(rb, 0, Qt.AlignTop)
            row.addWidget(lbl, 1)
            lay.addLayout(row)
            self.group.addButton(rb)
            if p.key == preselect:
                rb.setChecked(True)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        lay.addSpacing(8)
        lay.addWidget(self.status)
        lay.addWidget(self.bar)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.cancel_btn = QPushButton("Abbrechen")
        self.cancel_btn.clicked.connect(self.reject)
        self.ok_btn = QPushButton("Herunterladen und loslegen")
        self.ok_btn.setObjectName("Primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._start)
        btns.addWidget(self.cancel_btn)
        btns.addWidget(self.ok_btn)
        lay.addLayout(btns)

    def _profile_key(self) -> str:
        return self.group.checkedButton().property("profile")

    def _start(self) -> None:
        key = self._profile_key()
        profile = models.get_profile(key)
        if models.profile_installed(profile) and models.speaker_installed():
            self.selected_profile = key
            self.accept()
            return
        self.ok_btn.setEnabled(False)
        for b in self.group.buttons():
            b.setEnabled(False)
        self.bar.show()
        self.status.setText("Verbinde mit Download-Server …")
        self.worker = DownloadWorker(profile, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.failed.connect(self._on_failed)
        self.worker.done.connect(lambda: self._on_done(key))
        self.worker.start()

    def _on_progress(self, done, total, label) -> None:
        if self._closing:
            return
        self.bar.setValue(int(done / max(total, 1) * 1000))
        self.status.setText(f"Lade {label} … {_gb(done)} von {_gb(total)}")

    def _on_failed(self, msg: str) -> None:
        worker, self.worker = self.worker, None
        if self._closing:
            worker.wait(5000)     # Thread ganz enden lassen, bevor das Fenster verschwindet
            super().reject()
            return
        self.ok_btn.setEnabled(True)
        self.ok_btn.setText("Erneut versuchen")
        for b in self.group.buttons():
            b.setEnabled(True)
        self.status.setText(f"<span style='color:#b00020'>{msg}</span>")

    def _on_done(self, key: str) -> None:
        self.worker = None
        self.selected_profile = key
        QMessageBox.information(self, config.APP_NAME,
                                "Fertig! Die Modelle sind installiert.\n"
                                "Ab jetzt funktioniert das Programm ohne Internet.")
        self.accept()

    def reject(self) -> None:
        """Abbrechen, Esc und das Schließen des Fensters: erst den Download anhalten.

        Sonst liefe er unsichtbar weiter, und ein zweiter Versuch schriebe in dieselbe Datei.
        """
        if self.worker is None:
            super().reject()
            return
        if not self._closing:
            self._closing = True
            self.cancel_btn.setEnabled(False)
            self.status.setText("Download wird angehalten …")
            self.worker.cancel()

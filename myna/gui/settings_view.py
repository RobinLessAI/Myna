"""Einstellungen: Leistungsprofil mit den genauen Modellnamen, Sprechererkennung, Aufnahme, Speicherorte."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .. import config, hardware, models
from . import icons, theme
from .widgets import button, card, clear_layout, esc, label
from .work_view import SPEAKER_OPTIONS

if TYPE_CHECKING:
    from .main_window import MainWindow


def gb(x: float) -> str:
    if x < 0.1:
        return f"{x * 1024:.0f} MB".replace(".", ",")
    return f"{x:.1f} GB".replace(".", ",")


def _section(title: str, sub: str = "") -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(10)
    t = label(title, "H2")
    lay.addWidget(t)
    if sub:
        lay.addWidget(label(sub, "Small", wrap=True))
    return lay


def _model_line(name: str, meta: str, kind: str) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(1)
    k = label(kind.upper())
    lay.addWidget(k)
    k.setStyleSheet(f"font-size:10px; font-weight:700; color:{theme.MUTED}; letter-spacing:1px;")
    n = label(name)
    n.setStyleSheet("font-weight:600;")
    lay.addWidget(n)
    lay.addWidget(label(meta, "Small", wrap=True))
    return w


class SettingsView(QWidget):
    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("Header")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(24, 14, 24, 14)
        hl.setSpacing(2)
        hl.addWidget(label("Einstellungen", "H1"))
        self.hw_lbl = label("", "Small")
        hl.addWidget(self.hw_lbl)
        root.addWidget(head)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("Content")
        sa.setObjectName("Content")
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(24, 20, 24, 24)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        cw = QWidget()
        cw.setMaximumWidth(960)
        self.col = QVBoxLayout(cw)
        self.col.setContentsMargins(0, 0, 0, 0)
        self.col.setSpacing(26)
        wrap.addWidget(cw, 8)
        wrap.addStretch(1)
        outer.addLayout(wrap)
        outer.addStretch(1)
        sa.setWidget(inner)
        root.addWidget(sa, 1)

        # Leistungsprofil
        sec = _section("Leistungsprofil", "Bestimmt, welche KI-Modelle verwendet werden. Größere Modelle sind "
                       "genauer, brauchen aber mehr Arbeitsspeicher. Ein Wechsel lädt fehlende Modelle einmalig "
                       "herunter.")
        self.profiles = QGridLayout()
        self.profiles.setSpacing(12)
        sec.addLayout(self.profiles)
        self.col.addLayout(sec)

        # Sprechererkennung
        sec = _section("Sprechererkennung", "Erkennt nach der Transkription, wer wann spricht. Namen übernimmt "
                       "die KI aus der Vorstellung; ändern kannst du sie jederzeit über die Stimmproben.")
        row = QHBoxLayout()
        lbl = label("Standard für neue Aufnahmen")
        row.addWidget(lbl)
        self.spk = QComboBox()
        self.spk.setAccessibleName("Sprechererkennung Standard")
        for text, code in SPEAKER_OPTIONS:
            self.spk.addItem(text, code)
        self.spk.currentIndexChanged.connect(lambda: ctrl.set_option("speakers", self.spk.currentData()))
        row.addWidget(self.spk)
        row.addStretch(1)
        sec.addLayout(row)
        self.spk_card = card()
        sl = QHBoxLayout(self.spk_card)
        sl.setContentsMargins(16, 12, 16, 12)
        spk = models.speaker_model() or {}
        sl.addWidget(_model_line(spk.get("name", "–"),
                                 f"{spk.get('publisher', '')} · {spk.get('license', '')} · "
                                 f"{gb(float(spk.get('size_gb', 0)))} · läuft über sherpa-onnx", "Stimmerkennung"), 1)
        self.spk_state = label("", "Small")
        sl.addWidget(self.spk_state)
        self.spk_dl = button("Herunterladen", "Primary", "download", slot=ctrl.download_speaker_model)
        sl.addWidget(self.spk_dl)
        sec.addWidget(self.spk_card)
        self.names = QCheckBox("Namen automatisch erkennen, wenn sich jemand vorstellt oder angesprochen wird")
        self.names.toggled.connect(lambda on: ctrl.set_option("auto_names", on))
        sec.addWidget(self.names)
        self.col.addLayout(sec)

        # Aufnahme
        sec = _section("Aufnahme")
        self.auto = QCheckBox("Nach der Aufnahme automatisch transkribieren und zusammenfassen")
        self.auto.toggled.connect(lambda on: ctrl.set_option("auto_after_recording", on))
        self.echo = QCheckBox("Echo-Unterdrückung (automatisch, wenn Lautsprecher ins Mikrofon zurückspielen)")
        self.echo.toggled.connect(lambda on: ctrl.set_option("echo_cancel", on))
        sec.addWidget(self.auto)
        sec.addWidget(self.echo)
        self.col.addLayout(sec)

        # Speicherorte
        sec = _section("Speicherorte")
        for title, fn in (("Aufnahmen", config.recordings_dir), ("Vorlagen", config.templates_dir),
                          ("KI-Modelle", config.models_dir)):
            r = card()
            rl = QHBoxLayout(r)
            rl.setContentsMargins(14, 10, 10, 10)
            ic = QLabel()
            ic.setPixmap(icons.pixmap("folder", theme.TEXT_2, 18))
            rl.addWidget(ic)
            tx = QVBoxLayout()
            tx.setSpacing(0)
            tx.addWidget(label(title))
            p = label(str(fn()), "Small")
            p.setTextInteractionFlags(Qt.TextSelectableByMouse)
            tx.addWidget(p)
            rl.addLayout(tx, 1)
            rl.addWidget(button("Öffnen", slot=lambda _=False, f=fn: ctrl.open_folder(f())))
            sec.addWidget(r)
        note = QFrame()
        note.setStyleSheet(f"QFrame {{ background:{theme.OK_BG}; border-radius:10px; }}")
        nl = QHBoxLayout(note)
        nl.setContentsMargins(12, 10, 12, 10)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("lock", theme.OK_GREEN, 16, 2.2))
        nl.addWidget(ic, 0, Qt.AlignTop)
        nl.addWidget(label("Myna arbeitet komplett offline. Nur beim einmaligen Herunterladen der Modelle wird eine "
                           "Verbindung zu huggingface.co aufgebaut. Aufnahmen, Transkripte und Zusammenfassungen "
                           "verlassen nie diesen Computer.", wrap=True), 1)
        sec.addWidget(note)
        self.col.addLayout(sec)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        c = self.ctrl
        hw = hardware.detect()
        rec = hardware.recommend_profile(hw)
        self.hw_lbl.setText(f"Dein Computer: {hw.summary()}")
        clear_layout(self.profiles)
        current = c.settings.get("profile")
        for i, p in enumerate(models.list_profiles()):
            active = p.key == current
            installed = models.profile_installed(p)
            box = QPushButton()
            box.setCursor(Qt.PointingHandCursor)
            box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)  # Höhe richtet sich nach dem Inhalt
            box.setEnabled(not c.busy and not c.recording)
            box.setAccessibleName(f"Profil {p.label}" + (" (aktiv)" if active else ""))
            border = f"2px solid {theme.ACCENT}" if active else f"1px solid {theme.BORDER_SOFT}"
            bg = theme.ACCENT_LIGHT if active else "#ffffff"
            box.setStyleSheet(f"QPushButton {{ text-align:left; background:{bg}; border:{border}; border-radius:14px;"
                              f" padding:0; }} QPushButton:hover {{ border-color:{theme.ACCENT}; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 14, 16, 14)
            bl.setSpacing(10)
            top = QHBoxLayout()
            t = label(p.label, "H2")
            top.addWidget(t)
            top.addStretch(1)
            if active:
                chip = "Aktiv"
                style = f"color:{theme.ACCENT_HOVER}; background:{theme.ACCENT_SOFT};"
            elif p.key == rec:
                chip = "Empfohlen"
                style = f"color:#047857; background:{theme.OK_BG};"
            elif installed:
                chip = "Installiert"
                style = "color:#374151; background:#f3f4f6;"
            else:
                chip = ""
                style = ""
            if chip:
                ch = label(chip)
                ch.setStyleSheet(style + " border-radius:10px; padding:2px 8px; font-size:11px; font-weight:600;")
                top.addWidget(ch)
            bl.addLayout(top)
            bl.addWidget(label(p.description, "Small", wrap=True))
            w, l = p.whisper, p.llm
            bl.addWidget(_model_line(w.get("name", p.whisper_key),
                                     f"{w.get('publisher', '')} · {w.get('license', '')} · {gb(float(w['size_gb']))}",
                                     "Transkription"))
            bl.addWidget(_model_line(l.get("name", p.llm_key),
                                     f"{l.get('publisher', '')} · {l.get('license', '')} · {l.get('quant', '')} · "
                                     f"{gb(float(l['size_gb']))}", "Zusammenfassung"))
            foot = label(("Installiert · " if installed else "") + f"Download gesamt: ca. {gb(p.total_size_gb)}", "Small", wrap=True)
            bl.addWidget(foot)
            for lbl in box.findChildren(QLabel):
                lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
                lbl.setStyleSheet(lbl.styleSheet() + " background:transparent;")
            box.clicked.connect(lambda _=False, k=p.key: c.change_profile(k))
            self.profiles.addWidget(box, 0, i)
            self.profiles.setColumnStretch(i, 1)

        i = self.spk.findData(c.settings.get("speakers", "auto"))
        self.spk.blockSignals(True)
        self.spk.setCurrentIndex(max(0, i))
        self.spk.blockSignals(False)
        ok = models.speaker_installed()
        self.spk_state.setText("✓ Installiert" if ok else "Nicht installiert")
        self.spk_state.setStyleSheet(f"color:{'#047857' if ok else theme.MUTED}; font-size:12px;")
        self.spk_dl.setVisible(not ok)
        self.spk_dl.setEnabled(not c.busy)
        for box, key, default in ((self.auto, "auto_after_recording", True), (self.echo, "echo_cancel", True),
                                  (self.names, "auto_names", True)):
            box.blockSignals(True)
            box.setChecked(bool(c.settings.get(key, default)))
            box.blockSignals(False)

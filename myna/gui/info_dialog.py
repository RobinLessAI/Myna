"""Fenster „Information“: Programm, Version und Hersteller."""
from __future__ import annotations

import datetime as _dt

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QTextBrowser, QVBoxLayout

from .. import config
from . import icons, theme
from .widgets import button, label


class InfoDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Information – {config.APP_NAME}")
        self.setModal(True)
        self.setFixedWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 26, 28, 22)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignHCenter)

        ic = QLabel()
        ic.setPixmap(icons.logo(64))
        ic.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic)
        name = label(config.APP_NAME, "Title")
        name.setAlignment(Qt.AlignCenter)
        lay.addWidget(name)
        ver = label(f"Version {config.APP_VERSION} · {config.APP_TAGLINE}", "Muted", wrap=True)
        ver.setAlignment(Qt.AlignCenter)
        lay.addWidget(ver)
        lay.addSpacing(10)

        logo_path = icons.asset("hersteller-logo.png")
        if logo_path.exists():
            lg = QLabel()
            pm = QPixmap(str(logo_path))
            dpr = self.devicePixelRatioF() or 1.0
            pm = pm.scaledToWidth(int(180 * dpr), Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            lg.setPixmap(pm)
            lg.setAlignment(Qt.AlignCenter)
            lg.setAccessibleName("Robin Weniger")
            lay.addWidget(lg)
            lay.addSpacing(6)

        maker = label(f"<span style='color:{theme.MUTED}'>Hersteller:</span> {config.MANUFACTURER}<br>"
                      f"{config.MANUFACTURER_ADDRESS}", rich=True, wrap=True)
        maker.setAlignment(Qt.AlignCenter)
        lay.addWidget(maker)
        web = config.MANUFACTURER_WEB
        links = label(f"<a style='color:{theme.ACCENT_HOVER}' href='{web}'>{web.replace('https://', '')}</a>"
                      f"&nbsp;&nbsp;·&nbsp;&nbsp;<a style='color:{theme.ACCENT_HOVER}' "
                      f"href='mailto:{config.MANUFACTURER_MAIL}'>{config.MANUFACTURER_MAIL}</a>", rich=True)
        links.setOpenExternalLinks(True)
        links.setTextInteractionFlags(Qt.TextBrowserInteraction)
        links.setAlignment(Qt.AlignCenter)
        lay.addWidget(links)
        lay.addSpacing(10)
        oss = label("Myna verwendet Open-Source-Software, u. a. Whisper, faster-whisper, llama.cpp, Qwen3, "
                    "sherpa-onnx, WeSpeaker und Qt.", "Small", wrap=True)
        oss.setAlignment(Qt.AlignCenter)
        lay.addWidget(oss)
        lic = button("Lizenzen anzeigen", "Ghost", slot=self._licenses)
        lic.setStyleSheet(f"QPushButton {{ color:{theme.ACCENT_HOVER}; font-size:13px; }}")
        lay.addWidget(lic, 0, Qt.AlignHCenter)
        cp = label(f"© {_dt.date.today().year} {config.MANUFACTURER}. Alle Rechte vorbehalten.", "Small", wrap=True)
        cp.setAlignment(Qt.AlignCenter)
        lay.addWidget(cp)
        lay.addSpacing(8)
        close = button("Schließen", "Primary", slot=self.accept)
        close.setDefault(True)
        lay.addWidget(close, 0, Qt.AlignHCenter)

    def _licenses(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Lizenzen")
        dlg.resize(720, 520)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setStyleSheet("QTextBrowser { background:#fff; }")
        p = config.resource_dir() / "THIRD_PARTY_LICENSES.md"
        view.setMarkdown(p.read_text(encoding="utf-8") if p.exists() else "Lizenzdatei nicht gefunden.")
        lay.addWidget(view, 1)
        lay.addWidget(button("Schließen", slot=dlg.accept), 0, Qt.AlignRight)
        dlg.exec()

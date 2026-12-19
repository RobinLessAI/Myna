"""Programmstart."""
from __future__ import annotations

import sys

from . import config


def _setup_logging() -> None:
    """Im fertigen Programm gibt es keine Konsole – Ausgaben landen in einer Logdatei."""
    if getattr(sys, "frozen", False) or sys.stdout is None or sys.stderr is None:
        log = open(config.data_dir() / "protokoll.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = log
        sys.stderr = log


def main() -> None:
    config.force_offline()  # vor allen anderen Importen: keine Netzwerkzugriffe durch Bibliotheken
    _setup_logging()

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow

    app = QApplication(sys.argv)
    if "--selbsttest" in sys.argv:
        import os
        import tempfile

        from . import selftest
        # Testlauf in einem Wegwerf-Ordner, damit keine echten Benutzerdaten berührt werden
        tmp = tempfile.mkdtemp()
        os.environ.setdefault("MITSCHRIFT_DATA_DIR", os.path.join(tmp, "data"))
        os.environ.setdefault("MITSCHRIFT_USER_DIR", os.path.join(tmp, "user"))
        sys.exit(0 if selftest.run() else 1)

    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)
    app.setStyle("Fusion")
    for icon in (config.resource_dir() / "icon.png", config.resource_dir() / "packaging" / "icon.png"):
        if icon.exists():
            app.setWindowIcon(QIcon(str(icon)))
            break

    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        win._choose_file(sys.argv[1])  # Datei per "Öffnen mit" übergeben
    QTimer.singleShot(300, win.ensure_setup)
    sys.exit(app.exec())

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
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow

    app = QApplication(sys.argv)
    if "--selbsttest" in sys.argv:
        import os
        import tempfile

        from . import selftest
        # Testlauf in einem Wegwerf-Ordner, damit keine echten Benutzerdaten berührt werden
        tmp = tempfile.mkdtemp()
        os.environ.setdefault("MYNA_DATA_DIR", os.path.join(tmp, "data"))
        os.environ.setdefault("MYNA_USER_DIR", os.path.join(tmp, "user"))
        sys.exit(0 if selftest.run() else 1)

    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)
    app.setOrganizationName(config.APP_AUTHOR)
    app.setStyle("Fusion")
    from .gui import icons, theme
    theme.apply(app)
    app.setWindowIcon(icons.logo_icon())

    win = MainWindow()
    win.show()
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        win.choose_file(sys.argv[1])  # Datei per "Öffnen mit" übergeben
    QTimer.singleShot(300, win.ensure_setup)
    sys.exit(app.exec())

"""Programmstart."""
from __future__ import annotations

import os
import sys

from . import config

LOG_MAX_BYTES = 2 * 1024 * 1024


def _setup_logging() -> None:
    """Im fertigen Programm gibt es keine Konsole – Ausgaben landen in einer Logdatei."""
    if getattr(sys, "frozen", False) or sys.stdout is None or sys.stderr is None:
        path = config.data_dir() / "protokoll.log"
        try:
            if path.exists() and path.stat().st_size > LOG_MAX_BYTES:   # nicht endlos wachsen lassen
                os.replace(path, path.with_name("protokoll.alt.log"))
        except OSError:
            pass
        log = open(path, "a", encoding="utf-8", buffering=1)
        sys.stdout = log
        sys.stderr = log
        import datetime
        print(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} Myna {config.APP_VERSION} gestartet", flush=True)


def _install_excepthook() -> None:
    """Unerwartete Fehler protokollieren und einmal verständlich melden, statt still abzustürzen."""
    import traceback

    shown = {"done": False}

    def hook(exc_type, exc, tb):
        traceback.print_exception(exc_type, exc, tb)
        if exc_type is KeyboardInterrupt or shown["done"]:
            return
        shown["done"] = True
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():
                QMessageBox.warning(None, config.APP_NAME,
                                    "Es ist ein unerwarteter Fehler aufgetreten. Deine Daten sind gespeichert.\n"
                                    f"{exc_type.__name__}: {exc}\n\n"
                                    f"Details stehen in der Datei protokoll.log im Ordner\n{config.data_dir()}")
        except Exception:  # noqa: BLE001
            pass

    sys.excepthook = hook


def _install_german(app) -> None:
    """Standard-Schaltflächen von Qt („Yes“, „No“, „Cancel“) auf Deutsch."""
    from pathlib import Path

    from PySide6.QtCore import QLibraryInfo, QTranslator

    dirs = [QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)]
    base = Path(getattr(sys, "_MEIPASS", ""))
    if base.name:
        dirs += [str(base / "PySide6" / "Qt" / "translations"), str(base / "PySide6" / "translations")]
    tr = QTranslator(app)
    for d in dirs:
        if d and tr.load("qtbase_de", d):
            app.installTranslator(tr)
            app._translator = tr  # Referenz halten
            return


def main() -> None:
    config.force_offline()  # vor allen anderen Importen: keine Netzwerkzugriffe durch Bibliotheken
    selftest_mode = "--selbsttest" in sys.argv
    if selftest_mode:
        import tempfile
        # Testlauf in einem Wegwerf-Ordner, damit keine echten Benutzerdaten berührt werden
        tmp = tempfile.mkdtemp()
        os.environ.setdefault("MYNA_DATA_DIR", os.path.join(tmp, "data"))
        os.environ.setdefault("MYNA_USER_DIR", os.path.join(tmp, "user"))
    _setup_logging()

    from PySide6.QtCore import QEvent, QLockFile, QObject, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    if selftest_mode:
        from . import selftest
        sys.exit(0 if selftest.run() else 1)

    _install_excepthook()
    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(config.APP_VERSION)
    app.setOrganizationName(config.APP_AUTHOR)
    app.setStyle("Fusion")
    _install_german(app)
    from .gui import icons, theme
    theme.apply(app)
    app.setWindowIcon(icons.logo_icon())

    # Nur ein Myna gleichzeitig: Zwei Fenster würden sich beim Archiv und beim Modell-Download stören.
    lock = QLockFile(str(config.data_dir() / "myna.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, config.APP_NAME, "Myna ist bereits geöffnet.")
        sys.exit(0)

    from . import recorder
    from .gui.main_window import MainWindow

    win = MainWindow()

    class FileOpenFilter(QObject):
        """macOS: Doppelklick auf eine Audiodatei bzw. „Öffnen mit → Myna“ kommt als Ereignis, nicht als Argument."""

        def eventFilter(self, obj, ev):  # noqa: N802
            if ev.type() == QEvent.FileOpen and ev.file():
                win.choose_file(ev.file())
                win.raise_()
                win.activateWindow()
                return True
            return False

    opener = FileOpenFilter(app)
    app.installEventFilter(opener)

    win.show()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and os.path.isfile(args[0]):
        win.choose_file(args[0])  # Windows/Linux: Datei per „Öffnen mit“ übergeben

    recorder.warm_up()

    def after_start() -> None:
        win.ensure_setup()
        win.record.prepare_permission()   # Mac: Mikrofon-Freigabe jetzt klären, nicht erst beim Aufnehmen

    QTimer.singleShot(300, after_start)
    code = app.exec()
    lock.unlock()
    sys.exit(code)

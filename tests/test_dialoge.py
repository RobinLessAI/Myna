"""Dialoge, Chatbot und Transkript-Anzeige: nichts geht verloren, nichts läuft unbemerkt weiter."""
import os
import sys
import threading
import time
import types

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MYNA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYNA_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [], default_microphone=lambda: None))
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _bis(app, bedingung, sekunden=5.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and not bedingung():
        app.processEvents()
        time.sleep(0.01)
    return bedingung()


# ------------------------------------------------------------- Einrichtung
def test_esc_haelt_den_download_an(app, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from myna import models
    from myna.gui.setup_dialog import SetupDialog
    laeuft, beendet = threading.Event(), threading.Event()

    def download(profile, prog, cancel):
        laeuft.set()
        cancel.wait(10)
        beendet.set()
        raise models.DownloadCancelled()

    monkeypatch.setattr(models, "download_profile", download)
    d = SetupDialog()
    d.show()
    d._start()
    assert laeuft.wait(3)
    QTest.keyClick(d, Qt.Key_Escape)
    assert _bis(app, lambda: not d.isVisible())
    assert beendet.is_set() and d.worker is None


# ---------------------------------------------------------------- Vorlagen
@pytest.fixture
def editor(app, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from myna.gui.template_editor import TemplateEditor
    antwort = types.SimpleNamespace(wert=QMessageBox.Cancel, gefragt=0)

    def frage(*a, **k):
        antwort.gefragt += 1
        return antwort.wert

    monkeypatch.setattr(QMessageBox, "question", frage)
    e = TemplateEditor()
    e.show()
    e.body.setPlainText("MEIN TEXT")
    yield e, antwort
    e.dirty = False
    e.close()


def test_wechsel_der_vorlage_fragt_nach(app, editor):
    from PySide6.QtWidgets import QMessageBox

    from myna import templates
    e, antwort = editor
    erste, zweite = e.list.item(0).text(), e.list.item(1).text()

    e.list.setCurrentRow(1)                                     # Abbrechen: alles bleibt, wie es war
    app.processEvents()
    assert antwort.gefragt == 1
    assert e.list.currentRow() == 0 and e.body.toPlainText() == "MEIN TEXT" and e.dirty

    antwort.wert = QMessageBox.Save
    e.list.setCurrentRow(1)
    app.processEvents()
    assert e.current.name == zweite and e.list.currentItem().text() == zweite and not e.dirty
    assert next(t for t in templates.load_all() if t.name == erste).body == "MEIN TEXT"


def test_wechsel_der_vorlage_verwerfen(app, editor):
    from PySide6.QtWidgets import QMessageBox

    from myna import templates
    e, antwort = editor
    antwort.wert = QMessageBox.Discard
    e.list.setCurrentRow(1)
    app.processEvents()
    assert e.list.currentRow() == 1 and not e.dirty
    assert all(t.body != "MEIN TEXT" for t in templates.load_all())


@pytest.mark.parametrize("weg", ["esc", "schliessen"])
def test_schliessen_der_vorlagen_fragt_nach(app, editor, weg):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMessageBox
    e, antwort = editor

    def zu():
        QTest.keyClick(e, Qt.Key_Escape) if weg == "esc" else e.close()

    zu()
    assert antwort.gefragt == 1 and e.isVisible() and e.body.toPlainText() == "MEIN TEXT"
    antwort.wert = QMessageBox.Discard
    zu()
    assert not e.isVisible()


# ----------------------------------------------------------------- Chatbot
@pytest.fixture
def fenster(app):
    from myna.gui.main_window import MainWindow
    from myna.transcriber import Segment, Transcript
    w = MainWindow()
    w.show()
    w.transcript = Transcript([Segment(0, 2, "Hallo", 0)], "de", 2.0, ["", ""])
    yield w
    w.worker = None
    w.close()


def test_chat_frage_laesst_sich_abbrechen(app, fenster, monkeypatch):
    from myna import summarizer

    class _Summ:
        verlauf = None

        def answer(self, text, frage, verlauf, token, status, cancel):
            _Summ.verlauf = verlauf
            if frage == "Kurz?":
                return "Ja."
            if frage == "Kaputt?":
                raise RuntimeError("x")
            cancel.wait(10)
            raise summarizer.Cancelled()

    monkeypatch.setattr(fenster, "ensure_setup", lambda: True)
    monkeypatch.setattr(fenster, "get_summarizer", _Summ)
    monkeypatch.setattr(fenster, "_on_failed", lambda m: None)
    chat = fenster.chat
    chat.refresh()
    chat._send("Kurz?")
    assert _bis(app, lambda: not fenster.busy)
    chat._send("Lange?")
    assert _bis(app, lambda: not chat.stop_btn.isHidden())
    assert chat.send_btn.isHidden()
    chat.stop_btn.click()
    assert not chat.stop_btn.isEnabled() and "abgebrochen" in chat.stop_btn.text()
    assert _bis(app, lambda: not fenster.busy)
    assert chat.stop_btn.isHidden() and not chat.send_btn.isHidden()
    chat._send("Kaputt?")
    assert _bis(app, lambda: not fenster.busy)
    assert len(chat.history) == 3                       # sichtbar bleibt alles …
    chat._send("Kurz?")
    assert _bis(app, lambda: not fenster.busy)
    assert _Summ.verlauf == [("Kurz?", "Ja.")]          # … das Modell bekommt nur echte Antworten


# -------------------------------------------------------------- Transkript
def test_live_transkript_buendelt_die_anzeige(app, fenster, monkeypatch):
    fenster.transcript, fenster.phase = None, "tr"
    anzeigen = []
    echt = fenster.work._render_transcript
    monkeypatch.setattr(fenster.work, "_render_transcript", lambda: (anzeigen.append(1), echt()))
    for i in range(200):
        fenster._on_segment(i * 4.0, f"Satz Nummer {i}.")
    assert len(anzeigen) <= 2
    assert _bis(app, lambda: "Satz Nummer 199." in fenster.work.tr_view.toPlainText())

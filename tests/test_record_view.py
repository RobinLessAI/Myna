"""Aufnahme-Seite: der Start läuft im Hintergrund, die Oberfläche bleibt bedienbar."""
import os
import threading
import time
import types

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class _FakeRecorder:
    def __init__(self, *a, fail=None, **k):
        self.fail = fail
        self.release = threading.Event()
        self.stopped = False
        self.seconds = 0.0
        self.mic_level = self.sys_level = self.mic_peak = 0.0
        self.echo_cancel = False
        self.echo_active = False
        self.system_warning = None
        self.error = None

    def start(self):
        self.release.wait(5)
        if self.fail:
            raise RuntimeError(self.fail)

    def stop(self):
        self.stopped = True
        from pathlib import Path
        return Path("/nonexistent.wav")


def _view(monkeypatch, fail=None):
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    from myna import recorder
    from myna.gui import record_view

    made = []

    def factory(*a, **k):
        r = _FakeRecorder(*a, fail=fail, **k)
        made.append(r)
        return r

    monkeypatch.setattr(recorder, "Recorder", factory)
    monkeypatch.setattr(recorder, "list_microphones",
                        lambda: ([recorder.Microphone("1", "Testmikrofon")], "1"))
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: shown.append(a[2]))
    ctrl = types.SimpleNamespace(settings={}, busy=False, set_option=lambda *a: None)
    v = record_view.RecordView(ctrl)
    v.refresh_mics()
    return app, v, made, shown


def _process_until(app, cond, timeout=5):
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.01)


def test_start_im_hintergrund(monkeypatch):
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    assert v.active and not v.recording        # Start läuft, Oberfläche ist frei
    v.toggle()                                 # Doppelklick während des Starts: ignoriert
    assert len(made) == 1
    made[0].release.set()
    _process_until(app, lambda: v.recording)
    assert v.recording and not shown
    v.stop()


def test_start_fehler_wird_gemeldet(monkeypatch):
    app, v, made, shown = _view(monkeypatch, fail="Das Mikrofon liefert keinen Ton.")
    v.toggle()
    made[0].release.set()
    _process_until(app, lambda: shown)
    assert shown == ["Das Mikrofon liefert keinen Ton."]
    assert not v.active and v.btn.isEnabled()

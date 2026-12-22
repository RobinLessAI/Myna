"""Aufnahme-Seite: der Start läuft im Hintergrund, die Oberfläche bleibt bedienbar."""
import os
import threading
import time
import types
from pathlib import Path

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
        self.mic_warning = None
        self.mic_lost = False
        self.mic_sound = True
        self.error = None
        self.cancelled = False
        self.frames = 0
        self.out_path = Path("/nonexistent.wav")

    def cancel(self):
        self.cancelled = True
        self.release.set()

    def start(self):
        self.release.wait(5)
        if self.cancelled:
            from myna import recorder
            raise recorder.StartCancelled()
        if self.fail:
            raise RuntimeError(self.fail)

    def stop(self):
        self.stopped = True
        return self.out_path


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


def test_start_abbrechen(monkeypatch):
    from myna.gui import record_view
    monkeypatch.setattr(record_view, "CANCEL_AFTER_MS", 50)
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    assert v.cancel_btn.isHidden()             # normaler Start: Knopf blitzt nicht auf
    _process_until(app, lambda: not v.cancel_btn.isHidden())
    assert not v.cancel_btn.isHidden()
    v.cancel_btn.click()
    _process_until(app, lambda: not v.active)
    assert not v.active and not shown and v.btn.isEnabled() and v.cancel_btn.isHidden()


def test_abbruch_im_moment_des_starts_beendet_die_aufnahme(monkeypatch):
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    made[0].release.set()
    v._starting.wait(2000)                     # läuft schon, die Oberfläche weiß es noch nicht
    v.cancel_start()
    _process_until(app, lambda: not v.active)
    assert made[0].stopped and not v.recording


def test_beenden_waehrend_des_starts_friert_nicht_ein(monkeypatch):
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    t0 = time.monotonic()
    v.shutdown()
    assert time.monotonic() - t0 < 1


def test_stopp_blockiert_die_oberflaeche_nicht(monkeypatch):
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    made[0].release.set()
    _process_until(app, lambda: v.recording)
    frei = threading.Event()
    monkeypatch.setattr(made[0], "stop", lambda: (frei.wait(3), Path("/nonexistent.wav"))[1])
    t0 = time.monotonic()
    v.stop()
    assert time.monotonic() - t0 < 0.5 and v.active
    frei.set()
    _process_until(app, lambda: not v.active)
    assert v.btn.isEnabled()


def test_ausfall_wird_angezeigt(monkeypatch):
    app, v, made, shown = _view(monkeypatch)
    v.toggle()
    made[0].release.set()
    _process_until(app, lambda: v.recording)
    made[0].mic_lost, made[0].mic_warning = True, "Das Mikrofon liefert seit 00:00:03 keinen Ton mehr."
    v._tick()
    assert v.state_lbl.text() == "Mikrofon ausgefallen"
    assert not v.warn.isHidden() and "keinen Ton mehr" in v.warn.text()
    made[0].mic_lost, made[0].mic_warning = False, None
    v._tick()
    assert v.state_lbl.text() == "Aufnahme läuft" and v.warn.isHidden()
    v.stop()
    _process_until(app, lambda: not v.active)


def test_hinweis_zur_freigabe(monkeypatch):
    from myna import recorder
    app, v, made, shown = _view(monkeypatch)
    zustand = ["offen", 0.5]
    monkeypatch.setattr(recorder, "mac_mic_permission", lambda: zustand[0])
    monkeypatch.setattr(recorder, "mac_mic_request_age", lambda: zustand[1])
    gefragt = []
    monkeypatch.setattr(recorder, "mac_request_mic_access", lambda: gefragt.append(1))
    v.prepare_permission()
    assert gefragt and v.perm.isHidden()       # der Dialog von macOS ist gerade erst erschienen
    zustand[1] = 5.0
    v.check_permission()
    assert not v.perm.isHidden() and "Freigabe zurücksetzen" in v.perm_lbl.text()
    monkeypatch.setattr(recorder, "mac_reset_mic_access", lambda: True)
    v.reset_permission()
    v.check_permission()
    assert "Zurückgesetzt" in v.perm_lbl.text()   # Rückmeldung wird nicht sofort überschrieben
    zustand[0] = "erlaubt"
    v.check_permission()
    assert v.perm.isHidden() and not v._perm_timer.isActive()

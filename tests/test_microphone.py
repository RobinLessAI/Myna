"""Mikrofon-Auswahl: gespeicherte Text-IDs müssen auch zu Zahlen-IDs (macOS/CoreAudio) passen."""
from myna.recorder import open_microphone


class _Mic:
    def __init__(self, id, name):
        self.id, self.name = id, name


class _FakeSC:
    def __init__(self, mics, default):
        self._mics, self._default = mics, default

    def all_microphones(self, include_loopback=False):
        return list(self._mics)

    def default_microphone(self):
        return self._default


def _sc():
    a, b = _Mic(120, "MacBook Air-Mikrofon"), _Mic(87, "USB-Headset")
    return _FakeSC([a, b], a), a, b


def test_mac_zahlen_id_als_text():
    sc, a, b = _sc()
    assert open_microphone(sc, "87") is b
    assert open_microphone(sc, "120") is a


def test_unbekannte_id_nutzt_namen_dann_standard():
    sc, a, b = _sc()
    assert open_microphone(sc, "999", "USB-Headset") is b
    assert open_microphone(sc, "999", "Weg") is a
    assert open_microphone(sc, None) is a


def test_windows_text_id():
    a = _Mic("{0.0.1.00000000}.{abc}", "Mikrofon (Realtek)")
    sc = _FakeSC([a], None)
    assert open_microphone(sc, "{0.0.1.00000000}.{abc}") is a


class _MacRecorder:
    """Verhält sich wie soundcard/coreaudio: blocksize ist der Audio-Unit-Puffer (max. 512)."""

    def __init__(self, owner, blocksize):
        if blocksize is not None and not 15 <= blocksize <= 512:
            raise TypeError("blocksize must be between 15.0 and 512")
        self.owner = owner

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def record(self, numframes):
        import numpy as np
        self.owner.calls += 1
        if self.owner.calls >= 5:
            self.owner.rec._stop.set()
        return np.full((numframes, 1), 0.1, dtype=np.float32)


class _MacMic(_Mic):
    calls = 0
    rec = None

    def recorder(self, samplerate, channels=None, blocksize=None):
        return _MacRecorder(self, blocksize)


def test_mac_aufnahme_ohne_zu_grossen_puffer(tmp_path, monkeypatch):
    import sys
    import types
    from myna import recorder

    mic = _MacMic(120, "MacBook Air-Mikrofon")
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [mic], default_microphone=lambda: mic))
    monkeypatch.setattr(sys, "platform", "darwin")
    rec = recorder.Recorder("120", out_path=tmp_path / "a.wav", capture_system=False, echo_cancel=False)
    mic.rec = rec
    rec._gen = 1
    rec._mic_loop(1)
    assert rec.error is None
    assert rec.frames > 0


class _FlakyRecorder:
    """Erster Start hängt (macOS liefert keinen Ton), zweiter funktioniert."""

    def __init__(self, owner, hang):
        self.owner, self.hang = owner, hang

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def record(self, numframes):
        import numpy as np
        if self.hang:
            self.owner.release.wait()   # blockiert wie soundcard ohne Audio-Callbacks
        return np.full((numframes, 1), 0.1, dtype=np.float32)


class _FlakyMic(_Mic):
    def __init__(self, *a):
        import threading
        super().__init__(*a)
        self.opened = 0
        self.release = threading.Event()

    def recorder(self, samplerate, channels=None, blocksize=None):
        self.opened += 1
        return _FlakyRecorder(self, hang=self.opened == 1)


def test_haengendes_mikrofon_wird_neu_gestartet(tmp_path, monkeypatch):
    import sys
    import time
    import types
    import wave
    from myna import recorder

    mic = _FlakyMic(120, "MacBook Air-Mikrofon")
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [mic], default_microphone=lambda: mic))
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.5, 0.5, 0.5))
    rec = recorder.Recorder("120", out_path=tmp_path / "a.wav", capture_system=False, echo_cancel=False)
    rec.start()
    assert mic.opened == 2
    time.sleep(0.5)
    mic.release.set()          # der alte, hängende Versuch wacht auf – darf nichts kaputt machen
    time.sleep(0.2)
    rec.stop()
    with wave.open(str(tmp_path / "a.wav")) as w:
        assert w.getnframes() > 0


class _FakeHelper:
    """Hilfsprogramm für den Computer-Ton (macOS), solange es läuft, blockiert es das Mikrofon."""

    def __init__(self):
        import io
        helper = self

        class _Stdin(io.BytesIO):
            def close(self):          # stdin zu -> das Hilfsprogramm räumt auf und endet
                helper.running = False
                super().close()

        self.stdin = _Stdin()
        self.running = True

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.running = False

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.running = False


class _BlockedByHelperMic(_Mic):
    def __init__(self, *a):
        import threading
        super().__init__(*a)
        self.helper = None
        self.release = threading.Event()

    def recorder(self, samplerate, channels=None, blocksize=None):
        return _FlakyRecorder(self, hang=self.helper.running)


def test_mac_ohne_computer_ton_wenn_mikrofon_blockiert(tmp_path, monkeypatch):
    import sys
    import types
    import wave
    from myna import recorder

    mic = _BlockedByHelperMic(120, "MacBook Air-Mikrofon")
    helper = mic.helper = _FakeHelper()
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [mic], default_microphone=lambda: mic))
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(recorder, "mac_mic_permission", lambda: "erlaubt")
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.3, 0.3, 0.3))

    def fake_start(self):
        self._proc = helper
        self._sys_ready.set()

    monkeypatch.setattr(recorder.Recorder, "_start_mac_system", fake_start)
    rec = recorder.Recorder("120", out_path=tmp_path / "a.wav", echo_cancel=True)
    rec.start()
    assert not helper.running
    assert not rec.capture_system
    assert "nur das Mikrofon" in rec.system_warning
    rec.stop()
    mic.release.set()
    with wave.open(str(tmp_path / "a.wav")) as w:
        assert w.getnframes() > 0


def test_mac_verweigerte_freigabe_klare_meldung(tmp_path, monkeypatch):
    import pytest
    from myna import recorder

    monkeypatch.setattr(recorder, "mac_mic_permission", lambda: "verweigert")
    rec = recorder.Recorder("1", out_path=tmp_path / "a.wav", capture_system=False)
    with pytest.raises(RuntimeError, match="Datenschutz & Sicherheit → Mikrofon"):
        rec.start()


def test_freigabe_ausserhalb_mac_unbekannt():
    import sys
    from myna import recorder
    if sys.platform != "darwin":
        assert recorder.mac_mic_permission() == "unbekannt"


class _SoundcardLikeRecorder:
    """Wie soundcards macOS-Recorder: record() wartet auf Callbacks (_queue/_record_event)."""

    def __init__(self, owner, deliver):
        import collections
        import threading
        self.owner, self.deliver = owner, deliver
        self._queue = collections.deque()
        self._record_event = threading.Event()

    def __enter__(self):
        self.owner.open_units += 1
        return self

    def __exit__(self, *a):
        self.owner.open_units -= 1
        return False

    def record(self, numframes):
        import numpy as np
        if self.deliver:
            return np.full((numframes, 1), 0.1, dtype=np.float32)
        got = 0
        while got < numframes:
            while not self._queue:
                self._record_event.wait()
                self._record_event.clear()
            got += len(self._queue.popleft())
        return np.zeros((numframes, 1), dtype=np.float32)


class _SoundcardLikeMic(_Mic):
    def __init__(self, *a):
        super().__init__(*a)
        self.opened = 0
        self.open_units = 0

    def recorder(self, samplerate, channels=None, blocksize=None):
        self.opened += 1
        return _SoundcardLikeRecorder(self, deliver=self.opened >= 3)


def test_haengende_versuche_geben_das_mikrofon_frei(tmp_path, monkeypatch):
    import sys
    import time
    import types
    from myna import recorder

    mic = _SoundcardLikeMic(120, "MacBook Air-Mikrofon")
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [mic], default_microphone=lambda: mic))
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.3, 0.3, 0.3))
    rec = recorder.Recorder("120", out_path=tmp_path / "a.wav", capture_system=False, echo_cancel=False)
    rec.start()
    assert mic.opened == 3
    time.sleep(0.3)
    assert mic.open_units == 1          # die beiden hängenden Versuche sind wieder geschlossen
    rec.stop()
    assert mic.open_units == 0

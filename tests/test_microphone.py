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

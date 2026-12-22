"""Aufnahmestart ohne Wartezeit, Abbruch des Starts und Ausfall des Mikrofons während der Aufnahme."""
import sys
import threading
import time
import types
import wave

import numpy as np
import pytest

from myna import recorder


class _Geraet:
    """Mikrofon, das in Echtzeit liefert. modus: ton | stille | haengt | fehler (jederzeit umschaltbar);
    stumm = bleibt still, bis es neu geöffnet wird."""

    def __init__(self, id_="1", name="Testmikrofon", modus="ton"):
        self.id, self.name, self.modus = id_, name, modus
        self.geoeffnet = 0

    def recorder(self, samplerate, channels=None, blocksize=None):
        self.geoeffnet += 1
        geraet = self

        class _Rec:
            def __init__(self):
                self._queue, self._record_event = [], threading.Event()   # wie soundcard auf dem Mac
                self.stumm = geraet.modus == "stumm"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def record(self, numframes):
                if geraet.modus == "fehler":
                    raise RuntimeError("Gerät entfernt")
                if geraet.modus == "haengt":
                    self._record_event.wait(20)     # erst _wake() beendet das Warten
                    return np.zeros((numframes, 1), dtype=np.float32)
                time.sleep(numframes / samplerate)
                pegel = 0.1 if geraet.modus == "ton" and not self.stumm else 0.0
                return np.full((numframes, 1), pegel, dtype=np.float32)

        return _Rec()


@pytest.fixture
def mikrofone(monkeypatch):
    geraete = [_Geraet()]
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: list(geraete), default_microphone=lambda: geraete[0]))
    return geraete


@pytest.fixture
def mac(monkeypatch):
    """Mac mit offener Freigabe; macOS antwortet nicht von selbst."""
    zustand = types.SimpleNamespace(freigabe="offen", anfragen=[])
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(recorder, "prepare_mac_audio", lambda: None)
    monkeypatch.setattr(recorder, "mac_mic_permission", lambda: zustand.freigabe)
    monkeypatch.setattr(recorder, "_send_access_request", zustand.anfragen.append)
    monkeypatch.setattr(recorder, "_access_asked_at", None)
    return zustand


def _recorder(tmp_path, **k):
    return recorder.Recorder("1", out_path=tmp_path / "a.wav", capture_system=False, echo_cancel=False,
                             mic_name="Testmikrofon", **k)


def _warte(bedingung, sekunden=5.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and not bedingung():
        time.sleep(0.01)
    return bedingung()


def _dauer(pfad):
    with wave.open(str(pfad)) as w:
        return w.getnframes() / w.getframerate()


# ------------------------------------------------------------------ Freigabe
def test_unbeantwortete_freigabe_haelt_den_start_nicht_auf(tmp_path, mikrofone, mac):
    """Der eigentliche Fehler: Antwortete macOS nicht, begann die Aufnahme erst nach 30 Sekunden."""
    rec = _recorder(tmp_path)
    t0 = time.monotonic()
    rec.start()
    dauer = time.monotonic() - t0
    rec.stop()
    assert dauer < 1.0
    assert len(mac.anfragen) == 1


def test_freigabe_wird_nur_einmal_und_nur_wenn_offen_angefragt(mac):
    recorder.mac_request_mic_access()
    recorder.mac_request_mic_access()
    assert len(mac.anfragen) == 1
    mac.freigabe = "erlaubt"
    recorder._access_asked_at = None
    recorder.mac_request_mic_access()
    assert len(mac.anfragen) == 1


def test_aufnahme_beginnt_sobald_die_freigabe_kommt(tmp_path, mikrofone, mac):
    """Bis zur Freigabe hängt das Mikrofon; danach nicht erst die laufende Wartezeit absitzen."""
    mikrofone[0].modus = "haengt"
    rec = _recorder(tmp_path)
    t = threading.Thread(target=rec.start, daemon=True)
    t.start()
    time.sleep(0.6)
    mikrofone[0].modus, mac.freigabe = "ton", "erlaubt"
    t.join(2)
    assert not t.is_alive() and _warte(lambda: rec.mic_sound, 1)
    rec.stop()


def test_ablehnung_im_dialog_wird_sofort_gemeldet(tmp_path, mikrofone, mac):
    mikrofone[0].modus = "haengt"
    threading.Timer(0.4, lambda: setattr(mac, "freigabe", "verweigert")).start()
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="darf das Mikrofon nicht benutzen"):
        _recorder(tmp_path).start()
    assert time.monotonic() - t0 < 3
    assert not (tmp_path / "a.wav").exists()


def test_stille_bis_zur_freigabe_oeffnet_das_mikrofon_neu(tmp_path, mikrofone, mac):
    mikrofone[0].modus = "stumm"
    rec = _recorder(tmp_path)
    rec.start()
    time.sleep(0.3)
    assert not rec.mic_sound and mikrofone[0].geoeffnet == 1
    mikrofone[0].modus, mac.freigabe = "ton", "erlaubt"
    assert _warte(lambda: mikrofone[0].geoeffnet == 2 and rec.mic_sound, 3)
    assert not rec.mic_warning
    rec.stop()


def test_offene_freigabe_spaeter_versuch_behaelt_den_computer_ton(tmp_path, mikrofone, mac, monkeypatch):
    """So verhielt sich ein echter Mac: Freigabe dauerhaft offen, erst ein späterer Versuch liefert Ton."""
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.2, 0.2, 0.2))
    helfer = types.SimpleNamespace(laeuft=True)
    proc = types.SimpleNamespace(poll=lambda: None if helfer.laeuft else 0, wait=lambda t=None: 0,
                                 stdin=types.SimpleNamespace(close=lambda: setattr(helfer, "laeuft", False)))
    monkeypatch.setattr(recorder.Recorder, "_start_mac_system",
                        lambda self: (setattr(self, "_proc", proc), self._sys_ready.set()))
    geraet = mikrofone[0]
    geraet.modus = "haengt"
    oeffnen = geraet.recorder

    def recorder_(**k):
        if geraet.geoeffnet == 2:       # erst das dritte Öffnen klappt
            geraet.modus = "ton"
        return oeffnen(**k)

    geraet.recorder = recorder_
    rec = recorder.Recorder("1", out_path=tmp_path / "a.wav", echo_cancel=False)
    rec.start()
    assert geraet.geoeffnet == 3 and helfer.laeuft and rec.capture_system and not rec.system_warning
    rec.stop()
    assert not helfer.laeuft


# ------------------------------------------------------------------ Start
def test_start_laesst_sich_abbrechen(tmp_path, mikrofone):
    mikrofone[0].modus = "haengt"
    rec = _recorder(tmp_path)
    threading.Timer(0.3, rec.cancel).start()
    t0 = time.monotonic()
    with pytest.raises(recorder.StartCancelled):
        rec.start()
    assert time.monotonic() - t0 < 2
    assert not (tmp_path / "a.wav").exists()


def test_protokoll_nennt_stille_nicht_ton(tmp_path, mikrofone, capsys):
    mikrofone[0].modus = "stille"
    rec = _recorder(tmp_path)
    rec.start()
    time.sleep(0.3)
    log = capsys.readouterr().out
    assert "läuft (Versuch 1" in log and "Erster Ton" not in log
    mikrofone[0].modus = "ton"
    assert _warte(lambda: rec.mic_sound, 2)
    rec.stop()
    assert "Erster Ton vom Mikrofon" in capsys.readouterr().out


# ------------------------------------------------------------------ Ausfall
@pytest.mark.parametrize("ausfall", ["haengt", "fehler"])
def test_ausfall_wird_gemeldet_und_neu_verbunden(tmp_path, mikrofone, monkeypatch, ausfall):
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.3, 0.3, 0.3))
    monkeypatch.setattr(recorder.Recorder, "STALL_AFTER", 0.4)
    rec = _recorder(tmp_path)
    rec.start()
    t0 = time.monotonic()
    time.sleep(0.5)
    mikrofone[0].modus = ausfall
    assert _warte(lambda: rec.mic_lost, 2)
    assert "keinen Ton mehr" in rec.mic_warning
    vorher = rec.seconds
    time.sleep(0.8)
    assert rec.seconds > vorher + 0.4                  # die Zeit läuft weiter (mit Stille)
    mikrofone[0].modus = "ton"
    assert _warte(lambda: not rec.mic_lost, 3)
    assert "unterbrochen" in rec.mic_warning
    time.sleep(0.4)
    rec.stop()
    echt = time.monotonic() - t0
    assert rec.error is None
    assert abs(_dauer(tmp_path / "a.wav") - echt) < 0.6   # Zeitstempel passen noch


def test_abgezogenes_headset_wechselt_auf_anderes_mikrofon(tmp_path, mikrofone, monkeypatch):
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.3, 0.3, 0.3))
    rec = _recorder(tmp_path)
    rec.start()
    time.sleep(0.2)
    headset = mikrofone[0]
    mikrofone[:] = [_Geraet("2", "Eingebautes Mikrofon")]
    headset.modus = "fehler"
    assert _warte(lambda: rec.active_mic == "Eingebautes Mikrofon" and not rec.mic_lost, 3)
    assert "Eingebautes Mikrofon" in rec.mic_warning
    rec.stop()


def test_stopp_waehrend_ausfall_ist_schnell_und_behaelt_die_aufnahme(tmp_path, mikrofone, monkeypatch):
    monkeypatch.setattr(recorder.Recorder, "STALL_AFTER", 0.3)
    rec = _recorder(tmp_path)
    rec.start()
    time.sleep(0.6)
    mikrofone[0].modus = "haengt"
    assert _warte(lambda: rec.mic_lost, 2)
    t0 = time.monotonic()
    rec.stop()
    assert time.monotonic() - t0 < 2
    assert _dauer(tmp_path / "a.wav") > 0.4


def test_volle_festplatte_wird_gemeldet(tmp_path, mikrofone):
    rec = _recorder(tmp_path)
    rec.start()
    time.sleep(0.3)

    def voll(_daten):
        raise OSError(28, "No space left on device")

    rec._wav.writeframes = voll
    assert _warte(lambda: rec.error, 2)
    assert "Festplatte" in rec.error
    rec.stop()


def test_komprimieren_ohne_paket_behaelt_die_wav(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "av", None)     # „import av“ schlägt fehl
    p = tmp_path / "a.wav"
    p.write_bytes(b"x")
    assert recorder.compress(p) == p and p.exists()

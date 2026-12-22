"""Die Aufnahme läuft ab dem Klick, egal ob Mikrofon oder Computer-Ton schon etwas liefern."""
import sys
import threading
import time
import types
import wave
from pathlib import Path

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
                self.faellig = time.monotonic()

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
                # Taktet wie echte Hardware nach der Uhr, auch wenn sleep() auf einem lahmen Rechner überzieht
                self.faellig += numframes / samplerate
                time.sleep(max(0.0, self.faellig - time.monotonic()))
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


# ------------------------------------------------------------------ Start
@pytest.mark.parametrize("modus", ["ton", "stille", "haengt", "fehler"])
def test_aufnahme_laeuft_ab_dem_klick(tmp_path, mikrofone, modus):
    """Weder ein stummes noch ein hängendes oder fehlendes Mikrofon hält den Start auf."""
    mikrofone[0].modus = modus
    rec = _recorder(tmp_path)
    t0 = time.monotonic()
    rec.start()
    assert time.monotonic() - t0 < 0.3
    time.sleep(1.2)
    echt, gezaehlt = time.monotonic() - t0, rec.seconds
    rec.stop()
    assert rec.error is None and abs(gezaehlt - echt) < 0.5            # die Uhr läuft mit
    assert abs(_dauer(tmp_path / "a.wav") - echt) < 0.4


def test_mikrofon_kommt_spaeter_dazu(tmp_path, mikrofone, monkeypatch):
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.5, 0.5, 0.5))
    mikrofone[0].modus = "haengt"
    rec = _recorder(tmp_path)
    t0 = time.monotonic()
    rec.start()
    assert not rec.mic_warning                      # ein kurzer Moment ist normal
    assert _warte(lambda: rec.mic_lost and rec.mic_warning, 2)
    mikrofone[0].modus = "ton"
    assert _warte(lambda: rec.mic_sound and not rec.mic_lost, 2)
    ab = time.monotonic() - t0
    time.sleep(0.6)
    rec.stop()
    with wave.open(str(tmp_path / "a.wav")) as w:
        ton = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2") != 0
    assert abs(np.argmax(ton) / recorder.RATE - ab) < 0.5              # Ton steht an der richtigen Stelle


def test_protokoll_nennt_stille_nicht_ton(tmp_path, mikrofone, capsys):
    mikrofone[0].modus = "stille"
    rec = _recorder(tmp_path)
    rec.start()
    assert _warte(lambda: rec._first_block.is_set(), 2)
    time.sleep(0.2)
    log = capsys.readouterr().out
    assert "läuft (Versuch 1" in log and "Erster Ton" not in log
    mikrofone[0].modus = "ton"
    assert _warte(lambda: rec.mic_sound, 2)
    rec.stop()
    assert "Erster Ton vom Mikrofon" in capsys.readouterr().out


# ------------------------------------------------------------------ Freigabe
def test_unbeantwortete_freigabe_haelt_den_start_nicht_auf(tmp_path, mikrofone, mac):
    mikrofone[0].modus = "haengt"
    rec = _recorder(tmp_path)
    t0 = time.monotonic()
    rec.start()
    assert time.monotonic() - t0 < 0.3 and len(mac.anfragen) == 1
    time.sleep(0.4)
    mikrofone[0].modus, mac.freigabe = "ton", "erlaubt"
    assert _warte(lambda: rec.mic_sound, 1)         # sofort nach der Freigabe, ohne Rest der Wartezeit
    rec.stop()


def test_freigabe_wird_nur_einmal_und_nur_wenn_offen_angefragt(mac):
    recorder.mac_request_mic_access()
    recorder.mac_request_mic_access()
    assert len(mac.anfragen) == 1
    mac.freigabe = "erlaubt"
    recorder._access_asked_at = None
    recorder.mac_request_mic_access()
    assert len(mac.anfragen) == 1


def test_stille_bis_zur_freigabe_oeffnet_das_mikrofon_neu(tmp_path, mikrofone, mac):
    mikrofone[0].modus = "stumm"
    rec = _recorder(tmp_path)
    rec.start()
    assert _warte(lambda: rec._first_block.is_set(), 2)
    assert not rec.mic_sound and mikrofone[0].geoeffnet == 1
    mikrofone[0].modus, mac.freigabe = "ton", "erlaubt"
    assert _warte(lambda: mikrofone[0].geoeffnet == 2 and rec.mic_sound, 3)
    assert not rec.mic_warning
    rec.stop()


class _Helfer:
    """Hilfsprogramm für den Computer-Ton: liefert ständig Ton, bis es beendet wird oder verstummt."""

    def __init__(self, welt):
        self.welt, self.laeuft, self.stumm = welt, True, False
        self.stdin = types.SimpleNamespace(close=lambda: setattr(self, "laeuft", False))
        self.stdout = types.SimpleNamespace(read1=self._lesen)
        self.stderr = iter([b"READY tap\n"])
        welt.helfer.append(self)

    def _lesen(self, _n):
        while self.laeuft and self.stumm:
            time.sleep(0.01)
        time.sleep(0.05)
        return np.full(800, 0.2, dtype="<f4").tobytes() if self.laeuft else b""

    def poll(self):
        return None if self.laeuft else 0

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def helferwelt(mac, monkeypatch):
    mac.freigabe = "erlaubt"
    mac.helfer = []
    monkeypatch.setattr(recorder, "systemaudio_helper", lambda: "/helfer")
    monkeypatch.setattr(recorder.platform, "mac_ver", lambda: ("15.0", ("", "", ""), ""))
    monkeypatch.setattr(recorder.subprocess, "Popen", lambda *a, **k: _Helfer(mac))
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (0.3, 0.3, 0.3))
    monkeypatch.setattr(recorder.Recorder, "STALL_AFTER", 0.4)
    monkeypatch.setattr(recorder.Recorder, "SYS_STALL_AFTER", 0.4)
    return mac


def _mit_computer_ton(tmp_path):
    return recorder.Recorder("1", out_path=tmp_path / "a.wav", echo_cancel=False, mic_name="Testmikrofon")


def test_mac_computer_ton_laeuft_ohne_mikrofon_und_ohne_signal(tmp_path, mikrofone, helferwelt, monkeypatch):
    monkeypatch.setattr(recorder.Recorder, "TIMEOUTS", (5.0, 5.0, 5.0))
    mikrofone[0].modus = "haengt"
    rec = _mit_computer_ton(tmp_path)
    t0 = time.monotonic()
    rec.start()
    assert time.monotonic() - t0 < 0.3
    assert _warte(lambda: rec.sys_level > 0, 2) and not rec.system_warning
    rec.stop()
    assert not helferwelt.helfer[0].laeuft


def test_mac_hilfsprogramm_wartet_nicht_auf_ton():
    """Mit TapAutoStart = true wartet macOS, bis irgendein Programm Ton abspielt, und hält so lange auch das
    Mikrofon an (auf macOS 15 gemessen: 8,4 s bis zum Start und kein Computer-Ton, wenn der Mac still ist)."""
    quelle = (Path(__file__).parents[1] / "packaging/macos/systemaudio/main.swift").read_text(encoding="utf-8")
    assert "kAudioAggregateDeviceTapAutoStartKey: false," in quelle
    assert "kAudioAggregateDeviceTapAutoStartKey: true" not in quelle


def test_mac_mikrofon_hat_vortritt(tmp_path, mikrofone, helferwelt, monkeypatch):
    """Der Computer-Ton öffnet erst, wenn das Mikrofon läuft – dann aber sofort."""
    beim_start = []
    echt = recorder.Recorder._start_mac_system
    monkeypatch.setattr(recorder.Recorder, "_start_mac_system",
                        lambda self: (beim_start.append(self._first_block.is_set()), echt(self)))
    rec = _mit_computer_ton(tmp_path)
    t0 = time.monotonic()
    rec.start()
    assert _warte(lambda: rec.system_active, 2) and time.monotonic() - t0 < 0.8
    assert beim_start == [True] and len(helferwelt.helfer) == 1
    rec.stop()


def test_mac_computer_ton_blockiert_mikrofon_und_kommt_zurueck(tmp_path, mikrofone, helferwelt):
    """Verstummt das Mikrofon neben dem Computer-Ton, geht beides kurz darauf wieder – nicht nur das Mikrofon."""
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    assert _warte(lambda: rec.system_active, 2)
    erster = helferwelt.helfer[0]
    geraet, oeffnen = mikrofone[0], mikrofone[0].recorder
    geraet.modus = "haengt"

    def recorder_(**k):
        geraet.modus = "haengt" if erster.laeuft else "ton"     # frei, sobald das Hilfsprogramm weg ist
        return oeffnen(**k)

    geraet.recorder = recorder_
    assert _warte(lambda: len(helferwelt.helfer) == 2 and rec.system_active and not rec.mic_lost, 5)
    assert rec.capture_system and not rec.system_warning
    rec.stop()


def test_mac_computer_ton_laeuft_weiter_wenn_das_mikrofon_wegbleibt(tmp_path, mikrofone, helferwelt):
    """Liegt es nicht am Computer-Ton, darf er nur kurz pausieren – auch wenn das Mikrofon nie wiederkommt."""
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    assert _warte(lambda: rec.system_active and rec._first_block.is_set(), 2)
    mikrofone[0].modus = "haengt"
    assert _warte(lambda: len(helferwelt.helfer) == 2 and rec.system_active and rec.mic_lost, 5)
    time.sleep(1)
    assert rec.system_active and len(helferwelt.helfer) == 2 and rec._sys_restarts == 0
    rec.stop()


def test_mac_abgestuerztes_hilfsprogramm_wird_neu_gestartet(tmp_path, mikrofone, helferwelt):
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    for n in range(1, 4):
        assert _warte(lambda: len(helferwelt.helfer) == n and rec.system_active, 3)
        helferwelt.helfer[-1].laeuft = False
    assert _warte(lambda: len(helferwelt.helfer) == 4 and rec.system_active, 3) and not rec.system_warning
    helferwelt.helfer[-1].laeuft = False            # viermal kurz hintereinander: aufgeben und es sagen
    assert _warte(lambda: "nicht dauerhaft" in (rec.system_warning or ""), 3)
    assert not rec.mic_lost and rec.error is None
    rec.stop()


def test_mac_neustarts_zaehlen_nach_stabilem_lauf_neu(tmp_path, mikrofone, helferwelt, monkeypatch):
    monkeypatch.setattr(recorder.Recorder, "SYS_STABLE", 0.2)
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    for n in range(1, 6):       # z. B. in einer langen Besprechung mehrmals den Lautsprecher gewechselt
        assert _warte(lambda: len(helferwelt.helfer) == n and rec._sys_last - rec._sys_started > 0.3, 3)
        helferwelt.helfer[-1].laeuft = False
    assert _warte(lambda: len(helferwelt.helfer) == 6 and rec.system_active, 3)
    assert rec.capture_system and not rec.system_warning
    rec.stop()


def test_mac_computer_ton_wird_nach_ausfall_neu_gestartet(tmp_path, mikrofone, helferwelt):
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    assert _warte(lambda: rec.system_active and rec._sys_kind == "tap", 2)
    helferwelt.helfer[0].stumm = True          # z. B. auf anderen Lautsprecher gewechselt
    assert _warte(lambda: len(helferwelt.helfer) == 2 and rec.system_active, 3)
    assert not rec.mic_lost and not rec.system_warning
    rec.stop()


def test_mac_hinweis_wenn_computer_ton_ausbleibt(tmp_path, mikrofone, helferwelt, monkeypatch):
    echt = _Helfer.__init__
    monkeypatch.setattr(_Helfer, "__init__", lambda self, welt: (echt(self, welt), setattr(self, "stumm", True))[0])
    rec = _mit_computer_ton(tmp_path)
    rec.start()
    assert _warte(lambda: rec.system_warning == recorder.SYS_NO_DATA, 3)
    assert len(helferwelt.helfer) == 1         # nicht neu starten, während macOS vielleicht fragt
    helferwelt.helfer[0].stumm = False
    assert _warte(lambda: rec.system_warning is None and rec.system_active, 2)
    rec.stop()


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
    assert "keine Daten" in rec.mic_warning
    vorher = rec.seconds
    time.sleep(0.8)
    assert rec.seconds > vorher + 0.4                  # die Zeit läuft weiter (mit Stille)
    mikrofone[0].modus = "ton"
    assert _warte(lambda: not rec.mic_lost, 3)
    assert "nicht zu hören" in rec.mic_warning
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

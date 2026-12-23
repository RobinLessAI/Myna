"""Komplette Aufnahme anhören: Lesen, Springen, Anhalten, Lautsprecherwechsel und die Bedienung im Fenster."""
import collections
import os
import sys
import threading
import time
import types
import wave

import numpy as np
import pytest

from myna import player

RATE = player.RATE


def _wav(path, sekunden=3.0, rate=16000, channels=1):
    """Der Ton verrät die Stelle: Die Lautstärke steigt gleichmäßig von 0 (Anfang) auf 0,8 (Ende)."""
    x = np.linspace(0, 0.8, int(sekunden * rate))
    pcm = (np.repeat(x[:, None], channels, axis=1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return path


class Lautsprecher:
    """Wie soundcard auf Windows/Linux: play() wartet, bis Platz im Puffer ist."""

    def __init__(self, id="eins", tempo=20.0, kaputt_nach=None):
        self.id, self.tempo, self.kaputt_nach = id, tempo, kaputt_nach
        self.gespielt = []

    def player(self, samplerate, channels, blocksize=None):
        assert (samplerate, channels) == (RATE, 2)
        # Voreinstellung: auf Windows nur 10 ms (knackt), auf Linux bis zu 2 s (Anzeige läuft vor)
        assert sys.platform == "darwin" or 0.1 <= blocksize / RATE <= 0.3
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def play(self, data):
        if self.kaputt_nach is not None and len(self.ton()) >= self.kaputt_nach * RATE:
            raise RuntimeError("Error 0x88890004")      # Windows: AUDCLNT_E_DEVICE_INVALIDATED
        self.gespielt.append(np.array(data))
        time.sleep(len(data) / RATE / self.tempo)

    def ton(self):
        return np.concatenate(self.gespielt)[:, 0] if self.gespielt else np.zeros(0)


class MacLautsprecher(Lautsprecher):
    """Wie soundcard auf dem Mac: Stücke zu 512 Samples in einer Schlange, die ein eigener Thread leert."""

    def __init__(self, tempo=20.0, stirbt_nach=None):
        super().__init__("mac", tempo)
        self._queue = collections.deque()
        self._au = types.SimpleNamespace(blocksize=512)
        self.stirbt_nach = stirbt_nach
        self.leer = 0           # so oft war mitten im Stück nichts da = Knacken
        self.laengste = 0
        self._ende = threading.Event()

    def __enter__(self):
        self._ende.clear()
        threading.Thread(target=self._abspielen, daemon=True).start()
        return self

    def __exit__(self, *a):
        self._ende.set()
        self._queue.clear()

    def _abspielen(self):
        t0, n = time.monotonic(), 0
        while not self._ende.is_set():
            soll = int((time.monotonic() - t0) * RATE * self.tempo / 512)
            while n < soll:
                n += 1
                if self.stirbt_nach is not None and len(self.gespielt) * 512 > self.stirbt_nach * RATE:
                    return
                if self._queue:
                    self.gespielt.append(self._queue.popleft())
                elif self.gespielt:
                    self.leer += 1
            time.sleep(0.001)

    def play(self, data, wait=True):
        assert not wait, "würde bis zum Ende warten – dann stockt der Ton"
        for i in range(0, len(data), 512):
            self._queue.append(np.array(data[i:i + 512]))
        self.laengste = max(self.laengste, len(self._queue))


@pytest.fixture
def geraete(monkeypatch):
    """Der erste Eintrag ist der Standard-Lautsprecher."""
    liste = [Lautsprecher()]
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        default_speaker=lambda: liste[0], all_microphones=lambda include_loopback=False: [],
        default_microphone=lambda: None))
    return liste


def _spiele(path, start=0.0, sekunden=10):
    p, fertig, ergebnis = player.Player(), threading.Event(), []
    p.play(path, lambda err: (ergebnis.append(err), fertig.set()), start)
    assert fertig.wait(sekunden), "Wiedergabe endet nicht"
    return p, ergebnis[0]


def _stelle(ton, dauer=3.0):
    return ton / 0.8 * dauer


# ------------------------------------------------------------------- Lesen
@pytest.mark.parametrize("channels", [1, 2])
def test_wav_wird_vollstaendig_gelesen(tmp_path, channels):
    ton = np.concatenate(list(player.decode(_wav(tmp_path / "a.wav", channels=channels))))
    assert ton.shape[1] == 2 and abs(len(ton) / RATE - 3) < 0.02
    assert np.allclose(ton[:, 0], ton[:, 1])
    assert abs(_stelle(ton[RATE, 0]) - 1) < 0.02


@pytest.mark.parametrize("endung", ["wav", "m4a"])
def test_springen_trifft_die_stelle(tmp_path, endung):
    """M4A ist das Format der Aufnahmen aus Myna. Erkennbar bleibt die Stelle dort an einem Tonsprung."""
    from myna import recorder
    n = 60 * 16000
    x = np.sin(np.arange(n) / 5) * 0.05
    x[40 * 16000:] *= 10                            # ab Sekunde 40 laut
    pfad = tmp_path / "lang.wav"
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    if endung == "m4a":
        pfad = recorder.compress(pfad)
        assert pfad.suffix == ".m4a"
    ton = np.concatenate(list(player.decode(pfad, 38.0)))[:, 0]
    laut = np.flatnonzero(np.abs(ton) > 0.2)[0] / RATE
    assert abs(laut - 2.0) < 0.1, laut             # AAC verschiebt um 64 ms, im Transkript genauso
    assert abs(len(ton) / RATE - 22) < 0.1


def test_lange_aufnahme_wird_nicht_ganz_geladen(tmp_path):
    bloecke = player.decode(_wav(tmp_path / "a.wav", 600))
    t0 = time.monotonic()
    assert len(next(bloecke)) <= player.BLOCK
    assert time.monotonic() - t0 < 0.5
    bloecke.close()


# --------------------------------------------------------------- Abspielen
def test_spielt_alles_und_meldet_das_ende(tmp_path, geraete):
    p, err = _spiele(_wav(tmp_path / "a.wav"))
    ton = geraete[0].ton()
    assert err is None and 3 <= len(ton) / RATE < 3.3
    assert abs(p.position - 3) < 0.02


def test_mac_ohne_aussetzer_und_mit_wenig_vorlauf(tmp_path, geraete):
    geraete[0] = mac = MacLautsprecher(tempo=4)
    p, err = _spiele(_wav(tmp_path / "a.wav"))
    ton = np.concatenate(mac.gespielt)[:, 0]
    assert err is None and len(ton) / RATE >= 3
    luecken = np.flatnonzero(np.diff(ton[:int(2.9 * RATE)]) < -0.01)
    assert not len(luecken)
    assert mac.laengste * 512 / RATE < player.LEAD + 0.35   # am Ende kommen 0,25 s Stille dazu


def test_anhalten_und_weiterspielen(tmp_path, geraete):
    geraete[0] = Lautsprecher(tempo=2)
    pfad = _wav(tmp_path / "a.wav")
    p, meldungen = player.Player(), []
    p.play(pfad, meldungen.append)
    ende = time.monotonic() + 10
    while p.position < 0.5 and time.monotonic() < ende:
        time.sleep(0.01)
    t0 = time.monotonic()
    p.stop()
    assert time.monotonic() - t0 < 0.5 and not p.playing
    halt = p.position
    assert 0.5 <= halt < 2.5
    time.sleep(0.1)
    assert p.position == halt and meldungen == []
    vorher = len(geraete[0].ton())
    assert 0 <= vorher / RATE - halt < player.BUFFER + 0.15     # nichts Ungehörtes wird übersprungen
    geraete[0].tempo = 50
    p, err = _spiele(pfad, halt)
    assert err is None and abs(_stelle(geraete[0].ton()[vorher + 100]) - halt) < 0.05


def test_neuer_lautsprecher_spielt_an_derselben_stelle_weiter(tmp_path, geraete, monkeypatch):
    monkeypatch.setattr(player, "DEVICE_CHECK", 0.05)
    erster, zweiter = geraete[0], Lautsprecher("zwei")
    erster.tempo = 4
    pfad = _wav(tmp_path / "a.wav")
    threading.Timer(0.3, lambda: geraete.insert(0, zweiter)).start()
    _p, err = _spiele(pfad)
    assert err is None and len(erster.ton()) and len(zweiter.ton())
    gesamt = np.concatenate([erster.ton(), zweiter.ton()])
    assert abs(len(gesamt) / RATE - 3.25) < 0.05            # nichts doppelt, nichts verloren
    assert abs(_stelle(zweiter.ton()[0]) - len(erster.ton()) / RATE) < 0.05


def test_abgezogener_lautsprecher_auf_windows(tmp_path, geraete):
    kaputt, neu = Lautsprecher(kaputt_nach=1.5), Lautsprecher("zwei")
    geraete[0] = kaputt
    normal = kaputt.play

    def play(data):
        try:
            normal(data)
        except RuntimeError:
            geraete.insert(0, neu)
            raise

    kaputt.play = play
    _p, err = _spiele(_wav(tmp_path / "a.wav"))
    assert err is None and abs(len(neu.ton()) / RATE - 1.75) < 0.1


def test_verstummter_lautsprecher_auf_dem_mac(tmp_path, geraete, monkeypatch):
    monkeypatch.setattr(player, "DEVICE_DEAD", 0.3)
    geraete[0] = tot = MacLautsprecher(stirbt_nach=1.5)
    neu = Lautsprecher("zwei")
    threading.Timer(0.35, lambda: geraete.insert(0, neu)).start()
    _p, err = _spiele(_wav(tmp_path / "a.wav"))
    assert err is None and len(tot.gespielt) and len(neu.ton()) / RATE > 0.8


def test_fehler_werden_verstaendlich_gemeldet(tmp_path, geraete):
    kaputt = tmp_path / "kaputt.m4a"
    kaputt.write_bytes(b"das ist kein Ton" * 100)
    assert "nicht lesen" in _spiele(kaputt)[1]
    geraete[0] = Lautsprecher(kaputt_nach=0)
    assert "Lautsprecher" in _spiele(_wav(tmp_path / "a.wav"))[1]


def test_echter_lautsprecher(tmp_path):
    """Ohne Attrappe: Läuft die echte Ausgabe im richtigen Tempo? (Auf dem Mac die soundcard-Interna.)"""
    try:
        import soundcard as sc
        sc.default_speaker()
    except Exception:  # noqa: BLE001 – kein Audio-Server oder kein Gerät
        pytest.skip("kein Lautsprecher vorhanden")
    pfad = tmp_path / "leise.wav"
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.full(16000 * 3, 3, "<i2").tobytes())
    p, fertig, ergebnis = player.Player(), threading.Event(), []
    t0 = time.monotonic()
    p.play(pfad, lambda err: (ergebnis.append(err), fertig.set()))
    stellen = []
    while not fertig.wait(0.25) and time.monotonic() - t0 < 20:
        stellen.append((time.monotonic() - t0, p.position))
    dauer = time.monotonic() - t0
    print("Stellen:", [(round(t, 2), round(pos, 2)) for t, pos in stellen], "Dauer:", round(dauer, 2))
    assert ergebnis == [None]
    assert 2.4 < dauer < 8 and abs(p.position - 3) < 0.1
    # Zwischen erstem und letztem Messwert läuft die Anzeige so schnell wie die Uhr
    unterwegs = [(t, pos) for t, pos in stellen if 0.3 < pos < 2.7]
    (ta, a), (tb, b) = unterwegs[0], unterwegs[-1]
    assert abs((b - a) - (tb - ta)) < 0.6


# ------------------------------------------------------------------ Fenster
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def fenster(tmp_path, monkeypatch, geraete):
    monkeypatch.setenv("MYNA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYNA_USER_DIR", str(tmp_path / "user"))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from myna import archive, config
    from myna.transcriber import Segment, Transcript
    for i, name in enumerate(("Alpha", "Beta")):
        src = _wav(config.recordings_dir() / f"{name}.wav")
        e = archive.new_entry(str(src), owned_audio=True, name=name)
        e.created = f"2026-12-0{i + 1}T10:00:00"
        e.set_transcript(Transcript([Segment(0, 3, "Hallo.", 0)], "de", 3.0))
        archive.save(e)
    from myna.gui.main_window import MainWindow
    geraete[0] = Lautsprecher(tempo=1.5)
    w = MainWindow()
    w.show()
    w.navigate("archive")
    w.bis = lambda bedingung, sekunden=5.0: _bis(app, bedingung, sekunden)
    yield w
    w.player.stop()
    w.close()
    app.processEvents()


def _bis(app, bedingung, sekunden):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and not bedingung():
        app.processEvents()
        time.sleep(0.01)
    return bool(bedingung())


def _zeile(w, name):
    return next(r for r in w.archive_view.rows if r.e.name == name)


def test_abspielknopf_im_archiv(fenster, geraete):
    w, leiste = fenster, fenster.player_bar
    assert not leiste.isVisible()
    _zeile(w, "Alpha").play.click()
    assert leiste.isVisible() and leiste.playing and leiste.name == "Alpha"
    assert "anhalten" in _zeile(w, "Alpha").play.accessibleName()
    assert "anhören" in _zeile(w, "Beta").play.accessibleName()
    assert w.bis(lambda: leiste.slider.value() > 300)
    _zeile(w, "Alpha").play.click()                 # anhalten
    assert not leiste.playing and not w.player.playing and 0.3 < leiste.pos < 3
    halt = leiste.pos
    leiste.btn.click()                              # weiter
    assert leiste.playing and w.player.position >= halt
    _zeile(w, "Beta").play.click()                  # andere Aufnahme
    assert leiste.name == "Beta" and w.player.position < 0.2
    assert w.bis(lambda: not leiste.playing, 20)    # bis zum Ende
    assert leiste.isVisible() and leiste.pos == 0 and leiste.slider.value() == 0


def test_springen_mit_dem_regler(fenster):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    w, leiste = fenster, fenster.player_bar
    _zeile(w, "Alpha").play.click()
    w.bis(lambda: False, 0.1)
    s = leiste.slider
    QTest.mousePress(s, Qt.LeftButton, pos=QPoint(s.width() // 2, s.height() // 2))
    assert leiste.playing and w.player.position < 1     # erst beim Loslassen springen
    assert "00:00:01 / 00:00:03" == leiste.time.text()
    QTest.mouseRelease(s, Qt.LeftButton, pos=QPoint(s.width() // 2, s.height() // 2))
    assert leiste.playing and 1.4 <= w.player.position < 1.9
    leiste.pause()
    leiste.seek(0.5)                                    # angehalten springen: bleibt angehalten
    assert not leiste.playing and leiste.pos == 0.5
    leiste.btn.click()
    assert 0.5 <= w.player.position < 1


def test_laeuft_beim_blaettern_weiter_und_im_transkript_bedienbar(fenster):
    w, leiste = fenster, fenster.player_bar
    _zeile(w, "Alpha").play.click()
    w.open_entry(_zeile(w, "Alpha").e.id)
    assert leiste.playing and w.work.listen_btn.text() == "Anhalten"
    w.work.listen_btn.click()
    assert not leiste.playing and w.work.listen_btn.text() == "Anhören"


def test_eigene_aufnahme_beendet_die_wiedergabe(fenster, monkeypatch):
    """Sonst landet das Abgespielte als Computer-Ton in der neuen Aufnahme."""
    w = fenster
    _zeile(w, "Alpha").play.click()
    w.record.starting.emit()
    assert not w.player.playing and not w.player_bar.isVisible()
    monkeypatch.setattr(type(w), "recording", property(lambda self: True))
    w.player_bar.toggle(w.entries[0])
    assert not w.player.playing and "Während einer Aufnahme" in w.toast_w.text()
    monkeypatch.undo()


def test_loeschen_und_fehlende_datei(fenster):
    w, leiste = fenster, fenster.player_bar
    e = _zeile(w, "Alpha").e
    _zeile(w, "Alpha").play.click()
    w.delete_entry(e)
    assert not w.player.playing and not leiste.isVisible() and not os.path.exists(e.source)
    os.unlink(_zeile(w, "Beta").e.source)
    _zeile(w, "Beta").play.click()
    assert not leiste.isVisible() and "nicht gefunden" in w.toast_w.text()

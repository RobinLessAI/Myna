"""Sprecher zusammenführen: Die KI hat eine Person für zwei gehalten."""
import os
import sys
import time
import types

import pytest

from myna.transcriber import Segment, Transcript


def _tr(namen=(), auto=(), sprecher=(0, 1, 2, 1, 3, 0)):
    return Transcript([Segment(i * 4, i * 4 + 4, f"Satz {i}.", s) for i, s in enumerate(sprecher)], "de",
                      4.0 * len(sprecher), list(namen), list(auto))


def _sprecher(tr):
    return [s.speaker for s in tr.segments]


def test_nummern_ruecken_auf():
    tr = _tr()
    assert tr.merge_speakers(2, 0) == [0, 1, 0, 2]
    assert _sprecher(tr) == [0, 1, 0, 1, 2, 0] and tr.num_speakers == 3
    tr = _tr()
    assert tr.merge_speakers(0, 2) == [0, 1, 0, 2]          # die Richtung ändert nur den Namen
    assert _sprecher(tr) == [0, 1, 0, 1, 2, 0]


@pytest.mark.parametrize("namen, i, into, ergebnis", [
    (["Anna", "Ben", "", "Dora"], 2, 0, ["Anna", "Ben", "Dora"]),
    (["Anna", "Ben", "", "Dora"], 0, 2, ["Anna", "Ben", "Dora"]),   # Ziel ohne Namen: Name bleibt erhalten
    (["Anna", "Ben", "", "Dora"], 0, 1, ["Ben", "", "Dora"]),       # zwei Namen: der des Ziels gilt
    (["Anna"], 3, 1, ["Anna", "", ""]),                             # Liste kürzer als die Zahl der Sprecher
])
def test_namen(namen, i, into, ergebnis):
    tr = _tr(namen)
    tr.merge_speakers(i, into)
    assert tr.speaker_names == ergebnis


def test_hinweis_auf_ki_namen_wandert_mit():
    tr = _tr(["Anna", "", "Cem", "Dora"], [2, 3])
    tr.merge_speakers(1, 2)
    assert tr.speaker_names == ["Anna", "Cem", "Dora"] and tr.auto_names == [1, 2]
    tr = _tr(["Anna", "Ben", "Cem", "Dora"], [1])
    tr.merge_speakers(1, 0)
    assert tr.auto_names == []


def test_text_fasst_beitraege_zusammen():
    tr = _tr(sprecher=(0, 1, 0))
    tr.merge_speakers(1, 0)
    assert tr.text(timestamps=False) == "Sprecher 1: Satz 0. Satz 1. Satz 2."


def test_archiv_zaehlt_gleiche_namen_als_eine_person():
    from myna import archive
    e = archive.new_entry("/x/a.wav")
    e.set_transcript(_tr(["Anna", "anna ", "", ""]))
    assert e.num_speakers == 3


# ------------------------------------------------------------------ Fenster
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def fenster(tmp_path, monkeypatch):
    monkeypatch.setenv("MYNA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYNA_USER_DIR", str(tmp_path / "user"))
    monkeypatch.setitem(sys.modules, "soundcard", types.SimpleNamespace(
        all_microphones=lambda include_loopback=False: [], default_microphone=lambda: None))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from myna import archive
    e = archive.new_entry("/x/a.wav", name="Runde")
    e.set_transcript(_tr())
    e.summary_md, e.summary_names = "## Protokoll", [f"Sprecher {i + 1}" for i in range(4)]
    e.samples_dir.mkdir(parents=True)
    # je Sprecher eine Probe; `segment` zeigt auf den Satz, der dort gesprochen wird
    e.samples = [[{"segment": s, "start": s * 4, "end": s * 4 + 4, "file": f"{k}.wav"}]
                 for k, s in enumerate((0, 1, 2, 4))]
    for k in range(4):
        (e.samples_dir / f"{k}.wav").write_bytes(b"x")
    archive.save(e)
    from myna.gui.main_window import MainWindow
    w = MainWindow()
    w.show()
    w.open_entry(e.id)

    def warte():
        for _ in range(5):
            app.processEvents()
            time.sleep(0.005)
    w.warte = warte
    yield w
    w.close()
    app.processEvents()


def _menue(w, i):
    from PySide6.QtWidgets import QPushButton
    knopf = next(b for b in w.work.spk_panel.findChildren(QPushButton)
                 if b.accessibleName().startswith(f"Sprecher {i + 1} mit"))
    knopf.menu().aboutToShow.emit()
    return knopf.menu()


def _fuehre_zusammen(w, i, eintrag):
    menue = _menue(w, i)
    next(a for a in menue.actions() if a.text() == eintrag).trigger()
    w.warte()


def _gespeichert(w):
    from myna import archive
    return archive.load(w.entry.id)


def test_ueber_das_menue_der_karte(fenster):
    w = fenster
    w.set_speaker_name(0, "Anna")
    assert [a.text() for a in _menue(w, 2).actions()] == ["Anna (Sprecher 1)", "Sprecher 2", "Sprecher 4"]
    _fuehre_zusammen(w, 2, "Anna (Sprecher 1)")
    assert len(w.work._speaker_widgets) == 3 and w.participants() == ["Anna", "Sprecher 2", "Sprecher 3"]
    assert w.sample_info(0)["text"] == "Satz 0." and w.sample_info(0)["total"] == 2
    assert w.sample_info(2)["text"] == "Satz 4."            # Proben der anderen bleiben bei der richtigen Person
    e = _gespeichert(w)
    assert e.num_speakers == 3 and e.transcript["speaker_names"][0] == "Anna"
    assert [[p["file"] for p in s] for s in e.samples] == [["0.wav", "2.wav"], ["1.wav"], ["3.wav"]]
    assert w.banner()[0] == "names"                         # Angebot, neu zusammenzufassen


def test_rueckgaengig_behaelt_spaeter_vergebene_namen(fenster):
    w = fenster
    vorher = _gespeichert(w)
    assert not w.work.undo_btn.isVisible()
    _fuehre_zusammen(w, 1, "Sprecher 1")
    _fuehre_zusammen(w, 2, "Sprecher 1")
    assert w._num_speakers() == 2
    w.set_speaker_name(1, "Cem")                            # vorher Sprecher 3
    w.set_speaker_name(0, "Anna")
    w.work.undo_btn.click()
    w.warte()
    w.work.undo_btn.click()
    w.warte()
    e = _gespeichert(w)
    assert e.transcript["segments"] == vorher.transcript["segments"] and e.samples == vorher.samples
    assert w.participants() == ["Sprecher 1", "Sprecher 2", "Cem", "Sprecher 4"]
    assert not w.work.undo_btn.isVisible()


def test_bis_nur_noch_eine_person_uebrig_ist(fenster):
    from PySide6.QtWidgets import QPushButton
    w = fenster
    for n in (4, 3, 2):
        _fuehre_zusammen(w, n - 1, "Sprecher 1")
    assert w._num_speakers() == 1 and w.speaker_stats() == [{"share": 100, "count": 6}]
    assert not [b for b in w.work.spk_panel.findChildren(QPushButton) if "zusammenführen" in b.accessibleName()]
    assert w.work.undo_btn.isVisible()
    w.new_doc()
    assert w.merges == []


def test_viele_karten_lassen_platz_fuer_das_transkript(fenster):
    from myna import archive
    w = fenster
    w.resize(1240, 820)
    e = archive.new_entry("/x/b.wav")
    e.set_transcript(_tr(sprecher=tuple(range(8)) * 3))
    archive.save(e)
    w.open_entry(e.id)
    for _ in range(4):
        w.warte()
    assert len(w.work._speaker_widgets) == 8 and w.height() == 820
    assert w.work.spk_cards.height() <= 410 and w.work.tr_view.height() > 100
    for _ in range(6):
        w.merge_speakers(1, 0)
        w.warte()
    karten = w.work.spk_cards
    assert 150 < karten.height() == karten.widget().height() < 350      # alles sichtbar, nichts eingeklappt


def test_nicht_waehrend_der_verarbeitung(fenster):
    w = fenster
    w.worker = object()
    try:
        w.merge_speakers(1, 0)
        assert w._num_speakers() == 4
    finally:
        w.worker = None

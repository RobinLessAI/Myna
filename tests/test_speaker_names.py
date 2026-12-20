"""Automatische Sprechernamen: Antwort lesen, absichern, Ausschnitt bilden."""
import threading

from myna import speaker_names as sn
from myna.transcriber import Segment, Transcript


def _tr():
    segs = [
        Segment(0, 4, "Guten Morgen zusammen, ich bin Thomas und moderiere heute.", 0),
        Segment(4, 8, "Anna, kannst du kurz den Projektstand berichten?", 0),
        Segment(8, 14, "Gerne. Die Startseite ist fertig.", 1),
        Segment(14, 18, "Danke. Ben, wie sieht es bei dir aus?", 0),
        Segment(18, 24, "Bei mir läuft alles nach Plan, Müller bekommt das Angebot.", 2),
    ]
    return Transcript(segs, "de", 24.0)


def test_parse_answer():
    assert sn.parse_answer('Hier: {"1": "Thomas", "2": "Anna", "3": null}', 3) == {0: "Thomas", 1: "Anna"}
    assert sn.parse_answer('{"Sprecher 3": "Ben"}', 3) == {2: "Ben"}
    assert sn.parse_answer("kein json", 3) == {}
    assert sn.parse_answer('{"9": "Zoe"}', 3) == {}


def test_validate_schuetzt_vor_erfundenen_namen():
    segs = _tr().segments
    names = {0: "Thomas", 1: "Anna", 2: "Benjamin"}          # Benjamin kommt nicht vor
    assert sn.validate(names, segs) == {0: "Thomas", 1: "Anna"}
    assert sn.validate({0: "Sprecher 1", 1: "anna"}, segs) == {}  # kein Name / klein geschrieben
    assert sn.validate({0: "Anna", 1: "Anna"}, segs) == {1: "Anna"}  # nur Sprecher 2 ist belegt
    doppelt = [Segment(0, 2, "Ich bin Anna.", 0), Segment(2, 4, "Ich bin auch Anna, witzig.", 1)]
    assert sn.validate({0: "Anna", 1: "Anna"}, doppelt) == {}     # doppelt → unsicher
    assert sn.validate({0: "Ann"}, segs) == {}                    # nur Teil eines Wortes


def test_validate_nur_belegte_namen():
    segs = _tr().segments
    assert sn.validate({2: "Ben"}, segs) == {2: "Ben"}            # angesprochen, antwortet direkt
    assert sn.validate({1: "Ben"}, segs) == {}                    # Ben antwortet nicht als Sprecher 2
    assert sn.validate({1: "Müller"}, segs) == {}                 # nur erwähnt
    erwaehnt = [Segment(0, 5, "Peter hat gesagt, wir müssen sparen.", 0),
                Segment(5, 9, "Sehe ich auch so.", 1),
                Segment(9, 12, "Dann schreibe ich es Frau Weber.", 0)]
    assert sn.validate({1: "Weber", 0: "Peter"}, erwaehnt) == {}   # beide nur erwähnt


def test_vorstellungsformen():
    for text, name in [("Hallo, ich bin Anna.", "Anna"), ("Ich bin die Julia aus dem Marketing.", "Julia"),
                       ("Mein Name ist Dr. Katrin Vogel.", "Dr. Katrin Vogel"), ("Ich heiße Marco.", "Marco"),
                       ("Hier spricht Clara.", "Clara"), ("Ja, Tobias hier, hört ihr mich?", "Tobias"),
                       ("Hi everyone, I'm Sarah from sales.", "Sarah"),
                       ("Ich bin übrigens die Nina, ich vertrete heute Klaus.", "Nina")]:
        assert sn.validate({0: name}, [Segment(0, 3, text, 0)]) == {0: name}, text
    for text, name in [("Ich bin Teamleiterin bei Anna.", "Anna"), ("Anna hat gesagt, ich bin dran.", "Anna")]:
        assert sn.validate({0: name}, [Segment(0, 3, text, 0)]) == {}, text


def test_excerpt_enthaelt_alle_sprecher_chronologisch():
    ex = sn.build_excerpt(_tr())
    assert ex.index("Sprecher 1") < ex.index("Sprecher 2") < ex.index("Sprecher 3")
    assert "ich bin Thomas" in ex


def test_excerpt_langes_gespraech_bleibt_kurz():
    segs = [Segment(i, i + 1, "Bla " * 30, 0) for i in range(500)]
    segs.append(Segment(600, 601, "Hallo, hier ist Clara, sorry für die Verspätung.", 1))
    ex = sn.build_excerpt(Transcript(segs, "de", 601.0), max_chars=3000)
    assert len(ex) < 3600 and "Clara" in ex and "[…]" in ex


class _FakeSumm:
    suffix = ""

    def __init__(self, answer):
        self.answer, self.prompt = answer, ""

    def _chat(self, messages, max_tokens, cancel, on_token=None, temperature=0.3):
        self.prompt = messages[-1]["content"]
        return self.answer


def test_detect():
    fake = _FakeSumm('<think>…</think>{"1": "Thomas", "2": "Anna", "3": "Ben"}')
    assert sn.detect(_tr(), fake, 3, threading.Event()) == {0: "Thomas", 1: "Anna", 2: "Ben"}
    assert '"3": null' in fake.prompt


def test_transcript_speichert_ki_namen():
    tr = _tr()
    tr.speaker_names, tr.auto_names = ["Thomas", "", "Ben"], [0, 2]
    back = Transcript.from_dict(tr.to_dict())
    assert back.auto_names == [0, 2] and back.speaker_names[2] == "Ben"
    assert Transcript.from_dict({"segments": []}).auto_names == []

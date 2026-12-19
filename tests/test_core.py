import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("MITSCHRIFT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MITSCHRIFT_USER_DIR", str(tmp_path / "user"))


# ----------------------------------------------------------------- Vorlagen
def test_template_parse_and_roundtrip():
    from mitschrift import templates

    t = templates.parse("---\nname: Test\nbeschreibung: Eine Beschreibung\n---\n## A\nText\n")
    assert t.name == "Test" and t.description == "Eine Beschreibung" and t.body == "## A\nText"
    t2 = templates.parse(t.to_text())
    assert (t2.name, t2.description, t2.body) == (t.name, t.description, t.body)


def test_template_without_header_uses_filename(tmp_path):
    from mitschrift import templates

    t = templates.parse("Nur Anweisungen", tmp_path / "Meine Vorlage.md")
    assert t.name == "Meine Vorlage" and t.body == "Nur Anweisungen"


def test_default_templates_installed():
    from mitschrift import templates

    names = {t.name for t in templates.load_all()}
    assert {"Besprechungsprotokoll", "Interview", "Lernzusammenfassung",
            "Kundengespräch", "Kurzzusammenfassung", "Aufgabenliste"} <= names


def test_template_save_and_delete():
    from mitschrift import templates
    from mitschrift.templates import Template

    t = Template("Neu: Test/1", "d", "body")
    p = templates.save(t)
    assert p.exists() and "/" not in p.name.replace(str(p.parent), "")
    assert any(x.name == "Neu: Test/1" for x in templates.load_all())
    templates.delete(t)
    assert not p.exists()


# ----------------------------------------------------------- Modellkatalog
def test_catalog_profiles_consistent():
    from mitschrift import models

    profiles = models.list_profiles()
    assert {p.key for p in profiles} == {"kompakt", "standard", "stark"}
    for p in profiles:
        assert p.whisper["repo"] and p.llm["repo"] and p.llm["file"].endswith(".gguf")
        assert not models.profile_installed(p)


def test_recommend_profile():
    from mitschrift.hardware import HardwareInfo, recommend_profile

    hw = lambda ram: HardwareInfo(ram, 4, "Windows", "AMD64", False)  # noqa: E731
    assert recommend_profile(hw(8)) == "kompakt"
    assert recommend_profile(hw(16)) == "standard"
    assert recommend_profile(hw(32)) == "stark"


# -------------------------------------------------------------- Zusammenfassung
def count_words(s: str) -> int:
    return len(s.split())


def test_split_by_tokens_respects_limit():
    from mitschrift.summarizer import split_by_tokens

    text = "\n".join(f"[00:00:{i:02d}] " + "wort " * 30 for i in range(50))
    chunks = split_by_tokens(text, 200, count_words)
    assert len(chunks) > 1
    assert all(count_words(c) <= 200 for c in chunks)
    assert sum(count_words(c) for c in chunks) == count_words(text)


def test_split_long_line_without_newlines():
    from mitschrift.summarizer import split_by_tokens

    text = " ".join(["Das ist ein Satz mit einigen Wörtern."] * 200)
    chunks = split_by_tokens(text, 100, count_words)
    assert all(count_words(c) <= 100 for c in chunks)
    assert sum(count_words(c) for c in chunks) == count_words(text)


@pytest.mark.parametrize("pieces", [
    ["<think>", "\n\n", "</think>", "\n\n", "## Ergebnis", " Text"],
    ["<thi", "nk>\nüberlegen</th", "ink>## Ergebnis Text"],
    ["## Ergebnis", " Text"],
    ["  ", "## Erg", "ebnis Text"],
])
def test_think_filter(pieces):
    from mitschrift.summarizer import ThinkFilter

    f = ThinkFilter()
    out = "".join(f.feed(p) for p in pieces) + f.flush()
    assert out.strip() == "## Ergebnis Text"


class FakeLLM:
    """Ersatz für llama_cpp.Llama: zählt Wörter als Token und protokolliert Aufrufe."""

    def __init__(self):
        self.calls = []

    def tokenize(self, b, add_bos=False, special=False):
        return b.decode("utf-8").split()

    def create_chat_completion(self, messages, max_tokens, stream, **kw):
        user = messages[-1]["content"]
        self.calls.append(user)
        if "Notizen zu diesem Teil" in user:
            answer = "<think>\n\n</think>\n\n- Notiz"
        else:
            answer = "## Überblick\nAlles gut."
        for word in answer.split(" "):
            yield {"choices": [{"delta": {"content": word + " "}}]}


def _template():
    from mitschrift.templates import Template

    return Template("T", "", "## Überblick\nKurz.")


def test_summarize_short_single_pass():
    from mitschrift.summarizer import Summarizer

    llm = FakeLLM()
    tokens = []
    out = Summarizer("x", n_ctx=8192, llm=llm).summarize("Hallo Welt " * 50, _template(), tokens.append)
    assert len(llm.calls) == 1
    assert out.startswith("## Überblick")
    assert "".join(tokens).strip() == out


def test_summarize_long_uses_chunks():
    from mitschrift.summarizer import Summarizer

    llm = FakeLLM()
    long_text = "\n".join(f"[00:{i // 60:02d}:{i % 60:02d}] " + "wort " * 40 for i in range(400))
    statuses = []
    out = Summarizer("x", n_ctx=4096, llm=llm).summarize(long_text, _template(),
                                                         on_status=lambda s, p: statuses.append(s))
    note_calls = [c for c in llm.calls if "Notizen zu diesem Teil" in c]
    assert len(note_calls) >= 4
    assert "<notizen>" in llm.calls[-1] and "<think>" not in llm.calls[-1]
    assert out.startswith("## Überblick")
    assert any("Teil 1 von" in s for s in statuses)


def test_summarize_cancel():
    import threading

    from mitschrift.summarizer import Cancelled, Summarizer

    ev = threading.Event()
    ev.set()
    with pytest.raises(Cancelled):
        Summarizer("x", llm=FakeLLM()).summarize("text", _template(), cancel=ev)


# ------------------------------------------------------------------ Export
SAMPLE_MD = """## Überblick
Ein **wichtiger** Punkt und *kursiv*.

## Aufgaben
| Aufgabe | Verantwortlich | Frist |
|---|---|---|
| Angebot schicken | Anna | Freitag |

- Punkt eins
- [ ] Offene Aufgabe
1. Erste Entscheidung
"""


def test_export_docx(tmp_path):
    from docx import Document

    from mitschrift import exporter

    p = exporter.export(SAMPLE_MD, tmp_path / "out.docx", "Titel")
    doc = Document(str(p))
    texts = [para.text for para in doc.paragraphs]
    assert "Überblick" in texts and "Titel" in texts
    assert doc.tables and doc.tables[0].rows[1].cells[1].text == "Anna"
    bold = [r.text for para in doc.paragraphs for r in para.runs if r.bold]
    assert "wichtiger" in bold


def test_export_md_and_txt(tmp_path):
    from mitschrift import exporter

    md = exporter.export(SAMPLE_MD, tmp_path / "a.md", "T").read_text(encoding="utf-8")
    assert md.startswith("# T") and "| Anna |" in md
    txt = exporter.export(SAMPLE_MD, tmp_path / "a.txt").read_text(encoding="utf-8")
    assert "**" not in txt and "##" not in txt and "wichtiger" in txt


def test_transcript_formatting():
    from mitschrift.transcriber import Segment, Transcript

    tr = Transcript([Segment(0, 2, "Hallo."), Segment(2.5, 4, "Wie geht's?"), Segment(10, 12, "Neu.")], "de", 12)
    assert tr.text(True).splitlines()[0] == "[00:00:00] Hallo."
    assert tr.text(False) == "Hallo. Wie geht's?\n\nNeu."


def test_qt_markdown_escapes_dates_in_bullets():
    from mitschrift.exporter import qt_markdown

    assert qt_markdown("- 15. Februar: Start\n1. Echte Liste") == "- 15\\. Februar: Start\n1. Echte Liste"


def test_strip_echo():
    from mitschrift.summarizer import strip_echo

    body = "Fasse den Inhalt kurz zusammen:\n\n## In einem Satz\nKernaussage."
    assert strip_echo("Fasse den Inhalt kurz zusammen:\n\n## In einem Satz\nX", body) == "## In einem Satz\nX"
    assert strip_echo("Ein eigener Satz.\n## A", body) == "Ein eigener Satz.\n## A"


# ------------------------------------------------------------ Fragen (Q&A)
def test_answer_short_includes_transcript_and_history():
    from mitschrift.summarizer import Summarizer

    llm = FakeLLM()
    captured = {}
    orig = llm.create_chat_completion

    def spy(messages, **kw):
        captured["messages"] = messages
        return orig(messages, **kw)

    llm.create_chat_completion = spy
    out = Summarizer("x", n_ctx=8192, llm=llm).answer(
        "[00:00:01] Anna übernimmt das Angebot.", "Und bis wann?",
        history=[("Wer macht das Angebot?", "Anna.")])
    msgs = captured["messages"]
    assert "Anna übernimmt das Angebot" in msgs[0]["content"]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[-1]["content"] == "Und bis wann?" and out


def test_answer_long_transcript_extracts_per_chunk():
    from mitschrift.summarizer import Summarizer

    llm = FakeLLM()
    long_text = "\n".join(f"[00:{i // 60:02d}:{i % 60:02d}] " + "wort " * 40 for i in range(400))
    statuses = []
    Summarizer("x", n_ctx=4096, llm=llm).answer(long_text, "Was wurde entschieden?",
                                                on_status=lambda s, p: statuses.append(s))
    assert any("Durchsuche Teil 1 von" in s for s in statuses)
    assert sum("Frage: Was wurde entschieden?" in c for c in llm.calls) >= 4


# ---------------------------------------------------------------- Aufnahme
def test_sysbuffer_pads_and_limits():
    import numpy as np

    from mitschrift.recorder import RATE, _SysBuffer

    b = _SysBuffer()
    b.push(np.ones(50, dtype=np.float32))                     # vor Mikrofon-Start: verworfen
    assert b.pull(100).tolist() == [0.0] * 100                # nichts da -> Stille
    b.enabled = True
    b.push(np.ones(50, dtype=np.float32))
    out = b.pull(100)
    assert out[:50].sum() == 50 and out[50:].sum() == 0      # Rest mit Stille aufgefüllt
    b.push(np.ones(RATE * 2, dtype=np.float32))               # 2 s Rückstand bleiben erhalten
    assert b._buf.size == RATE * 2
    b.push(np.ones(RATE * 4, dtype=np.float32))               # > 5 s -> Ältestes verworfen
    assert b._buf.size == RATE * 5


def test_level_scale():
    import numpy as np

    from mitschrift.recorder import _level

    assert _level(np.zeros(100, dtype=np.float32)) == 0.0
    assert 0.9 < _level(np.ones(100, dtype=np.float32)) <= 1.0


# ------------------------------------------------------------ Echo-Erkennung
def _speechlike(n, seed):
    import numpy as np

    rng = np.random.default_rng(seed)
    env = np.repeat(rng.uniform(0, 1, n // 800 + 1), 800)[:n] ** 2   # Silben-Hüllkurve
    return (rng.standard_normal(n) * env * 0.3).astype(np.float32)


def _run_detector(mic, ref):
    from mitschrift.recorder import BLOCK, EchoDetector

    d = EchoDetector()
    for i in range(0, mic.size - BLOCK + 1, BLOCK):
        d.feed(mic[i:i + BLOCK], ref[i:i + BLOCK])
    return d


def test_echo_detector_finds_delayed_echo():
    import numpy as np

    ref = _speechlike(16000 * 6, 1)
    delay = int(0.12 * 16000)                     # 120 ms Lautsprecher->Mikrofon
    mic = np.concatenate([np.zeros(delay, np.float32), 0.4 * ref[:-delay]])
    mic += 0.01 * np.random.default_rng(9).standard_normal(mic.size).astype(np.float32)
    d = _run_detector(mic, ref)
    assert d.active and d.last_corr > 0.8


def test_echo_detector_ignores_unrelated_mic():
    ref = _speechlike(16000 * 6, 1)
    mic = _speechlike(16000 * 6, 2)               # Kopfhörer: nur eigene Stimme
    d = _run_detector(mic, ref)
    assert not d.active and d.last_corr < 0.1


def test_echo_detector_double_talk():
    import numpy as np

    ref = _speechlike(16000 * 6, 1)
    delay = int(0.06 * 16000)
    echo = np.concatenate([np.zeros(delay, np.float32), 0.5 * ref[:-delay]])
    mic = echo + _speechlike(16000 * 6, 3)        # Echo + eigene Stimme gleichzeitig
    assert _run_detector(mic, ref).active

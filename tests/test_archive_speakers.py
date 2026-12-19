import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("MYNA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MYNA_USER_DIR", str(tmp_path / "user"))


def _transcript():
    from myna.transcriber import Segment, Transcript

    segs = [Segment(0, 4, "Guten Morgen zusammen.", 0), Segment(4, 9, "Ja, gerne.", 1),
            Segment(9, 12, "Und weiter geht es.", 1), Segment(12, 15, "Danke.", 0)]
    return Transcript(segs, "de", 15.0)


# --------------------------------------------------------------- Transkript
def test_transcript_text_groups_speakers():
    tr = _transcript()
    assert tr.text(timestamps=False) == "Sprecher 1: Guten Morgen zusammen.\n\n" \
        "Sprecher 2: Ja, gerne. Und weiter geht es.\n\nSprecher 1: Danke."
    tr.speaker_names = ["Anna", "Ben"]
    assert tr.text(timestamps=True).splitlines()[1] == "[00:00:04] Ben: Ja, gerne. Und weiter geht es."


def test_transcript_dict_roundtrip():
    from myna.transcriber import Transcript

    tr = _transcript()
    tr.speaker_names = ["Anna", ""]
    tr2 = Transcript.from_dict(tr.to_dict())
    assert tr2.to_dict() == tr.to_dict() and tr2.speaker_name(1) == "Sprecher 2"


# ------------------------------------------------------------- Clustering
def test_cluster_separates_speakers():
    from myna import diarization

    rng = np.random.default_rng(1)
    a, b = rng.standard_normal(64), rng.standard_normal(64)
    emb = np.stack([a + rng.standard_normal(64) * 0.2 for _ in range(4)]
                   + [b + rng.standard_normal(64) * 0.2 for _ in range(3)])
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    order = [0, 4, 1, 5, 2, 6, 3]
    labels = diarization.cluster(emb[order])
    assert labels == [0, 1, 0, 1, 0, 1, 0]
    assert diarization.cluster(emb[order], num_speakers=1) == [0] * 7
    assert diarization.cluster(np.zeros((0, 4))) == []


# ------------------------------------------------------------------ Archiv
def test_archive_save_load_rename_delete():
    from myna import archive, config

    src = config.recordings_dir() / "aufnahme.m4a"
    src.write_bytes(b"x")
    e = archive.new_entry(str(src), owned_audio=True)
    e.set_transcript(_transcript())
    e.summary_md = "## Protokoll"
    archive.save(e)
    loaded = archive.list_entries()
    assert [x.id for x in loaded] == [e.id]
    assert loaded[0].num_speakers == 2 and loaded[0].duration == 15.0
    assert loaded[0].get_transcript().segments[1].speaker == 1
    archive.rename(loaded[0], "  Teammeeting\nMontag ")
    assert archive.load(e.id).name == "Teammeeting Montag"
    archive.delete(loaded[0])
    assert archive.list_entries() == [] and not src.exists()


def test_archive_delete_keeps_foreign_file(tmp_path):
    from myna import archive

    src = tmp_path / "eigene.mp3"
    src.write_bytes(b"x")
    e = archive.new_entry(str(src), owned_audio=False)
    archive.save(e)
    archive.delete(e)
    assert src.exists()


def test_archive_search_and_snippet():
    from myna import archive

    e = archive.new_entry("/x/teammeeting.wav")
    e.set_transcript(_transcript())
    assert archive.matches(e, "gerne") and archive.matches(e, "TEAM") and not archive.matches(e, "Budget")
    before, hit, after = archive.snippet(e, "weiter")
    assert hit == "weiter" and before.endswith("Und ") and after.startswith(" geht")


def test_rel_day_and_duration():
    import datetime as dt

    from myna import archive

    today = dt.date(2026, 12, 19)
    assert archive.rel_day(dt.datetime(2026, 12, 19, 9), today) == "Heute"
    assert archive.rel_day(dt.datetime(2026, 12, 18, 9), today) == "Gestern"
    assert archive.rel_day(dt.datetime(2026, 3, 2, 9), today) == "2. März"
    assert archive.fmt_duration(75) == "1:15 Min." and archive.fmt_duration(3725) == "1:02:05 Std."

"""Archiv: alle transkribierten Aufnahmen mit Transkript, Sprechern und Zusammenfassung.

Jeder Eintrag liegt in einem eigenen Ordner im internen Datenordner:

    archiv/<id>/eintrag.json   – Name, Datum, Dauer, Transkript, Zusammenfassung …
    archiv/<id>/proben/*.wav   – kurze Stimmproben je Sprecher

Die Audiodatei selbst bleibt, wo sie ist. Aufnahmen aus dem Programm liegen in
„Dokumente/Myna/Aufnahmen“ und werden beim Löschen des Eintrags mit gelöscht;
selbst gewählte Dateien werden nie gelöscht.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import secrets
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import config
from .transcriber import Transcript

WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."]


@dataclass
class Entry:
    id: str
    name: str
    created: str                       # ISO-Zeitpunkt
    source: str = ""                   # Pfad der Audio-/Videodatei
    owned_audio: bool = False          # True = Aufnahme aus dem Programm (wird mit gelöscht)
    duration: float = 0.0
    language: str = ""
    transcript: dict | None = None     # Transcript.to_dict()
    samples: list = field(default_factory=list)   # je Sprecher: [{segment, start, end, file}]
    summary_md: str = ""
    summary_template: str = ""
    summary_names: list = field(default_factory=list)  # Sprechernamen beim Erstellen der Zusammenfassung

    # -- abgeleitete Werte -------------------------------------------------
    @property
    def folder(self) -> Path:
        return config.archive_dir() / self.id

    @property
    def samples_dir(self) -> Path:
        return self.folder / "proben"

    @property
    def created_dt(self) -> _dt.datetime:
        try:
            return _dt.datetime.fromisoformat(self.created)
        except ValueError:
            return _dt.datetime.now()

    def get_transcript(self) -> Transcript | None:
        return Transcript.from_dict(self.transcript) if self.transcript else None

    def set_transcript(self, tr: Transcript | None) -> None:
        self.transcript = tr.to_dict() if tr else None
        if tr:
            self.duration = tr.duration or self.duration
            self.language = tr.language or self.language

    @property
    def num_speakers(self) -> int:
        """Anzahl der Personen: Sprecher mit gleichem Namen zählen als eine."""
        tr = self.transcript or {}
        names = tr.get("speaker_names", [])
        spk = {s[3] for s in tr.get("segments", []) if s[3] is not None}
        return len({(names[i].strip().lower() if i < len(names) else "") or i for i in spk})

    def plain_text(self) -> str:
        tr = self.transcript or {}
        return " ".join(s[2] for s in tr.get("segments", []))

    def source_exists(self) -> bool:
        return bool(self.source) and Path(self.source).exists()


# ---------------------------------------------------------------------------
# Speichern und Laden
# ---------------------------------------------------------------------------
def new_entry(source: str, owned_audio: bool = False, name: str | None = None) -> Entry:
    now = _dt.datetime.now().replace(microsecond=0)
    eid = now.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
    return Entry(id=eid, name=name or Path(source).stem, created=now.isoformat(),
                 source=str(source), owned_audio=owned_audio)


def save(e: Entry) -> None:
    e.folder.mkdir(parents=True, exist_ok=True)
    tmp = e.folder / "eintrag.json.tmp"
    tmp.write_text(json.dumps(asdict(e), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(e.folder / "eintrag.json")


def load(eid: str) -> Entry | None:
    p = config.archive_dir() / eid / "eintrag.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    known = Entry.__dataclass_fields__
    return Entry(**{k: v for k, v in d.items() if k in known})


def list_entries() -> list[Entry]:
    out = []
    for d in config.archive_dir().iterdir() if config.archive_dir().exists() else []:
        if d.is_dir():
            e = load(d.name)
            if e:
                out.append(e)
    out.sort(key=lambda e: e.created, reverse=True)
    return out


def rename(e: Entry, name: str) -> None:
    name = re.sub(r"[\r\n\t]+", " ", name).strip()
    if name:
        e.name = name[:120]
        save(e)


def delete(e: Entry) -> None:
    """Löscht den Eintrag; eigene Aufnahmen aus dem Programm werden mit gelöscht."""
    if e.owned_audio and e.source:
        src = Path(e.source)
        try:
            if src.exists() and config.recordings_dir().resolve() in src.resolve().parents:
                src.unlink()
        except OSError:
            pass
    shutil.rmtree(e.folder, ignore_errors=True)


# ---------------------------------------------------------------------------
# Suche und Anzeige
# ---------------------------------------------------------------------------
def matches(e: Entry, query: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    return (q in e.name.lower() or q in e.plain_text().lower()
            or q in (e.summary_template or "").lower() or q in (e.summary_md or "").lower())


def snippet(e: Entry, query: str, before: int = 60, after: int = 90) -> tuple[str, str, str]:
    """Textausschnitt (davor, Treffer, danach) für die Trefferliste."""
    text = e.plain_text() or ""
    q = query.strip().lower()
    i = text.lower().find(q) if q else -1
    if i < 0:
        if len(text) <= 150:
            return text, "", ""
        cut = text.rfind(" ", 0, 150)
        return text[:cut if cut > 0 else 150] + " …", "", ""
    start = max(0, i - before)
    if start > 0:
        sp = text.find(" ", start)
        start = sp + 1 if 0 <= sp < i else start
    end = min(len(text), i + len(q) + after)
    if end < len(text):
        sp = text.rfind(" ", i + len(q), end)
        end = sp if sp > 0 else end
    return (("… " if start > 0 else "") + text[start:i], text[i:i + len(q)],
            text[i + len(q):end] + (" …" if end < len(text) else ""))


def rel_day(dt: _dt.datetime, today: _dt.date | None = None) -> str:
    today = today or _dt.date.today()
    diff = (today - dt.date()).days
    if diff == 0:
        return "Heute"
    if diff == 1:
        return "Gestern"
    if 1 < diff < 7:
        return WEEKDAYS[dt.weekday()]
    return f"{dt.day}. {MONTHS[dt.month - 1]}" + ("" if dt.year == today.year else f" {dt.year}")


def fmt_duration(sec: float) -> str:
    sec = int(round(sec or 0))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d} Std." if h else f"{m}:{s:02d} Min."

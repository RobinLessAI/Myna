"""Transkription mit faster-whisper – komplett lokal."""
from __future__ import annotations

import gc
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import hardware


class Cancelled(Exception):
    pass


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: int | None = None


@dataclass
class Transcript:
    segments: list[Segment]
    language: str
    duration: float
    speaker_names: list[str] = field(default_factory=list)
    auto_names: list[int] = field(default_factory=list)  # Sprecher, deren Name die KI vergeben hat

    @property
    def has_speakers(self) -> bool:
        return any(s.speaker is not None for s in self.segments)

    @property
    def num_speakers(self) -> int:
        labels = [s.speaker for s in self.segments if s.speaker is not None]
        return max(labels) + 1 if labels else 0

    def merge_speakers(self, i: int, into: int) -> list[int]:
        """Sprecher `i` geht in Sprecher `into` auf (die KI hat eine Person für zwei gehalten).

        Es gilt der Name von `into`; hat er keinen, der von `i`. Die Sprecher dahinter rücken auf.
        Gibt für jede alte Sprechernummer die neue zurück.
        """
        n = self.num_speakers
        names = [self.speaker_names[k] if k < len(self.speaker_names) else "" for k in range(n)]
        named = into if names[into].strip() else i
        keep, gone = sorted((i, into))
        new = [keep if k == gone else k - (k > gone) for k in range(n)]
        auto = {new[k] for k in self.auto_names if k < n and k not in (i, into)}
        if named in self.auto_names:
            auto.add(keep)
        names[keep] = names[named]
        del names[gone]
        self.speaker_names, self.auto_names = names, sorted(auto)
        for s in self.segments:
            if s.speaker is not None:
                s.speaker = new[s.speaker]
        return new

    def speaker_name(self, idx: int | None) -> str:
        if idx is None:
            return ""
        if 0 <= idx < len(self.speaker_names) and self.speaker_names[idx].strip():
            return self.speaker_names[idx].strip()
        return f"Sprecher {idx + 1}"

    def text(self, timestamps: bool = True, speakers: bool = True) -> str:
        """Transkript als Text. Mit Sprechern: aufeinanderfolgende Sätze derselben Person
        werden zusammengefasst („[00:01:02] Anna: …“)."""
        if speakers and self.has_speakers:
            blocks: list[tuple[float, str, list[str]]] = []
            for s in self.segments:
                name = self.speaker_name(s.speaker)
                if blocks and blocks[-1][1] == name:
                    blocks[-1][2].append(s.text)
                else:
                    blocks.append((s.start, name, [s.text]))
            sep = "\n" if timestamps else "\n\n"
            return sep.join((f"[{fmt_time(t)}] " if timestamps else "") + f"{n}: {' '.join(ts)}"
                            for t, n, ts in blocks)
        if not timestamps:
            return _paragraphs(self.segments)
        return "\n".join(f"[{fmt_time(s.start)}] {s.text}" for s in self.segments)

    def to_dict(self) -> dict:
        return {"language": self.language, "duration": self.duration,
                "speaker_names": list(self.speaker_names),
                "auto_names": list(self.auto_names),
                "segments": [[round(s.start, 2), round(s.end, 2), s.text, s.speaker] for s in self.segments]}

    @classmethod
    def from_dict(cls, d: dict) -> "Transcript":
        segs = [Segment(float(a), float(b), t, sp) for a, b, t, sp in d.get("segments", [])]
        return cls(segs, d.get("language", ""), float(d.get("duration", 0)), list(d.get("speaker_names", [])),
                   [int(i) for i in d.get("auto_names", []) if isinstance(i, int)])


def fmt_time(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _paragraphs(segments: list[Segment]) -> str:
    """Fügt Segmente zu lesbaren Absätzen zusammen (neuer Absatz bei Pausen > 2 s)."""
    paras: list[str] = []
    cur: list[str] = []
    last_end = None
    for s in segments:
        if cur and last_end is not None and (s.start - last_end > 2.0 or len(" ".join(cur)) > 700):
            paras.append(" ".join(cur))
            cur = []
        cur.append(s.text)
        last_end = s.end
    if cur:
        paras.append(" ".join(cur))
    return "\n\n".join(paras)


# (Fortschritt 0..1, Text des letzten Segments)
ProgressFn = Callable[[float, str, float], None]   # Fortschritt, neuer Text, Startzeit


def transcribe(audio_path: str | Path, model_dir: str | Path, language: str | None,
               on_progress: ProgressFn, cancel: threading.Event | None = None) -> Transcript:
    from faster_whisper import WhisperModel

    cancel = cancel or threading.Event()
    model = WhisperModel(str(model_dir), device="cpu", compute_type="int8",
                         cpu_threads=hardware.worker_threads(), local_files_only=True)
    try:
        seg_iter, info = model.transcribe(
            str(audio_path),
            language=None if language in (None, "", "auto") else language,
            beam_size=5,
            vad_filter=True,                     # überspringt Stille – schneller & weniger Halluzinationen
            vad_parameters={"min_silence_duration_ms": 700},
            condition_on_previous_text=False,    # verhindert Wiederholungsschleifen bei langen Aufnahmen
        )
        duration = float(info.duration or 0) or 1.0
        segments: list[Segment] = []
        for s in seg_iter:
            if cancel.is_set():
                raise Cancelled()
            text = s.text.strip()
            if text:
                segments.append(Segment(s.start, s.end, text))
            on_progress(min(1.0, s.end / duration), text, float(s.start))
        on_progress(1.0, "", duration)
        return Transcript(segments, info.language, duration)
    finally:
        del model
        gc.collect()  # Speicher sofort freigeben, bevor das Sprachmodell geladen wird

"""Transkription mit faster-whisper – komplett lokal."""
from __future__ import annotations

import gc
import threading
from dataclasses import dataclass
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


@dataclass
class Transcript:
    segments: list[Segment]
    language: str
    duration: float

    def text(self, timestamps: bool = True) -> str:
        if not timestamps:
            return _paragraphs(self.segments)
        return "\n".join(f"[{fmt_time(s.start)}] {s.text}" for s in self.segments)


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
ProgressFn = Callable[[float, str], None]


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
            on_progress(min(1.0, s.end / duration), text)
        on_progress(1.0, "")
        return Transcript(segments, info.language, duration)
    finally:
        del model
        gc.collect()  # Speicher sofort freigeben, bevor das Sprachmodell geladen wird

"""Sprechererkennung – komplett lokal.

Ablauf (nach der Transkription):
1. Für jeden erkannten Satz wird mit WeSpeaker (über sherpa-onnx) ein „Stimmabdruck“
   berechnet (ein Zahlenvektor, der die Stimme beschreibt).
2. Ähnliche Stimmabdrücke werden zu Gruppen zusammengefasst (agglomeratives
   Clustering mit Kosinus-Ähnlichkeit). Jede Gruppe ist ein Sprecher.
3. Sehr kurze Sätze („Ja.“) bekommen den Sprecher, dessen Stimme am ähnlichsten ist.
4. Zu jedem Sprecher werden einige echte Ausschnitte als Stimmproben gespeichert,
   damit man hören kann, wer es ist, und Namen vergeben kann.

Ein Satz pro Abschnitt funktioniert in Besprechungen zuverlässiger als eine
Sprecherwechsel-Erkennung, weil Whisper Abschnitte ohnehin an Sprechpausen trennt.
"""
from __future__ import annotations

import threading
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from . import hardware

RATE = 16000
MIN_EMBED_SEC = 1.0     # kürzere Abschnitte sind für einen Stimmabdruck zu unsicher
MAX_EMBED_SEC = 20.0    # sehr lange Abschnitte: nur die Mitte verwenden (schneller)
THRESHOLD = 0.5         # Ähnlichkeit, ab der zwei Gruppen derselbe Sprecher sind
MAX_SPEAKERS_AUTO = 8
SAMPLES_PER_SPEAKER = 3
SAMPLE_MIN_SEC, SAMPLE_MAX_SEC = 2.5, 8.0


class Cancelled(Exception):
    pass


@dataclass
class SpeakerSample:
    segment: int        # Index des Abschnitts im Transkript
    start: float
    end: float
    file: str           # Dateiname der WAV-Datei (im Proben-Ordner)


@dataclass
class Diarization:
    labels: list[int]                       # Sprecher je Abschnitt (0, 1, …)
    num_speakers: int
    samples: list[list[SpeakerSample]] = field(default_factory=list)


ProgressFn = Callable[[float], None]


# ---------------------------------------------------------------------------
# Clustering (ohne zusätzliche Bibliotheken)
# ---------------------------------------------------------------------------
def cluster(emb: np.ndarray, threshold: float = THRESHOLD, num_speakers: int | None = None,
            max_speakers: int = MAX_SPEAKERS_AUTO) -> list[int]:
    """Agglomeratives Clustering (Average Linkage) über normierte Vektoren.

    Mit `num_speakers` wird bis genau zu dieser Anzahl zusammengefasst, sonst bis
    die ähnlichsten Gruppen unter `threshold` liegen.
    """
    n = len(emb)
    if n == 0:
        return []
    if n == 1:
        return [0]
    sim = (emb @ emb.T).astype(np.float32)
    np.fill_diagonal(sim, -np.inf)
    sizes = np.ones(n)
    members: list[list[int]] = [[i] for i in range(n)]
    # Je Zeile den besten Partner merken: so bleibt auch eine mehrstündige Aufnahme
    # (Tausende Abschnitte) schnell, statt bei jedem Schritt die ganze Matrix zu durchsuchen.
    best_j = np.argmax(sim, axis=1)
    best_v = sim[np.arange(n), best_j]
    groups = n
    target = max(1, num_speakers) if num_speakers else 1
    while groups > target:
        a = int(np.argmax(best_v))
        b = int(best_j[a])
        best = best_v[a]
        if best == -np.inf or (not num_speakers and best < threshold):
            break
        # Average Linkage: neue Ähnlichkeit = gewichteter Mittelwert
        new = (sim[a] * sizes[a] + sim[b] * sizes[b]) / (sizes[a] + sizes[b])
        sim[a, :] = new
        sim[:, a] = new
        sim[a, a] = -np.inf
        sim[b, :] = -np.inf
        sim[:, b] = -np.inf
        sizes[a] += sizes[b]
        members[a] += members[b]
        members[b] = []
        best_v[b] = -np.inf
        groups -= 1
        # Zeilen, deren bester Partner a oder b war, neu bestimmen; alle anderen nur mit a vergleichen
        stale = np.flatnonzero((best_j == a) | (best_j == b))
        stale = stale[best_v[stale] != -np.inf]
        better = new > best_v
        better[b] = better[a] = False
        best_j[better] = a
        best_v[better] = new[better]
        for i in set(stale.tolist()) | {a}:
            j = int(np.argmax(sim[i]))
            best_j[i], best_v[i] = j, sim[i, j]
    # zu viele Gruppen (automatisch): die kleinsten den ähnlichsten großen zuordnen
    clusters = [m for m in members if m]
    if not num_speakers and len(clusters) > max_speakers:
        clusters.sort(key=len, reverse=True)
        keep, rest = clusters[:max_speakers], clusters[max_speakers:]
        cents = [_centroid(emb, c) for c in keep]
        for c in rest:
            k = int(np.argmax([_centroid(emb, c) @ ct for ct in cents]))
            keep[k] = keep[k] + c
        clusters = keep
    # Nummerierung nach erstem Auftreten
    clusters.sort(key=min)
    labels = [0] * n
    for k, c in enumerate(clusters):
        for i in c:
            labels[i] = k
    return labels


def _centroid(emb: np.ndarray, idx: Sequence[int]) -> np.ndarray:
    c = emb[list(idx)].mean(axis=0)
    return c / (np.linalg.norm(c) or 1.0)


# ---------------------------------------------------------------------------
# Hauptfunktion
# ---------------------------------------------------------------------------
def diarize(audio_path: str | Path, segments: Sequence, model_path: str | Path,
            samples_dir: str | Path | None = None, num_speakers: int | None = None,
            on_progress: ProgressFn | None = None, cancel: threading.Event | None = None,
            audio: np.ndarray | None = None) -> Diarization:
    """Ordnet jedem Transkript-Abschnitt (mit .start/.end) einen Sprecher zu."""
    # onnxruntime (von faster-whisper) zuerst laden: sherpa-onnx bringt eine eigene onnxruntime-Bibliothek
    # mit. Unter Windows/Linux wird pro Prozess nur eine davon geladen – die neuere muss es sein.
    import onnxruntime  # noqa: F401
    import sherpa_onnx
    from faster_whisper.audio import decode_audio

    cancel = cancel or threading.Event()
    prog = on_progress or (lambda _p: None)
    if audio is None:
        audio = decode_audio(str(audio_path), sampling_rate=RATE)
    n = len(segments)
    if n == 0:
        return Diarization([], 0, [])

    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=str(model_path), num_threads=hardware.worker_threads(), provider="cpu")
    extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)

    emb: list[np.ndarray | None] = []
    for i, s in enumerate(segments):
        if cancel.is_set():
            raise Cancelled()
        dur = s.end - s.start
        if dur < MIN_EMBED_SEC:
            emb.append(None)
        else:
            a, b = s.start, s.end
            if dur > MAX_EMBED_SEC:
                mid = (a + b) / 2
                a, b = mid - MAX_EMBED_SEC / 2, mid + MAX_EMBED_SEC / 2
            chunk = audio[int(a * RATE):int(b * RATE)]
            if len(chunk) < RATE * MIN_EMBED_SEC * 0.8:
                emb.append(None)
            else:
                st = extractor.create_stream()
                st.accept_waveform(RATE, chunk.astype(np.float32))
                st.input_finished()
                v = np.asarray(extractor.compute(st), dtype=np.float32)
                emb.append(v / (np.linalg.norm(v) or 1.0))
        prog((i + 1) / n * 0.9)

    known = [i for i, e in enumerate(emb) if e is not None]
    labels = [0] * n
    if known:
        mat = np.stack([emb[i] for i in known])
        k_labels = cluster(mat, num_speakers=num_speakers)
        for i, lab in zip(known, k_labels):
            labels[i] = lab
        num = max(k_labels) + 1
        # kurze Abschnitte: vorherigen Sprecher übernehmen (meist kurze Antworten im Gesprächsfluss)
        last = labels[known[0]]
        for i in range(n):
            if emb[i] is None:
                labels[i] = last
            else:
                last = labels[i]
    else:
        num = 1

    samples: list[list[SpeakerSample]] = [[] for _ in range(num)]
    if samples_dir is not None:
        samples = save_samples(audio, segments, labels, num, Path(samples_dir))
    prog(1.0)
    return Diarization(labels, num, samples)


def save_samples(audio: np.ndarray, segments: Sequence, labels: Sequence[int], num: int,
                 folder: Path) -> list[list[SpeakerSample]]:
    """Speichert je Sprecher einige gut verständliche, echte Ausschnitte als WAV."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.wav"):
        old.unlink(missing_ok=True)
    result: list[list[SpeakerSample]] = []
    for spk in range(num):
        idx = [i for i, lab in enumerate(labels) if lab == spk]
        # bevorzugt mittellange Abschnitte (gut verständlich), sonst die längsten
        def score(i):
            d = segments[i].end - segments[i].start
            return (SAMPLE_MIN_SEC <= d <= SAMPLE_MAX_SEC, min(d, SAMPLE_MAX_SEC))
        chosen = sorted(sorted(idx, key=score, reverse=True)[:SAMPLES_PER_SPEAKER])
        lst = []
        for i in chosen:
            s = segments[i]
            a = s.start
            b = min(s.end, a + SAMPLE_MAX_SEC)
            name = f"sprecher{spk + 1}_{i}.wav"
            write_wav(folder / name, audio[int(a * RATE):int(b * RATE)])
            lst.append(SpeakerSample(i, a, b, name))
        result.append(lst)
    return result


def write_wav(path: Path, data: np.ndarray, rate: int = RATE) -> None:
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        rate = w.getframerate()
        ch = w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, rate

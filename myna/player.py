"""Spielt Aufnahmen und Stimmproben ab – mit soundcard und PyAV, die Myna ohnehin mitbringt.

Die Datei wird beim Abspielen Stück für Stück gelesen, auch eine mehrstündige Aufnahme braucht
deshalb kaum Arbeitsspeicher. PyAV liest dabei alles, was sich auch transkribieren lässt.
"""
from __future__ import annotations

import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Callable, Generator, Iterator

import numpy as np

RATE = 48000
BLOCK = RATE // 20      # 50 ms: so schnell reagiert das Anhalten
LEAD = 0.4              # Mac: so viele Sekunden im Voraus bereitstellen, damit nichts stockt
BUFFER = 0.2            # dasselbe auf Windows (von sich aus nur 10 ms: es knackt) und Linux (bis zu 2 s)
DEVICE_CHECK = 1.0      # so oft prüfen, ob ein anderer Lautsprecher gewählt wurde
DEVICE_DEAD = 2.0       # so lange nimmt der Lautsprecher nichts ab = nicht mehr da


class _DeviceGone(Exception):
    """Der Lautsprecher wurde gewechselt oder abgezogen."""


class _Unreadable(Exception):
    """Die Datei lässt sich nicht (weiter) lesen."""


class Player:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.position = 0.0     # Sekunden ab Dateianfang

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def play(self, path: str | Path, on_done: Callable[[str | None], None] | None = None,
             start: float = 0.0) -> None:
        """Spielt die Datei ab `start` im Hintergrund ab. on_done(Fehlertext oder None) folgt am Ende,
        aber nicht nach stop()."""
        self.stop()
        stop = self._stop = threading.Event()
        self.position = start

        def run() -> None:
            err = None
            try:
                self._run(Path(path), start, stop)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                err = ("Die Audiodatei lässt sich nicht lesen. Ist sie beschädigt?" if isinstance(e, _Unreadable)
                       else "Der Ton lässt sich nicht ausgeben. Ist ein Lautsprecher angeschlossen?")
            if on_done and not stop.is_set():
                on_done(err)

        self._thread = threading.Thread(target=run, name="abspielen", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Hält an und gibt Datei und Lautsprecher frei. `position` bleibt stehen."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None

    def _run(self, path: Path, start: float, stop: threading.Event) -> None:
        blocks = decode(path, start)
        try:
            self._output(blocks, start, stop)
        finally:
            blocks.close()      # schließt die Datei

    def _output(self, blocks: Iterator[np.ndarray], start: float, stop: threading.Event) -> None:
        import soundcard as sc

        from .recorder import _com_init

        _com_init()

        def read() -> np.ndarray | None:
            try:
                return next(blocks, None)
            except Exception as e:  # noqa: BLE001
                raise _Unreadable(str(e)) from e

        # Auf dem Mac ist „blocksize“ etwas anderes: der Puffer des Geräts, höchstens 512 Samples
        options = {} if sys.platform == "darwin" else {"blocksize": int(BUFFER * RATE)}
        written, block = start, read()
        retries = 0
        while block is not None and not stop.is_set():
            speaker, opened_at = sc.default_speaker(), written
            try:
                with speaker.player(samplerate=RATE, channels=2, **options) as out:
                    checked = time.monotonic()
                    while block is not None and not stop.is_set():
                        self._write(out, block, stop)
                        if stop.is_set():
                            return
                        written += len(block) / RATE
                        self.position = max(start, written - (_queued(out) if hasattr(out, "_queue") else BUFFER))
                        block = read()
                        if time.monotonic() - checked > DEVICE_CHECK:
                            checked = time.monotonic()
                            if sc.default_speaker().id != speaker.id:
                                raise _DeviceGone
                    # Was noch im Puffer liegt, zu Ende spielen
                    self._write(out, np.zeros((RATE // 4, 2), dtype=np.float32), stop)
                    end = time.monotonic() + LEAD + 1
                    while _queued(out) and time.monotonic() < end and not stop.wait(0.02):
                        pass
                    if not stop.is_set():
                        self.position = written
            except _DeviceGone:
                retries = 0 if written - opened_at > 1 else retries + 1
                if retries > 3:
                    raise
            except _Unreadable:
                raise
            except Exception:
                # Windows meldet einen abgezogenen Lautsprecher als Fehler: auf dem neuen weiterspielen.
                # Klappt schon der Anfang nicht, ist es ein echter Fehler.
                if written - opened_at <= 1:
                    raise

    @staticmethod
    def _write(out, block: np.ndarray, stop: threading.Event) -> None:
        if not hasattr(out, "_queue"):      # Windows, Linux: play() wartet selbst, bis Platz ist
            out.play(block)
            return
        # Mac: play() wartet, bis alles abgespielt ist – für Nachschub wäre es dann zu spät und es knackt.
        # Deshalb hier mit Vorlauf einreihen und selbst warten.
        left, since = _queued(out), time.monotonic()
        while left > LEAD:
            if stop.wait(0.01):
                return
            now = _queued(out)
            if now < left:
                left, since = now, time.monotonic()
            elif time.monotonic() - since > DEVICE_DEAD:
                raise _DeviceGone
        out.play(block, wait=False)


def _queued(out) -> float:
    """Mac: Sekunden, die noch auf das Abspielen warten."""
    queue = getattr(out, "_queue", None)
    return len(queue) * out._au.blocksize / RATE if queue else 0.0


def decode(path: Path, start: float = 0.0) -> Generator[np.ndarray, None, None]:
    """Liefert die Tonspur ab `start` Sekunden in kleinen Blöcken: 48 kHz, stereo, float32."""
    import av

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        first = float((stream.start_time or 0) * stream.time_base)  # manche Dateien beginnen nicht bei 0
        if start > 0:
            try:
                container.seek(int((start + first) / stream.time_base), stream=stream)
            except av.error.FFmpegError:
                pass    # nicht springbar: von vorn lesen und bis `start` verwerfen
        channels = 1 if stream.codec_context.channels == 1 else 2
        resampler = av.AudioResampler(format="flt", layout="mono" if channels == 1 else "stereo", rate=RATE)
        skip = None
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue        # beschädigte Stelle überspringen
            for frame in frames:
                if skip is None:    # der Sprung landet kurz vor der gewünschten Stelle
                    at = frame.time - first if frame.time is not None else start
                    skip = max(0, round((start - at) * RATE))
                for out in resampler.resample(frame):
                    data = out.to_ndarray().reshape(-1, channels).astype(np.float32)
                    if skip:
                        data, skip = data[skip:], max(0, skip - len(data))
                    if channels == 1:
                        data = np.repeat(data, 2, axis=1)
                    for i in range(0, len(data), BLOCK):
                        yield data[i:i + BLOCK]

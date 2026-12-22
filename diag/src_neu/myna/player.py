"""Spielt kurze WAV-Dateien ab (Stimmproben) – über soundcard, ohne zusätzliche Bibliothek."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import numpy as np


class Player:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.current: str | None = None

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def play(self, path: str | Path, on_done: Callable[[str | None], None] | None = None) -> None:
        """Spielt die Datei im Hintergrund ab. on_done(fehlertext oder None) wird danach aufgerufen."""
        self.stop()
        self._stop = threading.Event()
        stop = self._stop
        self.current = str(path)

        def run() -> None:
            err = None
            try:
                from .diarization import read_wav
                import soundcard as sc

                data, rate = read_wav(Path(path))
                block = max(1, rate // 10)
                with sc.default_speaker().player(samplerate=rate, channels=1) as p:
                    for i in range(0, len(data), block):
                        if stop.is_set():
                            break
                        p.play(data[i:i + block].astype(np.float32))
            except Exception as e:  # noqa: BLE001
                err = f"Der Ausschnitt konnte nicht abgespielt werden ({type(e).__name__})."
            if on_done:
                on_done(err)  # Aufrufer prüft über `current`, ob die Meldung noch aktuell ist

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.current = None

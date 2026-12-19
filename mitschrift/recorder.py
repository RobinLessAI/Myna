"""Audioaufnahme: ausgewähltes Mikrofon + Computer-Audio (z. B. Online-Meetings).

- Windows: Computer-Audio per WASAPI-Loopback (über die Bibliothek „soundcard“).
- macOS:   Computer-Audio über ein kleines Hilfsprogramm (ScreenCaptureKit, ab macOS 13),
           benötigt die Freigabe „Bildschirm- & Systemaudioaufnahme“.
- Linux:   Computer-Audio über den PulseAudio/PipeWire-Monitor.

Beide Quellen werden mit 16 kHz mono aufgenommen und fortlaufend gemischt. Das Mikrofon
gibt den Takt vor; fehlen Daten vom Computer-Audio (z. B. weil gerade nichts abgespielt
wird), wird mit Stille aufgefüllt. So bleiben beide Spuren auch bei langen Aufnahmen synchron.
"""
from __future__ import annotations

import datetime as _dt
import platform
import subprocess
import sys
import threading
import time
import traceback
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import config

RATE = 16000
BLOCK = 1600  # 100 ms


@dataclass
class Microphone:
    id: str
    name: str


def list_microphones() -> tuple[list[Microphone], str | None]:
    """Alle Mikrofone und die ID des Standard-Mikrofons."""
    import soundcard as sc

    mics = [Microphone(str(m.id), m.name) for m in sc.all_microphones(include_loopback=False)]
    try:
        default = str(sc.default_microphone().id)
    except Exception:  # noqa: BLE001
        default = mics[0].id if mics else None
    return mics, default


def recordings_dir() -> Path:
    p = config.user_folder() / "Aufnahmen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def new_recording_path() -> Path:
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    return recordings_dir() / f"Aufnahme_{stamp}.wav"


def _com_init() -> None:
    """Windows: Audio-Schnittstellen (COM) für den aktuellen Thread initialisieren."""
    if sys.platform == "win32":
        import ctypes

        try:
            ctypes.windll.ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED
        except Exception:  # noqa: BLE001
            pass


def _to_mono(data: np.ndarray) -> np.ndarray:
    data = np.asarray(data, dtype=np.float32)
    if data.ndim == 2:
        data = data.mean(axis=1) if data.shape[1] > 1 else data[:, 0]
    return np.nan_to_num(data)


def _level(x: np.ndarray) -> float:
    """Pegel 0..1 (für die Anzeige), logarithmisch skaliert."""
    if x.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(x * x)))
    db = 20 * np.log10(rms + 1e-9)
    return float(min(1.0, max(0.0, (db + 60) / 60)))


def _loopback_device(sc):
    """Findet das Loopback-Gerät (= „Mikrofon“, das den Ton des Standard-Lautsprechers liefert).

    Windows: gleiche ID wie der Lautsprecher. Linux: ID „<lautsprecher>.monitor“.
    """
    speaker = sc.default_speaker()
    loops = [m for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]
    for cond in (lambda m: str(m.id) == str(speaker.id),
                 lambda m: str(m.id).startswith(str(speaker.id)),
                 lambda m: speaker.name in m.name):
        for m in loops:
            if cond(m):
                return m
    return sc.get_microphone(speaker.name, include_loopback=True)


def systemaudio_helper() -> Path | None:
    """Pfad zum macOS-Hilfsprogramm für Computer-Audio (falls vorhanden)."""
    for base in (config.resource_dir(), config.resource_dir() / "build",
                 Path(sys.executable).parent):
        p = base / "mitschrift-systemaudio"
        if p.exists():
            return p
    return None


class _SysBuffer:
    """Threadsicherer Puffer für das Computer-Audio."""

    # Puffer für bis zu 5 s Computer-Audio. Hängt das Mikrofon kurz (z. B. hohe CPU-Last),
    # holt es den Rückstand danach auf. Nur wenn mehr als 5 s anstehen, wird das Älteste verworfen.
    MAX = RATE * 5

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buf = np.zeros(0, dtype=np.float32)
        self.enabled = False  # erst sammeln, wenn das Mikrofon läuft (sonst Versatz am Anfang)

    def push(self, x: np.ndarray) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._buf = np.concatenate([self._buf, x])
            if self._buf.size > self.MAX:
                self._buf = self._buf[-self.MAX:]

    def pull(self, n: int) -> np.ndarray:
        with self._lock:
            out, self._buf = self._buf[:n], self._buf[n:]
        if out.size < n:
            out = np.concatenate([out, np.zeros(n - out.size, dtype=np.float32)])
        return out


class Recorder:
    def __init__(self, mic_id: str | None, out_path: Path | None = None,
                 capture_system: bool = True) -> None:
        self.mic_id = mic_id
        self.out_path = Path(out_path) if out_path else new_recording_path()
        self.capture_system = capture_system
        self.mic_level = 0.0
        self.sys_level = 0.0
        self.frames = 0
        self.error: str | None = None          # schwerer Fehler (Aufnahme unmöglich)
        self.system_warning: str | None = None  # Computer-Audio nicht verfügbar
        self.system_active = False
        self._stop = threading.Event()
        self._sys = _SysBuffer()
        self._threads: list[threading.Thread] = []
        self._proc: subprocess.Popen | None = None
        self._started = threading.Event()

    @property
    def seconds(self) -> float:
        return self.frames / RATE

    # ------------------------------------------------------------------
    def start(self) -> None:
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        if self.capture_system:
            if sys.platform == "darwin":
                self._start_mac_system()
            else:
                t = threading.Thread(target=self._loopback_loop, name="computer-audio", daemon=True)
                t.start()
                self._threads.append(t)
        t = threading.Thread(target=self._mic_loop, name="mikrofon", daemon=True)
        t.start()
        self._threads.append(t)
        self._started.wait(5)  # kurz warten, ob das Mikrofon startet
        if self.error:
            self.stop()
            raise RuntimeError(self.error)

    def stop(self) -> Path:
        self._stop.set()
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.stdin.close()
                self._proc.terminate()
                self._proc.wait(3)
            except Exception:  # noqa: BLE001
                self._proc.kill()
        for t in self._threads:
            t.join(timeout=5)
        return self.out_path

    # ------------------------------------------------------------------ Mikrofon (Taktgeber)
    def _mic_loop(self) -> None:
        _com_init()
        wav = None
        try:
            import soundcard as sc

            mic = sc.get_microphone(self.mic_id) if self.mic_id else sc.default_microphone()
            wav = wave.open(str(self.out_path), "wb")
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            with mic.recorder(samplerate=RATE, channels=1, blocksize=BLOCK) as rec:
                self._started.set()
                while not self._stop.is_set():
                    m = _to_mono(rec.record(numframes=BLOCK))
                    self._sys.enabled = True  # ab dem ersten Mikrofon-Block synchron mitschreiben
                    s = self._sys.pull(m.size)
                    self.mic_level = _level(m)
                    self.sys_level = _level(s) if self.system_active else 0.0
                    mix = np.clip(m + s, -1.0, 1.0)
                    wav.writeframes((mix * 32767).astype("<i2").tobytes())
                    self.frames += m.size
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.error = f"Das Mikrofon konnte nicht gestartet werden: {e}"
            self._started.set()
        finally:
            if wav:
                wav.close()

    # ------------------------------------------------------------------ Computer-Audio
    def _loopback_loop(self) -> None:
        _com_init()
        try:
            import soundcard as sc

            loop = _loopback_device(sc)
            with loop.recorder(samplerate=RATE, blocksize=BLOCK) as rec:
                self.system_active = True
                while not self._stop.is_set():
                    self._sys.push(_to_mono(rec.record(numframes=BLOCK)))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.system_warning = f"Computer-Audio kann nicht aufgenommen werden ({e})."
        finally:
            self.system_active = False

    def _start_mac_system(self) -> None:
        helper = systemaudio_helper()
        mac_major = int((platform.mac_ver()[0] or "0").split(".")[0] or 0)
        if helper is None or mac_major < 13:
            self.system_warning = ("Computer-Audio wird auf dem Mac erst ab macOS 13 (Ventura) "
                                   "unterstützt. Es wird nur das Mikrofon aufgenommen.")
            return
        try:
            self._proc = subprocess.Popen([str(helper)], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            self.system_warning = f"Computer-Audio kann nicht aufgenommen werden ({e})."
            return
        threading.Thread(target=self._mac_stdout, daemon=True).start()
        threading.Thread(target=self._mac_stderr, daemon=True).start()

    def _mac_stdout(self) -> None:
        proc = self._proc
        rest = b""
        while not self._stop.is_set():
            chunk = proc.stdout.read1(BLOCK * 4) if hasattr(proc.stdout, "read1") else proc.stdout.read(BLOCK * 4)
            if not chunk:
                break
            chunk = rest + chunk
            usable = len(chunk) - len(chunk) % 4
            rest = chunk[usable:]
            self.system_active = True
            self._sys.push(np.frombuffer(chunk[:usable], dtype="<f4").astype(np.float32))
        self.system_active = False

    def _mac_stderr(self) -> None:
        for raw in self._proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("ERROR"):
                self.system_warning = (
                    "Computer-Audio ist nicht freigegeben. Bitte unter Systemeinstellungen → "
                    "Datenschutz & Sicherheit → Bildschirm- & Systemaudioaufnahme „Mitschrift“ "
                    "erlauben und das Programm neu starten. Es wird nur das Mikrofon aufgenommen."
                    f"\n({line[6:].strip()})")


def compress(wav_path: Path) -> Path:
    """Wandelt die WAV-Aufnahme in eine kleinere M4A-Datei (AAC) um. Bei Fehler bleibt die WAV."""
    import av

    out = wav_path.with_suffix(".m4a")
    try:
        with av.open(str(wav_path)) as src, av.open(str(out), "w") as dst:
            ostream = dst.add_stream("aac", rate=RATE)
            ostream.bit_rate = 64000
            ostream.layout = "mono"
            for frame in src.decode(audio=0):
                frame.pts = None
                for packet in ostream.encode(frame):
                    dst.mux(packet)
            for packet in ostream.encode(None):
                dst.mux(packet)
        if out.stat().st_size > 1000:
            wav_path.unlink()
            return out
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        if out.exists():
            out.unlink()
    return wav_path


def wait_for(cond, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False

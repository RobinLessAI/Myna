"""Audioaufnahme: ausgewähltes Mikrofon + Computer-Audio (z. B. Online-Meetings).

- Windows: Computer-Audio per WASAPI-Loopback (über die Bibliothek „soundcard“).
- macOS:   Computer-Audio über ein kleines Hilfsprogramm: ab macOS 14.2 per Core-Audio-Tap
           (Freigabe „Nur Aufnahme von Systemaudio“), auf macOS 13–14.1 per ScreenCaptureKit
           (Freigabe „Bildschirm- & Systemaudioaufnahme“).
- Linux:   Computer-Audio über den PulseAudio/PipeWire-Monitor.

Echo-Unterdrückung: Ohne Kopfhörer nimmt das Mikrofon den Lautsprecherton (die anderen
Teilnehmenden) ein zweites Mal auf. Da der Computer-Ton getrennt vorliegt, wird er mit der
WebRTC-Echo-Unterdrückung (AEC3, über das Paket „livekit“) aus dem Mikrofonsignal
herausgerechnet – genau wie Zoom/Teams es tun –, bevor beide Spuren gemischt werden.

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
BLOCK = 1600          # 100 ms
FRAME = RATE // 100   # 10 ms – Blockgröße der Echo-Unterdrückung
MIC_DELAY = RATE // 5  # Mikrofon intern um 200 ms verzögern, damit der Computer-Ton
                       # (Referenz für die Echo-Unterdrückung) sicher vorher eintrifft


@dataclass
class Microphone:
    id: str
    name: str


_hal_prepared = False


def prepare_mac_audio() -> None:
    """macOS: CoreAudio seine Benachrichtigungen auf einem eigenen Thread zustellen lassen.

    Ohne diese Einstellung nutzt CoreAudio den Haupt-Thread (die Programmoberfläche). Ist der
    gerade beschäftigt – oder wartet er auf das Mikrofon –, bleiben Geräteänderungen (z. B. durch
    das Hilfsprogramm für den Computer-Ton) liegen und das Mikrofon liefert womöglich keinen Ton.
    Apple empfiehlt dafür kAudioHardwarePropertyRunLoop = NULL.
    """
    global _hal_prepared
    if sys.platform != "darwin" or _hal_prepared:
        return
    _hal_prepared = True
    try:
        import ctypes

        ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")

        class _Addr(ctypes.Structure):
            _fields_ = [("mSelector", ctypes.c_uint32), ("mScope", ctypes.c_uint32),
                        ("mElement", ctypes.c_uint32)]

        def fourcc(t: str) -> int:
            return int.from_bytes(t.encode("ascii"), "big")

        addr = _Addr(fourcc("rnlp"), fourcc("glob"), 0)  # kAudioHardwarePropertyRunLoop, global, main
        run_loop = ctypes.c_void_p(None)
        ca.AudioObjectSetPropertyData.restype = ctypes.c_int32
        ca.AudioObjectSetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(_Addr), ctypes.c_uint32,
                                                  ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        st = ca.AudioObjectSetPropertyData(1, ctypes.byref(addr), 0, None,  # 1 = kAudioObjectSystemObject
                                           ctypes.sizeof(run_loop), ctypes.byref(run_loop))
        if st:
            print(f"CoreAudio-Benachrichtigungen: eigener Thread nicht gesetzt (OSStatus {st})", flush=True)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def list_microphones() -> tuple[list[Microphone], str | None]:
    """Alle Mikrofone und die ID des Standard-Mikrofons."""
    prepare_mac_audio()
    import soundcard as sc

    mics = [Microphone(str(m.id), m.name) for m in sc.all_microphones(include_loopback=False)]
    try:
        default = str(sc.default_microphone().id)
    except Exception:  # noqa: BLE001
        default = mics[0].id if mics else None
    return mics, default


def open_microphone(sc, mic_id: str | None, mic_name: str | None = None):
    """Mikrofon zur gespeicherten ID finden.

    Die IDs werden als Text gespeichert, auf dem Mac sind es aber Zahlen (CoreAudio) –
    deshalb wird selbst verglichen statt sc.get_microphone(id) zu benutzen. Ist das Gerät
    nicht mehr da (abgesteckt, neue ID nach Neustart), wird der Name und zuletzt das
    Standard-Mikrofon versucht.
    """
    if mic_id is not None or mic_name:
        mics = sc.all_microphones(include_loopback=False)
        for m in mics:
            if mic_id is not None and str(m.id) == str(mic_id):
                return m
        for m in mics:
            if mic_name and m.name == mic_name:
                return m
    return sc.default_microphone()


MAC_MIC_DENIED = (
    "Myna darf das Mikrofon nicht benutzen.\n\n"
    "Bitte unter Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon „Myna“ einschalten "
    "und Myna neu starten. Ist der Schalter schon an (z. B. nach einem Update von Myna), "
    "einmal aus- und wieder einschalten.")
MAC_MIC_SILENT = (
    "Das Mikrofon liefert keinen Ton.\n\n"
    "Bitte ein anderes Mikrofon wählen oder den Mac neu starten. Tritt das nach einem Update "
    "von Myna auf, die Mikrofon-Freigabe zurücksetzen (siehe Anleitung, „Häufige Fragen“).")


def _avfoundation():
    """macOS: (objc_msgSend-Fabrik, sel_registerName, AVCaptureDevice, AVMediaTypeAudio) über ctypes."""
    import ctypes

    avf = ctypes.CDLL("/System/Library/Frameworks/AVFoundation.framework/AVFoundation")
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]
    addr = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def msg(restype, *argtypes):
        # objc_msgSend muss (auf Apple-Chips zwingend) mit der genauen Signatur aufgerufen werden
        return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(addr)

    cls = objc.objc_getClass(b"AVCaptureDevice")
    media = ctypes.c_void_p.in_dll(avf, "AVMediaTypeAudio").value
    if not cls or not media:
        raise OSError("AVFoundation nicht verfügbar")
    return msg, objc.sel_registerName, cls, media


def mac_mic_permission() -> str:
    """macOS: Mikrofon-Freigabe für Myna – „erlaubt“, „verweigert“, „offen“ oder „unbekannt“.

    Fragt AVFoundation (AVCaptureDevice authorizationStatusForMediaType:) direkt über die
    Objective-C-Laufzeit ab, ohne zusätzliche Pakete. Auf anderen Systemen „unbekannt“.
    """
    if sys.platform != "darwin":
        return "unbekannt"
    try:
        import ctypes

        msg, sel, cls, media = _avfoundation()
        status = msg(ctypes.c_long, ctypes.c_void_p)(cls, sel(b"authorizationStatusForMediaType:"), media)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return "unbekannt"
    return {0: "offen", 1: "verweigert", 2: "verweigert", 3: "erlaubt"}.get(status, "unbekannt")


_access_keep: list = []  # Block und Rückruf am Leben halten (macOS ruft sie später auf)
_access_asked = False


def mac_request_mic_access(timeout: float = 30.0) -> str:
    """macOS: fragt die Mikrofon-Freigabe ausdrücklich an (Dialog „Myna möchte auf das Mikrofon
    zugreifen“) und wartet auf die Antwort. Ergebnis wie mac_mic_permission().

    Ohne diese Anfrage bleibt die Freigabe bei manchen macOS-Versionen „offen“: Der Dialog
    erscheint nicht, und CoreAudio hält das Mikrofon bei jeder Aufnahme einige Sekunden zurück.
    Aufruf: [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL)]
    – der Block wird hier von Hand als globaler Block gebaut (keine zusätzlichen Pakete).
    """
    global _access_asked
    if sys.platform != "darwin":
        return "unbekannt"
    if _access_asked:  # nur einmal je Programmstart fragen (falls macOS keinen Dialog zeigt)
        return mac_mic_permission()
    _access_asked = True
    try:
        import ctypes

        msg, sel, cls, media = _avfoundation()
        done = threading.Event()
        answer: list[bool] = []

        INVOKE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_bool)

        def invoke(_block, granted):
            answer.append(bool(granted))
            done.set()

        class _Descriptor(ctypes.Structure):
            _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]

        class _Block(ctypes.Structure):
            _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int32), ("reserved", ctypes.c_int32),
                        ("invoke", INVOKE), ("descriptor", ctypes.POINTER(_Descriptor))]

        libsystem = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        isa = ctypes.addressof(ctypes.c_void_p.in_dll(libsystem, "_NSConcreteGlobalBlock"))
        callback = INVOKE(invoke)
        descriptor = _Descriptor(0, ctypes.sizeof(_Block))
        block = _Block(isa, 1 << 28, 0, callback, ctypes.pointer(descriptor))  # BLOCK_IS_GLOBAL
        _access_keep.append((callback, descriptor, block))
        msg(None, ctypes.c_void_p, ctypes.c_void_p)(
            cls, sel(b"requestAccessForMediaType:completionHandler:"), media, ctypes.addressof(block))
        if not done.wait(timeout):
            print("Mikrofon-Freigabe: keine Antwort auf die Anfrage", flush=True)
        else:
            print(f"Mikrofon-Freigabe angefragt: {'erlaubt' if answer[0] else 'abgelehnt'}", flush=True)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    return mac_mic_permission()


def recordings_dir() -> Path:
    return config.recordings_dir()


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
        p = base / "myna-systemaudio"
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
                 capture_system: bool = True, echo_cancel: bool = True,
                 debug_dir: Path | None = None, mic_name: str | None = None) -> None:
        self.mic_id = mic_id
        self.mic_name = mic_name
        self.echo_cancel = echo_cancel
        self.echo_active = False
        self.debug_dir = debug_dir  # nur für Tests: einzelne Spuren zusätzlich speichern
        self.out_path = Path(out_path) if out_path else new_recording_path()
        self.capture_system = capture_system
        self.mic_level = 0.0
        self.mic_peak = 0.0      # höchster Mikrofonpegel bisher (erkennt ein stummes Mikrofon)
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
        self._first_block = threading.Event()  # das Mikrofon liefert wirklich Ton
        self._sys_ready = threading.Event()    # macOS: Hilfsprogramm für den Computer-Ton bereit
        self._gen = 0                          # Startversuch; ältere, hängende Versuche schreiben nichts
        self._mic_recs: dict[int, object] = {}  # offene soundcard-Recorder je Startversuch
        self._debug: dict = {}
        self._apm = None
        self._detector = EchoDetector()
        self._was_using = False

    @property
    def seconds(self) -> float:
        return self.frames / RATE

    # ------------------------------------------------------------------
    MIC_TRIES = 3
    FIRST_BLOCK_TIMEOUT = 4.0

    def start(self) -> None:
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        prepare_mac_audio()
        permission = mac_mic_permission()
        if permission == "offen":
            # macOS hat noch nicht gefragt: jetzt ausdrücklich fragen, sonst hält CoreAudio das
            # Mikrofon bei jeder Aufnahme zurück (mehrere Startversuche, langer Start).
            permission = mac_request_mic_access()
        print(f"{_dt.datetime.now():%Y-%m-%d %H:%M:%S} Aufnahme startet: Mikrofon „{self.mic_name}“, "
              f"Computer-Ton {'an' if self.capture_system else 'aus'}, Mikrofon-Freigabe: {permission}, "
              f"System: {platform.platform()}", flush=True)
        if permission == "verweigert":
            raise RuntimeError(MAC_MIC_DENIED)
        if self.capture_system:
            if sys.platform == "darwin":
                self._start_mac_system()
                # Das Hilfsprogramm legt ein Audio-Gerät an. Startet das Mikrofon genau in diesem
                # Moment, liefert macOS manchmal keinen Ton – deshalb erst auf das Hilfsprogramm warten.
                self._sys_ready.wait(5)
            else:
                t = threading.Thread(target=self._loopback_loop, name="computer-audio", daemon=True)
                t.start()
                self._threads.append(t)
        if self._start_mic(self.MIC_TRIES):
            return
        if self._proc is not None:
            # Mac: Blockiert das Hilfsprogramm für den Computer-Ton das Mikrofon, wenigstens
            # das Mikrofon aufnehmen, statt gar nicht aufzunehmen.
            print("Mikrofon liefert mit Computer-Ton keinen Ton – versuche es ohne Computer-Ton", flush=True)
            self._stop_mac_system()
            self.capture_system = False
            if self._start_mic(1):
                self.system_warning = ("Das Mikrofon lieferte zusammen mit dem Computer-Ton keinen Ton. "
                                       "Es wird nur das Mikrofon aufgenommen. Hilft meist: den Mac neu starten.")
                return
        self.stop()
        permission = mac_mic_permission()
        print(f"Mikrofon liefert keinen Ton (Mikrofon-Freigabe: {permission})", flush=True)
        if permission == "verweigert":
            raise RuntimeError(MAC_MIC_DENIED)
        if permission == "offen":
            raise RuntimeError("macOS fragt nach der Freigabe für das Mikrofon. Bitte „Erlauben“ "
                               "wählen und die Aufnahme danach erneut starten.")
        if sys.platform == "darwin":
            raise RuntimeError(MAC_MIC_SILENT)
        raise RuntimeError("Das Mikrofon liefert keinen Ton. Bitte ein anderes Mikrofon wählen "
                           "oder Myna neu starten.")

    def _start_mic(self, tries: int) -> bool:
        """Startet das Mikrofon; True, sobald es wirklich Ton liefert."""
        for attempt in range(1, tries + 1):
            self._gen += 1
            gen = self._gen
            self._started.clear()
            self._first_block.clear()
            t = threading.Thread(target=self._mic_loop, args=(self._gen,), name="mikrofon", daemon=True)
            t.start()
            self._started.wait(5)  # kurz warten, ob das Mikrofon startet
            if self.error:
                self._threads.append(t)
                self.stop()
                raise RuntimeError(self.error)
            if self._first_block.wait(self.FIRST_BLOCK_TIMEOUT):
                self._threads.append(t)
                print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon liefert Ton (Versuch {attempt})", flush=True)
                return True
            # hängender Versuch: aufwecken, damit er das Mikrofon wieder freigibt (er schreibt nichts mehr)
            print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon liefert keinen Ton (Versuch {attempt}) – starte neu",
                  flush=True)
            self._gen += 1
            self._wake(self._mic_recs.pop(gen, None))
        return False

    def stop(self) -> Path:
        self._stop.set()
        for g, r in list(self._mic_recs.items()):
            if g != self._gen or not self._first_block.is_set():  # die laufende Aufnahme nicht
                self._wake(r)
        self._stop_mac_system()
        for t in self._threads:
            t.join(timeout=5)
        return self.out_path

    @staticmethod
    def _wake(rec) -> None:
        """Weckt einen in soundcards record() wartenden Recorder (macOS) mit Stille auf.

        Ohne Audio-Callbacks wartet record() sonst ewig, das Gerät bliebe geöffnet und
        jeder neue Versuch öffnete es ein weiteres Mal.
        """
        if rec is None or not hasattr(rec, "_queue") or not hasattr(rec, "_record_event"):
            return
        try:
            au = getattr(rec, "_au", None)
            channels = int(getattr(au, "channels", 1) or 1)
            rec._queue.append(np.zeros((RATE * 4, channels), dtype=np.float32))
            rec._record_event.set()
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _stop_mac_system(self) -> None:
        if self._proc and self._proc.poll() is None:
            # Erst stdin schließen: das Hilfsprogramm baut Tap und Aggregat-Gerät ab und endet.
            # Nur wenn es nicht reagiert, nachhelfen.
            try:
                self._proc.stdin.close()
                self._proc.wait(2)
            except Exception:  # noqa: BLE001
                try:
                    self._proc.terminate()
                    self._proc.wait(2)
                except Exception:  # noqa: BLE001
                    self._proc.kill()

    # ------------------------------------------------------------------ Mikrofon (Taktgeber)
    def _mic_loop(self, gen: int = 1) -> None:
        _com_init()
        wav = None
        if not self._gen:
            self._gen = gen
        try:
            import soundcard as sc

            mic = open_microphone(sc, self.mic_id, self.mic_name)
            apm = None
            pending = np.zeros(0, dtype=np.float32)
            # macOS: „blocksize“ ist dort der interne Puffer der Audio-Unit (höchstens 512 Frames)
            # und nicht die Größe der gelesenen Blöcke – deshalb dort den Standard verwenden.
            blocksize = None if sys.platform == "darwin" else BLOCK
            with mic.recorder(samplerate=RATE, channels=1, blocksize=blocksize) as rec:
                self._mic_recs[gen] = rec
                if gen != self._gen:  # schon aufgegeben, bevor das Gerät offen war
                    return
                self._started.set()
                while not self._stop.is_set():
                    m = _to_mono(rec.record(numframes=BLOCK))
                    if gen != self._gen:
                        return  # ein neuerer Startversuch hat übernommen
                    if wav is None:
                        # Datei erst öffnen, wenn wirklich Ton kommt: ein hängender
                        # Versuch kann so die Datei eines späteren nicht beschädigen.
                        wav = wave.open(str(self.out_path), "wb")
                        wav.setnchannels(1)
                        wav.setsampwidth(2)
                        wav.setframerate(RATE)
                        apm = self._make_echo_canceller() if (self.echo_cancel and self.capture_system) else None
                        self._apm = apm
                        self._detector = EchoDetector()
                        self._was_using = False
                        self._open_debug()
                        self._first_block.set()
                    self._sys.enabled = True  # ab dem ersten Mikrofon-Block synchron mitschreiben
                    self.mic_level = _level(m)
                    self.mic_peak = max(self.mic_peak, self.mic_level)
                    pending = np.concatenate([pending, m])
                    while pending.size >= MIC_DELAY + BLOCK:
                        block, pending = pending[:BLOCK], pending[BLOCK:]
                        self._process(block, wav, apm)
                # Rest nach dem Stopp noch verarbeiten (auf volle 10 ms auffüllen)
                if pending.size:
                    pad = (-pending.size) % FRAME
                    self._process(np.concatenate([pending, np.zeros(pad, np.float32)]), wav, apm)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            detail = str(e).strip() or "kein Audiosystem oder Mikrofon gefunden"
            if gen == self._gen:
                self.error = f"Das Mikrofon konnte nicht gestartet werden ({detail})."
            self._started.set()
        finally:
            self._mic_recs.pop(gen, None)
            if wav:
                wav.close()
            if gen == self._gen:  # ein spät aufwachender, alter Versuch schließt fremde Dateien nicht
                for w in self._debug.values():
                    w.close()

    def _process(self, m: np.ndarray, wav, apm) -> None:
        """Mischt einen Mikrofon-Block mit dem zeitgleichen Computer-Audio (mit Echo-Unterdrückung)."""
        s = self._sys.pull(m.size)
        self.sys_level = _level(s) if self.system_active else 0.0
        raw = m
        if apm is not None and self._apm is not None and self.system_active:
            try:
                # Die Echo-Unterdrückung läuft immer mit (damit sie eingeschwungen ist), ihr
                # Ergebnis wird aber nur verwendet, wenn tatsächlich ein Echo erkannt wurde.
                cleaned = _cancel_echo(apm, m, s)
                use = self._detector.feed(raw, s)
                if use != self._was_using:   # weich überblenden (100 ms), kein Knacken
                    fade = np.linspace(0.0, 1.0, m.size, dtype=np.float32)
                    if not use:
                        fade = 1.0 - fade
                    m = cleaned * fade + raw * (1.0 - fade)
                else:
                    m = cleaned if use else raw
                self._was_using = use
                self.echo_active = use
            except Exception:  # noqa: BLE001 – lieber ohne Echo-Unterdrückung weiter aufnehmen
                traceback.print_exc()
                self._apm = None
                self.echo_active = False
        mix = np.clip(m + s, -1.0, 1.0)
        wav.writeframes(_pcm16(mix))
        self.frames += m.size
        if self._debug:
            self._debug["mic_roh"].writeframes(_pcm16(raw))
            self._debug["mic_bereinigt"].writeframes(_pcm16(m))
            self._debug["computer"].writeframes(_pcm16(s))

    def _make_echo_canceller(self):
        try:
            from livekit import rtc

            return rtc.AudioProcessingModule(echo_cancellation=True, high_pass_filter=True)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.system_warning = (f"Echo-Unterdrückung nicht verfügbar ({e}). "
                                   "Bitte Kopfhörer verwenden.")
            return None

    def _open_debug(self) -> None:
        self._debug = {}
        if not self.debug_dir:
            return
        Path(self.debug_dir).mkdir(parents=True, exist_ok=True)
        for name in ("mic_roh", "mic_bereinigt", "computer"):
            w = wave.open(str(Path(self.debug_dir) / f"{name}.wav"), "wb")
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            self._debug[name] = w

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
            self._sys_ready.set()
            return
        try:
            self._proc = subprocess.Popen([str(helper)], stdin=subprocess.PIPE,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            self.system_warning = f"Computer-Audio kann nicht aufgenommen werden ({e})."
            self._sys_ready.set()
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
            print("systemaudio:", line, flush=True)  # landet in protokoll.log (Fehlersuche)
            if line.startswith(("READY", "ERROR")):
                self._sys_ready.set()
            if line.startswith("ERROR"):
                self.system_warning = (
                    "Computer-Audio ist nicht freigegeben. Bitte unter Systemeinstellungen → "
                    "Datenschutz & Sicherheit → Bildschirm- & Systemaudioaufnahme „Myna“ "
                    "erlauben und das Programm neu starten. Es wird nur das Mikrofon aufgenommen."
                    f"\n({line[6:].strip()})")
        self._sys_ready.set()  # Hilfsprogramm beendet: nicht länger warten


class EchoDetector:
    """Erkennt, ob der Computer-Ton über Lautsprecher im Mikrofon landet (Echo).

    Vergleicht laufend die letzten 2 Sekunden von Mikrofon und Computer-Ton per
    Kreuzkorrelation (Verzögerung 0–500 ms). Taucht der Computer-Ton deutlich im Mikrofon
    auf, gilt das Echo als erkannt. Nach 15 Sekunden mit Computer-Ton, aber ohne Echo,
    wird wieder auf das unveränderte Mikrofon umgeschaltet (z. B. Kopfhörer aufgesetzt).
    """

    WINDOW = 2 * RATE
    HOP = RATE // 2           # alle 0,5 s prüfen
    MAX_LAG = RATE // 2       # bis 500 ms Verzögerung (auch Bluetooth-Lautsprecher)
    ON, OFF = 0.2, 0.1        # Korrelationsschwellen mit Hysterese
    RELEASE = 15 * RATE       # so lange ohne Echo, bevor wieder abgeschaltet wird
    MIN_REF_RMS = 10 ** (-45 / 20)

    def __init__(self) -> None:
        self.mic = np.zeros(0, dtype=np.float32)
        self.ref = np.zeros(0, dtype=np.float32)
        self.active = False
        self.last_corr = 0.0
        self._since_hop = 0
        self._quiet_echo = 0

    def feed(self, mic: np.ndarray, ref: np.ndarray) -> bool:
        keep = self.WINDOW + self.MAX_LAG
        self.mic = np.concatenate([self.mic, mic])[-self.WINDOW:]
        self.ref = np.concatenate([self.ref, ref])[-keep:]
        self._since_hop += mic.size
        if self._since_hop >= self.HOP and self.mic.size >= self.WINDOW and self.ref.size >= keep:
            self._since_hop = 0
            self._check()
        return self.active

    def _check(self) -> None:
        if np.sqrt(np.mean(self.ref ** 2)) < self.MIN_REF_RMS:
            return  # kein Computer-Ton -> keine Aussage möglich
        c = self.correlation(self.mic, self.ref, self.MAX_LAG)
        self.last_corr = c
        if c >= self.ON:
            self.active = True
            self._quiet_echo = 0
        elif c < self.OFF:
            self._quiet_echo += self.HOP
            if self._quiet_echo >= self.RELEASE:
                self.active = False

    @staticmethod
    def correlation(mic: np.ndarray, ref: np.ndarray, max_lag: int) -> float:
        """Max. normierte Kreuzkorrelation; ref ist max_lag Samples länger (ältere Werte vorn)."""
        n = mic.size
        mic = mic - mic.mean()
        ref = ref - ref.mean()
        size = 1 << int(np.ceil(np.log2(n + ref.size)))
        xc = np.fft.irfft(np.fft.rfft(ref, size) * np.conj(np.fft.rfft(mic, size)), size)
        # Verschiebung k: mic[t] ~ ref[t + k]; k = max_lag entspricht 0 ms Verzögerung
        lags = xc[: max_lag + 1]
        # Energie des jeweils passenden ref-Ausschnitts
        csum = np.concatenate([[0.0], np.cumsum(ref.astype(np.float64) ** 2)])
        ks = np.arange(max_lag + 1)
        ref_energy = csum[ks + n] - csum[ks]
        denom = np.sqrt(ref_energy * float(np.sum(mic.astype(np.float64) ** 2))) + 1e-12
        return float(np.max(np.abs(lags) / denom))


def _pcm16(x: np.ndarray) -> bytes:
    return (np.clip(x, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def _cancel_echo(apm, mic: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Entfernt den Lautsprecherton (ref) aus dem Mikrofonsignal – in 10-ms-Schritten."""
    from livekit import rtc

    mi = (np.clip(mic, -1.0, 1.0) * 32767).astype(np.int16)
    ri = (np.clip(ref, -1.0, 1.0) * 32767).astype(np.int16)
    out = np.empty_like(mi)
    for i in range(0, mi.size - FRAME + 1, FRAME):
        apm.process_reverse_stream(rtc.AudioFrame(bytearray(ri[i:i + FRAME].tobytes()), RATE, 1, FRAME))
        frame = rtc.AudioFrame(bytearray(mi[i:i + FRAME].tobytes()), RATE, 1, FRAME)
        apm.process_stream(frame)
        out[i:i + FRAME] = np.frombuffer(frame.data, dtype=np.int16)
    rest = mi.size % FRAME
    if rest:
        out[-rest:] = mi[-rest:]
    return out.astype(np.float32) / 32768.0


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

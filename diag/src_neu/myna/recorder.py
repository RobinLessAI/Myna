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
from typing import Callable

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
_access_asked_at: float | None = None


def _send_access_request(on_answer: Callable[[bool], None]) -> None:
    """[AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL)]

    Kehrt sofort zurück; macOS ruft on_answer später aus einem eigenen Thread auf. Der Block wird
    von Hand als globaler Block gebaut (keine zusätzlichen Pakete).
    """
    import ctypes

    msg, sel, cls, media = _avfoundation()
    INVOKE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_bool)

    class _Descriptor(ctypes.Structure):
        _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]

    class _Block(ctypes.Structure):
        _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int32), ("reserved", ctypes.c_int32),
                    ("invoke", INVOKE), ("descriptor", ctypes.POINTER(_Descriptor))]

    libsystem = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    isa = ctypes.addressof(ctypes.c_void_p.in_dll(libsystem, "_NSConcreteGlobalBlock"))
    callback = INVOKE(lambda _block, granted: on_answer(bool(granted)))
    descriptor = _Descriptor(0, ctypes.sizeof(_Block))
    block = _Block(isa, 1 << 28, 0, callback, ctypes.pointer(descriptor))  # BLOCK_IS_GLOBAL
    _access_keep.append((callback, descriptor, block))
    msg(None, ctypes.c_void_p, ctypes.c_void_p)(
        cls, sel(b"requestAccessForMediaType:completionHandler:"), media, ctypes.addressof(block))


def mac_request_mic_access() -> None:
    """macOS: fragt die Mikrofon-Freigabe an (Dialog „Myna möchte auf das Mikrofon zugreifen“).

    Wartet bewusst NICHT auf die Antwort: Zeigt macOS keinen Dialog, bliebe die Aufnahme sonst
    hängen. Das Ergebnis liefert mac_mic_permission(). Gefragt wird einmal je Programmstart.
    """
    global _access_asked_at
    if sys.platform != "darwin" or _access_asked_at is not None or mac_mic_permission() != "offen":
        return
    asked = _access_asked_at = time.monotonic()

    def answered(granted: bool) -> None:
        print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon-Freigabe {'erlaubt' if granted else 'abgelehnt'} "
              f"(Antwort nach {time.monotonic() - asked:.1f} s)", flush=True)

    print(f"{_dt.datetime.now():%Y-%m-%d %H:%M:%S} Mikrofon-Freigabe ist offen – frage macOS", flush=True)
    try:
        _send_access_request(answered)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def mac_mic_request_age() -> float:
    """Sekunden seit der Anfrage der Mikrofon-Freigabe (0 = noch nicht gefragt)."""
    return time.monotonic() - _access_asked_at if _access_asked_at is not None else 0.0


def mac_reset_mic_access() -> bool:
    """macOS: vergisst die gespeicherte Mikrofon-Freigabe von Myna und fragt neu.

    Hilft, wenn macOS noch eine Freigabe für eine ältere Programmversion gespeichert hat: Die gilt
    dann nicht mehr, und trotzdem erscheint kein Dialog. Nur auf ausdrücklichen Klick.
    """
    global _access_asked_at
    if sys.platform != "darwin":
        return False
    try:
        r = subprocess.run(["/usr/bin/tccutil", "reset", "Microphone", config.BUNDLE_ID],
                           capture_output=True, text=True, timeout=10)
        print(f"Mikrofon-Freigabe zurückgesetzt: {(r.stdout or r.stderr).strip()}", flush=True)
        ok = r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        traceback.print_exc()
        return False
    if ok:
        _access_asked_at = None
        mac_request_mic_access()
    return ok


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


SYS_NO_DATA = ("Der Computer-Ton kommt noch nicht an. Fragt macOS nach „Systemaudio aufnehmen“, bitte erlauben. "
               "Das Mikrofon wird aufgenommen.")


class StartCancelled(Exception):
    """Der Start der Aufnahme wurde vom Benutzer abgebrochen (kein Fehler)."""


class _WriteError(Exception):
    """Die Aufnahmedatei lässt sich nicht (weiter) schreiben, z. B. Festplatte voll."""


def _clock(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class Recorder:
    # Wartezeit je Startversuch, bis das Mikrofon Daten liefert. Normal sind Bruchteile einer
    # Sekunde; Bluetooth-Geräte brauchen länger, deshalb wächst die Geduld mit jedem Versuch.
    TIMEOUTS = (3.0, 5.0, 8.0)
    PERMISSION_WAIT = 30.0   # Mac: so lange weiter versuchen, solange der Freigabe-Dialog offen ist
    STALL_AFTER = 2.0        # so lange keine Daten während der Aufnahme = Mikrofon ausgefallen
    SYS_STALL_AFTER = 4.0    # Mac: so lange keine Daten vom Hilfsprogramm = Computer-Ton ausgefallen
    SYS_RESTARTS = 3         # so oft wird der Computer-Ton während einer Aufnahme neu gestartet
    MAX_GAP = 5.0            # längere Sprünge der Uhr (Ruhezustand) nicht mit Stille auffüllen

    def __init__(self, mic_id: str | None, out_path: Path | None = None,
                 capture_system: bool = True, echo_cancel: bool = True,
                 debug_dir: Path | None = None, mic_name: str | None = None) -> None:
        self.mic_id = mic_id
        self.mic_name = mic_name
        self.active_mic = mic_name  # Name des Mikrofons, das gerade wirklich aufnimmt
        self.echo_cancel = echo_cancel
        self.echo_active = False
        self.debug_dir = debug_dir  # nur für Tests: einzelne Spuren zusätzlich speichern
        self.out_path = Path(out_path) if out_path else new_recording_path()
        self.capture_system = capture_system
        self.mic_level = 0.0
        self.mic_peak = 0.0      # höchster Mikrofonpegel bisher (erkennt ein stummes Mikrofon)
        self.mic_sound = False   # kam schon irgendein Ton? (nur Nullen = stumm oder nicht freigegeben)
        self.mic_lost = False    # Mikrofon mitten in der Aufnahme ausgefallen
        self.mic_warning: str | None = None    # Hinweis zu einem Ausfall des Mikrofons
        self.sys_level = 0.0
        self.frames = 0
        self.error: str | None = None          # schwerer Fehler (Aufnahme unmöglich)
        self.system_warning: str | None = None  # Computer-Audio nicht verfügbar
        self.system_active = False
        self._stop = threading.Event()
        self._cancelled = threading.Event()
        self._sys = _SysBuffer()
        self._threads: list[threading.Thread] = []
        self._mic_thread: threading.Thread | None = None
        self._proc: subprocess.Popen | None = None  # Mac: Hilfsprogramm für den Computer-Ton
        self._sys_started = 0.0                # Mac: Start des Hilfsprogramms
        self._sys_last = 0.0                   # Mac: letzte Daten des Hilfsprogramms
        self._sys_restarts = 0
        self._sys_kind = ""                    # Mac: „tap“ oder „screencapturekit“, sobald es bereit ist
        self._first_block = threading.Event()  # das Mikrofon liefert Daten
        self._lock = threading.RLock()         # schützt alles, was mit der Aufnahmedatei zu tun hat
        self._gen = 0                          # Startversuch; ältere, hängende Versuche schreiben nichts
        self._mic_recs: dict[int, object] = {}  # offene soundcard-Recorder je Startversuch
        self._wav = None
        self._pending = np.zeros(0, dtype=np.float32)  # Mikrofonton, der noch auf den Computer-Ton wartet
        self._last_block = 0.0                 # Zeitpunkt des letzten Mikrofon-Blocks
        self._mic_failed = False               # Mikrofon meldet einen Fehler (z. B. abgezogen)
        self._awaiting = False                 # Mac: Freigabe-Dialog ist noch unbeantwortet
        self._t0 = time.monotonic()
        self._debug: dict = {}
        self._apm = None
        self._detector = EchoDetector()
        self._was_using = False

    @property
    def seconds(self) -> float:
        return self.frames / RATE

    # ------------------------------------------------------------------ Start
    def start(self) -> None:
        """Startet die Aufnahme und kehrt zurück, sobald das Mikrofon Daten liefert."""
        try:
            self._start()
        except BaseException:
            self.stop()
            self.out_path.unlink(missing_ok=True)  # es gibt noch nichts Brauchbares
            raise
        t = threading.Thread(target=self._watch, name="mikrofon-wache", daemon=True)
        t.start()
        self._threads.append(t)

    def cancel(self) -> None:
        """Bricht einen laufenden Start ab: start() räumt auf und meldet StartCancelled."""
        self._cancelled.set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def _start(self) -> None:
        self._t0 = time.monotonic()
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        prepare_mac_audio()
        permission = mac_mic_permission()
        print(f"{_dt.datetime.now():%Y-%m-%d %H:%M:%S} Aufnahme startet: Mikrofon „{self.mic_name}“, "
              f"Computer-Ton {'an' if self.capture_system else 'aus'}, Mikrofon-Freigabe: {permission}, "
              f"System: {platform.platform()}", flush=True)
        if permission == "verweigert":
            raise RuntimeError(MAC_MIC_DENIED)
        if permission == "offen":
            self._awaiting = True
            mac_request_mic_access()  # falls noch nicht geschehen; wartet nicht auf die Antwort
        mac = sys.platform == "darwin"
        if self.capture_system and not mac:
            t = threading.Thread(target=self._loopback_loop, name="computer-audio", daemon=True)
            t.start()
            self._threads.append(t)
        give_up = time.monotonic() + self.PERMISSION_WAIT
        while True:
            awaiting = self._awaiting
            if self._start_mic():
                # Mac: Der Computer-Ton kommt erst dazu, wenn das Mikrofon läuft, und niemand wartet auf
                # ihn. So kann er den Start der Aufnahme nicht aufhalten.
                if self.capture_system and mac:
                    self._start_mac_system()
                return
            permission = mac_mic_permission()
            if awaiting and permission == "erlaubt":
                self._awaiting = False
                continue    # gerade erst freigegeben: mit frischen Versuchen weiter
            # Freigabe-Dialog noch unbeantwortet: weiter versuchen statt aufgeben
            if permission != "offen" or time.monotonic() >= give_up:
                break
        permission = mac_mic_permission()
        print(f"Mikrofon liefert keine Daten (Mikrofon-Freigabe: {permission})", flush=True)
        if permission == "verweigert":
            raise RuntimeError(MAC_MIC_DENIED)
        if permission == "offen":
            raise RuntimeError("macOS hat das Mikrofon noch nicht für Myna freigegeben. Bitte im Fenster von "
                               "macOS „Erlauben“ wählen und die Aufnahme danach erneut starten. Erscheint kein "
                               "Fenster, auf der Seite „Aufnehmen“ auf „Freigabe zurücksetzen“ klicken.")
        if sys.platform == "darwin":
            raise RuntimeError(MAC_MIC_SILENT)
        raise RuntimeError("Das Mikrofon liefert keinen Ton. Bitte ein anderes Mikrofon wählen "
                           "oder Myna neu starten.")

    def _wait(self, event: threading.Event, timeout: float) -> bool:
        """Wartet auf event; endet vorzeitig bei einem Fehler, einem Abbruch oder einer Antwort auf
        den Freigabe-Dialog (dann muss das Mikrofon neu geöffnet werden)."""
        end = time.monotonic() + timeout
        next_check = 0.0
        while not event.wait(0.02):
            now = time.monotonic()
            if self._cancelled.is_set():
                raise StartCancelled()
            if self.error or now >= end:
                break
            if self._awaiting and now >= next_check:
                if mac_mic_permission() != "offen":
                    break
                next_check = now + 0.25
        return event.is_set()

    def _open_mic_thread(self) -> None:
        """Startet einen neuen Versuch; ein älterer gibt das Mikrofon frei und schreibt nichts mehr."""
        with self._lock:
            old = self._mic_recs.pop(self._gen, None)
            self._gen += 1
            self._first_block.clear()
            self._mic_failed = False
            gen = self._gen
        self._wake(old)
        self._mic_thread = threading.Thread(target=self._mic_loop, args=(gen,), name="mikrofon", daemon=True)
        self._mic_thread.start()

    def _start_mic(self) -> bool:
        """Startet das Mikrofon; True, sobald es Daten liefert."""
        for attempt, timeout in enumerate(self.TIMEOUTS, 1):
            self._open_mic_thread()
            ok = self._wait(self._first_block, timeout)
            if self.error:
                raise RuntimeError(self.error)
            if ok:
                print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon „{self.active_mic}“ läuft (Versuch {attempt}, "
                      f"{time.monotonic() - self._t0:.1f} s nach dem Klick)", flush=True)
                return True
            if self._awaiting and mac_mic_permission() != "offen":
                return False    # Dialog beantwortet: _start() entscheidet, wie es weitergeht
            print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon liefert keine Daten (Versuch {attempt}, "
                  f"{timeout:.0f} s gewartet)", flush=True)
        return False

    # ------------------------------------------------------------------ Ende
    def stop(self) -> Path:
        self._stop.set()
        healthy = self._first_block.is_set() and not self.mic_lost and \
            time.monotonic() - self._last_block < 1.0
        for g, r in list(self._mic_recs.items()):
            if g != self._gen or not healthy:   # die laufende Aufnahme endet von selbst
                self._wake(r)
        self._stop_mac_system()
        if self._mic_thread is not None:
            self._mic_thread.join(timeout=5 if healthy else 1)
        for t in self._threads:
            t.join(timeout=5)
        self._stop_mac_system()     # falls die Wache es gerade noch neu gestartet hat
        with self._lock:
            self._gen += 1      # ein noch hängender Versuch schreibt ab jetzt nichts mehr
            self._finish_file()
        return self.out_path

    def _finish_file(self) -> None:
        """Rest verarbeiten (auf volle 10 ms aufgefüllt) und alle Dateien schließen."""
        if self._wav is None:
            return
        try:
            if self._pending.size:
                pad = (-self._pending.size) % FRAME
                rest, self._pending = self._pending, np.zeros(0, dtype=np.float32)
                self._process(np.concatenate([rest, np.zeros(pad, np.float32)]))
        except _WriteError:
            traceback.print_exc()
        for w in (self._wav, *self._debug.values()):
            try:
                w.close()
            except OSError:
                traceback.print_exc()
        self._wav, self._debug = None, {}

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
        proc, self._proc = self._proc, None
        if proc is None:
            return
        self.system_active = False
        if proc.poll() is not None:
            return
        # Erst stdin schließen: das Hilfsprogramm baut Tap und Aggregat-Gerät ab und endet.
        # Nur wenn es nicht reagiert, nachhelfen.
        try:
            proc.stdin.close()
            proc.wait(2)
        except Exception:  # noqa: BLE001
            try:
                proc.terminate()
                proc.wait(2)
            except Exception:  # noqa: BLE001
                proc.kill()

    # ------------------------------------------------------------------ Mikrofon (Taktgeber)
    def _mic_loop(self, gen: int) -> None:
        _com_init()
        try:
            import soundcard as sc

            mic = open_microphone(sc, self.mic_id, self.mic_name)
            # macOS: „blocksize“ ist dort der interne Puffer der Audio-Unit (höchstens 512 Frames)
            # und nicht die Größe der gelesenen Blöcke – deshalb dort den Standard verwenden.
            blocksize = None if sys.platform == "darwin" else BLOCK
            with mic.recorder(samplerate=RATE, channels=1, blocksize=blocksize) as rec:
                self._mic_recs[gen] = rec
                while gen == self._gen and not self._stop.is_set():
                    m = _to_mono(rec.record(numframes=BLOCK))
                    with self._lock:
                        if gen != self._gen:
                            return  # ein neuerer Startversuch hat übernommen
                        self._on_mic_block(m, mic.name)
        except _WriteError as e:
            self._write_failed(e)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            with self._lock:
                if gen != self._gen:
                    return
                if self._wav is not None:    # mitten in der Aufnahme: die Wache verbindet neu
                    self._mic_failed = True
                    return
            detail = str(e).strip() or "kein Audiosystem oder Mikrofon gefunden"
            self.error = f"Das Mikrofon konnte nicht gestartet werden ({detail})."
        finally:
            self._mic_recs.pop(gen, None)

    def _on_mic_block(self, m: np.ndarray, name: str) -> None:
        if self._wav is None:
            # Datei erst öffnen, wenn wirklich Daten kommen
            self._open_file()
        if not self._first_block.is_set():
            self.active_mic = name
            self._first_block.set()
        self._sys.enabled = True  # ab dem ersten Mikrofon-Block synchron mitschreiben
        self._last_block = time.monotonic()
        self.mic_level = _level(m)
        self.mic_peak = max(self.mic_peak, self.mic_level)
        if not self.mic_sound and np.any(m):
            self.mic_sound = True
            print(f"{_dt.datetime.now():%H:%M:%S} Erster Ton vom Mikrofon nach {self.seconds:.1f} s Aufnahme",
                  flush=True)
        self._feed(m)

    def _feed(self, m: np.ndarray) -> None:
        self._pending = np.concatenate([self._pending, m])
        while self._pending.size >= MIC_DELAY + BLOCK:
            block, self._pending = self._pending[:BLOCK], self._pending[BLOCK:]
            self._process(block)

    def _open_file(self) -> None:
        try:
            wav = wave.open(str(self.out_path), "wb")
        except OSError as e:
            raise _WriteError(str(e)) from e
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        self._wav = wav
        self._apm = self._make_echo_canceller() if (self.echo_cancel and self.capture_system) else None
        self._detector = EchoDetector()
        self._was_using = False
        self._open_debug()

    def _write_failed(self, e: Exception) -> None:
        traceback.print_exc()
        self.error = (f"Die Aufnahme kann nicht weiter gespeichert werden ({e}). Ist die Festplatte voll? "
                      "Der bisherige Teil bleibt erhalten.")

    # ------------------------------------------------------------------ Ausfall während der Aufnahme
    def _watch(self) -> None:
        """Bemerkt, wenn das Mikrofon mitten in der Aufnahme ausfällt (z. B. Headset abgezogen)."""
        try:
            next_check = 0.0
            while not self._stop.wait(0.1) and not self.error:
                if self._awaiting and time.monotonic() >= next_check:
                    next_check = time.monotonic() + 0.5
                    if self.mic_sound:
                        self._awaiting = False
                    elif mac_mic_permission() == "erlaubt":
                        # Bis zur Freigabe kam nur Stille: neu öffnen, damit der Ton sicher ankommt
                        self._awaiting = False
                        self._open_mic_thread()
                        self._last_block = time.monotonic()
                with self._lock:
                    lost = self._mic_failed or time.monotonic() - self._last_block > self.STALL_AFTER
                if lost:
                    self._reconnect()
                elif self._proc is not None:
                    self._check_mac_system()
        except _WriteError as e:
            self._write_failed(e)

    def _reconnect(self) -> None:
        """Verbindet das Mikrofon neu. Bis dahin läuft die Aufnahme mit Stille statt Mikrofon weiter,
        damit der Computer-Ton (die anderen Teilnehmenden) und die Zeitstempel erhalten bleiben."""
        since, began, before = self._last_block, self.seconds, self.active_mic
        self.mic_level = 0.0
        self.mic_lost = True
        self.mic_warning = (f"Das Mikrofon liefert seit {_clock(began)} keinen Ton mehr. Ist es noch angeschlossen? "
                            "Myna versucht, es neu zu verbinden."
                            + (" Der Computer-Ton wird weiter aufgenommen." if self.capture_system else ""))
        print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon „{before}“ ausgefallen bei {_clock(began)} – verbinde neu",
              flush=True)
        filled, attempt, next_try, paused = 0, 0, 0.0, False
        while not self._stop.is_set() and not self.error:
            now = time.monotonic()
            if now >= next_try:
                if attempt == 1 and self._proc is not None:
                    # Mac: Das Mikrofon hat Vorrang. Vielleicht blockiert es der Computer-Ton.
                    paused = True
                    self._stop_mac_system()
                self._open_mic_thread()
                next_try = now + self.TIMEOUTS[min(attempt, len(self.TIMEOUTS) - 1)]
                attempt += 1
            with self._lock:
                if self._first_block.is_set():
                    break
                # der jeweils letzte Block kommt vom neu verbundenen Mikrofon selbst
                due = int((now - since) * RATE) - BLOCK - filled
                if due > self.MAX_GAP * RATE:   # Rechner war im Ruhezustand
                    since = now
                    filled = due = 0
                for _ in range(due // BLOCK):
                    self._feed(np.zeros(BLOCK, dtype=np.float32))
                    filled += BLOCK
            self._stop.wait(0.05)
        else:
            return
        self.mic_lost = False
        self.mic_warning = f"Das Mikrofon war von {_clock(began)} bis {_clock(self.seconds)} unterbrochen."
        if self.active_mic != before:
            self.mic_warning += f" Seitdem wird mit „{self.active_mic}“ aufgenommen."
        print(f"{_dt.datetime.now():%H:%M:%S} Mikrofon „{self.active_mic}“ läuft wieder (Versuch {attempt})", flush=True)
        if paused:
            self._restart_mac_system("machte dem Mikrofon Platz")

    def _check_mac_system(self) -> None:
        """Mac: Der Tap liefert ständig Daten, auch bei Stille. Bleiben sie aus, neu starten (z. B. nach
        dem Wechsel auf einen anderen Lautsprecher). Für ScreenCaptureKit ist das nicht zugesichert."""
        now = time.monotonic()
        if self.system_active:
            if self.system_warning == SYS_NO_DATA:
                self.system_warning = None
            if self._sys_kind == "tap" and now - self._sys_last > self.SYS_STALL_AFTER:
                self._stop_mac_system()
                self._restart_mac_system("lieferte keine Daten mehr")
        elif (not self.system_warning and self._sys_kind != "screencapturekit"
              and now - self._sys_started > 2 * self.SYS_STALL_AFTER):
            self.system_warning = SYS_NO_DATA    # nicht neu starten: vielleicht fragt macOS gerade

    def _restart_mac_system(self, why: str) -> None:
        self._sys_restarts += 1
        print(f"{_dt.datetime.now():%H:%M:%S} Computer-Ton {why} – Neustart {self._sys_restarts}", flush=True)
        if self._stop.is_set():
            return
        if self._sys_restarts > self.SYS_RESTARTS:
            self.capture_system = False
            self.system_warning = ("Der Computer-Ton ließ sich nicht dauerhaft aufnehmen. Es wird nur noch das "
                                   "Mikrofon aufgenommen. Hilft meist: den Mac neu starten.")
            return
        self._start_mac_system()

    # ------------------------------------------------------------------ Mischen
    def _process(self, m: np.ndarray) -> None:
        """Mischt einen Mikrofon-Block mit dem zeitgleichen Computer-Audio (mit Echo-Unterdrückung)."""
        s = self._sys.pull(m.size)
        self.sys_level = _level(s) if self.system_active else 0.0
        raw = m
        if self._apm is not None and self.system_active:
            try:
                # Die Echo-Unterdrückung läuft immer mit (damit sie eingeschwungen ist), ihr
                # Ergebnis wird aber nur verwendet, wenn tatsächlich ein Echo erkannt wurde.
                cleaned = _cancel_echo(self._apm, m, s)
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
        try:
            self._wav.writeframes(_pcm16(mix))
        except OSError as e:
            raise _WriteError(str(e)) from e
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
            return
        try:
            proc = subprocess.Popen([str(helper)], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            self.system_warning = f"Computer-Audio kann nicht aufgenommen werden ({e})."
            return
        self.system_active, self._sys_kind = False, ""
        self._sys_started = time.monotonic()
        self._proc = proc
        threading.Thread(target=self._mac_stdout, args=(proc,), daemon=True).start()
        threading.Thread(target=self._mac_stderr, args=(proc,), daemon=True).start()

    def _mac_stdout(self, proc) -> None:
        rest = b""
        first = True
        while not self._stop.is_set():
            chunk = proc.stdout.read1(BLOCK * 4) if hasattr(proc.stdout, "read1") else proc.stdout.read(BLOCK * 4)
            if not chunk or proc is not self._proc:
                break
            chunk = rest + chunk
            usable = len(chunk) - len(chunk) % 4
            rest = chunk[usable:]
            self._sys_last = time.monotonic()
            self.system_active = True
            if first:
                first = False
                print(f"{_dt.datetime.now():%H:%M:%S} Computer-Ton läuft ({self._sys_last - self._t0:.1f} s nach "
                      "dem Klick)", flush=True)
            self._sys.push(np.frombuffer(chunk[:usable], dtype="<f4").astype(np.float32))
        if proc is not self._proc:
            return      # absichtlich beendet oder schon ersetzt
        lost = self.system_active and not self._stop.is_set()
        self.system_active = False
        if lost and not self.system_warning:
            self.system_warning = ("Der Computer-Ton wird nicht mehr aufgenommen. Bitte die Aufnahme beenden und "
                                   "neu starten, wenn er gebraucht wird. Das Mikrofon läuft weiter.")

    def _mac_stderr(self, proc) -> None:
        for raw in proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            print("systemaudio:", line, flush=True)  # landet in protokoll.log (Fehlersuche)
            if proc is not self._proc:
                continue
            if line.startswith("READY"):
                self._sys_kind = line[5:].strip()
            if line.startswith("ERROR"):
                self.system_warning = (
                    "Computer-Audio ist nicht freigegeben. Bitte unter Systemeinstellungen → "
                    "Datenschutz & Sicherheit → Bildschirm- & Systemaudioaufnahme „Myna“ "
                    "erlauben und das Programm neu starten. Es wird nur das Mikrofon aufgenommen."
                    f"\n({line[6:].strip()})")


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
    out = wav_path.with_suffix(".m4a")
    try:
        import av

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

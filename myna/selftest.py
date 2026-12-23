"""Selbsttest des fertig gebauten Programms (ohne Modelle, ohne Internet).

Aufruf:  Myna --selbsttest   → schreibt das Ergebnis nach selbsttest.txt
Prüft, ob alle eingebauten Bibliotheken (Audio-Dekodierung, Sprach-Erkennung,
Sprachmodell-Laufzeit, Export) im gebauten Paket vorhanden sind und funktionieren.
"""
from __future__ import annotations

import math
import struct
import tempfile
import traceback
import wave
from pathlib import Path


def _make_wav(path: Path, seconds: float = 2.0, rate: int = 16000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                          for i in range(int(seconds * rate)))
        w.writeframes(frames)


def run(out_file: str = "selbsttest.txt") -> bool:
    lines: list[str] = []
    ok = True

    def check(name, fn):
        nonlocal ok
        try:
            res = fn()
            lines.append(f"[OK]     {name}" + (f": {res}" if res else ""))
        except Exception:  # noqa: BLE001
            ok = False
            lines.append(f"[FEHLER] {name}\n{traceback.format_exc()}")

    tmp = Path(tempfile.mkdtemp())
    wav = tmp / "ton.wav"
    _make_wav(wav)

    def audio():
        from faster_whisper.audio import decode_audio
        a = decode_audio(str(wav))
        assert 30000 < len(a) < 34000, len(a)
        return f"{len(a)} Samples"

    def vad():
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        get_speech_timestamps(decode_audio(str(wav)), VadOptions())
        return "Silero-VAD geladen"

    def ct2():
        import ctranslate2
        return f"ctranslate2 {ctranslate2.__version__}"

    def llama():
        import llama_cpp
        info = llama_cpp.llama_print_system_info().decode(errors="replace")
        return f"llama-cpp-python {llama_cpp.__version__} | {info.strip()[:160]}"

    def tmpl():
        from . import templates
        return f"{len(templates.load_all())} Vorlagen"

    def export():
        from . import exporter
        md = "## Test\n| a | b |\n|---|---|\n| 1 | 2 |\n- Punkt"
        for ext in (".docx", ".pdf", ".md", ".txt"):
            p = exporter.export(md, tmp / f"t{ext}", "Titel")
            assert p.stat().st_size > 0
        return "docx, pdf, md, txt"

    def catalog():
        from . import models
        return ", ".join(p.key for p in models.list_profiles())

    def audio_rec():
        import sys

        try:
            import soundcard  # noqa: F401  (Geräte gibt es auf Build-Servern meist nicht)
        except AssertionError:
            if sys.platform.startswith("linux"):
                return "übersprungen (kein Audio-Server auf dem Build-Server)"
            raise

        from . import recorder
        if sys.platform == "darwin":
            helper = recorder.systemaudio_helper()
            assert helper is not None, "Hilfsprogramm myna-systemaudio fehlt im Paket"
            return f"soundcard, Mac-Hilfsprogramm: {helper.name}"
        return "soundcard"

    def mic_permission():
        """Mac: Die Freigabe lässt sich abfragen, und die Anfrage hält das Programm nicht auf."""
        import sys
        import time

        from . import recorder
        if sys.platform != "darwin":
            return "nur auf dem Mac nötig"
        state = recorder.mac_mic_permission()
        assert state != "unbekannt", "AVFoundation antwortet nicht"
        t0 = time.monotonic()
        recorder.mac_request_mic_access()
        took = time.monotonic() - t0
        assert took < 3, f"Anfrage blockiert {took:.1f} s"
        return f"{state}, Anfrage nach {took:.2f} s zurück"

    def m4a():
        from . import recorder
        p = tmp / "aufnahme.wav"
        _make_wav(p)
        out = recorder.compress(p)
        assert out.suffix == ".m4a", out
        return f"{out.stat().st_size} Bytes"

    def listen():
        """Lesen wie beim Anhören im Archiv, samt Sprung – ohne Lautsprecher (gibt es auf Build-Servern nicht)."""
        from . import player
        src = next(p for p in (tmp / "aufnahme.m4a", wav) if p.exists())
        sec = [sum(len(b) for b in player.decode(src, start)) / player.RATE for start in (0.0, 0.5)]
        assert sec[0] > 0.9 and abs(sec[0] - sec[1] - 0.5) < 0.05, sec
        return f"{src.suffix[1:]}: {sec[0]:.2f} s, ab 0,5 s noch {sec[1]:.2f} s"

    def speakers():
        import os

        import numpy as np

        from . import diarization
        from .transcriber import Segment
        rng = np.random.default_rng(0)
        audio = (rng.standard_normal(16000 * 6) * 0.1).astype(np.float32)
        feats = diarization.fbank(audio[:16000])
        assert feats.shape == (100, 80) and np.isfinite(feats).all(), feats.shape
        model = os.environ.get("MYNA_SELFTEST_SPEAKER_MODEL")
        if not model:
            return "Merkmale berechnet (ohne Modell)"
        segs = [Segment(0.0, 3.0, "a"), Segment(3.0, 6.0, "b")]
        d = diarization.diarize("", segs, model, tmp / "proben", audio=audio)
        assert len(d.labels) == 2, d.labels
        return f"WeSpeaker über onnxruntime, {d.num_speakers} Sprecher im Testsignal"

    def assets():
        from . import config
        base = config.resource_dir()
        need = [base / "myna" / "assets" / n for n in ("logo.svg", "check.svg", "hersteller-logo.png")]
        need.append(base / "THIRD_PARTY_LICENSES.md")
        missing = [p.name for p in need if not p.exists()]
        assert not missing, f"fehlt: {missing}"
        return "Logo, Symbole, Lizenzen"

    check("Programmdateien", assets)
    check("Audio-Dekodierung (PyAV)", audio)
    def aec():
        import numpy as np

        from . import recorder
        from livekit import rtc
        apm = rtc.AudioProcessingModule(echo_cancellation=True, high_pass_filter=True)
        x = (np.sin(np.arange(1600) / 5) * 0.3).astype(np.float32)
        out = recorder._cancel_echo(apm, x, x)
        assert out.shape == x.shape
        return "WebRTC AEC3 (livekit)"

    check("Audioaufnahme", audio_rec)
    check("Mikrofon-Freigabe", mic_permission)
    check("Echo-Unterdrückung", aec)
    check("Aufnahme komprimieren (M4A)", m4a)
    check("Aufnahme anhören", listen)
    check("Sprach-Erkennung (VAD/onnxruntime)", vad)
    check("Sprechererkennung", speakers)
    check("Transkriptions-Laufzeit", ct2)
    check("Sprachmodell-Laufzeit", llama)
    check("Modellkatalog", catalog)
    check("Vorlagen", tmpl)
    check("Export", export)
    lines.append("SELBSTTEST OK" if ok else "SELBSTTEST FEHLGESCHLAGEN")
    Path(out_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok

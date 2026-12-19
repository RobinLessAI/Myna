"""Selbsttest des fertig gebauten Programms (ohne Modelle, ohne Internet).

Aufruf:  Mitschrift --selbsttest   → schreibt das Ergebnis nach selbsttest.txt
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

    check("Audio-Dekodierung (PyAV)", audio)
    check("Sprach-Erkennung (VAD/onnxruntime)", vad)
    check("Transkriptions-Laufzeit", ct2)
    check("Sprachmodell-Laufzeit", llama)
    check("Modellkatalog", catalog)
    check("Vorlagen", tmpl)
    check("Export", export)
    lines.append("SELBSTTEST OK" if ok else "SELBSTTEST FEHLGESCHLAGEN")
    Path(out_file).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok

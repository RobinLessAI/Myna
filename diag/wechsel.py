"""Lautsprecherwechsel mitten in der Aufnahme: kommt der Computer-Ton danach weiter an, mit richtiger Tonhöhe?"""
import os, subprocess, sys, time, wave
from pathlib import Path
src, helper, name, ton = sys.argv[1:5]
sys.path.insert(0, src)
import numpy as np
from myna import recorder
recorder.systemaudio_helper = lambda: Path(helper)
mics, default = recorder.list_microphones(); mic = next(m for m in mics if m.id == default)
def play(sec):
    p = subprocess.Popen(["afplay", ton]); time.sleep(sec); p.kill(); p.wait()
gut = 0
for i in range(2):
    dbg = Path(f"/tmp/w_{name}{i}")
    r = recorder.Recorder(mic.id, out_path=Path(f"/tmp/w_{name}{i}.wav"), echo_cancel=False, mic_name=mic.name, debug_dir=dbg)
    t = time.monotonic(); r.start(); time.sleep(2); play(3); time.sleep(1)
    print(subprocess.run(["build/setout", "wechseln"], capture_output=True, text=True).stdout.strip(), flush=True)
    w = time.monotonic() - t; time.sleep(2); play(4); ende = time.monotonic() - t; r.stop()
    f = wave.open(str(dbg / "computer.wav")); x = np.frombuffer(f.readframes(f.getnframes()), "<i2") / 32768
    def ton_in(a, b):
        y = x[int(a * 16000):int(b * 16000)]
        if y.size < 1600: return 0, 0
        sp = np.abs(np.fft.rfft(y * np.hanning(y.size))); return float(np.sqrt(np.mean(y * y))), sp.argmax() * 16000 / y.size
    a, b = ton_in(3.3, 4.6), ton_in(w + 3.2, w + 5.4); ok = a[0] > .01 and b[0] > .01 and abs(a[1]-440) < 5 and abs(b[1]-440) < 5; gut += ok
    print(f"[{name}] {i}: vorher Pegel {a[0]:.3f} {a[1]:.0f} Hz, nach Wechsel Pegel {b[0]:.3f} {b[1]:.0f} Hz, Datei {f.getnframes()/16000:.1f}/{ende:.1f}s, Neustarts {getattr(r,'_sys_restarts',0)}, Hinweis: {r.system_warning}", flush=True)
print(f">>> [{name}] Lautsprecherwechsel: {gut}/2 mit Computer-Ton in richtiger Tonhoehe", flush=True)
os._exit(0)

"""Aufnahme bei völliger Stille starten; erst nach 4 s spielt der Computer Ton ab. Kommt er an, und wann?"""
import os, subprocess, sys, time
from pathlib import Path
src, helper, name, ton = sys.argv[1:5]
sys.path.insert(0, src)
from myna import recorder
recorder.systemaudio_helper = lambda: Path(helper)
mics, default = recorder.list_microphones()
mic = next(m for m in mics if m.id == default)
gut, N = 0, 3
for i in range(N):
    r = recorder.Recorder(mic.id, out_path=Path(f"/tmp/spaet_{name}{i}.wav"), echo_cancel=False, mic_name=mic.name)
    t = time.monotonic(); r.start(); d = time.monotonic() - t
    time.sleep(max(0, 4 - (time.monotonic() - t)))
    vorher = r.system_active
    p = subprocess.Popen(["afplay", ton]); a = time.monotonic(); da = None; top = 0.0
    while time.monotonic() - a < 5:
        top = max(top, r.sys_level)
        if da is None and r.sys_level > 0.05: da = time.monotonic() - a
        time.sleep(.02)
    p.kill(); p.wait(); r.stop(); gut += da is not None
    print(f"[{name}] {i}: laeuft nach {d:.2f}s, Computer-Ton vor dem Video bereit: {vorher}, Video zu hoeren nach "
          f"{'%.2fs' % da if da is not None else 'NIE'} (Pegel {top:.2f}), Neustarts {getattr(r, '_sys_restarts', 0)}, "
          f"Hinweis: {r.system_warning} / {r.mic_warning}", flush=True)
    time.sleep(1)
print(f">>> [{name}] still gestartet, Video spaeter: {gut}/{N} mit Computer-Ton", flush=True)
os._exit(0)

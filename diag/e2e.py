"""Komplette Aufnahme mit Mynas Recorder auf einem echten Mac: Startzeit und Computer-Ton je Durchlauf."""
import os, subprocess, sys, time, wave
from pathlib import Path
src, helper, name = sys.argv[1:4]
sys.path.insert(0, src)
import numpy as np
from myna import recorder
assert str(Path(recorder.__file__).resolve()).startswith(str(Path(src).resolve())), recorder.__file__
recorder.systemaudio_helper = lambda: Path(helper)
mics, default = recorder.list_microphones()
mic = next(m for m in mics if m.id == default)
if os.environ.get("TON"):
    subprocess.Popen(["afplay", os.environ["TON"]]); time.sleep(1)
starts, mics_, both = [], [], 0
N = int(os.environ.get("N", "4"))
for i in range(N):
    r = recorder.Recorder(mic.id, out_path=Path(f"/tmp/{name}{i}.wav"), echo_cancel=False, mic_name=mic.name)
    t = time.monotonic()
    try:
        r.start()
    except Exception as e:
        print(f"[{name}] {i}: FEHLER nach {time.monotonic()-t:.1f}s {e}", flush=True); continue
    d = time.monotonic() - t; end = time.monotonic() + 15
    while not r._first_block.is_set() and time.monotonic() < end: time.sleep(.01)
    tm = time.monotonic() - t if r._first_block.is_set() else 99; starts.append(d); mics_.append(tm); time.sleep(3)
    ok = bool(r.capture_system and r.system_active); both += ok
    lvl = r.sys_level; sec = r.seconds; echt = time.monotonic() - t; t = time.monotonic(); p = r.stop(); s = time.monotonic() - t
    print(f"[{name}] {i}: laeuft nach {d:.2f}s, Mikrofon nach {tm:.2f}s, Computer-Ton {'ja' if ok else 'NEIN'} (Pegel {lvl:.2f}), Uhr {sec:.1f}/{echt:.1f}s, "
          f"Stopp {s:.2f}s, Neustarts {getattr(r,'_sys_restarts',0)}, Hinweis: {r.system_warning} / {getattr(r,'mic_warning',None)}", flush=True)
print(f">>> [{name}] {'mit laufendem Ton' if os.environ.get('TON') else 'Computer still'}: laeuft nach max {max(starts, default=-1):.2f}s, Mikrofon nach max {max(mics_, default=-1):.2f}s, "
      f"Computer-Ton {both}/{N}", flush=True)
os._exit(0)

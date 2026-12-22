"""Misst auf einem echten Mac: Wie lange dauert es bis zum ersten Mikrofon-Block, mit und ohne Hilfsprogramm?"""
import json, os, subprocess, sys, threading, time
import numpy as np
import soundcard as sc
sys.path.insert(0, ".")
from myna import recorder
recorder.prepare_mac_audio()
HELPERS = json.loads(os.environ["HELPERS"])
N = int(os.environ.get("N", "8"))


class Helper:
    def __init__(self, exe):
        self.t0 = time.monotonic(); self.ready = threading.Event(); self.first = None; self.bytes = 0; self.lines = []; self.peak = 0.0
        self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        threading.Thread(target=self.err, daemon=True).start(); threading.Thread(target=self.out, daemon=True).start()
    def err(self):
        for l in self.p.stderr:
            l = l.decode(errors="replace").strip(); self.lines.append(f"{time.monotonic()-self.t0:.2f}s {l}")
            if l.startswith(("READY", "ERROR")): self.ready.set()
        self.ready.set()
    def out(self):
        while True:
            c = self.p.stdout.read1(6400)
            if not c: return
            if self.first is None: self.first = time.monotonic() - self.t0
            self.bytes += len(c)
            a = np.frombuffer(c[:len(c)//4*4], "<f4")
            if a.size: self.peak = max(self.peak, float(np.abs(a).max()))
    def stop(self):
        t = time.monotonic(); self.p.stdin.close()
        try: self.p.wait(3)
        except Exception: self.p.kill(); return "KILL"
        return f"{time.monotonic()-t:.2f}s"


class MicT:
    def __init__(self, mic):
        self.t0 = time.monotonic(); self.first = None; self.opened = None; self.last = None; self.maxgap = 0; self.stop_ = False; self.err = None; self.rec = None; self.peak = 0
        self.t = threading.Thread(target=self.run, args=(mic,), daemon=True); self.t.start()
    def run(self, mic):
        try:
            with mic.recorder(samplerate=16000, channels=1) as r:
                self.rec = r; self.opened = time.monotonic() - self.t0
                while not self.stop_:
                    d = r.record(numframes=1600); now = time.monotonic()
                    if self.stop_: break
                    self.peak = max(self.peak, float(np.abs(d).max()))
                    if self.first is None: self.first = now - self.t0
                    if self.last: self.maxgap = max(self.maxgap, now - self.last)
                    self.last = now
        except Exception as e: self.err = repr(e)
    def stop(self):
        self.stop_ = True
        recorder.Recorder._wake(self.rec); self.t.join(3)
        return "haengt" if self.t.is_alive() else "ok"


f = lambda x: "  -  " if x is None else f"{x:5.2f}"
def trial(order, exe, mic, wait):
    h = m = None
    if order == "nur_mic": m = MicT(mic); time.sleep(wait)
    elif order == "helfer_dann_mic": h = Helper(exe); h.ready.wait(6); m = MicT(mic); time.sleep(wait)
    elif order == "helfer_1s_mic": h = Helper(exe); h.ready.wait(6); time.sleep(1); m = MicT(mic); time.sleep(wait)
    elif order == "gleichzeitig": h = Helper(exe); m = MicT(mic); time.sleep(wait)
    elif order == "mic_dann_helfer":
        m = MicT(mic); end = time.monotonic() + 4
        while m.first is None and time.monotonic() < end: time.sleep(.01)
        h = Helper(exe); time.sleep(wait)
    stale = None if m.last is None else time.monotonic() - m.last
    a, b = m.stop(), h.stop() if h else "-"
    print(f"  mic auf {f(m.opened)} erster {f(m.first)} luecke {m.maxgap:4.2f} alt {f(stale)} pegel {m.peak:.2f} {a} {m.err or ''} | helfer erster {f(h.first) if h else '-'} "
          f"kB {h.bytes//1024 if h else 0} pegel {h.peak if h else 0:.2f} ende {b} {h.lines if h else ''}", flush=True)
    return m.first


mic = sc.default_microphone(); print("Mikrofon:", mic, "| Lautsprecher:", sc.default_speaker())
if os.environ.get("TON"): subprocess.Popen(["afplay", os.environ["TON"]])
for name, exe in HELPERS.items():
    for order in os.environ.get("ORDERS", "nur_mic helfer_dann_mic helfer_1s_mic gleichzeitig mic_dann_helfer").split():
        print(f"== {name} / {order}", flush=True)
        r = [trial(order, exe, mic, float(os.environ.get("WAIT", "3"))) for _ in range(N)]
        ok = [x for x in r if x is not None]
        print(f"  >> {len(ok)}/{N} mit Ton, median {np.median(ok) if ok else -1:.2f}s max {max(ok) if ok else -1:.2f}s", flush=True)
os._exit(0)

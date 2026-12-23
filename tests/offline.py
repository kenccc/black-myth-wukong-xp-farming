"""Runs the whole step logic against a fake game, so typos crash here and not in the live game."""
import sys, types, time, json, glob, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import cv2
from bot import body, farm, route

class FakeStream:
    """Replays recorded frames; ignores the pad."""
    def __init__(self, files): self.f, self.i, self.buttons, self.axes = files, 0, {}, [0]*4; self.pg = types.SimpleNamespace(js=lambda *a, **k: None)
    def hold(self, *b, ls=None, rs=None): self.buttons, self.axes = {x: 1 for x in b}, [*(ls or (0, 0)), *(rs or (0, 0))]
    def release(self): self.hold()
    def click_overlay(self): pass
    def tick(self, **k):
        im = cv2.imread(self.f[min(self.i, len(self.f) - 1)]); self.i += 1
        if self.i > len(self.f) + 40: raise body.Stopped
        return types.SimpleNamespace(img=im, stop=False, site="", at=time.monotonic(), user=None, video=[1280, 720], vt=0)

def frames(a, b, step=1): return [f"data/demo/frames/{i:05d}.jpg" for i in range(a, b, step)]

def make(files):
    body.Body.HZ = 1000
    body.Stream = lambda: FakeStream(files)
    f = farm.Farm(farm.Stats(), lambda m: print("   ", m)); f.meter.FILE = pathlib.Path("/dev/null"); f.learn = lambda: None
    f.b.tick(); return f

f = make(frames(1050, 1200)); print("back:", f._go(f.back, "to shrine", 60, farm.eyes.prompt), f.st.state, f.st.detail)
f = make(frames(778, 940)); print("out:", f.go_out(), f.st.detail)
f = make(frames(930, 1060)); f.meter.fill = 79; print("fight:", f.fight(), "kills")
f = make(frames(585, 700) + frames(700, 703)*3 + frames(740, 775)); 
try: f.rest(); print("rest ok")
except farm.Fail as e: print("rest", e, "(fake game cannot answer buttons)")
f = make(frames(640, 641)); print("settle:", f.settle())
f = make(["data/runs/tal/00098.jpg"]*3)
im = cv2.resize(cv2.imread("data/runs/tal/00098.jpg"), (1280, 720)); print("loading seen:", farm.eyes.loading(im), "| normal frame:", farm.eyes.loading(cv2.imread("data/demo/frames/00500.jpg")), farm.eyes.loading(cv2.imread("data/demo/frames/00660.jpg")))

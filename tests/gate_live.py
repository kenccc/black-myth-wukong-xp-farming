"""Live gate: does the virtual pad move the game, and how fast? Nudges the camera only."""
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, __file__.rsplit("/", 2)[0])
from bot.stream import Stream

s = Stream()
f = s.tick()
print("video", f.video, "site overlay:", repr(f.site[:120]))
if "klik" in f.site or "click" in f.site.lower():
    s.click_overlay(); time.sleep(1); f = s.tick(); print("after click:", repr(f.site[:120]))
cv2.imwrite(sys.argv[1] + "/gate_before.jpg", f.img)
g = lambda f: cv2.cvtColor(cv2.resize(f.img, (320, 180)), cv2.COLOR_BGR2GRAY).astype(np.float32)
t0 = time.monotonic(); n = 0; idle = []; p = g(s.tick())
while time.monotonic() - t0 < 2:
    c = g(s.tick()); n += 1; idle.append(np.abs(c - p).mean()); p = c
print(f"fps {n/2:.1f}  idle diff mean {np.mean(idle):.2f} max {np.max(idle):.2f}")
for name, rs in (("right", (0.7, 0)), ("left", (-0.7, 0))):
    base = g(s.tick()); s.hold(rs=rs); t0 = time.monotonic(); lat = None; shift = 0; prev = base
    while time.monotonic() - t0 < 0.8:
        c = g(s.tick())
        (dx, _), _ = cv2.phaseCorrelate(prev, c, cv2.createHanningWindow((320, 180), cv2.CV_32F)); prev = c
        shift += dx
        if lat is None and abs(shift) > 1.5: lat = time.monotonic() - t0
    s.hold(); s.tick(); time.sleep(0.6)
    print(name, "latency", lat and round(lat * 1000), "ms  image shift", round(shift, 1), "px of 320")
f = s.tick(); cv2.imwrite(sys.argv[1] + "/gate_after.jpg", f.img); s.release()

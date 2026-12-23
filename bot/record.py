"""Record a demonstration: python -m bot.record [name]

Records from the moment it starts until Esc in the game window (or 12 minutes).
Input may come from the keyboard or from a controller paired to the Mac; the box
in the corner shows live whether the controller is seen.
"""
import json
import sys
import time

import cv2

from . import cdp
from .stream import Stream

FPS = 15
NAMES = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "VIEW", "MENU", "LS", "RS", "UP", "DOWN", "LEFT", "RIGHT", "HOME"]
BOX = """(() => {
  document.getElementById('wk-help')?.remove();
  const d = document.createElement('div'); d.id = 'wk-help';
  d.style.cssText = 'position:fixed;right:12px;top:12px;z-index:2147483647;pointer-events:none;background:#0009;color:#fff;font:14px/1.5 Menlo,monospace;padding:8px 12px;border-radius:8px;white-space:pre';
  document.documentElement.append(d);
})()"""
STATUS = """(() => {
  const g = [...Navigator.prototype.getGamepads.call(navigator)].find(g => g && g.connected);
  const d = document.getElementById('wk-help'); if (d) d.textContent = %s + '\\n' + (g ? 'Controller on Mac: OK' : 'Controller on Mac: not seen') + %s + '\\nEsc = finish';
  return g ? [g.id, g.mapping] : null;
})()"""


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "demo"
    out = cdp.ROOT / "data" / name
    (out / "frames").mkdir(parents=True, exist_ok=True)
    s = Stream()
    s.pg.js("__wk.stop=false; __wk.release()")
    if s.tick().site:
        s.click_overlay()
    s.pg.js(BOX)
    print("recording", flush=True)
    log, t0, i, shown, seen, inputs = open(out / "input.jsonl", "w"), time.monotonic(), 0, 0.0, None, 0
    while True:
        begin = time.monotonic()
        f = s.tick(size=(1280, 720), q=0.88)
        if f.stop and inputs < 60:          # Esc by accident before the run even began
            s.pg.js("__wk.stop=false")
        elif f.stop or begin - t0 > 720:
            break
        cv2.imwrite(str(out / "frames" / f"{i:05d}.jpg"), f.img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        log.write(json.dumps({"i": i, "t": round(begin - t0, 3), "site": f.site[:80], **f.user}) + "\n")
        i += 1
        now = " ".join(n for n, b in zip(NAMES, f.user["buttons"]) if b > 0.1)
        moving = any(abs(a) > 0.2 for a in f.user["axes"])
        inputs += bool(now or moving)
        if begin - shown > 0.25:
            shown = begin
            sec = int(begin - t0)
            g = s.pg.js(STATUS % (json.dumps(f"RECORDING {sec // 60}:{sec % 60:02d}"), json.dumps(f"\nInput: {now or ('stick' if moving else '-')}")))
            if g != seen:
                seen = g
                print("controller:", g, flush=True)
        if i % 75 == 0:
            log.flush()
        time.sleep(max(0, 1 / FPS - (time.monotonic() - begin)))
    log.close()
    s.pg.js("__wk.stop=false; document.getElementById('wk-help')?.remove()")
    print(f"saved {i} frames, {inputs} with input, {begin - t0:.0f} s -> {out}", flush=True)


if __name__ == "__main__":
    main()

"""Replay recorded level-up fights through the kill counter: each must give exactly 2 kills, one per popup."""
import pathlib
import sys
import tempfile

import cv2

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bot import eyes, farm  # noqa: E402

FIGHTS = (("c11", 196, 372, 107), ("c5", 860, 960, 120), ("c13", 1560, 1662, 123))   # run, frames, bar before
ok = True
for run, a, b, fill in FIGHTS:
    m, fresh, got = farm.XpMeter(), True, []
    m.FILE, m.fill = pathlib.Path(tempfile.mkdtemp()) / "xp.json", fill
    for i in range(a, b):
        im = cv2.imread(f"data/runs/{run}/{i:05d}.jpg")
        if im is None:
            continue
        im = cv2.resize(im, (1280, 720), interpolation=cv2.INTER_CUBIC)
        v = eyes.xp(im)
        mid = eyes.level_bar(im) if v is None else None
        g = m.feed(v if mid is None else mid, fresh, mid is not None)
        if g:
            fresh = False
            got.append((i, g, m.fill))
    good = sum(g for _, g, _ in got) == 2 and 2 <= m.fill <= 9
    ok &= good
    print(run, "OK " if good else "BAD", "(frame, kills, bar):", got)
sys.exit(not ok)

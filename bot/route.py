"""Routes: ordered known views plus the stick direction used at each of them."""
import collections
import json
import time

import cv2
import numpy as np

from . import cdp, eyes, place

FILE = cdp.ROOT / "data" / "route.npz"


def build(demo_dir, step=4):
    """Cut a demonstration into "out" and "back" tracks using only what is visible.

    out  = from leaving the shrine prompt to the first enemy bar
    back = from the last XP gain to the next shrine prompt
    """
    rows = [json.loads(l) for l in open(demo_dir / "input.jsonl")]
    img = lambda i: cv2.imread(str(demo_dir / "frames" / f"{i:05d}.jpg"))
    seen = {}
    for r in rows[::2]:
        im = img(r["i"])
        if im is None:
            continue
        m = eyes.menu(im)
        seen[r["i"]] = ("menu" if m is not None else "prompt" if eyes.prompt(im) else
                        "xp" if eyes.xp(im) is not None else
                        "enemy" if eyes.lock(im) or any(e[1] < 500 and e[2] > 0.5 for e in eyes.enemies(im)) else "")
    ids = sorted(seen)
    fights, k = [], 0
    while k < len(ids):
        if seen[ids[k]] == "enemy":
            a = ids[k]
            b = a
            while k < len(ids) and seen[ids[k]] not in ("prompt", "menu"):
                if seen[ids[k]] in ("enemy", "xp"):
                    b = ids[k]
                k += 1
            if any(seen[i] == "xp" for i in ids if a <= i <= b):
                fights.append((a, b, ids[min(k, len(ids) - 1)]))
        k += 1
    axes = {r["i"]: r["axes"] for r in rows}
    tracks = []
    for a, b, end in fights:
        start = max([i for i in ids if i < a and seen[i] in ("prompt", "menu")], default=ids[0])
        # Walking back starts after the last pause (or step backwards) of half a second.
        fwd = lambda j: any(axes.get(j, [0, 0])[:2]) and axes[j][1] <= 0
        go, idle = b, 0
        for j in range(a, end - 30):
            idle = 0 if fwd(j) else idle + 1
            if idle >= 8:
                go = j + 1
        moving = lambda lo, hi: [i for i in range(lo, hi) if axes.get(i, [0, 0])[1] < 0 or (axes.get(i, [0, 0])[0] and axes[i][1] <= 0)]
        tracks.append(("out", moving(start, a)[::step], demo_dir))
        tracks.append(("back", moving(go, end + 2)[::step], demo_dir))
    return [(kind, ids_, [(place.features(img(i)), axes[i][:2]) for i in ids_]) for kind, ids_, _ in tracks if len(ids_) > 5]


def save(tracks, file=FILE):
    d = {"kinds": np.array([t[0] for t in tracks])}
    for n, (_, ids, refs) in enumerate(tracks):
        d[f"ids{n}"] = np.array(ids)
        d[f"ls{n}"] = np.float32([r[1] for r in refs])
        d[f"len{n}"] = np.array([len(r[0][0]) for r in refs])
        d[f"pt{n}"] = np.concatenate([r[0][0] for r in refs])
        d[f"de{n}"] = np.concatenate([r[0][1] for r in refs]).astype(np.uint8)
    np.savez_compressed(file, **d)


def load(kind, file=FILE):
    z = np.load(file)
    out = []
    for n, k in enumerate(z["kinds"]):
        if k != kind:
            continue
        cut = np.cumsum(z[f"len{n}"])[:-1]
        pts, des = np.split(z[f"pt{n}"], cut), np.split(z[f"de{n}"].astype(np.float32), cut)
        out.append([((p, d), tuple(l), int(i)) for p, d, l, i in zip(pts, des, z[f"ls{n}"].tolist(), z[f"ids{n}"])])
    return out


class Steer:
    """Pixels off target -> right stick, allowing for the 0.25 s stream delay."""
    LAG, DEAD, SLOPE = 0.25, 0.18, 1150.0

    def __init__(self):
        self.past = collections.deque()

    def __call__(self, dx, gain=2.6, top=430):
        now = time.monotonic()
        while self.past and self.past[0][0] < now - self.LAG:
            self.past.popleft()
        ahead = sum(r * dt for _, r, dt in self.past)
        rate = float(np.clip((dx - ahead) * gain, -top, top))
        return self.push(rate, now)

    def push(self, rate, now=None):
        now = now or time.monotonic()
        dt = min(0.15, now - self.past[-1][0]) if self.past else 0.07
        if abs(rate) < 25:
            rate = 0.0
        self.past.append((now, rate, dt))
        return 0.0 if not rate else float(np.sign(rate) * (self.DEAD + abs(rate) / self.SLOPE))


class Follower:
    """Tracks progress along any of several recordings of the same way."""

    def __init__(self, tracks):
        self.at = None  # (track, index)
        self.set(tracks)

    def set(self, tracks):
        self.tracks = tracks
        self.keys = [(t, i) for t, tr in enumerate(tracks) for i in range(0, len(tr), 2) if len(tr[i][0][1]) >= 8]
        self.index = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 4}, {"checks": 32})
        self.index.add([tracks[t][i][0][1] for t, i in self.keys])
        self.index.train()

    def _shortlist(self, live, k=6):
        """Known views sharing most details with this one (one lookup, however many views)."""
        if len(live[0]) < 8:
            return []
        votes = collections.Counter()
        for ms in self.index.knnMatch(live[1], k=5):
            for m in ms:
                if m.distance < 190:
                    votes[m.imgIdx] += 1
        return [self.keys[i] for i, _ in votes.most_common(k)]

    def look(self, img, everywhere=False, lead=4):
        """-> (n, dx, scale, track, index) of the furthest known view that fits well, or None."""
        live = place.features(img)
        if self.at is None or everywhere:
            c = self._shortlist(live)
        else:
            t, i = self.at
            c = [(t, j) for j in range(max(0, i - 1), min(len(self.tracks[t]), i + lead + 1))]
        hits = [(*place.match(live, self.tracks[t][i][0]), t, i) for t, i in c]
        hits = [h for h in hits if h[0] >= 9]
        if not hits:
            return None
        top = max(hits)
        if self.at is None or everywhere:
            return top
        good = [h for h in hits if h[0] >= max(9, 0.5 * top[0])]
        # scale < 0.8 means that view is still well ahead of us: do not skip to it
        here = [h for h in good if h[2] > 0.8] or good
        best = max(here, key=lambda h: h[4]) if here is not good else min(here, key=lambda h: h[4])
        self.at = (best[3], max(best[4], self.at[1]))
        return best

    def left(self):
        return len(self.tracks[self.at[0]]) - 1 - self.at[1]


def append(kind, refs, file=FILE):
    """Add one learned track: refs = [(features, (x, y)), ...]."""
    z = np.load(file)
    old = []
    for n, k in enumerate(z["kinds"]):
        cut = np.cumsum(z[f"len{n}"])[:-1]
        pts, des = np.split(z[f"pt{n}"], cut), np.split(z[f"de{n}"], cut)
        old.append((str(k), z[f"ids{n}"].tolist(), [((p, d), l) for p, d, l in zip(pts, des, z[f"ls{n}"].tolist())]))
    save(old + [(kind, list(range(len(refs))), refs)], file)

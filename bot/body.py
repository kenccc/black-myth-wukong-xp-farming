"""Senses + muscles: one tick reads a frame, keeps history, honours the stop key."""
import json
import time

import cv2
import numpy as np

from . import place
from .stream import Lost, Stream


class Stopped(Exception):
    """Emergency stop was pressed."""


class Body:
    HZ = 14
    KEEP = 6000      # debug pictures kept on disk, about 7 minutes
    FROZEN = 12      # seconds without a new video frame

    def __init__(self, debug=None, stop_event=None, hold_event=None):
        self.s = Stream()
        self.s.pg.js("__wk.stop=false; __wk.release()")
        self.img = None
        self.frame = None
        self.last = time.monotonic()
        self.stop_event, self.hold_event = stop_event, hold_event
        self.debug = debug
        self.n = 0
        self.vt, self.vt_at = None, time.monotonic()
        self.note = ""
        self.on_tick = None
        if debug:
            debug.mkdir(parents=True, exist_ok=True)
            old = [int(p.stem) for p in debug.glob("*.jpg") if p.stem.isdigit()]
            self.n = max(old, default=-1) + 1          # numbering goes on after a restart
            for i in old:
                if i < self.n - self.KEEP:
                    (debug / f"{i:05d}.jpg").unlink(missing_ok=True)
            self.log = open(debug / "log.jsonl", "a" if self.n else "w")

    def tick(self):
        """Wait for the next slot, send the pad state, fetch a frame."""
        wait = self.last + 1 / self.HZ - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        if self.stop_event is not None and self.stop_event.is_set():
            self.s.release()
            raise Stopped
        while self.hold_event is not None and self.hold_event.is_set():     # user pause
            self.s.hold()
            f = self.s.tick(size=(64, 36))
            if f.stop or self.stop_event.is_set():
                self.s.release()
                raise Stopped
            time.sleep(0.2)
        f = self.s.tick(size=(1280, 720), q=0.86)
        if f.stop:
            self.s.release()
            raise Stopped
        if f.img is None:
            raise Lost("no video on the page")
        if f.vt != self.vt:
            self.vt, self.vt_at = f.vt, self.last
        elif self.last - self.vt_at > self.FROZEN:
            self.s.release()
            raise Lost("the picture is frozen")
        if f.site and ("continue" in f.site.lower() or "pokra" in f.site.lower()):
            self.s.click_overlay()
        self.frame, self.img = f, f.img
        if self.debug:
            cv2.imwrite(str(self.debug / f"{self.n:05d}.jpg"), cv2.resize(f.img, (640, 360), interpolation=cv2.INTER_AREA), [1, 80])
            self.log.write(json.dumps({"i": self.n, "t": round(self.last, 3), "b": list(self.s.buttons), "a": self.s.axes, "note": self.note}) + "\n")
            self.log.flush()
            if self.n >= self.KEEP:
                (self.debug / f"{self.n - self.KEEP:05d}.jpg").unlink(missing_ok=True)
        self.n += 1
        if self.on_tick:
            self.on_tick(self)
        return f.img

    def hold(self, *b, ls=None, rs=None):
        self.s.hold(*b, ls=ls, rs=rs)

    def wait(self, sec):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            self.tick()

    def press(self, *b, sec=0.14, after=0.0, ls=None, rs=None):
        self.hold(*b, ls=ls, rs=rs)
        self.wait(sec)
        self.hold(ls=ls, rs=rs)
        self.tick()
        if after:
            self.wait(after)

    def until(self, cond, timeout):
        """Tick until cond(img) is truthy; returns its value, or None on timeout."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            v = cond(self.tick())
            if v:
                return v
        return None


class Route:
    """An ordered list of known views; follows it with the right stick."""

    def __init__(self, files):
        self.files = [str(f) for f in files]
        self.refs = [place.features(cv2.imread(f)) for f in self.files]
        self.i = 0

    def __len__(self):
        return len(self.refs)

    def locate(self, img, around=None, span=2):
        """-> (inliers, dx, scale, index) of the best matching known view."""
        live = place.features(img)
        ids = range(len(self.refs)) if around is None else range(max(0, around - 1), min(len(self.refs), around + span + 1))
        return max(((*place.match(live, self.refs[i]), i) for i in ids), default=(0, 0.0, 1.0, 0))


def turn(dx, gain=1 / 170, lo=0.18, hi=0.75):
    """Pixels off target (640 px wide view) -> right stick x."""
    if abs(dx) < 6:
        return 0.0
    return float(np.sign(dx) * min(hi, lo + abs(dx) * gain))

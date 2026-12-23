"""One object for eyes and hands: frames from the video, buttons to the pad."""
import base64
import json
import time

import cv2
import numpy as np

from . import cdp

W, H = 960, 540


class Lost(RuntimeError):
    """The browser, the page or the video is gone."""


class Frame:
    __slots__ = ("img", "at", "site", "stop", "user", "video", "vt")

    def __init__(self, img, at, r):
        self.img, self.at = img, at
        self.site, self.stop, self.user = r["site"], r["stop"], r["user"]
        self.video, self.vt = r["video"], r.get("vt")


class Stream:
    def __init__(self):
        self.buttons, self.axes = {}, [0, 0, 0, 0]
        self.pg = None
        self.attach()

    def attach(self):
        for t in cdp.pages():
            if "xbox.com" in t["url"]:
                self.pg = cdp.Page(t)
                self.pg.call("Emulation.setFocusEmulationEnabled", enabled=True)
                self.pg.js((cdp.ROOT / "web/pad.js").read_text())
                return
        raise Lost("no Xbox page open")

    def hold(self, *buttons, ls=None, rs=None):
        """Replace the whole pad state. No arguments means neutral."""
        self.buttons = {b: 1 for b in buttons}
        self.axes = [*(ls or (0, 0)), *(rs or (0, 0))]

    def tick(self, size=(W, H), roi=None, q=0.85, ttl=400):
        cmd = {"pad": {"b": self.buttons, "a": self.axes}, "ttl": ttl, "size": size, "roi": roi, "q": q}
        try:
            r = self.pg.js(f"__wk.tick({json.dumps(cmd)})", timeout=4)
        except Exception as e:
            raise Lost(str(e)) from e
        img = None
        if r.get("img"):
            img = cv2.imdecode(np.frombuffer(base64.b64decode(r["img"]), np.uint8), cv2.IMREAD_COLOR)
        return Frame(img, time.monotonic(), r)

    def release(self):
        self.hold()
        try:
            self.pg.js("__wk.release()", timeout=2)
        except Exception:
            pass  # the in-page dead-man switch releases the pad anyway

    def click_overlay(self):
        """Dismiss the site's own "click to continue" cover with a real click event."""
        xy = self.pg.js("(()=>{const r=__wk.video().getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
        for t in ("mousePressed", "mouseReleased"):
            self.pg.call("Input.dispatchMouseEvent", type=t, x=xy[0], y=xy[1], button="left", clickCount=1)

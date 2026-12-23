"""Small synchronous Chrome DevTools client bound to 127.0.0.1."""
import json
import subprocess
import time
import urllib.request
from pathlib import Path

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parent.parent
PORT = 9333
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE = ROOT / "chrome-profile"
START_URL = "https://play.xbox.com/"


class CDPError(RuntimeError):
    pass


def _http(path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method)
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.load(r)


def running():
    try:
        _http("/json/version")
        return True
    except OSError:
        return False


def launch(url=START_URL):
    """Start the bot's own Chrome (separate profile). No-op when it is already up."""
    if running():
        return False
    PROFILE.mkdir(exist_ok=True)
    subprocess.Popen(
        [CHROME, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
         "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
         "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
         "--disable-background-timer-throttling", "--autoplay-policy=no-user-gesture-required",
         "--window-size=1300,860", url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        if running():
            return True
        time.sleep(0.25)
    raise CDPError("Chrome did not open its control port")


def pages():
    return [t for t in _http("/json") if t["type"] == "page"]


class Page:
    def __init__(self, target):
        self.url = target["url"]
        self.ws = connect(target["webSocketDebuggerUrl"], max_size=64 << 20, open_timeout=5)
        self.n = 0
        self.events = []

    def call(self, method, timeout=10, **params):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        end = time.monotonic() + timeout
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise CDPError(f"{method} timed out")
            try:
                m = json.loads(self.ws.recv(timeout=left))
            except TimeoutError:
                raise CDPError(f"{method} timed out") from None
            if m.get("id") == mid:
                if "error" in m:
                    raise CDPError(f"{method}: {m['error']['message']}")
                return m["result"]
            if "method" in m:
                self.events.append(m)
                del self.events[:-200]

    def js(self, expr, timeout=10):
        r = self.call("Runtime.evaluate", timeout=timeout, expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise CDPError(d.get("exception", {}).get("description", d["text"]))
        return r["result"].get("value")

    def close(self):
        self.ws.close()

"""Bring the Remote Play picture back after a drop."""
import json

from . import cdp

URL = cdp.ROOT / "data" / "stream_url.txt"     # address of the last live stream, stays on this Mac
CLICK = r"^(reconnect|try again|retry|continue|continue playing|resume|play|connect|start|remote play|yes)\b"


def remember(pg):
    """Store the address of the page that is streaming right now."""
    u = pg.js("location.origin + location.pathname")
    if "remoteplay" in u:
        URL.write_text(u)


def _page():
    """The stream's tab, else any tab, else a new one."""
    tabs = sorted(cdp.pages(), key=lambda p: "xbox.com" not in p["url"])
    return cdp.Page(tabs[0] if tabs else cdp._http("/json/new?about:blank", "PUT"))


def again():
    """Open the stream address afresh; starts the bot's Chrome when it is gone."""
    url = URL.read_text().strip() if URL.exists() else cdp.START_URL
    if not cdp.running():
        cdp.launch(url)
        return "started Chrome"
    pg = _page()
    try:
        pg.call("Emulation.setFocusEmulationEnabled", enabled=True)
        pg.call("Page.enable")
        pg.call("Page.addScriptToEvaluateOnNewDocument", source=(cdp.ROOT / "web/pad.js").read_text())
        pg.call("Page.navigate", url=url)
        pg.js("new Promise(r => setTimeout(r, 1500))")
    finally:
        pg.close()
    return "opened the stream page again"


def click_through():
    """Press the site's own "try again" / "play" button when it shows one instead of the video. -> its label"""
    pg = _page()
    try:
        r = pg.js("""(() => {
          if ([...document.querySelectorAll('video')].some(v => v.videoWidth)) return null;
          const re = new RegExp(%s, 'i');
          for (const b of document.querySelectorAll('button,[role=button],a')) {
            const t = (b.innerText || b.getAttribute('aria-label') || '').trim(), q = b.getBoundingClientRect();
            if (re.test(t) && q.width && q.height && !b.disabled) return [t.slice(0, 40), q.x + q.width / 2, q.y + q.height / 2];
          }
          return null;
        })()""" % json.dumps(CLICK))
        if not r:
            return None
        for t in ("mousePressed", "mouseReleased"):
            pg.call("Input.dispatchMouseEvent", type=t, x=r[1], y=r[2], button="left", clickCount=1)
        return r[0]
    finally:
        pg.close()

"""Keeps the browser prepared: python -m bot.host

Starts the bot's Chrome, then injects Better xCloud and the virtual pad into
every page load, and keeps the page "focused" so Remote Play never pauses when
another window is in front.
"""
import re
import sys
import time

from . import cdp

BX = (cdp.ROOT / "web/better-xcloud.user.js").read_text()
PAD = (cdp.ROOT / "web/pad.js").read_text()
START = "https://www.xbox.com/en-US/play"
# Same page filter as the userscript's own @match / @exclude lines.
BX_GUARD = (r"if (location.hostname === 'www.xbox.com' && /^\/[^\/]+\/(play|auth\/msa)/.test(location.pathname)"
            r" && window.top === window) {")


def prepare(pg):
    pg.call("Page.enable")
    pg.call("Runtime.enable")
    pg.call("Emulation.setFocusEmulationEnabled", enabled=True)
    pg.call("Page.addScriptToEvaluateOnNewDocument", source=BX_GUARD + "\n" + BX + "\n}")
    pg.call("Page.addScriptToEvaluateOnNewDocument", source=PAD)
    pg.js(PAD)


def main():
    fresh = cdp.launch(START)
    print("chrome started" if fresh else "chrome already running", flush=True)
    while True:
        try:
            tgt = next((p for p in cdp.pages() if re.match(r"https?:", p["url"])), None)
            if not tgt:
                time.sleep(1)
                continue
            pg = cdp.Page(tgt)
            prepare(pg)
            print("page ready:", re.split(r"[?#]", tgt["url"])[0], flush=True)
            if fresh or "--reload" in sys.argv:
                pg.call("Page.reload")
                fresh = False
                sys.argv = [a for a in sys.argv if a != "--reload"]
            while True:
                time.sleep(2)
                pg.js("1")
                pg.events.clear()
        except OSError:
            print("chrome closed", flush=True)
            return
        except Exception as e:  # tab closed or navigated: attach again
            print("reattach:", type(e).__name__, e, flush=True)
            time.sleep(1)


if __name__ == "__main__":
    main()

"""Developer helper: python -m bot.dev launch|pages|shot FILE|js EXPR"""
import base64
import re
import sys

from . import cdp

cmd = sys.argv[1]
if cmd == "launch":
    print("started" if cdp.launch(*sys.argv[2:3]) else "already running")
elif cmd == "pages":
    for p in cdp.pages():
        print(re.split(r"[?#]", p["url"])[0], "|", p["title"])
else:
    pg = cdp.Page(next(p for p in cdp.pages() if p["url"].startswith("http")))
    if cmd == "js":
        print(pg.js(sys.argv[2]))
    elif cmd == "shot":
        open(sys.argv[2], "wb").write(base64.b64decode(pg.call("Page.captureScreenshot", format="jpeg", quality=70)["data"]))

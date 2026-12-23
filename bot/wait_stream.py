"""Blocks until the Remote Play video is live in the bot's Chrome."""
import re
import sys
import time

from . import cdp

end = time.time() + float(sys.argv[1]) if len(sys.argv) > 1 else 1e12
last = None
while time.time() < end:
    try:
        for p in cdp.pages():
            if "xbox.com" not in p["url"] and "live.com" not in p["url"]:
                continue
            pg = cdp.Page(p)
            v = pg.js("(()=>{const v=[...document.querySelectorAll('video')].find(v=>v.videoWidth&&v.srcObject);return v?[v.videoWidth,v.videoHeight]:null})()")
            pg.close()
            clean = re.split(r"[?#]", p["url"])[0]  # sign-in codes travel in the rest
            if clean != last:
                last = clean
                print("at", last, flush=True)
            if v:
                print("STREAM LIVE", v, clean, flush=True)
                sys.exit(0)
    except (OSError, cdp.CDPError, Exception) as e:
        if isinstance(e, SystemExit):
            raise
    time.sleep(3)
print("timed out")
sys.exit(1)

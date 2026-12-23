"""Turn a recorded demonstration into routes: python -m bot.teach [demo ...]"""
import sys

from . import cdp, route

names = sys.argv[1:] or ["demo"]
tracks = [t for n in names for t in route.build(cdp.ROOT / "data" / n)]
for kind, ids, refs in tracks:
    print(f"{kind:4s} frames {ids[0]}..{ids[-1]}  {len(refs)} views")
if {t[0] for t in tracks} != {"out", "back"}:
    sys.exit("The demo needs at least one full loop: shrine -> kill -> shrine prompt. Nothing saved.")
route.save(tracks)
print("saved", route.FILE)

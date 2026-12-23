"""Keep only the newest debug pictures of one run: python -m bot.prune RUN PID [KEEP]

Ends by itself when process PID (the bot) is gone. Touches numbered .jpg files in data/runs/RUN only.
"""
import os
import sys
import time

from . import cdp


def main():
    run, pid, keep = cdp.ROOT / "data" / "runs" / sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 6000
    while True:
        shots = sorted((p for p in run.glob("*.jpg") if p.stem.isdigit()), key=lambda p: int(p.stem))
        for p in shots[:-keep]:
            p.unlink(missing_ok=True)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(30)


if __name__ == "__main__":
    main()

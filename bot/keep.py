"""Overnight guard: runs the farm, starts it again when it crashes or hangs. Needs nobody.

./start   begin      ./stop   end      ./status   look
"""
import os
import signal
import subprocess
import sys
import time

from . import cdp

LOGS = cdp.ROOT / "logs"
PID, LOG = LOGS / "keep.pid", LOGS / "farm.log"
HANG = 900          # seconds without a finished cycle or a reconnect try


def say(msg):
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} [guard] {msg}\n")


def progress():
    """Size of the log counted over lines that mean "it is doing something useful"."""
    with open(LOG) as f:
        return sum(" done in " in ln or "reconnect try" in ln for ln in f)


def main():
    LOGS.mkdir(exist_ok=True)
    LOG.touch()
    PID.write_text(str(os.getpid()))
    ended = []
    signal.signal(signal.SIGTERM, lambda *_: ended.append(1))
    awake = subprocess.Popen(["caffeinate", "-dims", "-w", str(os.getpid())])
    try:
        while not ended:
            say("starting the farm")
            with open(LOGS / "farm.err", "a") as err:
                p = subprocess.Popen([sys.executable, "-m", "bot", "--plain", "--no-keys", "--debug", "live"],
                                     cwd=cdp.ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
            seen, at = progress(), time.monotonic()
            while p.poll() is None and not ended:
                time.sleep(1)
                if int(time.monotonic()) % 20 == 0:
                    n = progress()
                    if n != seen:
                        seen, at = n, time.monotonic()
                    elif time.monotonic() - at > HANG:
                        say("no progress for 15 minutes, starting afresh")
                        break
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(8)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            elif p.returncode == 0:
                say("the farm was stopped on purpose")
                return
            else:
                say(f"the farm ended unexpectedly (code {p.returncode})")
            if not ended:
                time.sleep(5)
        say("stopped with ./stop")
    finally:
        awake.terminate()
        PID.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

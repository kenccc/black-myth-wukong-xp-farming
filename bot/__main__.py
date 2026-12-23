"""python -m bot  -  run the farm with live display.

Stop from anywhere:  Ctrl+Option+X      Pause / resume:  Ctrl+Option+P
Also: Esc in the game window, or Ctrl+C here.
"""
import argparse
import json
import signal
import subprocess
import sys
import threading
import time

from rich.console import Console
from rich.live import Live
from rich.table import Table

from . import cdp, reconnect, route
from .body import Lost, Stopped
from .farm import Farm, Stats

LOGS = cdp.ROOT / "logs"
STATS = LOGS / "stats.json"


def clock(s):
    return f"{int(s) // 3600}:{int(s) // 60 % 60:02d}:{int(s) % 60:02d}"


def notify(msg):
    safe = msg.replace('"', "'").replace("\\", "")
    subprocess.Popen(["osascript", "-e", f'display notification "{safe}" with title "Wukong bot" sound name "Submarine"'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def panel(st, lines):
    d = st.as_dict()
    t = Table(title="Wukong farm bot", show_header=False, min_width=64)
    t.add_row("State", f"[bold]{d['state']}[/]  {d['detail']}")
    t.add_row("Elapsed", clock(d["elapsed_s"]) + (f"  (paused {clock(st.paused)})" if st.paused > 1 else ""))
    t.add_row("Cycles", f"{d['cycles']}" + (f"   avg {d['cycle_s']} s" if d["cycle_s"] else ""))
    rate = d["xp_estimated"] / max(1, d["elapsed_s"]) * 3600
    t.add_row("Estimated XP", f"{d['xp_estimated']}   ({d['kills']} wolves x 32, ~{rate:.0f}/h)")
    t.add_row("Health", "-" if st.hp is None else f"{st.hp:.0%}")
    t.add_row("Failures", f"{d['failures_total']}   deaths {d['deaths']}")
    for k, v in st.fails.most_common(5):
        t.add_row("", f"[dim]{v} x {k}[/]")
    for ln in lines[-6:]:
        t.add_row("[dim]log[/]", f"[dim]{ln}[/]")
    t.caption = "Stop: Ctrl+Option+X anywhere, or Esc in the game   |   Pause: Ctrl+Option+P"
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, help="stop after this many cycles (default: never)")
    ap.add_argument("--debug", metavar="NAME", help="store every small frame in data/runs/NAME")
    ap.add_argument("--no-keys", action="store_true", help="no global hotkeys (they need a macOS permission)")
    ap.add_argument("--plain", action="store_true", help="log lines only, no table")
    a = ap.parse_args()
    if not route.FILE.exists():
        sys.exit("No route yet. Record one: .venv/bin/python -m bot.record demo, then .venv/bin/python -m bot.teach demo")

    LOGS.mkdir(exist_ok=True)
    stop, hold = threading.Event(), threading.Event()
    st, lines = Stats(), []
    logf = open(LOGS / "farm.log", "a", buffering=1)

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        lines.append(line)
        del lines[:-50]
        logf.write(line + "\n")
        if a.plain:
            print(line, flush=True)

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        if a.no_keys:
            raise RuntimeError("switched off")
        from pynput import keyboard
        keys = keyboard.GlobalHotKeys({
            "<ctrl>+<alt>+x": stop.set,
            "<ctrl>+<alt>+p": lambda: hold.clear() if hold.is_set() else hold.set()})
        keys.daemon = True
        keys.start()
    except Exception as e:
        log(f"global hotkeys unavailable ({e}); use Esc in the game window or Ctrl+C")

    awake = subprocess.Popen(["caffeinate", "-dimsu", "-w", str(__import__("os").getpid())])
    log("started")
    live = None if a.plain else Live(panel(st, lines), console=Console(), refresh_per_second=2)
    if live:
        live.start()

    alive = threading.Event()

    def painter():
        while not alive.wait(0.5):
            STATS.write_text(json.dumps(st.as_dict()))
            if live:
                live.update(panel(st, lines))
    threading.Thread(target=painter, daemon=True).start()

    why = "finished"
    down = None
    try:
        while True:
            try:
                debug = cdp.ROOT / "data" / "runs" / a.debug if a.debug else None
                f = Farm(st, log, debug=debug, stop_event=stop, hold_event=hold)
                f.b.tick()                              # raises Lost while there is no moving picture
                reconnect.remember(f.b.s.pg)
                if down:
                    log(f"stream is back after {time.monotonic() - down:.0f}s")
                    down = None
                f.run(notify, a.cycles)
                break
            except (Lost, OSError, cdp.CDPError) as e:
                if stop.is_set():
                    raise Stopped from e
                if down is None:
                    down = time.monotonic()
                    st.fails["stream lost"] += 1
                    st.state, st.detail = "PAUSED", "stream lost, reconnecting"
                    log(f"stream lost: {str(e)[:120]}")
                    notify("Stream lost, trying to reconnect")
                    tried = 0
                    due = time.monotonic() + 8          # a short hiccup heals by itself
                if time.monotonic() > due:
                    tried += 1
                    due = time.monotonic() + min(300, 45 * tried)
                    try:
                        log(f"reconnect try {tried}: {reconnect.again()}")
                    except Exception as e2:
                        log(f"reconnect try {tried} failed: {type(e2).__name__} {str(e2)[:120]}")
                else:
                    try:
                        hit = reconnect.click_through()
                        if hit:
                            log(f"clicked '{hit}' on the site")
                    except Exception:
                        pass
                if stop.wait(3):
                    raise Stopped from e
    except Stopped:
        why = "stopped by the emergency stop key"
    except KeyboardInterrupt:
        why = "stopped with Ctrl+C"
    finally:
        alive.set()
        stop.set()
        try:
            f.b.s.release()
        except Exception:
            pass
        st.state, st.detail = "stopped", why
        STATS.write_text(json.dumps(st.as_dict()))
        log(f"{why}. {st.cycles} cycles, ~{st.xp} XP, {sum(st.fails.values())} failures")
        if live:
            live.update(panel(st, lines))
            live.stop()
        awake.terminate()


if __name__ == "__main__":
    main()

"""The farming loop. Every step is confirmed by what is on screen."""
import collections
import json
import time
import traceback

import cv2
import numpy as np

from . import cdp, eyes, place, route
from .body import Body, Lost, Stopped

XP_PER_KILL = 32       # read from the game's own "+32" popup
WOLVES = 2


class Fail(Exception):
    """A step did not work out; the message is the failure type shown to the user."""


class Unknown(Exception):
    """The picture matches nothing the bot knows. It must not press buttons blindly."""


class Stats:
    def __init__(self):
        self.t0 = time.monotonic()
        self.paused = 0.0
        self.cycles = self.kills = self.deaths = self.levels = 0
        self.fails = collections.Counter()
        self.times = collections.deque(maxlen=20)
        self.hp = None
        self.state = "starting"
        self.detail = ""

    @property
    def xp(self):
        return self.kills * XP_PER_KILL

    def as_dict(self):
        return {"state": self.state, "detail": self.detail, "elapsed_s": round(time.monotonic() - self.t0),
                "cycles": self.cycles, "kills": self.kills, "xp_estimated": self.xp, "deaths": self.deaths,
                "level_ups": self.levels, "failures": dict(self.fails), "failures_total": sum(self.fails.values()),
                "cycle_s": round(sum(self.times) / len(self.times), 1) if self.times else None, "health": self.hp}


class XpMeter:
    """Counts kills from jumps of the XP bar; survives level-ups."""

    FILE = cdp.ROOT / "data" / "xp_bar.json"

    def __init__(self):
        self.cand = None
        try:                  # last settled bar length, kept between runs
            self.fill = json.loads(self.FILE.read_text())["fill"]
        except (OSError, ValueError, KeyError):
            self.fill = None

    def feed(self, v, fresh, middle=False):
        """v: bar length or None. fresh: first popup of this fight. -> new kills (0..2)"""
        if v is None or v < 2:                      # hidden, or fading in/out
            self.cand = None
            return 0
        if self.cand is None or abs(v - self.cand[0]) > 1:
            self.cand = (v, 1)
            return 0
        self.cand = (v, self.cand[1] + 1)
        if self.cand[1] != 3:                       # must hold still for 3 looks: the bar animates
            return 0
        if middle and v >= 120 and self.fill == 0:  # still the same popup, flickering
            return 0
        if middle and v >= 120:                     # this kill filled the bar: level up, starts empty
            self.fill = 0
            self.FILE.write_text(json.dumps({"fill": 0}))
            return 1
        old, self.fill = self.fill, v
        self.FILE.write_text(json.dumps({"fill": v}))
        if old is None or v < old - 8:              # first ever popup, or the bar wrapped at a level-up
            return 1
        if v - old >= 6:
            return 2
        if v - old >= 2:
            return 1
        self.fill = max(old, v)
        return 1 if fresh else 0


class Farm:
    def __init__(self, stats, log, debug=None, stop_event=None, hold_event=None):
        self.b = Body(debug=debug, stop_event=stop_event, hold_event=hold_event)
        self.st, self.log = stats, log
        self.out = route.Follower(route.load("out"))
        self.back = route.Follower(route.load("back"))
        self.meter = XpMeter()
        self.steer = route.Steer()
        self.motion = collections.deque(maxlen=18)
        self.b.on_tick = self._watch
        self.hp_low_at = 0.0
        self.low = 0
        self.hurt_at = -99.0
        self.trail = []

    # ---- senses shared by every step -------------------------------------
    def _watch(self, b):
        hp = eyes.health(b.img)
        if hp is not None:
            self.st.hp = hp
        now = time.monotonic()
        if hp is not None and 0.12 <= hp < 0.5:
            self.hurt_at = now
        self.low = self.low + 1 if hp is not None and hp < 0.12 else 0
        if self.low >= 3 and now - self.hurt_at < 12:
            self.hp_low_at = time.monotonic()
        g = cv2.resize(cv2.cvtColor(b.img, cv2.COLOR_BGR2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.int16)
        g[:, 26:38] = 0
        if self.motion and self.motion[-1][0].shape == g.shape:
            d = float(np.abs(g - self.motion[-1][0]).mean())
        else:
            d = 9.0
        self.motion.append((g, d))

    def say(self, state, detail=""):
        self.st.state, self.st.detail = state, detail
        self.b.note = f"{state} {detail}"

    def stuck(self):
        return len(self.motion) == self.motion.maxlen and np.mean([d for _, d in self.motion]) < 0.55

    def died(self):
        return time.monotonic() - self.hp_low_at < 6 and eyes.health(self.b.img) in (None, 0.0)

    def where(self):
        """One word for the current picture."""
        im = self.b.img
        if eyes.pad_dialog(im):
            return "dialog"
        if eyes.menu(im) is not None:
            return "menu"
        if eyes.black(im) or eyes.loading(im):
            return "black"
        if eyes.prompt(im):
            return "shrine"
        if eyes.health(im) is not None:
            return "field"
        return "?"

    # ---- steps -------------------------------------------------------------
    def rest(self):
        """From the shrine prompt or open shrine menu: Rest, then leave."""
        b = self.b
        if eyes.menu(b.img) is None:
            if not (eyes.prompt(b.img) and self.open_shrine()) and not self.home_in():
                raise Fail("shrine did not open")
        b.wait(0.35)
        self.say("shrine", "resting")
        for _ in range(12):
            row = eyes.menu(b.img)
            if row is None:
                raise Fail("shrine menu closed early")
            if row == "Rest":
                break
            b.press("UP", sec=0.1, after=0.15)
        else:
            raise Fail("Rest not selectable")
        b.press("A")
        if not b.until(eyes.black, 6):
            raise Fail("rest did not start")
        self.say("shrine", "enemies respawn")
        if not b.until(lambda im: not eyes.black(im) and eyes.menu(im) is not None, 25):
            raise Fail("rest did not finish")
        b.wait(0.25)
        self.say("shrine", "leaving")
        for _ in range(5):
            b.press("B", sec=0.12)
            if b.until(lambda im: eyes.menu(im) is None and eyes.prompt(im), 2.5):
                break
        else:
            raise Fail("menu did not close")

    def _go(self, f, name, limit, done, sprint=True):
        """Follow a route until done(img) is true. Sprints, steers, un-sticks."""
        b = self.b
        end, lost, last_jump, spun, chased, dots, off = time.monotonic() + limit, 0, 0.0, 0.0, 0, 0, 0
        self.steer = route.Steer()
        while time.monotonic() < end:
            im = b.img
            got = done(im)
            if got:
                b.hold()
                return got
            if self.died():
                raise Fail("death")
            if eyes.menu(im) is not None:
                return "menu"
            if name == "to shrine":
                chased = chased + 1 if eyes.lock(im) or any(e[1] < 500 and e[2] > 0.1 for e in eyes.enemies(im)) else 0
                if chased >= 4:
                    self.log("a wolf is still on us, fighting it")
                    chased = 0
                    self.fight()
                    f.at = None
                    end = max(end, time.monotonic() + 40)
                    continue
            if name == "to shrine":
                d = eyes.dot(im)
                if d and not (d[1] > 260 or (f.at and f.at[1] > 0.7 * len(f.tracks[f.at[0]]))):
                    d = None
                dots = dots + 1 if d else 0
                if dots >= 2:
                    return "marker"
            first = f.at is None
            hit = f.look(im)
            now = time.monotonic()
            if first and hit and not (hit[0] >= 12 and abs(hit[1]) < 190):
                hit = None
            if hit is None:
                lost += 1
                if f.at is not None and lost <= 7 and abs(off) < 60:       # short gap: keep going straight
                    b.hold(*(["LS"] if sprint else []), ls=f.tracks[f.at[0]][f.at[1]][1] if any(f.tracks[f.at[0]][f.at[1]][1]) else (0, -1))
                elif f.at is not None and lost <= 11:
                    b.hold()
                else:                                    # look around for a known view
                    if f.at is not None:
                        self.st.fails["lost the path"] += 1
                        self.log(f"{name}: lost the path near view {f.at}, looking around")
                        f.at = None
                    spun = spun or now
                    if now - spun > 16:
                        raise Fail("no known view found")
                    self.say(name, "looking around")
                    b.hold(rs=(self.steer.push(230), 0))
                b.tick()
                continue
            lost, spun = 0, 0.0
            n, dx, s, t, i = hit
            if name == "to shrine" and f.at:
                if f.left() <= 0:
                    b.hold()
                    return "end"
            if f.at is None:
                f.at = (t, i)
            ls = f.tracks[f.at[0]][f.at[1]][1]
            ls = ls if any(ls) else (0, -1)
            self.say(name, f"view {f.at[0]}:{f.at[1]}/{len(f.tracks[f.at[0]]) - 1} match {n} off {dx:+.0f}")
            run = sprint and abs(dx) < 90 and (name != "to shrine" or f.left() > 5)
            if self.b.n % 4 == 0 and abs(dx) < 170:
                self.trail.append((place.features(im), ls))
            off = dx
            if abs(dx) > (60 if name == "to wolves" and f.at[1] <= 5 else 170):
                ls = (0, 0)                              # turn first, rocks on both sides
                self.motion.clear()                      # standing on purpose is not being stuck
            if self.stuck() and now - last_jump > 1.6:
                last_jump = now
                self.st.fails["stuck, jumped free"] += 1
                self.log(f"{name}: stuck at view {f.at}, jumping")
                b.press("A", sec=0.12, ls=ls)
                side = 1 if int(now) % 2 else -1
                b.hold(ls=(side, -0.6))
                b.wait(0.5)
                continue
            b.hold(*(["LS"] if run else []), ls=ls, rs=(self.steer(dx), 0))
            b.tick()
        raise Fail(f"{name} took too long")

    def depart(self):
        """After a teleport: face the path while still landing, then pass the shrine on its left."""
        b, steer = self.b, route.Steer()
        self.say("to wolves", "turning to the path")
        end, ready, prompted, gone, off = time.monotonic() + 9, 0, False, 0, 999
        while time.monotonic() < end:
            im = b.img
            hit = self.out.look(im, everywhere=True)
            if hit and hit[0] >= 12 and abs(hit[1]) < 330:
                ready, off = ready + 1, hit[1]
                rs = steer(off, top=380)
            else:
                rs = steer.push(400) if not ready else 0.0
            if ready >= 2 and abs(off) < 120:
                # Input counts only once he has landed. The prompt vanishes when he is past the shrine.
                near = eyes.prompt(im) is not None
                prompted = prompted or near
                gone = gone + 1 if prompted and not near else 0
                if gone >= 2:
                    b.hold()
                    return
                b.hold("LS", ls=(-0.7, -0.7), rs=(rs, 0))
            else:
                b.hold(rs=(rs, 0))
            b.tick()
        b.hold()

    def go_out(self):
        self.out.at = None
        self.motion.clear()

        def there(im):
            if not self.out.at:
                return None
            done = self.out.at[1] / (len(self.out.tracks[self.out.at[0]]) - 1)
            if done > 0.45 and (eyes.lock(im) or any(e[1] < 500 for e in eyes.enemies(im))):
                return "enemy"
            if self.out.left() <= 1:
                return "end"
        return self._go(self.out, "to wolves", 25, there)

    def fight(self):
        """Attack whatever is locked on until both wolves have paid XP."""
        b, kills, fresh = self.b, 0, True
        t0 = seen = hit = time.monotonic()
        lock_try, beat, healed, misses, low = 0.0, False, 0.0, 0, 0
        sight = paid = t0
        engaged, looks, leave = False, 0, 0.0
        self.meter.cand = None
        while True:
            im, now = b.img, time.monotonic()
            hp = self.st.hp
            v = eyes.xp(im)
            mid = eyes.level_bar(im) if v is None else None
            got = self.meter.feed(v if mid is None else mid, fresh, mid is not None)
            if got:
                fresh = False
                got = min(got, WOLVES - kills)
                kills += got
                self.st.kills += got
                seen = hit = paid = now
                self.log(f"kill {kills}/{WOLVES} after {now - t0:.1f}s, health {hp or 0:.0%}, bar {self.meter.fill}")
            if kills >= WOLVES and (now - sight > 0.3 or now - paid > 3):
                b.hold()
                b.wait(0.5)       # let the Will drops fly in
                return kills
            if self.died():
                raise Fail("death")
            if self.where() in ("menu", "shrine") and now - t0 > 2:
                raise Fail("left the fight")
            lock = eyes.lock(im)
            foes = eyes.enemies(im)             # also low in the picture: a wolf right behind him
            if lock or foes:
                seen = sight = now
            if foes and any(e[2] < 0.95 for e in foes):
                hit, engaged = now, True
            if now - t0 > 60:
                raise Fail("fight took too long")
            # Nobody in sight after real blows: look for the other one, then leave,
            # whatever the counter says.
            # (Not before the first kill: the bar of a nearly dead wolf is too short to be seen.)
            if kills and now - seen > 0.8 and looks < 2 and not leave:
                looks += 1
                if self.find_other():
                    seen = sight = time.monotonic()
                else:
                    leave = time.monotonic() + 0.4      # one last look at the XP popup
                continue
            if (leave and now > leave and not (lock or foes)) or now - seen > (2.6 if kills or engaged else 7):
                b.hold()
                if not (kills or engaged):
                    raise Fail("no wolves found")
                self.log(f"nobody left to fight, {kills} kill(s) counted")
                return kills
            if now - hit > 8 and (lock or foes):      # swinging at air: step in again
                hit = now
                misses += 1
                self.st.fails["missed attacks"] += 1
                self.log("attacks do not land, stepping closer")
                b.hold("LS", ls=(0, -1))
                b.wait(0.7)
            low = low + 1 if hp is not None and hp < 0.45 else 0
            if low >= 6 and now - healed > 6:
                healed = now
                self.log(f"health {hp:.0%}, drinking")
                self.say("fight", "healing")
                b.press("B", sec=0.1, ls=(0, 1), after=0.35)
                b.press("RB", sec=0.15, after=1.0)
                continue
            if not lock and now - lock_try > 1.4 and now - seen > 0.5:
                lock_try = now
                b.press("RS", sec=0.1)
                continue
            self.say("fight", f"wolf {kills + 1}/{WOLVES}" + (" locked" if lock else "") + (f" enemy {foes[0][2]:.0%}" if foes else ""))
            beat = not beat
            # Forward without a target only briefly: the wolves stand where the route ends.
            b.hold(*(["X"] if beat else []), ls=(0, -1) if lock or foes or now - t0 < 4 else (0, 0))
            b.tick()

    def find_other(self):
        """A wolf shows no health bar until the game locks on to it: try ahead, then turn round and try there."""
        b = self.b
        self.say("fight", "looking for the other wolf")
        for turn in (False, True, False):
            if turn:
                b.hold(ls=(0, 1))
                b.wait(0.3)
            b.press("RS", sec=0.1)              # locks on, or swings the camera behind him
            if b.until(lambda im: eyes.lock(im) or eyes.enemies(im), 0.5):
                return True
        return False

    def go_back(self):
        self.back.at = None
        self.motion.clear()
        self.trail = []
        bad, t0 = sum(self.st.fails.values()), time.monotonic()
        for attempt in range(3):
            got = self._go(self.back, "to shrine", 60, lambda im: eyes.prompt(im), sprint=True)
            if got == "menu" or self.home_in():
                break
            self.log("shrine marker out of sight, following the route again")
            self.st.fails["shrine approach repeated"] += 1
            self.back.at = None
        else:
            raise Fail("shrine prompt not found")
        if sum(self.st.fails.values()) == bad and len(self.trail) >= 12:
            self.learn()
        return got

    MAX_TRACKS = 14

    def learn(self):
        """Keep a clean walk home as one more known way, if it started somewhere new."""
        if len(self.back.tracks) >= self.MAX_TRACKS:
            return
        start = self.trail[0][0]
        near = max((place.match(start, self.back.tracks[t][i][0])[0] for t, i in self.back._shortlist(start)), default=0)
        if near > 60:
            return
        route.append("back", self.trail)
        self.back.set(route.load("back"))
        self.log(f"learned a new way home ({len(self.trail)} views, {len(self.back.tracks)} ways known)")

    def open_shrine(self):
        """RT right now; true once the shrine menu is up."""
        b = self.b
        self.say("shrine", "opening")
        b.press("RT", sec=0.12)
        opened = lambda im: eyes.menu(im) is not None
        # The view changes at once when it worked; a prompt or marker still there means it did not.
        end = time.monotonic() + 5
        still = 0
        while time.monotonic() < end:
            im = b.tick()
            if opened(im):
                return True
            still = still + 1 if eyes.dot(im) or eyes.prompt(im) else 0
            if still >= 12:
                return False
        return False

    def home_in(self, limit=30):
        """Walk to the shrine marker until the prompt shows. Closed loop: the marker is kept centred."""
        b = self.b
        steer, side = route.Steer(), -1
        t0 = seen = time.monotonic()
        close = 0.0
        b.hold()
        while time.monotonic() - t0 < limit:
            im, now = b.img, time.monotonic()
            if eyes.menu(im) is not None:
                return True
            if eyes.prompt(im):             # small zone, delayed picture: use it immediately
                if self.open_shrine():
                    return True
                continue
            d = eyes.dot(im)
            if d is None:
                if now - seen > 7:
                    break
                if now - seen < 0.35:
                    b.hold()
                else:                       # out of view: turn towards where it was last
                    self.say("to shrine", "looking for the shrine marker")
                    b.hold(rs=(steer.push(260 * side), 0))
                b.tick()
                continue
            seen = now
            dx = (d[0] - 640) / 2
            side = 1 if dx > 0 else -1
            rs = (steer(dx), 0)
            if d[1] > 400 and abs(dx) < 130:
                close = close or now
            elif d[1] < 330:
                close = 0.0
            if close and now - close > 0.5:
                # Beside or behind it: circle round while facing it. Path side (right) first.
                way = 1 if (now - close) % 9 < 5.5 else -1
                self.say("to shrine", f"circling to the front, marker {dx:+.0f}")
                b.hold(ls=(0.6 * way, -0.1), rs=rs)
            else:
                self.say("to shrine", f"marker {dx:+.0f}, height {d[1]}")
                run = d[1] < 210 and abs(dx) < 60
                pace = -1 if d[1] < 300 else -0.55      # walk the last steps, do not run through the zone
                b.hold(*(["LS"] if run else []), ls=(0, pace) if abs(dx) < 110 else (0, 0), rs=rs)
            b.tick()
        b.hold()
        return False

    def look_round(self, only_prompt=False, side=1):
        """Turn the camera once around. -> "shrine", "field" or None. Moves nothing but the camera."""
        b, end = self.b, time.monotonic() + 8.5
        steer = route.Steer()
        while time.monotonic() < end:
            b.hold(rs=(steer.push(250 * side), 0))
            im = b.tick()
            w = self.where()
            if w in ("menu", "shrine"):
                b.hold()
                b.wait(0.4)                 # the picture lags: re-check after the camera stopped
                if self.where() in ("menu", "shrine"):
                    return "shrine"
            if eyes.dot(im):
                b.hold()
                return "field"
            if not only_prompt:
                h = self.back.look(im, everywhere=True) or self.out.look(im, everywhere=True)
                if h and h[0] >= 14:
                    b.hold()
                    return "field"
        b.hold()
        return None

    # ---- control -------------------------------------------------------------
    def confirm_pad(self):
        self.log("the Xbox asks for the controller, pressing A")
        self.b.press("A", sec=0.15, after=1.5)

    def settle(self, timeout=9):
        """Neutral input until the picture is something known; else Unknown."""
        b = self.b
        b.hold()
        end = time.monotonic() + timeout
        b.tick()
        while time.monotonic() < end:
            w = self.where()
            if w in ("menu", "shrine", "field"):
                return w
            if w == "black":
                b.wait(0.4)
                continue
            if w == "dialog":
                self.confirm_pad()
                end = time.monotonic() + timeout
                continue
            self.say("checking", "where am I?")
            w = self.look_round()        # the HUD hides itself when nothing happens
            if w:
                return w
        raise Unknown("picture not recognised")

    ready = False        # wolves alive and character at the shrine

    def prepare(self):
        """From an unknown start (or after a failure): fresh wolves, known spot."""
        w = self.settle()
        if w in ("menu", "shrine"):
            self.rest()
            return False
        return self.home()

    def home(self):
        """Fresh wolves and a known spot. -> True after a teleport.

        The talisman takes ~13 s and respawns enemies; walking plus Rest takes 23-30 s.
        """
        if self.no_talisman < 2 or self.st.cycles % 5 == 0:     # never give it up for good
            try:
                self.talisman()
                self.no_talisman = 0
                return True
            except Fail as e:
                self.no_talisman += 1
                self.st.fails[str(e)] += 1
                self.log(f"{e}, walking back instead")
        self.go_back()
        self.rest()
        return False

    no_talisman = 0

    def cycle(self):
        """One full loop from wherever we are."""
        t0 = time.monotonic()
        if not self.ready:
            self.ported = self.prepare()
        self.ready = False
        if self.ported:
            self.depart()
        self.go_out()
        t1 = time.monotonic()
        n = self.fight()
        t2 = time.monotonic()
        self.ported = self.home()
        self.ready = True
        self.st.cycles += 1
        now = time.monotonic()
        self.st.times.append(now - t0)
        self.log(f"cycle {self.st.cycles} done in {now - t0:.0f}s (out {t1 - t0:.0f}, fight {t2 - t1:.0f}, home {now - t2:.0f}), "
                 f"{n} kills, ~{self.st.xp} XP so far")

    def talisman(self):
        """Incense Trail Talisman in the lower item slot: back to the last shrine."""
        b = self.b
        self.say("recover", "using the talisman")
        self.log("using the Incense Trail Talisman to get back to the shrine")
        for _ in range(2):                  # a hit or a running swing swallows the first try
            b.hold("RT")
            b.wait(0.35)
            b.hold("RT", "DOWN")
            b.wait(0.2)
            b.hold("RT")
            b.wait(0.1)
            b.hold()
            if b.until(lambda im: eyes.black(im) or eyes.loading(im), 5.5):
                break
        else:
            raise Fail("talisman did not work")
        self.arrive()

    def arrive(self):
        """Wait through a loading screen until the world stands still again."""
        b = self.b
        self.say("recover", "loading")
        if not b.until(lambda im: not eyes.black(im) and not eyes.loading(im), 60):
            raise Unknown("loading never ended")
        self.motion.clear()

    def recover(self, why, row=1):
        """Bring the game back to a state the cycle can start from."""
        self.b.hold()
        if why == "death":
            self.st.deaths += 1
            self.say("recover", "died, waiting for the shrine")
            if not self.b.until(lambda im: eyes.loading(im) or eyes.black(im), 25):
                raise Unknown("death without a loading screen")
            self.arrive()
        # otherwise prepare() of the next cycle brings us home

    def run(self, notify, max_cycles=None):
        """Farm until stopped. Stopped / Lost pass through to the caller."""
        row = 0
        while max_cycles is None or self.st.cycles < max_cycles:
            try:
                self.cycle()
                row = 0
                continue
            except Fail as e:
                why = str(e)
            except Unknown as e:
                self.pause(notify, str(e))
                continue
            except (Stopped, Lost):
                raise
            except Exception as e:
                why = f"internal error: {type(e).__name__}"
                self.log(traceback.format_exc())
            row += 1
            self.st.fails[why] += 1
            self.log(f"FAILED: {why} (state {self.st.state}: {self.st.detail}, frame {self.b.n})")
            try:
                if row >= 5:
                    raise Unknown(f"{row} failures in a row, last: {why}")
                self.recover(why, row)
            except (Fail, Unknown) as e:
                self.st.fails[str(e)] += 1
                self.pause(notify, str(e))
                row = 0

    def pause(self, notify, why):
        """Hands off until the picture is something known for two seconds."""
        b = self.b
        b.hold()
        self.st.fails["safety pause"] += 1
        self.say("PAUSED", why)
        self.log(f"PAUSED: {why}")
        notify(f"Paused: {why}")
        t0, good, again = time.monotonic(), 0, time.monotonic() + 45
        while good < 4:
            b.wait(0.5)
            if self.where() == "dialog":
                self.confirm_pad()
            known = self.where() in ("menu", "shrine", "field")
            good = good + 1 if known and time.monotonic() - t0 > 8 else 0
            if not known and time.monotonic() > again and self.where() != "black":
                again = time.monotonic() + 180      # standing somewhere unknown: the talisman still works there
                try:
                    self.talisman()
                    break
                except (Fail, Unknown):
                    b.hold()
        self.st.paused += time.monotonic() - t0
        self.log("picture is known again, resuming")

"""Everything the bot reads from a 1280x720 frame. Pure functions, no state."""
from pathlib import Path

import cv2
import numpy as np

A = Path(__file__).resolve().parent.parent / "assets"
_g = lambda im: cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
_load = lambda n: _g(cv2.imread(str(A / n)))
PROMPT, TITLE, LOCK, PLUS, DOT, PAD = map(_load, ("prompt.png", "menu_title.png", "lock.png", "plus.png", "dot.png", "pad_dialog.png"))

ROWS = ("Rest", "Travel", "Self-Advance", "Craft Armor", "Brew", "Store", "Leave")
ROW_Y = [219, 257, 294, 331, 369, 406, 443]


def _find(gray, tpl, box, need):
    x0, y0, x1, y1 = box
    r = cv2.matchTemplate(gray[y0:y1, x0:x1], tpl, cv2.TM_CCOEFF_NORMED)
    _, v, _, (x, y) = cv2.minMaxLoc(r)
    if v < need:
        return None
    return x0 + x + tpl.shape[1] // 2, y0 + y + tpl.shape[0] // 2, float(v)


def prompt(img):
    """Screen position of "Offer Incense", or None."""
    return _find(_g(img), PROMPT, (150, 120, 1150, 700), 0.62)


def dot(img):
    """The small white marker the game floats over the shrine from ~15 m on, or None."""
    return _find(_g(img), DOT, (60, 90, 1220, 640), 0.86)


def menu(img):
    """None when no shrine menu is open, else the highlighted row name ("" if unsure)."""
    if not _find(_g(img[105:155, 60:300]), TITLE, (0, 0, 240, 50), 0.7):
        return None
    lum = [img[y - 8:y + 8, 200:270].mean() for y in ROW_Y]
    i = int(np.argmax(lum))
    return ROWS[i] if lum[i] > 150 else ""


def pad_dialog(img):
    """The Xbox asks "Press A to confirm the controller", as it does after every reconnect."""
    return _find(_g(img[190:270, 40:520]), PAD, (0, 0, 480, 80), 0.8)


def black(img):
    """True for a fade / loading picture (HUD corner excluded)."""
    return float(_g(img[40:600, 60:1100]).mean()) < 4.0


def loading(img):
    """Full loading screen: dark frame around a small painting and a hint text."""
    g = _g(img)
    rim = max(g[:, :50].mean(), g[620:690, 200:500].mean(), g[:, 1230:].mean())
    return float(rim) < 4.0 and not health(img)


def _run(row_mask):
    """Length of the filled part starting at the left edge, tolerant to noise."""
    idx = np.flatnonzero(~row_mask)
    n = 0
    for i in idx:                       # stop at the first gap of 4+ empty columns
        if not row_mask[i:i + 4].any():
            n = i
            break
    else:
        n = len(row_mask)
    return int(n)


def health(img):
    """Player health 0..1, or None when the HUD is hidden."""
    blue = img[669:672, 142:200].reshape(-1, 3).mean(0)
    if not (blue[0] > 148 and blue[0] - blue[2] > 60):   # dimmer = fading, not readable
        return None
    row = img[656:661, 140:268].astype(int)
    white = (row.min(2) > 150).mean(0) > 0.6
    return min(1.0, _run(white) / 127)


def stamina(img):
    row = img[678:681, 141:240].astype(int)
    ok = ((row[..., 2] > 130) & (row[..., 2] - row[..., 0] > 40)).mean(0) > 0.6
    return min(1.0, _run(ok) / 98)


def xp(img):
    """Fill of the XP bar in pixels (0..127) while the gain popup is shown, else None."""
    g = _g(img[46:76, 1106:1160])
    if not _find(g, PLUS, (0, 0, g.shape[1], g.shape[0]), 0.6):
        return None
    row = img[47:50, 1117:1244].astype(int)
    ok = ((row[..., 2] > 150) & (row[..., 1] > 120) & (row[..., 2] - row[..., 0] > 35)).mean(0) > 0.6
    return _run(ok)


def level_bar(img):
    """Like xp(), for the popup in the middle of the screen that a level-up brings. 126 = full."""
    if not _find(_g(img[46:78, 618:662]), PLUS, (0, 0, 44, 32), 0.5):
        return None
    row = img[47:50, 576:702].astype(int)          # flashes white first, so colour does not matter
    ok = ((row[..., 2] > 150) & (row[..., 1] > 120)).mean(0) > 0.6
    return _run(ok)


def lock(img):
    """Position of the lock-on marker, or None."""
    return _find(_g(img), LOCK, (100, 40, 1180, 640), 0.72)


def enemies(img):
    """Enemy health bars: list of (x_left, y, health 0..1), nearest to the centre first."""
    im = img[:600].astype(np.int16)
    b, g, r = im[..., 0], im[..., 1], im[..., 2]
    red = ((r > 118) & (r < 180) & (r - g > 52) & (np.abs(g - b) < 15)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(red, connectivity=4)
    out = []
    for x, y, w, h, area in st[1:]:
        if not (3 <= h <= 8 and 5 <= w <= 76 and area > 0.6 * w * h and w >= 1.2 * h and 5 < y < 590):
            continue
        seg = im[y + h // 2, x + 1:x + w - 1]
        up, dn = im[y - 3, x + 1:x + w - 1], im[y + h + 2, x + 1:x + w - 1]
        edge = min((seg - up)[:, 2].mean(), (seg - dn)[:, 2].mean())
        if edge > 18 and seg.std(0).max() < 11 and seg.std(0)[:2].max() < 9:
            out.append((int(x), int(y), round(min(1.0, w / 71), 2)))
    return sorted(out, key=lambda e: abs(e[0] + 36 - 640))

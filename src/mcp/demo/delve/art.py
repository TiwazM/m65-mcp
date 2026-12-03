"""art: DELVE's palette, the cave's back wall and the small pictures, all from code.

A cell's byte is its palette entry: the low 3 bits its material, the upper 5
the grain's own (a shade, a fuel, a life). Bytes that no cell can have are
free for the back wall and the pictures.

    python3 art.py [outdir]       out/art.png: the pictures enlarged, the palette, the back wall
"""
import os, sys
import numpy as np

EMPTY, ROCK, WOOD, SAND, WATER, OIL, FIRE, SMOKE = range(8)
NAMES = "empty rock wood sand water oil fire smoke".split()
ROCK_SHADES, DENSE, BEDROCK = 12, 12, 31        # rock: shades 0-11, dense rock 12-15, the frame 31
FUEL_LO, FUEL_HI = 3, 5                       # wood's five bits as the scene has them: its fuel
LIFE, THICK = 24, 15                            # a fire's life, a smoke's most
W, H = 320, 200


def _mix(a, b, t):
    return np.asarray(a, float) + (np.asarray(b, float) - np.asarray(a, float)) * t


def cell_colour(b):
    m, v = b & 7, b >> 3
    if m == EMPTY:
        return None
    if m == ROCK:
        if v == BEDROCK:
            return (30, 28, 38)
        if v >= DENSE:
            return _mix((48, 52, 68), (66, 72, 92), (v - DENSE) / 3)
        return _mix((60, 48, 40), (98, 80, 64), ((v * 7) % ROCK_SHADES) / (ROCK_SHADES - 1))
    if m == WOOD:
        t = min(v, FUEL_HI) / FUEL_HI
        return _mix((40, 24, 16), (150, 98, 52), t ** 0.7)
    if m == SAND:
        return _mix((196, 160, 90), (236, 206, 130), (v % 8) / 7)
    if m == WATER:
        return _mix((40, 96, 210), (200, 220, 245), v / 31)
    if m == OIL:
        return _mix((70, 52, 30), (108, 82, 46), (v % 8) / 7)
    if m == FIRE:
        t = min(v, LIFE) / LIFE
        return _mix((150, 24, 8), (255, 236, 140), t) if t > 0.3 else _mix((90, 20, 10), (190, 50, 12), t / 0.3)
    if m == SMOKE:
        t = min(v, THICK) / THICK
        return _mix((40, 40, 48), (130, 128, 134), t)


def used():
    """the bytes a cell can have"""
    u = set()
    for v in list(range(DENSE + 4)) + [BEDROCK]:
        u.add(ROCK | v << 3)
    for m, n in ((WOOD, FUEL_HI + 1), (SAND, 8), (WATER, 32), (OIL, 8), (FIRE, LIFE + 1), (SMOKE, THICK + 1)):
        for v in range(n):
            u.add(m | v << 3)
    u.add(0)
    return u


USED = used()
FREE = [b for b in range(1, 255) if b not in USED]     # (0: nothing is drawn; 255: the colour RAM's)
BG_BYTES = [b for b in FREE if b & 7 == EMPTY][:24]     # the back wall's 24 shades
PIC_BYTES = [b for b in FREE if b not in BG_BYTES]

# the pictures' colours: a name, an RGB
COLOURS = [("ink", (14, 12, 20)), ("cloak", (40, 150, 140)), ("cloak_d", (22, 92, 94)), ("cloak_l", (90, 200, 180)),
           ("scarf", (236, 120, 40)), ("skin", (236, 196, 150)), ("eye", (30, 20, 30)), ("boot", (70, 46, 34)),
           ("staff", (140, 96, 50)), ("glow", (255, 250, 200)),
           ("spark", (150, 230, 255)), ("spark_l", (230, 250, 255)), ("spark_d", (60, 140, 230)),
           ("ball", (255, 170, 40)), ("ball_l", (255, 240, 160)), ("ball_d", (220, 70, 20)),
           ("crate", (170, 120, 60)), ("crate_d", (110, 72, 36)),
           ("barrel", (190, 40, 40)), ("barrel_d", (110, 20, 24)), ("barrel_band", (220, 200, 80)),
           ("jelly", (80, 200, 90)), ("jelly_d", (30, 120, 50)), ("jelly_l", (170, 245, 160)), ("white", (250, 250, 250)),
           ("hud", (200, 200, 210)), ("hud_d", (70, 70, 84)), ("health", (230, 50, 60)), ("health_d", (80, 20, 30)),
           ("water_i", (70, 140, 240))]
C = {name: PIC_BYTES[i] for i, (name, _) in enumerate(COLOURS)}


def palette():
    pal = np.zeros((256, 3), np.float64)
    for b in USED:
        c = cell_colour(b)
        if c is not None:
            pal[b] = c
    for i, b in enumerate(BG_BYTES):                      # the back wall: dark, a little blue
        pal[b] = _mix((10, 9, 16), (46, 40, 50), i / (len(BG_BYTES) - 1))
    for name, rgb in COLOURS:
        pal[C[name]] = rgb
    pal[0] = (8, 8, 12)
    return np.clip(np.round(pal), 0, 255).astype(np.uint8)


PAL = palette()


# ---------------------------------------------------------------- the back wall
def noise(w, h, cell, seed):
    rng = np.random.default_rng(seed)
    gw, gh = w // cell + 2, h // cell + 2
    g = rng.random((gh, gw))
    y, x = np.mgrid[0:h, 0:w] / cell
    x0, y0 = x.astype(int), y.astype(int)
    fx, fy = x - x0, y - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = g[y0, x0] * (1 - fx) + g[y0, x0 + 1] * fx
    b = g[y0 + 1, x0] * (1 - fx) + g[y0 + 1, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def background():
    """the cave's back wall, 320 x 200 bytes: what shows where a cell is empty"""
    n = 0.55 * noise(W, H, 24, 11) + 0.3 * noise(W, H, 8, 12) + 0.15 * noise(W, H, 3, 13)
    y = np.arange(H)[:, None] / H
    n = n * (0.75 + 0.25 * np.cos((y - 0.45) * 2.2))            # lighter toward the middle rows
    seams = np.abs(np.sin(n * 18.0)) < 0.08                     # strata
    n = np.where(seams, n * 0.6, n)
    k = np.clip((n - n.min()) / (n.max() - n.min()) * (len(BG_BYTES) - 1), 0, len(BG_BYTES) - 1).astype(int)
    return np.asarray(BG_BYTES, np.uint8)[k]


# ---------------------------------------------------------------- the pictures
_KEY = {"K": "ink", "T": "cloak", "t": "cloak_d", "L": "cloak_l", "O": "scarf", "S": "skin", "E": "eye", "B": "boot",
        "s": "spark", "l": "spark_l", "d": "spark_d", "b": "ball", "y": "ball_l", "r": "ball_d",
        "G": "glow", "w": "white", "h": "hud", "H": "hud_d", "R": "health", "J": "jelly", "j": "jelly_d",
        "i": "water_i"}


def pic(rows):
    rows = [r for r in rows.strip("\n").split("\n")]
    w = max(len(r) for r in rows)
    a = np.zeros((len(rows), w), np.uint8)
    for y, r in enumerate(rows):
        for x, ch in enumerate(r):
            if ch not in ". ":
                a[y, x] = C[_KEY[ch]]
    return a


# The explorer, looking right, its feet's middle at column 4 of the bottom row: a wanderer in a
# teal hooded cloak and an orange scarf. (Its staff is a line the 45GS02 draws, toward where it aims.)
_HEAD = """
...KKK..
..KTTTK.
.KTLTTTK
.KTSSESK
.KTSSSSK
..KOOOOK
"""
PLAYER = {
    "stand": pic(_HEAD + """
.KTTOTTK
KTLTTTtK
KTLTTTtK
.KTtTtK.
.KtK.tK.
.KBK.BK.
"""),
    "walk1": pic(_HEAD + """
.KTTOTTK
KTLTTTtK
KTLTTTtK
.KTtTtK.
KtK..KtK
KBK...KB
"""),
    "walk2": pic(_HEAD + """
.KTTOTTK
KTLTTTtK
KTLTTTtK
.KTtTtK.
..KttK..
..KBBK..
"""),
    "jump": pic(_HEAD + """
KTTTOTTK
KLTTTTtK
.KTTTtK.
.KtTtK..
KtKKtK..
KB..KB..
"""),
}
PLAYER_FRAMES = ("stand", "walk1", "walk2", "jump")
PLAYER_DX, PLAYER_DY = -4, -11

BOLTS = {
    "spark": pic("""
.l.
lsl
.d.
"""),
    "ball": pic("""
.y.
ybr
.r.
"""),
}

ICONS = {                                       # the spells, for the corner: dig, fire, water
    "dig": pic("""
HHHHHHHH
H......H
H..ll..H
H.lssl.H
H.lssd.H
H..dd..H
H......H
HHHHHHHH
"""),
    "fire": pic("""
HHHHHHHH
H...y..H
H..yy..H
H.ybby.H
H.bbbr.H
H..rr..H
H......H
HHHHHHHH
"""),
    "water": pic("""
HHHHHHHH
H...i..H
H...i..H
H..iii.H
H.iiiii.
H.iiiiiH
H..iii.H
HHHHHHHH
"""),
}
SEL_FRAME = "hud"


def sheet(out):
    from stage0 import png                                          # noqa
    big = lambda a, k=6: np.kron(PAL[a], np.ones((k, k, 1), np.uint8))
    pics = [PLAYER[f] for f in PLAYER_FRAMES] + list(BOLTS.values()) + list(ICONS.values())
    hh = max(p.shape[0] for p in pics) * 6
    row = np.concatenate([np.pad(big(p), ((0, hh - p.shape[0] * 6), (0, 6), (0, 0))) for p in pics], 1)
    swatch = np.kron(PAL.reshape(8, 32, 3).transpose(1, 0, 2), np.ones((8, 8, 1), np.uint8))
    bg = np.kron(PAL[background()], np.ones((2, 2, 1), np.uint8))
    w = max(row.shape[1], swatch.shape[1], bg.shape[1])
    pad = lambda a: np.pad(a, ((0, 4), (0, w - a.shape[1]), (0, 0)))
    png(os.path.join(out, "art.png"), np.concatenate([pad(row), pad(swatch), pad(bg)], 0))


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "..", "mcp4"))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "out")
    os.makedirs(out, exist_ok=True)
    sheet(out)
    print("free bytes %d: back wall %d, pictures %d (used %d)" % (len(FREE), len(BG_BYTES), len(PIC_BYTES), len(COLOURS)))

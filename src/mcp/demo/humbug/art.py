"""art: the HUMBUG demo's pictures, drawn here: the room behind the cells,
the creature, the ornaments, the star, the candle, and the palette they
share with the cells.

A cell's byte is its colour: its material in the low three bits, its five
bits above. The bytes no cell can have are the pictures' colours.

    python3 art.py [outdir]         out/art.png: everything, enlarged
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
from stage0 import np, png                                          # noqa: E402

EMPTY, DECOR, ASH, NEEDLE, WOOD, HOT, FIRE, SMOKE = range(8)      # (HOT: wood that glows)
LIFE, THICK, GLOW, HEAT = 24, 15, 31, 12
GREENS = 10                             # a needle's five bits: its green, 0 to 9
NDECOR = 15                             # the scene's own colours: DECOR's five bits 0 to 14
CHAR = (24, 18, 20)                     # burnt wood
WALL = (44, 34, 66)                     # the room's wall: colour 0, what an empty cell shows

# ---------------------------------------------------------------- the palette
DECORS = [(124, 84, 50), (150, 104, 62), (92, 62, 38),              # 0-2 the floor: a board, its edge, a gap
          (30, 24, 44), (170, 174, 186),                            # 3 the ring of walls, 4 (not used)
          (170, 52, 44), (214, 180, 70),                            # 5 the pot, 6 its rim
          (196, 44, 52), (48, 96, 190), (240, 214, 90), (40, 150, 90),   # 7-10 presents and ribbons
          (160, 130, 60), (200, 170, 80), (236, 226, 200),          # 11, 12 the candle's holder, 13 its wax
          (66, 44, 30)]                                             # 14 the tree's stump


def lerp(a, b, t):
    return np.array(a, np.float32) + (np.array(b, np.float32) - np.array(a, np.float32)) * t


def cell_rgb(b):
    """a cell's colour, or None for a byte no cell has"""
    m, v = b & 7, b >> 3
    if m == EMPTY:
        return WALL if v == 0 else None
    if m == DECOR:
        return DECORS[v] if v < NDECOR else None
    if m == ASH:                                                    # an ember, from grey to glowing
        return lerp((96, 92, 96), (255, 170, 60), (v / GLOW) ** 1.5) + ((v * 7) % 5 - 2) * 3
    if m == NEEDLE:
        return lerp((18, 92, 44), (52, 150, 66), v / (GREENS - 1)) if v < GREENS else None      # each cell its own green
    if m == WOOD:
        return lerp(CHAR, (118, 80, 46), v / 31)                    # bark, charring to black
    if m == HOT:                                                    # glowing wood, cooling to black
        return lerp((70, 20, 14), (255, 150, 50), v / HEAT) if v <= HEAT else None
    if m == FIRE:
        return lerp((170, 30, 12), (255, 236, 130), v / LIFE) if v <= LIFE else None
    if m == SMOKE:
        return lerp((70, 62, 86), (176, 172, 184), v / THICK) if v <= THICK else None


ART = dict(                                                          # the pictures' colours, by name
    wall2=(52, 40, 78), wall3=(62, 46, 90), rail=(120, 86, 60), rail2=(86, 60, 44),
    panel=(70, 48, 44), panel2=(56, 38, 38), panel3=(84, 58, 50),
    frame=(150, 112, 76), frame2=(104, 76, 54), sky1=(14, 20, 52), sky2=(22, 32, 76), sky3=(34, 48, 104),
    moon=(244, 240, 206), moon2=(206, 204, 180), snow=(226, 234, 248), snow2=(168, 184, 220), star=(190, 200, 240),
    wreath=(30, 110, 56), wreath2=(20, 78, 44), bow=(210, 40, 48),
    out=(10, 26, 14), g1=(150, 214, 70), g2=(96, 172, 50), g3=(50, 118, 40),
    eye=(250, 226, 60), black=(12, 10, 16), white=(248, 248, 240), mouth=(120, 16, 30),
    scarf=(150, 70, 190), scarf2=(104, 44, 140),
    hi=(255, 255, 255), cap=(200, 190, 150),
    red1=(255, 120, 110), red2=(214, 36, 44), red3=(132, 16, 30),
    gold1=(255, 236, 140), gold2=(232, 180, 44), gold3=(150, 104, 20),
    blue1=(140, 190, 255), blue2=(50, 104, 226), blue3=(24, 52, 140),
    silv1=(244, 246, 250), silv2=(176, 184, 200), silv3=(100, 108, 130),
    pink1=(255, 170, 230), pink2=(220, 70, 180), pink3=(130, 30, 110),
    wax1=(250, 242, 220), wax2=(214, 200, 170), wick=(60, 50, 44))


def build_palette():
    pal = np.zeros((256, 3), np.float32)
    free = []
    for b in range(256):
        c = cell_rgb(b)
        if c is None or b == 255:
            free.append(b)
        else:
            pal[b] = c
    free = [b for b in free if b != 255]
    assert len(ART) <= len(free), (len(ART), len(free))
    idx = {}
    for name, b in zip(ART, free):
        idx[name] = b
        pal[b] = ART[name]
    pal[255] = pal[254]
    return np.clip(pal, 0, 255).astype(np.uint8), idx


PAL, IDX = build_palette()


# ---------------------------------------------------------------- drawing
def canvas(w, h):
    yy, xx = np.mgrid[0:h, 0:w]
    return np.zeros((h, w), np.uint8), xx + 0.5, yy + 0.5


def ell(xx, yy, cx, cy, rx, ry):
    return ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1


def seg(xx, yy, x0, y0, x1, y1, w):
    """a line of width w with round ends"""
    dx, dy = x1 - x0, y1 - y0
    t = np.clip(((xx - x0) * dx + (yy - y0) * dy) / max(dx * dx + dy * dy, 1e-6), 0, 1)
    return (xx - x0 - t * dx) ** 2 + (yy - y0 - t * dy) ** 2 <= (w / 2) ** 2


def poly(xx, yy, pts):
    inside = np.zeros(xx.shape, bool)
    n = len(pts)
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        if y0 == y1:
            continue
        cross = ((y0 > yy) != (y1 > yy)) & (xx < (x1 - x0) * (yy - y0) / (y1 - y0) + x0)
        inside ^= cross
    return inside


def shade(img, mask, xx, yy, cx, cy, rx, ry, tones):
    """a round thing lit from the upper left: three of the palette's colours"""
    s = -((xx - cx) / rx * 0.6 + (yy - cy) / ry * 0.8)
    img[mask & (s > 0.38)] = IDX[tones[0]]
    img[mask & (s <= 0.38) & (s >= -0.42)] = IDX[tones[1]]
    img[mask & (s < -0.42)] = IDX[tones[2]]


def outline(img, name="out"):
    solid = img != 0
    near = np.zeros_like(solid)
    near[1:, :] |= solid[:-1, :]
    near[:-1, :] |= solid[1:, :]
    near[:, 1:] |= solid[:, :-1]
    near[:, :-1] |= solid[:, 1:]
    img[near & ~solid] = IDX[name]
    return img


# ---------------------------------------------------------------- the room
BGW, BGH = 320, 200


def background():
    img, xx, yy = canvas(BGW, BGH)
    I = IDX
    for x in range(BGW):                                            # the wallpaper: stripes, and a diamond between them
        if x % 16 in (0, 1):
            img[:, x] = I["wall2"]
    for cx in range(8, BGW, 16):
        for cy in range(12, 140, 24):
            d = np.abs(xx - cx - 0.5) + np.abs(yy - cy - 0.5 - (12 if (cx // 16) % 2 else 0))
            img[d <= 2.5] = I["wall3"]
    img[138:142, :] = I["rail"]                                     # the rail, and the panels under it
    img[142:143, :] = I["rail2"]
    img[143:, :] = I["panel"]
    for x0 in range(4, BGW, 40):
        img[148:176, x0:x0 + 32] = I["panel2"]
        img[148:149, x0:x0 + 32] = I["panel3"]
        img[148:176, x0 + 31:x0 + 32] = I["panel3"]
    # the window: a night with a moon, snow on the hills and in the air
    wx0, wy0, wx1, wy1 = 22, 26, 106, 114
    img[wy0 - 4:wy1 + 4, wx0 - 4:wx1 + 4] = I["frame"]
    img[wy0 - 1:wy1 + 1, wx0 - 1:wx1 + 1] = I["frame2"]
    for y in range(wy0, wy1):
        img[y, wx0:wx1] = I["sky1"] if y < wy0 + 30 else I["sky2"] if y < wy0 + 58 else I["sky3"]
    win = (xx > wx0) & (xx < wx1) & (yy > wy0) & (yy < wy1)
    rng = np.random.default_rng(12)
    for _ in range(26):
        x, y = int(rng.integers(wx0 + 2, wx1 - 2)), int(rng.integers(wy0 + 2, wy0 + 50))
        img[y, x] = I["star"]
    moon = ell(xx, yy, 86, 46, 9, 9)
    img[moon & win] = I["moon"]
    img[ell(xx, yy, 89, 44, 3, 3) & win] = I["moon2"]
    img[ell(xx, yy, 83, 50, 2, 2) & win] = I["moon2"]
    hill = (yy > 100 - 9 * np.cos((xx - 40) / 22.0)) & win
    img[hill] = I["snow2"]
    hill = (yy > 106 - 6 * np.cos((xx - 82) / 17.0)) & win
    img[hill] = I["snow"]
    for _ in range(46):
        x, y = int(rng.integers(wx0 + 1, wx1 - 1)), int(rng.integers(wy0 + 1, wy1 - 10))
        if not moon[y, x]:
            img[y, x] = I["snow"]
    img[wy0:wy1, 63:66] = I["frame"]                                # its cross
    img[68:71, wx0:wx1] = I["frame"]
    img[wy1 + 4:wy1 + 8, wx0 - 8:wx1 + 8] = I["rail"]               # and its sill
    img[wy1 + 8:wy1 + 9, wx0 - 8:wx1 + 8] = I["rail2"]
    # a wreath on the wall to the right
    ring = ell(xx, yy, 296, 62, 15, 15) & ~ell(xx, yy, 296, 62, 8, 8)
    img[ring] = I["wreath"]
    img[ring & (((xx * 3 + yy * 5).astype(int) % 7) < 2)] = I["wreath2"]
    for a in range(0, 360, 45):
        bx, by = 296 + 11.5 * np.cos(np.radians(a + 20)), 62 + 11.5 * np.sin(np.radians(a + 20))
        img[ell(xx, yy, bx, by, 1.6, 1.6)] = I["red2"]
    img[poly(xx, yy, [(296, 76), (287, 72), (287, 81)])] = I["bow"]
    img[poly(xx, yy, [(296, 76), (305, 72), (305, 81)])] = I["bow"]
    img[ell(xx, yy, 296, 76.5, 2, 2)] = I["red3"]
    return img


# ---------------------------------------------------------------- the small things
def from_text(rows, key):
    return np.array([[IDX[key[c]] if c in key else 0 for c in row] for row in rows], np.uint8)


def ball(tone):
    rows = ["...c...",
            "..lll..",
            ".lhlmm.",
            "lhllmmd",
            "lllmmmd",
            "lmmmmdd",
            ".mmmdd.",
            "..ddd.."]
    return from_text(rows, dict(c="cap", h="hi", l=tone + "1", m=tone + "2", d=tone + "3"))


def crop(img, ax, ay):
    """a picture cut to what is in it, and the way from the pixel (ax, ay) of the uncut one to its corner"""
    ys, xs = np.nonzero(img)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    return img[y0:y1 + 1, x0:x1 + 1].copy(), int(x0 - ax), int(y0 - ay)


def turned(k, n, period=360.0):
    """the direction a stick's other end lies in for its picture k of n: straight down for 0,
    then clockwise on the screen; (dx, dy), y downward"""
    a = np.radians(90 + period * k / n)
    return float(np.cos(a)), float(np.sin(a))


def stick_table(n, period=360.0):
    """which picture for a stick whose other end is (dx, dy) pixels from its first, both -16 to 15:
    32 x 32 bytes, [dy + 16][dx + 16]"""
    t = np.zeros((32, 32), np.uint8)
    for dy in range(-16, 16):
        for dx in range(-16, 16):
            if dx or dy:
                a = (np.degrees(np.arctan2(dy, dx)) - 90) % period
                t[dy + 16, dx + 16] = int(round(a / (period / n))) % n
    return t


STAR_N, CANDLE_N, CANE_N = 6, 8, 16     # pictures of each: the star looks the same every 72 degrees
CANDLE_LEN, CANE_LEN = 22, 10           # pixels


def star(k=0):
    """the star, turned with its stick: picture k of STAR_N. Its middle on the particle"""
    img, xx, yy = canvas(17, 17)
    c, turn = 8.5, np.radians(72.0 * k / STAR_N)
    pts = []
    for i in range(10):
        r = 6.2 if i % 2 == 0 else 2.6
        a = np.radians(-90 + 36 * i) + turn
        pts.append((c + r * np.cos(a), c + r * np.sin(a)))
    m = poly(xx, yy, pts)
    img[m] = IDX["gold2"]
    img[m & ell(xx, yy, c, c, 2.6, 2.6)] = IDX["gold1"]
    img[m & ell(xx, yy, c - 0.7, c - 0.7, 1.2, 1.2)] = IDX["hi"]
    return crop(outline(img, "gold3"), 8, 8)


def candle(k):
    """the candle, a stick from its flame's end (where the particle is) to its foot: picture k of
    CANDLE_N"""
    img, xx, yy = canvas(53, 53)
    c = 26.5
    dx, dy = turned(k, CANDLE_N)
    m = seg(xx, yy, c, c, c + (CANDLE_LEN - 1) * dx, c + (CANDLE_LEN - 1) * dy, 4.2)
    img[m] = IDX["wax2"]
    lx, ly = (-0.7, -0.7) if abs(dx + dy) > 0.1 else (-0.7, 0.7)   # lit from the upper left, along its length
    px_, py_ = -dy, dx                                              # across it
    if px_ * lx + py_ * ly < 0:
        px_, py_ = -px_, -py_
    img[m & ((xx - c) * px_ + (yy - c) * py_ > 0.2)] = IDX["wax1"]
    img[ell(xx, yy, c, c, 1.3, 1.3)] = IDX["wick"]
    return crop(img, 26, 26)


def cane(k):
    """a candy cane, a stick from its crook (where its first particle is) to its foot: picture k of
    CANE_N"""
    img, xx, yy = canvas(41, 41)
    c = 20.5
    dx, dy = turned(k, CANE_N)
    qx, qy = dy, -dx                                                # across: the crook's side
    m = seg(xx, yy, c, c, c + CANE_LEN * dx, c + CANE_LEN * dy, 3.0)
    m |= seg(xx, yy, c, c, c + 3.4 * qx, c + 3.4 * qy, 3.0)
    m |= seg(xx, yy, c + 3.4 * qx, c + 3.4 * qy, c + 3.4 * qx + 3.2 * dx, c + 3.4 * qy + 3.2 * dy, 3.0)
    stripe = np.floor(((xx - c) * (dx + qx) + (yy - c) * (dy + qy)) / 2.3).astype(int) % 2 == 0
    img[m & stripe] = IDX["red2"]
    img[m & ~stripe] = IDX["white"]
    return crop(outline(img, "red3"), 20, 20)


def bulb(tone, bright):
    rows = [".l.", "lhl", ".l."] if bright else [".d.", "dmd", ".d."]
    return from_text(rows, dict(h="hi", l=tone + "1", m=tone + "2", d=tone + "3"))


# ---------------------------------------------------------------- the creature
CW_, CH_ = 40, 48


def creature(pose):
    """the Humbug, looking right. pose: walk1, walk2, kick, cheer1, cheer2"""
    img, xx, yy = canvas(CW_, CH_)
    I = IDX
    lean = -2 if pose == "kick" else 0                              # it leans back for the kick
    up = 1 if pose == "walk2" else 0
    bx, by = 19 + lean, 32 - up
    hx, hy = 21 + lean * 2, 14 - up

    def limb(x0, y0, x1, y1, w=3.4, tone="g3"):
        img[seg(xx, yy, x0, y0, x1, y1, w)] = I[tone]

    def foot(x, y, big=False):
        m = ell(xx, yy, x + 2.5, y, 5.5 if big else 4.5, 2.4)
        shade(img, m, xx, yy, x + 2.5, y, 5, 2.4, ("g2", "g3", "g3"))

    def hand(x, y):
        m = ell(xx, yy, x, y, 2.6, 2.6)
        shade(img, m, xx, yy, x, y, 2.6, 2.6, ("g1", "g2", "g3"))

    # the leg and arm behind
    if pose == "walk1":
        limb(bx - 3, by + 8, bx - 8, 44); foot(bx - 11, 45.2)
        limb(bx + 6, by - 5, bx + 12, by + 3)
        hand(bx + 13, by + 4)
    elif pose == "walk2":
        limb(bx - 3, by + 8, bx + 1, 44); foot(bx - 1, 45.2)
        limb(bx + 6, by - 5, bx + 8, by + 5)
        hand(bx + 8, by + 6)
    elif pose == "kick":
        limb(bx - 2, by + 8, bx - 3, 44, 3.8); foot(bx - 5, 45.2)
        limb(bx - 6, by - 5, bx - 13, by - 12)
        hand(bx - 14, by - 13)
    else:
        limb(bx - 4, by + 8, bx - 7, 44); foot(bx - 10, 45.2)
    # the scarf's end, behind
    img[seg(xx, yy, bx - 7, 25 - up, bx - 12, 34 - up, 3.6)] = I["scarf2"]
    # the body: a pear
    m = ell(xx, yy, bx, by, 9.5, 10.5)
    shade(img, m, xx, yy, bx, by, 9.5, 10.5, ("g1", "g2", "g3"))
    img[ell(xx, yy, bx + 2, by + 2, 5.5, 6.5)] = I["g1"]            # a pale belly
    # the ears, the head, a tuft
    for tip, base in (((hx - 16, hy - 9), ((hx - 10, hy - 2), (hx - 6, hy - 7))), ((hx + 16, hy - 10), ((hx + 10, hy - 3), (hx + 5, hy - 8)))):
        img[poly(xx, yy, [tip, base[0], base[1]])] = I["g3"]
    m = ell(xx, yy, hx, hy, 11.5, 10)
    shade(img, m, xx, yy, hx, hy, 11.5, 10, ("g1", "g2", "g3"))
    for dx, top in ((-2, -6), (0, -8), (2, -6)):
        img[seg(xx, yy, hx + dx, hy - 9, hx + dx * 2, hy - 9 + top * 0.6, 1.4)] = I["g3"]
    # the face
    for ex in (hx - 2, hx + 6):
        img[ell(xx, yy, ex, hy - 2, 2.9, 2.5)] = I["eye"]
        img[ell(xx, yy, ex + 1.2, hy - 1.6, 1.1, 1.3)] = I["black"]
    img[seg(xx, yy, hx - 6, hy - 7, hx + 0.5, hy - 4.6, 1.3)] = I["out"]       # brows that meet
    img[seg(xx, yy, hx + 9.5, hy - 7, hx + 3.5, hy - 4.6, 1.3)] = I["out"]
    wide = pose.startswith("cheer") or pose == "kick"
    mouth = ell(xx, yy, hx + 2, hy + (3.4 if wide else 3.8), 7.6, 4.4 if wide else 3.0) & (yy > hy + 2.4)
    img[mouth] = I["mouth"]
    img[mouth & (yy < hy + 4.3) & ((xx.astype(int) + 1) % 3 != 0)] = I["white"]     # teeth
    # the scarf
    img[ell(xx, yy, bx + 1, 24.6 - up, 9, 2.6)] = I["scarf"]
    img[ell(xx, yy, bx + 1, 25.6 - up, 9, 1.6) & (yy > 25.2 - up)] = I["scarf2"]
    # the leg and arm in front
    if pose == "walk1":
        limb(bx + 3, by + 8, bx + 8, 44, tone="g2"); foot(bx + 7, 45.2)
        limb(bx - 6, by - 5, bx - 11, by + 4, tone="g2")
        hand(bx - 12, by + 5)
    elif pose == "walk2":
        limb(bx + 3, by + 8, bx - 2, 44, tone="g2"); foot(bx - 5, 45.2)
        limb(bx - 6, by - 5, bx - 5, by + 6, tone="g2")
        hand(bx - 5, by + 7)
    elif pose == "kick":
        limb(bx + 4, by + 7, bx + 13, by + 5, 4.2, "g2")            # the leg straight out
        limb(bx + 13, by + 5, bx + 17, by + 4, 4.0, "g2")
        foot(bx + 16, by + 3.5, big=True)
        limb(bx + 6, by - 5, bx + 13, by - 11, tone="g2")
        hand(bx + 14, by - 12)
    else:
        hi = 0 if pose == "cheer1" else 2
        limb(bx + 4, by + 8, bx + 8, 44, tone="g2"); foot(bx + 7, 45.2)
        limb(bx - 7, by - 5, bx - 14, by - 15 - hi, tone="g2")      # both arms up
        hand(bx - 15, by - 16 - hi)
        limb(bx + 8, by - 5, bx + 16, by - 15 - hi, tone="g2")
        hand(bx + 17, by - 16 - hi)
    return outline(img)


POSES = ("walk1", "walk2", "kick", "cheer1", "cheer2")
BULBS = ("gold", "red", "blue", "pink")


def sprites():
    """every picture a job draws: (name, picture, dx, dy): dx, dy from the place it is drawn at"""
    out = []
    for p in POSES:
        out.append((p, creature(p), 0, 0))
    for tone in ("red", "gold", "blue", "silv", "pink"):
        b = ball(tone)
        out.append(("ball_" + tone, b, -3, -7))                     # its foot on the particle's place
    for name, f, n in (("star", star, STAR_N), ("candle", candle, CANDLE_N), ("cane", cane, CANE_N)):
        for k in range(n):                                          # the sticks, each turned n ways
            img, dx, dy = f(k)
            out.append(("%s%d" % (name, k), img, dx, dy))
    for tone in BULBS:                                              # the garland's lights: bright, dim
        for bright in (1, 0):
            out.append(("bulb_%s%d" % (tone, bright), bulb(tone, bright), -1, -1))
    return out


# ---------------------------------------------------------------- the banner's letters
FONT = {
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#.#.#", "#..##", "#...#", "#...#"],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    " ": ["....."] * 7,
}


def banner(text, scale=2):
    rows = [""] * 7
    for ch in text:
        for r in range(7):
            rows[r] += FONT[ch][r] + "."
    a = np.array([[c == "#" for c in row] for row in rows])
    a = np.kron(a, np.ones((scale, scale), bool))
    img = np.zeros((a.shape[0] + 3, a.shape[1] + 3), np.uint8)
    img[2:-1, 2:-1][a] = IDX["red3"]                                # its shadow,
    img[1:-2, 1:-2][a] = IDX["gold1"]                               # and the letters
    return outline(img, "black")


def rgb_of(img, scale=1, back=WALL):
    rgb = PAL[img].copy()
    return np.kron(rgb, np.ones((scale, scale, 1), np.uint8))


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    sp = sprites()
    print("the palette: %d colours for the pictures, %d bytes free" % (len(ART), sum(cell_rgb(b) is None for b in range(255)) - len(ART)))
    sheet = np.zeros((56, sum(i.shape[1] + 2 for _, i, _, _ in sp) + 4, 3), np.uint8) + np.array((90, 70, 110), np.uint8)
    x = 2
    for name, img, _, _ in sp:
        h, w = img.shape
        rgb = PAL[img]
        cut = sheet[4:4 + h, x:x + w]
        cut[img != 0] = rgb[img != 0]
        x += w + 2
    png(os.path.join(out, "art.png"), np.kron(sheet, np.ones((5, 5, 1), np.uint8)))
    png(os.path.join(out, "background.png"), rgb_of(background(), 3))

"""art: the room's pictures, drawn by arithmetic (numpy).

build() returns palette indices: the floor (240 x 160) and the ceiling
(120 x 80), ten 64 x 64 wall textures and six 64 x 64 things (index 0 is
see-through), a palette for all of them, and the palette's animation: 30
colours that change every few frames (the fire, the candles, the tree's
lights, the snow outside the window).

Everything is drawn in RGB first; then 222 colours are chosen for all the
pictures together (k-means) and each pixel takes the nearest. The animated
pixels are painted as palette indices from the start.
"""
try:
    import numpy as np
except ImportError:                         # (python3 -I leaves the user's own packages out)
    import site
    site.addsitedir(site.getusersitepackages())
    import numpy as np

A0 = 224                                    # the animated colours: 224-253
FIRE_OUT, FIRE_IN, LIGHT, CANDLE, SNOW, STAR, EMBER = A0, A0 + 8, A0 + 16, A0 + 20, A0 + 22, A0 + 26, A0 + 27
ANIM_N, ANIM_STEPS = 30, 32
NCOL = 222                                  # chosen colours: indices 1-222

K, MU, MV = 36, 12, 8                       # the floor: texels a unit, its margins (as room.py has them)
RW, RH = 6, 4


def rgb(r, g, b):
    return np.array([r, g, b], dtype=np.float64) / 255


class Pic:
    def __init__(self, w, h, col=(0, 0, 0)):
        self.w, self.h = w, h
        self.c = np.empty((h, w, 3))
        self.c[:] = col
        self.ix = np.zeros((h, w), dtype=np.int32)      # an animated colour's index, where not 0
        self.a = np.ones((h, w), dtype=bool)            # (things: where there is something)
        self.y, self.x = np.mgrid[0:h, 0:w].astype(np.float64)

    def put(self, mask, col):
        self.c[mask] = col
        self.ix[mask] = 0
        self.a[mask] = True

    def index(self, mask, ix):
        self.ix[mask] = ix[mask] if isinstance(ix, np.ndarray) else ix
        self.a[mask] = True

    def box(self, x0, y0, x1, y1):
        return (self.x >= x0) & (self.x < x1) & (self.y >= y0) & (self.y < y1)

    def rect(self, x0, y0, x1, y1, col):
        self.put(self.box(x0, y0, x1, y1), col)

    def disc(self, cx, cy, rx, ry=None):
        ry = rx if ry is None else ry
        return ((self.x - cx) / rx) ** 2 + ((self.y - cy) / ry) ** 2 <= 1

    def scale(self, mask, f):
        self.c[mask] = np.clip(self.c[mask] * f, 0, 1)

    def tint(self, mask, col, t):
        t = t[mask][:, None] if isinstance(t, np.ndarray) else t
        self.c[mask] = self.c[mask] * (1 - t) + np.asarray(col) * t


def noise(rng, h, w, cell):
    """smooth noise, 0 to 1"""
    gh, gw = h // cell + 2, w // cell + 2
    g = rng.random((gh, gw))
    y, x = np.mgrid[0:h, 0:w] / cell
    y0, x0 = y.astype(int), x.astype(int)
    fy, fx = y - y0, x - x0
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    return (g[y0, x0] * (1 - fy) * (1 - fx) + g[y0 + 1, x0] * fy * (1 - fx)
            + g[y0, x0 + 1] * (1 - fy) * fx + g[y0 + 1, x0 + 1] * fy * fx)


# ---------------------------------------------------------------- walls
WOOD_D, WOOD_M, WOOD_L = rgb(74, 44, 24), rgb(112, 68, 36), rgb(150, 98, 54)
CREAM, GOLD, BRASS = rgb(232, 222, 196), rgb(226, 178, 64), rgb(190, 146, 60)
PAPER, PAPER_L = rgb(38, 82, 60), rgb(52, 100, 72)
RED, RED_D = rgb(178, 28, 34), rgb(112, 16, 24)


def wallpaper(rng):
    p = Pic(64, 64, PAPER)
    stripe = (p.x % 8 >= 6)
    p.put(stripe, PAPER_L)
    motif = ((np.abs((p.x + 5) % 16 - 8) + np.abs((p.y + 4) % 16 - 8)) <= 1) & ~stripe
    p.put(motif, GOLD * 0.8)
    p.c *= (0.94 + 0.12 * noise(rng, 64, 64, 4))[:, :, None]
    p.rect(0, 0, 64, 2, CREAM)                          # the cornice
    p.rect(0, 2, 64, 3, CREAM * 0.78)
    p.rect(0, 3, 64, 4, PAPER * 0.6)
    p.rect(0, 40, 64, 41, WOOD_L)                       # the dado rail
    p.rect(0, 41, 64, 43, WOOD_M)
    p.rect(0, 43, 64, 61, WOOD_M * 0.9)                 # the wainscot: two panels
    for x0 in (0, 32):
        p.rect(x0, 43, x0 + 1, 61, WOOD_D)
        p.rect(x0 + 4, 46, x0 + 29, 47, WOOD_D)
        p.rect(x0 + 4, 46, x0 + 5, 58, WOOD_D)
        p.rect(x0 + 5, 47, x0 + 28, 58, WOOD_M * 1.06)
        p.rect(x0 + 5, 57, x0 + 29, 58, WOOD_L)
        p.rect(x0 + 28, 47, x0 + 29, 58, WOOD_L)
    grain = 0.9 + 0.2 * noise(rng, 64, 64, 2) * noise(rng, 64, 64, 8)
    low = p.y >= 43
    p.c[low] *= grain[low][:, None]
    p.rect(0, 61, 64, 62, WOOD_L * 0.9)                 # the skirting board
    p.rect(0, 62, 64, 64, WOOD_D)
    return p


def window(rng, base):
    p = Pic(64, 64)
    p.c[:] = base.c
    gx0, gy0, gx1, gy1 = 15, 8, 49, 38
    p.rect(gx0 - 3, gy0 - 3, gx1 + 3, gy1 + 3, CREAM * 0.92)       # the frame
    p.rect(gx0 - 3, gy1 + 2, gx1 + 4, gy1 + 4, CREAM)              # the sill
    glass = p.box(gx0, gy0, gx1, gy1)
    t = ((p.y - gy0) / (gy1 - gy0))[glass][:, None]
    p.c[glass] = rgb(10, 16, 46) * (1 - t) + rgb(34, 50, 96) * t
    p.put(p.disc(41, 14, 3) & glass, rgb(238, 236, 210))            # the moon
    hill = glass & (p.y > 30 - 3 * np.sin(p.x / 7.0) - 0.06 * (p.x - 20))
    p.put(hill, rgb(176, 190, 220))
    for cx, top, hgt in ((21, 22, 10), (27, 25, 7)):                # two firs outside
        fir = glass & (np.abs(p.x - cx) <= (p.y - top) * 0.38) & (p.y >= top) & (p.y < top + hgt)
        p.put(fir, rgb(20, 44, 50))
    snow = glass & (rng.random((64, 64)) < 0.16) & ~hill & ~p.disc(41, 14, 4)
    phase = (p.y + (p.x * 7) % 5).astype(int) % 4
    p.index(snow, SNOW + phase)
    p.rect(31, gy0, 33, gy1, CREAM * 0.92)                          # the bars
    p.rect(gx0, 22, gx1, 24, CREAM * 0.92)
    for x0, x1 in ((gx0, 31), (33, gx1)):                           # snow in the panes' corners
        for yb in (22, gy1):
            d = np.minimum(p.x - x0, x1 - 1 - p.x)
            p.put(p.box(x0, yb - 4, x1, yb) & (yb - 1 - p.y <= 2.5 - d * 0.9), rgb(244, 246, 252))
    for side, x0 in ((0, 7), (1, 49)):                              # the curtains
        cur = p.box(x0, 3, x0 + 8, 46)
        fold = 0.72 + 0.28 * np.cos((p.x - x0) * 1.9 + 0.4)
        p.c[cur] = RED * fold[cur][:, None]
        p.put(p.box(x0, 30, x0 + 8, 32), GOLD)
    p.rect(6, 3, 58, 5, GOLD * 0.9)                                 # the rail
    return p


def door(rng, base):
    p = Pic(64, 64)
    p.c[:] = base.c
    p.rect(11, 5, 53, 64, WOOD_D)
    p.rect(13, 7, 51, 64, WOOD_M)
    grain = 0.88 + 0.24 * noise(rng, 64, 64, 2) * noise(rng, 16, 64, 8).repeat(4, axis=0)
    m = p.box(13, 7, 51, 64)
    p.c[m] *= grain[m][:, None]
    for x0, y0, x1, y1 in ((16, 10, 30, 32), (34, 10, 48, 32), (16, 37, 30, 60), (34, 37, 48, 60)):
        p.rect(x0, y0, x1, y1, WOOD_D)
        p.rect(x0 + 1, y0 + 1, x1, y1, WOOD_L)
        p.rect(x0 + 1, y0 + 1, x1 - 1, y1 - 1, WOOD_M * 1.08)
    p.put(p.disc(46.5, 35, 1.6), BRASS)
    p.put(p.disc(46, 34.5, 0.6), rgb(250, 230, 150))
    ring = p.disc(32, 21, 8.5) & ~p.disc(32, 21, 4.5)               # a wreath
    p.c[ring] = (rgb(30, 96, 44) * (0.7 + 0.6 * rng.random((64, 64))[:, :, None]))[ring]
    p.put(ring & (rng.random((64, 64)) < 0.10), RED)
    p.put(p.box(29, 26, 35, 29) | p.box(30, 29, 32, 33) | p.box(33, 29, 35, 33), RED)
    return p


def picture(rng, base):
    p = Pic(64, 64)
    p.c[:] = base.c
    p.rect(14, 9, 50, 35, GOLD * 0.72)
    p.rect(15, 10, 49, 34, GOLD)
    p.rect(17, 12, 47, 32, GOLD * 0.6)
    v = p.box(18, 13, 46, 31)
    t = ((p.y - 13) / 18)[v][:, None]
    p.c[v] = rgb(120, 150, 200) * (1 - t) + rgb(236, 214, 200) * t
    p.put(v & (p.y > 24 - 2.5 * np.sin(p.x / 4.0)), rgb(232, 238, 246))
    p.put(v & (p.y > 27 + 1.5 * np.sin(p.x / 3.0 + 1)), rgb(204, 216, 236))
    p.rect(34, 20, 41, 25, rgb(140, 62, 40))                        # a cottage
    p.put(v & (np.abs(p.x - 37.5) <= (p.y - 16) * 1.1) & (p.y >= 16) & (p.y < 20), rgb(244, 246, 250))
    p.rect(36, 22, 38, 24, rgb(255, 214, 90))
    for cx, top in ((23, 16), (27, 19)):
        p.put(v & (np.abs(p.x - cx) <= (p.y - top) * 0.45) & (p.y >= top) & (p.y < top + 9), rgb(34, 84, 56))
    return p


def sconce(rng, base):
    p = Pic(64, 64)
    p.c[:] = base.c
    d = np.hypot(p.x - 32, (p.y - 17) * 1.1)
    glow = np.clip(1 - d / 22, 0, 1) ** 2 * 0.55
    up = p.y < 40
    p.tint(up, rgb(255, 214, 130), glow)
    p.rect(27, 26, 37, 28, BRASS)                                   # the bracket
    p.rect(31, 28, 33, 34, BRASS * 0.8)
    p.put(p.disc(32, 35, 2.2), BRASS)
    p.rect(30, 19, 34, 26, CREAM)                                   # the candle
    p.rect(33, 19, 34, 26, CREAM * 0.8)
    fl = p.disc(32, 15.5, 1.6, 3.2)
    p.index(fl, CANDLE)
    p.index(p.disc(32, 16.5, 0.8, 1.6), CANDLE + 1)
    return p


def planks(rng):
    """dark panelling, for the sides of the chimney breast and of the bookcase"""
    p = Pic(64, 64, WOOD_M * 0.82)
    p.c *= (0.86 + 0.28 * noise(rng, 64, 64, 2) * noise(rng, 8, 64, 2).repeat(8, axis=0))[:, :, None]
    p.put(p.x % 16 == 0, WOOD_D * 0.8)
    p.put(p.x % 16 == 1, WOOD_L * 0.8)
    p.rect(0, 0, 64, 2, WOOD_L)
    p.rect(0, 2, 64, 4, WOOD_D)
    p.rect(0, 60, 64, 62, WOOD_L * 0.9)
    p.rect(0, 62, 64, 64, WOOD_D)
    return p


def fireplace(rng):
    p = Pic(128, 64)
    brick = rgb(132, 58, 44)
    row = (p.y // 4).astype(int)
    bx = (p.x + (row % 2) * 6) % 12
    tone = 0.8 + 0.4 * rng.random((16, 22))[row, ((p.x + (row % 2) * 6) // 12).astype(int)]
    p.c[:] = brick * tone[:, :, None]
    p.put((p.y % 4 == 3) | (bx == 11), rgb(176, 160, 140))          # the mortar
    p.c *= (0.9 + 0.2 * noise(rng, 64, 128, 3))[:, :, None]
    stone, stone_d = rgb(150, 146, 138), rgb(100, 98, 94)
    surround = (p.box(34, 28, 94, 60) & ~(p.box(44, 36, 84, 60) | (p.disc(64, 37, 20, 6) & (p.y < 37))))
    p.put(surround, stone)
    p.c[surround] *= (0.82 + 0.3 * noise(rng, 64, 128, 5))[surround][:, None]
    p.put(surround & ((p.y % 8 == 3) & ((p.x < 44) | (p.x >= 84))), stone_d)
    hole = p.box(44, 36, 84, 60) | (p.disc(64, 37, 20, 6) & (p.y < 37) & (p.y >= 31))
    p.put(hole, rgb(14, 8, 6))
    back = hole & (p.x > 48) & (p.x < 80) & (p.y > 36)
    p.tint(back, rgb(120, 40, 14), np.clip(1 - np.hypot(p.x - 64, (p.y - 54) * 1.4) / 20, 0, 1) * 0.8)
    # the fire: bands of the animated colours that rise as the palette moves on
    wob = noise(rng, 64, 128, 3) * 10
    hgt = 19 * (1 - ((p.x - 64) / 15) ** 2) * (0.75 + 0.5 * noise(rng, 64, 128, 4))
    flame = hole & (p.y <= 56) & (56 - p.y <= hgt)
    band = ((p.y * 1.1 + wob + np.abs(p.x - 64) * 0.5) % 8).astype(int)
    p.index(flame, FIRE_OUT + band)
    core = flame & (56 - p.y <= hgt * 0.55) & (np.abs(p.x - 64) < 9)
    p.index(core, FIRE_IN + band)
    for x0, x1, y in ((50, 70, 56), (58, 80, 58)):                  # the logs
        p.rect(x0, y, x1, y + 3, rgb(58, 34, 20))
        p.rect(x0, y, x1, y + 1, rgb(96, 58, 30))
        p.index(p.box(x0, y + 1, x0 + 2, y + 3) | p.box(x1 - 2, y + 1, x1, y + 3), EMBER)
    p.index(p.box(48, 59, 80, 60) & (rng.random((64, 128)) < 0.5), EMBER + 1)
    p.rect(0, 60, 128, 64, stone_d)                                 # the hearth's edge
    p.rect(0, 60, 128, 61, stone)
    p.rect(4, 22, 124, 24, WOOD_L)                                  # the mantel
    p.rect(4, 24, 124, 27, WOOD_M)
    p.rect(6, 27, 122, 28, WOOD_D)
    g = (p.y >= 25) & (p.y <= 29 + 3.2 * np.abs(np.sin(p.x / 9.5))) & (p.x > 6) & (p.x < 122)
    p.c[g] = (rgb(26, 92, 46) * (0.65 + 0.7 * rng.random((64, 128))[:, :, None]))[g]      # a garland
    p.put(g & (rng.random((64, 128)) < 0.07), RED)
    lights = g & (rng.random((64, 128)) < 0.05)
    p.index(lights, LIGHT + ((p.x // 3).astype(int) % 4))
    for cx, col in ((16, RED), (27, rgb(30, 110, 60)), (101, RED), (112, rgb(30, 110, 60))):   # stockings
        p.rect(cx - 3, 29, cx + 3, 32, rgb(246, 246, 246))
        p.rect(cx - 2, 32, cx + 3, 41, col)
        p.put(p.disc(cx - 2.5, 40.5, 3.6, 2.6), col)
        p.rect(cx - 2, 35, cx + 3, 36, col * 0.6)
    for cx in (12, 116):                                            # candles on the mantel
        p.rect(cx - 1, 15, cx + 2, 22, CREAM)
        p.rect(cx + 1, 15, cx + 2, 22, CREAM * 0.8)
        p.index(p.disc(cx, 12, 1.5, 2.8), CANDLE)
        p.index(p.disc(cx, 13, 0.7, 1.4), CANDLE + 1)
        p.tint(p.disc(cx, 13, 9) & (p.ix == 0), rgb(255, 210, 120),
               np.clip(1 - np.hypot(p.x - cx, p.y - 13) / 9, 0, 1) * 0.45)
    ring = p.disc(64, 11, 9) & ~p.disc(64, 11, 5)                   # a wreath
    p.c[ring] = (rgb(28, 98, 46) * (0.65 + 0.7 * rng.random((64, 128))[:, :, None]))[ring]
    p.put(ring & (rng.random((64, 128)) < 0.09), RED)
    p.index(ring & (rng.random((64, 128)) < 0.05), LIGHT + ((p.x + p.y).astype(int) % 4))
    p.put(p.box(61, 17, 67, 20) | p.box(61, 20, 63, 23) | p.box(65, 20, 67, 23), RED)
    p.rect(0, 0, 128, 2, CREAM)
    p.rect(0, 2, 128, 3, CREAM * 0.78)
    return p


def shelves(rng, with_things):
    p = Pic(64, 64, WOOD_D * 0.7)
    p.rect(0, 0, 64, 3, WOOD_L)
    p.rect(0, 3, 64, 4, WOOD_D)
    p.rect(0, 0, 2, 64, WOOD_M)
    p.rect(62, 0, 64, 64, WOOD_M * 0.8)
    cols = [rgb(150, 40, 40), rgb(40, 84, 130), rgb(48, 110, 70), rgb(170, 130, 70), rgb(110, 60, 110), rgb(90, 54, 34),
            rgb(190, 170, 140), rgb(60, 60, 80)]
    for s in range(4):
        y1 = 17 + s * 15
        p.rect(2, y1, 62, y1 + 2, WOOD_L)
        p.rect(2, y1 + 2, 62, y1 + 3, WOOD_D * 0.6)
        x = 3
        while x < 60:
            w = int(rng.integers(2, 5))
            h = int(rng.integers(8, 12))
            if with_things and s == 1 and 24 <= x < 42:
                x += 1
                continue
            if rng.random() < 0.08:
                x += 2
                continue
            c = cols[int(rng.integers(len(cols)))] * (0.8 + 0.4 * rng.random())
            p.rect(x, y1 - h, min(x + w, 61), y1, c)
            p.rect(x, y1 - h, x + 1, y1, c * 1.25)
            if w > 2:
                p.rect(x, y1 - h + 2, min(x + w, 61), y1 - h + 3, GOLD * 0.9)
            x += w
    if with_things:                                                 # a snow globe on the second shelf
        p.put(p.disc(33, 26, 5), rgb(150, 190, 230))
        p.put(p.disc(31.5, 24.5, 1.4), rgb(240, 248, 255))
        p.put(p.disc(33, 28.5, 4, 2) & p.disc(33, 26, 5), rgb(246, 248, 252))
        p.rect(29, 30, 38, 32, WOOD_M)
    p.c *= (0.92 + 0.16 * noise(rng, 64, 64, 4))[:, :, None]
    return p


# ---------------------------------------------------------------- the floor and the ceiling
def lit(u, v, things):
    """the light on the floor at (x, y), and the shadows of what stands there"""
    fire = np.exp(-(((u - 3.0) / 1.5) ** 2 + ((v - 0.75) / 1.25) ** 2))
    lamp = np.exp(-(((u - 3.0) / 2.6) ** 2 + ((v - 2.15) / 1.9) ** 2))
    light = 0.40 + 0.26 * lamp
    col = np.ones(u.shape + (3,)) * light[..., None] + fire[..., None] * rgb(170, 100, 40)
    edge = np.minimum(np.minimum(u, RW - u), np.minimum(v, RH - v))
    for x0, x1, y0, y1 in ((2.0, 4.0, 0.0, 0.5), (1.0, 3.0, 3.5, 4.0)):
        dx = np.maximum(np.maximum(x0 - u, u - x1), 0)
        dy = np.maximum(np.maximum(y0 - v, v - y1), 0)
        edge = np.minimum(edge, np.hypot(dx, dy))
    col *= (0.62 + 0.38 * np.clip(edge / 0.22, 0, 1))[..., None]
    for x, y, r in things:
        d = np.hypot(u - x, (v - y - 0.03) * 1.25) / r
        col *= (1 - 0.55 * np.clip(1.25 - d, 0, 1) ** 1.5)[..., None]
    return col


def floor(rng, things):
    w, h = RW * K + 2 * MU, RH * K + 2 * MV
    p = Pic(w, h)
    u = np.clip((p.x + 0.5 - MU) / K, 0.02, RW - 0.02)
    v = np.clip((p.y + 0.5 - MV) / K, 0.02, RH - 0.02)
    row = (p.y // 6).astype(int)                                    # boards along x, 6 texels wide
    off = (row * 37) % 54
    board = ((p.x + off) // 54).astype(int)
    tone = 0.82 + 0.36 * rng.random((h // 6 + 2, w // 54 + 3))[row, board]
    grain = 0.9 + 0.2 * noise(rng, h, w // 4 + 1, 2).repeat(4, axis=1)[:, :w]
    p.c[:] = rgb(168, 112, 62) * (tone * grain)[:, :, None]
    p.put((p.y % 6 == 5) | ((p.x + off) % 54 == 53), rgb(70, 42, 22))
    # the hearth: stone before the fire
    hearth = (u > 1.8) & (u < 4.2) & (v < 0.92)
    slab = 0.8 + 0.3 * rng.random((8, 12))[(p.y // 7).astype(int) % 8, ((p.x + (p.y // 7) * 5) // 11).astype(int) % 12]
    p.c[hearth] = (rgb(150, 146, 140) * slab[:, :, None])[hearth]
    p.put(hearth & ((p.y % 7 == 0) | ((p.x + (p.y // 7) * 5) % 11 == 0)), rgb(96, 94, 90))
    # the rug
    cx, cy, hx, hy = 3.0 * K + MU, 2.2 * K + MV, 54, 31
    ax, ay = np.abs(p.x + 0.5 - cx), np.abs(p.y + 0.5 - cy)
    rug = (ax < hx) & (ay < hy)
    p.put(rug, RED * 0.95)
    weave = 0.9 + 0.2 * ((p.x.astype(int) + p.y.astype(int)) % 2)
    p.put(rug & ((ax > hx - 3) | (ay > hy - 3)), GOLD * 0.85)
    p.put(rug & (np.maximum(ax - (hx - 6), ay - (hy - 6)) > 0) & (np.maximum(ax - (hx - 3), ay - (hy - 3)) <= 0), RED_D)
    inner = (ax < hx - 9) & (ay < hy - 9)
    p.put(inner & ((ax > hx - 11) | (ay > hy - 11)), GOLD * 0.8)
    dia = ax / (hx - 14) + ay / (hy - 12)
    p.put(inner & (dia < 1.0), rgb(26, 70, 52))
    p.put(inner & (dia < 0.86), CREAM * 0.9)
    p.put(inner & (dia < 0.72), RED_D)
    p.put(inner & (dia < 0.36), GOLD * 0.9)
    p.put(inner & (dia < 0.2), RED)
    star = inner & (dia >= 1.0) & (((ax.astype(int) // 5 + ay.astype(int) // 5) % 3) == 0) & (ax.astype(int) % 5 == 2) & (ay.astype(int) % 5 == 2)
    p.put(star, GOLD)
    p.c[rug] *= weave[rug][:, None]
    fringe = (ax >= hx) & (ax < hx + 3) & (ay < hy) & (p.y.astype(int) % 2 == 0)
    p.put(fringe, CREAM * 0.85)
    p.c *= lit(u, v, things)
    p.c = np.clip(p.c, 0, 1)
    return p


def ceiling(rng):
    w, h = (RW * K + 2 * MU) // 2, (RH * K + 2 * MV) // 2
    p = Pic(w, h)
    u = np.clip((p.x + 0.5 - MU / 2) / (K / 2), 0.02, RW - 0.02)
    v = np.clip((p.y + 0.5 - MV / 2) / (K / 2), 0.02, RH - 0.02)
    p.c[:] = rgb(226, 214, 186) * (0.94 + 0.1 * noise(rng, h, w, 3))[:, :, None]
    for bx in (0.75, 2.25, 3.75, 5.25):                             # beams, north to south
        d = u - bx
        p.put(np.abs(d) < 0.085, WOOD_M * 0.85)
        p.put((d >= 0.085) & (d < 0.15), rgb(226, 214, 186) * 0.72)
        p.put(np.abs(d + 0.06) < 0.03, WOOD_L * 0.85)
    for by in (0.06, RH - 0.06):
        p.put(np.abs(v - by) < 0.07, WOOD_M * 0.8)
    r = np.hypot(u - 3.0, v - 2.15)
    p.put((r < 0.30) & (r > 0.22), rgb(200, 186, 150))              # the rose the chandelier hangs from
    p.put(r < 0.07, BRASS * 0.8)
    lamp = np.exp(-((r / 2.4) ** 2))
    fire = np.exp(-(((u - 3.0) / 1.6) ** 2 + ((v - 0.5) / 1.0) ** 2))
    p.c *= (0.46 + 0.5 * lamp)[:, :, None]
    p.c += fire[:, :, None] * rgb(60, 30, 8)
    edge = np.minimum(np.minimum(u, RW - u), np.minimum(v, RH - v))
    p.c *= (0.7 + 0.3 * np.clip(edge / 0.25, 0, 1))[:, :, None]
    p.c = np.clip(p.c, 0, 1)
    return p


# ---------------------------------------------------------------- things
def thing():
    p = Pic(64, 64)
    p.a[:] = False
    return p


def shade(p, mask, left=0.72, right=1.12):
    """a round thing's shading across x, within the mask's own width in each row"""
    for y in range(p.h):
        xs = np.nonzero(mask[y])[0]
        if len(xs):
            t = (np.arange(p.w) - xs[0]) / max(1, xs[-1] - xs[0])
            f = left + (right - left) * np.clip(t, 0, 1)
            p.c[y, mask[y]] = np.clip(p.c[y, mask[y]] * f[mask[y]][:, None], 0, 1)


def tree(rng):
    p = thing()
    p.put(p.box(27, 58, 37, 64) | p.box(26, 57, 38, 59), RED_D * 1.2)       # the pot
    p.rect(27, 60, 37, 61, GOLD)
    p.rect(30, 52, 34, 58, rgb(84, 52, 28))                                   # the trunk
    green = np.zeros((64, 64), dtype=bool)
    for top, bottom, half in ((5, 20, 9), (13, 31, 14), (23, 43, 19), (34, 55, 24)):
        t = (p.y - top) / (bottom - top)
        jag = 1.6 * np.sin(p.y * 2.1 + p.x * 0.9)
        tier = (t >= 0) & (t <= 1) & (np.abs(p.x - 32) <= half * np.clip(t, 0, 1) ** 0.85 + jag * t)
        green |= tier
        p.put(tier, rgb(22, 92, 48))
        p.scale(tier & (t > 0.8), 0.62)                                       # each tier's skirt is in shadow
    needles = 0.7 + 0.6 * rng.random((64, 64))
    p.c[green] *= needles[green][:, None]
    shade(p, green, 0.7, 1.15)
    garland = green & (np.abs(((p.y - 8) % 11) - 5.5 - 2.4 * np.sin(p.x / 4.0)) < 0.8)
    p.put(garland, GOLD)
    balls = ((24, 24, RED), (38, 19, rgb(60, 110, 220)), (32, 30, GOLD), (19, 37, rgb(60, 110, 220)), (43, 35, RED),
             (30, 42, RED), (14, 49, GOLD), (25, 51, rgb(220, 220, 232)), (38, 47, rgb(60, 110, 220)), (49, 50, RED),
             (33, 13, RED), (44, 44, GOLD))
    for bx, by, col in balls:
        p.put(p.disc(bx, by, 1.9), col)
        p.put(p.disc(bx - 0.6, by - 0.7, 0.6), np.minimum(col * 1.6 + 0.2, 1))
    lights = green & (rng.random((64, 64)) < 0.045) & ~garland
    p.index(lights, LIGHT + rng.integers(0, 4, (64, 64)))
    star = (np.abs(p.x - 32) + np.abs(p.y - 4) <= 3.5) | ((np.abs(p.x - 32) <= 4) & (np.abs(p.y - 4) <= 0.6)) | \
           ((np.abs(p.x - 32) <= 0.6) & (np.abs(p.y - 4) <= 4))
    p.index(star, STAR)
    return p


def gift(p, x0, y0, x1, y1, col, ribbon):
    m = p.box(x0, y0, x1, y1)
    p.put(m, col)
    p.scale(m & (p.x >= x1 - (x1 - x0) * 0.3), 0.7)
    p.scale(p.box(x0, y0, x1, y0 + 3), 1.25)
    cx = (x0 + x1) // 2 - 2
    p.rect(cx, y0, cx + 3, y1, ribbon)
    p.rect(x0, (y0 + y1) // 2, x1, (y0 + y1) // 2 + 4, ribbon)
    p.put(p.disc(cx - 2, y0 - 2, 3.4, 3.2) | p.disc(cx + 5, y0 - 2, 3.4, 3.2), ribbon)
    p.put(p.disc(cx + 1.5, y0 - 1, 1.5, 2.2), ribbon * 0.7)


def gifts(rng):
    p = thing()                                 # (it is shown twice as wide as tall)
    gift(p, 34, 10, 56, 64, rgb(40, 96, 190), rgb(232, 232, 240))
    gift(p, 4, 24, 30, 64, RED, GOLD)
    gift(p, 24, 38, 46, 64, rgb(30, 120, 60), RED * 1.2)
    return p


def armchair(rng):
    p = thing()
    col = rgb(126, 28, 40)
    back = (p.box(12, 6, 52, 40) | p.disc(32, 10, 20, 8)) & (p.y >= 3)
    p.put(back, col)
    p.put(p.box(6, 12, 15, 46) | p.disc(10.5, 12, 4.5, 6), col * 0.85)      # the wings
    p.put(p.box(49, 12, 58, 46) | p.disc(53.5, 12, 4.5, 6), col * 0.7)
    for bx in (22, 32, 42):                                                    # buttons
        for by in (14, 24):
            p.put(p.disc(bx, by, 1.1), col * 0.5)
    p.put(p.box(4, 30, 16, 52) | p.disc(10, 30, 6, 4), col * 1.15)           # the arms
    p.put(p.box(48, 30, 60, 52) | p.disc(54, 30, 6, 4), col * 0.95)
    p.rect(14, 38, 50, 47, col * 1.3)                                          # the cushion
    p.rect(14, 46, 50, 48, col * 0.6)
    p.rect(6, 48, 58, 56, col * 0.8)
    p.c *= (0.92 + 0.16 * noise(rng, 64, 64, 3))[:, :, None]
    for x0 in (8, 52):
        p.rect(x0, 56, x0 + 4, 64, WOOD_D)
    plaid = p.box(40, 30, 58, 47) & ((p.x + p.y) < 98)                        # a blanket over an arm
    p.put(plaid, rgb(30, 100, 60))
    p.put(plaid & ((p.x % 5 == 0) | (p.y % 5 == 0)), CREAM * 0.9)
    return p


def table(rng):
    p = thing()
    p.put(p.disc(32, 34, 26, 5), WOOD_L)                                       # the top
    p.put(p.disc(32, 36, 26, 5) & (p.y > 35), WOOD_D)
    p.rect(29, 38, 35, 58, WOOD_M)                                             # the leg and its foot
    p.rect(33, 38, 35, 58, WOOD_D)
    p.put(p.disc(32, 60, 16, 4), WOOD_M)
    p.put(p.disc(32, 61.5, 16, 3) & (p.y > 61), WOOD_D)
    p.rect(13, 20, 21, 32, CREAM)                                              # a candle
    p.rect(19, 20, 21, 32, CREAM * 0.8)
    p.put(p.disc(17, 32, 7, 2), BRASS)
    p.index(p.disc(17, 14, 3, 6), CANDLE)
    p.index(p.disc(17, 16, 1.5, 3), CANDLE + 1)
    p.rect(36, 23, 48, 33, rgb(200, 40, 44))                                   # a mug
    p.rect(36, 23, 48, 25, rgb(238, 238, 238))
    p.put((p.disc(50, 28, 3.5, 3.5) & ~p.disc(50, 28, 1.8, 2)) & (p.x >= 48), rgb(200, 40, 44))
    p.rect(44, 25, 48, 33, rgb(140, 24, 30))
    return p


def nutcracker(rng):
    p = thing()
    red, blue, skin, black = rgb(196, 30, 36), rgb(36, 60, 150), rgb(236, 190, 150), rgb(24, 22, 26)
    p.rect(18, 60, 46, 64, rgb(30, 100, 56))                                   # the stand
    p.rect(20, 54, 30, 60, black)                                              # boots
    p.rect(34, 54, 44, 60, black)
    p.rect(21, 42, 30, 54, blue)                                               # legs
    p.rect(34, 42, 43, 54, blue)
    p.rect(18, 22, 46, 43, red)                                                # the coat
    p.rect(40, 22, 46, 43, red * 0.7)
    p.rect(18, 39, 46, 41, black)
    p.rect(30, 39, 34, 41, GOLD)
    for by in (25, 29, 33):
        p.put(p.disc(32, by, 1.3, 1.0), GOLD)
    p.rect(10, 23, 18, 40, red * 0.85)                                         # arms
    p.rect(46, 23, 54, 40, red * 0.65)
    p.rect(10, 38, 18, 42, skin)
    p.rect(46, 38, 54, 42, skin * 0.85)
    p.rect(9, 21, 19, 24, GOLD)
    p.rect(45, 21, 55, 24, GOLD)
    p.rect(22, 11, 42, 22, skin)                                               # the head
    p.rect(38, 11, 42, 22, skin * 0.85)
    p.rect(22, 17, 42, 23, rgb(244, 244, 244))                                 # the beard
    p.rect(27, 18, 37, 21, black)                                              # the mouth
    p.rect(28, 19, 36, 20, rgb(244, 244, 244))
    p.rect(26, 13, 29, 15, black)
    p.rect(35, 13, 38, 15, black)
    p.rect(21, 0, 43, 11, black)                                               # the hat
    p.rect(21, 8, 43, 10, GOLD)
    p.rect(30, 2, 34, 6, RED)
    return p


def chandelier(rng):
    p = thing()
    p.rect(31, 0, 33, 22, BRASS * 0.7)                                         # the chain
    p.put((p.y % 4 < 2) & p.box(31, 0, 33, 22), BRASS)
    ring = p.disc(32, 40, 28, 7) & ~p.disc(32, 38, 25, 5)
    p.put(ring, BRASS)
    shade(p, ring, 0.7, 1.2)
    p.put(p.disc(32, 26, 4, 5), BRASS)
    for k in range(-2, 3):
        cx = 32 + k * 12.5
        p.rect(cx - 2, 26 + abs(k) * 2, cx + 2, 38 + abs(k), CREAM)
        p.rect(cx + 1, 26 + abs(k) * 2, cx + 2, 38 + abs(k), CREAM * 0.8)
        p.index(p.disc(cx, 19 + abs(k) * 2, 2.2, 5), CANDLE)
        p.index(p.disc(cx, 21 + abs(k) * 2, 1.1, 2.5), CANDLE + 1)
    arms = (np.abs(p.y - (26 + np.abs(p.x - 32) * 0.42)) < 1.0) & (np.abs(p.x - 32) < 27) & ~p.a
    p.put(arms, BRASS * 0.85)
    holly = p.disc(32, 47, 9, 5) & (rng.random((64, 64)) < 0.8) & ~p.a
    p.put(holly, rgb(28, 100, 48))
    p.put(p.disc(30, 49, 1.5) | p.disc(34, 50, 1.5) | p.disc(32, 47, 1.5), RED)
    return p


# ---------------------------------------------------------------- colours
def animation():
    """30 colours over 32 steps: [step][index] = (r, g, b)"""
    out = np.zeros((ANIM_STEPS, ANIM_N, 3))
    rng = np.random.default_rng(7)
    flick = 0.8 + 0.2 * rng.random(ANIM_STEPS)
    bulbs = (rgb(255, 60, 50), rgb(255, 214, 70), rgb(70, 140, 255), rgb(80, 230, 110))
    for k in range(ANIM_STEPS):
        for i in range(8):
            t = 0.5 + 0.5 * np.sin(2 * np.pi * (i + k) / 8)
            out[k, i] = (0.42 + 0.58 * t, 0.06 + 0.48 * t * t, 0.0)
            out[k, 8 + i] = (1.0, 0.56 + 0.42 * t, 0.10 + 0.55 * t * t)
        for j in range(4):
            t = 0.5 + 0.5 * np.sin(2 * np.pi * (k / ANIM_STEPS * (2 if j % 2 else 1) + j / 4))
            out[k, 16 + j] = bulbs[j] * (0.35 + 0.65 * (t > 0.35))
        out[k, 20] = rgb(255, 196, 60) * flick[k]
        out[k, 21] = rgb(255, 246, 190) * (0.9 + 0.1 * flick[(k * 5) % ANIM_STEPS])
        for i in range(4):
            out[k, 22 + i] = rgb(244, 246, 255) if (k // 2) % 4 == i else rgb(22, 32, 70)
        out[k, 26] = rgb(255, 220, 90) * (0.75 + 0.25 * np.sin(2 * np.pi * k / 16))
        out[k, 27] = rgb(255, 120, 30) * (0.7 + 0.3 * np.sin(2 * np.pi * k / 32))
        out[k, 28] = rgb(230, 70, 20) * (0.7 + 0.3 * np.sin(2 * np.pi * k / 32 + 2))
        out[k, 29] = (0, 0, 0)
    return np.clip(out, 0, 1)


def choose(pics, rng):
    """NCOL colours for all the pictures' pixels that are not animated or see-through: k-means"""
    px = np.concatenate([p.c[p.a & (p.ix == 0)] for p in pics])
    wgt = np.array([0.55, 1.0, 0.35])                   # (the eye's weights, roughly)
    sample = px[rng.choice(len(px), 40000, replace=False)]
    cen = sample[rng.choice(len(sample), NCOL, replace=False)].copy()
    for _ in range(14):
        d = (((sample[:, None, :] - cen[None, :, :]) * wgt) ** 2).sum(axis=2)
        near = d.argmin(axis=1)
        for k in range(NCOL):
            m = near == k
            if m.any():
                cen[k] = sample[m].mean(axis=0)
            else:
                cen[k] = sample[rng.integers(len(sample))]
    return cen[np.argsort(cen @ np.array([0.3, 0.59, 0.11]))], wgt


def indices(p, cen, wgt):
    flat = p.c.reshape(-1, 3)
    out = np.empty(len(flat), dtype=np.int32)
    for at in range(0, len(flat), 8192):
        d = (((flat[at:at + 8192, None, :] - cen[None, :, :]) * wgt) ** 2).sum(axis=2)
        out[at:at + 8192] = d.argmin(axis=1) + 1
    out = out.reshape(p.h, p.w)
    out[p.ix > 0] = p.ix[p.ix > 0]
    out[~p.a] = 0
    return out.tolist()


def build(things=()):
    """things: (x, y, radius) of what stands on the floor, for their shadows"""
    rng = np.random.default_rng(1225)
    wall = wallpaper(rng)
    fire = fireplace(rng)
    fl, fr = Pic(64, 64), Pic(64, 64)
    for half, x0 in ((fl, 0), (fr, 64)):
        half.c[:] = fire.c[:, x0:x0 + 64]
        half.ix[:] = fire.ix[:, x0:x0 + 64]
    pics = {"floor": floor(rng, things), "ceiling": ceiling(rng), "wall": wall, "window": window(rng, wall),
            "door": door(rng, wall), "picture": picture(rng, wall), "sconce": sconce(rng, wall), "wood": planks(rng),
            "fire_l": fl, "fire_r": fr, "shelf_a": shelves(rng, False), "shelf_b": shelves(rng, True),
            "tree": tree(rng), "gifts": gifts(rng), "armchair": armchair(rng), "table": table(rng),
            "nutcracker": nutcracker(rng), "chandelier": chandelier(rng)}
    for p in pics.values():
        p.c = np.clip(p.c, 0, 1)
    cen, wgt = choose(list(pics.values()), rng)
    anim = animation()
    pal = [[0, 0, 0] for _ in range(256)]
    for k in range(NCOL):
        pal[1 + k] = [int(round(v * 255)) for v in cen[k]]
    for i in range(ANIM_N):
        pal[A0 + i] = [int(round(v * 255)) for v in anim[0, i]]
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    table_ = bytearray()
    for k in range(ANIM_STEPS):
        for ch in range(3):
            table_ += bytes(sw(int(round(anim[k, i, ch] * 255))) for i in range(ANIM_N))
    out = {name: indices(p, cen, wgt) for name, p in pics.items()}
    out.update(palette=pal, anim=bytes(table_), anim_first=A0, anim_n=ANIM_N, anim_steps=ANIM_STEPS)
    return out

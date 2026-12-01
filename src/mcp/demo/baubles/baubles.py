"""baubles: a ray tracer in the M65-MCP's program memory, and its data.

    python3 -I baubles.py [outdir] [--preview FRAME ...] [--half]

Three mirrored Christmas baubles over a checkered floor of snow and red,
under a winter sky: the gold one bobs, the red and the green one bounce,
and the floor comes toward the eye. Every pixel is one pass of one MCP
program (below: about 290 entries):

    the ray through the pixel, normalised
    the nearest of the three balls and the floor along it (a miss is a
      NaN out of the square root, which the compares pass over)
    on the floor: a second ray toward the light, against the three balls:
      in shadow or not; the tile by the point's coordinates; a fade into
      the haze by the distance
    on a ball: the mirrored ray, against the balls and the floor again:
      the sky, the floor's tile, another ball or the sun in it
    the pixel's colour: a palette index, dithered by one bit

The MCP's programs have no loops and no calls, only skips forward of at
most 15 commands, so the tracer is one long pass with short guarded
blocks. The CPU's part: a column's x into the program (one constant), a
PRUN of a pass a row, and a DMA job that takes the 200 results from the
result window straight into the frame buffer's column.

Writes into outdir (default: out/ beside this file):
    baubles.inc       constants for ACME
    baubles_prog.bin  the program, in the stream's format
    baubles_frm.bin   per frame of the loop: the constants that move (the
                      balls' places), as commands to write into the program
    baubles_u.bin     a column's x in the view: 320 FP32 for PAL, 320 for NTSC
    baubles_pal.bin   the palette
    preview_<F>.png   with --preview: frame F as this script's own
                      interpreter of the program draws it (--half: at
                      160 x 100, which is quicker to look at)
"""
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- the scene
NF = 32                         # frames in the loop
EYE = (0.0, 2.4, -7.0)
PITCH = math.atan2(1.4, 7.0)    # the camera looks down at the big ball
TANV = math.tan(math.radians(18.0))     # half the view, top to bottom
PARS = {"PAL": 16 / 15, "NTSC": 8 / 9}  # a pixel's width over its height
LIGHT = (-0.55, 0.75, -0.40)    # toward the light
RADII = (1.25, 0.70, 0.55)
EPS = 1e-3
FADE_A, FADE_B = 16.0, 8.0      # the floor fades into the haze: a / (t + a)
SKY_K, RSKY_K = 6.0, 1.3        # the sky's colour by the ray's height
SUN = 0.985                     # the sun in a ball: the mirrored ray this near the light

# the palette
SKYBASE, WBASE, RBASE, BALL, WHITE = 8, 40, 56, 96, 1
# a ball's 40 colours: the sky in it (12), the white tiles (8), the red
# ones (8), the next ball (6), the one after (6)
TINTS = ((1.00, 0.80, 0.30), (1.00, 0.24, 0.24), (0.28, 0.95, 0.42))


def norm(a):
    l = math.sqrt(sum(x * x for x in a))
    return tuple(x / l for x in a)


def centres(frame):
    """the three balls at this frame of the loop: the gold one bobs, the red
    and the green one bounce, half a loop apart"""
    f = frame / NF
    g = (f + 0.5) % 1
    return ((0.0, RADII[0] + 0.12 + 0.12 * math.sin(2 * math.pi * f), 0.6),
            (-2.25, RADII[1] + 1.5 * 4 * f * (1 - f), -0.9),
            (2.0, RADII[2] + 1.2 * 4 * g * (1 - g), -1.4))


def frame_consts(frame):
    """the constants of the program that move, by name"""
    c = {}
    for k, ck in enumerate(centres(frame)):
        oc = [EYE[i] - ck[i] for i in range(3)]
        for i, ax in enumerate("xyz"):
            c[f"oc{k}{ax}"] = oc[i]
            c[f"c{k}{ax}"] = ck[i]
        c[f"cc{k}"] = sum(x * x for x in oc) - RADII[k] ** 2
    c["zoff"] = 2.0 * frame / NF        # the floor comes toward the eye: two tiles a loop
    return c


# ---------------------------------------------------------------- the program
FMOVE, FADD, FSUB, FSUBR, FMUL, FDIV, FCMP, FMIN, FMAX, FSQRT = 0, 1, 2, 3, 4, 5, 7, 8, 9, 10
FNEG, FRINT, FRECIP, FCONST, PEND, VEND = 0x0C, 0x0D, 0x13, 0x15, 0x19, 0x1E
W_FMUL3, W_FMA, W_FMS, W_VDOT3, W_VNORM3, W_VOUT, W_PSKIP = 0x02, 0x03, 0x04, 0x15, 0x18, 0x26, 0x28
LT, EQ, GT, UN = 1, 2, 4, 8             # MCOND after FCMP
NE, NOT_LT = LT | GT | UN, EQ | GT | UN


class Prog:
    def __init__(self):
        self.c = []                     # (form, op, d, s, t or the value)
        self.sites = {}                 # a named constant: the entries that hold it

    @property
    def n(self):
        return len(self.c)

    def r(self, op, d, s=0):            # a register form
        self.c.append(["r", op, d, s, 0])

    def w(self, op, d, s, t):           # a wide form
        self.c.append(["w", op, d, s, t])

    def m(self, op, d, v, name=None):   # a memory form: Fd = Fd op v
        if name:
            self.sites.setdefault(name, []).append(self.n)
        self.c.append(["m", op, d, 0, float(v)])

    def skip(self, mask):               # PSKIP: skip to the matching land() if MCOND has a bit of mask
        self.c.append(["w", W_PSKIP, mask >> 4, mask & 15, 0])
        return self.n - 1

    def land(self, at):
        self.c[at][4] = self.n - at - 1
        assert self.c[at][4] <= 15, "a skip is at most 15 commands"

    def one(self, e):
        form, op, d, s, t = e
        if form == "r":
            return bytes([op, d << 4 | s])
        if form == "w":
            return bytes([0x90, op, d << 4 | s, t << 4])
        return bytes([0x80 + op, d << 4]) + struct.pack("<f", t)

    def stream(self):
        return b"".join(self.one(e) for e in self.c)


# the registers: V0 the ray's origin, V1 its direction, V2 for vectors on
# the way; the vectors' fourth components and F12-F15 are the scalars
OX, OY, OZ, OUT = 0, 1, 2, 3
DX, DY, DZ, ID2 = 4, 5, 6, 7
T0, T1, T2, B = 8, 9, 10, 11
TB, ID, V, DTH = 12, 13, 14, 15


def tracer():
    p = Prog()
    light = norm(LIGHT)
    c0 = frame_consts(0)
    cs, sn = math.cos(PITCH), math.sin(PITCH)

    def nearer(ident, slot=ID):         # B a distance: if nearer than TB, it is the nearest, and its name
        p.r(FCMP, B, TB)
        j = p.skip(NOT_LT)
        p.r(FMOVE, TB, B)
        p.m(FMOVE, slot, ident)
        p.land(j)

    def tile(tmp):                      # T0 > 0 on a white tile, < 0 on a red one, at OX, OZ
        p.r(FMOVE, T0, OX)
        p.m(FMUL, T0, 0.5)
        p.r(FRINT, T1, T0)
        p.r(FSUB, T0, T1)               # half of x, less the nearest whole: -1/2 to 1/2
        p.r(FMOVE, T1, OZ)
        p.m(FADD, T1, 0.0, "zoff")
        p.m(FMUL, T1, 0.5)
        p.r(FRINT, tmp, T1)
        p.r(FSUB, T1, tmp)
        p.r(FMUL, T0, T1)

    def fade(a):                        # OUT = how clear the floor is at distance TB: 1 near, 0 far
        p.r(FMOVE, OUT, TB)
        p.m(FADD, OUT, a)
        p.r(FRECIP, OUT, OUT)
        p.m(FMUL, OUT, 1.2 * a)
        p.m(FMIN, OUT, 1.0)

    # ---- the ray through this pixel: (u, v, 1) turned by the camera's pitch
    p.m(FMOVE, DX, 0.0, "U")            # (the column's: written for each)
    p.r(FMOVE, DY, V)
    p.m(FMUL, DY, cs)
    p.m(FSUB, DY, sn)
    p.r(FMOVE, DZ, V)
    p.m(FMUL, DZ, sn)
    p.m(FADD, DZ, cs)
    p.w(W_VNORM3, 1, 1, 0)
    p.m(FSUB, V, TANV / 100, "DV")      # the next pass is the row below
    p.r(FNEG, DTH, DTH)                 # and dithers the other way
    p.r(FCONST, TB, 14)                 # the nearest so far: nothing, at infinity
    p.m(FMOVE, ID, 4.0)                 #   (4: the sky)
    # ---- the three balls from the eye: t = -b - sqrt(b^2 - c), b = D . (E - C), c = |E - C|^2 - r^2
    for k in range(3):
        for i, ax in enumerate("xyz"):
            p.m(FMOVE, T0 + i, c0[f"oc{k}{ax}"], f"oc{k}{ax}")
        p.w(W_VDOT3, B, 1, 2)
        p.w(W_FMUL3, T0, B, B)
        p.m(FSUB, T0, c0[f"cc{k}"], f"cc{k}")
        p.r(FSQRT, T0, T0)              # (a miss: NaN)
        p.r(FNEG, B, B)
        p.r(FSUB, B, T0)
        nearer(float(k))
    # ---- the floor, y = 0, if the ray goes down
    p.m(FMOVE, B, -EYE[1])
    p.r(FDIV, B, DY)
    p.m(FCMP, B, 0.0)
    j = p.skip(GT)
    p.r(FCONST, B, 14)
    p.land(j)
    nearer(3.0)
    # ---- the point: V0 = E + t D
    for i in range(3):
        p.m(FMOVE, OX + i, EYE[i])
        p.w(W_FMA, OX + i, DX + i, TB)
    fade(FADE_A)                        # (for a floor pixel; TB is used again below)
    # ---- on the floor: the second ray goes toward the light
    p.m(FCMP, ID, 3.0)
    j = p.skip(NE)
    for i in range(3):
        p.m(FMOVE, DX + i, light[i])
    p.land(j)
    # ---- on ball k: V2 = the normal there,
    for k in range(3):
        p.m(FCMP, ID, float(k))
        j = p.skip(NE)
        for i, ax in enumerate("xyz"):
            p.r(FMOVE, T0 + i, OX + i)
            p.m(FSUB, T0 + i, c0[f"c{k}{ax}"], f"c{k}{ax}")
            p.m(FMUL, T0 + i, 1 / RADII[k])
        p.land(j)
    p.m(FCMP, ID, 2.5)                  #   and the ray mirrored: D - 2 (D . N) N
    j = p.skip(GT | UN)
    p.w(W_VDOT3, B, 1, 2)
    p.r(FADD, B, B)
    for i in range(3):
        p.w(W_FMS, DX + i, B, T0 + i)
    p.land(j)
    # ---- the second ray (from V0 along V1) against the three balls and the floor
    p.r(FCONST, TB, 14)
    p.m(FMOVE, ID2, 4.0)
    for k in range(3):
        for i, ax in enumerate("xyz"):
            p.r(FMOVE, T0 + i, OX + i)
            p.m(FSUB, T0 + i, c0[f"c{k}{ax}"], f"c{k}{ax}")
        p.w(W_VDOT3, B, 2, 1)           # b
        p.w(W_VDOT3, T0, 2, 2)
        p.m(FSUB, T0, RADII[k] ** 2)    # c
        p.w(W_FMS, T0, B, B)            # c - b^2
        p.r(FNEG, T0, T0)
        p.r(FSQRT, T0, T0)
        p.r(FADD, B, T0)
        p.r(FNEG, B, B)                 # t
        p.m(FCMP, B, EPS)
        j = p.skip(LT | EQ | UN)        # behind the point, or a miss
        nearer(float(k), ID2)
        p.land(j)
    p.r(FNEG, B, OY)
    p.r(FDIV, B, DY)
    p.m(FCMP, B, EPS)
    j = p.skip(LT | EQ | UN)
    nearer(3.0, ID2)
    p.land(j)
    # ---- a floor pixel's colour: its tile, lit or in a ball's shadow, faded by its distance
    p.m(FCMP, ID, 3.0)
    j = p.skip(NE)
    tile(T2)
    p.m(FMOVE, T1, float(WBASE))
    p.m(FMOVE, T2, 15.0)
    p.land(j)
    p.m(FCMP, ID, 3.0)
    j = p.skip(NE)
    p.m(FCMP, T0, 0.0)
    s = p.skip(GT | EQ)
    p.m(FMOVE, T1, float(RBASE))
    p.land(s)
    p.m(FCMP, ID2, 2.5)
    s = p.skip(GT | UN)
    p.m(FADD, T1, 32.0)                 # (the shadows' colours: 32 on, 8 of them)
    p.m(FMOVE, T2, 7.0)
    p.land(s)
    p.r(FMUL, OUT, T2)
    p.r(FADD, OUT, T1)
    p.land(j)
    # ---- a ball's pixel: what the mirrored ray met. (Not on a ball: nothing of this.)
    p.m(FCMP, ID, 2.5)
    j = p.skip(LT)
    p.m(FMOVE, ID2, 9.0)
    p.land(j)
    p.r(FMOVE, T2, ID)                  # the ball's own colours: from BALL + 40 k
    p.m(FMUL, T2, 40.0)
    p.m(FADD, T2, float(BALL))
    p.m(FCMP, ID2, 3.0)                 # the floor: the point there, its tile
    j = p.skip(NE)
    p.w(W_FMA, OX, DX, TB)
    p.w(W_FMA, OZ, DZ, TB)
    tile(B)
    p.land(j)
    p.m(FCMP, ID2, 3.0)
    j = p.skip(NE)
    fade(FADE_B)
    p.m(FMUL, OUT, 7.0)
    p.m(FADD, OUT, 12.0)
    p.m(FCMP, T0, 0.0)
    s = p.skip(GT | EQ)
    p.m(FADD, OUT, 8.0)
    p.land(s)
    p.r(FADD, OUT, T2)
    p.land(j)
    p.m(FCMP, ID2, 4.0)                 # the sky, by the mirrored ray's height; R . L for the sun
    j = p.skip(NE)
    p.r(FMOVE, OUT, DY)
    p.m(FMUL, OUT, RSKY_K)
    p.m(FMAX, OUT, 0.0)
    p.m(FMIN, OUT, 1.0)
    p.m(FMUL, OUT, 11.0)
    p.r(FADD, OUT, T2)
    p.r(FMOVE, T0, DX)
    p.m(FMUL, T0, light[0])
    p.r(FMOVE, T1, DY)
    p.m(FMUL, T1, light[1])
    p.r(FADD, T0, T1)
    p.r(FMOVE, T1, DZ)
    p.m(FMUL, T1, light[2])
    p.r(FADD, T0, T1)
    p.land(j)
    p.m(FCMP, ID2, 4.0)
    j = p.skip(NE)
    p.m(FCMP, T0, SUN)
    s = p.skip(LT | EQ | UN)
    p.m(FMOVE, OUT, float(WHITE))       # the sun
    p.land(s)
    p.land(j)
    p.m(FCMP, ID2, 2.5)                 # another ball: which of the two
    j = p.skip(GT | UN)
    p.r(FMOVE, T0, ID2)
    p.r(FSUB, T0, ID)
    p.m(FCMP, T0, 0.0)
    s = p.skip(GT)
    p.m(FADD, T0, 3.0)
    p.land(s)                           # 1 or 2 balls on
    p.m(FMUL, T0, 6.0)
    p.m(FADD, T0, 22.0 + 3.0)           # (its six colours' middle)
    p.r(FMOVE, OUT, T0)
    p.r(FADD, OUT, T2)
    p.land(j)
    # ---- the sky itself
    p.m(FCMP, ID, 4.0)
    j = p.skip(NE)
    p.r(FMOVE, OUT, DY)
    p.m(FMUL, OUT, SKY_K)
    p.m(FMAX, OUT, 0.0)
    p.m(FMIN, OUT, 1.0)
    p.m(FMUL, OUT, 31.0)
    p.m(FADD, OUT, float(SKYBASE))
    p.land(j)
    # ---- the pixel
    p.r(FADD, OUT, DTH)
    p.w(W_VOUT, 4, OUT, 0)              # as an integer, bytes 0-1 of the entry
    p.r(VEND, 0)
    p.r(PEND, 0)
    assert p.n <= 512, "program memory has 512 entries"
    return p


# ---------------------------------------------------------------- the host's interpreter of it
INF, NAN = math.inf, math.nan
CONSTS = [0.0, 1.0, 2.0, 0.5, 10.0, math.pi, math.pi / 2, 2 * math.pi, math.e, math.log(2), 1 / math.log(2),
          math.log10(2), math.sqrt(2), 1 / math.sqrt(2), INF, NAN]


def fdiv(a, b):
    if b == 0:
        return NAN if a == 0 or a != a else math.copysign(INF, a) * math.copysign(1, b)
    return a / b


def fsqrt(a):
    return NAN if a != a or a < 0 else math.sqrt(a) if a != INF else INF


def fmul(a, b):
    return a * b                        # (Python: inf * 0 is NaN, as it should be)


def run_passes(cmds, f, passes):
    """the program's passes on the registers f; returns what each stored"""
    out = []
    mcond = 0
    for _ in range(passes):
        pc = 0
        while True:
            form, op, d, s, t = cmds[pc]
            pc += 1
            if form == "m":
                a, b = f[d], t
            elif form == "r":
                a, b = f[d], f[s]
            if form != "w":
                if op == FMOVE:
                    f[d] = b
                elif op == FADD:
                    f[d] = a + b
                elif op == FSUB:
                    f[d] = a - b
                elif op == FMUL:
                    f[d] = fmul(a, b)
                elif op == FCMP:
                    mcond = UN if a != a or b != b else LT if a < b else GT if a > b else EQ
                elif op == FSQRT:
                    f[d] = fsqrt(b)
                elif op == FNEG:
                    f[d] = -b
                elif op == FDIV:
                    f[d] = fdiv(a, b)
                elif op == FMIN:
                    f[d] = b if a != a else a if b != b else min(a, b)
                elif op == FMAX:
                    f[d] = b if a != a else a if b != b else max(a, b)
                elif op == FRINT:
                    f[d] = b if b != b or abs(b) == INF else float(round(b))
                elif op == FRECIP:
                    f[d] = fdiv(1.0, b)
                elif op == FCONST:
                    f[d] = CONSTS[s]
                elif op == VEND:
                    pass
                elif op == PEND:
                    break
                else:
                    raise ValueError(f"register or memory form ${op:02X}")
            elif op == W_PSKIP:
                if mcond & (d << 4 | s):
                    pc += t
            elif op == W_FMUL3:
                f[d] = fmul(f[s], f[t])
            elif op == W_FMA:
                f[d] = fmul(f[s], f[t]) + f[d]
            elif op == W_FMS:
                f[d] = f[d] - fmul(f[s], f[t])
            elif op == W_VDOT3:
                f[d] = fmul(f[4 * s], f[4 * t]) + fmul(f[4 * s + 1], f[4 * t + 1]) + fmul(f[4 * s + 2], f[4 * t + 2])
            elif op == W_VNORM3:
                q = fdiv(1.0, fsqrt(sum(f[4 * s + i] ** 2 for i in range(3))))
                for i in range(3):
                    f[4 * d + i] = fmul(f[4 * s + i], q)
            elif op == W_VOUT:
                v = f[s]
                out.append(0 if v != v else max(-32768, min(32767, round(v))) & 255)
            else:
                raise ValueError(f"wide form ${op:02X}")
    return out


def u_of(x, columns, par):
    return (x + 0.5 - columns / 2) / (columns / 2) * TANV * 1.6 * par


def render(p, frame, half, par):
    """the frame as rows of palette indices, by the program itself"""
    cols, rows = (160, 100) if half else (320, 200)
    cmds = [e[:] for e in p.c]
    for name, v in frame_consts(frame).items():
        for at in p.sites[name]:
            cmds[at][4] = v
    cmds[p.sites["DV"][0]][4] = TANV / (rows / 2)
    img = [[0] * cols for _ in range(rows)]
    for x in range(cols):
        cmds[p.sites["U"][0]][4] = u_of(x, cols, par)
        f = [0.0] * 16
        f[V] = TANV * (1 - 1 / rows)
        f[DTH] = 0.25 if x & 1 else -0.25
        for y, c in enumerate(run_passes(cmds, f, rows)):
            img[y][x] = c
    return img


# ---------------------------------------------------------------- the palette
def lerp(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def sky(t):                             # 0 the horizon, 1 the zenith
    stops = [(0, (182, 200, 236)), (0.35, (96, 130, 204)), (0.7, (36, 56, 132)), (1, (10, 16, 64))]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return lerp(c0, c1, (t - p0) / (p1 - p0))
    return list(stops[-1][1])


def palette():
    pal = [[0, 0, 0] for _ in range(256)]
    haze, white, red = sky(0), (250, 252, 255), (206, 26, 40)
    pal[WHITE] = [255, 255, 255]
    for j in range(32):
        pal[SKYBASE + j] = sky(j / 31)
    for j in range(16):
        pal[WBASE + j] = lerp(haze, white, j / 15)
        pal[RBASE + j] = lerp(haze, red, j / 15)
    for j in range(8):                  # in shadow
        pal[WBASE + 32 + j] = lerp(haze, (112, 124, 170), j / 7)
        pal[RBASE + 32 + j] = lerp(haze, (84, 12, 36), j / 7)
    for k, tint in enumerate(TINTS):
        def mirror(c):                  # a colour in ball k: tinted, and a little of the ball's own
            return [tint[i] * (0.82 * c[i] + 0.18 * 255) for i in range(3)]
        base = BALL + 40 * k
        for j in range(12):
            pal[base + j] = mirror(sky(min(1.0, (j / 11) / RSKY_K * 1.0)))
        for j in range(8):
            pal[base + 12 + j] = mirror(lerp(haze, white, j / 7))
            pal[base + 20 + j] = mirror(lerp(haze, red, j / 7))
        for n in (1, 2):
            other = TINTS[(k + n) % 3]
            for j in range(6):
                pal[base + 22 + 6 * n + j] = mirror([other[i] * 255 * (0.30 + 0.70 * j / 5) for i in range(3)])
    return [[max(0, min(255, round(v))) for v in c] for c in pal]


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[i][ch]) for ch in range(3) for i in range(256))


def png(path, w, h, rgb):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    half = "--half" in args
    args = [a for a in args if a != "--half"]
    frames = []
    if "--preview" in args:
        k = args.index("--preview")
        frames, args = [int(a) for a in args[k + 1:]], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)

    p = tracer()
    moving = sorted(frame_consts(0))    # per frame: every entry that holds one of these, as a command
    frm = bytearray()
    for frame in range(NF):
        c = frame_consts(frame)
        for name in moving:
            for at in p.sites[name]:
                e = p.c[at][:]
                e[4] = c[name]
                frm += struct.pack("<H", at) + p.one(e)
    npatch = sum(len(p.sites[n]) for n in moving)
    u = b"".join(struct.pack("<f", u_of(x, 320, PARS[mode])) for mode in ("PAL", "NTSC") for x in range(320))
    f32 = lambda v: f"${struct.unpack('<I', struct.pack('<f', v))[0]:08X}"
    inc = ["; baubles.inc - written by baubles.py", f"NF = {NF}", f"NPATCH = {npatch}", f"PROGLEN = {len(p.stream())}",
           f"P_ENTRIES = {p.n}", f"E_U = {p.sites['U'][0]}", f"E_DV = {p.sites['DV'][0]}",
           f"C_VTOP = {f32(TANV * (1 - 1 / 200))}", f"C_DITHER = {f32(0.25)}"]
    with open(os.path.join(out, "baubles.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    for name, data in (("baubles_prog.bin", p.stream()), ("baubles_frm.bin", frm), ("baubles_u.bin", u),
                       ("baubles_pal.bin", pal_bytes(palette()))):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    pal = palette()
    for frame in frames:
        img = render(p, frame % NF, half, PARS["PAL"])
        scale = 4 if half else 2
        rgb = bytearray()
        for row in img:
            line = b"".join(bytes(pal[c]) * scale for c in row)
            rgb += line * scale
        png(os.path.join(out, f"preview_{frame}.png"), len(img[0]) * scale, len(img) * scale, rgb)
    print(f"baubles: the tracer is {p.n} entries ({len(p.stream())} bytes); {NF} frames, {npatch} constants a frame")


if __name__ == "__main__":
    main()

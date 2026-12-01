"""globe: a snow globe whose snow the M65-MCP moves, and its data.

    python3 -I globe.py [outdir] [--preview FRAME ...]

A glass globe with a fir tree and a snowman in it, and snowflakes that are
particles: each has a place and a velocity (six FP32), and every frame one
pass of an MCP program moves it:

    the water in the globe turns (a vector, F12-F14: it spins down by
      itself) and drags the flake along; gravity pulls it down
    turbulence (F15: it dies down too) pushes it about, by three numbers
      made out of its own place
    (as far as it goes these are single commands on three registers, not
      vector commands: three additions overlap, a vector command does not)
    it moves; it stops at the snow on the ground and at the glass (where
      it loses what speed it has toward the glass)
    its pixel and its depth, for the CPU to draw

A shake (a key, the joystick) adds to the turning and the turbulence: the
snow is stirred up, and settles again.

A flake's state is an entry of the result buffer, 32 bytes, laid out so
that it is also the next frame's input: two records of 16 bytes (three
FP32 and a word that the program does not read: VFMT $09), the place and
the velocity, with the pixel and the depth in the two spare words. So the
state goes round with plain DMA copies: into the vertex array, and out of
the result window again. It lives in bank 5; the vertex array holds 512
flakes, so they go through in batches.

Writes into outdir (default: out/ beside this file):
    globe.inc       constants for ACME
    globe_prog.bin  the program, in the stream's format
    globe_pal.bin   the palette
    globe_ntsc.bin  the program's constants that differ for NTSC, as
                    commands to write into it
    globe.p, globe.n  the picture for PAL's pixels and for NTSC's (64,000
                    bytes in show.inc's order; two bytes before, for BLOAD)
    globe.dat       the flakes as the demo starts, likewise
    preview_<F>.png with --preview: frame F of a run on the host (the
                    program through an interpreter; a shake at frame 300)
"""
import math
import os
import random
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

NPART = 1280                    # flakes: batches of 512, 512 and 256
PARS = {"PAL": 16 / 15, "NTSC": 8 / 9}
FPS = {"PAL": 50.125, "NTSC": 59.94}
CX, CY, RPIX = 160, 90, 78      # the globe's middle on the screen; its inner radius in rows
TILT = math.radians(12)         # looked at from a little above
Y0, MOUND = -0.42, 0.22         # the snow on the ground: y = Y0 - MOUND (x^2 + z^2)
WALL = 0.97                     # the glass, for a flake
BOUNCE = 0.3                    # what a flake keeps of its speed toward the glass, turned round
FRICTION = 0.7                  # what it keeps of its speed along the ground, a frame
# a second's physics (a frame's are made from them for PAL and NTSC):
DRAG = 4.0                      # a flake takes up the water's speed at this rate
FALL = 0.30                     # and sinks this fast in still water (the globe's radius is 1)
SPIN_HALF, TURB_HALF = 2.2, 1.1  # seconds for the turning and the turbulence to halve
SPIN_KICK, TURB_KICK = 2.2, 55.0  # a shake: radians a second, and units a second squared

STATE_AT = 0x50000
VFMT = 0x09                     # FP32 position and one attribute word: 16 bytes

# the palette
BACK, BOKEH, TABLE, BASE, GOLD = (8, 32), (40, 16), (56, 8), (64, 12), (76, 4)
SKY, GROUND, PINE, MISC, GLINT, FLAKE = (80, 16), (96, 16), (112, 8), (120, 4), (124, 4), (128, 8)

FMOVE, FADD, FSUB, FMUL, FCMP, FMAX, FRINT, PEND, VNEXT, VEND = 0, 1, 2, 4, 7, 9, 0x0D, 0x19, 0x1A, 0x1E
W_FMUL3, W_FMA, W_FMS, W_VADD, W_VSUB, W_VSCALE, W_VDOT3, W_VCROSS, W_VNORM3, W_VIN, W_VOUT, W_PSKIP = (
    0x02, 0x03, 0x04, 0x11, 0x12, 0x14, 0x15, 0x17, 0x18, 0x25, 0x26, 0x28)
LT, EQ, GT, UN = 1, 2, 4, 8


def frame_consts(mode):
    """a frame's physics for this video mode, by name"""
    fps = FPS[mode]
    return {"K": DRAG / fps, "K1": 1 - DRAG / fps, "G": FALL / fps * DRAG / fps, "SX": RPIX / PARS[mode],
            "SPIN_DECAY": 0.5 ** (1 / (SPIN_HALF * fps)), "TURB_DECAY": 0.5 ** (1 / (TURB_HALF * fps)),
            "SPIN_KICK": SPIN_KICK / fps, "TURB_KICK": TURB_KICK / fps / fps}


class Prog:
    def __init__(self):
        self.c, self.sites = [], {}

    @property
    def n(self):
        return len(self.c)

    def r(self, op, d, s=0):
        self.c.append(["r", op, d, s, 0])

    def w(self, op, d, s, t):
        self.c.append(["w", op, d, s, t])

    def m(self, op, d, v, name=None):
        if name:
            self.sites.setdefault(name, []).append(self.n)
        self.c.append(["m", op, d, 0, float(v)])

    def skip(self, mask):
        self.c.append(["w", W_PSKIP, mask >> 4, mask & 15, 0])
        return self.n - 1

    def land(self, at):
        self.c[at][4] = self.n - at - 1
        assert self.c[at][4] <= 15

    def one(self, e):
        form, op, d, s, t = e
        if form == "r":
            return bytes([op, d << 4 | s])
        if form == "w":
            return bytes([0x90, op, d << 4 | s, t << 4])
        return bytes([0x80 + op, d << 4]) + struct.pack("<f", t)

    def stream(self):
        return b"".join(self.one(e) for e in self.c)


def program(mode="PAL"):
    """V0 the place, V1 the velocity (a frame's), V2 to work in; V3 the
    water's turning, F15 the turbulence (both the CPU's to set)"""
    p, c = Prog(), frame_consts(mode)
    p.w(W_VIN, 0, 0, 0)
    p.r(VNEXT, 0)
    p.w(W_VIN, 1, 0, 0)
    p.r(VNEXT, 0)
    p.w(W_VCROSS, 2, 3, 0)              # the water's speed here: the turning x the place
    for d in (4, 5, 6):                 # the flake takes up a part of it: v = (1 - k) v + k u
        p.m(FMUL, d, 1 - c["K"], "K1")
    for d in (8, 9, 10):
        p.m(FMUL, d, c["K"], "K")
    for i in range(3):
        p.r(FADD, 4 + i, 8 + i)
    p.m(FSUB, 5, c["G"], "G")           # gravity
    for i, k in enumerate((127.1, 311.7, 74.7)):    # three numbers between -1/2 and 1/2 out of the
        p.r(FMOVE, 8 + i, i)            #   place: a sum of its coordinates times large numbers,
        p.m(FMUL, 8 + i, k)
    p.r(FADD, 8, 9)
    p.r(FADD, 8, 10)
    p.r(FMOVE, 9, 8)                    #   that sum times two more numbers,
    p.m(FMUL, 9, 7.31)
    p.r(FMOVE, 10, 8)
    p.m(FMUL, 10, 13.73)
    for i, tmp in enumerate((3, 7, 11)):    #   and of each what is left when the whole part is taken off
        p.r(FRINT, tmp, 8 + i)
    for i, tmp in enumerate((3, 7, 11)):
        p.r(FSUB, 8 + i, tmp)
    for i in range(3):
        p.w(W_FMA, 4 + i, 8 + i, 15)    # times the turbulence: a push
    for i in range(3):
        p.r(FADD, i, 4 + i)             # it moves
    p.w(W_FMUL3, 8, 0, 0)               # the snow on the ground under it: a mound
    p.w(W_FMUL3, 9, 2, 2)
    p.w(W_FMUL3, 11, 1, 1)
    p.r(FADD, 8, 9)
    p.r(FADD, 11, 8)                    # (and how far from the middle it is, squared)
    p.m(FMUL, 8, -MOUND)
    p.m(FADD, 8, Y0)
    p.r(FCMP, 1, 8)
    j = p.skip(GT)                      # on it (or under): it lies there, and slides to a stop
    p.r(FMOVE, 1, 8)
    p.m(FMUL, 4, FRICTION)
    p.m(FMUL, 6, FRICTION)
    p.m(FMAX, 5, 0.0)
    p.land(j)
    p.m(FCMP, 11, WALL * WALL)          # the glass
    j = p.skip(LT | EQ)
    p.w(W_VNORM3, 2, 0, 0)              # outside: V2 = the way out,
    p.w(W_VDOT3, 11, 1, 2)              #   its speed that way,
    p.m(FMAX, 11, 0.0)
    p.m(FMUL, 11, 1 + BOUNCE)
    for i in range(3):
        p.w(W_FMS, 4 + i, 11, 8 + i)    #   taken off, and a little more: it comes back in
    for i in range(3):
        p.r(FMOVE, i, 8 + i)            #   from the glass
        p.m(FMUL, i, WALL)
    p.land(j)
    p.r(FMOVE, 8, 0)                    # its pixel: x,
    p.m(FMUL, 8, c["SX"], "SX")
    p.m(FADD, 8, float(CX))
    p.r(FMOVE, 9, 1)                    #   y (looked at from a little above),
    p.m(FMUL, 9, -RPIX * math.cos(TILT))
    p.r(FMOVE, 10, 2)
    p.m(FMUL, 10, RPIX * math.sin(TILT))
    p.r(FADD, 9, 10)
    p.m(FADD, 9, float(CY))
    p.r(FMOVE, 10, 2)                   #   and how far away: 1 near to 255 far
    p.m(FMUL, 10, 127.0)
    p.m(FADD, 10, 128.0)
    for i in range(3):
        p.w(W_VOUT, 0, i, 2 * i)        # the place: bytes 0-11,
    p.w(W_VOUT, 4, 8, 6)                #   x: 12-13, y: 14-15 (the first record's spare word),
    p.w(W_VOUT, 4, 9, 7)
    for i in range(3):
        p.w(W_VOUT, 0, 4 + i, 8 + 2 * i)    # the velocity: 16-27,
    p.w(W_VOUT, 4, 10, 14)              #   the depth: 28-29
    p.r(VEND, 0)
    p.r(PEND, 0)
    return p


# ---------------------------------------------------------------- the host's run of it
def fdiv(a, b):
    return a / b if b else math.inf


def run_pass(cmds, f, vin, at):
    """one pass on the registers f, its records from vin at byte at; returns the entry"""
    out = bytearray(32)
    pc = mcond = 0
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
                f[d] = a * b
            elif op == FMAX:
                f[d] = max(a, b)
            elif op == FRINT:
                f[d] = float(round(b))
            elif op == FCMP:
                mcond = LT if a < b else GT if a > b else EQ
            elif op == VNEXT:
                at += 16
            elif op == VEND:
                pass
            elif op == PEND:
                return out
            else:
                raise ValueError(op)
        elif op == W_PSKIP:
            if mcond & (d << 4 | s):
                pc += t
        elif op == W_VIN:
            f[4 * d:4 * d + 4] = list(struct.unpack_from("<3f", vin, at)) + [1.0]
        elif op == W_FMUL3:
            f[d] = f[s] * f[t]
        elif op == W_FMS:
            f[d] = f[d] - f[s] * f[t]
        elif op == W_FMA:
            f[d] = f[s] * f[t] + f[d]
        elif op in (W_VADD, W_VSUB):
            sg = 1 if op == W_VADD else -1
            f[4 * d:4 * d + 4] = [x + sg * y for x, y in zip(f[4 * s:4 * s + 4], f[4 * t:4 * t + 4])]
        elif op == W_VSCALE:
            f[4 * d:4 * d + 4] = [x * f[t] for x in f[4 * s:4 * s + 4]]
        elif op == W_VDOT3:
            f[d] = sum(f[4 * s + i] * f[4 * t + i] for i in range(3))
        elif op == W_VCROSS:
            a, b = f[4 * s:4 * s + 3], f[4 * t:4 * t + 3]
            f[4 * d:4 * d + 4] = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0], 0.0]
        elif op == W_VNORM3:
            q = fdiv(1.0, math.sqrt(sum(x * x for x in f[4 * s:4 * s + 3])))
            f[4 * d:4 * d + 4] = [x * q for x in f[4 * s:4 * s + 3]] + [f[4 * s + 3]]
        elif op == W_VOUT:
            if d == 0:
                struct.pack_into("<f", out, 2 * t, struct.unpack("<f", struct.pack("<f", f[s]))[0])
            else:
                struct.pack_into("<h", out, 2 * t, max(-32768, min(32767, round(f[s]))))
        else:
            raise ValueError(op)


def first_state():
    """the flakes as the demo starts: anywhere in the globe above the snow, at rest"""
    rnd = random.Random(2412)
    state = bytearray()
    while len(state) < 32 * NPART:
        x, y, z = (rnd.uniform(-1, 1) for _ in range(3))
        if x * x + y * y + z * z < 0.9 and y > Y0 - MOUND * (x * x + z * z) + 0.02:
            state += struct.pack("<3f4x3f4x", x, y, z, 0.0, 0.0, 0.0)
    return state


def simulate(frames, mode="PAL", n=512):
    """the first n flakes over these frames on the host (a shake at frame
    300): frame -> their (x, y, depth)"""
    p, c = program(mode), frame_consts(mode)
    state = first_state()[:32 * n]
    f = [0.0] * 16
    spin, turb, shots = [0.0, 0.0, 0.0], 0.0, {}
    for frame in range(max(frames) + 1):
        if frame == 300:                # a shake: a tumble and a spin
            spin = [c["SPIN_KICK"], 0.6 * c["SPIN_KICK"], 0.0]
            turb = c["TURB_KICK"]
        spin = [w * c["SPIN_DECAY"] for w in spin]
        turb *= c["TURB_DECAY"]
        new = bytearray()
        for k in range(n):
            f[12:16] = spin + [turb]
            new += run_pass(p.c, f, state, 32 * k)
        state = new
        if frame in frames:
            shots[frame] = [struct.unpack_from("<hh12xh", state, 32 * k + 12) for k in range(n)]
    return shots


# ---------------------------------------------------------------- the picture
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def lerp(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def palette():
    pal = [[0, 0, 0] for _ in range(256)]

    def put(group, cols):
        for j, col in enumerate(cols[:group[1]]):
            pal[group[0] + j] = [max(0, min(255, round(v))) for v in col]
    pal[1] = [255, 255, 255]
    put(BACK, [lerp((38, 14, 44), (8, 6, 22), j / 31) for j in range(32)])
    put(BOKEH, [[v * (0.35 + 0.22 * j) for v in col] for col in ((255, 190, 70), (255, 80, 60), (90, 200, 120), (110, 150, 255))
                for j in range(4)])
    put(TABLE, [lerp((46, 24, 14), (150, 92, 50), j / 7) for j in range(8)])
    put(BASE, [lerp((60, 6, 14), (236, 44, 50), (j / 11) ** 0.8) for j in range(12)])
    put(GOLD, [(110, 78, 20), (176, 130, 34), (232, 190, 70), (255, 240, 170)])
    put(SKY, [lerp((6, 16, 46), (40, 84, 132), j / 15) for j in range(16)])
    put(GROUND, [lerp((84, 104, 160), (244, 248, 255), (j / 15) ** 0.9) for j in range(16)])
    put(PINE, [lerp((6, 30, 22), (52, 150, 80), j / 7) for j in range(8)])
    put(MISC, [(255, 130, 30), (200, 30, 40), (120, 16, 26), (20, 20, 26)])     # a carrot, a scarf, coal
    put(GLINT, [(150, 186, 230), (190, 216, 244), (226, 238, 252), (255, 255, 255)])
    put(FLAKE, [lerp((255, 255, 255), (120, 146, 196), j / 7) for j in range(8)])
    return pal


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[i][ch]) for ch in range(3) for i in range(256))


def picture(mode):
    """the globe on its stand, in front of a few lights: 320 x 200 palette indices"""
    par = PARS[mode]
    rnd = random.Random(1225)
    img = [[0] * 320 for _ in range(200)]
    dith = lambda x, y, v: v * 16 > BAYER[y & 3][x & 3] + 0.5

    def level(x, y, v, n):
        f = max(0.0, min(0.9999, v)) * (n - 1)
        return min(n - 1, int(f) + (1 if dith(x, y, f - int(f)) else 0))
    for y in range(200):                # the room: darker toward the top
        for x in range(320):
            img[y][x] = BACK[0] + level(x, y, 1 - y / 230 + 0.12 * math.sin(x / 60), 32)
    for _ in range(26):                 # lights far behind, out of focus
        bx, by, br, col = rnd.randrange(320), rnd.randrange(150), rnd.uniform(5, 13), rnd.randrange(4)
        for y in range(int(by - br), int(by + br) + 1):
            for x in range(int(bx - br / par), int(bx + br / par) + 1):
                d = math.hypot((x - bx) * par, y - by) / br
                if d < 1 and 0 <= x < 320 and 0 <= y < 200 and dith(x, y, 0.55 * (1 - d * d)):
                    img[y][x] = BOKEH[0] + 4 * col + min(3, int(4 * (1 - d)))
    for y in range(176, 200):           # the table
        for x in range(320):
            img[y][x] = TABLE[0] + level(x, y, 0.75 - (y - 176) / 40 + 0.1 * math.sin(x / 9 + y), 8)
    router = RPIX + 5                   # the glass's outside, in rows
    for y in range(180, 198):           # the globe's shadow on the table
        for x in range(320):
            d = ((x - CX - 10) * par / (router * 1.15)) ** 2 + ((y - 189) / 8) ** 2
            if d < 1 and dith(x, y, 0.75 * (1 - d)):
                img[y][x] = TABLE[0]
    for y in range(152, 190):           # the stand: lacquer, a gold band
        t = (y - 152) / 38
        half = (router * (0.74 + 0.22 * t)) / par
        for x in range(int(CX - half), int(CX + half) + 1):
            u = (x - CX) / half
            shade = 0.55 + 0.4 * math.cos((u + 0.35) * 1.9) - 0.25 * t
            img[y][x] = GOLD[0] + level(x, y, shade + 0.1, 4) if 166 <= y <= 170 else BASE[0] + level(x, y, shade, 12)
    sx = lambda px: CX + RPIX / par * px
    sy = lambda py, pz: CY - RPIX * (py * math.cos(TILT) - pz * math.sin(TILT))
    snow_top = {}                       # the snow in the globe: its upper edge at each column
    for a in range(-100, 101):
        for b in range(-100, 101):
            px, pz = a / 100, b / 100
            py = Y0 - MOUND * (px * px + pz * pz)
            if px * px + py * py + pz * pz <= 1:
                x = int(sx(px))
                snow_top[x] = min(snow_top.get(x, 999), sy(py, pz))
    for y in range(CY - router - 1, CY + router + 2):
        for x in range(320):
            d = math.hypot((x - CX) * par, y - CY)
            if d > router:
                continue
            if d > RPIX + 2:            # the glass itself: a ring, lit from the upper left
                lit = 0.5 + 0.5 * ((CX - x) * par + (CY - y)) / (1.42 * d)
                img[y][x] = GLINT[0] + level(x, y, lit * 0.9, 4)
            elif y >= snow_top.get(x, 999):
                depth = (y - snow_top[x]) / 30
                img[y][x] = GROUND[0] + level(x, y, 0.95 - 0.45 * depth + 0.08 * math.sin(x / 5), 16)
            else:                       # the night in it
                img[y][x] = SKY[0] + level(x, y, 0.15 + 0.85 * (y - (CY - RPIX)) / (1.5 * RPIX), 16)

    def stands(px, pz):                 # where something at px, pz stands: its screen x and y
        return sx(px), sy(Y0 - MOUND * (px * px + pz * pz), pz)
    tx, ty = stands(0.12, 0.0)          # a fir tree: four tiers, snow on the left of each
    h = 0.95 * RPIX
    for y in range(int(ty - h), int(ty)):
        t = (y - (ty - h)) / h
        half = (0.10 + 0.90 * t) * h * 0.36 * (0.55 + 0.45 * ((t * 4.0) % 1)) / par
        for x in range(int(tx - half), int(tx + half) + 1):
            u = (x - tx) / max(half, 1)
            img[y][x] = (GROUND[0] + 12 + level(x, y, 0.5, 4) if u < -0.25 and (t * 4.0) % 1 > 0.6
                         else PINE[0] + level(x, y, 0.75 - 0.5 * u - 0.3 * ((t * 4.0) % 1), 8))
    for y in range(int(ty), int(ty + 5)):
        for x in range(int(tx - 2 / par), int(tx + 2 / par) + 1):
            img[y][x] = TABLE[0] + 2
    for dy, dx in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):   # a star on it
        img[int(ty - h) - 2 + dy][int(tx) + dx] = GOLD[0] + 3
    mx, my = stands(-0.46, -0.1)        # a snowman: two balls, coal, a carrot, a scarf
    for cy0, r in ((my - 9, 10), (my - 24, 7)):
        for y in range(int(cy0 - r), int(cy0 + r) + 1):
            for x in range(int(mx - r / par), int(mx + r / par) + 1):
                d = math.hypot((x - mx) * par, y - cy0) / r
                if d <= 1:
                    lit = 0.95 - 0.5 * d * d + 0.25 * ((mx - x) * par + (cy0 - y)) / (1.42 * r)
                    img[y][x] = GROUND[0] + level(x, y, lit, 16)
    for ex in (-2.5, 2.5):
        img[int(my - 26)][int(mx + ex / par)] = MISC[0] + 3
    for k in range(4):
        img[int(my - 23)][int(mx) + k] = MISC[0]
    for y in range(int(my - 18), int(my - 15)):
        for x in range(int(mx - 7 / par), int(mx + 7 / par) + 1):
            img[y][x] = MISC[0] + 1 + ((x + y) & 1)
    for k in (-12, -8, -4):
        img[int(my + k)][int(mx)] = MISC[0] + 3
    for y in range(CY - RPIX, CY + RPIX):   # light on the glass: an arc at the upper left, a glint lower right
        for x in range(320):
            dx, dy = (x - CX) * par / RPIX, (y - CY) / RPIX
            d, a = math.hypot(dx, dy), math.atan2(-dy, -dx)
            if 0.80 < d < 0.92 and 0.25 < a < 1.25 and dith(x, y, 0.8 * math.sin((a - 0.25) * math.pi) * (1 - abs(d - 0.86) / 0.06)):
                img[y][x] = GLINT[0] + 3
            if math.hypot(dx - 0.56, dy - 0.52) < 0.07 and dith(x, y, 0.6):
                img[y][x] = GLINT[0] + 2
    return img


def fb_bytes(img):
    fb = bytearray(64000)
    for y in range(200):
        for x in range(320):
            fb[(x >> 3) * 1600 + y * 8 + (x & 7)] = img[y][x]
    return fb


def flake_colour(depth):
    return FLAKE[0] + min(7, max(0, depth) // 32)


def png(path, w, h, rgb):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    args = sys.argv[1:]
    frames = []
    if "--preview" in args:
        k = args.index("--preview")
        frames, args = [int(a) for a in args[k + 1:]], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    p = program("PAL")
    f32 = lambda v: f"${struct.unpack('<I', struct.pack('<f', v))[0]:08X}"
    inc = ["; globe.inc - written by globe.py", f"NPART = {NPART}", f"PROGLEN = {len(p.stream())}", f"VFMT = ${VFMT:02X}",
           f"FLAKE0 = {FLAKE[0]}", f"BIG = 96"]
    ntsc, cn = bytearray(), frame_consts("NTSC")    # the entries that differ for NTSC, as commands
    for name in ("K", "K1", "G", "SX"):
        for at in p.sites[name]:
            e = p.c[at][:]
            e[4] = cn[name]
            ntsc += struct.pack("<H", at) + p.one(e)
    inc.append(f"NNTSC = {len(ntsc) // 8}")
    for mode in ("PAL", "NTSC"):
        c = frame_consts(mode)
        inc += [f"C_{k}_{mode} = {f32(v)}" for k, v in c.items()]
        inc += [f"C_HALFKICK_{mode} = {f32(0.6 * c['SPIN_KICK'])}", f"C_MKICK_{mode} = {f32(-c['SPIN_KICK'])}",
                f"C_SPINMAX_{mode} = {f32(2.5 * c['SPIN_KICK'])}", f"C_MSPINMAX_{mode} = {f32(-2.5 * c['SPIN_KICK'])}",
                f"C_TURBMAX_{mode} = {f32(2.5 * c['TURB_KICK'])}"]
    with open(os.path.join(out, "globe.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    pal = palette()
    pics = {mode: picture(mode) for mode in ("PAL", "NTSC")}
    for name, data in (("globe_prog.bin", p.stream()), ("globe_pal.bin", pal_bytes(pal)), ("globe_ntsc.bin", ntsc),
                       ("globe.p", b"\0\0" + fb_bytes(pics["PAL"])), ("globe.n", b"\0\0" + fb_bytes(pics["NTSC"])),
                       ("globe.dat", b"\0\0" + first_state())):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    if frames:
        for frame, flakes in simulate(frames).items():
            img = [row[:] for row in pics["PAL"]]
            for x, y, depth in flakes:
                for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)) if depth < 96 else ((0, 0),):
                    if 0 <= x + dx < 320 and 0 <= y + dy < 200:
                        img[y + dy][x + dx] = flake_colour(depth)
            rgb = bytearray()
            for row in img:
                rgb += b"".join(bytes(pal[c]) * 2 for c in row) * 2
            png(os.path.join(out, f"preview_{frame}.png"), 640, 400, rgb)
    print(f"globe: {NPART} flakes, {32 * NPART} bytes of them; the program is {p.n} entries")


if __name__ == "__main__":
    main()

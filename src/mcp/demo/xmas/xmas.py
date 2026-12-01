"""xmas: the Christmas demo's data (xmas.asm), prepared on the host.

    python3 -I xmas.py [outdir] [--tune] [--preview T ...]

A fir tree with baubles and gifts turns in front of a winter night, a star
spins on its top, snow falls around it, behind it and in front of it, and
now and then Santa comes by. The M65-MCP does all of the arithmetic, in six
programs:

    sincos   the sine and cosine of an angle given in turns (two Taylor
             series on half the angle, then the double-angle formulas):
             the demo has no sine table
    mkrx,    a rotation about x or y from that sine and cosine, as F0-F15
    mkry
    vertex   a pass a vertex: its pixel
    face     a pass a triangle: its colour (one light, an ambient term, a
             ramp of the palette of its own), its depth bucket, and
             whether it faces the eye; a bauble is a face too (its depth
             says where among the triangles its picture is drawn)
    snow     a pass a snowflake: it falls (and comes in again at the top),
             then its pixel, its depth and its clip codes

and the 512 KB core's extended memory holds both frame buffers ($60000 and
$70000): every pixel on the screen is shown from it, and the DMA and the
CPU draw into it. The picture behind (64,000 bytes at
$40000, copied under every frame), a palette animation (128 steps of 128
colours at $50000) and the baubles' pictures behind it are loaded from the
disk.

Writes into outdir (default: out/ beside this file):
    xmas.inc        constants for ACME
    xmas_dma.bin    the DMA lists that scatter the results into tables
    xmas_rec.bin    the records: the meshes' vertices and faces, the snow
    xmas_prog.bin   the six programs, in the stream's format
    xmas_tri.bin    the triangles' vertices, three planes of 512 bytes
    xmas_pv.bin     projection x view for PAL and for NTSC (F0-F15 each)
    xmas_pal.bin    the palette as the demo starts
    xmas_tab.bin    small tables for the drawing
    xmas_tune.bin   the tune: the melody's and the bass's steps, the notes'
                    frequencies for the SID (PAL's clock, NTSC's)
    tune.wav        with --tune: the tune as a sound file, to listen to
    xmas.pic        the picture, as a file for BLOAD (two bytes, then it)
    xmas.pal        the palette animation, the baubles' pixels and Santa's
                    pictures, likewise
    preview_<T>.png with --preview: the frame at time T as the host draws
                    it (in floating point: close to the MEGA65's, not it)

It also checks, for every angle of the turn and of the camera's sway, that
every vertex of the meshes stays on the screen (the drawing counts on it).
"""
import math
import os
import random
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- numbers
TZ = 4.6                    # the camera's distance
FOV = 40.0                  # degrees, top to bottom
TY = 0.03                   # the view's shift in y
CX, CY = 232, 100           # where the meshes' axis is on the screen
TILT0, SWAY = -13.0, 3.0    # the camera's tilt in degrees: negative looks down on the tree; it sways by SWAY
REACH = 1.7                 # the meshes are within TZ - REACH to TZ + REACH of the eye
# The faces are drawn far to near, but distance alone gets a fir tree
# wrong: a lower tier's long faces are nearer than the skirt of the tier
# above that hangs over them. So a face's place in the order is its
# distance plus what its part of the tree is "behind" by: the trunk and
# the gifts most, each tier less than the one below, the star not at all.
TIER_STEP = 0.8             # a tier is drawn as if this much nearer than the one below
BIAS_MAX = 4.1              # the largest (the depth buckets span 2 REACH + this)
BIAS_UNIT = 50              # a face's record holds it times this, a byte
NEAR, FAR = TZ - 3.3, TZ + 3.3
SNOW_R0, SNOW_R1, SNOW_H = 1.0, 3.2, 4.0    # the snow: a ring around the tree, this high
NS = 512                    # snowflakes in a layer (two layers)
VPOSEXP = 12
VFMT = 0x06                 # s16 position, normal, colour: 16 bytes
RSIZE = 16
KD, KA = 0.75, 0.25
LIGHT = (-0.50, 0.60, -0.62)    # toward the light, eye space

# time: a unit is 4,096 ticks of the CIA's clock, 4 ms; T is 16 bits of it.
# A rate is turns a unit, a multiple of 1/65536, so everything is back
# where it was when T wraps.
RATE_TREE, RATE_STAR, RATE_SWAY = 38, -114, 16
RATE_SWIRL = (6, -4)        # the snow layers turn slowly about the tree
RATE_FALL = (60, 37)        #   and fall: heights (SNOW_H) a 65,536 units
RATE_SANTA = 10             # Santa comes by every 26 s,
SANTA_SPAN, SANTA_X0 = 1750, -110   # from x0 over this many pixels (most of them off the screen),
SANTA_Y, SANTA_BOB = 84, 13         # at this height, up and down by this three times a pass

# the tables in bank 0 (the program ends below VXL)
VXL, VXH, VY = 0x9600, 0x9700, 0x9800
FCOL, FKEY, FVIS = 0x9900, 0x9B00, 0x9D00
NEXTL, NEXTH, HEADL, HEADH = 0x9F00, 0xA100, 0xA300, 0xA400
FDEP = 0xB900               # per face: its distance (a bauble's size comes from it)
SNOWTAB = (0xA500, 0xAF00)  # a layer: x low, x high, y, depth, clip codes (two pages each)
BLOB_AT = 0x3C00            # xmas_dma.bin's address in the program

# the palette
SKY, MOON, GROUND, PINE = (8, 32), (40, 8), (48, 16), (64, 8)
GREEN, BROWN, SNOW = (72, 32), (104, 8), (112, 8)
ANIM0 = 128                 # from here on the colours are animated
AUR, STAR, WARM, TEXT = (128, 16), (144, 8), (152, 8), (160, 16)
GOLD, RED, BLUE, SILVER, PINK = (176, 16), (192, 16), (208, 16), (224, 16), (240, 15)
ASTEPS = 128                # the animation's steps

# the baubles: not triangles but pictures of a lit ball (the light does not
# turn with the tree, so a ball looks the same from every side), one for
# each colour and size, copied into the frame a column at a time
BAUBLE_R = 0.10
BAUBLE_SETS = [RED, GOLD, BLUE, SILVER, PINK]
BAUBLE_H = list(range(9, 17))   # the pictures' heights in pixels: by the ball's distance
BAUBLE_COLS = 18                # columns at most
ANIM_LEN = 16 + ASTEPS * 384    # in xmas.pal: the animation, then the baubles' pixels

# ---------------------------------------------------------------- helpers


def bf(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def norm(a):
    l = math.sqrt(dot(a, a))
    return (a[0] / l, a[1] / l, a[2] / l)


def write(out, name, data):
    with open(os.path.join(out, name), "wb") as f:
        f.write(bytes(data))


def png(path, w, h, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- the meshes
class Mesh:
    def __init__(self):
        self.v, self.f, self.bias = [], [], []

    def vert(self, x, y, z):
        q = 1 << VPOSEXP                # (as the record holds it)
        self.v.append((round(x * q) / q, round(y * q) / q, round(z * q) / q))
        return len(self.v) - 1

    def face(self, a, b, c, col, ref, bias=0.0):
        """a triangle in the colours col (base, ramp); ref: a point behind it;
        bias: how far behind its distance it is drawn"""
        self.f.append((a, b, c, col, ref))
        self.bias.append(bias)

    def bauble(self, x, y, z, kind, bias=0.0):
        """a ball there, in the colours BAUBLE_SETS[kind]: a vertex, and a face
        of that vertex three times (which is how the drawing knows it)"""
        v = self.vert(x, y, z)
        self.f.append((v, v, v, kind, None))
        self.bias.append(bias)


GROUND_Y = -1.25
TIERS = [(-0.90, -0.08, 0.80, 0.0), (-0.44, 0.36, 0.64, 0.5), (0.00, 0.76, 0.48, 0.0), (0.42, 1.08, 0.33, 0.5)]
STAR_Y = 1.24


def tree_mesh():
    m = Mesh()
    # the trunk: eight sides
    bot = [m.vert(0.11 * math.cos(i * math.pi / 4), GROUND_Y, 0.11 * math.sin(i * math.pi / 4)) for i in range(8)]
    top = [m.vert(0.11 * math.cos(i * math.pi / 4), -0.80, 0.11 * math.sin(i * math.pi / 4)) for i in range(8)]
    for i in range(8):
        j = (i + 1) % 8
        m.face(bot[i], bot[j], top[j], BROWN, (0, -1.0, 0), 5 * TIER_STEP)
        m.face(bot[i], top[j], top[i], BROWN, (0, -1.0, 0), 5 * TIER_STEP)
    # four tiers: a cone each with a jagged rim of twelve points, the tips
    # hanging a little, and its underside
    tips = []
    for tier, (yb, ya, r, phase) in enumerate(TIERS):
        behind = (4 - tier) * TIER_STEP
        apex, under = m.vert(0, ya, 0), m.vert(0, yb + 0.13, 0)
        rim = []
        for i in range(12):
            a = 2 * math.pi * (i + phase) / 12
            tip = i % 2 == 0
            rr, y = (r, yb - 0.07) if tip else (0.72 * r, yb)
            rim.append(m.vert(rr * math.cos(a), y, rr * math.sin(a)))
            if tip:
                tips.append((rr * math.cos(a), y, rr * math.sin(a)))
        for i in range(12):
            j = (i + 1) % 12
            pleat = (GREEN[0] + (8 if i % 2 else 0), 24)    # lighter and darker in turn
            m.face(apex, rim[i], rim[j], pleat, (0, (ya + yb) / 2 - 0.1, 0), behind)
            m.face(under, rim[j], rim[i], GREEN, (0, ya, 0), behind)
    # baubles under the tips of the lower three tiers
    for n, k in enumerate(list(range(12)) + [12, 14, 16]):
        x, y, z = tips[k]
        # (under its tier's tip: drawn just before that tier, after the one below)
        m.bauble(0.95 * x, y - BAUBLE_R - 0.03, 0.95 * z, (n * 2 + n // 6) % 5, (4 - k // 6) * TIER_STEP + 0.05)
    # three gifts on the ground: boxes with golden lids
    for ang, (w, h, d), yaw, col in [(35, (0.34, 0.26, 0.30), 20, RED), (160, (0.28, 0.36, 0.28), 50, BLUE),
                                     (275, (0.42, 0.20, 0.28), -15, PINK)]:
        a, cy, sy = math.radians(ang), math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        cx, cz = 0.60 * math.cos(a), 0.60 * math.sin(a)
        vs = []
        for dy in (0, h):
            for dx, dz in ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)):
                vs.append(m.vert(cx + dx * cy - dz * sy, GROUND_Y + dy, cz + dx * sy + dz * cy))
        ref = (cx, GROUND_Y + h / 2, cz)
        for i in range(4):
            j = (i + 1) % 4
            m.face(vs[i], vs[j], vs[4 + j], col, ref, 5 * TIER_STEP)
            m.face(vs[i], vs[4 + j], vs[4 + i], col, ref, 5 * TIER_STEP)
        m.face(vs[4], vs[5], vs[6], GOLD, ref, 5 * TIER_STEP)
        m.face(vs[4], vs[6], vs[7], GOLD, ref, 5 * TIER_STEP)
    return m


def star_mesh():
    m = Mesh()
    c = (0, STAR_Y, 0)
    front, back = m.vert(0, STAR_Y, -0.07), m.vert(0, STAR_Y, 0.07)
    rim = []
    for i in range(10):
        a, r = math.pi / 2 + i * math.pi / 5, 0.21 if i % 2 == 0 else 0.09
        rim.append(m.vert(r * math.cos(a), STAR_Y + r * math.sin(a), 0))
    for i in range(10):
        j = (i + 1) % 10
        m.face(front, rim[i], rim[j], GOLD, c)
        m.face(back, rim[j], rim[i], GOLD, c)
    return m


def face_data(m):
    """per face: the centroid, the normal (out of the surface), the colours, the bias"""
    out = []
    for (a, b, c, col, ref), bias in zip(m.f, m.bias):
        assert 0 <= bias <= BIAS_MAX
        if ref is None:                 # a bauble: no normal, and "facing" whatever the angle
            out.append((m.v[a], (0, 0, 0), col, bias))
            continue
        pa, pb, pc = m.v[a], m.v[b], m.v[c]
        cen = tuple((pa[k] + pb[k] + pc[k]) / 3 for k in range(3))
        n = norm(cross(sub(pb, pa), sub(pc, pa)))
        if dot(n, sub(cen, ref)) < 0:
            n = (-n[0], -n[1], -n[2])
        out.append((cen, n, col, bias))
    return out


def records(meshes, snow):
    rec = bytearray()
    q = 1 << VPOSEXP
    for m in meshes:
        for p in m.v:
            rec += struct.pack("<hhhh4b4B", round(p[0] * q), round(p[1] * q), round(p[2] * q), 0, 0, 0, 0, 0, 0, 0, 0, 0)
        for cen, n, col, bias in face_data(m):  # the colour: base, ramp - 1, always facing, the bias
            rgba = (col, 0, 255, round(bias * BIAS_UNIT)) if isinstance(col, int) else (
                col[0], col[1] - 1, 0, round(bias * BIAS_UNIT))
            rec += struct.pack("<hhhh4b4B", round(cen[0] * q), round(cen[1] * q), round(cen[2] * q), 0,
                               round(n[0] * 127), round(n[1] * 127), round(n[2] * 127), 0, *rgba)
    for p in snow:
        rec += struct.pack("<hhhh4b4B", round(p[0] * q), round(p[1] * q), round(p[2] * q), 0, 0, 0, 0, 0, 0, 0, 0, 0)
    return rec


def snow_points():
    rnd = random.Random(1225)
    pts = []
    while len(pts) < NS:
        x, z = rnd.uniform(-SNOW_R1, SNOW_R1), rnd.uniform(-SNOW_R1, SNOW_R1)
        if SNOW_R0 ** 2 <= x * x + z * z <= SNOW_R1 ** 2:
            pts.append((x, rnd.uniform(-SNOW_H / 2, SNOW_H / 2 - 0.001), z))
    return pts


# ---------------------------------------------------------------- the programs
FMOVE, FADD, FSUB, FSUBR, FMUL, FCMP, FMAX = 0x00, 0x01, 0x02, 0x03, 0x04, 0x07, 0x09
FNEG, FRINT, FRECIP, FXCHG, FCONST, PEND, VNEXT, VCLIP, VEND = 0x0C, 0x0D, 0x13, 0x14, 0x15, 0x19, 0x1A, 0x1C, 0x1E
W_FMUL3, W_VDOT3, W_VDOT4, W_MXV, W_VIN, W_VOUT, W_VOUTC, W_PSKIP = 0x02, 0x15, 0x16, 0x22, 0x25, 0x26, 0x27, 0x28


class Prog:
    def __init__(self):
        self.b, self.n = bytearray(), 0

    def r(self, op, d, s=0):            # a register form
        self.b += bytes([op, d << 4 | s])
        self.n += 1

    def w(self, op, d, s, t):           # a wide form
        self.b += bytes([0x90, op, d << 4 | s, t << 4])
        self.n += 1

    def m(self, op, d, v):              # a memory form (op: as the register form): Fd = Fd op v
        self.b += bytes([0x80 + op, d << 4]) + struct.pack("<I", bf(v))
        self.n += 1


def programs():
    p, at = Prog(), {}
    # sincos: F15 an angle in turns; F12 = its cosine, F13 = its sine
    at["P_SINCOS"] = p.n
    p.r(FRINT, 14, 15)                  # the whole turns
    p.r(FSUB, 15, 14)                   # -1/2 to 1/2 of a turn
    p.m(FMUL, 15, math.pi)              # h: half the angle, -pi/2 to pi/2
    p.w(W_FMUL3, 14, 15, 15)            # h^2
    p.m(FMOVE, 13, 1 / 362880)          # sin h = h (1 - h^2/3! + h^4/5! - h^6/7! + h^8/9!)
    for c in (-1 / 5040, 1 / 120, -1 / 6, 1.0):
        p.r(FMUL, 13, 14)
        p.m(FADD, 13, c)
    p.r(FMUL, 13, 15)
    p.m(FMOVE, 12, -1 / 3628800)        # cos h = 1 - h^2/2! + h^4/4! - h^6/6! + h^8/8! - h^10/10!
    for c in (1 / 40320, -1 / 720, 1 / 24, -1 / 2, 1.0):
        p.r(FMUL, 12, 14)
        p.m(FADD, 12, c)
    p.w(W_FMUL3, 11, 13, 13)            # sin^2 h
    p.r(FMUL, 13, 12)                   # sin h cos h
    p.r(FMUL, 12, 12)                   # cos^2 h
    p.r(FADD, 13, 13)                   # the sine: 2 sin h cos h
    p.r(FSUB, 12, 11)                   # the cosine: cos^2 h - sin^2 h
    p.r(PEND, 0)

    def rotation(name, places):         # F0-F15 a rotation: places the four entries, the rest 0 and 1
        at[name] = p.n
        for op, d, s in places:
            p.r(op, d, s)
        for d in range(16):
            if d not in [x[1] for x in places]:
                p.r(FCONST, d, 1 if d in (0, 5, 10, 15) else 0)
        p.r(PEND, 0)
    # Rx: [1 0 0 0][0 c -s 0][0 s c 0][0 0 0 1]; Ry: [c 0 s 0][0 1 0 0][-s 0 c 0][0 0 0 1]
    rotation("P_MKRX", [(FMOVE, 5, 12), (FMOVE, 10, 12), (FMOVE, 9, 13), (FNEG, 6, 13)])
    rotation("P_MKRY", [(FMOVE, 0, 12), (FMOVE, 10, 12), (FMOVE, 2, 13), (FNEG, 8, 13)])

    # the vertex program: V0 the position, V1 clip space, F8 1/w
    at["P_VTX"] = p.n
    p.w(W_VIN, 0, 0, 0)                 # V0 = the position
    p.w(W_MXV, 1, 0, 0)                 # V1 = M x V0
    p.r(FRECIP, 8, 7)                   # 1 / w
    p.w(W_FMUL3, 9, 4, 8)               # x / w
    p.w(W_FMUL3, 10, 5, 8)              # y / w
    p.m(FMUL, 9, 160.0)
    p.m(FMUL, 10, -100.0)
    p.m(FADD, 9, float(CX))
    p.m(FADD, 10, float(CY))
    p.w(W_VOUT, 4, 9, 0)                # the pixel's x, s16, bytes 0-1
    p.w(W_VOUT, 4, 10, 1)               # its y, bytes 2-3
    p.r(VEND, 0)
    p.r(VNEXT, 0)
    p.r(PEND, 0)

    # the face program: V0 the centroid C, V1 the normal N, V2 the result
    # (the colour's base in F8, its ramp in F9, in F10 what makes a bauble
    # face the eye always, in F11 the bias), V3 the matrix's row 3
    at["P_FACE"] = p.n
    p.w(W_VIN, 2, 0, 2)                 # V2 = the colour: base / 256, (ramp - 1) / 256
    p.w(W_VIN, 0, 0, 0)                 # V0 = C, 1
    p.w(W_VIN, 1, 0, 1)                 # V1 = N, 0
    p.w(W_VDOT4, 7, 0, 3)               # F7 = the centroid's w: its distance
    p.w(W_VDOT3, 3, 1, 0)               # F3 = N . C
    p.r(FMOVE, 0, 4)                    # V0 = N
    p.r(FMOVE, 1, 5)
    p.r(FMOVE, 2, 6)
    at["FPATCH"] = p.n                  # six constants, rewritten for every mesh a frame:
    for d in (0, 1, 2):
        p.m(FMUL, d, 0.0)               #   the light (object space, times kd)
    for d in (4, 5, 6):
        p.m(FMUL, d, 0.0)               #   the eye (object space)
    p.r(FADD, 0, 1)
    p.r(FADD, 4, 5)
    p.r(FADD, 0, 2)                     # N . L
    p.r(FADD, 4, 6)                     # N . E
    p.m(FMAX, 0, 0.0)
    p.r(FSUB, 4, 3)                     # N . (E - C): facing the eye if > 0
    p.m(FADD, 0, KA)                    # the light on it, KA to 1
    p.m(FMUL, 4, 64.0)
    p.r(FMUL, 0, 9)                     # into its ramp
    p.r(FMOVE, 9, 7)
    p.m(FMUL, 11, 256 / BIAS_UNIT)      # the face's bias (the colour's fourth byte)
    p.r(FADD, 8, 0)                     # the palette index / 256
    p.m(FSUB, 9, TZ - REACH)            # its distance, from the nearest there is
    p.r(FADD, 10, 4)                    # facing: > 0
    p.r(FADD, 11, 9)                    # its place in the order: the distance and the bias
    p.r(FXCHG, 9, 11)
    p.m(FMUL, 9, 1 / (2 * REACH + BIAS_MAX))    # the bucket / 256,
    p.m(FMUL, 11, 1 / (2 * REACH))      #   and the distance itself / 256 (a bauble's size)
    p.w(W_VOUTC, 0, 2, 0)               # index, bucket, facing, distance as bytes 0-3 (x 256, 0-255)
    p.r(VEND, 0)
    p.r(VNEXT, 0)
    p.r(PEND, 0)

    # the snow program: F12 how far this layer has fallen (0 to SNOW_H)
    at["P_SNOW"] = p.n
    p.w(W_VIN, 0, 0, 0)                 # V0 = the flake
    p.r(FADD, 1, 12)                    # fallen (the matrix has y pointing up: the records' y is the fall)
    p.m(FCMP, 1, SNOW_H / 2)
    p.w(W_PSKIP, 0, 3, 1)               # still inside: skip the next
    p.m(FSUB, 1, SNOW_H)                # out at one end: in again at the other
    p.w(W_MXV, 1, 0, 0)                 # V1 = clip space
    p.r(FRECIP, 8, 7)
    p.r(VCLIP, 0, 1)                    # its clip codes: byte 30
    p.w(W_FMUL3, 9, 4, 8)
    p.w(W_FMUL3, 10, 5, 8)
    p.r(FMOVE, 11, 7)
    p.m(FMUL, 9, 160.0)
    p.m(FMUL, 10, -100.0)
    p.m(FSUB, 11, NEAR)
    p.m(FADD, 9, 160.0)
    p.m(FADD, 10, 100.0)
    p.m(FMUL, 11, 1 / (FAR - NEAR))
    p.w(W_VOUT, 4, 9, 0)                # x, y: s16
    p.w(W_VOUT, 4, 10, 1)
    p.w(W_VOUT, 3, 11, 2)               # the depth, 0 near to 1 far: u16, bytes 4-5
    p.r(VEND, 0)
    p.r(VNEXT, 0)
    p.r(PEND, 0)
    at["P_END"] = p.n
    assert p.n <= 255 and at["FPATCH"] < 256
    return p.b, at


# ---------------------------------------------------------------- matrices (the host's own, for the checks)
def pv_matrix(par):
    """projection x view for pixels of this width over height"""
    fy = 1 / math.tan(math.radians(FOV / 2))
    fx = fy / 1.6 / par
    a, b = FAR / (FAR - NEAR), -FAR * NEAR / (FAR - NEAR)
    return [fx, 0, 0, 0, 0, fy, 0, fy * TY, 0, 0, a, a * TZ + b, 0, 0, 1, TZ]


def mmul(a, b):
    return [sum(a[4 * r + k] * b[4 * k + c] for k in range(4)) for r in range(4) for c in range(4)]


def rot_x(t):
    c, s = math.cos(t), math.sin(t)
    return [1, 0, 0, 0, 0, c, -s, 0, 0, s, c, 0, 0, 0, 0, 1]


def rot_y(t):
    c, s = math.cos(t), math.sin(t)
    return [c, 0, s, 0, 0, 1, 0, 0, -s, 0, c, 0, 0, 0, 0, 1]


def mxv(m, p):
    return [m[4 * r] * p[0] + m[4 * r + 1] * p[1] + m[4 * r + 2] * p[2] + m[4 * r + 3] for r in range(4)]


PARS = {"PAL": 16 / 15, "NTSC": 8 / 9}


def check_on_screen(meshes):
    """every vertex on the screen, whatever the turn and the sway; returns the extremes"""
    lo, hi = [999, 999], [-999, -999]
    for mode, par in PARS.items():
        pv = pv_matrix(par)
        for tilt in (TILT0 - SWAY, TILT0, TILT0 + SWAY):
            pvr = mmul(pv, rot_x(math.radians(tilt)))
            for k in range(128):
                m = mmul(pvr, rot_y(2 * math.pi * k / 128))
                for mesh in meshes:
                    balls = {f[0] for f in mesh.f if f[4] is None}
                    for n, p in enumerate(mesh.v):
                        c = mxv(m, p)
                        x, y = CX + 160 * c[0] / c[3], CY - 100 * c[1] / c[3]
                        if not (TZ - REACH < c[3] < TZ + REACH):
                            sys.exit(f"xmas: a vertex is outside the depth buckets (w {c[3]:.2f})")
                        for d in (-11, 11) if n in balls else (0,):
                            lo, hi = [min(lo[0], x + d), min(lo[1], y + d)], [max(hi[0], x + d), max(hi[1], y + d)]
    if lo[0] < 2 or lo[1] < 2 or hi[0] > 317 or hi[1] > 197:
        sys.exit(f"xmas: the meshes leave the screen: x {lo[0]:.1f} to {hi[0]:.1f}, y {lo[1]:.1f} to {hi[1]:.1f}")
    return lo, hi


# ---------------------------------------------------------------- the palette and its animation
def ramp(col, n, lo=0.10, shine=0.0):
    """n colours from dark to col; the brightest shine of them go toward white"""
    out = []
    for j in range(n):
        g = lo + (1 - lo) * ((j + 1) / n) ** 0.85
        c = [col[k] * g for k in range(3)]
        t = (j + 1) / n
        if shine and t > 1 - shine:
            u = ((t - (1 - shine)) / shine) ** 2
            c = [c[k] + (255 - c[k]) * u * 0.85 for k in range(3)]
        out.append(c)
    return out


def lerp(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def grad(stops, t):
    """a colour from stops [(position, colour), ...], t 0 to 1"""
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return lerp(c0, c1, (t - p0) / (p1 - p0) if p1 > p0 else 0)
    return list(stops[-1][1])


SKY_STOPS = [(0, (3, 4, 22)), (0.45, (10, 14, 52)), (0.8, (26, 40, 92)), (1, (52, 84, 128))]
TEXT_STOPS = [(0, (255, 176, 20)), (0.2, (255, 232, 110)), (0.3, (255, 255, 236)), (0.4, (255, 232, 110)),
              (0.6, (255, 150, 16)), (0.8, (236, 70, 40)), (1, (255, 176, 20))]
AUR_STOPS = [(0, (40, 230, 120)), (0.35, (40, 220, 200)), (0.6, (120, 110, 240)), (0.8, (190, 80, 220)),
             (1, (40, 230, 120))]
LAMPS = [(255, 70, 50), (70, 255, 90), (90, 150, 255), (255, 220, 70)]


def palette(step):
    """the 256 colours at this step of the animation, as r, g, b"""
    pal = [[0, 0, 0] for _ in range(256)]
    u = step / ASTEPS                   # 0 to 1 round the loop
    wave = lambda cycles, phase=0.0: 0.5 + 0.5 * math.sin(2 * math.pi * (cycles * u + phase))

    def put(group, cols):
        for j, c in enumerate(cols[:group[1]]):
            pal[group[0] + j] = [max(0, min(255, round(v))) for v in c]
    pal[1] = [255, 255, 255]
    pal[2], pal[3] = [226, 186, 132], [236, 52, 46]     # Santa's pictures: skin and antlers, red,
    pal[4], pal[5] = [158, 102, 60], [100, 62, 38]      #   the reindeer, its far legs,
    pal[6], pal[7] = [236, 192, 72], [44, 150, 74]      #   gold, the sack,
    pal[120] = [18, 18, 26]                             #   and black (0 is "nothing")
    put(SKY, [grad(SKY_STOPS, j / 31) for j in range(32)])
    put(MOON, ramp((255, 244, 200), 8, lo=0.45))
    put(GROUND, [lerp((30, 44, 96), (236, 244, 255), (j / 15) ** 0.9) for j in range(16)])
    put(PINE, [(6, 14, 26), (10, 24, 34), (14, 34, 40), (22, 50, 52), (40, 26, 20), (62, 40, 26), (88, 58, 36), (120, 82, 50)])
    put(GREEN, ramp((40, 190, 76), 32, lo=0.10))
    put(BROWN, ramp((150, 92, 48), 8, lo=0.25))
    put(SNOW, [lerp((70, 84, 124), (255, 255, 255), j / 7) for j in range(8)])
    # animated: the aurora (a wave of light runs along it), the stars and
    # the lamps (each to its own beat), the lettering (its colours run
    # through it), and the baubles' and gifts' colours, lit up in turn
    put(AUR, [[v * (0.30 + 0.70 * (0.5 + 0.5 * math.cos(2 * math.pi * (j / 16 - u))) ** 1.5)
               for v in grad(AUR_STOPS, j / 16)] for j in range(16)])
    put(STAR, [lerp((40, 48, 90), (255, 255, 255), 0.25 + 0.75 * wave(1 + j % 3, j * 0.37) ** 2) for j in range(8)])
    put(WARM, [[v * (0.80 + 0.20 * wave(3 + j, j * 0.23)) for v in (255, 196 - 22 * j, 70 - 10 * j)] for j in range(4)]
        + [[v * (0.12 + 0.88 * (wave(2, j * 0.25) > 0.45)) for v in LAMPS[j]] for j in range(4)])
    put(TEXT, [grad(TEXT_STOPS, (j / 16 + 2 * u) % 1) for j in range(16)])
    put(GOLD, [[v * (0.86 + 0.14 * wave(4)) for v in c] for c in ramp((255, 196, 40), 16, lo=0.22, shine=0.3)])
    for k, (group, col) in enumerate([(RED, (240, 36, 44)), (BLUE, (48, 110, 255)), (SILVER, (200, 214, 232)),
                                      (PINK, (240, 60, 190))]):
        glow = 0.74 + 0.36 * max(0.0, math.sin(2 * math.pi * (2 * u - k / 4))) ** 2
        put(group, [[v * glow for v in c] for c in ramp(col, group[1], lo=0.14, shine=0.3)])
    return pal


def pal_bytes(pal, first=0, count=256):
    """red, green and blue planes, each byte's nybbles swapped (as the registers want them)"""
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[first + i][ch]) for ch in range(3) for i in range(count))


# ---------------------------------------------------------------- Santa: pictures drawn into the frame
# A sleigh (two frames: an arm up, an arm down) and a reindeer (its body,
# and four frames of legs: a gallop), 21 rows each. They are copied into
# the frame a column at a time before the tree is drawn, so Santa passes
# behind it; a pixel of 0 is left out (the DMA's transparent value).
SANTA_ROWS = 21
SLEIGH = """
................................
...........RRW..................
..........RRRR..................
....GG...WWWWWW.................
...GGGG..sssks..................
..GGGGGG.sWWWW..................
..GGGGGG.WWWWW.{a}
..GGGGGGRRRWWRR{b}
..GGGGGRRRRRRRR{c}
.RGGGGRRRkkkRRRR..sssssssssssss.
.RRRRRRRRRRRRRRRRR..............
.RRRRRRRRRRRRRRRRRR........gg...
.RRRgggggggggggRRRRR......g..g..
..RRRRRRRRRRRRRRRRRRR.....g..g..
...RRRRRRRRRRRRRRRRRRR....g.g...
....RRRRRRRRRRRRRRRRRRRggggg....
......g.........g...............
......g.........g.........gg....
.g....g.........g........g.g....
.gggggggggggggggggggggggggg.....
................................
"""
SLEIGH_ARM = (("s................", "ss...............", "..s.............."),      # down, to the reins
              (".ss..............", "s................", "................."))      # up
DEER_BODY = """
...................a.a..
................a..a.a..
................a.aa.a..
.................aaa....
.................bb.....
................bbbbb...
...............bbbbkbbb.
...............bbbbbbbbr
..............bbbbbbb...
.w...........bbbbbb.....
.wb.bbbbbbbbbbbbbb......
..bbbbbbbbbbbbbbbb......
..bbbbbbbbbbbbbbbb......
..bbbbbddddddbbbb.......
"""
DEER_LEGS = ("""
..bbd.........dbb.......
.bb.d..........d.bb.....
bb...d..........d..bb...
k.....d..........d...bb.
.......k..........k....k
........................
........................
""", """
..bbd........dbb........
..bb.d.......d.bb.......
..b...d......d..bb......
.bb....d.....d...b......
.k.....k.....k...bk.....
........................
........................
""", """
...bbd......dbb.........
....bbd....dbb..........
.....bbd..dbb...........
......kd..dk............
........................
........................
........................
""", """
..bbd........dbb........
.bb..d......d..bb.......
.b...d.....d....b.......
.bb...d....d....bb......
..k...k....k.....k......
........................
........................
""")
DEER_BOB = (0, -1, -2, -1)      # a frame's reindeer: this many rows down
SANTA_INK = {".": 0, "R": 3, "G": 7, "W": 1, "s": 2, "k": 120, "g": 6, "b": 4, "d": 5, "a": 2, "w": 1}


def santa_pictures():
    """the pictures as rows of palette indices: two sleighs, four reindeer,
    and the four again with a red nose (the one in front)"""
    def rows(art, width, nose):
        out = [[(nose if ch == "r" else SANTA_INK[ch]) for ch in row] for row in art.split()]
        assert len(out) == SANTA_ROWS and all(len(r) == width for r in out), "a picture is 21 rows"
        return out
    sleighs = [rows(SLEIGH.format(a=arm[0], b=arm[1], c=arm[2]), 32, 0) for arm in SLEIGH_ARM]
    deer = [rows(DEER_BODY + legs, 24, SANTA_INK["b"]) for legs in DEER_LEGS]
    lead = [rows(DEER_BODY + legs, 24, RED[0] + 14) for legs in DEER_LEGS]     # (the palette's red: it glows)
    return sleighs, deer, lead


def by_columns(pic):
    return bytes(pic[r][c] for c in range(len(pic[0])) for r in range(SANTA_ROWS))


# ---------------------------------------------------------------- the tune
# "Jingle Bells" (J. L. Pierpont, 1857): the chorus, then the verse, 32
# bars of eight steps (a step is an eighth note). Three voices of a SID:
# the melody, a bass on the beats (a bar's chord: its root and its fifth
# in turn), and a tick of noise on every beat for the sleigh's bells.
TUNE_STEP = 37                  # a step in units of time (4 ms): 148 ms
TUNE_GATE = 29                  # the melody's note is let go this far into its step, if another follows
CHORUS = """E5:2 E5:2 E5:4 | E5:2 E5:2 E5:4 | E5:2 G5:2 C5:3 D5:1 | E5:8 |
            F5:2 F5:2 F5:3 F5:1 | F5:2 E5:2 E5:2 E5:1 E5:1 | E5:2 D5:2 D5:2 E5:2 | D5:4 G5:4 |
            E5:2 E5:2 E5:4 | E5:2 E5:2 E5:4 | E5:2 G5:2 C5:3 D5:1 | E5:8 |
            F5:2 F5:2 F5:3 F5:1 | F5:2 E5:2 E5:2 E5:1 E5:1 | G5:2 G5:2 F5:2 D5:2 | C5:8"""
VERSE = """G4:2 E5:2 D5:2 C5:2 | G4:6 G4:1 G4:1 | G4:2 E5:2 D5:2 C5:2 | A4:8 |
           A4:2 F5:2 E5:2 D5:2 | B4:8 | G5:2 G5:2 F5:2 D5:2 | E5:8 |
           G4:2 E5:2 D5:2 C5:2 | G4:8 | G4:2 E5:2 D5:2 C5:2 | A4:6 A4:2 |
           A4:2 F5:2 E5:2 D5:2 | G5:2 G5:2 G5:2 G5:2 | A5:2 G5:2 F5:2 D5:2 | C5:4 G5:4"""
CHORDS = "C C C C F C D G C C C C F C G C" + " " + "C C C F F G G C C C C F F C G C"
BASS = {"C": ("C3", "G3"), "F": ("F3", "C4"), "G": ("G3", "D3"), "D": ("D3", "A3")}
SID_CLOCK = {"PAL": 985248.0, "NTSC": 1022727.0}


def midi(name):
    return 12 * (int(name[-1]) + 1) + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[name[0]]


def tune():
    """per step the melody's and the bass's note (0: the one before goes on),
    as numbers from 1 into the table of notes; and that table (MIDI numbers)"""
    lead, bass = [], []
    for bar in (CHORUS + " | " + VERSE).split("|"):
        steps = []
        for note in bar.split():
            name, length = note.split(":")
            steps += [midi(name)] + [0] * (int(length) - 1)
        assert len(steps) == 8, f"a bar is eight steps: {bar}"
        lead += steps
    for chord in CHORDS.split():
        root, fifth = (midi(n) for n in BASS[chord])
        bass += [root, 0, fifth, 0, root, 0, fifth, 0]
    assert len(lead) == len(bass) == 256
    notes = sorted(set(lead + bass) - {0})
    return [notes.index(n) + 1 if n else 0 for n in lead], [notes.index(n) + 1 if n else 0 for n in bass], notes


def tune_bytes():
    """for the program: the melody's 256 steps, the bass's, then the notes'
    frequencies as the SID wants them, low bytes and high bytes, for PAL's
    clock and for NTSC's (entry 0 of each is not a note)"""
    lead, bass, notes = tune()
    out = bytes(lead) + bytes(bass)
    for mode in ("PAL", "NTSC"):
        reg = [0] + [round(440.0 * 2 ** ((n - 69) / 12) * 16777216 / SID_CLOCK[mode]) for n in notes]
        out += bytes(v & 255 for v in reg) + bytes(v >> 8 for v in reg)
    return out, len(notes) + 1


def tune_wav(path, loops=1):
    """the tune as a sound file, to listen to on the host: a square wave, a
    triangle and ticks of noise, roughly what the SID is told to play"""
    import random as rnd
    import wave
    rate, step = 22050, TUNE_STEP * 4096 / SID_CLOCK["NTSC"]
    lead, bass, notes = tune()
    hz = lambda k: 440.0 * 2 ** ((notes[k - 1] - 69) / 12)
    n = int(256 * step * rate)
    out = [0.0] * n
    for voice, score in (("lead", lead), ("bass", bass)):
        k = 0
        while k < 256:
            if not score[k]:
                k += 1
                continue
            length = 1
            while k + length < 256 and not score[k + length]:
                length += 1
            f, t0 = hz(score[k]), int(k * step * rate)
            held = (length - 1 + TUNE_GATE / TUNE_STEP) * step if voice == "lead" else length * step
            for i in range(int((held + 0.25) * rate)):
                t = i / rate
                env = (0.35 + 0.65 * math.exp(-t / 0.25)) * (1 if t < held else math.exp(-(t - held) / 0.06))
                ph = (f * t) % 1
                w = (1 if ph < 0.5 else -1) * 0.22 if voice == "lead" else (4 * abs(ph - 0.5) - 1) * 0.30
                if t0 + i < n:
                    out[t0 + i] += w * env
            k += length
    noise = rnd.Random(1)
    for k in range(0, 256, 2):
        t0 = int(k * step * rate)
        for i in range(int(0.03 * rate)):
            out[t0 + i] += noise.uniform(-1, 1) * 0.12 * math.exp(-i / rate / 0.008)
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 30000)) for v in out) * loops)


# ---------------------------------------------------------------- the baubles' pictures
def bauble_size(w):
    """which of BAUBLE_H a ball at distance w gets"""
    h = 2 * BAUBLE_R * 100 / math.tan(math.radians(FOV / 2)) / w
    return max(0, min(len(BAUBLE_H) - 1, round(h) - BAUBLE_H[0]))


def bauble_shape(size, par):
    """the picture's columns for pixels of this width over height: per
    column its first row and its rows, and per pixel the light on it (0 to
    1) or None for the cap it hangs by"""
    h = BAUBLE_H[size]
    wd = min(BAUBLE_COLS, max(3, round(h / par)))
    le = norm(LIGHT)
    hv = norm((le[0], le[1], le[2] - 1))            # halfway between the light and the eye
    cols = []
    for c in range(wd):
        x = (c + 0.5 - wd / 2) / (wd / 2)
        rows = []
        for r in range(h):
            y = (r + 0.5 - h / 2) / (h / 2)
            if x * x + y * y <= 1:
                n = (x, -y, -math.sqrt(1 - x * x - y * y))
                v = KA * 0.6 + 0.80 * max(dot(n, le), 0) + 0.75 * max(dot(n, hv), 0) ** 28
                rows.append((r, None if r < 2 and abs(x) < 0.3 else min(1.0, v)))
        cols.append(rows)
    return wd, h, cols


def baubles(data_at):
    """the tables for the program (for PAL, then for NTSC: 408 bytes each) and
    the pixels (for bank 5, from data_at there)"""
    tables, data = bytearray(), bytearray()
    for mode in ("PAL", "NTSC"):
        shapes = [bauble_shape(k, PARS[mode]) for k in range(len(BAUBLE_H))]
        at = []
        for group in BAUBLE_SETS:
            for wd, h, cols in shapes:
                at.append(data_at + len(data))
                for c, rows in enumerate(cols):
                    for r, v in rows:
                        if v is None:
                            data.append(GOLD[0] + 9)
                        else:
                            f = v * (group[1] - 1)
                            i = int(f)
                            data.append(group[0] + min(group[1] - 1, i + (f - i > (BAYER[r & 3][c & 3] + 0.5) / 16)))
        assert data_at + len(data) <= 0x10000, "the baubles' pixels do not fit in bank 5"
        tables += bytes(s[0] for s in shapes) + bytes(s[0] // 2 for s in shapes) + bytes(s[1] // 2 for s in shapes)
        tables += b"".join(struct.pack("<H", a) for a in at)
        for wd, h, cols in shapes:                  # per column: its first row, its rows
            tables += b"".join(bytes([rows[0][0], len(rows)]) for rows in cols) + bytes(2 * (BAUBLE_COLS - wd))
    by_bucket = bytes(bauble_size(TZ - REACH + (b + 0.5) / 256 * 2 * REACH) for b in range(256))
    return tables, data, by_bucket


# ---------------------------------------------------------------- the picture
FONT = {
    "A": "01110 10001 10001 11111 10001 10001 10001", "C": "01110 10001 10000 10000 10000 10001 01110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "G": "01110 10001 10000 10111 10001 10001 01111",
    "H": "10001 10001 10001 11111 10001 10001 10001", "I": "01110 00100 00100 00100 00100 00100 01110",
    "K": "10001 10010 10100 11000 10100 10010 10001", "M": "10001 11011 10101 10101 10001 10001 10001",
    "P": "11110 10001 10001 11110 10000 10000 10000", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "Y": "10001 10001 01010 00100 00100 00100 00100", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "-": "00000 00000 00000 11111 00000 00000 00000",
    "+": "00000 00100 00100 11111 00100 00100 00000", " ": "00000 00000 00000 00000 00000 00000 00000",
}
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def text_mask(text, scale):
    """the text's pixels as a set of (x, y); scaled letters get their corners rounded"""
    cells = set()
    for n, ch in enumerate(text):
        for r, row in enumerate(FONT[ch].split()):
            for c, bit in enumerate(row):
                if bit == "1":
                    cells.add((n * 6 + c, r))
    if scale == 1:
        return cells
    pix = set()
    w = len(text) * 6
    for cy in range(7):
        for cx in range(w):
            on = (cx, cy) in cells
            for sy in range(scale):
                for sx in range(scale):
                    dx = -1 if sx == 0 else 1 if sx == scale - 1 else 0
                    dy = -1 if sy == 0 else 1 if sy == scale - 1 else 0
                    keep = on
                    if dx and dy:           # a corner: off on an outer corner, on in an inner one
                        a, b = (cx + dx, cy) in cells, (cx, cy + dy) in cells
                        keep = (on and (a or b)) or (not on and a and b)
                    if keep:
                        pix.add((cx * scale + sx, cy * scale + sy))
    return pix


def picture(shadow_at):
    """the winter night, 320 x 200 palette indices; shadow_at: where the tree stands (x, y)"""
    rnd = random.Random(2412)
    img = [[0] * 320 for _ in range(200)]

    def dith(x, y, v):                  # v 0 to 1 against the pattern
        return v * 16 > BAYER[y & 3][x & 3] + 0.5

    def level(x, y, v, n):              # v 0 to 1 as one of n levels, dithered
        f = max(0.0, min(0.9999, v)) * (n - 1)
        i = int(f)
        return min(n - 1, i + (1 if dith(x, y, f - i) else 0))
    far = lambda x: 132 + 9 * math.sin(x / 47 + 0.6) + 5 * math.sin(x / 19 + 2)
    mid = lambda x: 148 + 7 * math.sin(x / 61 + 2.2) + 3 * math.sin(x / 23)
    near = lambda x: 164 + 6 * math.sin(x / 83 + 4.0) + 2 * math.sin(x / 29 + 1)
    # the sky, and the aurora in it: two curtains
    for y in range(200):
        for x in range(320):
            img[y][x] = SKY[0] + level(x, y, (y / 150) ** 1.15, 32)
            a = 0.0
            for yc, h, k in ((58 + 20 * math.sin(x / 52 + 0.5) + 7 * math.sin(x / 17), 26, 1.0),
                             (92 + 14 * math.sin(x / 38 + 2.4), 17, 0.6)):
                d = (y - yc) / h
                if -1.6 < d < 1:
                    rays = 0.55 + 0.45 * math.sin(x * 0.55 + 3 * math.sin(x / 23))
                    a = max(a, k * rays * (math.exp(-d * d * 3.0) if d > 0 else math.exp(-d * d * 1.1)))
            if dith(x, y, a * 0.85):
                img[y][x] = AUR[0] + int(x / 4.5 + y / 9 + 2 * math.sin(x / 31)) % 16
    for _ in range(170):                # the stars, a few of them crosses
        x, y = rnd.randrange(320), rnd.randrange(128)
        c = STAR[0] + rnd.randrange(8)
        img[y][x] = c
        if rnd.random() < 0.12 and 1 <= x < 319 and 1 <= y:
            img[y - 1][x] = img[y + 1][x] = img[y][x - 1] = img[y][x + 1] = c
    for y in range(72, 112):            # the moon, a crescent, its glow around it
        for x in range(26, 66):
            d, d2 = math.hypot(x - 46, y - 92), math.hypot(x - 52.5, y - 88)
            if d < 12.5 and d2 > 11.5:
                img[y][x] = MOON[0] + level(x, y, 0.55 + 0.45 * (1 - d / 12.5), 8)
            elif 12.5 <= d < 19 and dith(x, y, 0.45 * (1 - (d - 12.5) / 6.5)):
                img[y][x] = SKY[0] + 31

    def hill(f, dark, bright):          # snow from f down, lighter toward the crest
        for x in range(320):
            top = f(x)
            for y in range(max(0, int(top)), 200):
                v = dark + (bright - dark) * math.exp(-(y - top) / 14)
                img[y][x] = GROUND[0] + level(x, y, v + 0.04 * math.sin(x / 7 + y / 3), 16)

    def pine(x0, base, h, shade):       # a fir against the sky, snow on its left
        for y in range(int(base - h), int(base)):
            t = (y - (base - h)) / h
            half = (0.18 + 0.82 * t) * h * 0.30 * (0.62 + 0.38 * ((t * 4.2) % 1))
            for x in range(int(x0 - half), int(x0 + half) + 1):
                if 0 <= x < 320 and 0 <= y < 200:
                    img[y][x] = PINE[0] + shade + (1 if x < x0 - half * 0.35 and dith(x, y, 0.5) else 0)
        for y in range(int(base), int(base + h * 0.10)):
            if 0 <= y < 200:
                img[y][int(x0)] = PINE[0]
    hill(far, 0.22, 0.42)
    for x0, h in ((8, 22), (24, 30), (97, 19), (112, 26), (128, 17), (150, 21), (305, 24), (316, 18)):
        pine(x0, far(x0) + 2, h, 0)
    hill(mid, 0.30, 0.62)
    # a cabin on the middle hill: lit windows, snow on its roof, smoke
    bx, by = 58, int(mid(70)) + 3
    for y in range(by - 15, by):
        for x in range(bx, bx + 28):
            img[y][x] = PINE[0] + 4 + ((x + y) % 5 == 0) + (y % 4 == 0)
    for r in range(12):
        for x in range(bx - 3 + r, bx + 31 - r):
            img[by - 16 - r][x] = GROUND[0] + (15 if r > 8 or x < bx + 12 else 11) if r % 5 or x % 3 else GROUND[0] + 9
    for wx in (bx + 4, bx + 17):
        for y in range(by - 11, by - 5):
            for x in range(wx, wx + 6):
                img[y][x] = WARM[0] + ((x - wx) // 3 + (y - by + 11) // 3) % 4 if (x - wx) % 3 != 2 else PINE[0] + 4
    for y in range(by - 31, by - 23):
        for x in range(bx + 21, bx + 25):
            img[y][x] = PINE[0] + 6
    for k in range(34):
        sx, sy = bx + 23 + 5 * math.sin(k / 5) + k * 0.25, by - 32 - k * 1.1
        for dy in range(-2, 3):
            for dx in range(-2 - k // 12, 3 + k // 12):
                x, y = int(sx + dx), int(sy + dy)
                if 0 <= x < 320 and 0 <= y < 200 and dith(x, y, 0.42 - k / 110):
                    img[y][x] = SKY[0] + 24 + (k % 3)
    for x0, h, lamps in ((18, 40, True), (128, 34, True), (290, 30, False), (163, 26, False)):
        base = mid(x0) + 4
        pine(x0, base, h, 1)
        if lamps:                       # a chain of lamps on it
            for k in range(9):
                t = 0.22 + 0.72 * k / 8
                half = (0.18 + 0.82 * t) * h * 0.26
                x, y = int(x0 + half * math.sin(k * 2.1)), int(base - h + t * h)
                img[y][x] = WARM[0] + 4 + k % 4
    hill(near, 0.50, 0.98)
    for _ in range(260):                # glitter on the near snow
        x = rnd.randrange(320)
        y = rnd.randrange(int(near(x)) + 2, 200)
        img[y][x] = GROUND[0] + 15
    sx, sy = shadow_at                  # the tree's shadow on the snow
    for y in range(sy - 9, min(200, sy + 12)):
        for x in range(sx - 62, sx + 62):
            d = ((x - sx - 6) / 58) ** 2 + ((y - sy) / 9) ** 2
            if d < 1 and 0 <= x < 320 and img[y][x] >= GROUND[0] and img[y][x] < GROUND[0] + 16:
                v = (img[y][x] - GROUND[0]) / 15 - 0.42 * (1 - d) ** 0.7
                img[y][x] = GROUND[0] + level(x, y, v, 16)
    # the lettering: its colours in bands across it, an outline and a shadow
    for text, x0, y0, scale in (("MERRY", 10, 12, 3), ("CHRISTMAS", 10, 39, 3)):
        mask = text_mask(text, scale)
        for dx, dy in [(a, b) for a in (-1, 0, 1, 2, 3) for b in (-1, 0, 1, 2, 3)]:
            for x, y in mask:
                if dx > 1 or dy > 1:
                    if (x + dx + y + dy) % 2:
                        continue        # the shadow: every other pixel
                img[y0 + y + dy][x0 + x + dx] = 0
        for x, y in mask:
            img[y0 + y][x0 + x] = TEXT[0] + ((x + 2 * y) // 3) % 16
    for x, y in text_mask("MEGA65 + M65-MCP + 512K", 1):
        img[190 + y][8 + x] = GROUND[0] + 3
    return img


def fb_bytes(img):
    """the picture in the frame buffer's order (show.inc): columns of characters"""
    fb = bytearray(64000)
    for y in range(200):
        for x in range(320):
            fb[(x >> 3) * 1600 + y * 8 + (x & 7)] = img[y][x]
    return fb


# ---------------------------------------------------------------- the DMA lists
def scatter(runs, bank_table):
    """a chained list: per 2 KB of the result buffer VBANK set, then a byte
    of every entry there (a source step of 32) into its table. runs: (first
    entry, count, [(byte of the entry, table), ...])"""
    jobs = []
    for b in range(16):
        fields = []
        for first, count, maps in runs:
            lo, hi = max(first, b * 64), min(first + count, b * 64 + 64)
            if lo < hi:
                for field, table in maps:
                    fields.append((lo - b * 64, hi - lo, field, table + lo - first))
        if fields:
            jobs.append(bytes([0x0B, 0x80, 0x00, 0x81, 0xFF, 0x82, 0x00, 0x83, 0x01, 0x00, 0x04])
                        + struct.pack("<HHBHBBH", 1, bank_table + b, 0, 0xF00E, 0x0D, 0, 0))
            for k, n, field, dst in fields:
                jobs.append(bytes([0x0B, 0x80, 0xFF, 0x81, 0x00, 0x82, 0x00, 0x83, 0x20, 0x00, 0x04])
                            + struct.pack("<HHBHBBH", n, 0xF800 + k * 32 + field, 0x0D, dst, 0, 0, 0))
    jobs[-1] = jobs[-1][:10] + b"\x00" + jobs[-1][11:]      # the last: not chained
    return b"".join(jobs)


# ---------------------------------------------------------------- the host's own frame (--preview)
def preview(path, t, meshes, snow, img):
    par = PARS["NTSC"]
    turns = lambda rate: (t * rate / 65536) % 1
    tilt = math.radians(TILT0 + SWAY * math.sin(2 * math.pi * turns(RATE_SWAY)))
    rx, pvr = rot_x(tilt), mmul(pv_matrix(par), rot_x(tilt))
    fb = [row[:] for row in img]
    f = (turns(RATE_SANTA) + 0.5) % 1 - 0.5         # Santa, behind everything that moves
    sx, sy = int(SANTA_X0 + SANTA_SPAN * (f + 0.5)), int(SANTA_Y + SANTA_BOB * math.sin(2 * math.pi * 3 * f))
    sleighs, deer, lead = santa_pictures()
    step = (t >> 4) & 3
    for pic, dx, dy in ((sleighs[(t >> 5) & 1], 0, 0), (deer[step], 31, DEER_BOB[step]),
                        (lead[(step + 2) & 3], 52, DEER_BOB[(step + 2) & 3])):
        for r, row in enumerate(pic):
            for c, ink in enumerate(row):
                if ink and 0 <= sx + dx + c < 320 and 0 <= sy + dy + r < 200:
                    fb[sy + dy + r][sx + dx + c] = ink

    def flakes(far):
        for layer in range(2):
            m = mmul(pvr, rot_y(2 * math.pi * turns(RATE_SWIRL[layer])))
            fall = turns(RATE_FALL[layer]) * SNOW_H
            for p in snow:
                y = p[1] + fall
                c = mxv(m, (p[0], y - SNOW_H if y > SNOW_H / 2 else y, p[2]))
                if not (abs(c[0]) <= c[3] and abs(c[1]) <= c[3] and 0 <= c[2] <= c[3]):
                    continue
                x, y, d = int(160 + 160 * c[0] / c[3]), int(100 - 100 * c[1] / c[3]), (c[3] - NEAR) / (FAR - NEAR)
                if (d >= 0.5) != far or not (0 <= x < 319 and 0 <= y < 199):
                    continue
                col = SNOW[0] + min(7, int((1 - d) * 9))
                for dx, dy in ((0, 0), (0, 1), (1, 0), (1, 1)) if d < 0.35 else ((0, 0),):
                    fb[y + dy][x + dx] = col
    flakes(True)
    tris = []
    le = norm(LIGHT)
    for mesh, rate in zip(meshes, (RATE_TREE, RATE_STAR)):
        ry = rot_y(2 * math.pi * turns(rate))
        r, m = mmul(rx, ry), mmul(pvr, ry)
        tr = lambda v: (r[0] * v[0] + r[4] * v[1] + r[8] * v[2], r[1] * v[0] + r[5] * v[1] + r[9] * v[2],
                        r[2] * v[0] + r[6] * v[1] + r[10] * v[2])     # transpose(R) x v
        lo, eo = tr([KD * v for v in le]), tr((0, -TY, -TZ))
        px = []
        for p in mesh.v:
            c = mxv(m, p)
            px.append((round(CX + 160 * c[0] / c[3]), round(CY - 100 * c[1] / c[3])))
        for (a, b, c, _, _), (cen, n, col, bias) in zip(mesh.f, face_data(mesh)):
            if isinstance(col, int):
                tris.append((mxv(m, cen)[3] + bias, px[a], None, None, col, mxv(m, cen)[3]))
                continue
            if dot(n, sub(eo, cen)) <= 0:
                continue
            light = max(dot(n, lo), 0) + KA
            w = mxv(m, cen)[3]
            tris.append((w + bias, px[a], px[b], px[c], col[0] + round(light * (col[1] - 1)), w))
    for _, a, b, c, col, w in sorted(tris, key=lambda q: -q[0]):
        if b is None:                   # a bauble's picture
            wd, h, cols = bauble_shape(bauble_size(w), par)
            group = BAUBLE_SETS[col]
            for k, rows in enumerate(cols):
                for r, v in rows:
                    x, y = a[0] - wd // 2 + k, a[1] - h // 2 + r
                    fb[y][x] = GOLD[0] + 9 if v is None else group[0] + round(v * (group[1] - 1))
            continue
        a, b, c = sorted((a, b, c))
        if c[0] == a[0]:
            continue
        for x in range(a[0], c[0]):
            yl = a[1] + (c[1] - a[1]) * (x - a[0]) / (c[0] - a[0])
            if x < b[0]:
                ys = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
            else:
                ys = b[1] + (c[1] - b[1]) * (x - b[0]) / (c[0] - b[0]) if c[0] > b[0] else b[1]
            for y in range(int(min(yl, ys) + 0.5), int(max(yl, ys) + 0.5)):
                if 0 <= x < 320 and 0 <= y < 200:
                    fb[y][x] = col
    flakes(False)
    pal = palette((t >> 3) & (ASTEPS - 1))
    rgb = bytearray()
    for y in range(200):
        for _ in range(2):
            for x in range(320):
                rgb += bytes(pal[fb[y][x]]) * 2
    png(path, 640, 400, rgb)


# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    times = []
    wav = "--tune" in args
    args = [a for a in args if a != "--tune"]
    if "--preview" in args:
        k = args.index("--preview")
        times, args = [int(a) for a in args[k + 1:]], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)

    meshes = [tree_mesh(), star_mesh()]
    snow = snow_points()
    nv, nf = [len(m.v) for m in meshes], [len(m.f) for m in meshes]
    assert sum(nv) <= 256 and sum(nf) <= 512, "a vertex is a byte in the triangles' tables, a face two pages"
    rec = records(meshes, snow)
    nrec = len(rec) // RSIZE
    assert nrec <= 1024, "the vertex array holds 1,024 records of 16 bytes"
    lo, hi = check_on_screen(meshes)

    prog, at = programs()

    # the triangles' vertices: three planes of 512, the meshes one after another
    tri = bytearray(1536)
    f0 = v0 = 0
    for m in meshes:
        for k, (a, b, c, _, _) in enumerate(m.f):
            tri[f0 + k], tri[512 + f0 + k], tri[1024 + f0 + k] = v0 + a, v0 + b, v0 + c
        f0, v0 = f0 + len(m.f), v0 + len(m.v)

    # the DMA lists, at BLOB_AT in the program: sixteen bytes for VBANK, then the lists
    runs, e, v0, f0 = [], 0, 0, 0
    for k in range(2):
        runs.append((e, nv[k], [(0, VXL + v0), (1, VXH + v0), (2, VY + v0)]))
        runs.append((e + nv[k], nf[k], [(0, FCOL + f0), (1, FKEY + f0), (2, FVIS + f0), (3, FDEP + f0)]))
        e, v0, f0 = e + nv[k] + nf[k], v0 + nv[k], f0 + nf[k]
    blob = bytearray(range(16))
    lists = {}
    lists["DMA_MESH"] = BLOB_AT + len(blob)
    blob += scatter(runs, BLOB_AT)
    for k in range(2):
        lists[f"DMA_SNOW{k}"] = BLOB_AT + len(blob)
        s = SNOWTAB[k]
        blob += scatter([(0, NS, [(0, s), (1, s + 0x200), (2, s + 0x400), (5, s + 0x600), (30, s + 0x800)])], BLOB_AT)

    # small tables: a pixel column's offset in the frame buffer (x 0-255,
    # then 256-319), and a flake's colour by its depth
    xo = [(x >> 3) * 1600 + (x & 7) for x in range(320)]
    tab = bytes(v & 255 for v in xo[:256]) + bytes(v >> 8 for v in xo[:256])
    tab += bytes(v & 255 for v in xo[256:]) + bytes(v >> 8 for v in xo[256:])
    tab += bytes(SNOW[0] + min(7, int((1 - d / 256) * 9)) for d in range(256))
    spr_tables, spr_data, spr_size = baubles(ANIM_LEN)
    tab += spr_size + spr_tables
    sleighs, deer, lead = santa_pictures()          # Santa's pictures: behind the baubles' in bank 5
    santa_at = {}
    for name, pics in (("SLEIGH_AT", sleighs), ("DEER_AT", deer), ("LEAD_AT", lead)):
        santa_at[name] = ANIM_LEN + len(spr_data)
        spr_data += b"".join(by_columns(pic) for pic in pics)
    assert ANIM_LEN + len(spr_data) <= 0x10000, "bank 5 is full"

    # where the tree stands, for its shadow in the picture
    c = mxv(mmul(pv_matrix(1.0), rot_x(math.radians(TILT0))), (0, GROUND_Y, 0))
    img = picture((CX, round(CY - 100 * c[1] / c[3])))

    le = norm(LIGHT)
    consts = {
        "C_LE": [KD * le[0], KD * le[1], KD * le[2], 0.0, 0.0, -TY, -TZ, 0.0],
        "C_RATE_TREE": RATE_TREE / 65536, "C_RATE_STAR": RATE_STAR / 65536, "C_RATE_SWAY": RATE_SWAY / 65536,
        "C_SWAY": SWAY / 360, "C_TILT0": TILT0 / 360,
        "C_SWIRL0": RATE_SWIRL[0] / 65536, "C_SWIRL1": RATE_SWIRL[1] / 65536,
        "C_FALL0": RATE_FALL[0] / 65536, "C_FALL1": RATE_FALL[1] / 65536,
        "C_HALF": 0.5, "C_SNOW_H": SNOW_H,
        # Santa: the sleigh's place on the screen
        "C_RATE_SANTA": RATE_SANTA / 65536, "C_SANTA_SPAN": float(SANTA_SPAN),
        "C_SANTA_X0": SANTA_X0 + SANTA_SPAN / 2, "C_THREE": 3.0,
        "C_SANTA_BOB": float(SANTA_BOB), "C_SANTA_Y": float(SANTA_Y),
    }
    inc = [f"; xmas.inc - written by xmas.py", f"NV0 = {nv[0]}", f"NF0 = {nf[0]}", f"NV1 = {nv[1]}", f"NF1 = {nf[1]}",
           f"NTRI = {sum(nf)}", f"NS = {NS}", f"NREC = {nrec}", f"RSIZE = {RSIZE}", f"VFMT = ${VFMT:02X}",
           f"VPOSEXP = {VPOSEXP}", f"PROGLEN = {len(prog)}", f"BLOB_AT = ${BLOB_AT:04X}", f"BLOBLEN = {len(blob)}",
           f"SNOWREC = {(nv[0] + nf[0] + nv[1] + nf[1]) * RSIZE}", f"ANIM0 = {ANIM0}", f"ASTEPS = {ASTEPS}",
           f"SNOW_SPLIT = 128", f"SNOW_BIG = 90", f"BAUBLE_COLS = {BAUBLE_COLS}", f"BAUBLE_TABLEN = {len(spr_tables) // 2}",
           f"SANTA_ROWS = {SANTA_ROWS}"] + [f"{k} = ${v:04X}" for k, v in santa_at.items()]
    inc += [f"TUNE_STEP = {TUNE_STEP}", f"TUNE_GATE = {TUNE_GATE}", f"TUNE_NOTES = {tune_bytes()[1]}"]
    inc += [f"{k} = {v}" for k, v in at.items()] + [f"{k} = ${v:04X}" for k, v in lists.items()]
    for name in ("VXL", "VXH", "VY", "FCOL", "FKEY", "FVIS", "FDEP", "NEXTL", "NEXTH", "HEADL", "HEADH"):
        inc.append(f"{name} = ${globals()[name]:04X}")
    inc += [f"SNOWTAB0 = ${SNOWTAB[0]:04X}", f"SNOWTAB1 = ${SNOWTAB[1]:04X}"]
    for k, v in consts.items():
        inc.append(f"!macro {k} {{ !32 " + ", ".join(f"${bf(x):08X}" for x in (v if isinstance(v, list) else [v])) + " }")
    write(out, "xmas.inc", ("\n".join(inc) + "\n").encode())
    write(out, "xmas_dma.bin", blob)
    write(out, "xmas_rec.bin", rec)
    write(out, "xmas_prog.bin", prog)
    write(out, "xmas_tri.bin", tri)
    write(out, "xmas_pv.bin", b"".join(struct.pack("<16f", *pv_matrix(PARS[m])) for m in ("PAL", "NTSC")))
    write(out, "xmas_pal.bin", pal_bytes(palette(0)))
    write(out, "xmas_tab.bin", tab)
    tune_data, tune_notes = tune_bytes()
    write(out, "xmas_tune.bin", tune_data)
    if wav:
        tune_wav(os.path.join(out, "tune.wav"))
    write(out, "xmas.pic", b"\0\0" + fb_bytes(img))
    anim = b"XMASPAL1" + bytes(8) + b"".join(pal_bytes(palette(s), ANIM0, 128) for s in range(ASTEPS))
    assert len(anim) == ANIM_LEN
    write(out, "xmas.pal", b"\0\0" + anim + spr_data)
    for t in times:
        preview(os.path.join(out, f"preview_{t}.png"), t, meshes, snow, img)
    nb = sum(1 for m in meshes for f in m.f if f[4] is None)
    print(f"xmas: {sum(nv)} vertices, {sum(nf) - nb} triangles, {nb} baubles, 2 x {NS} snowflakes; {nrec} records, "
          f"{at['P_END']} program entries; on the screen x {lo[0]:.0f}-{hi[0]:.0f}, y {lo[1]:.0f}-{hi[1]:.0f}")


if __name__ == "__main__":
    main()

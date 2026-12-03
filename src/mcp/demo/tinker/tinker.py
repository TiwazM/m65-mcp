"""tinker: a sketch, on the host, of a contraption puzzle on MCP-4's particles.

Parts are particles, links and capsules (a segment with a radius): a ball is
one particle (a capsule whose two ends are one particle); a plank two,
linked; a domino or a crate four, rigid, its edges capsules; a lever a plank
whose middle is pinned; ramps, shelves and walls are pinned capsules. One
contact program pushes two capsules apart where they are closest, so balls
roll down ramps, dominoes topple onto each other, planks fall across
planks, a lever tips.

The CPU's part, done here in Python: the pairs that may touch, by boxes, each
frame. The MCP's part runs on mcp4's model with the hardware's clocks.

    python3 tinker.py [out]              the first machine: out/tinker.png, its counts and clocks
    python3 tinker.py out --movie        and out/tinker.mp4
"""
import math, os, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
from stage0 import np, png, CLOCK                                   # noqa: E402
import stage0 as S                                                  # noqa: E402
from stage0 import reg, mem, add3, sub3, mul3, fma, fms, ein, eout, pset, pend, vout, pget, vinw, vnext   # noqa: E402

W, H = 320, 200
X, Y, OX, OY, KEEP, FRIC = range(6)     # a particle: 8 words; KEEP: what of its speed it keeps a step; FRIC:
                                        #   what of its sliding a contact takes; its 1/mass and radius halves at 24, 26
HW, HR = 12, 13                         # (as mcp4/particles.py: its links read them there)
PIX = 28                                # its pixel: two s16, for the 45GS02
REC = 8
G, DAMP = 0.06, 0.998                   # gravity a step (pixels), what of its speed a particle keeps
STEPS, ITERS = 2, 4                     # a frame: steps; a step: times over the links and the contacts
CONTACTS_AT, LINKS_AT = 0, 8192         # the vertex array: the contacts (16 bytes each, up to 512), the links (16)
VMAX = 3.0                              # no faster than this a step, across and down: less than a ball's radius
                                        #   and a wall's together, so nothing passes through a wall in one step
MARGIN = 7.0                            # pairs this much further apart than touching are candidates too (two steps)


# ---------------------------------------------------------------- the parts
class Machine:
    """particles [x, y, 1/mass, radius, keep, fric], links [a, b, length, stiffness], capsules [a, b,
    radius, body] (all that touches: a ball is one whose two ends are one particle), bodies [kind, first, n]"""

    def __init__(self):
        self.p, self.links, self.caps, self.bodies = [], [], [], []

    def particle(self, x, y, w=1.0, r=0.0, keep=DAMP, fric=0.08):
        self.p.append([float(x), float(y), w, r, keep, fric])
        return len(self.p) - 1

    def link(self, a, b, k=1.0):
        self.links.append((a, b, math.hypot(self.p[a][0] - self.p[b][0], self.p[a][1] - self.p[b][1]), k))

    def body(self, kind, first):
        self.bodies.append((kind, first, len(self.p) - first))
        return len(self.bodies) - 1

    def ball(self, x, y, r=5.0, w=1.0):
        a = self.particle(x, y, w, r, fric=0.0)                    # (it rolls: it does not rub)
        b = self.body("ball", a)
        self.caps.append((a, a, r, b))
        return b

    def wall(self, x0, y0, x1, y1, r=1.5):
        """a pinned capsule: ramps, shelves, the floor"""
        a = self.particle(x0, y0, 0.0, r, fric=0.3)
        c = self.particle(x1, y1, 0.0, r, fric=0.3)
        b = self.body("wall", a)
        self.caps.append((a, c, r, b))
        return b

    def box(self, x, y, w, h, r=1.0, mass=1.0):
        """a domino or a crate: four corners, rigid, its four edges capsules; (x, y) its bottom's middle"""
        a = len(self.p)
        for dx, dy in ((-w / 2, -h), (w / 2, -h), (w / 2, 0), (-w / 2, 0)):
            self.particle(x + dx, y + dy - r, 1.0 / mass, r, fric=0.3)
        for i in range(4):
            for j in range(i + 1, 4):
                self.link(a + i, a + j)
        b = self.body("box", a)
        for i in range(4):
            self.caps.append((a + i, a + (i + 1) % 4, r, b))
        return b

    def plank(self, x, y, length, angle=0.0, r=1.5, w=1.0):
        """a free plank: two particles, linked; (x, y) its middle, angle in degrees"""
        ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        a = self.particle(x - length / 2 * ca, y - length / 2 * sa, w, r, fric=0.3)
        c = self.particle(x + length / 2 * ca, y + length / 2 * sa, w, r, fric=0.3)
        self.link(a, c)
        b = self.body("plank", a)
        self.caps.append((a, c, r, b))
        return b

    def lever(self, x, y, length, at=0.5, tilt=0.0, lip=0.0, r=1.5, w=1.0, keep=0.97):
        """a plank pinned at a point a fraction `at` along it: it turns about it, a little stiffly
        (its ends keep less of their speed). tilt: its angle, its right end down for > 0 (degrees);
        lip: a lip of that height standing up at its right end (a catapult's cup)"""
        ca, sa = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
        a = self.particle(x - length * at * ca, y - length * at * sa, w, r, keep)
        c = self.particle(x + length * (1 - at) * ca, y + length * (1 - at) * sa, w, r, keep)
        pin = self.particle(x, y, 0.0)
        for i, j in ((a, c), (a, pin), (pin, c)):
            self.link(i, j)
        top = None
        if lip:
            top = self.particle(self.p[c][0] + lip * sa, self.p[c][1] - lip * ca, w, r, keep)
            for i in (a, c, pin):
                self.link(top, i)
        b = self.body("lever", a)
        self.caps.append((a, c, r, b))
        if top is not None:
            self.caps.append((c, top, r, b))
        return b


def first_machine():
    """a ball rolls down a ramp onto a shelf, into a row of dominoes; the last falls off the shelf onto
    a catapult, which throws a light ball back over its pivot into a basket on the floor"""
    m = Machine()
    m.wall(4, 192, 316, 192, 2)                                     # the floor and the walls
    m.wall(4, 4, 4, 192, 2)
    m.wall(316, 4, 316, 192, 2)
    m.wall(16, 40, 96, 76, 1.5)                                     # a ramp
    m.wall(96, 77, 206, 77, 1.5)                                    # a shelf
    m.ball(26, 30, 5.0)                                             # the ball at the top
    for i in range(5):                                              # light dominoes on the shelf
        m.box(128 + 16 * i, 75.5, 4, 20, mass=0.35)
    m.lever(244, 150, 64, 0.5, 12, lip=7, w=12.0, keep=0.995)      # a light catapult: its near end up, the far
    m.wall(270, 164, 278, 164, 2)                                   #   end down on a stop, a lip there,
    m.ball(266, 149, 4.0, 6.0)                                      #   a light ball in it
    m.wall(80, 178, 80, 190, 1.5)                                   # a basket on the floor
    m.wall(112, 178, 112, 190, 1.5)
    return m


# ---------------------------------------------------------------- levels
# A level is what the editor makes and saves: parts, each a kind, where (its middle; a ball's centre),
# an angle (256 a turn, clockwise from pointing right), a size (a plank's length; a box's height), and
# flags (FIXED: the player may not move it; TARGET: the ball the goal wants). Then the goal: a box on
# the screen the target ball must come to rest in. 8 bytes a part on the disk.
KINDS = ("wall", "ball", "light ball", "plank", "domino", "crate", "lever", "catapult")
FIXED, TARGET = 1, 2


def ang(a):
    """a level's angle (256 a turn) in degrees"""
    return a * 360.0 / 256


def build(parts):
    """the machine of a level's parts"""
    m = Machine()
    m.wall(4, 192, 316, 192, 2)                                     # the frame: always there
    m.wall(4, 4, 4, 192, 2)
    m.wall(316, 4, 316, 192, 2)
    for kind, x, y, a, size, flags in parts:
        k = KINDS[kind]
        ca, sa = math.cos(math.radians(ang(a))), math.sin(math.radians(ang(a)))
        if k == "wall":
            m.wall(x - size / 2 * ca, y - size / 2 * sa, x + size / 2 * ca, y + size / 2 * sa, 1.5)
        elif k == "ball":
            m.ball(x, y, 5.0, 1.0)
        elif k == "light ball":
            m.ball(x, y, 4.0, 6.0)
        elif k == "plank":
            m.plank(x, y, size, ang(a))
        elif k == "domino":
            m.box(x, y, 4, size, mass=0.35)
        elif k == "crate":
            m.box(x, y, size, size, mass=1.5)
        elif k == "lever":
            m.lever(x, y, size, 0.5, ang(a))
        elif k == "catapult":
            m.lever(x, y, size, 0.5, ang(a), lip=7, w=12.0, keep=0.995)
    return m


def pack(parts, goal):
    """a level as the disk keeps it: the count, the parts, the goal (x0, y0, x1, y1)"""
    out = bytes((len(parts),))
    for kind, x, y, a, size, flags in parts:
        out += struct.pack("<BBhhBB", kind, flags, x, y, a & 255, size)
    return out + struct.pack("<hhhh", *goal)


def unpack(data):
    n = data[0]
    parts = [struct.unpack("<BBhhBB", data[1 + 8 * i:9 + 8 * i]) for i in range(n)]
    parts = [(k, x, y, a, size, flags) for k, flags, x, y, a, size in parts]
    return parts, struct.unpack("<hhhh", data[1 + 8 * n:9 + 8 * n])


def deg(d):
    return int(round(d * 256 / 360.0)) & 255


K = {k: i for i, k in enumerate(KINDS)}
LEVEL1 = ([                                                         # the first machine: (kind, x, y, angle, size, flags)
    (K["wall"], 56, 58, deg(24.2), 88, FIXED),                      # the ramp
    (K["wall"], 151, 77, 0, 110, FIXED),                            # the shelf
    (K["ball"], 26, 30, 0, 0, FIXED),
    *[(K["domino"], 128 + 16 * i, 76, 0, 20, 0) for i in range(5)], # the dominoes: the player's to place
    (K["catapult"], 244, 150, deg(12), 64, 0),
    (K["wall"], 274, 164, 0, 8, FIXED),                             # its stop
    (K["light ball"], 266, 149, 0, 0, FIXED | TARGET),
    (K["wall"], 80, 184, deg(90), 12, FIXED),                       # the basket's sides
    (K["wall"], 112, 184, deg(90), 12, FIXED),
], (82, 170, 110, 190))                                             # the goal: the light ball between them


# ---------------------------------------------------------------- the program
def p_move():
    """P1: the particle. Each goes on as it went and falls; a pinned one (1/mass 0) stays"""
    p = S.Prog()
    p.label("move")
    p(ein(4, 1, HW, S.HALF), mem("FCMP", 4, 0.0))
    p.jump(S.EQUAL, "mnext")
    p(ein(15, 1, KEEP), ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY), eout(0, 1, OX), eout(1, 1, OY),
      sub3(5, 0, 2), sub3(6, 1, 3), reg("FMUL", 5, 15), reg("FMUL", 6, 15), mem("FADD", 6, G),
      mem("FMIN", 5, VMAX), mem("FMAX", 5, -VMAX), mem("FMIN", 6, VMAX), mem("FMAX", 6, -VMAX),
      reg("FADD", 0, 5), reg("FADD", 1, 6),
      eout(0, 1, X), eout(1, 1, Y))
    p.label("mnext")
    p(pset(1, REC, rel=True))
    p.loop(2, "move")
    return p


def p_capsule():
    """a contact record: the pointers to the two ends of capsule P and of capsule Q (a ball: both ends one
    particle), the radii's sum, how much they rub. The closest points of the two segments (s along P, t
    along Q: no branches, each held to 0-1 and the first found again from the second), and when they are
    nearer than the radii, both pushed apart there, each segment's ends by where along it, each segment
    by its ends' 1/mass. Then P's motion along the surface, at that point, loses what they rub. Not
    touching: on to the next"""
    p = S.Prog()
    clamp = lambda r: (mem("FMAX", r, 0.0), mem("FMIN", r, 1.0))
    p.label("cap")
    p(pget(1, 0), pget(2, 2), pget(3, 4), pget(4, 6),
      ein(0, 1, X), ein(1, 1, Y), ein(2, 2, X), ein(3, 2, Y), ein(4, 3, X), ein(5, 3, Y), ein(6, 4, X), ein(7, 4, Y),
      sub3(2, 2, 0), sub3(3, 3, 1), sub3(6, 6, 4), sub3(7, 7, 5), sub3(8, 0, 4), sub3(9, 1, 5),   # d1, d2, r = p0 - q0
      mul3(10, 2, 2), fma(10, 3, 3), mem("FMAX", 10, 1e-6),        # a = d1.d1
      mul3(11, 6, 6), fma(11, 7, 7), mem("FMAX", 11, 1e-6),        # e = d2.d2
      mul3(12, 2, 6), fma(12, 3, 7),                                # b = d1.d2
      mul3(13, 2, 8), fma(13, 3, 9),                                # c = d1.r
      mul3(14, 6, 8), fma(14, 7, 9),                                # f = d2.r
      mul3(15, 10, 11), fms(15, 12, 12), mem("FMAX", 15, 1e-6),    # a e - b b
      mul3(8, 12, 14), fms(8, 13, 11), reg("FDIV", 8, 15), *clamp(8),            # s
      mul3(9, 12, 8), reg("FADD", 9, 14), reg("FDIV", 9, 11), *clamp(9),         # t from s
      mul3(8, 12, 9), reg("FSUB", 8, 13), reg("FDIV", 8, 10), *clamp(8),         # s from t
      reg("FMOVE", 12, 0), fma(12, 2, 8), reg("FMOVE", 13, 1), fma(13, 3, 8),    # the point on P
      reg("FMOVE", 14, 4), fma(14, 6, 9), reg("FMOVE", 15, 5), fma(15, 7, 9),    # the point on Q
      reg("FSUB", 12, 14), reg("FSUB", 13, 15),                     # n: from Q's to P's
      mul3(14, 12, 12), fma(14, 13, 13), S.vinw(15, 2), mul3(10, 15, 15), reg("FCMP", 14, 10))
    p.jump(S.GREATER | S.EQUAL, "cnext")
    p(reg("FSQRT", 14, 14), mem("FMAX", 14, 1e-4), reg("FSUB", 15, 14),         # how deep
      reg("FDIV", 12, 14), reg("FDIV", 13, 14),                     # the way out, for P
      reg("FADD", 2, 0), reg("FADD", 3, 1), reg("FADD", 6, 4), reg("FADD", 7, 5),   # the far ends again
      ein(10, 1, HW, S.HALF), ein(11, 2, HW, S.HALF), reg("FADD", 10, 11), mem("FMUL", 10, 0.5),   # P's 1/mass
      ein(11, 3, HW, S.HALF), ein(14, 4, HW, S.HALF), reg("FADD", 11, 14), mem("FMUL", 11, 0.5),   # Q's
      reg("FMOVE", 14, 10), reg("FADD", 14, 11), mem("FMAX", 14, 1e-6), reg("FDIV", 15, 14),       # a unit of 1/mass
      mul3(14, 10, 15),                                             # P out,
      reg("FMOVE", 10, 8), mem("FSUBR", 10, 1.0), reg("FMUL", 10, 14), fma(0, 12, 10), fma(1, 13, 10),
      mul3(10, 8, 14), fma(2, 12, 10), fma(3, 13, 10),
      mul3(14, 11, 15),                                             # Q back
      reg("FMOVE", 10, 9), mem("FSUBR", 10, 1.0), reg("FMUL", 10, 14), fms(4, 12, 10), fms(5, 13, 10),
      mul3(10, 9, 14), fms(6, 12, 10), fms(7, 13, 10),
      vout(2, S.V_FP32, 0, 2), vout(3, S.V_FP32, 4, 2), vout(0, S.V_FP32, 0, 1), vout(1, S.V_FP32, 4, 1),   # (far ends
      vout(6, S.V_FP32, 0, 4), vout(7, S.V_FP32, 4, 4), vout(4, S.V_FP32, 0, 3), vout(5, S.V_FP32, 4, 3),   #   first)
      # rubbing: P's motion at the point (from its ends' old places), along the surface, less mu of it
      ein(10, 1, OX), ein(11, 1, OY), sub3(10, 0, 10), sub3(11, 1, 11),
      ein(14, 2, OX), ein(15, 2, OY), sub3(14, 2, 14), sub3(15, 3, 15),
      reg("FSUB", 14, 10), fma(10, 14, 8), reg("FSUB", 15, 11), fma(11, 15, 8),  # its motion there
      mul3(14, 11, 12), fms(14, 10, 13), S.vinw(15, 3), reg("FMUL", 14, 15),    # along (-ny, nx), times mu
      ein(10, 1, OX), ein(11, 1, OY), reg("FMOVE", 15, 8), mem("FSUBR", 15, 1.0), reg("FMUL", 15, 14),
      fms(10, 13, 15), fma(11, 12, 15), eout(10, 1, OX), eout(11, 1, OY),
      ein(10, 2, OX), ein(11, 2, OY), mul3(15, 8, 14),
      fms(10, 13, 15), fma(11, 12, 15), eout(10, 2, OX), eout(11, 2, OY))
    p.label("cnext")
    p(vnext())
    p.loop(0, "cap")
    return p


def splice(p, sub):
    """sub's commands onto p, its labels with them"""
    p.labels.update({k: v + len(p) for k, v in sub.labels.items()})
    p(*sub)


def p_step():
    """a pass is a step: each particle moves (C2); ITERS times (C3) the links (C1) and the contacts (C0);
    each particle's pixel (C2)"""
    import particles as PT
    p = S.Prog()
    p(pset(1, 0))
    splice(p, p_move())
    p.label("iter")
    p(S.lset(LINKS_AT, 3))
    p.label("link")
    p(*PT.p_link()[:-1])
    p.loop(1, "link")
    p(S.lset(CONTACTS_AT, 3))
    splice(p, p_capsule())
    p.loop(3, "iter")
    p(pset(1, 0))
    p.label("pix")
    p(ein(0, 1, X), ein(1, 1, Y), vout(0, S.V_S16, PIX, 1), vout(1, S.V_S16, PIX + 2, 1), pset(1, REC, rel=True))
    p.loop(2, "pix")
    p(pend())
    return p


# ---------------------------------------------------------------- the host
class Host:
    def __init__(self, m):
        self.m = m
        u = self.u = S.Unit(15)
        self.n = len(m.p)
        self.rec = u.words(0, REC * self.n).reshape(self.n, REC)
        self.raw = u.smem[:4 * REC * self.n].reshape(self.n, 4 * REC)
        for i, (x, y, w, r, keep, fric) in enumerate(m.p):
            self.rec[i, :6] = (x, y, x, y, keep, fric)
            self.raw[i, 24:28] = np.frombuffer(struct.pack("<HH", S.f32(w) >> 16, S.f32(r) >> 16), np.uint8)
        self.links = b"".join(struct.pack("<HHffI", REC * a, REC * b, d, k, 0) for a, b, d, k in m.links)
        self.prog_at = u.load(p_step())
        self.entries = u.at
        u.cmd(S.setctrl(1), S.pcnt(1, len(m.links)), S.pcnt(2, self.n), S.pcnt(3, ITERS))
        self.u.vin[LINKS_AT:LINKS_AT + len(self.links)] = np.frombuffer(self.links, np.uint8)
        self.frames = 0
        self.clocks = 0
        self.ncand = []

    def candidates(self):
        """the 45GS02's part: each two capsules of different bodies, one of which can move, whose boxes,
        grown by their radii and MARGIN, overlap. The one that can move first (it rubs); how much they
        rub: the less of their FRIC"""
        P = self.rec[:, :2]
        m = self.m
        boxes = []
        for a, b, r, body in m.caps:
            g = r + MARGIN / 2
            boxes.append((min(P[a][0], P[b][0]) - g, max(P[a][0], P[b][0]) + g,
                          min(P[a][1], P[b][1]) - g, max(P[a][1], P[b][1]) + g, m.p[a][2] == 0 and m.p[b][2] == 0))
        out = []
        for i in range(len(m.caps)):
            ai, bi, ri, ki = m.caps[i]
            x0, x1, y0, y1, si = boxes[i]
            for j in range(i + 1, len(m.caps)):
                aj, bj, rj, kj = m.caps[j]
                u0, u1, v0, v1, sj = boxes[j]
                if ki == kj or (si and sj) or x1 < u0 or u1 < x0 or y1 < v0 or v1 < y0:
                    continue
                mu = min(m.p[ai][5], m.p[aj][5])                     # (a ball rolls: it rubs on nothing)
                if si:
                    out.append((aj, bj, ai, bi, ri + rj, mu))
                else:
                    out.append((ai, bi, aj, bj, ri + rj, mu))
        return out

    def frame(self):
        """the 45GS02 writes the contacts to try into the vertex array and their count into C0 (at least
        one: a point against itself, which pushes nothing), then the MCP's steps"""
        u = self.u
        cand = self.candidates() or [(0, 0, 0, 0, 0.0, 0.0)]
        assert len(cand) <= LINKS_AT // 16
        self.ncand.append(len(cand))
        data = b"".join(struct.pack("<HHHHff", REC * a, REC * b, REC * c, REC * d, R, mu) for a, b, c, d, R, mu in cand)
        u.vin[CONTACTS_AT:CONTACTS_AT + len(data)] = np.frombuffer(data, np.uint8)
        t = u.clock()
        u.cmd(S.pcnt(0, len(cand)), S.prun(self.prog_at, STEPS))
        self.clocks += u.clock() - t
        self.frames += 1

    def pixels(self):
        v = self.raw[:, PIX:PIX + 4].copy().view("<i2")
        return [(int(a), int(b)) for a, b in v]


def draw(h):
    """the picture: walls grey, planks and boxes brown, balls red"""
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (18, 20, 30)
    P = h.rec[:, :2]

    def disc(cx, cy, r, c):
        y, x = np.ogrid[:H, :W]
        img[(x - cx) ** 2 + (y - cy) ** 2 <= r * r] = c

    def seg(a, b, r, c):
        n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1]))) + 1
        for k in range(n + 1):
            t = k / n
            disc(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, max(r, 0.8), c)
    for a, b, r, body in h.m.caps:
        kind = h.m.bodies[body][0]
        if kind == "wall":
            seg(P[a], P[b], r, (120, 120, 130))
        elif kind in ("box", "lever", "plank"):
            seg(P[a], P[b], r, (190, 130, 60))
    for kind, first, n in h.m.bodies:
        if kind == "ball":
            disc(P[first][0], P[first][1], h.m.p[first][3], (220, 60, 50))
        if kind == "lever":
            px, py = P[first + 2]
            seg((px, py), (px, 191), 1.5, (90, 90, 100))            # its post: drawn, nothing hits it
            disc(px, py, 2, (240, 220, 120))
    return img


def main():
    out = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    movie = "--movie" in sys.argv
    parts, goal = unpack(pack(*LEVEL1))                             # (through the disk's form)
    h = Host(build(parts))
    frames = 600
    shots, mv = [], None
    if movie:
        mv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x400",
                               "-r", "60", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18", os.path.join(out, "tinker.mp4")],
                              stdin=subprocess.PIPE)
    at = (0, 60, 120, 180, 240, 300, 360, 450, 599)
    for f in range(frames):
        h.frame()
        if mv or f in at:
            img = draw(h)
            if mv:
                mv.stdin.write(np.kron(img, np.ones((2, 2, 1), np.uint8)).tobytes())
            if f in at:
                shots.append(img)
    if mv:
        mv.stdin.close()
        mv.wait()
    h.u.ok()
    rows = [np.concatenate(shots[i:i + 3], 1) for i in range(0, len(shots), 3)]
    png(os.path.join(out, "tinker.png"), np.concatenate(rows, 0))
    m = h.m
    print("%d particles, %d links, %d capsules; the program %d entries" % (len(m.p), len(m.links), len(m.caps), h.entries))
    print("contacts to try a frame: average %.0f, most %d; the MCP a frame: %.3f ms (%d steps of %d iterations)" %
          (np.mean(h.ncand), max(h.ncand), h.clocks / frames / CLOCK * 1e3, STEPS, ITERS))
    pix = h.pixels()
    target = [f for k, f, n in m.bodies if k == "ball"][1]
    x, y = pix[target]
    print("the target ball ends at (%d, %d): %s" % (x, y, "SOLVED, in the goal" if goal[0] <= x <= goal[2] and
                                                      goal[1] <= y <= goal[3] else "not in the goal"))
    print("level 1 on the disk: %d bytes" % len(pack(*LEVEL1)))


if __name__ == "__main__":
    main()

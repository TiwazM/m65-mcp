"""tinker: a contraption puzzle on MCP-4's particles: the parts, the levels, and the game on the host.

Parts are particles, links and capsules (a segment with a radius): a ball is
a capsule whose two ends are one particle; a plank two particles, linked; a
domino or a crate four, rigid, its edges capsules; a lever a plank whose
middle is pinned; a catapult a lever with a lip; walls pinned capsules. One
contact program pushes two capsules apart where they are closest, so balls
roll down ramps, dominoes topple onto each other, planks fall across
planks, a lever tips.

A level is loaded as the 45GS02 loads it, which has no floating point: for
each particle it writes its anchor as a fixed-point number, its place in its
part (a table by part and size), the angle's cosine and sine (a table of
256), and the MCP's place pass turns and adds. Links' lengths come from a
table too. Each frame the 45GS02 finds the pairs that may touch from the
particles' pixels, by boxes in whole pixels. Here that part is in Python; the
MCP's part runs on mcp4's model with the hardware's clocks.

    python3 tinker.py [out]              level 1: out/tinker.png, its counts and clocks
    python3 tinker.py out --movie        and out/tinker.mp4
"""
import math, os, struct, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
sys.path.insert(0, HERE)                                            # (art.py, under python3 -I too)
from stage0 import np, png, CLOCK                                   # noqa: E402
import stage0 as S                                                  # noqa: E402
from stage0 import reg, mem, add3, sub3, mul3, fma, fms, ein, eout, pset, pend, vout, pget, vinw, vnext   # noqa: E402
import art as A                                                     # noqa: E402  (after stage0: it finds numpy)

W, H = 320, 200
X, Y, OX, OY, KEEP, FRIC = range(6)     # a particle: 8 words; KEEP: what of its speed it keeps a step; FRIC:
                                        #   what of its sliding a contact takes; its 1/mass and radius halves at 24, 26
HW, HR = 12, 13                         # (as mcp4/particles.py: its links read them there)
PIX = 28                                # its pixel: two s16, for the 45GS02 (at loading: its anchor, s12.4)
REC = 8
G, DAMP = 0.06, 0.998                   # gravity a step (pixels), what of its speed a particle keeps
STEPS, ITERS = 2, 4                     # a frame: steps; a step: times over the links and the contacts
CONTACTS_AT, LINKS_AT = 0, 8192         # the vertex array: the contacts (16 bytes each, up to 512), the links (16)
VMAX = 3.0                              # no faster than this a step, across and down: less than a ball's radius
                                        #   and a wall's together, so nothing passes through a wall in one step
MARGIN = 7                              # pairs this much further apart than touching are candidates too (two steps)
F32 = lambda v: float(np.float32(v))

# ---------------------------------------------------------------- the parts
# a template: its particles (along, across: where in the part, before it is turned; 1/mass; radius class;
# keep; friction class), its links (i, j, stiffness), its capsules (i, j, radius class). Classes: the
# 45GS02 adds two radii and takes the less of two frictions by tables, not by arithmetic
RADII = (1.0, 1.5, 2.0, 4.0, 5.0)
FRICS = (0.0, 0.3)
R_WALL, R_PLANK, R_FRAME, R_SMALL, R_BALL = 1, 1, 2, 3, 4
R_EDGE = 0


def t_wall(L, r=R_WALL):
    return [(-L / 2, 0, 0.0, r, DAMP, 1), (L / 2, 0, 0.0, r, DAMP, 1)], [], [(0, 1, r)]


def t_ball(r, w):
    return [(0, 0, w, r, DAMP, 0)], [], [(0, 0, r)]


def t_plank(L):
    return [(-L / 2, 0, 1.0, R_PLANK, DAMP, 1), (L / 2, 0, 1.0, R_PLANK, DAMP, 1)], [(0, 1, 1.0)], [(0, 1, R_PLANK)]


def t_box(w, h, mass):
    r = RADII[R_EDGE]
    pts = [(-w / 2, -h - r, 1.0 / mass, R_EDGE, DAMP, 1), (w / 2, -h - r, 1.0 / mass, R_EDGE, DAMP, 1),
           (w / 2, -r, 1.0 / mass, R_EDGE, DAMP, 1), (-w / 2, -r, 1.0 / mass, R_EDGE, DAMP, 1)]
    return pts, [(i, j, 1.0) for i in range(4) for j in range(i + 1, 4)], [(i, (i + 1) % 4, R_EDGE) for i in range(4)]


def t_lever(L, lip=0, w=1.0, keep=0.97):
    pts = [(-L / 2, 0, w, R_PLANK, keep, 1), (L / 2, 0, w, R_PLANK, keep, 1), (0, 0, 0.0, R_PLANK, DAMP, 1)]
    links = [(0, 1, 1.0), (0, 2, 1.0), (2, 1, 1.0)]
    caps = [(0, 1, R_PLANK)]
    if lip:
        pts.append((L / 2, -lip, w, R_PLANK, keep, 1))
        links += [(3, 0, 1.0), (3, 1, 1.0), (3, 2, 1.0)]
        caps.append((1, 3, R_PLANK))
    return pts, links, caps


# the kinds a level has, and the sizes each may have (the editor goes through these)
KINDS = (("wall", list(range(8, 128, 8)), t_wall),
         ("ball", [0], lambda s: t_ball(R_BALL, 1.0)),
         ("light ball", [0], lambda s: t_ball(R_SMALL, 6.0)),
         ("plank", list(range(24, 88, 8)), t_plank),
         ("domino", [20], lambda s: t_box(4, s, 0.35)),
         ("crate", [12, 16, 24], lambda s: t_box(s, s, 1.5)),
         ("lever", [48, 64], lambda s: t_lever(s)),
         ("catapult", [48, 64], lambda s: t_lever(s, 7, 12.0, 0.995)),
         ("frame", [188, 312], lambda s: t_wall(s, R_FRAME)))
K = {name: i for i, (name, _, _) in enumerate(KINDS)}
FRAME = [(K["frame"], 160, 192, 0, 312), (K["frame"], 4, 98, 64, 188), (K["frame"], 316, 98, 64, 188),
         (K["frame"], 160, 4, 0, 312)]                              # the floor, the walls, the ceiling: nothing leaves
FIXED, TARGET = 1, 2
COS = [F32(math.cos(2 * math.pi * a / 256)) for a in range(256)]
SIN = [F32(math.sin(2 * math.pi * a / 256)) for a in range(256)]


def template(kind, size):
    """(particles, links with their lengths, capsules) of a part, its floats as the tables have them"""
    pts, links, caps = KINDS[kind][2](size)
    pts = [(F32(a), F32(c), w, r, keep, f) for a, c, w, r, keep, f in pts]
    links = [(i, j, F32(math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])), k) for i, j, k in links]
    return pts, links, caps


# ---------------------------------------------------------------- levels
# A level: parts (kind, x, y, angle 256 a turn clockwise from pointing right, size, flags), 8 bytes each
# on the disk, and a goal: a box the TARGET ball must come to rest in
def pack(parts, goal):
    out = bytes((len(parts),))
    for kind, x, y, a, size, flags in parts:
        out += struct.pack("<BBhhBB", kind, flags, x, y, a & 255, size)
    return out + struct.pack("<hhhh", *goal)


def unpack(data):
    n = data[0]
    parts = [struct.unpack("<BBhhBB", data[1 + 8 * i:9 + 8 * i]) for i in range(n)]
    return [(k, x, y, a, size, flags) for k, flags, x, y, a, size in parts], struct.unpack("<hhhh", data[1 + 8 * n:9 + 8 * n])


def deg(d):
    return int(round(d * 256 / 360.0)) & 255


LEVEL1 = ([                                                         # (kind, x, y, angle, size, flags)
    (K["wall"], 56, 58, deg(24.2), 88, FIXED),                      # the ramp
    (K["wall"], 151, 77, 0, 112, FIXED),                            # the shelf
    (K["ball"], 26, 30, 0, 0, FIXED),
    *[(K["domino"], 128 + 16 * i, 76, 0, 20, 0) for i in range(5)], # the dominoes: the player's to place
    (K["catapult"], 244, 150, deg(12), 64, 0),
    (K["wall"], 274, 164, 0, 8, FIXED),                             # its stop
    (K["light ball"], 266, 149, 0, 0, FIXED | TARGET),
    (K["wall"], 80, 184, 64, 16, FIXED),                            # the basket's sides
    (K["wall"], 112, 184, 64, 16, FIXED),
], (82, 170, 110, 190))                                             # the goal: the light ball between them


# ---------------------------------------------------------------- the programs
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


def p_place():
    """P1: the particle. At loading: its X, Y its place in its part, KEEP and FRIC the angle's cosine and
    sine, its pixel word its anchor (s12.4); turned and added: where it is, and was; its pixel. C2: the
    particles"""
    p = S.Prog()
    p(pset(1, 0))
    p.label("place")
    p(ein(0, 1, PIX // 2, S.S12_4), ein(1, 1, PIX // 2 + 1, S.S12_4),          # the anchor (halves 14, 15)
      ein(2, 1, X), ein(3, 1, Y), ein(4, 1, KEEP), ein(5, 1, FRIC),
      S.fma(0, 2, 4), S.fms(0, 3, 5), S.fma(1, 2, 5), S.fma(1, 3, 4),
      eout(0, 1, X), eout(1, 1, Y), eout(0, 1, OX), eout(1, 1, OY),
      vout(0, S.V_S16, PIX, 1), vout(1, S.V_S16, PIX + 2, 1), pset(1, REC, rel=True))
    p.loop(2, "place")
    p(pend())
    return p


# ---------------------------------------------------------------- the host
class Level:
    """a level made into particles, links and capsules, as the 45GS02 does it"""

    def __init__(self, parts, goal):
        self.parts, self.goal = parts, goal
        self.pts, self.links, self.caps, self.bodies = [], [], [], []     # caps: (a, b, radius class, body, static)
        self.target = None
        for n, (kind, x, y, a, size) in enumerate(FRAME + [p[:5] for p in parts]):
            pts, links, caps = template(kind, size)
            base = len(self.pts)
            for along, across, w, r, keep, f in pts:
                self.pts.append((x, y, a, along, across, w, r, keep, f))
            for i, j, rest, k in links:
                self.links.append((base + i, base + j, rest, k))
            for i, j, r in caps:
                self.caps.append((base + i, base + j, r, n, pts[i][2] == 0 and pts[j][2] == 0))
            self.bodies.append((KINDS[kind][0], base, len(pts)))
            if n >= len(FRAME) and parts[n - len(FRAME)][5] & TARGET:
                self.target = base


class Host:
    """the game on the model: the MCP's part with its clocks, the 45GS02's here"""

    def __init__(self, parts, goal):
        u = self.u = S.Unit(15)
        self.place_at = u.load(p_place())
        self.prog_at = u.load(p_step())
        self.entries = u.at
        u.cmd(S.setctrl(1), S.pcnt(3, ITERS))
        self.level = Level(parts, goal)
        self.load()
        self.frames = 0
        self.clocks = 0
        self.ncand = []

    def load(self):
        """the level into the MCP: the particles' records, the place pass, the links"""
        u, L = self.u, self.level
        self.n = len(L.pts)
        u.smem[:4 * REC * 128] = 0
        self.rec = u.words(0, REC * self.n).reshape(self.n, REC)
        self.raw = u.smem[:4 * REC * self.n].reshape(self.n, 4 * REC)
        for i, (x, y, a, along, across, w, r, keep, f) in enumerate(L.pts):
            self.rec[i, X], self.rec[i, Y], self.rec[i, KEEP], self.rec[i, FRIC] = along, across, COS[a], SIN[a]
            self.raw[i, PIX:PIX + 4] = np.frombuffer(struct.pack("<hh", 16 * x, 16 * y), np.uint8)
            self.raw[i, 24:28] = np.frombuffer(struct.pack("<HH", S.f32(w) >> 16, S.f32(RADII[r]) >> 16), np.uint8)
        u.cmd(S.pcnt(2, self.n), S.prun(self.place_at, 1))
        for i, (x, y, a, along, across, w, r, keep, f) in enumerate(L.pts):
            self.rec[i, KEEP], self.rec[i, FRIC] = keep, FRICS[f]
        links = b"".join(struct.pack("<HHffI", REC * a, REC * b, rest, k, 0) for a, b, rest, k in L.links)
        u.vin[LINKS_AT:LINKS_AT + len(links)] = np.frombuffer(links, np.uint8)
        u.cmd(S.pcnt(1, max(len(L.links), 1)))
        self.static_box = {}

    def pixels(self):
        v = self.raw[:, PIX:PIX + 4].copy().view("<i2")
        return [(int(a), int(b)) for a, b in v]

    def candidates(self):
        """the 45GS02's part: each two capsules of different parts, one of which can move, whose boxes
        (from the particles' pixels, grown by each one's reach: its radius and half MARGIN, rounded up)
        overlap. The one that can move first (it rubs); the radii's sum and the less friction by tables"""
        px = self.pixels()
        L = self.level
        boxes = []
        for a, b, r, body, static in L.caps:
            g = int(math.ceil(RADII[r] + MARGIN / 2))
            boxes.append((min(px[a][0], px[b][0]) - g, max(px[a][0], px[b][0]) + g,
                          min(px[a][1], px[b][1]) - g, max(px[a][1], px[b][1]) + g))
        out = []
        for i in range(len(L.caps)):
            ai, bi, ri, ki, si = L.caps[i]
            x0, x1, y0, y1 = boxes[i]
            for j in range(i + 1, len(L.caps)):
                aj, bj, rj, kj, sj = L.caps[j]
                u0, u1, v0, v1 = boxes[j]
                if ki == kj or (si and sj) or x1 < u0 or u1 < x0 or y1 < v0 or v1 < y0:
                    continue
                R = F32(RADII[ri] + RADII[rj])
                mu = FRICS[min(L.pts[ai][8], L.pts[aj][8])]
                out.append((aj, bj, ai, bi, R, mu) if si else (ai, bi, aj, bj, R, mu))
        return out

    def frame(self):
        """the 45GS02 writes the contacts to try into the vertex array and their count into C0 (at least
        one: a particle against itself, which pushes nothing), then the MCP's steps"""
        u = self.u
        cand = self.candidates()[:NKMAX] or [(0, 0, 0, 0, 0.0, 0.0)]
        self.ncand.append(len(cand))
        data = b"".join(struct.pack("<HHHHff", REC * a, REC * b, REC * c, REC * d, R, mu) for a, b, c, d, R, mu in cand)
        u.vin[CONTACTS_AT:CONTACTS_AT + len(data)] = np.frombuffer(data, np.uint8)
        t = u.clock()
        u.cmd(S.pcnt(0, len(cand)), S.pcnt(2, self.n), S.prun(self.prog_at, STEPS))
        self.clocks += u.clock() - t
        self.frames += 1

    def solved(self):
        x, y = self.pixels()[self.level.target]
        g = self.level.goal
        return g[0] <= x <= g[2] and g[1] <= y <= g[3]


TH = (2, 3, 4, 0, 0)                    # a capsule's line by its radius class (balls are pictures)
COLOUR = {"wall": "wall", "frame": "frame", "plank": "plank", "domino": "domino", "crate": "crate",
          "lever": "lever", "catapult": "catapult"}
FRAME_BARS = ((4, 190, 317, 194), (2, 4, 6, 193), (314, 4, 318, 193), (4, 2, 317, 6))   # the frame as bars: x0, y0, x1, y1 (ends out)


def line(fb, x0, y0, x1, y1, th, c):
    """a line th pixels thick as tinker.asm draws it (DELVE's): th lines side by side, each from point to
    point by whole pixels; nothing if longer than 127 either way"""
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    if dx > 127 or dy > 127:
        return
    sx, sy = (1 if x1 >= x0 else -1), (1 if y1 >= y0 else -1)
    for k in range(th):
        o = k - th // 2
        x, y = (x0, y0 + o) if dx >= dy else (x0 + o, y0)
        if dx >= dy:
            err = dx >> 1
            for _ in range(dx + 1):
                fb[y, x] = c
                err -= dy
                if err < 0:
                    err += dx
                    y += sy
                x += sx
        else:
            err = dy >> 1
            for _ in range(dy + 1):
                fb[y, x] = c
                err -= dx
                if err < 0:
                    err += dy
                    x += sx
                y += sy


def blit(fb, img, x, y):
    h, w = img.shape
    if x < 0 or y < 0 or x + w > W or y + h > H:
        return                                                      # (tinker.asm draws nothing off the screen either)
    cut = fb[y:y + h, x:x + w]
    cut[img != 0] = img[img != 0]


TRAY = ("wall", "ball", "light ball", "plank", "domino", "crate", "lever", "catapult", "run")
TRAY_X, TRAY_Y, TRAY_STEP = 10, 8, 16   # the tray's icons: the first's corner, their spacing (16: tinker.asm shifts)
DEFAULT = {"wall": 64, "plank": 48, "crate": 16, "lever": 48, "catapult": 64}  # a new part's size (else its kind's first)
MAXPARTS = 40


def sheet():
    """the sheet as the disk has it: the blueprint, the frame's walls as bars, the tray"""
    fb = A.sheet()
    for x0, y0, x1, y1 in FRAME_BARS:
        fb[y0:y1, x0:x1] = A.C["frame"]
    for i, name in enumerate(TRAY):
        blit(fb, A.icon(name), TRAY_X + TRAY_STEP * i, TRAY_Y)
    return fb


def grow(name):
    """how much a part's box is bigger than its particles: its widest radius, rounded up, and 1"""
    sizes = dict((n, s) for n, s, f in KINDS)[name]
    return int(math.ceil(max(RADII[r] for a, c, w, r, keep, fc in template(K[name], sizes[0])[0]))) + 1


def body_box(h, b):
    """body b's box as the editor marks it: its particles' pixels and grow(kind) each way, kept on the screen"""
    kind, first, n = h.level.bodies[b]
    px = h.pixels()[first:first + n]
    g = grow(kind)
    return (max(min(p[0] for p in px) - g, 0), max(min(p[1] for p in px) - g, 0),
            min(max(p[0] for p in px) + g, W - 1), min(max(p[1] for p in px) + g, H - 1))


def hover(h, cx, cy):
    """the level's part under the cursor: of the boxes that hold it, the smallest across and down (the first of equals)"""
    best, sel = 0xFFFF, None
    for b in range(len(FRAME), len(h.level.bodies)):
        x0, y0, x1, y1 = body_box(h, b)
        if x0 <= cx <= x1 and y0 <= cy <= y1 and (x1 - x0) + (y1 - y0) < best:
            best, sel = (x1 - x0) + (y1 - y0), b - len(FRAME)
    return sel


def box_lines(fb, x0, y0, x1, y1, c):
    for a, b, p, q in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
        line(fb, a, b, p, q, 1, c)


def marks(fb, h, mode, cx, cy, held=None):
    """what the editor draws last: editing, the box of the part the keys act on (the held one, else the one under
    the cursor; grey if it is fixed); running, the stop sign over the run icon and, solved, a box inside the goal's;
    then the cursor"""
    if mode == 0:
        sel = held if held is not None else hover(h, cx, cy)
        if sel is not None:
            x0, y0, x1, y1 = body_box(h, sel + len(FRAME))
            box_lines(fb, x0, y0, x1, y1, A.C["post"] if h.level.parts[sel][5] & FIXED else A.C["text"])
    else:
        blit(fb, A.icon("stop"), TRAY_X + TRAY_STEP * (len(TRAY) - 1), TRAY_Y)
        if h.solved():
            g = h.level.goal
            box_lines(fb, g[0] + 2, g[1] + 2, g[2] - 2, g[3] - 2, A.C["goal"])
    blit(fb, A.CURSOR, cx, cy)
    return fb


def stage(h):
    """what does not move, drawn once at loading: the sheet, the goal, the walls, the levers' posts"""
    fb = sheet()
    px = h.pixels()
    g = h.level.goal
    fb[g[1], g[0]:g[2] + 1] = fb[g[3], g[0]:g[2] + 1] = A.C["goal"]
    fb[g[1]:g[3] + 1, g[0]] = fb[g[1]:g[3] + 1, g[2]] = A.C["goal"]
    for a, b, r, body, static in h.level.caps:
        kind = h.level.bodies[body][0]
        if static and kind != "frame":
            line(fb, px[a][0], px[a][1], px[b][0], px[b][1], TH[r], A.C[COLOUR[kind]])
    for kind, first, n in h.level.bodies:
        if kind in ("lever", "catapult"):
            x, y = px[first + 2]
            line(fb, x, y + 2, x, 189, 2, A.C["post"])
    return fb


def compose(h, st):
    """the frame: the stage, the moving capsules as lines, the balls, the pivots"""
    fb = st.copy()
    px = h.pixels()
    L = h.level
    for a, b, r, body, static in L.caps:
        if not static and a != b:
            line(fb, px[a][0], px[a][1], px[b][0], px[b][1], TH[r], A.C[COLOUR[L.bodies[body][0]]])
    for kind, first, n in L.bodies:
        x, y = px[first]
        if kind == "ball":
            blit(fb, A.BALL, x - 5, y - 5)
        elif kind == "light ball":
            blit(fb, A.LIGHT, x - 4, y - 4)
        elif kind in ("lever", "catapult"):
            x, y = px[first + 2]
            blit(fb, A.PIVOT, x - 1, y - 1)
    return fb


# ---------------------------------------------------------------- what tinker.asm needs
SHEET_AT, STAGE_AT = 0x40000, 0x50000   # the sheet from the disk; the stage drawn at loading
FB = (0x60000, 0x70000)
NPMAX, NCMAX, NKMAX, NLMAX = 128, 96, 256, 255     # particles, capsules, contacts a frame, links


def stream(prog, start=0):
    """a program's bytes for MPLOAD"""
    out = bytearray()
    for c in prog:
        if isinstance(c[0], str):
            e = start + prog.labels[c[2]]
            c = S.wide(0x2F if c[0] == "PLOOP" else 0x30, c[1], e >> 8, e >> 4 & 15, e & 15)
        form, op, regs, v = c
        out += bytes((op, regs)) + struct.pack("<I", v) if form == 1 else bytes((op, regs)) if form == 0 \
            else bytes((0x90, op, regs, v & 255))
    return bytes(out)


def fb_bytes(img):
    return bytes(img.reshape(200, 40, 8).transpose(1, 0, 2).reshape(-1))


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(int(pal[i][ch])) for ch in range(3) for i in range(256))


def entries():
    """every (kind, size) a level may have, in order: its template"""
    return [(k, size) + template(k, size) for k, (name, sizes, f) in enumerate(KINDS) for size in sizes]


def write(out):
    os.makedirs(out, exist_ok=True)
    by = lambda vals: "!byte " + ", ".join(str(v & 255) for v in vals)
    f32b = lambda v: struct.pack("<f", v)
    open(os.path.join(out, "tinker.sht"), "wb").write(b"\0\0" + fb_bytes(sheet()))
    place = p_place()
    pl = stream(place)
    st = stream(p_step(), len(place))
    open(os.path.join(out, "tinker_prog.bin"), "wb").write(pl + st)
    open(os.path.join(out, "tinker_pal.bin"), "wb").write(pal_bytes(A.PAL))
    open(os.path.join(out, "level1.bin"), "wb").write(pack(*LEVEL1))
    ents = entries()
    eidx = {(k, size): i for i, (k, size, *_) in enumerate(ents)}
    d = ["; tinker_data.inc - written by tinker.py"]
    for i, (k, size, pts, links, caps) in enumerate(ents):
        rows = b"".join(f32b(a) + f32b(c) + f32b(keep) + f32b(FRICS[fc]) + struct.pack("<HH", S.f32(w) >> 16, S.f32(RADII[r]) >> 16)
                        for a, c, w, r, keep, fc in pts)
        d.append("EP%d: %s" % (i, by(rows)))
        d.append("EL%d: %s" % (i, by(b"".join(bytes((a, b)) + f32b(rest) + f32b(kk) for a, b, rest, kk in links)) if links else "!byte 0"))
        d.append("EC%d: %s" % (i, by(v for a, b, r in caps for v in (a, b, r, pts[a][2] == 0 and pts[b][2] == 0))))
    for name, f in (("E_NP", lambda e: len(e[2])), ("E_NL", lambda e: len(e[3])), ("E_NC", lambda e: len(e[4]))):
        d.append("%s: %s" % (name, by(f(e) for e in ents)))
    for name, pre in (("E_PT", "EP"), ("E_LK", "EL"), ("E_CP", "EC")):
        d.append("%s_LO: !byte %s" % (name, ", ".join("<%s%d" % (pre, i) for i in range(len(ents)))))
        d.append("%s_HI: !byte %s" % (name, ", ".join(">%s%d" % (pre, i) for i in range(len(ents)))))
    ksz = [size for name, sizes, f in KINDS for size in sizes]
    d.append("KSZ: %s" % by(min(v, 255) for v in ksz))
    at, ats = 0, []
    for name, sizes, f in KINDS:
        ats.append(at)
        at += len(sizes)
    d.append("KSZAT: %s" % by(ats))
    d.append("KFIRST: %s" % by([eidx[(k, sizes[0])] for k, (name, sizes, f) in enumerate(KINDS)]))
    d.append("KNS: %s" % by(len(sizes) for name, sizes, f in KINDS))
    d.append("KCOL: %s" % by(A.C[COLOUR.get(name, "ink")] for name, sizes, f in KINDS))
    d.append("KBALL: %s" % by({"ball": 1, "light ball": 2}.get(name, 0) for name, sizes, f in KINDS))
    d.append("KLEVER: %s" % by(name in ("lever", "catapult") for name, sizes, f in KINDS))
    d.append("FRAMEP: %s" % by(v for k, x, y, a, size in FRAME for v in (eidx[(k, size)], x & 255, x >> 8, y, a)))
    d.append("COSF: %s" % by(b"".join(f32b(v) for v in COS)))
    d.append("SINF: %s" % by(b"".join(f32b(v) for v in SIN)))
    d.append("RSUM: %s" % by(b"".join(f32b(F32(RADII[i] + RADII[j])) for i in range(len(RADII)) for j in range(len(RADII)))))
    d.append("MUF: %s" % by(b"".join(f32b(FRICS[min(i, j)]) for i in range(len(FRICS)) for j in range(len(FRICS)))))
    d.append("REACH: %s" % by(int(math.ceil(r + MARGIN / 2)) for r in RADII))
    d.append("THICK: %s" % by(TH))
    d.append("KDEF: %s" % by(DEFAULT.get(name, sizes[0]) for name, sizes, f in KINDS))
    d.append("KGROW: %s" % by(grow(name) for name, sizes, f in KINDS))
    for name, img in (("SBALL", A.BALL), ("SLIGHT", A.LIGHT), ("SPIVOT", A.PIVOT), ("SCURSOR", A.CURSOR),
                      ("SSTOP", A.icon("stop"))):
        d.append("%s: %s" % (name, by(img.T.tobytes())))
    open(os.path.join(out, "tinker_data.inc"), "w").write("\n".join(d) + "\n")
    inc = ["; tinker.inc - written by tinker.py"]
    for name, v in (("W", W), ("H", H), ("REC", REC), ("NPMAX", NPMAX), ("NCMAX", NCMAX), ("NKMAX", NKMAX),
                    ("NLMAX", NLMAX), ("STEPS", STEPS), ("ITERS", ITERS), ("LINKS_AT", LINKS_AT), ("PLACE_AT", 0),
                    ("STEP_AT", len(place)), ("PROGLEN", len(pl) + len(st)), ("NFRAME", len(FRAME)),
                    ("NKINDS", len(KINDS)), ("NRAD", len(RADII)), ("NFRIC", len(FRICS)), ("PIXB", PIX),
                    ("R_X", 4 * X), ("R_Y", 4 * Y), ("R_OX", 4 * OX), ("R_OY", 4 * OY), ("R_KEEP", 4 * KEEP),
                    ("R_FRIC", 4 * FRIC), ("R_HALVES", 24), ("SHEET", SHEET_AT), ("STAGE", STAGE_AT),
                    ("FB0", FB[0]), ("FB1", FB[1]), ("FIXED", FIXED), ("TARGET", TARGET),
                    ("C_GOAL", A.C["goal"]), ("C_FRAME", A.C["frame"]), ("C_POST", A.C["post"]), ("C_TEXT", A.C["text"]),
                    ("TRAY_X", TRAY_X), ("TRAY_Y", TRAY_Y), ("TRAY_STEP", TRAY_STEP), ("NTRAY", len(TRAY)),
                    ("MAXPARTS", MAXPARTS), ("LEVELSIZE", 1 + 8 * MAXPARTS + 8),
                    ("FNP", sum(len(template(k, size)[0]) for k, x, y, a, size in FRAME)),
                    ("FNC", sum(len(template(k, size)[2]) for k, x, y, a, size in FRAME)),
                    ("FNL", sum(len(template(k, size)[1]) for k, x, y, a, size in FRAME))):
        inc.append("%s = $%x" % (name, v))
    open(os.path.join(out, "tinker.inc"), "w").write("\n".join(inc) + "\n")
    return len(ents), len(pl) + len(st)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    movie = "--movie" in sys.argv
    parts, goal = unpack(pack(*LEVEL1))                             # (through the disk's form)
    h = Host(parts, goal)
    frames = 600
    shots, mv = [], None
    if movie:
        mv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x400",
                               "-r", "60", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18", os.path.join(out, "tinker.mp4")],
                              stdin=subprocess.PIPE)
    at = (0, 60, 120, 180, 240, 300, 360, 450, 599)
    st = stage(h)
    for f in range(frames):
        h.frame()
        if mv or f in at:
            img = A.PAL[compose(h, st)]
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
    L = h.level
    print("%d particles, %d links, %d capsules; the programs %d entries" % (h.n, len(L.links), len(L.caps), h.entries))
    print("contacts to try a frame: average %.0f, most %d; the MCP a frame: %.3f ms (%d steps of %d iterations)" %
          (np.mean(h.ncand), max(h.ncand), h.clocks / frames / CLOCK * 1e3, STEPS, ITERS))
    print("the target ends at %s: %s; level 1 on the disk: %d bytes" % (h.pixels()[L.target], "SOLVED" if h.solved()
                                                                       else "not in the goal", len(pack(*LEVEL1))))


if __name__ == "__main__":
    if len(sys.argv) > 1 and "--" not in " ".join(sys.argv[1:]) and sys.argv[-1] != "--movie":
        n, pl = write(sys.argv[1])
        print("tinker: %d part templates; the programs %d bytes" % (n, pl))
    else:
        main()

"""MCP-4 stage 0, workload 1: particles, contacts, springs, soft and rigid bodies.

Balls, a rope bridge, a cloth, a lattice of springs, two jelly blocks and a
rigid one fall onto a hilly ground. Every sum is an MCP program on the model
with the hardware's clocks (stage0.py, clk4.c); the host does what the CPU
would: the list of pairs that may touch, and the order of the PRUNs.

    python3 particles.py            the run, its clocks, out/particles.png
    python3 particles.py --frames 600 --iter 6
"""
import argparse, math, os, random, zlib
from stage0 import *

W, H = 320, 200
G, DAMP = 0.12, 0.995                 # gravity a step, what of its velocity a particle keeps
BOUNCE, FRICTION = 0.4, 0.5           # at the ground
TW, TN = 8, 41                        # the ground: a height every 8 pixels
MARGIN = 1.5                          # pairs this much further apart than touching are candidates too
E_GROUND = 992                        # the ground's heights: the last entries of the state memory
E_BODY = 990                          # --loops: a word a body, its stiffness
LINKS_AT = 0                          # the vertex array: links first (16 bytes each), then the candidates (8)


def ground(x):
    return 178 - 26 * math.exp(-((x - 215) / 42) ** 2) - 14 * math.exp(-((x - 70) / 30) ** 2)


class Scene:
    def __init__(self):
        self.p = []                   # x, y, w (inverse mass), r, group
        self.rest = {}                # particle: its place in its body
        self.links = []               # a, b, rest length, stiffness
        self.bodies = []              # first, n, stiffness
        rnd = random.Random(7)
        for i in range(96):           # balls
            self.add(18 + (i % 16) * 7.5 + rnd.uniform(-1, 1), 8 + (i // 16) * 7.5 + rnd.uniform(-1, 1), 1, 3, 0)
        a = len(self.p)               # a rope bridge, its ends held
        for i in range(20):
            self.add(150 + i * 6, 118, 0 if i in (0, 19) else 1, 2, 1)
            if i:
                self.link(a + i - 1, a + i, 1.0)
        a = len(self.p)               # a cloth, two corners and the middle of its top held
        for j in range(8):
            for i in range(10):
                self.add(232 + i * 5, 18 + j * 5, 0 if j == 0 and i in (0, 5, 9) else 1, 2, 2)
                if i:
                    self.link(a + j * 10 + i - 1, a + j * 10 + i, 0.9)
                if j:
                    self.link(a + (j - 1) * 10 + i, a + j * 10 + i, 0.9)
        a = len(self.p)               # a lattice of springs
        for j in range(4):
            for i in range(4):
                self.add(26 + i * 6, 70 + j * 6, 1, 3, 3)
        for j in range(4):
            for i in range(4):
                for di, dj in ((1, 0), (0, 1), (1, 1), (1, -1)):
                    if 0 <= i + di < 4 and 0 <= j + dj < 4:
                        self.link(a + j * 4 + i, a + (j + dj) * 4 + i + di, 0.35)
        for x, y, k, g in ((185, 60, 0.25, 4), (112, 78, 0.25, 4), (205, 20, 1.0, 5)):   # two jellies, a rigid block
            a = len(self.p)
            for j in range(4):
                for i in range(4):
                    self.add(x + i * 6, y + j * 6, 1, 3, g)
                    self.rest[a + j * 4 + i] = (i * 6 - 9.0, j * 6 - 9.0)
            self.bodies.append((a, 16, k))

    def add(self, x, y, w, r, g):
        self.p.append([x, y, w, r, g])

    def link(self, a, b, k):
        d = math.hypot(self.p[a][0] - self.p[b][0], self.p[a][1] - self.p[b][1])
        self.links.append((a, b, d, k))


# ---- the programs ----
# A particle is an entry: x, y, old x, old y, its place in its body (FP32);
# inverse mass and radius (top halves, bytes 24 and 26); its pixel (s16, 28 and 30).
X, Y, OX, OY, RX, RY = range(6)       # the words
HW, HR = 12, 13                       # the halves


def p_predict():
    """P1: the particle. F15 the damping."""
    p = Prog()
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY), ein(4, 1, HW, HALF),
      vout(0, V_FP32, 8, 1), vout(1, V_FP32, 12, 1),
      sub3(5, 0, 2), sub3(6, 1, 3), fma(0, 5, 15), fma(1, 6, 15),
      mem("FCMP", 4, 0.0))
    p.skip(EQUAL)                     # it is held: no gravity
    p(mem("FADD", 1, G))
    p.land()
    p(vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), pset(1, 8, rel=True), pend())
    return p


def p_contact():
    """a record: the two particles' pointers. Not touching: the pass ends early."""
    p = Prog()
    p(pget(1, 0), pget(2, 2), vnext(),
      ein(0, 1, X), ein(1, 1, Y), ein(2, 2, X), ein(3, 2, Y), ein(5, 1, HR, HALF), ein(7, 2, HR, HALF),
      sub3(8, 2, 0), sub3(9, 3, 1), add3(10, 5, 7),
      mul3(11, 8, 8), fma(11, 9, 9), mul3(12, 10, 10),
      reg("FCMP", 11, 12))
    p.skip(LESS)
    p(pend())
    p.land()
    p(ein(4, 1, HW, HALF), ein(6, 2, HW, HALF),
      reg("FSQRT", 11, 11), mem("FMAX", 11, 1e-4),
      add3(13, 4, 6), mem("FMAX", 13, 1e-6),
      sub3(12, 10, 11), mul3(14, 11, 13), reg("FDIV", 12, 14),
      reg("FMUL", 8, 12), reg("FMUL", 9, 12),
      fms(0, 8, 4), fms(1, 9, 4), fma(2, 8, 6), fma(3, 9, 6),
      vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), vout(2, V_FP32, 0, 2), vout(3, V_FP32, 4, 2), pend())
    return p


def p_link():
    """a record: the two pointers, the rest length, the stiffness"""
    p = Prog()
    p(pget(1, 0), pget(2, 2), vinw(10, 1), vinw(15, 2), vnext(),
      ein(0, 1, X), ein(1, 1, Y), ein(2, 2, X), ein(3, 2, Y), ein(4, 1, HW, HALF), ein(6, 2, HW, HALF),
      sub3(8, 2, 0), sub3(9, 3, 1), mul3(11, 8, 8), fma(11, 9, 9),
      reg("FSQRT", 11, 11), mem("FMAX", 11, 1e-4),
      add3(13, 4, 6), mem("FMAX", 13, 1e-6),
      sub3(12, 11, 10), reg("FMUL", 12, 15), mul3(14, 11, 13), reg("FDIV", 12, 14),
      reg("FMUL", 8, 12), reg("FMUL", 9, 12),
      fma(0, 8, 4), fma(1, 9, 4), fms(2, 8, 6), fms(3, 9, 6),
      vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), vout(2, V_FP32, 0, 2), vout(3, V_FP32, 4, 2), pend())
    return p


def p_centre():
    """F12, F13 += x, y"""
    return Prog()(ein(0, 1, X), ein(1, 1, Y), reg("FADD", 12, 0), reg("FADD", 13, 1), pset(1, 8, rel=True), pend())


def p_turn():
    """F10 += rest . (p - centre), F11 += rest x (p - centre)"""
    return Prog()(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, RX), ein(3, 1, RY),
                  reg("FSUB", 0, 12), reg("FSUB", 1, 13),
                  fma(10, 2, 0), fma(11, 2, 1), fma(10, 3, 1), fms(11, 3, 0),
                  pset(1, 8, rel=True), pend())


def p_pull():
    """toward centre + turn x rest, by F14"""
    return Prog()(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, RX), ein(3, 1, RY),
                  reg("FMOVE", 4, 12), reg("FMOVE", 5, 13), fma(4, 10, 2), fma(5, 11, 2),
                  fms(4, 11, 3), fma(5, 10, 3),
                  sub3(4, 4, 0), sub3(5, 5, 1), fma(0, 4, 14), fma(1, 5, 14),
                  vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), pset(1, 8, rel=True), pend())


def p_bounds():
    """the walls, and the ground: its height read at the particle's x. P3: the
    heights. F14 the bounce, F15 the friction."""
    p = Prog()
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY), ein(5, 1, HR, HALF),
      mem("FMOVE", 6, 0.0), reg("FADD", 6, 5), reg("FMAX", 0, 6),
      mem("FMOVE", 7, float(W - 1)), reg("FSUB", 7, 5), reg("FMIN", 0, 7),
      reg("FMOVE", 8, 0), mem("FMUL", 8, 1.0 / TW), reg("FRINT", 9, 8), reg("FSUB", 8, 9),
      pidx(2, 3, 9), ein(10, 2, 0), ein(11, 2, 1),
      sub3(11, 11, 10), fma(10, 11, 8), reg("FSUB", 10, 5),
      reg("FCMP", 1, 10))
    p.skip(LESS | EQUAL)              # above the ground
    p(sub3(12, 1, 3), reg("FMOVE", 1, 10), reg("FMOVE", 3, 10), fma(3, 12, 14),
      sub3(13, 0, 2), fma(2, 13, 15))
    p.land()
    p(vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), vout(2, V_FP32, 8, 1), vout(3, V_FP32, 12, 1),
      pset(1, 8, rel=True), pend())
    return p


def p_finish():
    """the pixel"""
    return Prog()(ein(0, 1, X), ein(1, 1, Y), vout(0, V_S16, 28, 1), vout(1, V_S16, 30, 1),
                  pset(1, 8, rel=True), pend())


def p_iter(cand_at, first, per_body, n):
    """--loops: a whole iteration as one pass (contacts, links, the bodies, the
    bounds), with the counters: C0 the pairs, C1 the links, C3 the bodies, C2 a
    body's particles and then all particles. The bodies are one after another
    and of one size. PRUN's passes are the iterations."""
    p = Prog()
    c, back = p_contact(), -8 * per_body
    p(lset(cand_at, 0))
    p.label("contact")
    p(*c[:16])
    p.jump(GREATER | EQUAL, "cnext")      # not touching
    p(*c[18:-1])
    p.label("cnext")
    p.loop(0, "contact")
    p(lset(LINKS_AT, 3))
    p.label("link")
    p(*p_link()[:-1])
    p.loop(1, "link")
    p(pset(1, 8 * first), pset(4, 8 * E_BODY), pcnt(2, per_body))
    p.label("body")
    p(mem("FMOVE", 12, 0.0), mem("FMOVE", 13, 0.0))
    p.label("centre")
    p(*p_centre()[:-1])
    p.loop(2, "centre")
    p(mem("FMUL", 12, 1.0 / per_body), mem("FMUL", 13, 1.0 / per_body), pset(1, back, rel=True),
      mem("FMOVE", 10, 0.0), mem("FMOVE", 11, 0.0))
    p.label("turn")
    p(*p_turn()[:-1])
    p.loop(2, "turn")
    p(mul3(8, 10, 10), fma(8, 11, 11), reg("FSQRT", 8, 8), mem("FMAX", 8, 1e-6),
      reg("FDIV", 10, 8), reg("FDIV", 11, 8), ein(14, 4, 0), pset(1, back, rel=True))
    p.label("pull")
    p(*p_pull()[:-1])
    p.loop(2, "pull")
    p(pset(4, 1, rel=True))
    p.loop(3, "body")
    p(mem("FMOVE", 14, BOUNCE), mem("FMOVE", 15, FRICTION), pset(1, 0), pset(3, 8 * E_GROUND), pcnt(2, n))
    p.label("bounds")
    p(*p_bounds()[:-1])
    p.loop(2, "bounds")
    p(pend())
    return p


def p_link_shares(rsqrt=False):
    """as p_link, but the record has each end's share of the correction
    (stiffness x w / (w1 + w2), worked out once), so no masses are loaded.
    rsqrt: for the clocks only, what a reciprocal square root would save (the
    FSQRT stands in for it: one iterative operation where there were two)."""
    p = Prog()
    p(pget(1, 0), pget(2, 2), vinw(10, 1), vinw(14, 2), vinw(15, 3), vnext(),
      ein(0, 1, X), ein(1, 1, Y), ein(2, 2, X), ein(3, 2, Y),
      sub3(8, 2, 0), sub3(9, 3, 1), mul3(11, 8, 8), fma(11, 9, 9), reg("FSQRT", 11, 11))
    if rsqrt:
        p(mul3(12, 10, 11))
    else:
        p(mem("FMAX", 11, 1e-4), reg("FMOVE", 12, 10), reg("FDIV", 12, 11))
    p(mem("FSUBR", 12, 1.0), reg("FMUL", 8, 12), reg("FMUL", 9, 12),
      fma(0, 8, 14), fma(1, 9, 14), fms(2, 8, 15), fms(3, 9, 15),
      vout(0, V_FP32, 0, 1), vout(1, V_FP32, 4, 1), vout(2, V_FP32, 0, 2), vout(3, V_FP32, 4, 2), pend())
    return p


def bench():
    """each pass alone, on 256 items of one kind: its clocks an item"""
    n = 256
    rows = []

    def unit(progf, pairs_touch=None, rec=8):
        u = Unit(15)
        at = u.load(progf())
        st = u.words(0, 8 * 1024)
        for i in range(2 * n):
            x = 10.0 + 12 * (i // 2 % 16) + (4.5 if i % 2 and pairs_touch else 0) + (0 if pairs_touch is not False else 40 * (i % 2))
            y = 10.0 + 9 * (i // 32)
            st[8 * i:8 * i + 6] = (x, y, x, y - 0.5, 1.0, 2.0)
            u.smem[32 * i + 24:32 * i + 28] = np.frombuffer(struct.pack("<HH", f32(1.0) >> 16, f32(3.0) >> 16), np.uint8)
        st[8 * E_GROUND:8 * E_GROUND + TN] = [100.0 + i for i in range(TN)]
        for i in range(n):
            if rec == 8:
                u.vin[8 * i:8 * i + 4] = np.frombuffer(struct.pack("<HH", 16 * i, 16 * i + 8), np.uint8)
            else:
                u.vin[16 * i:16 * i + 16] = np.frombuffer(struct.pack("<HHfff", 16 * i, 16 * i + 8, 5.0, 0.5, 0.5), np.uint8)
        u.cmd(setctrl(1), mem("FMOVE", 14, 0.4), mem("FMOVE", 15, 0.5), pset(1, 0), pset(3, 8 * E_GROUND))
        return u, at

    def run(name, progf, cmds, **kw):
        u, at = unit(progf, **kw)
        t = u.clock()
        u.cmd(*cmds(at))
        u.ok()
        rows.append((name, len(progf()), (u.clock() - t) / n))

    run("predict", p_predict, lambda at: [prun(at, n)])
    run("contact, not touching", p_contact, lambda at: [prun(at, n)], pairs_touch=False)
    run("contact, touching", p_contact, lambda at: [prun(at, n)], pairs_touch=True)
    for name, f in (("link", p_link), ("link, shares in the record", p_link_shares),
                    ("link, shares, a reciprocal square root (clocks only)", lambda: p_link_shares(True))):
        u, at = unit(f, pairs_touch=True, rec=16)
        u.vfmt(3)
        t = u.clock()
        u.cmd(prun(at, n))
        rows.append((name, len(f()), (u.clock() - t) / n))
    run("shape: centre", p_centre, lambda at: [prun(at, n)])
    run("shape: turn", p_turn, lambda at: [prun(at, n)])
    run("shape: pull", p_pull, lambda at: [prun(at, n)])
    run("bounds, in the air", p_bounds, lambda at: [prun(at, n)])
    u, at = unit(p_bounds)
    st = u.words(0, 8 * 1024)
    st[1:8 * n:8] = 150.0              # under the ground
    t = u.clock()
    u.cmd(prun(at, n))
    rows.append(("bounds, on the ground", len(p_bounds()), (u.clock() - t) / n))
    run("finish", p_finish, lambda at: [prun(at, n)])
    print("%-56s %8s %8s %6s" % ("a pass of", "entries", "clocks", "us"))
    for name, ent, c in rows:
        print("%-56s %8d %8.1f %6.2f" % (name, ent, c, c / 40.5))


def candidates(sc, pos, linked):
    """what the CPU does: the pairs that may touch, by a grid"""
    cell = 8.0
    grid = {}
    for i, (x, y) in enumerate(pos):
        grid.setdefault((int(x // cell), int(y // cell)), []).append(i)
    out = []
    for (cx, cy), members in grid.items():
        for dx, dy in ((0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
            other = grid.get((cx + dx, cy + dy))
            if not other:
                continue
            for a in members:
                for b in other:
                    if (dx, dy) == (0, 0) and b <= a:
                        continue
                    if (min(a, b), max(a, b)) in linked:
                        continue
                    r = sc.p[a][3] + sc.p[b][3] + MARGIN
                    if (pos[a][0] - pos[b][0]) ** 2 + (pos[a][1] - pos[b][1]) ** 2 < r * r:
                        out.append((a, b))
    return out


def picture(sc, pos, hs):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (16, 18, 34)
    for x in range(W):
        f = x / TW
        i = int(f)
        h = hs[i] + (hs[i + 1] - hs[i]) * (f - i)
        img[int(h):, x] = (58, 74, 52)
    cols = [(236, 200, 96), (200, 160, 110), (150, 190, 240), (240, 130, 150), (130, 220, 150), (210, 210, 220)]

    def line(a, b, c):
        n = int(max(abs(a[0] - b[0]), abs(a[1] - b[1]))) + 1
        for k in range(n + 1):
            x, y = int(a[0] + (b[0] - a[0]) * k / n), int(a[1] + (b[1] - a[1]) * k / n)
            if 0 <= x < W and 0 <= y < H:
                img[y, x] = c
    for a, b, _, _ in sc.links:
        line(pos[a], pos[b], tuple(v // 2 for v in cols[sc.p[a][4]]))
    yy, xx = np.mgrid[0:H, 0:W]
    for i, (x, y) in enumerate(pos):
        r = sc.p[i][3]
        m = (xx - x) ** 2 + (yy - y) ** 2 <= (r - 0.3) ** 2
        img[m] = cols[sc.p[i][4]] if sc.p[i][2] else (255, 255, 255)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--iter", type=int, default=4)
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--loops", action="store_true", help="the iterations are one PRUN (PCNT, PLOOP, PJUMP)")
    a = ap.parse_args()
    if a.bench:
        return bench()
    sc = Scene()
    n = len(sc.p)
    u = Unit(15)
    progs = {k: u.load(f()) for k, f in (("predict", p_predict), ("contact", p_contact), ("link", p_link),
                                         ("centre", p_centre), ("turn", p_turn), ("pull", p_pull),
                                         ("bounds", p_bounds), ("finish", p_finish))}
    sizes = dict(zip(progs, [len(f()) for f in (p_predict, p_contact, p_link, p_centre, p_turn, p_pull, p_bounds, p_finish)]))
    # the state: the particles, the ground's heights
    st = u.words(0, 8 * 1024)
    for i, (x, y, w, r, g) in enumerate(sc.p):
        rx, ry = sc.rest.get(i, (0.0, 0.0))
        st[8 * i:8 * i + 6] = (x, y, x, y, rx, ry)
        u.smem[32 * i + 24:32 * i + 28] = np.frombuffer(struct.pack("<HH", f32(w) >> 16, f32(r) >> 16), np.uint8)
    hs = [ground(i * TW) for i in range(TN)]
    st[8 * E_GROUND:8 * E_GROUND + TN] = hs
    # the links, once
    for i, (pa, pb, d, k) in enumerate(sc.links):
        u.vin[16 * i:16 * i + 16] = np.frombuffer(struct.pack("<HHffI", 8 * pa, 8 * pb, d, k, 0), np.uint8)
    cand_at = 16 * len(sc.links)
    linked = {(min(pa, pb), max(pa, pb)) for pa, pb, _, _ in sc.links}
    for first, cnt, _ in sc.bodies:
        linked |= {(i, j) for i in range(first, first + cnt) for j in range(i + 1, first + cnt)}
    u.cmd(setctrl(1))                  # toward -inf: FRINT and the pixels are floors
    if a.loops:
        first, per = sc.bodies[0][0], sc.bodies[0][1]
        assert all(c == per and f == first + i * per for i, (f, c, _) in enumerate(sc.bodies))
        st[8 * E_BODY:8 * E_BODY + len(sc.bodies)] = [k for _, _, k in sc.bodies]
        progs["iter"] = u.load(p_iter(cand_at, first, per, n))
        u.cmd(pcnt(1, len(sc.links)), pcnt(3, len(sc.bodies)))
    q0 = u.queued
    frames, worst, ncand, ntouch = [], 0, 0, 0
    shots = {0, a.frames // 6, a.frames // 3, a.frames * 2 // 3, a.frames - 1}
    strip = []
    for fr in range(a.frames):
        t0 = u.clock()
        u.time("predict", mem("FMOVE", 15, DAMP), pset(1, 0), prun(progs["predict"], n), n=n)
        pos = [(float(st[8 * i]), float(st[8 * i + 1])) for i in range(n)]
        cand = candidates(sc, pos, linked)
        assert cand_at + 8 * len(cand) <= 16384, "the vertex array is full"
        for i, (pa, pb) in enumerate(cand):
            u.vin[cand_at + 8 * i:cand_at + 8 * i + 4] = np.frombuffer(struct.pack("<HH", 8 * pa, 8 * pb), np.uint8)
        ncand += len(cand)
        if a.loops:
            assert cand                # (with none: a pair that is far apart)
            u.time("iterations", pcnt(0, len(cand)), prun(progs["iter"], a.iter), n=1)
        for it in range(a.iter) if not a.loops else ():
            if cand:
                before = u.stat()["iterative"]
                u.vfmt(0)
                u.vinidx(cand_at)
                u.time("contact", prun(progs["contact"], len(cand)), n=len(cand))
                ntouch += (u.stat()["iterative"] - before) // 2
            u.vfmt(3)
            u.vinidx(LINKS_AT)
            u.time("link", prun(progs["link"], len(sc.links)), n=len(sc.links))
            for first, cnt, k in sc.bodies:
                u.time("shape", mem("FMOVE", 12, 0.0), mem("FMOVE", 13, 0.0), pset(1, 8 * first),
                       prun(progs["centre"], cnt), mem("FMUL", 12, 1.0 / cnt), mem("FMUL", 13, 1.0 / cnt),
                       mem("FMOVE", 10, 0.0), mem("FMOVE", 11, 0.0), pset(1, 8 * first),
                       prun(progs["turn"], cnt),
                       mul3(8, 10, 10), fma(8, 11, 11), reg("FSQRT", 8, 8), mem("FMAX", 8, 1e-6),
                       reg("FDIV", 10, 8), reg("FDIV", 11, 8),
                       mem("FMOVE", 14, k), pset(1, 8 * first), prun(progs["pull"], cnt), n=cnt)
            u.time("bounds", mem("FMOVE", 14, BOUNCE), mem("FMOVE", 15, FRICTION), pset(1, 0), pset(3, 8 * E_GROUND),
                   prun(progs["bounds"], n), n=n)
        u.time("finish", pset(1, 0), prun(progs["finish"], n), n=n)
        u.ok()
        frames.append(u.clock() - t0)
        if fr in shots:
            pos = [(float(st[8 * i]), float(st[8 * i + 1])) for i in range(n)]
            strip.append(picture(sc, pos, hs))
    pos = np.array([(st[8 * i], st[8 * i + 1]) for i in range(n)])
    assert np.isfinite(pos).all() and pos[:, 0].min() >= 0 and pos[:, 0].max() <= W and pos[:, 1].max() <= H
    png(os.path.join(OUT, "particles.png"), np.concatenate(strip, axis=0))
    nb = sum(c for _, c, _ in sc.bodies)
    print("particles %d, links %d, bodies %d (%d particles), iterations %d, frames %d" %
          (n, len(sc.links), len(sc.bodies), nb, a.iter, a.frames))
    print("candidates a frame %.0f, touching a pass %.0f" % (ncand / a.frames, ntouch / a.frames / a.iter))
    print("program entries: %s = %d of 512" % (sizes, u.at))
    print("%-10s %12s %10s %14s" % ("pass", "clocks/frame", "ms/frame", "clocks an item"))
    for k in ("predict", "iterations", "contact", "link", "shape", "bounds", "finish"):
        if k not in u.clocks:
            continue
        print("%-10s %12.0f %10.3f %14.1f" % (k, u.clocks[k] / a.frames, ms(u.clocks[k]) / a.frames, u.clocks[k] / u.count[k]))
    print("a frame: %.2f ms on average, %.2f ms the longest" % (ms(sum(frames)) / a.frames, ms(max(frames))))
    print("commands through the queue a frame: %.0f; the state's checksum at the end: %08x" %
          ((u.queued - q0) / a.frames, zlib.crc32(u.smem[:32 * n].tobytes())))
    s = u.stat()
    tot = sum(frames)
    print("of its clocks: waiting for a register %.0f%%, for the iterative unit %.0f%%, for the memory's port %.0f%%" %
          (100 * s["wait_reg"] / tot, 100 * s["wait_iter"] / tot, 100 * s["wait_mem"] / tot))
    print("a frame: commands %.0f, loads %.0f, stores %.0f, iterative operations %.0f; a load or a store in %.0f%% of the clocks" %
          (s["commands"] / a.frames, s["loads"] / a.frames, s["stores"] / a.frames, s["iterative"] / a.frames,
           100 * (s["loads"] + s["stores"]) / tot))


if __name__ == "__main__":
    main()

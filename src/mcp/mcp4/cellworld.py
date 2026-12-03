"""MCP-4, the cell unit at work (MCP4.md, "Stage 3"): two workloads on the
model's stage 7 with the clocks.

1. Materials acting on each other. A spark in a pool of oil; the fire takes
   the wooden post that stands in it, chars it cell by cell and climbs it
   to the floor of a tank; the floor burns through and the water comes
   down on the fire. Wood's five bits are its fuel, fire's how long it
   still lives, smoke's how thick it is, water's how warm.

2. Particles and cells. Grains, embers and drops are particles: a program
   moves each a step, asks the cell it would enter (CIN), and where that
   is not empty leaves its material in the cell it came from (COUT) and
   starts again at its source. Sand heaps up where it lands, embers set a
   wood pile alight, drops put it out.

    python3 cellworld.py                both, the counts, out/cellworld_*.png
    python3 cellworld.py --movie        and out/cellworld_*.mp4 (needs ffmpeg)
"""
import argparse, os, subprocess
from stage0 import np, png, OUT, CLOCK, ms
import stage0 as S
from stage0 import reg, mem, add3, ein, eout, pset, pcnt, pend, prun, pidx, cin, cout, cstep, cset, setctrl
import cellunit as C
from cellunit import EMPTY, STONE, SAND, WATER, OIL, WOOD, FIRE, SMOKE

W, H = 160, 100
GRID = 8192                                 # the grid's first word: byte 32,768 of the state memory, by rows
FUEL, LIFE, THICK = 4, 15, 15               # wood's fuel; a fire's life; a smoke's most


# ---------------------------------------------------------------- the materials
def rule(b, r0, r1, rare, keen=False):
    """a b over c d. r0, r1: coins; rare: 1 in 8.
    The event makes every cell of the block count: wood its fuel down, fire its life, smoke its
    thickness, water its warmth up (the records below).
    keen (the CELLS demo's): wood chars in every step it shares a block with fire, and a fire with
    nothing to feed it rises only a step in four, so a flame beside wood stays long enough to take it."""
    q = b.m
    fire, fuel = FIRE in q, WOOD in q or OIL in q
    if fire and WATER in q:                 # water puts fire out, and is warmed by it
        for i in range(4):
            if q[i] == FIRE and r0:
                b.become(i, SMOKE)
        b.event = 1
    elif fire:
        for i in range(4):                  # oil catches, a cell now and then: a pool burns for long
            if q[i] == OIL and rare:
                b.become(i, FIRE)
        if r0 and rare:                     # over a fire that is fed, a flame; over one that is not, smoke
            for i in (0, 1):
                if q[i] == EMPTY and q[i + 2] == FIRE:
                    b.become(i, FIRE if fuel else SMOKE)
                    break
        b.event = 1 if keen and WOOD in q else r1           # wood chars, fire burns down
    elif SMOKE in q and WATER not in q:
        b.event = rare                      # smoke thins
    hold = fire and fuel                    # a fire stays on what feeds it
    still = True
    for t, u in ((0, 2), (1, 3)):           # down: the heavier of a column sinks; fire and smoke rise on a coin
        if C.MOVES[q[t]] and C.MOVES[q[u]] and C.HEAVY[q[t]] > C.HEAVY[q[u]] and (C.HEAVY[q[u]] >= 0 or r0) \
                and not (hold and FIRE in (q[t], q[u])) and not (keen and q[u] == FIRE and not r1):
            b.swap(t, u)
            still = False
    for t, u, side, under in ((0, 3, 1, 2), (1, 2, 0, 3)):      # aslant: what cannot sink slides
        if (C.MOVES[q[t]] and C.HEAVY[q[t]] > 0 and C.MOVES[q[u]] and C.HEAVY[q[t]] > C.HEAVY[q[u]]
                and C.MOVES[q[side]] and C.HEAVY[q[t]] > C.HEAVY[q[side]] and C.HEAVY[q[under]] >= C.HEAVY[q[t]]
                and (q[t] != SAND or r1)):
            b.swap(t, u)
            still = False
            break
    for t, u in ((2, 3), (0, 1)):           # sideways, in a block where nothing fell: what flows
        x, y = q[t], q[u]
        if not still or x == y or not (C.MOVES[x] and C.MOVES[y]) or not (C.FLOWS[x] or C.FLOWS[y]) or SAND in (x, y):
            continue
        if FIRE in (x, y) or SMOKE in (x, y):
            if hold or not r1:              # the light things: on a coin
                continue
        elif t == 0 and EMPTY in (q[2], q[3]):
            continue                        # a liquid, every step, and in the upper row only over something
        b.swap(t, u)
        break


def records():
    R = S.crecord
    return [R(me=EMPTY), R(me=STONE), R(S.BORN_RANDOM, 31, me=SAND),
            R(S.BORN_K, 0, S.KEEP, S.MORE1, high=SMOKE, me=WATER),          # warmed 31 times it is steam
            R(me=OIL),
            R(S.BORN_K, FUEL, S.KEEP, S.LESS1, low=FIRE, me=WOOD),          # charred through, it burns
            R(S.BORN_K, LIFE, S.KEEP, S.LESS1, low=SMOKE, me=FIRE),         # burnt down, it is smoke
            R(S.BORN_RANDOM, THICK, S.KEEP, S.LESS1, low=EMPTY, me=SMOKE)]  # thinned out, it is gone


def rule_keen(b, r0, r1, rare):
    return rule(b, r0, r1, rare, keen=True)


def setup(u):
    u.table(C.table(rule))
    u.records(records())
    u.cmd(setctrl(1), cset(S.CWORDS, W // 4), cset(S.CPAIRS, H // 2), cset(S.CSTRIDE, W // 4),
          S.csel(S.COIN, S.COIN, S.RARE), S.crate(0, 0, 3), pset(3, GRID))


def grid(u):
    return u.smem[4 * GRID:4 * GRID + W * H].reshape(H, W)


def fill(g, sl, m, v=None, rng=None):
    """cells of material m; their five bits v, or random ones"""
    n = g[sl].shape
    g[sl] = m | ((rng.integers(0, 32, n) if v is None else np.full(n, v)).astype(np.uint8) << 3)


# ---------------------------------------------------------------- the picture: a palette of 256
def palette():
    pal = np.zeros((256, 3), np.float32)
    base = {EMPTY: (14, 16, 30), STONE: (96, 98, 110), SAND: (224, 190, 110), WATER: (50, 110, 230),
            OIL: (70, 52, 30), WOOD: (150, 104, 60), FIRE: (255, 150, 40), SMOKE: (150, 150, 160)}
    for b in range(256):
        m, v = b & 7, b >> 3
        c = np.array(base[m], np.float32)
        if m in (STONE, SAND, OIL):
            c = c + (v % 5 - 2) * 5                                 # a grain
        elif m == WATER:
            c = c + (np.array((215, 225, 240)) - c) * v / 31        # the warmer the paler
        elif m == WOOD:
            c = c * (0.25 + 0.75 * min(v, FUEL) / FUEL)             # charring
        elif m == FIRE:
            c = np.array((150, 20, 10)) + (np.array((255, 240, 150)) - np.array((150, 20, 10))) * min(v, LIFE) / LIFE
        elif m == SMOKE:
            c = np.array(base[EMPTY]) + (c - np.array(base[EMPTY])) * (0.25 + 0.75 * min(v, THICK) / THICK)
        pal[b] = c
    return np.clip(pal, 0, 255).astype(np.uint8)


PAL = palette()


def picture(g, dots=(), scale=2):
    rgb = PAL[g].copy()
    for x, y, c in dots:
        if 0 <= int(y) < H and 0 <= int(x) < W:
            rgb[int(y), int(x)] = c
    return np.kron(rgb, np.ones((scale, scale, 1), np.uint8))


def sheet(shots, cols=2):
    rows = [np.concatenate(shots[i:i + cols], 1) for i in range(0, len(shots), cols)]
    return np.concatenate(rows, 0)


class Movie:
    def __init__(self, name, on):
        self.p = None
        if on:
            self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                       "-s", "%dx%d" % (4 * W, 4 * H), "-r", "30", "-i", "-", "-pix_fmt", "yuv420p",
                                       "-crf", "20", os.path.join(OUT, name)], stdin=subprocess.PIPE)

    def frame(self, g, dots=()):
        if self.p:
            self.p.stdin.write(picture(g, dots, 4).tobytes())

    def close(self):
        if self.p:
            self.p.stdin.close()
            self.p.wait()


# ---------------------------------------------------------------- 1. the materials
def materials(movie, frames=1000, at=(70, 170, 260, 330, 400, 999)):
    u = S.Unit(17)
    setup(u)
    rng = np.random.default_rng(1)
    g = grid(u)
    g[:] = 0
    for sl in (np.s_[0], np.s_[-1], np.s_[:, 0], np.s_[:, -1]):
        fill(g, sl, STONE, rng=rng)
    fill(g, np.s_[92:99, 60:159], OIL, rng=rng)                     # a pool of oil
    fill(g, np.s_[91:99, 59], STONE, rng=rng)                       # and its rim
    fill(g, np.s_[40:99, 110:113], WOOD, FUEL)                      # a post in it
    fill(g, np.s_[14:41, 80], STONE, rng=rng)                       # a tank: stone sides,
    fill(g, np.s_[14:41, 145], STONE, rng=rng)
    fill(g, np.s_[38:41, 81:145], WOOD, FUEL)                       #   a wooden floor,
    fill(g, np.s_[18:38, 81:145], WATER, 0)                         #   water
    fill(g, np.s_[70, 8:50], STONE, rng=rng)                        # a shelf, and sand pouring onto it
    fill(g, np.s_[60:70, 8], STONE, rng=rng)
    shots = []
    mv = Movie("cellworld_materials.mp4", movie)
    t0, changed, count = u.clock(), 0, []
    for f in range(frames):
        if f < frames * 6 // 10:
            fill(g, np.s_[2, 26:29], SAND, rng=rng)                 # (the CPU's hand: through the window)
        if f == 30:
            fill(g, np.s_[92:94, 150:153], FIRE, LIFE)              # the spark, in the oil
        u.time("cells", cstep(3, 2, 0))                             # two steps a frame: a cut each
        changed += u.changed()
        if f % 2 == 0:
            mv.frame(g)
        if f in at:
            shots.append(picture(g))
            count.append((f, [int(((g & 7) == m).sum()) for m in range(8)]))
    mv.close()
    u.ok()
    png(os.path.join(OUT, "cellworld_materials.png"), sheet(shots))
    blocks = frames * ((W // 2) * (H // 2) + (W // 2 - 1) * (H // 2 - 1))
    print("1. materials: %d x %d cells, %d frames of two steps" % (W, H, frames))
    print("   a frame: %.0f clocks, %.3f ms; %d of %d blocks changed (%.1f%%)" %
          ((u.clock() - t0) / frames, ms((u.clock() - t0) / frames), changed, blocks, 100 * changed / blocks))
    for f, c in count:
        print("   frame %4d: " % f + ", ".join("%s %d" % (C.NAMES[m], c[m]) for m in (SAND, WATER, OIL, WOOD, FIRE, SMOKE)))
    return count


# ---------------------------------------------------------------- 2. particles and cells
X, Y, VX, VY, X0, Y0, VY0, KIND = range(8)      # a particle: eight FP32
G_, VMAX = 0.04, 0.9                            # gravity a step; a particle moves under a cell a step
PARTS = 0                                       # the particles' first word


def p_particles():
    """P1: the particle; P3: the grid. A pass is one step of every particle (C0 counts them).
    MCTRL rounds toward minus infinity, so a place made from a number is its floor."""
    p = S.Prog()
    p(pset(1, PARTS))
    p.label("one")
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, VX), ein(3, 1, VY),
      mem("FADD", 3, G_), mem("FMIN", 3, VMAX),                     # it falls, under a cell a step
      add3(4, 0, 2), add3(5, 1, 3),                                 # where it would be
      mem("FMAX", 4, 0.0), mem("FMIN", 4, W - 0.5), mem("FMAX", 5, 0.0), mem("FMIN", 5, H - 0.5),
      reg("FMOVE", 6, 5), reg("FRINT", 6, 6), mem("FMUL", 6, float(W // 4)),
      pidx(2, 3, 6),                                                # P2: that line of the grid
      cin(7, 2, 4),                                                 # F7: what is there
      mem("FCMP", 7, float(EMPTY)))
    p.jump(S.EQUAL, "free")
    p(mem("FCMP", 7, FIRE - 0.5))                                   # fire and smoke do not stop it either
    p.jump(S.LESS, "hit")
    p.label("free")
    p(eout(4, 1, X), eout(5, 1, Y), eout(3, 1, VY))                 # it goes there
    p.jump(0, "next")
    p.label("hit")
    p(reg("FMOVE", 6, 1), reg("FRINT", 6, 6), mem("FMUL", 6, float(W // 4)),
      pidx(2, 3, 6), ein(8, 1, KIND),
      cout(8, 2, 0, S.BYTE),                                        # its material, into the cell it came from
      ein(9, 1, X0), ein(10, 1, Y0), ein(11, 1, VY0),
      eout(9, 1, X), eout(10, 1, Y), eout(11, 1, VY))               # and again from its source
    p.label("next")
    p(pset(1, 8, rel=True))
    p.loop(0, "one")
    p(pend())
    return p


def particles(movie, frames=1500):
    u = S.Unit(17)
    setup(u)
    rng = np.random.default_rng(2)
    g = grid(u)
    g[:] = 0
    for sl in (np.s_[0], np.s_[-1], np.s_[:, 0], np.s_[:, -1]):
        fill(g, sl, STONE, rng=rng)
    fill(g, np.s_[80:99, 70], STONE, rng=rng)                       # a wall between the heap and the pile
    for row in range(6):                                            # a pile of logs
        fill(g, np.s_[97 - 4 * row:99 - 4 * row, 95 + 3 * row:140 - 3 * row], WOOD, FUEL)
    fill(g, np.s_[60, 90:146], WOOD, FUEL)                          # a roof over it, on two posts
    fill(g, np.s_[60:99, 88:90], WOOD, FUEL)
    fill(g, np.s_[60:99, 146:148], WOOD, FUEL)
    kinds = [(SAND, 28, (238, 214, 150)), (FIRE, 20, (255, 250, 200)), (WATER, 48, (150, 200, 255))]
    n = sum(k[1] for k in kinds)
    rec = u.words(4 * PARTS, 8 * n).reshape(n, 8)
    colour, i = [], 0
    for m, count, c in kinds:
        for j in range(count):
            if m == SAND:           # thrown from the left, onto the floor before the wall
                x0, y0, vx, vy0 = 6.0, 30.0, rng.uniform(0.25, 0.6), rng.uniform(-0.9, -0.3)
                kind = SAND | int(rng.integers(0, 32)) << 3
            elif m == FIRE:         # embers from the right, onto the roof and the pile
                x0, y0, vx, vy0 = 154.0, 40.0, -rng.uniform(0.1, 0.75), rng.uniform(-0.9, -0.2)
                kind = FIRE | LIFE << 3
            else:                   # rain over the pile, held back until the fire is going
                x0, y0, vx, vy0 = rng.uniform(84, 150), 2.0, 0.0, rng.uniform(0.0, 0.9)
                kind = WATER
            rec[i] = (x0, y0, vx, vy0, x0, y0, vy0, kind)
            colour.append(c)
            i += 1
    prog = u.load(p_particles())
    shots, at = [], {frames * k // 6 for k in (1, 2, 3, 4, 5)} | {frames - 1}
    mv = Movie("cellworld_particles.mp4", movie)
    t0, landed, log = u.clock(), 0, []
    live = kinds[0][1]                                              # the CPU says how many are let go: PCNT
    for f in range(frames):
        if f == frames // 6:
            live += kinds[1][1]                                     # the embers
        if f == frames * 55 // 100:
            live = n                                                # the rain
            for r in rec:                                           # and the embers have burnt out: they leave nothing
                if int(r[KIND]) & 7 == FIRE:
                    r[KIND] = EMPTY
        before = rec[:, Y].copy()
        u.time("cells", cstep(3, 2, 0))
        u.cmd(pcnt(0, live))
        u.time("particles", prun(prog, 2), n=2 * live)              # two steps of every particle
        landed += int((np.abs(rec[:live, Y] - before[:live]) > 2).sum())
        dots = [(r[X], r[Y], c) for r, c in zip(rec[:live], colour) if int(r[KIND])]
        if f % 2 == 0:
            mv.frame(g, dots)
        if f in at:
            shots.append(picture(g, dots))
            log.append((f, [int(((g & 7) == m).sum()) for m in range(8)]))
    mv.close()
    u.ok()
    png(os.path.join(OUT, "cellworld_particles.png"), sheet(shots))
    c, k = u.clocks, u.count
    print("2. particles and cells: %d particles (%s), %d frames of two steps of each" %
          (n, ", ".join("%d %s" % (kk[1], C.NAMES[kk[0]]) for kk in kinds), frames))
    print("   the program: %d entries; a particle's step %.1f clocks; a frame: cells %.3f ms, particles %.3f ms, "
          "together %.3f ms" % (u.at, c["particles"] / k["particles"], ms(c["cells"] / frames),
                                ms(c["particles"] / frames), ms((u.clock() - t0) / frames)))
    print("   landed and started again: %d times" % landed)
    for f, cc in log:
        print("   frame %4d: " % f + ", ".join("%s %d" % (C.NAMES[m], cc[m]) for m in (SAND, WATER, WOOD, FIRE, SMOKE)))
    return log


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--movie", action="store_true")
    ap.add_argument("--only", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.only in (0, 1):
        materials(a.movie)
    if a.only in (0, 2):
        particles(a.movie)

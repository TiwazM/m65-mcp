"""MCP-4, the cell unit as MCP4.md specifies it ("Stage 3"): its definition
on the host, bit for bit, the tools to write a table, and the checks and
measurements the specification quotes.

The unit walks a region of the state memory, a byte a cell, in blocks of
2 x 2. A cell's low 3 bits are its material, its upper 5 bits are the
grain's own and go where the grain goes. A block's four materials and three
more bits are the address into a table of 32,768 entries of 18 bits: the
four new materials, which old cell each new cell's five bits come from, and
an event. A record for each material says what its five bits do: what a
cell that becomes this material gets, whether a step counts them down or
up (without and with the event), and what the material becomes when the
count runs out. The three more bits are each a coin, a rare bit, the
step's cut or the step's flag (CSEL); coins, rare bits and the bits a new
grain gets come from a generator that goes on by one for every block
(xorshift32), so a run is the same every time.

The model's stage 7 (../model/mcp_model.c) is the same thing in C, with the
commands and the registers; `--check` sets the two side by side.

    python3 cellunit.py             the check against the model, by rows and by columns
    python3 cellunit.py --level     how fast a heap of water levels: rules and passes compared
"""
import argparse, itertools, os
from stage0 import np, png, OUT, CLOCK
import stage0 as S

EMPTY, STONE, SAND, WATER, OIL, WOOD, FIRE, SMOKE = range(8)
NAMES = "empty stone sand water oil wood fire smoke".split()
COIN, RARE, CUT, FLAG = range(4)            # CSEL: what an address bit is
M32 = 0xFFFFFFFF
SEED = 0x2545F491                           # the generator after MRESET
ACCESS = 4                                  # the port's accesses for a word of each of a pair's two lines:
                                            #   two reads, two writes; that is two blocks
START = 17                                  # clocks more for a step to start and for its pipeline to run empty (the VHDL's)
PERMS = list(itertools.permutations(range(4)))      # their numbers: the smallest order first
PERM_NO = {p: i for i, p in enumerate(PERMS)}


def xorshift(x):
    x ^= x << 13 & M32
    x ^= x >> 17
    x ^= x << 5 & M32
    return x


class CellUnit:
    """the unit's registers, its table and records, and the state memory it walks"""

    def __init__(self, sbits=17):
        self.mem = np.zeros(1 << sbits, np.uint8)
        self.tab = np.zeros(1 << 15, np.uint32)
        self.rec = np.zeros(8, np.uint32)
        self.words, self.pairs, self.stride = 40, 50, 40    # CSET 0-2: words a line, pairs of lines, a line's words on
        self.sel, self.rate = (COIN, COIN, RARE), (4, 4, 4)  # CSET 3, 4: the address's bits 12-14
        self.gen = SEED
        self.changed = self.clocks = self.blocks = 0
        self.fast = None                    # a numpy generator in the unit's place: for long experiments only

    def where(self, p, cut):
        """the byte addresses of every block's a, b, c, d, in the order of the walk"""
        lines, cells = 2 * self.pairs, 4 * self.words
        li = np.arange(cut, lines - cut - 1, 2)[:, None]
        ce = np.arange(cut, cells - cut - 1, 2)[None, :]
        base = 4 * (p + li * self.stride)
        size = len(self.mem)
        return [((base + 4 * self.stride * dl + ce + dc) % size).ravel() for dl, dc in ((0, 0), (0, 1), (1, 0), (1, 1))]

    def random(self, n):
        """the generator's next n values, one a block"""
        if self.fast is not None:
            return self.fast.integers(0, 1 << 32, n, dtype=np.uint64).astype(np.uint32)
        x, g = np.empty(n, np.uint32), self.gen
        for i in range(n):
            g = xorshift(g)
            x[i] = g
        self.gen = g
        return x

    def born(self, m, v, rnd):
        """the five bits of cells that have just become material m"""
        r = self.rec[m]
        how, k = r >> 5 & 3, (r & 31).astype(np.uint8)
        return np.where(how == 1, k, np.where(how == 2, rnd & k, v))

    def step(self, p, cut, flag=0):
        """one step of the region at the word P (lines must not lie over one another)"""
        a = self.where(p, cut)
        old = np.stack([self.mem[i] for i in a], 1)                 # (blocks, 4)
        n = len(old)
        x = self.random(n)
        k = sum((old[:, j].astype(np.uint32) & 7) << (3 * j) for j in range(4))
        for j in range(3):                  # byte j of the generator belongs to bit 12 + j
            byte = (x >> (8 * j)) & 0xFF
            b = {COIN: byte >> 7, RARE: (byte & ((1 << self.rate[j]) - 1)) == 0,
                 CUT: np.full(n, cut), FLAG: np.full(n, flag)}[self.sel[j]]
            k |= b.astype(np.uint32) << (12 + j)
        e = self.tab[k]
        pn = (e >> 12 & 31).astype(np.intp)
        pn[pn > 23] = 0
        src = np.take_along_axis(old, np.asarray(PERMS, np.intp)[pn], 1)    # the cell each new one's bits come from
        ev = (e >> 17 & 1)[:, None]
        rnd = (x >> 24 & 31).astype(np.uint8)[:, None]
        m = np.stack([(e >> (3 * j) & 7) for j in range(4)], 1).astype(np.uint8)
        v = src >> 3
        became = m != (src & 7)
        r = self.rec[m]
        what = np.where(ev == 1, r >> 10 & 3, r >> 8 & 3)
        less, more = ~became & (what == 1), ~became & (what == 2)
        out_low, out_high = less & (v == 0), more & (v == 31)
        m2 = np.where(out_low, r >> 12 & 7, np.where(out_high, r >> 16 & 7, m)).astype(np.uint8)
        turned = m2 != m
        v = np.where(less & ~out_low, v - 1, np.where(more & ~out_high, v + 1, v)).astype(np.uint8)
        v = np.where(became | turned, self.born(m2, v, rnd), v).astype(np.uint8)
        new = (m2 | v << 3).astype(np.uint8)
        for j in range(4):
            self.mem[a[j]] = new[:, j]
        self.changed += int((new != old).any(1).sum())
        self.blocks += n
        self.clocks += ACCESS * self.words * (self.pairs - cut) + START

    def grid(self, p):
        """the region as lines x cells"""
        lines, cells = 2 * self.pairs, 4 * self.words
        i = 4 * (p + np.arange(lines)[:, None] * self.stride) + np.arange(cells)[None, :]
        return self.mem[i % len(self.mem)]

    def put(self, p, g):
        lines, cells = g.shape
        i = 4 * (p + np.arange(lines)[:, None] * self.stride) + np.arange(cells)[None, :]
        self.mem[i % len(self.mem)] = g


# ---------------------------------------------------------------- writing a table
class Block:
    """a block while a rule works on it: m its four materials (a b over c d); swap() moves two
    cells, their five bits with them; become() makes a cell another material where it is"""

    def __init__(self, m):
        self.m, self.src, self.event = list(m), [0, 1, 2, 3], 0

    def swap(self, i, j):
        self.m[i], self.m[j] = self.m[j], self.m[i]
        self.src[i], self.src[j] = self.src[j], self.src[i]

    def become(self, i, m):
        self.m[i] = m

    def entry(self):
        return self.m[0] | self.m[1] << 3 | self.m[2] << 6 | self.m[3] << 9 | PERM_NO[tuple(self.src)] << 12 | self.event << 17


def table(rule, by_columns=False):
    """the 32,768 entries of rule(block, x0, x1, x2), which changes the Block it is given.
    by_columns: for a region whose lines are the picture's columns (a over b, c d beside them)"""
    t = np.zeros(1 << 15, np.uint32)
    turn = (0, 2, 1, 3)
    for k in range(1 << 15):
        m = [k >> (3 * j) & 7 for j in range(4)]
        if by_columns:
            m = [m[i] for i in turn]
        b = Block(m)
        rule(b, k >> 12 & 1, k >> 13 & 1, k >> 14 & 1)
        if by_columns:
            b.m = [b.m[i] for i in turn]
            b.src = [turn[b.src[i]] for i in turn]
        t[k] = b.entry()
    return t


# ---------------------------------------------------------------- stage 0's rule, as a table of this kind
MOVES = (True, False, True, True, True, False, True, True)
HEAVY = (0, 9, 3, 2, 1, 9, -1, -2)        # what sinks under what
FLOWS = (False, False, False, True, True, False, True, True)   # spreads sideways


def rule0(b, r0, r1, rare, flow="coin"):
    """stage 0's materials (cells.py's rule), the grains' bits going with them. flow: what flows goes
    sideways on a coin (stage 0), "always", or not at all ("never")"""
    q, first = b.m, tuple(b.m)
    if FIRE in q:
        for i in range(4):
            if q[i] == OIL and r0:
                b.become(i, FIRE)
            elif q[i] == WOOD and rare:
                b.become(i, FIRE)
        if WATER in q:
            for i in range(4):
                if q[i] == FIRE:
                    b.become(i, SMOKE)
        elif r0 and r1:
            for i in range(4):
                if q[i] == FIRE and first[i] == FIRE:
                    b.become(i, SMOKE)
                    break
    if rare:
        for i in range(4):
            if q[i] == SMOKE:
                b.become(i, EMPTY)
    for t, u in ((0, 2), (1, 3)):           # down: the heavier of a column sinks
        if MOVES[q[t]] and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]] and (HEAVY[q[u]] >= 0 or r0):
            b.swap(t, u)
    for t, u, side, under in ((0, 3, 1, 2), (1, 2, 0, 3)):      # aslant
        if (MOVES[q[t]] and HEAVY[q[t]] > 0 and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]]
                and MOVES[q[side]] and HEAVY[q[t]] > HEAVY[q[side]] and HEAVY[q[under]] >= HEAVY[q[t]]
                and (q[t] != SAND or r1)):
            b.swap(t, u)
            break
    if flow == "always" or (flow == "coin" and r1):             # sideways
        for t, u in ((2, 3), (0, 1)):
            if q[t] != q[u] and MOVES[q[t]] and MOVES[q[u]] and (FLOWS[q[t]] or FLOWS[q[u]]) \
                    and SAND not in (q[t], q[u]):
                b.swap(t, u)
                break


def rule_passes(b, r0, r1, flag):
    """stage 0's rule (without its rare bit) in a step with the flag clear; with the flag set only
    what flows moves, sideways, always, and in the upper row only over something: a pass that levels"""
    if not flag:
        return rule0(b, r0, r1, 0)
    q = b.m
    if FIRE in q or SMOKE in q:
        return
    for t, u in ((2, 3), (0, 1)):
        if q[t] != q[u] and MOVES[q[t]] and MOVES[q[u]] and (FLOWS[q[t]] or FLOWS[q[u]]) \
                and SAND not in (q[t], q[u]) and (t == 2 or (q[2] != EMPTY and q[3] != EMPTY)):
            b.swap(t, u)


# ---------------------------------------------------------------- the check against the model
def scene(w, h, seed=7):
    """a grid with something of everything, the grains' bits random"""
    rng = np.random.default_rng(seed)
    g = np.zeros((h, w), np.uint8)
    g[0], g[-1], g[:, 0], g[:, -1] = STONE, STONE, STONE, STONE
    g[h * 6 // 10, w // 8:w * 4 // 10] = STONE
    g[h * 45 // 100:h * 47 // 100, w // 2:w * 8 // 10] = WOOD
    g[h * 47 // 100:h - 1, w * 62 // 100:w * 64 // 100] = WOOD
    g[h - 14:h - 1, w * 66 // 100:w - 1] = OIL
    g[4:30, w // 5:w // 5 + 12] = SAND
    g[4:34, w * 45 // 100:w * 45 // 100 + 10] = WATER
    g[h - 17:h - 14, w * 9 // 10:w * 9 // 10 + 3] = FIRE
    g[10:14, w * 3 // 4:w * 3 // 4 + 8] = SMOKE
    return g | (rng.integers(0, 32, g.shape).astype(np.uint8) << 3)


def records_check():
    """records that use everything a record can say"""
    R = S.crecord
    return [R(me=EMPTY), R(me=STONE), R(S.BORN_RANDOM, 31, me=SAND),
            R(S.BORN_SAME, 0, S.KEEP, S.MORE1, high=SMOKE, me=WATER), R(S.BORN_K, 9, me=OIL),
            R(S.BORN_K, 12, S.KEEP, S.LESS1, low=FIRE, me=WOOD),
            R(S.BORN_RANDOM, 15, S.LESS1, S.MORE1, low=SMOKE, high=EMPTY, me=FIRE),
            R(S.BORN_K, 20, S.KEEP, S.LESS1, low=EMPTY, me=SMOKE)]


def rule_check(b, r0, r1, rare):
    """stage 0's rule, with the event where fire or smoke is and a rare bit comes"""
    rule0(b, r0, r1, rare, "always")
    b.event = int((FIRE in b.m or SMOKE in b.m) and (rare or r1))


def run_check(steps=400):
    for by_columns in (False, True):
        u, k = CellUnit(), S.Unit(17)
        tab, recs = table(rule_check, by_columns), records_check()
        u.tab[:], u.rec[:] = tab, recs
        k.table(tab)
        k.records(recs)
        assert (k.ctab == tab).all() and (k.cattr == np.asarray(recs, np.uint32)).all()
        if by_columns:                       # 160 lines of 100 cells, a line every 128 bytes: 16 lines to
            u.words, u.pairs, u.stride = 25, 80, 32     # one of the window's 2 KB
        p = 1024
        g = scene(4 * u.words, 2 * u.pairs) if not by_columns else scene(2 * u.pairs, 4 * u.words).T
        u.put(p, g)
        k.smem[:len(u.mem)] = u.mem
        k.p[1] = p
        k.cmd(S.cset(S.CWORDS, u.words), S.cset(S.CPAIRS, u.pairs), S.cset(S.CSTRIDE, u.stride))
        t0, same = k.clock(), True
        for s in range(0, steps, 5):                    # five steps a CSTEP, the cuts in turn across them
            cut = s & 1
            before = u.changed
            for i in range(5):
                u.step(p, cut ^ (i & 1))
            k.cmd(S.cstep(1, 5, cut))
            same &= bool((k.smem[:len(u.mem)] == u.mem).all()) and k.generator() == u.gen \
                and k.changed() == u.changed - before and k.k.k_mcond() == (4 if u.changed > before else 2)
        clocks = k.clock() - t0
        lines, cells = 2 * u.pairs, 4 * u.words
        left = u.grid(p) & 7
        print("%s: %d lines of %d cells, a line every %d bytes" %
              ("by columns" if by_columns else "by rows", lines, cells, 4 * u.stride))
        print("  %d steps: %s; the generator at $%08X in both" %
              (steps, "the model's memory is the definition's, byte for byte, after every CSTEP" if same
               else "THE MODEL AND THE DEFINITION DIFFER", u.gen))
        print("  %d blocks, %d of them changed (%.1f%%); left: %s" %
              (u.blocks, u.changed, 100 * u.changed / u.blocks,
               ", ".join("%s %d" % (NAMES[m], int((left == m).sum())) for m in range(8))))
        print("  the model's clocks: %d, %.0f a step (the definition's count: %.0f), %.3f ms" %
              (clocks, clocks / steps, u.clocks / steps, clocks / steps / CLOCK * 1e3))
        assert same
    for w, h in ((160, 100), (320, 200), (256, 256)):
        c = (ACCESS * (w // 4) * (h // 2) + START + ACCESS * (w // 4) * (h // 2 - 1) + START) / 2
        print("%3d x %3d: %6.0f clocks a step, %.3f ms; %2d KB; %d steps in a 60th of a second" %
              (w, h, c, c / CLOCK * 1e3, w * h // 1024, CLOCK / 60 / c))


# ---------------------------------------------------------------- how water levels
def level(tab, sel, flags, limit=6000, seed=3):
    """a heap of water in a basin: the frames until the basin's left and right quarters hold water
    to the same height within a cell (a frame: the steps of `flags`, a full step where it is 0)"""
    u = CellUnit()
    u.fast = np.random.default_rng(seed)
    u.tab[:] = tab
    u.sel = sel
    h, w = 2 * u.pairs, 4 * u.words
    g = np.zeros((h, w), np.uint8)
    g[0], g[-1], g[:, 0], g[:, -1] = STONE, STONE, STONE, STONE
    g[h - 61:h - 1, 1:41] = WATER
    u.put(0, g)
    n = full = 0
    for frame in range(1, limit + 1):
        for f in flags:
            cut = full & 1 if not f else n & 1      # the full steps take the cuts in turn among themselves
            u.step(0, cut, f)
            n += 1
            full += not f
        col = ((u.grid(0) & 7) == WATER).sum(0)[1:-1]
        if abs(col[:40].mean() - col[-40:].mean()) <= 1.0:
            return frame, n, u.clocks / frame
    return None, n, u.clocks / limit


def run_level():
    print("a heap of water, 40 x 60 cells at the left of a basin of 160 x 100 (level: 15 cells): until the basin's")
    print("left and right quarters hold it to the same height within a cell")
    c = table(rule0)
    a = table(lambda b, r0, r1, rare: rule0(b, r0, r1, rare, "always" if SAND not in b.m else "coin"))
    ps = table(rule_passes)
    rows = [("stage 0's rule: sideways half the time", c, (COIN, COIN, RARE), (0,)),
            ("the same, 4 steps a frame", c, (COIN, COIN, RARE), (0,) * 4),
            ("sideways always", a, (COIN, COIN, RARE), (0,)),
            ("sideways always, 4 steps a frame", a, (COIN, COIN, RARE), (0,) * 4),
            ("a step and 3 passes that only level (the flag)", ps, (COIN, COIN, FLAG), (0, 1, 1, 1)),
            ("a step and 7 passes that only level", ps, (COIN, COIN, FLAG), (0,) + (1,) * 7),
            ("a step and 15 passes that only level", ps, (COIN, COIN, FLAG), (0,) + (1,) * 15)]
    for name, tab, sel, flags in rows:
        fr, n, clocks = level(tab, sel, flags)
        print("  %-48s %s frames (%d steps), sand falls %d a frame, %.2f ms a frame" %
              (name, fr if fr else "not in 6000", n, flags.count(0), clocks / CLOCK * 1e3))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", action="store_true")
    ap.add_argument("--steps", type=int, default=400)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    run_level() if a.level else run_check(a.steps)

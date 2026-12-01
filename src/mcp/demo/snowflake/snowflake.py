"""snowflake: an ice crystal grown by the M65-MCP, and its data.

    python3 -I snowflake.py [outdir] [--check STEPS] [--preview STEPS BETA GAMMA]

Reiter's model of a snow crystal (C. Reiter, "A local cellular model for
snow crystal growth", 2005) on a hexagonal grid of 128 x 128 cells, each a
number, FP32: the water there. A cell is ice at 1 or more. A cell that is
ice or touches ice is receptive: it keeps its water and gains gamma a
step. The water of all the other cells diffuses (alpha). The cells around
the hexagon stay at beta, the vapour the crystal grows in. One cell of ice
in the middle, and the six arms grow by themselves.

Two grids of 128 x 128 FP32 are the 512 KB core's extended memory, all of
it: S at $60000 (the water) and E at $70000 (a step's first half). A step
is two sweeps of the grid through the MCP, and a third for the picture:

    P1  a cell and its six neighbours from S: receptive or not. Out: E, the
        cell's water if it is not, and minus (its water plus gamma) if it is
    P3  a cell and its six neighbours from E: the water that diffuses is
        max(E, 0). Out: the cell's new water, into S (inside the hexagon)
    P4  S as colours: a byte a cell

Each program takes a cell a record: the three numbers that are new to it
as it moves along the row (the cell above right, the cell to the right,
the cell below), the others kept in registers from the passes before. The
programs are unrolled eight cells (P4: eight records of three cells) to a
pass, so that an entry of the result buffer is eight FP32 in a row and the
buffer is the grid's memory as it stands: results go back with plain DMA
copies. All the moving is DMA lists made here: the records gathered a byte
lane at a time (a source step of 4, a destination step of 12; the next
batch's while the MCP works on this one), the vertex array filled, the
results taken out, the picture drawn.

Writes into outdir (default: out/ beside this file):
    snowflake.inc       constants for ACME
    snowflake_prog.bin  the three programs, in the stream's format
    snowflake_dma.bin   the DMA lists of a step (bank 0, at LISTS_AT)
    snowflake_tab.bin   beta's and gamma's values and the palette
    snowflake.lst       the DMA lists that draw the picture, for PAL and
                        for NTSC: a file for BLOAD to $50000

--check: the programs and the lists run here (an interpreter of the MCP's
commands and one of the DMA's jobs) for STEPS steps, against the model
written out directly. --preview: the crystal after STEPS steps as a PNG.
"""
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))

N = 128                         # the grid: N x N cells, cell (row j, column i) at 4 (j N + i)
RB = 62                         # the hexagon that grows: |q|, |r|, |q + r| <= RB from the middle
ALPHA = 1.0
BETAS = [(35 + n) / 100 for n in range(36)]             # 0.35 to 0.70
GAMMAS = [0.0001, 0.0003, 0.0005, 0.001, 0.002, 0.003, 0.005, 0.008]
RSTOP = {"PAL": 53, "NTSC": 60}                         # an arm this long: done (what the screen shows)
PITCH = {"PAL": 1.75, "NTSC": 1.5}                      # screen lines a row of cells

S_AT, E_AT = 0x60000, 0x70000   # the two grids
FB_AT = 0x40000                 # the frame buffer: characters by rows (not show.inc's columns)
DRAW_AT = 0x50000               # the lists that draw: PAL's, then NTSC's
CG_AT = 0x10000                 # a byte a cell: its colour
ST_AT = 0x18000                 # the records of a batch, gathered
LISTS_AT = 0x3000               # snowflake_dma.bin in the program
MCP = 0xFFDF000
BATCH = 1024                    # cells a batch: 8 rows; 1,024 records of 12 bytes, 128 entries
P4_CELLS = 4080                 # P4: 1,360 records of three cells, 170 passes of eight
COL_K, COL_0, COL_MAX = 112 / 256, 16 / 256, 254 / 256  # a colour: 16 + 112 S, at most 254 (ice: 128 on)


# ---------------------------------------------------------------- the programs
FMOVE, FADD, FSUB, FMUL, FCMP, FMIN, FMAX, FNEG, PEND, VNEXT, VEND = 0, 1, 2, 4, 7, 8, 9, 0x0C, 0x19, 0x1A, 0x1E
W_FADD3, W_VADD, W_VSCALE, W_VIN, W_VOUT, W_VOUTC, W_PSKIP = 0x00, 0x11, 0x14, 0x25, 0x26, 0x27, 0x28
LT, EQ, GT, UN = 1, 2, 4, 8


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


def programs():
    p, at = Prog(), {}
    # P1: V0 = the record (the row above at p, this row at p, the row below
    # at p - 1); F4 the row above at p - 1, F5, F6 this row at p - 1, p - 2,
    # F7 the row below at p - 2. The cell worked on is p - 1.
    at["P1"] = p.n
    for cell in range(8):
        p.w(W_VIN, 0, 0, 0)
        p.r(FMOVE, 8, 6)                # the most water of the cell and its six neighbours
        for s in (5, 1, 4, 0, 7, 2):
            p.r(FMAX, 8, s)
        p.r(FMOVE, 9, 5)                # E = the cell's water,
        p.m(FCMP, 8, 1.0)
        j = p.skip(LT)                  #   or, with ice at hand: -(water + gamma)
        p.m(FADD, 9, GAMMAS[3], "gamma")
        p.r(FNEG, 9, 9)
        p.land(j)
        p.w(W_VOUT, 0, 9, 2 * cell)     # FP32, the entry's bytes 4 cell on
        p.r(FMOVE, 6, 5)
        p.r(FMOVE, 5, 1)
        p.r(FMOVE, 4, 0)
        p.r(FMOVE, 7, 2)
        p.r(VNEXT, 0)
    p.r(VEND, 0)
    p.r(PEND, 0)
    # P3: V0 = the record, of E; F4-F7 as P1's but of max(E, 0), the water
    # that diffuses; F8 the cell's own E.
    at["P3"] = p.n
    for cell in range(8):
        p.w(W_VIN, 0, 0, 0)
        p.r(FNEG, 10, 8)                # what stays: water + gamma (receptive),
        p.m(FCMP, 8, 0.0)
        j = p.skip(LT | EQ)
        p.r(FMOVE, 10, 8)               #   or (1 - alpha/2) of the water
        p.m(FMUL, 10, 1 - ALPHA / 2)
        p.land(j)
        p.r(FMOVE, 8, 1)
        for d in (0, 1, 2):
            p.m(FMAX, d, 0.0)
        p.w(W_FADD3, 9, 0, 1)           # the six neighbours' diffusing water
        for s in (2, 6, 4, 7):
            p.r(FADD, 9, s)
        p.m(FMUL, 9, ALPHA / 12)
        p.r(FADD, 9, 10)
        p.w(W_VOUT, 0, 9, 2 * cell)
        p.r(FMOVE, 6, 5)
        p.r(FMOVE, 5, 1)
        p.r(FMOVE, 4, 0)
        p.r(FMOVE, 7, 2)
        p.r(VNEXT, 0)
    p.r(VEND, 0)
    p.r(PEND, 0)
    # P4: a record is three cells of S; their colours as bytes (and a
    # fourth byte that is nothing). F15 the scale, V1 the offset.
    at["P4"] = p.n
    for rec in range(8):
        p.w(W_VIN, 0, 0, 0)
        p.w(W_VSCALE, 0, 0, 15)
        p.w(W_VADD, 0, 0, 1)
        for d in (0, 1, 2):
            p.m(FMIN, d, COL_MAX)
        p.w(W_VOUTC, 0, 0, 2 * rec)
        p.r(VNEXT, 0)
    p.r(VEND, 0)
    p.r(PEND, 0)
    assert p.n <= 512
    return p, at


# ---------------------------------------------------------------- DMA lists
class Lst:
    """a chained list of enhanced (F018B) jobs; an option is written only when it changes"""

    def __init__(self):
        self.b, self.opt, self.last = bytearray(), {}, None

    def job(self, op, n, src, dst, sstep=1, dstep=1, hold=False):
        assert 0 < n < 65536 and (src & 0xFFFF) + (n - 1) * sstep < 0x10000 or op == 3
        assert hold or (dst & 0xFFFF) + (n - 1) * dstep < 0x10000, "a job stays in its bank"
        self.b.append(0x0B)
        for o, v in ((0x80, src >> 20 if op != 3 else 0), (0x81, dst >> 20), (0x82, 0), (0x83, sstep), (0x84, 0), (0x85, dstep)):
            if self.opt.get(o) != v:
                self.b += bytes([o, v])
                self.opt[o] = v
        self.b.append(0)
        self.last = len(self.b)
        self.b += struct.pack("<BHHBHBBH", op | 4, n, src & 0xFFFF, (src >> 16) & 15 if op != 3 else 0,
                              dst & 0xFFFF, (dst >> 16) & 15, 8 if hold else 0, 0)

    def copy(self, n, src, dst, **kw):
        self.job(0, n, src, dst, **kw)

    def end(self):
        self.b[self.last] &= ~4         # the last job: not chained
        return bytes(self.b)


def hex_span(j):
    """the columns of row j inside the hexagon: first, last (or None)"""
    r = j - N // 2
    lo, hi = max(-RB, -RB - r), min(RB, RB - r)
    return (lo + N // 2, hi + N // 2) if abs(r) <= RB and lo <= hi else None


def runs(first, count, index):
    """passes first... as runs whose source cell goes up by one: (pass, cells, source cell)"""
    out, p = [], first
    while p < first + count:
        n = 1
        while p + n < first + count and index(p + n) == index(p) + n:
            n += 1
        out.append((p, n, index(p)))
        p += n
    return out


def step_lists(zero_at, banks_at):
    """the lists of a step, each chained: per batch P1's and P3's gathering
    and results, the upload, per batch of P4 its upload and results. zero_at: two zero
    bytes in bank 0; banks_at: the bytes 0, 1, 2, ... there (VBANK's)"""
    cells = N * N
    above = lambda p: p - N if p >= N else p                # (the first row has none above: itself)
    below = lambda p: p + N - 1 if p + N - 1 < cells else p - 1
    fields = (above, lambda p: p, below)
    out = {}

    def gather(grid, k):                                    # a batch's records: nothing of the MCP's is
        l = Lst()                                           #   touched, so this runs while it works
        for f, index in enumerate(fields):
            for p, n, cell in runs(k * BATCH, BATCH, index):
                for lane in range(4):
                    l.copy(n, grid + 4 * cell + lane, ST_AT + 12 * (p - k * BATCH) + 4 * f + lane, sstep=4, dstep=12)
        return l.end()

    l = Lst()                                               # the records into the vertex array
    l.copy(2, zero_at, MCP + 4)                             # VINPTR = 0
    l.copy(12 * BATCH, ST_AT, MCP, hold=True)
    l.copy(2, zero_at, MCP + 6)                             # VINIDX = 0
    l.copy(2, zero_at, MCP + 0x0C)                          # VTXIDX = 0
    out["UP"] = l.end()
    for k in range(cells // BATCH):
        out[f"P1G{k}"] = gather(S_AT, k)
        out[f"P3G{k}"] = gather(E_AT, k)
        l = Lst()                                           # P1's results: E for the cells from one before the batch
        for b in range(2):
            l.copy(1, banks_at + b, MCP + 0x0E)
            first = k * BATCH + 512 * b - 1
            skip = 1 if first < 0 else 0
            l.copy(4 * (512 - skip), MCP + 0x800 + 4 * skip, E_AT + 4 * (first + skip))
        out[f"P1R{k}"] = l.end()
        l = Lst()                                           # P3's: S, a row's cells inside the hexagon only
        for b in range(2):
            l.copy(1, banks_at + b, MCP + 0x0E)
            for j in range(8 * k + 4 * b, 8 * k + 4 * b + 4):
                span = hex_span(j)
                if span:
                    lo, hi = span
                    l.copy(4 * (hi - lo + 1), MCP + 0x800 + 4 * ((j - 8 * k - 4 * b) * N + lo + 1), S_AT + 4 * (j * N + lo))
        out[f"P3R{k}"] = l.end()
    for m in range(4):
        l = Lst()
        l.copy(2, zero_at, MCP + 4)
        l.copy(12 * (P4_CELLS // 3), S_AT + 4 * P4_CELLS * m, MCP, hold=True)
        l.copy(2, zero_at, MCP + 6)
        l.copy(2, zero_at, MCP + 0x0C)
        out[f"P4S{m}"] = l.end()
        l = Lst()
        for b in range(3):
            l.copy(1, banks_at + b, MCP + 0x0E)
            recs = min(512, P4_CELLS // 3 - 512 * b)
            for c in range(3):
                l.copy(recs, MCP + 0x800 + c, CG_AT + P4_CELLS * m + 3 * 512 * b + c, sstep=4, dstep=3)
        if m == 3:                                          # (the last 64 cells, never ice: as the first 64)
            l.copy(N * N - 4 * P4_CELLS, CG_AT, CG_AT + 4 * P4_CELLS)
        out[f"P4R{m}"] = l.end()
    return out


def line_row(y, mode):
    """the row of cells on screen line y (the middle row on line 104)"""
    j = N // 2 + math.floor((y - 104) / PITCH[mode] + 0.5)
    return j if 8 <= y < 200 and 0 <= j < N else None


def draw_list(mode):
    """the picture: per screen line a row of cells, each two pixels wide,
    the row shifted a pixel a row (the hexagonal grid). A screen line is
    eight jobs, one for the pixels at each place in a character: every
    fourth cell (a source step of 4) to every character (a step of 64)."""
    l = Lst()
    for y in range(8, 200):
        j = line_row(y, mode)
        if j is None:
            continue
        span = hex_span(j)              # (only the hexagon: outside it nothing ever happens)
        if not span:
            continue
        for lane in range(8):
            xs = [x for x in range(lane, 320, 8) if span[0] <= (x - j + 32) // 2 <= span[1]]
            if xs:
                l.copy(len(xs), CG_AT + j * N + (xs[0] - j + 32) // 2,
                       FB_AT + ((y >> 3) * 40 + (xs[0] >> 3)) * 64 + (y & 7) * 8 + lane, sstep=4, dstep=64)
    return l.end()


# ---------------------------------------------------------------- the host's MCP and DMA
class Machine:
    """enough of the MEGA65 to run a step's lists and programs"""

    def __init__(self, p):
        self.ram = bytearray(0x80000)
        self.f = [0.0] * 16
        self.vin, self.vout = bytearray(16384), bytearray(32768)
        self.vinptr = self.vinidx = self.vtxidx = self.vbank = 0
        self.cmds = p.c

    def rd(self, a):
        if a < 0x80000:
            return self.ram[a]
        assert MCP + 0x800 <= a < MCP + 0x1000, hex(a)
        return self.vout[self.vbank * 2048 + a - MCP - 0x800]

    def wr(self, a, v):
        if a < 0x80000:
            self.ram[a] = v
        elif a < MCP + 4:
            self.vin[self.vinptr] = v
            self.vinptr = (self.vinptr + 1) & 16383
        elif a == MCP + 4:
            self.vinptr = self.vinptr & 0x3F00 | v
        elif a == MCP + 5:
            self.vinptr = self.vinptr & 0xFF | (v & 0x3F) << 8
        elif a == MCP + 6:
            self.vinidx = self.vinidx & 0x3F00 | v & 0xFC
        elif a == MCP + 7:
            self.vinidx = self.vinidx & 0xFF | (v & 0x3F) << 8
        elif a == MCP + 0x0C:
            self.vtxidx = self.vtxidx & 0x300 | v
        elif a == MCP + 0x0D:
            self.vtxidx = self.vtxidx & 0xFF | (v & 3) << 8
        elif a == MCP + 0x0E:
            self.vbank = v & 15
        else:
            raise ValueError(hex(a))

    def dma(self, b, at=0):
        opt = {0x80: 0, 0x81: 0, 0x82: 0, 0x83: 1, 0x84: 0, 0x85: 1}
        while True:
            assert b[at] == 0x0B
            at += 1
            while b[at]:
                opt[b[at]] = b[at + 1]
                at += 2
            cmd, n, src, sb, dst, db, sub, _ = struct.unpack_from("<BHHBHBBH", b, at + 1)
            at += 13
            s, d = opt[0x80] << 20 | sb << 16 | src, opt[0x81] << 20 | db << 16 | dst
            for k in range(n):
                self.wr(d if sub & 8 else d + k * opt[0x85], self.rd(s + k * opt[0x83]) if cmd & 3 == 0 else src & 255)
            if not cmd & 4:
                return

    def prun(self, first, passes):
        f, c = self.f, self.cmds
        mcond = 0
        for _ in range(passes):
            pc = first
            while True:
                form, op, d, s, t = c[pc]
                pc += 1
                if form == "m":
                    a, b = f[d], t
                elif form == "r":
                    a, b = f[d], f[s]
                if form != "w":
                    if op == FMOVE:
                        f[d] = b
                    elif op == FMAX:
                        f[d] = max(a, b)
                    elif op == FMIN:
                        f[d] = min(a, b)
                    elif op == FADD:
                        f[d] = a + b
                    elif op == FMUL:
                        f[d] = a * b
                    elif op == FNEG:
                        f[d] = -b
                    elif op == FCMP:
                        mcond = LT if a < b else GT if a > b else EQ
                    elif op == VNEXT:
                        self.vinidx = (self.vinidx + 12) & 16383
                    elif op == VEND:
                        self.vtxidx = (self.vtxidx + 1) & 1023
                    elif op == PEND:
                        break
                    else:
                        raise ValueError(op)
                elif op == W_PSKIP:
                    if mcond & (d << 4 | s):
                        pc += t
                elif op == W_VIN:
                    f[4 * d:4 * d + 3] = struct.unpack_from("<3f", self.vin, self.vinidx)
                    f[4 * d + 3] = 1.0
                elif op == W_FADD3:
                    f[d] = f[s] + f[t]
                elif op == W_VSCALE:
                    f[4 * d:4 * d + 4] = [x * f[t] for x in f[4 * s:4 * s + 4]]
                elif op == W_VADD:
                    f[4 * d:4 * d + 4] = [x + y for x, y in zip(f[4 * s:4 * s + 4], f[4 * t:4 * t + 4])]
                elif op == W_VOUT:
                    struct.pack_into("<f", self.vout, self.vtxidx * 32 + 2 * t, f[s])
                elif op == W_VOUTC:
                    self.vout[self.vtxidx * 32 + 2 * t:self.vtxidx * 32 + 2 * t + 4] = bytes(
                        max(0, min(255, round(x * 256))) for x in f[4 * s:4 * s + 4])
                else:
                    raise ValueError(op)

    def grid(self, at):
        return list(struct.unpack_from(f"<{N * N}f", self.ram, at))


def start(m, beta):
    for at in (S_AT, E_AT):
        struct.pack_into(f"<{N * N}f", m.ram, at, *([beta] * (N * N)))
    struct.pack_into("<f", m.ram, S_AT + 4 * (N // 2 * N + N // 2), 1.0)


def step(m, at, lists, picture=True):
    """a step, as snowflake.asm does it"""
    for prog in ("P1", "P3"):
        m.dma(lists[f"{prog}G0"])
        for k in range(N * N // BATCH):
            m.dma(lists["UP"])
            m.prun(at[prog], BATCH // 8)                    # (and meanwhile:)
            if k + 1 < N * N // BATCH:
                m.dma(lists[f"{prog}G{k + 1}"])
            m.dma(lists[f"{prog}R{k}"])
    if picture:
        for b in range(4):
            m.dma(lists[f"P4S{b}"])
            m.f[4:8] = [COL_0, COL_0, COL_0, 0.0]
            m.f[15] = COL_K
            m.prun(at["P4"], P4_CELLS // 24)
            m.dma(lists[f"P4R{b}"])


def model_step(s, beta, gamma):
    """the same step written out directly: s a list of N x N"""
    f32 = lambda x: struct.unpack("<f", struct.pack("<f", x))[0]
    nb = lambda j, i: ((j, i - 1), (j, i + 1), (j - 1, i), (j - 1, i + 1), (j + 1, i - 1), (j + 1, i))
    get = lambda a, j, i: a[j * N + i] if 0 <= j < N and 0 <= i < N else beta
    rec = [s[j * N + i] >= 1 or any(get(s, y, x) >= 1 for y, x in nb(j, i)) for j in range(N) for i in range(N)]
    u = [0.0 if rec[n] else s[n] for n in range(N * N)]
    out = s[:]
    for j in range(N):
        span = hex_span(j)
        if span:
            for i in range(span[0], span[1] + 1):
                n = j * N + i
                total = sum(get(u, y, x) for y, x in nb(j, i))
                out[n] = f32((s[n] + gamma if rec[n] else (1 - ALPHA / 2) * s[n]) + ALPHA / 12 * total)
    return out


# ---------------------------------------------------------------- the palette, the picture
def palette():
    pal = [[0, 0, 0] for _ in range(256)]
    pal[1] = [255, 255, 255]
    for k in range(16, 128):            # vapour: the less of it, the darker
        t = (k - 16) / 111
        pal[k] = [8 + 46 * t ** 1.5, 12 + 70 * t ** 1.4, 40 + 150 * t]
    for k in range(128, 256):           # ice: bands of sixteen, the growth's rings
        t = ((k - 128) % 16) / 15
        glow = 0.5 - 0.5 * math.cos(2 * math.pi * t)
        pal[k] = [150 + 105 * glow, 205 + 50 * glow, 255]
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


def screen(m, mode):
    """the frame buffer (characters by rows) as rows of pixels"""
    return [[m.ram[FB_AT + ((y >> 3) * 40 + (x >> 3)) * 64 + (y & 7) * 8 + (x & 7)] for x in range(320)] for y in range(200)]


# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    check = preview = None
    if "--check" in args:
        k = args.index("--check")
        check, args = int(args[k + 1]), args[:k]
    if "--preview" in args:
        k = args.index("--preview")
        preview, args = (int(args[k + 1]), float(args[k + 2]), float(args[k + 3])), args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)

    p, at = programs()
    # the step's lists, at LISTS_AT in the program: 2 zero bytes, VBANK's
    # 4 bytes, a table of the lists' addresses, the lists
    names = ([f"P1G{k}" for k in range(16)] + [f"P1R{k}" for k in range(16)] + [f"P3G{k}" for k in range(16)]
             + [f"P3R{k}" for k in range(16)] + [f"P4S{k}" for k in range(4)] + [f"P4R{k}" for k in range(4)] + ["UP"])
    lists = step_lists(LISTS_AT, LISTS_AT + 2)
    blob = bytearray(bytes(2) + bytes(range(4)) + bytes(2 * len(names)))
    for n, name in enumerate(names):
        struct.pack_into("<H", blob, 6 + 2 * n, LISTS_AT + len(blob))
        blob += lists[name]
    assert LISTS_AT + len(blob) <= 0xC000
    draw = {mode: draw_list(mode) for mode in ("PAL", "NTSC")}
    assert len(draw["PAL"]) + len(draw["NTSC"]) <= 0x10000

    if check or preview:
        m = Machine(p)
        m.ram[LISTS_AT:LISTS_AT + len(blob)] = blob
        steps, beta, gamma = (check, BETAS[10], GAMMAS[3]) if check else preview
        for e in p.sites["gamma"]:
            p.c[e][4] = gamma
        start(m, beta)
        ref = m.grid(S_AT)
        for n in range(steps):
            step(m, at, lists, picture=(n == steps - 1))
            if check:
                ref = model_step(ref, beta, gamma)
                got = m.grid(S_AT)
                worst = max(abs(a - b) for a, b in zip(got, ref))
                ice = sum(1 for v in got if v >= 1)
                print(f"step {n + 1}: {ice} cells of ice; the programs and lists against the model: "
                      f"at most {worst:.2e} apart")
                if worst > 1e-4:
                    sys.exit("snowflake: the MCP's step is not the model's")
        if preview:
            m.dma(draw["NTSC"])
            pal = palette()
            rgb = bytearray()
            for row in screen(m, "NTSC"):
                rgb += b"".join(bytes(pal[c]) * 2 for c in row) * 2
            png(os.path.join(out, "preview.png"), 640, 400, rgb)

    f32 = lambda v: f"${struct.unpack('<I', struct.pack('<f', v))[0]:08X}"
    middle = CG_AT + N // 2 * N + N // 2
    inc = ["; snowflake.inc - written by snowflake.py", f"P1 = {at['P1']}", f"P3 = {at['P3']}", f"P4 = {at['P4']}",
           f"PROGLEN = {len(p.stream())}", f"LISTS_AT = ${LISTS_AT:04X}", f"NLISTS = {len(names)}",
           f"NBETA = {len(BETAS)}", f"NGAMMA = {len(GAMMAS)}", f"BETA0 = {round(BETAS[0] * 100)}",
           f"C_COL_K = {f32(COL_K)}", f"C_COL_0 = {f32(COL_0)}", f"C_ONE = {f32(1.0)}",
           f"TIP_PAL = ${middle + RSTOP['PAL']:05X}", f"TIP_NTSC = ${middle + RSTOP['NTSC']:05X}",
           f"DRAW_PAL = ${DRAW_AT & 0xFFFF:04X}", f"DRAW_NTSC = ${(DRAW_AT + len(draw['PAL'])) & 0xFFFF:04X}",
           f"MIDDLE = ${S_AT + 4 * (N // 2 * N + N // 2):05X}",
           "!macro gamma_sites { !word " + ", ".join(str(e) for e in p.sites["gamma"]) + " }"]
    with open(os.path.join(out, "snowflake.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    tab = b"".join(struct.pack("<f", b) for b in BETAS) + b"".join(struct.pack("<f", g) for g in GAMMAS)
    tab += b"".join(f"{g:.4f}".encode() for g in GAMMAS) + pal_bytes(palette())
    for name, data in (("snowflake_prog.bin", p.stream()), ("snowflake_dma.bin", blob), ("snowflake_tab.bin", tab),
                       ("snowflake.lst", b"\0\0" + draw["PAL"] + draw["NTSC"])):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    print(f"snowflake: the programs are {p.n} entries; a step's lists {len(blob)} bytes, "
          f"the picture's {len(draw['PAL'])} (PAL) and {len(draw['NTSC'])} (NTSC)")


if __name__ == "__main__":
    main()

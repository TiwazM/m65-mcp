"""smoke: MCP-4's second program on the MEGA65, and its data.

    python3 -I smoke.py [outdir] [--preview STEP ...] [--count STEPS] [--check STEPS]

Smoke on a grid of numbers: Stam's "stable fluids" on N x N cells of four
FP32 (N = 64; $SMOKE_N = 32 for the small grid), in the M65-MCP's state
memory. The fluid is src/mcp/mcp4/smoke.py's (MCP4.md, stage 0, workload 3):
its looped passes g_adv, g_div, g_jac and g_grad as they are. What is new
here is what the host did there and the 45GS02 does in smoke.asm, and two
small programs that take the host's writes into the state over:

    src     the source: a block of cells gets a velocity and smoke. Queued
              like any command, so the unit need not be idle for it
    tall    the picture: the smoke at twice the size, blended, written by
              columns into the inner cells of the buffer that is dead at
              that moment. By columns, because the screen's frame buffer is
              columns of cards (a DMA job a pixel column enlarges it); into
              the inner cells, so that the still ring of cells is never
              written and never has to be cleared

Host here is the demo on the host: the MCP is the model with the hardware's
clocks, and the 45GS02's part (the input, the commands in their order, the
picture's way to the frame buffer) is done as smoke.asm does it, so a run
has the same state and the same frame buffer to the byte: run.py compares.

Writes into outdir (default: out/ beside this file):
    smoke.inc         constants for ACME
    smoke_dma.inc     the DMA jobs that bring the picture to the screen
    smoke_prog.bin    the six programs, in the stream's format
    smoke_pal.bin     the palette
    smoke_script.bin  what the demo plays left alone: (steps, input) pairs
    smoke_sway.bin    the source's own sway: an FP32 a step
    smoke.bg          the screen around the picture (64,000 bytes in
                      show.inc's order; two bytes before, for BLOAD)
    preview_<S>.png   with --preview: the screen after step S on the host
--count STEPS prints the model's clocks for a step's parts over a run;
--check STEPS sets every step beside the same step in numpy (float32).
Needs src/mcp/sim/fetch.sh run once (SoftFloat), a C compiler and numpy.
"""
import importlib.util
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MCP4 = os.path.abspath(os.path.join(HERE, "..", "..", "mcp4"))
sys.path.insert(0, MCP4)
import stage0 as S                                          # the commands, Prog, Unit (the model with clocks)
from stage0 import np, f32, mem, vout, voutc, ein, pset, pcnt, prun, pend, setctrl

_spec = importlib.util.spec_from_file_location("mcp4_smoke", os.path.join(MCP4, "smoke.py"))
F = importlib.util.module_from_spec(_spec)                  # the fluid (this file has the same name)
_spec.loader.exec_module(F)

N = int(os.environ.get("SMOKE_N", "64"))
assert N in (32, 64)
SWEEPS = 10                             # Jacobi sweeps a step
W, H = 320, 200
INNER = N - 2
ROW = 4 * N                             # a row of cells, in words
WORDS = N * ROW                         # a buffer
BASE = (0, WORDS)                       # the two buffers: their first words
MEM_WORDS = 1 << 15                     # the state memory: 128 KB

# the source: a block of cells that gets a velocity and smoke every step
SRC_W, SRC_H = (6, 2) if N == 64 else (3, 1)
PUFF_W, PUFF_H = (10, 6) if N == 64 else (5, 3)             # a puff: a larger block around it, for one step
PUFF_DX, PUFF_DY = (PUFF_W - SRC_W) // 2, (PUFF_H - SRC_H) // 2
SRC_X, SRC_Y = (N - SRC_W) // 2, N - 3 - SRC_H              # where it starts: its top left cell
SRC_BOX = (1 + PUFF_DX, N - 1 - SRC_W - PUFF_DX, 1 + PUFF_DY, N - 1 - SRC_H - PUFF_DY)   # x from, to; y from, to
SMOKE = 0.98                            # what the block's cells get: smoke,
RISE, WIND = -0.6, 0.6                  #   a velocity upward (the smoke's lift does the rest), one sideways the
PUFF_RISE = -3.0                        #   way the stick is held,
SWAY_N, SWAY_A = 64, 0.5                #   and one that sways by itself: a sine over this many steps
SWAY = [SWAY_A * math.sin(2 * math.pi * k / SWAY_N) for k in range(SWAY_N)]

# the picture: 2 x INNER pixels each way, a byte a pixel, by columns: eight columns fill the inner
# cells of a row of cells exactly (2 x INNER x 8 bytes = 16 x INNER), so a column is one run of bytes
PIC = 2 * INNER
ROWS_BANK = 2048 // (4 * ROW)           # rows of cells in 2 KB of the window
PIC_ROWS = (PIC + 7) // 8               # rows of cells the picture takes
PIC_ROW0 = (N - 1 - PIC_ROWS) // ROWS_BANK * ROWS_BANK      # its first: as late as a bank's start allows
PIC_GROUPS, PIC_REST = INNER // 4, INNER % 4                # a row of cells holds what four columns of cells make
assert PIC_REST and SWAY_N & (SWAY_N - 1) == 0 and SWAY_N <= 64
PIC_AT = (PIC_ROW0 * N + 1) * 4         # its first word, from the buffer's
IDLE_STEPS = 300 * (64 // N)            # without input for so long, the demo plays by itself
# to the screen: a cell is three pixels. A DMA job a pixel column: its source moves on by FRAC / 256
# of a byte for every byte copied, so a job's byte m is the picture's byte floor(m * FRAC / 256)
ZOOM, FRAC, JOB = (3, 0xAB, 3 * INNER) if N == 64 else (6, 0x56, 3 * INNER)    # (JOB: bytes a job, while the fraction holds)
SPX = ZOOM * INNER                      # the picture on the screen: pixels each way
PIC_X, PIC_Y = W - 8 - SPX, (H - SPX) // 2

# what a step's input is: the joystick's bits
J_UP, J_DOWN, J_LEFT, J_RIGHT, J_FIRE = 1, 2, 4, 8, 16
# left alone the demo plays this, over and over: (steps, input)
_K = N // 32
SCRIPT = ((120, 0),
          (9 * _K, J_LEFT), (40, 0), (1, J_FIRE), (50, 0),
          (18 * _K, J_RIGHT), (40, 0), (1, J_FIRE), (30, 0),
          (10 * _K, J_UP), (30, 0), (9 * _K, J_LEFT), (1, J_FIRE), (60, 0),
          (6 * _K, J_UP), (5 * _K, J_LEFT), (40, 0), (10 * _K - 1, J_RIGHT), (1, J_FIRE | J_RIGHT), (40, 0),
          (16 * _K, J_DOWN), (5 * _K, J_LEFT), (1, J_FIRE), (90, 0))

C_FRAME, C_TEXT, C_DIM = 252, 253, 254  # the palette: 0-250 the smoke, then the screen around it


def cell(b, i, j):
    """the word of cell (column i, row j) in buffer b"""
    return BASE[b] + (j * N + i) * 4


def pic_base(c):
    """where a step that finds the state in buffer c puts its picture: the first word of
    that buffer, which is dead by then: at 64 x 64 there is no other room. At 32 x 32 the
    two buffers are a quarter of the memory, and the picture has a place of its own behind
    them (laid out the same): there a step is shorter than the picture's way to the screen"""
    return BASE[c] if N == 64 else 2 * WORDS


# ---------------------------------------------------------------- the programs
def p_src():
    """the source: C1 rows of C0 cells from the cell P2 points at get F13,
    F14, F15 as their velocity and smoke (the fourth word is left alone)"""
    p = S.Prog()
    p.label("row")
    p(pset(1, 0, src=2))
    p.label("cell")
    p(vout(13, S.V_FP32, 4 * F.U, 1), vout(14, S.V_FP32, 4 * F.V, 1), vout(15, S.V_FP32, 4 * F.D, 1),
      pset(1, 4, rel=True))
    p.loop(0, "cell")
    p(pset(2, ROW, rel=True))
    p.loop(1, "row")
    p(pend())
    return p


def p_tall(big):
    """the picture twice as wide and high, blended, by columns: mcp4's `big`
    turned by a quarter. A pass: the cell and the one below it (and the one
    below that, for the blend), and the same of the column to the right,
    make 2 x 4 pixels. P1-P3 the three rows at the cell; P4 the pixels.
    C0: the passes down a column of cells; C1: the columns of cells that
    fill a row of cells with pixels; C2: such rows. The sums are `big`'s."""
    sums = big[6:20]
    assert all(c[1] != 0x29 and c[1] not in (0x26, 0x27) for c in sums) and big[5][1] == 0x29 and big[20][1] == 0x27
    p = S.Prog()
    p.label("blk")
    p(ein(0, 1, F.D), ein(2, 2, F.D), ein(8, 3, F.D), ein(4, 1, 4 + F.D), ein(6, 2, 4 + F.D), ein(9, 3, 4 + F.D))
    p(*sums)
    p(voutc(0, 0, 4), pset(4, PIC // 4, rel=True), voutc(1, 0, 4), pset(4, 1 - PIC // 4, rel=True),
      pset((1, 2, 3), 2 * ROW, rel=True))
    p.loop(0, "blk")
    p(pset((1, 2, 3), 4 - INNER * ROW, rel=True), pset(4, PIC // 4, rel=True))   # the next column of cells
    p.loop(1, "blk")
    p(pset(4, 8, rel=True))             # over the ring's two cells
    p.loop(2, "blk")
    p(pend())
    return p


def stream(prog, start):
    """a program's bytes for MPLOAD, loaded from entry `start`"""
    out = bytearray()
    for c in prog:
        if isinstance(c[0], str):               # a PLOOP or a PJUMP to a label
            e = start + prog.labels[c[2]]
            c = S.wide(0x2F if c[0] == "PLOOP" else 0x30, c[1], e >> 8, e >> 4 & 15, e & 15)
        form, op, regs, v = c
        out += bytes((op, regs)) + struct.pack("<I", v) if form == 1 else bytes((op, regs)) if form == 0 \
            else bytes((0x90, op, regs, v & 255))
    return bytes(out)


class Data:
    """everything that is worked out once"""
    def __init__(self):
        pr = F.progs(N)
        self.progs = (("src", p_src()), ("adv", pr["g_adv"]), ("div", pr["g_div"]), ("jac", pr["g_jac"]),
                      ("grad", pr["g_grad"]), ("tall", p_tall(pr["big"])))
        self.at, at = {}, 0
        for name, p in self.progs:
            self.at[name] = at
            at += len(p)
        self.entries = at
        assert at <= 512
        script = bytearray()
        for steps, joy in SCRIPT:
            assert 1 <= steps <= 255
            script += bytes((steps, joy))
        self.script = bytes(script) + b"\0\0"
        dx = sum(s * (bool(j & J_RIGHT) - bool(j & J_LEFT)) for s, j in SCRIPT)
        dy = sum(s * (bool(j & J_DOWN) - bool(j & J_UP)) for s, j in SCRIPT)
        assert dx == 0 and dy == 0, "the script should end where it starts (%d, %d)" % (dx, dy)
        # a step's pointers, for the state in buffer 0 and in buffer 1: the 45GS02's table
        self.ptrs = [self.pointers(c) for c in (0, 1)]
        # the picture's way to the screen: a job a pixel column (two, where the fraction would
        # not hold over a whole column): (the picture's column, its first byte, bytes, the
        # screen's column, its first row)
        self.jobs = []
        for sx in range(SPX):
            for m0 in range(0, SPX, JOB):
                self.jobs.append((sx * 2 // ZOOM, m0 * 2 // ZOOM, min(JOB, SPX - m0), PIC_X + sx, PIC_Y + m0))
        for x, y0, n, _, _ in self.jobs:        # the fraction does what a division would
            assert all(y0 + (m * FRAC >> 8) == (m + y0 * ZOOM // 2) * 2 // ZOOM for m in range(n))
        self.rows = np.array([(m * 2 // ZOOM) for m in range(SPX)])

    def pointers(self, c):
        s = 1 - c
        rows = lambda b: [cell(b, 0, 0), cell(b, 0, 1), cell(b, 0, 2)]
        return dict(adv=[cell(c, 1, 1), cell(s, 1, 1)],                     # P1, P4
                    div=rows(s) + [cell(c, 1, 1)],                          # P1-P4
                    jac=rows(c) + [cell(c, 1, 1)],
                    grad=rows(c) + [cell(s, 1, 1)],
                    tall=[cell(s, 1, 1), cell(s, 1, 2), cell(s, 1, 3), pic_base(c) + PIC_AT],
                    base=[BASE[c]])


def moved(sx, sy, joy):
    """the source after a step with this input: a cell each way, not out of its box"""
    sx = min(SRC_BOX[1], sx + bool(joy & J_RIGHT))
    sx = max(SRC_BOX[0], sx - bool(joy & J_LEFT))
    sy = min(SRC_BOX[3], sy + bool(joy & J_DOWN))
    sy = max(SRC_BOX[2], sy - bool(joy & J_UP))
    return sx, sy


def pic_offset(x):
    """the picture's column x: its first byte, from the buffer's"""
    return 4 * PIC_AT + (x >> 3) * 4 * ROW + (x & 7) * PIC


# ---------------------------------------------------------------- the host's run of it
class Host:
    """The demo on the host: the MCP is the model with the hardware's clocks,
    and the 45GS02's part is done here as smoke.asm does it."""
    def __init__(self, data=None):
        d = self.d = data or Data()
        u = self.u = S.Unit(17)
        for name, p in d.progs:
            assert u.load(p) == d.at[name]
        u.cmd(setctrl(1))                       # toward -infinity, as mcp4's run has it
        self.sx, self.sy = SRC_X, SRC_Y
        self.steps = 0
        self.joy_was = 0
        self.script_at, self.script_left = 0, SCRIPT[0][0]
        self.clocks = {}
        self.shown = np.zeros((PIC, PIC), np.uint8)     # the picture on the screen: [column, row]
        self.st = u.words(0, 2 * WORDS)
        self.buf = [self.st[:WORDS].reshape(N, N, 4), self.st[WORDS:].reshape(N, N, 4)]

    def script(self):
        """this step's input, left alone"""
        joy = SCRIPT[self.script_at][1]
        self.script_left -= 1
        if not self.script_left:
            self.script_at = (self.script_at + 1) % len(SCRIPT)
            self.script_left = SCRIPT[self.script_at][0]
        return joy

    def timed(self, name, *cmds):
        t = self.u.clock()
        self.u.cmd(*cmds)
        self.clocks[name] = self.clocks.get(name, 0) + self.u.clock() - t

    def picture(self, c):
        """the picture of a step that found the state in buffer c, as it is in the state
        memory: [column, row]"""
        m, at = self.u.smem, 4 * pic_base(c)
        return np.stack([m[at + pic_offset(x):at + pic_offset(x) + PIC] for x in range(PIC)])

    def step(self, joy=None):
        d, u = self.d, self.u
        joy = self.script() if joy is None else joy
        new, self.joy_was = joy & ~self.joy_was, joy
        self.sx, self.sy = moved(self.sx, self.sy, joy)
        c = self.steps & 1                      # the state; the other buffer is the next state
        s = 1 - c
        p = d.ptrs[c]
        wind = WIND * (bool(joy & J_RIGHT) - bool(joy & J_LEFT))
        if new & J_FIRE:
            x, y, w, h, rise = self.sx - PUFF_DX, self.sy - PUFF_DY, PUFF_W, PUFF_H, PUFF_RISE
        else:
            x, y, w, h, rise = self.sx, self.sy, SRC_W, SRC_H, RISE
        self.timed("source", mem("FMOVE", 13, SWAY[self.steps % SWAY_N]), mem("FADD", 13, wind),
                   mem("FMOVE", 15, SMOKE), mem("FMOVE", 14, rise), pcnt(0, w), pcnt(1, h),
                   pset(2, cell(c, x, y)), prun(d.at["src"], 1))
        # the last step's picture: at 64 x 64 in the buffer the advection now writes, far from
        # where that starts, and the DMA has it out before
        self.shown = self.picture(s).copy()
        self.timed("advect", pcnt(0, INNER), pcnt(1, INNER), pset(1, p["adv"][0]), pset(4, p["adv"][1]),
                   prun(d.at["adv"], 1))
        four = lambda q: [pset(k + 1, q[k]) for k in range(4)]
        self.timed("divergence", pcnt(0, INNER // 2), mem("FMOVE", 15, 0.0), *four(p["div"]), prun(d.at["div"], 1))
        self.timed("solver", pcnt(2, SWEEPS // 2), *four(p["jac"]), prun(d.at["jac"], 1))
        self.timed("gradient", mem("FMOVE", 15, 0.5), *four(p["grad"]), prun(d.at["grad"], 1))
        self.timed("picture", pcnt(1, 4), pcnt(2, PIC_GROUPS), *four(p["tall"]), prun(d.at["tall"], 1),
                   pcnt(1, PIC_REST), pcnt(2, 1), prun(d.at["tall"], 1))
        u.ok()
        self.steps += 1

    def state(self):
        """the state memory, all of it"""
        return bytes(self.u.smem[:4 * MEM_WORDS])

    def screen(self, bg):
        """the frame buffer as the demo has it after this step: the picture of the step before"""
        fb = np.frombuffer(bytes(bg), np.uint8).copy()
        for x, y0, n, sx, sy in self.d.jobs:
            col = self.shown[x, [y0 + (m * FRAC >> 8) for m in range(n)]]
            at = (sx >> 3) * 1600 + (sx & 7) + 8 * sy
            fb[at:at + 8 * n:8] = col
        return bytes(fb)


# ---------------------------------------------------------------- the screen
FONT = {  # 5 x 7, a row a string
    "A": "01110 10001 10001 11111 10001 10001 10001", "B": "11110 10001 10001 11110 10001 10001 11110",
    "C": "01110 10001 10000 10000 10000 10001 01110", "D": "11110 10001 10001 10001 10001 10001 11110",
    "E": "11111 10000 10000 11110 10000 10000 11111", "F": "11111 10000 10000 11110 10000 10000 10000",
    "G": "01110 10001 10000 10111 10001 10001 01111", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "01110 00100 00100 00100 00100 00100 01110", "J": "00111 00010 00010 00010 00010 10010 01100",
    "K": "10001 10010 10100 11000 10100 10010 10001", "L": "10000 10000 10000 10000 10000 10000 11111",
    "M": "10001 11011 10101 10101 10001 10001 10001", "N": "10001 11001 10101 10011 10001 10001 10001",
    "O": "01110 10001 10001 10001 10001 10001 01110", "P": "11110 10001 10001 11110 10000 10000 10000",
    "Q": "01110 10001 10001 10001 10101 10010 01101", "R": "11110 10001 10001 11110 10100 10010 10001",
    "S": "01111 10000 10000 01110 00001 00001 11110", "T": "11111 00100 00100 00100 00100 00100 00100",
    "U": "10001 10001 10001 10001 10001 10001 01110", "V": "10001 10001 10001 10001 10001 01010 00100",
    "W": "10001 10001 10001 10101 10101 11011 10001", "X": "10001 10001 01010 00100 01010 10001 10001",
    "Y": "10001 10001 01010 00100 00100 00100 00100", "Z": "11111 00001 00010 00100 01000 10000 11111",
    "0": "01110 10001 10011 10101 11001 10001 01110", "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00010 00100 01000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010", "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", "9": "01110 10001 10001 01111 00001 00010 01100",
    "-": "00000 00000 00000 11111 00000 00000 00000", ":": "00000 00100 00100 00000 00100 00100 00000",
    ".": "00000 00000 00000 00000 00000 00110 00110", "/": "00001 00001 00010 00100 01000 10000 10000",
    " ": "00000 00000 00000 00000 00000 00000 00000"}


def background():
    """the screen around the picture: 320 x 200 palette indices"""
    img = [[0] * W for _ in range(H)]

    def text(x, y, s, c, k=1):
        for ch in s:
            for r, bits in enumerate(FONT[ch].split()):
                for b, bit in enumerate(bits):
                    if bit == "1":
                        for yy in range(k):
                            for xx in range(k):
                                img[y + r * k + yy][x + b * k + xx] = c
            x += 6 * k
    for x in range(PIC_X - 2, PIC_X + SPX + 2):
        img[PIC_Y - 2][x] = img[PIC_Y + SPX + 1][x] = C_FRAME
    for y in range(PIC_Y - 2, PIC_Y + SPX + 2):
        img[y][PIC_X - 2] = img[y][PIC_X + SPX + 1] = C_FRAME
    text(8, 10, "SMOKE", C_TEXT, 3)
    for y, t, c in ((40, "ON THE M65-MCP", C_TEXT),
                    (60, "%d X %d CELLS" % (N, N), C_DIM), (70, "OF FOUR FP32", C_DIM),
                    (80, "%d JACOBI SWEEPS" % SWEEPS, C_DIM), (90, "A STEP: 2 FRAMES" if N == 64 else "A STEP A FRAME", C_DIM),
                    (112, "JOYSTICK 2 OR", C_DIM), (122, "CURSOR KEYS:", C_DIM), (132, "THE SOURCE", C_TEXT),
                    (148, "FIRE OR SPACE:", C_DIM), (158, "A PUFF", C_TEXT), (180, "ESC: BASIC", C_DIM)):
        text(8, y, t, c)
    return img


def palette():
    pal = [[0, 0, 0] for _ in range(256)]
    for v in range(251):                        # the smoke: from the dark over a warm grey to white
        t = v / 250
        pal[v] = [round(min(255, 12 + 300 * t ** 0.85)), round(min(255, 10 + 262 * t ** 0.95)),
                  round(min(255, 34 + 222 * t ** 1.1))]
    pal[0] = [12, 10, 34]
    pal[C_FRAME], pal[C_TEXT], pal[C_DIM] = [70, 80, 130], [255, 236, 190], [130, 140, 180]
    return pal


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[i][ch]) for ch in range(3) for i in range(256))


def fb_bytes(img):
    fb = bytearray(64000)
    for y in range(H):
        for x in range(W):
            fb[(x >> 3) * 1600 + y * 8 + (x & 7)] = img[y][x]
    return fb


def fb_png(path, fb, pal, scale=2):
    a = np.frombuffer(bytes(fb), np.uint8).reshape(40, 200, 8)          # columns of cards
    rgb = np.array(pal, np.uint8)[a.transpose(1, 0, 2).reshape(H, W)]
    S.png(path, rgb.repeat(scale, axis=0).repeat(scale, axis=1))


def check(steps):
    """every step of a run beside the same step in numpy (mcp4's reference()): the largest
    difference in u, v and the smoke"""
    h = Host()
    worst = 0.0
    for k in range(steps):
        c = h.steps & 1
        joy = h.script()
        # what the source will write, into a copy: then the step in numpy
        cur = h.buf[c].copy()
        sx, sy = moved(h.sx, h.sy, joy)
        wind = np.float32(SWAY[h.steps % SWAY_N]) + np.float32(WIND * (bool(joy & J_RIGHT) - bool(joy & J_LEFT)))
        x, y, w, hh, rise = (sx - PUFF_DX, sy - PUFF_DY, PUFF_W, PUFF_H, PUFF_RISE) if joy & ~h.joy_was & J_FIRE \
            else (sx, sy, SRC_W, SRC_H, RISE)
        cur[y:y + hh, x:x + w, :3] = (wind, rise, SMOKE)
        cur[..., 3] = 0
        want, _ = F.reference(cur, N, SWEEPS, True, False)
        h.step(joy)
        got = h.buf[1 - c]
        worst = max(worst, float(np.abs(got[..., :3] - want[..., :3]).max()))
        ring = np.concatenate([b.ravel() for b in (got[0], got[-1], got[:, 0], got[:, -1])])
        assert not ring.any(), "the ring of cells is not still after step %d" % h.steps
    return worst


def main():
    args = sys.argv[1:]
    shots, count, checked = [], 0, 0
    for flag in ("--count", "--check"):
        if flag in args:
            k = args.index(flag)
            v, args = int(args[k + 1]), args[:k] + args[k + 2:]
            count, checked = (v, checked) if flag == "--count" else (count, v)
    if "--preview" in args:
        k = args.index("--preview")
        shots, args = [int(a) for a in args[k + 1:]], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    d = Data()
    pal = palette()
    bg = fb_bytes(background())
    prog = b"".join(stream(p, d.at[name]) for name, p in d.progs)
    f32s = lambda v: "$%08X" % f32(v)
    inc = ["; smoke.inc - written by smoke.py", "N = %d" % N, "INNER = %d" % INNER, "SWEEPS = %d" % SWEEPS,
           "ROWLEN = %d" % ROW, "BUF1 = %d" % WORDS, "PROGLEN = %d" % len(prog)]
    inc += ["P_%s = %d" % (name.upper(), d.at[name]) for name, _ in d.progs]
    inc += ["SRC_W = %d" % SRC_W, "SRC_H = %d" % SRC_H, "PUFF_W = %d" % PUFF_W, "PUFF_H = %d" % PUFF_H,
            "PUFF_DX = %d" % PUFF_DX, "PUFF_DY = %d" % PUFF_DY, "SRC_X = %d" % SRC_X, "SRC_Y = %d" % SRC_Y,
            "SRC_X0 = %d" % SRC_BOX[0], "SRC_X1 = %d" % SRC_BOX[1], "SRC_Y0 = %d" % SRC_BOX[2], "SRC_Y1 = %d" % SRC_BOX[3],
            "C_SMOKE = " + f32s(SMOKE), "C_RISE = " + f32s(RISE), "C_PUFF_RISE = " + f32s(PUFF_RISE),
            "C_WIND = " + f32s(WIND), "C_MWIND = " + f32s(-WIND), "C_HALF = " + f32s(0.5),
            "SWAY_N = %d" % SWAY_N, "PIC_FRAC = %d" % FRAC, "PIC_X = %d" % PIC_X, "PIC_Y = %d" % PIC_Y, "SPX = %d" % SPX,
            "PIC_GROUPS = %d" % PIC_GROUPS, "PIC_REST = %d" % PIC_REST,
            "PIC_BANKS = %d" % ((pic_offset(PIC - 1) + PIC - 1) // 2048 - 4 * PIC_AT // 2048 + 1),
            "PIC_BANK0 = %d" % (4 * (pic_base(1) + PIC_AT) // 2048),      # the last picture's first 2 KB, the state
            "PIC_BANK1 = %d" % (4 * (pic_base(0) + PIC_AT) // 2048),      #   now in buffer 0, in buffer 1
            "IDLE_STEPS = %d" % IDLE_STEPS, "J_FIRE = %d" % J_FIRE, "SCRIPT_LEN = %d" % len(d.script)]
    # the pointers: for each buffer the state can be in, 4 bytes each, in the order smoke.asm names them
    order = ("adv", "div", "jac", "grad", "tall", "base")
    names = [("Q_%s%d" % (k.upper(), i)) for k in order for i in range(len(d.ptrs[0][k]))]
    inc += ["%s = %d" % (nm, 4 * i) for i, nm in enumerate(names)] + ["Q_LEN = %d" % (4 * len(names))]
    for c in (0, 1):
        inc.append("!macro pointers%d {" % c)
        inc += ["        !32 %d" % v for k in order for v in d.ptrs[c][k]]
        inc.append("}")
    with open(os.path.join(out, "smoke.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    # the picture to the screen: +picbank k (the window shows the picture's k-th 2 KB), then
    # +picjob bytes, the byte in the window, the byte in the frame buffer, last
    lines, bank = ["; smoke_dma.inc - written by smoke.py: %d jobs" % len(d.jobs)], -1
    for i, (x, y0, n, sx, sy) in enumerate(d.jobs):
        off = pic_offset(x) + y0 - 4 * PIC_AT + 4 * PIC_AT % 2048
        if off // 2048 != bank:
            bank = off // 2048
            lines.append("        +picbank %d" % bank)
        lines.append("        +picjob %d, %d, %d, %d" % (n, off % 2048, (sx >> 3) * 1600 + (sx & 7) + 8 * sy,
                                                         0 if i == len(d.jobs) - 1 else 4))
    with open(os.path.join(out, "smoke_dma.inc"), "w") as f:
        f.write("\n".join(lines) + "\n")
    sway = b"".join(struct.pack("<f", v) for v in SWAY)
    for name, data in (("smoke_prog.bin", prog), ("smoke_pal.bin", pal_bytes(pal)), ("smoke_script.bin", d.script),
                       ("smoke_sway.bin", sway), ("smoke.bg", b"\0\0" + bg)):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    print("smoke: %d x %d cells, %d sweeps; the programs are %d entries of 512 (%s); the picture %d x %d, on the screen %d x %d by %d DMA jobs"
          % (N, N, SWEEPS, d.entries, ", ".join("%s %d" % (n, len(p)) for n, p in d.progs), PIC, PIC, SPX, SPX, len(d.jobs)))
    if checked:
        print("against numpy in float32 over %d steps: the largest difference in u, v and the smoke %.2g; the ring still"
              % (checked, check(checked)))
    if shots or count:
        h = Host(d)
        for k in range(max(shots + [count])):
            h.step()
            if k + 1 in shots:
                fb_png(os.path.join(out, "preview_%d.png" % (k + 1)), h.screen(bg), pal)
        n = h.steps
        print("the MCP, by the model's clocks, a step over %d: " % n + ", ".join(
            "%s %.3f ms" % (k, S.ms(v) / n) for k, v in h.clocks.items())
            + "; all of it %.2f ms, without the picture %.2f" % (S.ms(sum(h.clocks.values())) / n,
                                                                   S.ms(sum(v for k, v in h.clocks.items() if k != "picture")) / n))


if __name__ == "__main__":
    main()

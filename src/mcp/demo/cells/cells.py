"""cells: the data of the CELLS demo, and the same run on the host.

    python3 cells.py [outdir]       writes, for cells.asm:
        cells.inc         constants for ACME
        cells_dma.inc     the DMA jobs that bring the grid to the screen
        cells_grid.bin    the scene: 160 columns of 128 bytes (100 cells and 28 unused)
        cells_pal.bin     the palette: a cell's byte is its colour
        cells_script.bin  what the demo does when left alone
        cells.ta1, .ta2   the table of rules, 65,536 bytes each (with BLOAD's two bytes before)

The rules and the materials' records are mcp4/cellworld.py's, the rules in
their keen form: fire beside wood takes it. The grid is
kept by columns: a line of the cell unit's region is a column of the
picture, 128 bytes on from the last, so that 16 columns are one 2 KB of the
MCP's window and a column of the screen is one DMA job.

Host: the demo's frames on the model (mcp4's, with the clocks), with the
45GS02's part done here as cells.asm does it: run.py compares the grid.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
from stage0 import np, png, CLOCK                                   # noqa: E402
import stage0 as S                                                  # noqa: E402
import cellunit as C                                                # noqa: E402
import cellworld as CW                                              # noqa: E402
from cellunit import EMPTY, STONE, SAND, WATER, OIL, WOOD, FIRE, SMOKE   # noqa: E402

W, H = 160, 100                         # cells: columns, rows
LINE = 128                              # a column's bytes in the state memory
GRIDW = 0                               # the grid's first word
BANKS = W * LINE // 2048                # of the window: 10
FB = (0x60000, 0x70000)                 # the two frame buffers: the extended memory
JOB = 26                                # a DMA job's bytes; its destination's bank is byte 22
J_UP, J_DOWN, J_LEFT, J_RIGHT, J_FIRE = 1, 2, 4, 8, 16
TAP = ((26, 2), (27, 2), (28, 2))       # sand pours here
TAP_END = 600                           # for so many frames of a scene
SPARK_AT = 30                           # then a spark,
SPARK = tuple((x, y) for x in (150, 151, 152) for y in (92, 93))   # in the oil
IDLE = 600                              # frames without a hand at it: then the script
START = (80, 60)                        # the brush
X0, X1, Y0, Y1 = 2, W - 3, 2, H - 3     # where its middle may be
# what the brush leaves: the material, its five bits, and whether these take a grain from the place
BRUSH = ((EMPTY, 0, 0), (STONE, 0, 1), (SAND, 0, 1), (WATER, 0, 0), (OIL, 0, 1),
         (WOOD, CW.FUEL, 0), (FIRE, CW.LIFE, 0), (SMOKE, CW.THICK, 0))
CURSOR = (SMOKE | 12 << 3, STONE | 4 << 3, SAND | 2 << 3, WATER, OIL | 3 << 3, WOOD | CW.FUEL << 3,
          FIRE | CW.LIFE << 3, SMOKE | CW.THICK << 3)             # the brush's frame: the material's colour


def sel(m):
    return m << 5


# left alone: (frames, input); bits 5-7 of the input choose a material. At its end the scene starts again
SCRIPT = ((380, 0),                                                 # the fire takes the post and the tank's floor
          (1, sel(WOOD)), (60, J_LEFT), (30, J_DOWN), (30, J_RIGHT | J_FIRE), (20, 0),   # a beam on the ground
          (1, sel(FIRE)), (30, J_LEFT), (3, J_FIRE), (180, 0),      # set alight at its end
          (1, sel(WATER)), (20, J_UP), (20, J_RIGHT), (50, J_FIRE), (200, 0),    # water over it
          (1, sel(SAND)), (40, J_UP), (70, J_RIGHT), (80, J_FIRE), (150, 0),     # sand into the pool
          (1, sel(OIL)), (20, J_LEFT), (40, J_FIRE), (30, 0),
          (1, sel(FIRE)), (2, J_FIRE), (300, 0))


def cell_byte(m, x, y, frame):
    mat, v, grain = BRUSH[m]
    return mat | (((x + 2 * y + frame) & 3) if grain else v) << 3


def scene():
    """the grid as it starts, [x, y]: mcp4/cellworld.py's materials scene"""
    rng = np.random.default_rng(1)
    g = np.zeros((H, W), np.uint8)
    for sl in (np.s_[0], np.s_[-1], np.s_[:, 0], np.s_[:, -1]):
        CW.fill(g, sl, STONE, rng=rng)
    CW.fill(g, np.s_[92:99, 60:159], OIL, rng=rng)
    CW.fill(g, np.s_[91:99, 59], STONE, rng=rng)
    CW.fill(g, np.s_[40:99, 110:113], WOOD, CW.FUEL)
    CW.fill(g, np.s_[14:41, 80], STONE, rng=rng)
    CW.fill(g, np.s_[14:41, 145], STONE, rng=rng)
    CW.fill(g, np.s_[38:41, 81:145], WOOD, CW.FUEL)
    CW.fill(g, np.s_[18:38, 81:145], WATER, 0)
    CW.fill(g, np.s_[70, 8:50], STONE, rng=rng)
    CW.fill(g, np.s_[60:70, 8], STONE, rng=rng)
    return g.T.copy()


def grid_bytes(g):
    b = np.zeros((W, LINE), np.uint8)
    b[:, :H] = g
    return b.tobytes()


def palette():
    pal = CW.palette().astype(int)
    pal[255] = pal[254]
    return pal


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(int(pal[i][ch])) for ch in range(3) for i in range(256))


def screen(g, brush=None, m=0):
    """the picture: a cell is 2 x 2 pixels; the brush's frame"""
    img = np.kron(g.T, np.ones((2, 2), np.uint8))
    if brush:
        for px, py in frame_pixels(*brush):
            img[py, px] = CURSOR[m]
    return img


def frame_pixels(bx, by):
    x0, x1, y0, y1 = 2 * bx - 3, 2 * bx + 4, 2 * by - 3, 2 * by + 4
    return [(x0, y0), (x1, y0), (x0, y1), (x1, y1), (x0 + 1, y0), (x1 - 1, y0), (x0 + 1, y1), (x1 - 1, y1),
            (x0, y0 + 1), (x1, y0 + 1), (x0, y1 - 1), (x1, y1 - 1)]


class Host:
    """the demo's frames on the model"""

    def __init__(self):
        u = self.u = S.Unit(17)
        u.table(C.table(CW.rule_keen, by_columns=True))
        u.records(CW.records())
        u.cmd(S.pset(3, GRIDW), S.cset(S.CWORDS, H // 4), S.cset(S.CPAIRS, W // 2), S.cset(S.CSTRIDE, LINE // 4),
              S.csel(S.COIN, S.COIN, S.RARE), S.crate(0, 0, 3))
        self.mem = u.smem[4 * GRIDW:4 * GRIDW + W * LINE].reshape(W, LINE)
        self.frames = self.sframe = 0
        self.bx, self.by = START
        self.mat = SAND
        self.at, self.left = 0, SCRIPT[0][0]
        self.reset = True
        self.clocks = 0

    def grid(self):
        return self.mem[:, :H]

    def put(self, m, x, y):
        self.mem[x, y] = cell_byte(m, x, y, self.frames)

    def script(self):
        """this frame's input, as cells.asm's script walk gives it; at the end the scene starts again"""
        joy = SCRIPT[self.at][1]
        self.left -= 1
        if not self.left:
            self.at += 1
            if self.at == len(SCRIPT):
                self.at = 0
                self.reset = True
            self.left = SCRIPT[self.at][0]
        return joy

    def frame(self):
        if self.reset:
            self.mem[:] = np.frombuffer(grid_bytes(scene()), np.uint8).reshape(W, LINE)
            self.sframe = 0
            self.reset = False
        joy = self.script()
        if joy >> 5:
            self.mat = joy >> 5
        if joy & J_RIGHT and self.bx < X1: self.bx += 1
        if joy & J_LEFT and self.bx > X0: self.bx -= 1
        if joy & J_DOWN and self.by < Y1: self.by += 1
        if joy & J_UP and self.by > Y0: self.by -= 1
        if self.sframe < TAP_END:
            for x, y in TAP:
                self.put(SAND, x, y)
        if self.sframe == SPARK_AT:
            for x, y in SPARK:
                self.put(FIRE, x, y)
        if joy & J_FIRE:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    self.put(self.mat, self.bx + dx, self.by + dy)
        t = self.u.clock()
        self.u.cmd(S.cstep(3, 2, 0))
        self.clocks += self.u.clock() - t
        self.frames += 1
        self.sframe += 1


def write(out):
    os.makedirs(out, exist_ok=True)
    tab = b"".join(int(e).to_bytes(4, "little") for e in C.table(CW.rule_keen, by_columns=True))
    for name, part in (("cells.ta1", tab[:65536]), ("cells.ta2", tab[65536:])):
        open(os.path.join(out, name), "wb").write(b"\0\0" + part)
    open(os.path.join(out, "cells_grid.bin"), "wb").write(grid_bytes(scene()))
    open(os.path.join(out, "cells_pal.bin"), "wb").write(pal_bytes(palette()))
    script = b"".join(bytes((n, j)) for n, j in sum((((255, j),) * (n // 255) + (((n % 255, j),) if n % 255 else ())
                                                      for n, j in SCRIPT), ())) + b"\0\0"
    open(os.path.join(out, "cells_script.bin"), "wb").write(script)
    recs = b"".join(int(r).to_bytes(4, "little") for r in CW.records())
    open(os.path.join(out, "cells_recs.bin"), "wb").write(recs)
    inc = ["; cells.inc - written by cells.py", "W = %d" % W, "H = %d" % H, "LINE = %d" % LINE, "BANKS = %d" % BANKS,
           "GRIDW = %d" % GRIDW, "CWORDS = %d" % (H // 4), "CPAIRS = %d" % (W // 2), "CSTRIDE = %d" % (LINE // 4),
           "CRATE = $%03x" % (3 << 8), "JOB = %d" % JOB, "TAP_END = %d" % TAP_END, "SPARK_AT = %d" % SPARK_AT,
           "IDLE = %d" % IDLE, "START_X = %d" % START[0], "START_Y = %d" % START[1],
           "X0 = %d" % X0, "X1 = %d" % X1, "Y0 = %d" % Y0, "Y1 = %d" % Y1, "START_MAT = %d" % SAND,
           "SAND = %d" % SAND, "FIRE = %d" % FIRE,
           "!macro brush_fix { !byte " + ", ".join("$%02x" % (m | (0 if g else v) << 3) for m, v, g in BRUSH) + " }",
           "!macro brush_grain { !byte " + ", ".join(str(g) for _, _, g in BRUSH) + " }",
           "!macro cursor_col { !byte " + ", ".join("$%02x" % c for c in CURSOR) + " }",
           "!macro tap_cells { !byte " + ", ".join("%d, %d" % c for c in TAP) + " }", "NTAP = %d" % len(TAP),
           "!macro spark_cells { !byte " + ", ".join("%d, %d" % c for c in SPARK) + " }", "NSPARK = %d" % len(SPARK)]
    open(os.path.join(out, "cells.inc"), "w").write("\n".join(inc) + "\n")
    # the picture: for each of the window's banks, its 16 columns, each as two columns of pixels;
    # a job reads a column's 100 cells twice each (its source moves on by half a byte) and writes
    # 200 pixels a row apart (its destination by 8). The destination is the first frame buffer's:
    # cells.asm writes the other's bank into byte 22 of each job when it draws there
    lines = ["; cells_dma.inc - written by cells.py: %d jobs" % (BANKS * 33)]
    for b in range(BANKS):
        lines.append("        +picbank %d" % b)
        for x in range(16 * b, 16 * b + 16):
            for h in (0, 1):
                px = 2 * x + h
                last = b == BANKS - 1 and x == 16 * b + 15 and h == 1
                lines.append("        +picjob %d, %d, %s" % ((x & 15) * LINE, (px >> 3) * 1600 + (px & 7), "$00" if last else "$04"))
    open(os.path.join(out, "cells_dma.inc"), "w").write("\n".join(lines) + "\n")
    return len(tab), len(script)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out")
    n, s = write(out)
    h = Host()
    for _ in range(120):
        h.frame()
    print("cells: %d x %d cells by columns, %d bytes a column, %d of the window's 2 KB; the table %d bytes, "
          "the script %d; a frame's two steps %.3f ms by the model" % (W, H, LINE, BANKS, n, s, h.clocks / 120 / CLOCK * 1e3))

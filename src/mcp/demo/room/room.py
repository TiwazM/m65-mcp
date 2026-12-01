"""room: a Christmas living room to walk about in - a raycaster whose
arithmetic the M65-MCP does and whose pixels the DMA draws - and its data.

    python3 -I room.py [outdir] [--preview X Y TURNS ...] [--mode NTSC]

A room of 6 by 4 (its height is 1): papered walls with windows, a door, a
picture and candles; a chimney breast with the fire in it; a bookcase; a
wooden floor with a rug, and a beamed ceiling; a fir tree, gifts, an
armchair, a table, a nutcracker and a chandelier. Walls, floor, ceiling and
things are all textured, at 320 x 200 in 256 colours.

Nothing of a frame is worked out by the CPU. Five MCP programs do it, and
what they store in the result buffer are DMA jobs, ready to run:

    frame    once: the sine and cosine of the view's angle, and from them
             every number the other programs need this frame
    rows     a pass a screen row of the floor (and again for the ceiling):
             where its line through the floor's picture starts, how fast it
             goes, and the job that copies it - the DMA's line mode walks
             the slanted line through the picture, a pixel a byte
    columns  a pass a screen column: its ray against the room's four walls
             and the two boxes in it, the nearest hit, which wall and where
             on it, how tall on the screen - and the job that copies that
             column of the wall's texture, stretched
    things   a pass a thing: where on the screen, how wide and tall
    thing    a pass a screen column of a thing: its job, if no wall is
             nearer there

The CPU strings them together, reads the joystick, and keeps the walker out
of the furniture.

Writes into outdir (default: out/ beside this file):
    room.inc        constants for ACME
    room_data.bin   what room.asm keeps in bank 0: the DMA lists, the
                    palette and its animation
    room.a, room.b  the pictures: the floor, the ceiling, textures and
                    things for $40000 and for $60000 (two bytes before each,
                    for BLOAD)
    room.p, room.n  for PAL's pixels and for NTSC's: the programs and the
                    records they read (staged at $50000)
    preview_<n>.png with --preview: the view from (X, Y) looking TURNS of a
                    full turn round from east, as the host draws it with the
                    same programs and lists (an interpreter of both)
"""
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# ---------------------------------------------------------------- the room
RW, RH = 6, 4                           # the room: x 0-6, y 0-4; walls 1 high, the eye at 1/2
BOXES = ((2.0, 4.0, 0.0, 0.5),          # the chimney breast, on the north wall
         (1.0, 3.0, 3.5, 4.0))          # the bookcase, on the south wall
KP = math.tan(math.radians(30))         # half the view, left to right: 60 degrees
FX = 160 / KP                           # a length of 1 at a distance of 1, in pixels across
PARS = {"PAL": 16 / 15, "NTSC": 8 / 9}  # a pixel's width over its height
CLOCK = {"PAL": 27e6 * 63 / 1728, "NTSC": 27e6 * 65 / 1716}     # the CIA's clock, ticks a second
CX0 = 0.5 / 160 - 1                     # the leftmost column's place across the view (-1 to 1)
NROW = 83                               # floor rows drawn: 117-199 (and the ceiling's 82-0)
ROW0 = 200 - NROW
MAXS = 65535 / 65536
SPEED = 1.7                             # the walk, in the room's units a second (of 1,000,000 ticks)
TURN_K = 4                              # the turn: units of 1/65536 turn a 256 ticks of the clock
ZNEAR = 0.3                             # a thing nearer than this is not drawn

# the floor's and the ceiling's pictures: texels a unit, the margins round the room, sizes
FLOOR_K, FLOOR_MU, FLOOR_MV = 36, 12, 8
FLOOR_W, FLOOR_H = RW * FLOOR_K + 2 * FLOOR_MU, RH * FLOOR_K + 2 * FLOOR_MV      # 240 x 160
CEIL_W, CEIL_H = FLOOR_W // 2, FLOOR_H // 2                                      # at half that
assert FLOOR_W % 16 == 0 and FLOOR_H % 16 == 0

# memory
FB = (0x50000, 0x70000)                 # the frame buffers (show.inc's order); 16 columns of guard before each
FLOOR_AT = 0x40000
CEIL_AT = FLOOR_AT + FLOOR_W * FLOOR_H
SLOTS = [0x4C000, 0x4D000, 0x4E000] + [0x60000 + 0x1000 * k for k in range(15)]   # 64 x 64 pictures
BANK_A, BANK_B, STAGE = 0x40000, 0x60000, 0x50000
A_LEN, B_LEN = 0xF000, 0xF000
assert CEIL_AT + CEIL_W * CEIL_H <= SLOTS[0]
LROW = 0x10000                          # bank 1: the frame's job lists, as the MCP wrote them
HDR_ROW, HDR = 48, 32
LROWC = LROW + HDR_ROW + NROW * 32
LCOL = 0x11600
LSPR = 0x14000
SRECIMG = 0x18000                       # the things' column records (320 x 8)
DUMMY = 0x18B00                         # a byte for jobs that only carry options
DATA_AT = 0x4000                        # bank 0: room_data.bin: 8 bytes for the walk the frame program asks for,
OBJT = DATA_AT + 8                      #   8 a thing for what the things program says of it (columns, the first
FIREV = OBJT + 8 * 7                    #   one's record, how far), the fire's loudness right and left (two s16),
POOL_AT = FIREV + 4                     #   then constants, the lists, the palette, the tune
MCP = 0xFFDF000

# the result buffer's entries
E_ROWS, E_FRAME, E_COLS, E_OBJ = 0, 166, 192, 512
E_SPR = E_OBJ + 2 * 7                  # the things' columns: all the rest
N_SPR = 1024 - E_SPR
SPR_BANKS = (N_SPR + E_SPR % 64 + 63) // 64

# things: x, y, width, height, how high its foot is, its picture
THINGS = (("tree", 0.80, 0.80, 0.78, 0.97, 0.0),
          ("gifts", 1.50, 0.95, 0.62, 0.30, 0.0),
          ("gifts", 0.72, 1.55, 0.62, 0.30, 0.0),
          ("armchair", 4.95, 1.55, 0.74, 0.64, 0.0),
          ("table", 5.45, 0.60, 0.46, 0.56, 0.0),
          ("nutcracker", 4.38, 0.42, 0.30, 0.62, 0.0),
          ("chandelier", 3.00, 2.15, 0.70, 0.38, 0.62))
NOBJ = len(THINGS)
# what the walker cannot walk into (besides the boxes): x0, x1, y0, y1
SOLID = BOXES + ((0.0, 1.15, 0.0, 1.15), (4.65, 5.25, 1.25, 1.85), (5.25, 6.0, 0.0, 0.80), (4.0, 4.50, 0.0, 0.55))
MARGIN = 0.22                           # how near to anything the eye comes

# the round the demo walks by itself: where it starts (the angle in turns, x, y), then steps:
# turn (-1 left, 1 right), forward (1) or back (-1), seconds
TOUR_FROM = (0.582, 5.05, 3.05)
TOUR = ((0, 0, 1.5), (0, 1, 1.32), (1, 0, 0.706), (0, 0, 2.5),                      # in, to the fire
        (-1, 0, 0.706), (0, 1, 0.8), (0, 0, 1.5),                                   # the tree
        (-1, 0, 1.395), (0, 1, 0.55), (0, 0, 1.3),                                  # round past the window to the books
        (-1, 0, 1.05), (0, 1, 1.55), (0, 0, 1.0),                                   # along the rug to the armchair
        (1, 0, 0.691), (0, 1, 0.575), (1, 0, 1.754))                                # and back to where it started
TICKS = 1e6 / 256                       # of the demo's time a second

# ---------------------------------------------------------------- sound
FIRE_AT = (3.0, 0.5)                    # where the fire is heard from
FIRE_K, FIRE_SIDE = 0.15, 0.35          # its loudness is 1 / (1 + K d^2); this much of it goes by the side
RUG = (3.0 - 54 / 36, 3.0 + 54 / 36, 2.2 - 31 / 36, 2.2 + 31 / 36)     # (as art.py lays it: steps are soft on it)
MSTEP = 703                             # half an eighth note, in the demo's time: 0.18 s
STEP_T = 1640                           # a footstep every 0.42 s of walking
# "Silent Night" (Gruber, 1818), in C: bars of six eighths, note:eighths
SCORE = """G4:3 A4:1 G4:2 | E4:6 | G4:3 A4:1 G4:2 | E4:6 | D5:4 D5:2 | B4:6 | C5:4 C5:2 | G4:6 |
           A4:4 A4:2 | C5:3 B4:1 A4:2 | G4:3 A4:1 G4:2 | E4:6 | A4:4 A4:2 | C5:3 B4:1 A4:2 | G4:3 A4:1 G4:2 | E4:6 |
           D5:4 D5:2 | F5:3 D5:1 B4:2 | C5:6 | E5:6 | C5:2 G4:2 E4:2 | G4:3 F4:1 D4:2 | C4:6 | R:6 | R:6 | R:6"""
CHORDS = "C C C C G G C C F F C C F F C C G G C C C G C C - -"
BROKEN = {"C": "C3 E3 G3 C4 G3 E3", "F": "F3 A3 C4 F4 C4 A3", "G": "G2 B2 D3 G3 D3 B2", "-": ""}
SID_CLOCK = {"PAL": 985248.0, "NTSC": 1022727.0}
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
OFF = 0xFF


def midi(name):
    return 12 * (int(name[-1]) + 1) + NOTE[name[0]]


def tune():
    """per half-eighth the melody's and the accompaniment's byte: 0 nothing, OFF the note let go,
    else a number into the table of notes; and that table (MIDI numbers). A note is let go half
    an eighth before its end: a SID begins a note when its gate goes from 0 to 1."""
    lead, acc = [], []
    for bar, chord in zip(SCORE.split("|"), CHORDS.split()):
        for note in bar.split():
            name, length = note.split(":")
            n = 2 * int(length)
            lead += ([midi(name)] + [0] * (n - 2) + [OFF]) if name != "R" else [0] * n
        for name in BROKEN[chord].split() or [None] * 6:
            acc += [midi(name), OFF] if name else [0, 0]
    assert len(lead) == len(acc) == 12 * len(CHORDS.split()), (len(lead), len(acc))
    notes = sorted(set(lead + acc) - {0, OFF})
    ix = lambda v: v if v in (0, OFF) else notes.index(v) + 1
    return [ix(v) for v in lead], [ix(v) for v in acc], notes


def tune_bytes():
    """the melody's bytes, the accompaniment's, then the notes as the SID wants them: low bytes and
    high bytes for PAL's clock, and the same for NTSC's (entry 0 of each is not a note)"""
    lead, acc, notes = tune()
    out = bytes(lead) + bytes(acc)
    for mode in ("PAL", "NTSC"):
        reg = [0] + [round(440.0 * 2 ** ((n - 69) / 12) * 16777216 / SID_CLOCK[mode]) for n in notes]
        out += bytes(r & 255 for r in reg) + bytes(r >> 8 for r in reg)
    return out, len(lead), len(notes) + 1


def tune_wav(path):
    """the tune as a sound file, to listen to on the host: two triangle waves that ring off, roughly
    what the SIDs are told to play (no fire, no footsteps)"""
    import wave
    rate, step = 22050, MSTEP * 256 / 1e6
    lead, acc, notes = tune()
    n = int(len(lead) * step * rate)
    out = [0.0] * n
    for score, vol, ring in ((lead, 0.42, 0.55), (acc, 0.22, 0.30)):
        k = 0
        while k < len(score):
            if score[k] in (0, OFF):
                k += 1
                continue
            length = 1
            while k + length < len(score) and score[k + length] == 0:
                length += 1
            f, t0, held = 440.0 * 2 ** ((notes[score[k] - 1] - 69) / 12), int(k * step * rate), length * step
            for i in range(int((held + 0.6) * rate)):
                t = i / rate
                env = (0.45 + 0.55 * math.exp(-t / ring)) * (1 if t < held else math.exp(-(t - held) / 0.2))
                if t0 + i < n:
                    out[t0 + i] += (4 * abs((f * t) % 1 - 0.5) - 1) * vol * env
            k += length
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 30000)) for v in out))


# wall textures: a cell of a wall (its number: the face's, plus how far along) shows one
T_FIRE_L, T_FIRE_R, T_WOOD, T_SHELF_A, T_SHELF_B, T_WALL, T_WINDOW, T_DOOR, T_PICTURE, T_SCONCE = range(3, 13)
TEX_NAMES = {T_FIRE_L: "fire_l", T_FIRE_R: "fire_r", T_WOOD: "wood", T_SHELF_A: "shelf_a", T_SHELF_B: "shelf_b",
             T_WALL: "wall", T_WINDOW: "window", T_DOOR: "door", T_PICTURE: "picture", T_SCONCE: "sconce"}
SPR_SLOT = {"tree": 13, "gifts": 14, "armchair": 15, "table": 16, "nutcracker": 17, "chandelier": 0}
ID_W, ID_E, ID_BOX_X, ID_N, ID_S, ID_BOX_Y = 0, 8, (16, 28 - 3), 64, 72, (80, 84)
#   faces across x (a west or east face) are numbered below 64, the others from 64
FEATURES = ((16, T_WOOD), (28, T_WOOD), (2, T_WINDOW), (9, T_WINDOW), (76, T_DOOR), (10, T_PICTURE),
            (65, T_SCONCE), (68, T_SCONCE))
#   and cells 82-86 (the breast's front, the bookcase's) show slots T_FIRE_L + (cell - 82)

# ---------------------------------------------------------------- MCP programs
FMOVE, FADD, FSUB, FSUBR, FMUL, FDIV, FCMP, FMIN, FMAX, FSQRT = 0, 1, 2, 3, 4, 5, 7, 8, 9, 10
FABS, FNEG, FRINT, FRECIP, PEND, VNEXT, VEND = 0x0B, 0x0C, 0x0D, 0x13, 0x19, 0x1A, 0x1E
W_FADD3, W_FSUB3, W_FMUL3, W_FMA, W_FMS, W_VIN, W_VOUT, W_PSKIP = 0x00, 0x01, 0x02, 0x03, 0x04, 0x25, 0x26, 0x28
LT, EQ, GT, UN = 1, 2, 4, 8
NOT_LT, NE = EQ | GT | UN, LT | GT | UN
V_F32, V_U16, V_S16, V_S32 = 0, 3, 4, 5     # VOUT's formats: FP32; x 65536 as u16; an integer s16; x 65536 as s32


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

    def site(self, name):                   # the next entry, by name (a register form that is rewritten)
        self.sites.setdefault(name, []).append(self.n)

    def skip(self, mask):
        self.c.append(["w", W_PSKIP, mask >> 4, mask & 15, 0])
        return self.n - 1

    def land(self, at):
        self.c[at][4] = self.n - at - 1
        assert self.c[at][4] <= 15, "a skip is at most 15 commands"

    def vin(self, v):
        self.w(W_VIN, v, 0, 0)
        self.r(VNEXT, 0)

    def out(self, fmt, reg, at):            # VOUT: Freg into the entry's byte at, in a format
        assert at % 2 == 0 and (fmt not in (V_F32, V_S32) or at % 4 == 0)
        self.w(W_VOUT, fmt, reg, at // 2)

    @staticmethod
    def one(e):
        form, op, d, s, t = e
        if form == "r":
            return bytes([op, d << 4 | s])
        if form == "w":
            return bytes([0x90, op, d << 4 | s, t << 4])
        return bytes([0x80 + op, d << 4]) + struct.pack("<f", t)

    def stream(self):
        return b"".join(self.one(e) for e in self.c)


def fy(mode):
    return FX * PARS[mode]


def prog_init():
    """an entry's 16 words from F0-F15: the constant bytes of the jobs, written once"""
    p = Prog()
    for k in range(16):
        p.out(V_U16, k, 2 * k)
    p.r(VEND, 0)
    p.r(PEND, 0)
    return p


def prog_frame(p, mode):
    """F0 the angle (65,536 a turn), F1, F2 the eye, F3, F10 the walk asked for (forward, to the right)"""
    start = p.n
    p.m(FMUL, 0, 1 / 65536)                 # turns, brought to -1/2 .. 1/2
    p.r(FMOVE, 11, 0)
    p.m(FADD, 11, 0.5)
    p.r(FRINT, 11, 11)
    p.r(FSUB, 0, 11)
    p.m(FMUL, 0, math.pi)                   # half the angle: h, -pi/2 .. pi/2
    p.w(W_FMUL3, 11, 0, 0)                  # h^2
    p.r(FMOVE, 12, 11)                      # sin h: h (1 + h^2 (s3 + h^2 (s5 + ...)))
    p.m(FMUL, 12, -1 / math.factorial(11))
    for k in (9, 7, 5, 3):
        p.m(FADD, 12, (1 if k % 4 == 1 else -1) / math.factorial(k))
        p.r(FMUL, 12, 11)
    p.m(FADD, 12, 1.0)
    p.r(FMUL, 12, 0)
    p.r(FMOVE, 13, 11)                      # cos h: 1 + h^2 (c2 + h^2 (c4 + ...))
    p.m(FMUL, 13, -1 / math.factorial(10))
    for k in (8, 6, 4, 2):
        p.m(FADD, 13, (1 if k % 4 == 0 else -1) / math.factorial(k))
        p.r(FMUL, 13, 11)
    p.m(FADD, 13, 1.0)
    p.w(W_FMUL3, 14, 12, 13)                # sin: 2 sin h cos h
    p.r(FADD, 14, 14)
    p.w(W_FMUL3, 15, 12, 12)                # cos: 1 - 2 sin^2 h
    p.r(FADD, 15, 15)
    p.m(FSUBR, 15, 1.0)
    # the view: its direction (F15, F14), the screen's across it (F12, F13: to the right, KP long)
    p.r(FMOVE, 12, 14)
    p.m(FMUL, 12, -KP)
    p.r(FMOVE, 13, 15)
    p.m(FMUL, 13, KP)
    # entry 0: the eye and the leftmost column's ray in the floor's texels, each with both signs
    for src, k, mu, at in ((1, FLOOR_K, FLOOR_MU, 0), (2, FLOOR_K, FLOOR_MV, 16)):
        p.r(FMOVE, 11, src)
        p.m(FMUL, 11, k)
        p.m(FADD, 11, mu)
        p.out(V_F32, 11, at)
        p.r(FNEG, 11, 11)
        p.out(V_F32, 11, at + 4)
    for plane, dirn, keep, at in ((12, 15, 4, 8), (13, 14, 5, 24)):
        p.r(FMOVE, 11, plane)
        p.m(FMUL, 11, CX0)
        p.r(FADD, 11, dirn)
        p.r(FMOVE, keep, 11)                # (the columns' first ray: F4, F5)
        p.m(FMUL, 11, FLOOR_K)
        p.out(V_F32, 11, at)
        p.r(FNEG, 11, 11)
        p.out(V_F32, 11, at + 4)
    p.r(VEND, 0)
    p.r(FMOVE, 6, 12)                       # a column's step: F6, F7
    p.m(FMUL, 6, 1 / 160)
    p.r(FMOVE, 7, 13)
    p.m(FMUL, 7, 1 / 160)
    # entry 1: a pixel's step along a row at distance 1, in texels: |x|, |y|, one over each, and the
    # slopes y over x and x over y; then the view's direction
    p.m(FMUL, 12, 2 / 320 * FLOOR_K)
    p.r(FABS, 12, 12)
    p.m(FMUL, 13, 2 / 320 * FLOOR_K)
    p.r(FABS, 13, 13)
    p.out(V_F32, 12, 0)
    p.out(V_F32, 13, 4)
    p.r(FRECIP, 11, 12)
    p.out(V_F32, 11, 8)
    p.r(FMUL, 11, 13)
    p.m(FMIN, 11, MAXS)
    p.out(V_F32, 11, 16)
    p.r(FMOVE, 0, 11)                       # (kept: the slope as 16 bits goes into entry 2)
    p.r(FRECIP, 11, 13)
    p.out(V_F32, 11, 12)
    p.r(FMUL, 11, 12)
    p.m(FMIN, 11, MAXS)
    p.out(V_F32, 11, 20)
    p.out(V_F32, 15, 24)
    p.out(V_F32, 14, 28)
    p.r(VEND, 0)
    # entry 2: the walk as two s15.16, and the two slopes as 16 bits
    p.w(W_FMUL3, 12, 3, 15)
    p.w(W_FMS, 12, 10, 14)
    p.m(FMUL, 12, SPEED * 256 / 1e6)
    p.out(V_S32, 12, 0)
    p.w(W_FMUL3, 12, 3, 14)
    p.w(W_FMA, 12, 10, 15)
    p.m(FMUL, 12, SPEED * 256 / 1e6)
    p.out(V_S32, 12, 4)
    p.out(V_U16, 0, 8)
    p.out(V_U16, 11, 10)
    # and how loud the fire is on the right and on the left, 0-15: nearer is louder, and louder on
    # the side it is on
    p.r(FMOVE, 11, 1)
    p.m(FSUBR, 11, FIRE_AT[0])
    p.r(FMOVE, 12, 2)
    p.m(FSUBR, 12, FIRE_AT[1])
    p.w(W_FMUL3, 13, 11, 11)
    p.w(W_FMA, 13, 12, 12)                  # the distance's square: F13
    p.r(FMUL, 11, 14)
    p.r(FMUL, 12, 15)
    p.r(FSUB, 12, 11)                       # how far to the right of the view
    p.r(FSQRT, 11, 13)
    p.m(FMAX, 11, 0.05)
    p.r(FDIV, 12, 11)                       #   as a part of the distance: -1 left, 1 right
    p.m(FMUL, 13, FIRE_K)
    p.m(FADD, 13, 1.0)
    p.r(FRECIP, 13, 13)
    p.m(FMUL, 13, 15.99)
    p.m(FMUL, 12, FIRE_SIDE)
    p.r(FMOVE, 11, 12)
    p.m(FADD, 11, 1 - FIRE_SIDE)
    p.r(FMUL, 11, 13)
    p.out(V_S16, 11, 12)
    p.m(FSUBR, 12, 1 - FIRE_SIDE)
    p.r(FMUL, 12, 13)
    p.out(V_S16, 12, 14)
    p.r(VEND, 0)
    p.r(FMOVE, 8, 1)                        # the eye for the columns and the things: F8, F9
    p.r(FMOVE, 9, 2)
    p.r(PEND, 0)
    return start


def prog_rows(p):
    """a row: its record is the distance d, 1/d, and where on the screen. The row's line through the
    picture, along its longer axis: A the start (in the direction it goes), s texels a pixel; across
    it: B, and the slope the DMA is given. The job starts j pixels left of the screen, so that the
    DMA's count of whole texels falls in step with A's fraction."""
    start = p.n
    p.vin(0)                                # F0 d, F1 1/d, F2 the row's place
    p.r(FMOVE, 10, 0)
    p.m(FMUL, 10, 0.0, "L")
    p.m(FADD, 10, 0.0, "A0")
    p.m(FMUL, 10, 1.0, "SC")                # A
    p.r(FRINT, 11, 10)                      # its whole part: F11
    p.w(W_FSUB3, 12, 10, 11)                # its fraction: F12
    p.r(FMOVE, 13, 0)
    p.m(FMUL, 13, 0.0, "E")
    p.m(FMUL, 13, 1.0, "SC")
    p.m(FMIN, 13, MAXS)                     # s: F13
    p.r(FMOVE, 14, 12)                      # j = the fraction / s, rounded; 1 to 16
    p.r(FMUL, 14, 1)
    p.m(FMUL, 14, 0.0, "IE")
    p.m(FMUL, 14, 1.0, "ISC")
    p.m(FADD, 14, 0.5)
    p.r(FRINT, 14, 14)
    p.m(FMAX, 14, 1.0)
    p.m(FMIN, 14, 16.0)                     # F14
    p.r(FMOVE, 15, 0)                       # B, less the slope times (1 + the fraction)
    p.m(FMUL, 15, 0.0, "LM")
    p.m(FADD, 15, 0.0, "B0")
    p.m(FMUL, 15, 1.0, "SC")
    p.m(FADD, 12, 1.0)
    p.m(FMUL, 12, 0.0, "M")
    p.r(FSUB, 15, 12)
    p.r(FRINT, 12, 15)                      # its whole part: F12; its fraction: F15
    p.r(FSUB, 15, 12)
    # the job. The source's skip rate, 16 bits of s: bytes 2 and 4 (after $82 and $83)
    p.r(FMOVE, 10, 13)
    p.m(FMUL, 10, 256.0)
    p.r(FRINT, 1, 10)
    p.r(FSUB, 10, 1)
    p.m(FADD, 10, 0x83)
    p.m(FMUL, 10, 1 / 256)
    p.out(V_U16, 10, 2)
    p.m(FADD, 1, 0x0B00)
    p.out(V_S16, 1, 4)
    p.m(FMUL, 15, 256.0)                    # the slope's start, its high byte: byte 10
    p.m(FADD, 15, 0x0B00)
    p.out(V_S16, 15, 10)
    p.r(FMOVE, 10, 14)                      # the command and the count, 320 + j: bytes 20, 21 (22 is 1)
    p.m(FMUL, 10, 1 / 256)
    p.m(FADD, 10, 0.0, "CMDW")
    p.out(V_U16, 10, 20)
    p.r(FMOVE, 10, 14)                      # to: the row's place, j pixels back into the guard columns
    p.m(FMUL, 10, 1 / 65536)
    p.r(FSUBR, 10, 2)
    p.m(FCMP, 14, 8.5)
    k = p.skip(LT)
    p.m(FSUB, 10, 1592 / 65536)
    p.land(k)
    p.out(V_U16, 10, 26)
    p.site("SELU")                          # from: the texel (u, v) in the picture's order
    p.r(FMOVE, 10, 11)
    p.m(FMUL, 10, 1.0, "GU")
    p.m(FSUB, 10, 0.0, "CU")
    p.site("SELV")
    p.r(FMOVE, 1, 12)
    p.m(FMUL, 1, 1.0, "GV")
    p.m(FSUB, 1, 0.0, "CV")
    p.r(FMOVE, 3, 10)
    p.m(FMUL, 3, 1 / 8)
    p.r(FRINT, 3, 3)
    p.m(FMUL, 3, 0.0, "KQ")
    p.m(FMUL, 10, 1 / 256)
    p.r(FADD, 10, 3)
    p.m(FMUL, 1, 8 / 256)
    p.r(FADD, 10, 1)
    p.m(FADD, 10, 0.0, "MAPQ")              # the address / 256
    p.r(FRINT, 1, 10)
    p.r(FSUB, 10, 1)
    p.m(FADD, 10, 1 / 65536)
    p.out(V_U16, 10, 22)                    # the count's high byte (1) and the address's low
    p.out(V_S16, 1, 24)
    p.r(VEND, 0)
    p.r(PEND, 0)
    return start


def prog_cols(p, mode):
    """a column. F4, F5 its ray (each pass moves it on by F6, F7), F8, F9 the eye; its record: where
    in the frame buffer the column's middle is. The distances are along the view, as the ray is
    not of length 1: no fish-eye to take out."""
    start = p.n
    p.vin(0)                                # F0 the column's place
    p.r(FRECIP, 10, 4)
    p.r(FRECIP, 11, 5)
    p.r(FNEG, 12, 8)                        # the room's west and east walls: the farther is ahead
    p.r(FMUL, 12, 10)
    p.r(FMOVE, 13, 8)
    p.m(FSUBR, 13, RW)
    p.r(FMUL, 13, 10)
    p.m(FMOVE, 15, ID_E)
    p.r(FCMP, 12, 13)
    k = p.skip(LT | EQ | UN)
    p.r(FMOVE, 13, 12)
    p.m(FMOVE, 15, ID_W)
    p.land(k)
    p.r(FNEG, 12, 9)                        # north and south
    p.r(FMUL, 12, 11)
    p.r(FMOVE, 14, 9)
    p.m(FSUBR, 14, RH)
    p.r(FMUL, 14, 11)
    p.m(FMOVE, 1, ID_S)
    p.r(FCMP, 12, 14)
    k = p.skip(LT | EQ | UN)
    p.r(FMOVE, 14, 12)
    p.m(FMOVE, 1, ID_N)
    p.land(k)
    p.r(FMOVE, 12, 13)                      # the nearer of the two: F12, its face F15
    p.r(FCMP, 14, 12)
    k = p.skip(NOT_LT)
    p.r(FMOVE, 12, 14)
    p.r(FMOVE, 15, 1)
    p.land(k)
    for b, (x0, x1, y0, y1) in enumerate(BOXES):    # a box: the ray is inside both pairs of faces from
        p.r(FMOVE, 1, 8)                            #   the later entry to the earlier exit
        p.m(FSUBR, 1, x0)
        p.r(FMUL, 1, 10)
        p.r(FMOVE, 2, 8)
        p.m(FSUBR, 2, x1)
        p.r(FMUL, 2, 10)
        p.r(FMOVE, 3, 1)
        p.r(FMIN, 3, 2)
        p.r(FMAX, 1, 2)
        p.r(FMOVE, 2, 9)
        p.m(FSUBR, 2, y0)
        p.r(FMUL, 2, 11)
        p.r(FMOVE, 13, 9)
        p.m(FSUBR, 13, y1)
        p.r(FMUL, 13, 11)
        p.r(FMOVE, 14, 2)
        p.r(FMIN, 14, 13)
        p.r(FMAX, 2, 13)
        p.r(FMIN, 1, 2)
        p.r(FMIN, 1, 12)
        p.r(FMOVE, 13, 3)
        p.r(FMAX, 13, 14)
        p.m(FMAX, 13, 0.0)
        p.r(FCMP, 13, 1)
        k = p.skip(NOT_LT)
        p.r(FMOVE, 12, 13)
        p.m(FMOVE, 15, ID_BOX_X[b])
        p.r(FCMP, 3, 14)
        j = p.skip(GT | EQ | UN)
        p.m(FMOVE, 15, ID_BOX_Y[b])
        p.land(j)
        p.land(k)
    p.r(FRECIP, 3, 12)                      # (started early: the divider takes its time)
    p.r(FMOVE, 1, 9)                        # how far along the face: y on a face across x,
    p.w(W_FMA, 1, 12, 5)
    p.m(FCMP, 15, 64.0)
    k = p.skip(LT)
    p.r(FMOVE, 1, 8)                        #   x on the others
    p.w(W_FMA, 1, 12, 4)
    p.land(k)
    p.r(FRINT, 2, 1)
    p.r(FADD, 15, 2)                        # the cell
    p.r(FSUB, 1, 2)                         # and where across it, 0 to 1
    p.m(FMOVE, 2, SLOTS[T_WALL] / 256)      # its texture: the wallpaper, unless
    p.m(FCMP, 15, 81.5)
    k = p.skip(LT)
    p.r(FMOVE, 2, 15)
    p.m(FMUL, 2, 16.0)
    p.m(FADD, 2, SLOTS[T_FIRE_L] / 256 - 82 * 16)
    p.land(k)
    for cell, tex in FEATURES:
        p.m(FCMP, 15, float(cell))
        k = p.skip(NE)
        p.m(FMOVE, 2, SLOTS[tex] / 256)
        p.land(k)
    p.m(FMUL, 1, 64.0)                      # the texture's column
    p.r(FRINT, 1, 1)
    p.m(FMUL, 1, 0.25)
    p.r(FADD, 2, 1)
    p.r(FMOVE, 13, 3)                       # n: half the wall's height in rows, 1 to 100
    p.m(FMUL, 13, fy(mode) / 2)
    p.r(FRINT, 13, 13)
    p.m(FMIN, 13, 100.0)
    p.m(FMAX, 13, 1.0)
    p.r(FMOVE, 14, 12)                      # e: texels a row, as the DMA will step: 8.8, the nearest (so
    p.m(FMUL, 14, 63.5 / fy(mode) * 256)    #   the texture's middle is at the screen's, whatever is lost;
    p.m(FADD, 14, 0.5)                      #   63.5, not 64, keeps the last row inside the texture)
    p.r(FRINT, 14, 14)
    p.m(FMUL, 14, 1 / 256)
    p.r(FMOVE, 10, 13)                      # the top row's texel: 32 - (n - 1/2) e
    p.m(FSUB, 10, 0.5)
    p.r(FMUL, 10, 14)
    p.m(FSUBR, 10, 32.0)
    p.m(FMAX, 10, 0.0)
    p.r(FRINT, 3, 10)
    p.w(W_FSUB3, 11, 10, 3)                 # its fraction is the source's first step: byte 8 (after $91)
    p.m(FMUL, 11, 256.0)
    p.m(FADD, 11, 0x0B00)
    p.out(V_S16, 11, 8)
    p.m(FMUL, 3, 1 / 256)
    p.r(FADD, 2, 3)                         # from: the address / 256
    p.r(FRINT, 10, 2)
    p.r(FSUB, 2, 10)
    p.out(V_U16, 2, 22)
    p.out(V_S16, 10, 24)
    p.r(FRINT, 10, 14)                      # the source's step, 8.8: bytes 2 and 4
    p.r(FSUB, 14, 10)
    p.m(FADD, 14, 0x83)
    p.m(FMUL, 14, 1 / 256)
    p.out(V_U16, 14, 2)
    p.m(FADD, 10, 0x0B00)
    p.out(V_S16, 10, 4)
    p.r(FMOVE, 10, 13)                      # the command (4) and the count, 2 n
    p.m(FMUL, 10, 512 / 65536)
    p.m(FADD, 10, 4 / 65536)
    p.out(V_U16, 10, 20)
    p.m(FMUL, 13, 8 / 65536)                # to: n rows above the middle
    p.r(FSUBR, 13, 0)
    p.out(V_U16, 13, 26)
    p.m(FMUL, 12, 256.0)                    # how far the wall is, for the things: 8.8
    p.m(FMIN, 12, 32767.0)
    p.out(V_S16, 12, 30)
    p.r(VEND, 0)
    p.r(FADD, 4, 6)
    p.r(FADD, 5, 7)
    p.r(PEND, 0)
    return start


def prog_things(p):
    """a thing: two records (x, y, half its width in pixels at distance 1; its height and its foot's
    drop below the middle likewise, its picture's address / 256). Two entries: F4-F11 for its
    columns' program; then for the CPU how many columns, the first one's record, how far."""
    start = p.n
    p.vin(0)
    p.vin(1)
    p.r(FSUB, 0, 8)
    p.r(FSUB, 1, 9)
    p.r(FMOVE, 10, 0)                       # how far along the view: F10
    p.m(FMUL, 10, 0.0, "DIRX")
    p.r(FMOVE, 11, 1)
    p.m(FMUL, 11, 0.0, "DIRY")
    p.r(FADD, 10, 11)
    p.r(FMOVE, 11, 1)                       # and to the right of it: F11
    p.m(FMUL, 11, 0.0, "DIRX")
    p.r(FMOVE, 12, 0)
    p.m(FMUL, 12, 0.0, "DIRY")
    p.r(FSUB, 11, 12)
    p.r(FMOVE, 12, 10)
    p.m(FMAX, 10, 0.05)
    p.r(FRECIP, 13, 10)
    p.r(FMUL, 11, 13)                       # its middle on the screen, and half its width
    p.m(FMUL, 11, FX)
    p.m(FADD, 11, 160.0)
    p.r(FMUL, 2, 13)
    p.w(W_FSUB3, 14, 11, 2)                 # its left edge: F14
    p.r(FADD, 11, 2)
    p.r(FMOVE, 15, 14)                      # the first column: F15
    p.m(FADD, 15, 0.5)
    p.r(FRINT, 15, 15)
    p.m(FMAX, 15, 0.0)
    p.m(FMIN, 15, 320.0)
    p.m(FADD, 11, 0.5)                      # how many: F11
    p.r(FRINT, 11, 11)
    p.m(FMAX, 11, 0.0)
    p.m(FMIN, 11, 320.0)
    p.r(FSUB, 11, 15)
    p.m(FMAX, 11, 0.0)
    p.m(FCMP, 12, ZNEAR)
    k = p.skip(GT | EQ)
    p.m(FMOVE, 11, 0.0)
    p.land(k)
    p.r(FRECIP, 0, 2)                       # the picture's columns a pixel: F0
    p.m(FMUL, 0, 32.0)
    p.r(FMOVE, 1, 15)                       # the first column's place in the picture
    p.m(FADD, 1, 0.5)
    p.r(FSUB, 1, 14)
    p.r(FMUL, 1, 0)
    p.out(V_F32, 1, 0)
    p.out(V_F32, 0, 4)
    p.r(FMOVE, 1, 12)                       # how far, as the walls' distances are: 8.8
    p.m(FMUL, 1, 256.0)
    p.m(FMIN, 1, 32767.0)
    p.out(V_F32, 1, 8)
    p.r(FMUL, 4, 13)                        # its height in rows: F4; its top: F0
    p.r(FMUL, 5, 13)
    p.m(FADD, 5, 100.0)
    p.w(W_FSUB3, 0, 5, 4)
    p.r(FMOVE, 2, 0)                        # the first row: F2
    p.m(FADD, 2, 0.5)
    p.r(FRINT, 2, 2)
    p.m(FMAX, 2, 0.0)
    p.m(FMIN, 2, 200.0)
    p.m(FADD, 5, 0.5)                       # how many: F5
    p.r(FRINT, 5, 5)
    p.m(FMAX, 5, 0.0)
    p.m(FMIN, 5, 200.0)
    p.r(FSUB, 5, 2)
    p.m(FCMP, 5, 0.5)
    k = p.skip(GT)
    p.m(FMOVE, 11, 0.0)
    p.land(k)
    p.m(FMAX, 5, 1.0)
    p.r(FRECIP, 4, 4)                       # texels a row: F4
    p.m(FMUL, 4, 64.0)
    p.r(FRINT, 14, 4)                       # the source's step, as in a wall's job
    p.w(W_FSUB3, 7, 4, 14)
    p.m(FADD, 7, 0x83)
    p.m(FMUL, 7, 1 / 256)
    p.out(V_F32, 7, 12)
    p.m(FADD, 14, 0x0B00)
    p.out(V_F32, 14, 16)
    p.r(FMOVE, 7, 5)                        # the command and the count
    p.m(FMUL, 7, 256 / 65536)
    p.m(FADD, 7, 4 / 65536)
    p.out(V_F32, 7, 20)
    p.r(FMOVE, 7, 2)                        # the first row's texel, onto the picture's address
    p.m(FADD, 7, 0.5)
    p.r(FSUB, 7, 0)
    p.r(FMUL, 7, 4)
    p.r(FRINT, 7, 7)
    p.m(FMAX, 7, 0.0)
    p.m(FMIN, 7, 63.0)
    p.m(FMUL, 7, 1 / 256)
    p.r(FADD, 7, 6)
    p.out(V_F32, 7, 24)
    p.m(FMUL, 2, 8 / 65536)                 # the first row in the frame buffer
    p.out(V_F32, 2, 28)
    p.r(VEND, 0)
    p.out(V_S16, 11, 0)
    p.m(FMUL, 15, 8.0)
    p.m(FADD, 15, float(SREC_AT))
    p.out(V_S16, 15, 2)
    p.out(V_S16, 1, 4)
    p.r(VEND, 0)
    p.r(PEND, 0)
    return start


def prog_thing(p):
    """a column of a thing: F4 where in its picture (F5 on, a pass), F6 how far it is, F7-F9 the
    job's words that are the same for all its columns, F10 the picture's address / 256 at its first
    row, F11 that row in the frame buffer. Its record: the column's place, and how far the wall is."""
    start = p.n
    p.vin(0)                                # F0, F1 the column's place (8 F0 + F1), F2 the wall
    p.out(V_U16, 7, 2)
    p.out(V_S16, 8, 4)
    p.out(V_U16, 9, 20)
    p.r(FRINT, 12, 4)
    p.m(FMIN, 12, 63.0)
    p.m(FMAX, 12, 0.0)
    p.r(FADD, 4, 5)
    p.m(FMUL, 12, 0.25)
    p.r(FADD, 12, 10)
    p.r(FRINT, 13, 12)
    p.r(FSUB, 12, 13)
    p.out(V_U16, 12, 22)
    p.out(V_S16, 13, 24)
    p.m(FMUL, 0, 8 / 65536)
    p.m(FMUL, 1, 1 / 65536)
    p.r(FADD, 0, 1)
    p.r(FADD, 0, 11)
    p.out(V_U16, 0, 26)
    p.r(FCMP, 2, 6)                         # the entry counts only if the wall is farther
    k = p.skip(LT | EQ | UN)
    p.r(VEND, 0)
    p.land(k)
    p.r(PEND, 0)
    return start


# the records (the vertex array)
COLREC_AT = 0
OBJREC_AT = 320 * 12
ROWREC_AT = OBJREC_AT + NOBJ * 24
SREC_AT = ROWREC_AT + 2 * NROW * 12
assert SREC_AT % 4 == 0 and SREC_AT + 320 * 8 <= 16384


def programs(mode):
    p = Prog()
    at = {"FRAME": prog_frame(p, mode), "ROWS": prog_rows(p), "COLS": prog_cols(p, mode), "THINGS": prog_things(p),
          "THING": prog_thing(p)}
    assert p.n <= 512, f"program memory has 512 entries, not {p.n}"
    return p, at


def records(mode):
    """the vertex array, and the things' column records (kept in memory: the walls' distances go
    into them every frame)"""
    f = fy(mode)
    v = bytearray()
    for x in range(320):
        v += struct.pack("<3f", ((x >> 3) * 1600 + (x & 7) + 800) / 65536, 0.0, 0.0)
    for name, x, y, w, h, foot in THINGS:
        v += struct.pack("<3f", x, y, w / 2 * FX)
        v += struct.pack("<3f", h * f, (0.5 - foot) * f, SLOTS[SPR_SLOT[name]] / 256)
    for ceiling in (False, True):
        for k in range(NROW):
            y = ROW0 + k
            d = 0.5 * f / (y - 99.5)
            v += struct.pack("<3f", d, 1 / d, (65536 + 8 * (199 - y if ceiling else y) - 1592) / 65536)
    assert len(v) == SREC_AT
    s = bytearray()
    for x in range(320):
        s += struct.pack("<4h", (x >> 3) * 200, x & 7, 0, 0)
    return bytes(v), bytes(s)


# ---------------------------------------------------------------- the jobs' constant bytes
def words(b):
    """32 bytes as the 16 FP32 that the init program's VOUTs make them from"""
    assert len(b) == 32
    return b"".join(struct.pack("<f", (b[k] | b[k + 1] << 8) / 65536) for k in range(0, 32, 2))


PAD = 0x0B                                  # (an option without a value: F018B, which the list is anyway)
T_ROW = bytes([PAD, 0x82, 0, 0x83, 0, PAD, PAD, 0x9D, 0, 0x9E, 0] + [PAD] * 8 + [0] + [4] + [0] * 11)
T_COL = bytes([PAD, 0x82, 0, 0x83, 0, PAD, PAD, 0x91, 0] + [PAD] * 10 + [0] + [4] + [0] * 11)


def header(size, opts, cmd=4):
    """a job that copies one byte nowhere, for the options it carries"""
    b = bytes([PAD]) + bytes(opts)
    assert len(b) + 13 <= size
    b += bytes([PAD] * (size - 13 - len(b))) + b"\0"
    return b + struct.pack("<BHHBHBBH", cmd, 1, DUMMY & 0xFFFF, DUMMY >> 16, DUMMY & 0xFFFF, DUMMY >> 16, 0, 0)


def hdr_floor(octant):
    """before the floor's rows: both line modes. To: along x, a column of characters 1,600 bytes on.
    From: the picture's order is the same, a column of cards 8 x its height on; the longer axis,
    the direction across it and the scaling by this octant of the view; the slope's two bytes are
    written in every frame."""
    o = OCT[octant]
    mode = 0x80 | 0x10 | (0x40 if o["major"] == "v" else 0) | (0x20 if o["minor_neg"] else 0)
    k = 8 * FLOOR_H - 8
    return header(HDR_ROW, [0x80, 0, 0x81, 0, 0x87, 1592 & 255, 0x88, 1592 >> 8, 0x8F, 0x80, 0x97, k & 255, 0x98, k >> 8,
                            0x99, 0, 0x9A, 0, 0x9B, 0, 0x9C, 0, 0x9F, mode])


SLOPE_AT = 1 + 19                           # the slope's low byte in hdr_floor (its high byte two on)


def hdr_ceiling():
    k = 8 * CEIL_H - 8
    return header(HDR_ROW, [0x97, k & 255, 0x98, k >> 8])


def octants():
    """for each eighth of a turn of the view: which of the picture's axes a row's line is longer
    along, and which way it goes along each"""
    out = []
    for k in range(8):
        su = -1 if k < 4 else 1             # a row goes to the right: (-sin, cos) of the angle
        sv = 1 if k in (0, 1, 6, 7) else -1
        if k in (1, 2, 5, 6):
            out.append({"major": "u", "smaj": su, "smin": sv, "minor_neg": sv < 0})
        else:
            out.append({"major": "v", "smaj": sv, "smin": su, "minor_neg": su < 0})
    return out


OCT = octants()

# the frame program's results (the entry's bytes): the things each row constant is taken from
SLOT = {"PU": 0, "-PU": 4, "LU": 8, "-LU": 12, "PV": 16, "-PV": 20, "LV": 24, "-LV": 28,
        "EU": 32, "EV": 36, "IEU": 40, "IEV": 44, "MUV": 48, "MVU": 52, "DIRX": 56, "DIRY": 60,
        "WALK": 64, "SUV": 72, "SVU": 74, "FIRE": 76}


# ---------------------------------------------------------------- DMA lists
class Lst:
    """a chained list of enhanced (F018B) jobs; an option is written when it changes"""

    def __init__(self):
        self.b, self.opt, self.last = bytearray(), {0x80: 0, 0x81: 0, 0x83: 1, 0x85: 1}, None

    def job(self, op, n, src, dst, sstep=1, dstep=1, shold=False, dhold=False):
        assert 0 < n < 65536
        self.b.append(0x0B)
        for o, v in ((0x80, src >> 20 if op != 3 else self.opt[0x80]), (0x81, dst >> 20), (0x83, sstep), (0x85, dstep)):
            if self.opt[o] != v:
                self.b += bytes([o, v])
                self.opt[o] = v
        self.b.append(0)
        self.last = len(self.b)
        self.b += struct.pack("<BHHBHBBH", op | 4, n, src & 0xFFFF, (src >> 16) & 15 if op != 3 else 0,
                              dst & 0xFFFF, (dst >> 16) & 15, (2 if shold else 0) | (8 if dhold else 0), 0)

    def copy(self, n, src, dst, **kw):
        self.job(0, n, src, dst, **kw)

    def fill(self, n, value, dst, **kw):
        self.job(3, n, value, dst, **kw)

    def end(self):
        self.b[self.last] &= ~4
        return bytes(self.b)


class Data:
    """constant bytes the lists copy from (room_data.bin has them after the walk's 8 bytes)"""

    def __init__(self):
        self.b, self.pool = bytearray(), {}

    def const(self, b):
        b = bytes(b)
        if b not in self.pool:
            self.pool[b] = POOL_AT + len(self.b)
            self.b += b
        return self.pool[b]


def build(mode):
    """everything of one video mode: the programs, the records, and room_data.bin (the same for both
    modes: its lists name entries of the programs, which are in the same places)"""
    p, at = programs(mode)
    d = Data()
    c = d.const
    WIN = MCP + 0x800
    MPPTR, MPLOAD, MPLOADRST, VINPTR, VBANK = MCP + 0x10C, MCP + 0x128, MCP + 0x12C, MCP + 4, MCP + 0x0E

    def vbank(l, b):
        l.copy(1, c([b]), VBANK)

    def patch_cmd(l, entry, cmd):           # a whole command over an entry
        l.copy(2, c(struct.pack("<H", entry)), MPPTR)
        l.copy(len(cmd), c(cmd), MPLOAD, dhold=True)

    def patch_const(l, name, value):        # a constant, wherever the programs have it
        for entry in p.sites[name]:
            e = p.c[entry][:]
            e[4] = value
            patch_cmd(l, entry, Prog.one(e))

    def patch_from(l, name, slot):          # the same from the frame program's results
        for entry in p.sites[name]:
            l.copy(2, c(struct.pack("<H", entry)), MPPTR)
            l.copy(2, c(Prog.one(p.c[entry])[:2]), MPLOAD, dhold=True)
            l.copy(4, WIN + E_FRAME % 64 * 32 + SLOT[slot], MPLOAD, dhold=True)

    def patch_map(l, sc, h, where):
        patch_const(l, "SC", sc)
        patch_const(l, "ISC", 1 / sc)
        patch_const(l, "KQ", (8 * h - 8) / 256)
        patch_const(l, "MAPQ", where / 256)

    lists = {}
    for k, o in enumerate(OCT):             # after the frame program, by the view's octant
        l = Lst()
        l.copy(1, c([0]), MPLOADRST)
        vbank(l, E_FRAME // 64)
        mj, mn = ("U", "V") if o["major"] == "u" else ("V", "U")
        sg = lambda s: "" if s > 0 else "-"
        patch_from(l, "A0", sg(o["smaj"]) + "P" + mj)
        patch_from(l, "L", sg(o["smaj"]) + "L" + mj)
        patch_from(l, "E", "E" + mj)
        patch_from(l, "IE", "IE" + mj)
        patch_from(l, "B0", sg(o["smin"]) + "P" + mn)
        patch_from(l, "LM", sg(o["smin"]) + "L" + mn)
        patch_from(l, "M", "M" + mj + mn)
        su, sv = (o["smaj"], o["smin"]) if o["major"] == "u" else (o["smin"], o["smaj"])
        patch_cmd(l, p.sites["SELU"][0], bytes([FMOVE, 10 << 4 | (11 if o["major"] == "u" else 12)]))
        patch_cmd(l, p.sites["SELV"][0], bytes([FMOVE, 1 << 4 | (12 if o["major"] == "u" else 11)]))
        patch_const(l, "GU", su)
        patch_const(l, "CU", (1 + su) / 2 if o["major"] == "u" else (1 - su) / 2)
        patch_const(l, "GV", sv)
        patch_const(l, "CV", (1 + sv) / 2 if o["major"] == "v" else (1 - sv) / 2)
        patch_const(l, "CMDW", ((0x14 if o["smaj"] < 0 else 0x04) + 64 * 256) / 65536)
        patch_map(l, 1.0, FLOOR_H, FLOOR_AT)
        patch_from(l, "DIRX", "DIRX")
        patch_from(l, "DIRY", "DIRY")
        l.copy(HDR_ROW, c(hdr_floor(k)), LROW)
        s = SLOT["SUV" if o["major"] == "u" else "SVU"]
        l.copy(1, WIN + E_FRAME % 64 * 32 + s, LROW + SLOPE_AT)
        l.copy(1, WIN + E_FRAME % 64 * 32 + s + 1, LROW + SLOPE_AT + 2)
        l.copy(8, WIN + E_FRAME % 64 * 32 + SLOT["WALK"], DATA_AT)
        l.copy(4, WIN + E_FRAME % 64 * 32 + SLOT["FIRE"], FIREV)
        lists[f"FRAME{k}"] = l.end()
    l = Lst()
    l.copy(1, c([0]), MPLOADRST)
    patch_map(l, 0.5, CEIL_H, CEIL_AT)
    lists["CEIL"] = l.end()

    def window(l, first, count, to):        # entries of the result buffer into memory
        while count:
            n = min(count, 64 - first % 64)
            vbank(l, first // 64)
            l.copy(n * 32, WIN + first % 64 * 32, to)
            first, count, to = first + n, count - n, to + n * 32

    for back in (0, 1):
        bank = FB[back] >> 16
        l = Lst()
        window(l, E_ROWS, NROW, LROW + HDR_ROW)
        window(l, E_ROWS + NROW, NROW, LROWC + HDR_ROW)
        l.fill(NROW, bank - 1, LROW + HDR_ROW + 28, dstep=32)
        l.fill(NROW, bank - 1, LROWC + HDR_ROW + 28, dstep=32)
        lists[f"ROWS{back}"] = l.end()
        l = Lst()
        window(l, E_COLS, 320, LCOL + HDR)
        l.fill(320, bank, LCOL + HDR + 28, dstep=32)
        l.copy(320, LCOL + HDR + 30, SRECIMG + 4, sstep=32, dstep=8)
        l.copy(320, LCOL + HDR + 31, SRECIMG + 5, sstep=32, dstep=8)
        l.copy(2, c(struct.pack("<H", SREC_AT)), VINPTR)
        l.copy(320 * 8, SRECIMG, MCP, dhold=True)
        vbank(l, E_OBJ // 64)
        for k in range(NOBJ):
            l.copy(6, WIN + 64 * k + 32, OBJT + 8 * k)
        lists[f"COLS{back}"] = l.end()
        first = E_SPR                       # the things' jobs, a bank of the result window at a time
        for b in range(SPR_BANKS):
            n = 64 - first % 64
            to = LSPR + HDR + (first - E_SPR) * 32
            l = Lst()
            window(l, first, n, to)
            l.fill(n, bank, to + 28, dstep=32)
            lists[f"SPR{back}{b}"] = l.end()
            first += n
    l = Lst()                               # a thing's eight numbers into F4-F11 (the CPU writes which thing's)
    vbank(l, 8)
    l.copy(32, WIN, MCP + 0x410)
    lists["LOAD"] = l.end()
    load_src = len(lists["LOAD"]) - 9       # (the source's address in that job)

    stage_init = prog_init().stream()
    stage_prog = p.stream()
    v, s = records(mode)
    stage = stage_init + stage_prog + v + s
    l = Lst()
    l.copy(1, c([0]), MPLOADRST)
    l.copy(2, c(struct.pack("<H", 0)), MPPTR)
    l.copy(len(stage_init), STAGE, MPLOAD, dhold=True)
    lists["INIT"] = l.end()
    for name, t in (("TROW", T_ROW), ("TCOL", T_COL)):
        l = Lst()
        l.copy(64, c(words(t)), MCP + 0x400)
        lists[name] = l.end()
    l = Lst()
    l.copy(1, c([0]), MPLOADRST)
    l.copy(2, c(struct.pack("<H", 0)), MPPTR)
    l.copy(len(stage_prog), STAGE + len(stage_init), MPLOAD, dhold=True)
    l.copy(2, c(struct.pack("<H", 0)), VINPTR)
    l.copy(len(v), STAGE + len(stage_init) + len(stage_prog), MCP, dhold=True)
    l.copy(len(s), STAGE + len(stage_init) + len(stage_prog) + len(v), SRECIMG)
    l.copy(HDR_ROW, c(hdr_ceiling()), LROWC)
    end = header(HDR, [], cmd=0)
    l.copy(HDR, c(end), LROWC + HDR_ROW + NROW * 32)
    l.copy(HDR, c(header(HDR, [0x80, 0, 0x81, 0, 0x84, 0, 0x85, 8])), LCOL)
    l.copy(HDR, c(end), LCOL + HDR + 320 * 32)
    l.copy(HDR, c(header(HDR, [0x80, 0, 0x81, 0, 0x84, 0, 0x85, 8, 0x86, 0, 0x07])), LSPR)
    lists["MAIN"] = l.end()

    return p, at, lists, d, stage, load_src


def layout(mode, extra):
    """room_data.bin for a mode (the same bytes for both), and where its pieces are"""
    p, at, lists, d, stage, load_src = build(mode)
    assert FIREV == OBJT + 8 * NOBJ
    b = bytearray(POOL_AT - DATA_AT) + d.b
    where = {}
    for name, l in list(lists.items()) + list(extra.items()):
        where[name] = DATA_AT + len(b)
        b += l
    return p, at, where, bytes(b), stage, load_src


# ---------------------------------------------------------------- the host's MCP and DMA
INF = math.inf


def down32(x):
    """x as the FP32 at or below it (the MCP rounds toward -infinity here)"""
    if x != x or x in (INF, -INF) or x == 0:
        return x
    try:
        f = struct.unpack("<f", struct.pack("<f", x))[0]
    except OverflowError:
        return INF if x > 0 else -INF
    if f > x:
        (b,) = struct.unpack("<I", struct.pack("<f", f))
        b = b - 1 if f > 0 else b + 1 if f < 0 else 0x80000001
        f = struct.unpack("<f", struct.pack("<I", b))[0]
    return f


def fmul(a, b):
    if (a == 0 and abs(b) == INF) or (b == 0 and abs(a) == INF):
        return math.nan
    return down32(a * b)


def frecip(a):
    if a == 0:
        return math.copysign(INF, a)
    return down32(1.0 / a) if abs(a) != INF else math.copysign(0.0, a)


def fmin(a, b):
    return b if a != a else a if b != b else min(a, b)


def fmax(a, b):
    return b if a != a else a if b != b else max(a, b)


def to_int(v, lo, hi):
    return 0 if v != v else max(lo, min(hi, math.floor(v))) if abs(v) != INF else (hi if v > 0 else lo)


class Machine:
    """enough of the MEGA65 to run a frame's programs and lists: a megabyte of memory, the MCP, and
    the DMA with its line mode as the core's VHDL has it"""

    def __init__(self):
        self.ram = bytearray(0x100000)
        self.f = [0.0] * 16
        self.cmds = [["r", PEND, 0, 0, 0] for _ in range(512)]
        self.vin, self.vout = bytearray(16384), bytearray(32768)
        self.vinptr = self.vinidx = self.vtxidx = self.vbank = self.mpptr = 0
        self.vfmt = 1
        self.load, self.mem = bytearray(), [0, 0, 0]
        self.ran = 0                        # commands the programs have run

    # -- memory as the DMA sees it
    def rd(self, a):
        if a < 0x100000:
            return self.ram[a]
        assert MCP + 0x800 <= a < MCP + 0x1000, hex(a)
        return self.vout[self.vbank * 2048 + a - MCP - 0x800]

    def wr(self, a, v):
        if a < 0x100000:
            self.ram[a] = v
            return
        a -= MCP
        if a < 4:
            self.vin[self.vinptr] = v
            self.vinptr = (self.vinptr + 1) & 16383
        elif a == 4:
            self.vinptr = self.vinptr & 0x3F00 | v
        elif a == 5:
            self.vinptr = self.vinptr & 0xFF | (v & 0x3F) << 8
        elif a == 6:
            self.vinidx = self.vinidx & 0x3F00 | v & 0xFC
        elif a == 7:
            self.vinidx = self.vinidx & 0xFF | (v & 0x3F) << 8
        elif a == 8:
            self.vfmt = v & 31
        elif a == 0x0C:
            self.vtxidx = self.vtxidx & 0x300 | v
        elif a == 0x0D:
            self.vtxidx = self.vtxidx & 0xFF | (v & 3) << 8
        elif a == 0x0E:
            self.vbank = v & 15
        elif a == 0x10C:
            self.mpptr = self.mpptr & 0x100 | v
        elif a == 0x10D:
            self.mpptr = self.mpptr & 0xFF | (v & 1) << 8
        elif a == 0x12C:
            self.load = bytearray()
        elif 0x128 <= a < 0x12C:
            self.load.append(v)
            b = self.load
            n = 2 if b[0] < 0x80 else 6 if b[0] < 0x90 else 4
            if len(b) == n:
                if b[0] < 0x80:
                    e = ["r", b[0], b[1] >> 4, b[1] & 15, 0]
                elif b[0] < 0x90:
                    e = ["m", b[0] - 0x80, b[1] >> 4, 0, struct.unpack_from("<f", b, 2)[0]]
                else:
                    e = ["w", b[1], b[2] >> 4, b[2] & 15, b[3] >> 4]
                self.cmds[self.mpptr] = e
                self.mpptr = (self.mpptr + 1) & 511
                self.load = bytearray()
        elif 0x400 <= a < 0x800:
            k = a & 3
            if k < 3:
                self.mem[k] = v
            else:
                self.memform((a - 0x400) >> 6, (a >> 2) & 15, bytes(self.mem) + bytes([v]))
        else:
            raise ValueError(hex(a + MCP))

    def memform(self, m, d, b):
        if m == 0:
            self.f[d] = struct.unpack("<f", b)[0]
        elif m == 12:
            self.f[d] = down32(float(struct.unpack("<i", b)[0]))
        elif m == 13:
            self.f[d] = down32(struct.unpack("<i", b)[0] / 65536)
        elif m == 14:
            v = struct.unpack("<I", b)[0]
            self.prun(v & 511, v >> 16 or 65536)
        else:
            raise ValueError(m)

    # -- the DMA
    def dma(self, at):
        o = {0x80: 0, 0x81: 0, 0x82: 0, 0x83: 1, 0x84: 0, 0x85: 1, 0x86: 0, 0x87: 0, 0x88: 0, 0x89: 0, 0x8A: 0,
             0x8B: 0, 0x8C: 0, 0x8F: 0, 0x91: 0, 0x92: 0, 0x97: 0, 0x98: 0, 0x99: 0, 0x9A: 0, 0x9B: 0, 0x9C: 0, 0x9F: 0}
        frac = {0x8D: 0, 0x9D: 0}           # the two slope accumulators, 17 bits
        transparent = False
        jobs = bytes_done = 0
        rd, wr = self.rd, self.wr
        while True:
            given = set()
            while True:
                k = rd(at)
                at += 1
                if not k:
                    break
                if k & 0x80:
                    v = rd(at)
                    at += 1
                    given.add(k)
                    if k in (0x8D, 0x9D):
                        frac[k] = frac[k] & 0x1FF00 | v
                    elif k in (0x8E, 0x9E):
                        frac[k - 1] = frac[k - 1] & 0x100FF | v << 8
                    else:
                        assert k in o, hex(k)
                        o[k] = v
                elif k == 6:
                    transparent = False
                elif k == 7:
                    transparent = True
                else:
                    assert k in (0x0A, 0x0B), hex(k)
            cmd, n, src, sb, dst, db, sub, _ = struct.unpack("<BHHBHBBH", bytes(rd(at + i) for i in range(12)))
            at += 12
            assert sb < 16 and db < 16
            n = n or 65536
            chan = []
            for which, mb, addr, sub_at, lo, hi, hold, back in (
                    (0x90, o[0x80], sb << 16 | src, 0x91, 0x82, 0x83, sub & 2, cmd & 16),
                    (0x80, o[0x81], db << 16 | dst, 0x92, 0x84, 0x85, sub & 8, cmd & 32)):
                line = o[which + 0x0F]
                ch = {"a": (mb << 20 | addr) << 8 | o[sub_at], "skip": o[hi] << 8 | o[lo], "hold": hold, "back": back,
                      "line": line, "x8": (o[which + 8] << 8 | o[which + 7]) << 8, "y8": (o[which + 10] << 8 | o[which + 9]) << 8,
                      "slope": o[which + 12] << 8 | o[which + 11], "f": which + 0x0D, "acc": 0x10000,
                      "set": lo in given or hi in given, "toggle": 0}
                if line & 0x80:
                    ch["toggle"] = frac[ch["f"]] >> 16
                    frac[ch["f"]] = (frac[ch["f"]] + ch["slope"]) & 0x1FFFF
                chan.append(ch)
            s, d = chan

            def step(ch):
                if not ch["line"] & 0x80:
                    if not ch["hold"]:
                        ch["a"] += -ch["skip"] if ch["back"] else ch["skip"]
                    return
                if ch["set"] and ch["skip"] and ch["line"] & 0x10:
                    ch["acc"] += ch["skip"]
                else:
                    ch["acc"] = 0x10000
                major = ch["acc"] >= 0x10000
                seen = frac[ch["f"]] >> 16
                if major:
                    frac[ch["f"]] = (frac[ch["f"]] + ch["slope"]) & 0x1FFFF
                    ch["acc"] &= 0xFFFF
                minor = ch["toggle"] != seen
                ch["toggle"] = seen
                dx = dy = 0
                mj = (-1 if ch["back"] else 1) if major else 0
                mn = (-1 if ch["line"] & 0x20 else 1) if minor else 0
                dx, dy = (mn, mj) if ch["line"] & 0x40 else (mj, mn)
                a, delta = ch["a"], 0
                if dx > 0:
                    delta += 0x100 + ch["x8"] if a & 0x700 == 0x700 else 0x100
                elif dx < 0:
                    delta -= 0x100 + ch["x8"] if a & 0x700 == 0 else 0x100
                if dy > 0:
                    delta += 0x800 + ch["y8"] if a & 0x3800 == 0x3800 else 0x800
                elif dy < 0:
                    delta -= 0x800 + ch["y8"] if a & 0x3800 == 0 else 0x800
                ch["a"] = a + delta

            op = cmd & 3
            assert op in (0, 3)
            plain = not (s["line"] | d["line"]) & 0x80
            for _ in range(n):
                v = rd(s["a"] >> 8) if op == 0 else src & 255
                if not (transparent and v == o[0x86]):
                    wr(d["a"] >> 8, v)
                if plain:
                    if op == 0 and not s["hold"]:
                        s["a"] += -s["skip"] if s["back"] else s["skip"]
                    if not d["hold"]:
                        d["a"] += -d["skip"] if d["back"] else d["skip"]
                else:
                    if op == 0:
                        step(s)
                    step(d)
            jobs += 1
            bytes_done += n
            if not cmd & 4:
                return jobs, bytes_done

    # -- the MCP's programs
    def recsize(self):
        v = self.vfmt
        return (12 if v & 1 else 8) + (4 if v & 2 else 0) + (4 if v & 4 else 0) + 4 * (v >> 3)

    def prun(self, first, passes):
        f, c = self.f, self.cmds
        mcond = 0
        ran = 0
        for _ in range(passes):
            pc = first
            while True:
                form, op, d, s, t = c[pc]
                pc += 1
                ran += 1
                if form == "m":
                    a, b = f[d], t
                elif form == "r":
                    a, b = f[d], f[s]
                if form != "w":
                    if op == FMOVE:
                        f[d] = b
                    elif op == FADD:
                        f[d] = down32(a + b)
                    elif op == FSUB:
                        f[d] = down32(a - b)
                    elif op == FSUBR:
                        f[d] = down32(b - a)
                    elif op == FMUL:
                        f[d] = fmul(a, b)
                    elif op == FDIV:
                        f[d] = down32(a / b) if b else math.copysign(INF, a) * math.copysign(1, b)
                    elif op == FSQRT:
                        f[d] = down32(math.sqrt(b)) if b >= 0 else math.nan
                    elif op == FCMP:
                        mcond = UN if a != a or b != b else LT if a < b else GT if a > b else EQ
                    elif op == FMIN:
                        f[d] = fmin(a, b)
                    elif op == FMAX:
                        f[d] = fmax(a, b)
                    elif op == FABS:
                        f[d] = abs(b)
                    elif op == FNEG:
                        f[d] = -b
                    elif op == FRINT:
                        f[d] = b if b != b or abs(b) == INF else float(math.floor(b))
                    elif op == FRECIP:
                        f[d] = frecip(b)
                    elif op == VNEXT:
                        self.vinidx = (self.vinidx + self.recsize()) & 16383
                    elif op == VEND:
                        self.vtxidx = (self.vtxidx + 1) & 1023
                    elif op == PEND:
                        break
                    else:
                        raise ValueError(f"register or memory form ${op:02X}")
                elif op == W_PSKIP:
                    if mcond & (d << 4 | s):
                        pc += t
                elif op == W_FADD3:
                    f[d] = down32(f[s] + f[t])
                elif op == W_FSUB3:
                    f[d] = down32(f[s] - f[t])
                elif op == W_FMUL3:
                    f[d] = fmul(f[s], f[t])
                elif op == W_FMA:
                    f[d] = down32(f[s] * f[t] + f[d])
                elif op == W_FMS:
                    f[d] = down32(f[d] - f[s] * f[t])
                elif op == W_VIN:
                    assert t == 0
                    if self.vfmt & 1:
                        f[4 * d:4 * d + 3] = struct.unpack_from("<3f", self.vin, self.vinidx)
                    else:
                        f[4 * d:4 * d + 3] = [float(x) for x in struct.unpack_from("<3h", self.vin, self.vinidx)]
                    f[4 * d + 3] = 1.0
                elif op == W_VOUT:
                    at, v = self.vtxidx * 32 + 2 * t, f[s]
                    if d == V_F32:
                        struct.pack_into("<f", self.vout, at, v)
                    elif d == V_U16:
                        struct.pack_into("<H", self.vout, at, to_int(v * 65536, 0, 65535))
                    elif d == V_S16:
                        struct.pack_into("<h", self.vout, at, to_int(v, -32768, 32767))
                    elif d == V_S32:
                        struct.pack_into("<i", self.vout, at, to_int(v * 65536, -2 ** 31, 2 ** 31 - 1))
                    else:
                        raise ValueError(d)
                else:
                    raise ValueError(f"wide form ${op:02X}")
        self.ran += ran

    # -- the CPU's part, as room.asm does it
    def mcp(self, off, b):
        for k, v in enumerate(b):
            self.wr(MCP + off + k, v)

    def start(self, where, stage, pictures):
        for at, b in pictures:
            self.ram[at:at + len(b)] = b
        self.ram[STAGE:STAGE + len(stage)] = stage
        self.where = where
        self.dma(where["INIT"])
        for name, first, n in (("TROW", E_ROWS, 2 * NROW), ("TCOL", E_COLS, 320), ("TCOL", E_SPR, N_SPR)):
            self.dma(where[name])
            self.vtxidx = first
            self.prun(0, n)
        self.dma(where["MAIN"])

    def frame(self, at, angle, px, py, back, walk=(0, 0), stats=None):
        """a frame into frame buffer `back`: the eye at (px, py) (s15.16), the angle in 1/65536 turns"""
        mf = lambda m, d, v: self.memform(m, d, struct.pack("<i", v))
        self.vtxidx = E_FRAME
        mf(12, 0, angle)
        mf(13, 1, px)
        mf(13, 2, py)
        mf(12, 3, walk[0])
        mf(12, 10, walk[1])
        self.prun(at["FRAME"], 1)
        self.dma(self.where[f"FRAME{angle >> 13}"])
        self.vtxidx, self.vinidx = E_ROWS, ROWREC_AT
        self.prun(at["ROWS"], NROW)
        self.dma(self.where["CEIL"])
        self.prun(at["ROWS"], NROW)
        self.dma(self.where[f"ROWS{back}"])
        self.vtxidx, self.vinidx = E_COLS, COLREC_AT
        self.prun(at["COLS"], 320)
        self.prun(at["THINGS"], NOBJ)
        drawn = [self.dma(LROW)]
        self.dma(self.where[f"COLS{back}"])
        drawn.append(self.dma(LCOL))
        res = [struct.unpack_from("<3h", self.ram, OBJT + 8 * k) for k in range(NOBJ)]
        order = sorted((k for k in range(NOBJ) if res[k][0] > 0), key=lambda k: -res[k][2])
        while sum(res[k][0] for k in order) >= N_SPR:      # more columns than entries: the farthest go without
            order.pop(0)
        self.vfmt, self.vtxidx = 0, E_SPR
        total = 0
        for k in order:
            n = min(res[k][0], N_SPR - 1 - total)
            if not n:
                break
            total += n
            l = self.where["LOAD"]
            struct.pack_into("<H", self.ram, l + self.load_src, (0xF800 + 64 * k) & 0xFFFF)
            self.dma(l)
            self.vinidx = res[k][1]
            self.prun(at["THING"], n)
        self.vfmt = 1
        n = self.vtxidx - E_SPR
        if n:
            for b in range((n + E_SPR % 64 + 63) // 64):
                self.dma(self.where[f"SPR{back}{b}"])
            self.ram[LSPR + HDR + 32 * (n - 1) + 20] = 0
            drawn.append(self.dma(LSPR))
        if stats is not None:
            stats.update(jobs=[j for j, _ in drawn], bytes=[b for _, b in drawn], things=n, commands=self.ran)
        return struct.unpack_from("<2i", self.ram, DATA_AT)


def screen(m, back):
    """the frame buffer as rows of palette indices"""
    fb = FB[back]
    return [[m.ram[fb + (x >> 3) * 1600 + y * 8 + (x & 7)] for x in range(320)] for y in range(200)]


def png(path, w, h, rgb):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- the pictures in memory
def pictures(art):
    """(address, bytes): the floor and the ceiling in the DMA's order of cards (columns of them, as
    the frame buffer's characters), the 64 x 64 pictures by columns"""
    def cards(img, w, h):
        b = bytearray(w * h)
        for v in range(h):
            row = img[v]
            for u in range(w):
                b[(u >> 3) * 8 * h + v * 8 + (u & 7)] = row[u]
        return bytes(b)

    def columns(img):
        return bytes(img[r][c] for c in range(64) for r in range(64))

    out = [(FLOOR_AT, cards(art["floor"], FLOOR_W, FLOOR_H)), (CEIL_AT, cards(art["ceiling"], CEIL_W, CEIL_H))]
    for slot, name in list(TEX_NAMES.items()) + [(v, k) for k, v in SPR_SLOT.items()]:
        out.append((SLOTS[slot], columns(art[name])))
    return out


def images(pics):
    a, b = bytearray(A_LEN), bytearray(B_LEN)
    for at, data in pics:
        img, base = (a, BANK_A) if at < BANK_B else (b, BANK_B)
        assert at - base + len(data) <= len(img)
        img[at - base:at - base + len(data)] = data
    return bytes(a), bytes(b)


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[i][ch]) for ch in range(3) for i in range(256))


def drawn():
    import art as artist
    assert (artist.K, artist.MU, artist.MV, artist.RW, artist.RH) == (FLOOR_K, FLOOR_MU, FLOOR_MV, RW, RH)
    return artist.build([(x, y, w * 0.55) for name, x, y, w, h, foot in THINGS if foot == 0])


def sheet(art, path):
    """every picture, four times its size"""
    pal = art["palette"]
    names = list(TEX_NAMES.values()) + list(SPR_SLOT)
    w, h = 4 * 68 * 8 + 16, 4 * (160 + 80 + 68 * 2) + 64
    img = [[(40, 40, 60)] * w for _ in range(h)]

    def blit(pic, x0, y0, k):
        for y, row in enumerate(pic):
            for x, c in enumerate(row):
                col = tuple(pal[c]) if c else (90, 40, 90)
                for dy in range(k):
                    img[y0 + y * k + dy][x0 + x * k:x0 + x * k + k] = [col] * k
    blit(art["floor"], 8, 8, 4)
    blit(art["ceiling"], 8 + 4 * 240 + 16, 8, 4)
    for n, name in enumerate(names):
        blit(art[name], 8 + (n % 8) * 272, 4 * 160 + 24 + (n // 8) * 272, 4)
    png(path, w, h, bytes(v for row in img for px in row for v in px))


def host(mode, art=None):
    """the host's machine with the demo in it, as room.asm leaves it before the first frame"""
    if art is None:
        art = drawn()
    p, at, where, data, stage, load_src = layout(mode, {})
    m = Machine()
    m.ram[DATA_AT:DATA_AT + len(data)] = data
    m.load_src = load_src
    m.start(where, stage, pictures(art))
    return m, at


def q88(v):
    return max(0, int(round(v * 256)))


def solids():
    """what stands in the room, with the eye's margin round it: x0, x1, y0, y1 as 8.8"""
    return [(q88(x0 - MARGIN), q88(x1 + MARGIN), q88(y0 - MARGIN), q88(y1 + MARGIN)) for x0, x1, y0, y1 in SOLID]


def blocked(cx, cy):
    """room.asm's test of a place (8.8): outside the room, or inside something"""
    if not (q88(MARGIN) <= cx < q88(RW - MARGIN) and q88(MARGIN) <= cy < q88(RH - MARGIN)):
        return True
    return any(x0 <= cx < x1 and y0 <= cy < y1 for x0, x1, y0, y1 in solids())


def tour_frames(m, at, ticks=17045, draw=None):
    """the round as room.asm walks it, a frame every `ticks` of the clock: (seconds, angle, x, y) for
    each frame (x, y s15.16); draw(n) says whether frame n is drawn (and not only walked)"""
    angle, px, py = int(TOUR_FROM[0] * 65536) & 0xFFFF, int(TOUR_FROM[1] * 65536), int(TOUR_FROM[2] * 65536)
    rem, n, t = 0, 0, 0.0
    for turn, fwd, secs in TOUR:
        left = int(secs * TICKS)
        while left >= 0:
            rem += ticks
            dt, rem = rem >> 8, rem & 255
            left -= dt
            angle = (angle + turn * dt * TURN_K) & 0xFFFF
            if draw is None or draw(n):
                dx, dy = m.frame(at, angle, px, py, 0, walk=(fwd * dt, 0))
            else:                           # (the walk only: the frame program's own arithmetic, near enough)
                a = angle / 65536 * 2 * math.pi
                dx, dy = (int(fwd * dt * SPEED * 256 / 1e6 * f * 65536) for f in (math.cos(a), math.sin(a)))
            yield t, angle, px, py
            if 0 <= px + dx < 1 << 24 and not blocked((px + dx) >> 8, py >> 8):
                px += dx
            if 0 <= py + dy < 1 << 24 and not blocked(px >> 8, (py + dy) >> 8):
                py += dy
            n += 1
            t += ticks / 1e6


# ---------------------------------------------------------------- main
def main():
    args = [a for a in sys.argv[1:] if a not in ("--sheet", "--tune")]
    mode = "PAL"
    if "--mode" in args:
        k = args.index("--mode")
        mode = args[k + 1]
        del args[k:k + 2]
    strip = 0
    if "--tour" in args:
        k = args.index("--tour")
        strip = int(args[k + 1])
        del args[k:k + 2]
    views = []
    if "--preview" in args:
        k = args.index("--preview")
        nums = [float(a) for a in args[k + 1:]]
        views, args = [nums[i:i + 3] for i in range(0, len(nums), 3)], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)

    art = drawn()
    pics = pictures(art)
    if "--sheet" in sys.argv:
        sheet(art, os.path.join(out, "sheet.png"))
    tune_data, tune_len, tune_notes = tune_bytes()
    extra = {"PALETTE": pal_bytes(art["palette"]), "ANIM": art["anim"], "TUNE": tune_data}
    if "--tune" in sys.argv:
        tune_wav(os.path.join(out, "tune.wav"))
        print(f"{os.path.join(out, 'tune.wav')}: the tune, {tune_len * MSTEP * 256 / 1e6:.0f} s")
    stages = {}
    for md in ("PAL", "NTSC"):
        p, at, where, data, stages[md], load_src = layout(md, extra)
    a, b = images(pics)
    f32 = lambda v: f"${struct.unpack('<I', struct.pack('<f', v))[0]:08X}"
    q = lambda v: int(round(v * 256))
    inc = ["; room.inc - written by room.py", f"NOBJ = {NOBJ}", f"NROW = {NROW}", f"N_SPR = {N_SPR}", f"SPR_BANKS = {SPR_BANKS}",
           f"SPR_FIRST = {E_SPR % 64}", f"E_OBJ = {E_OBJ}",
           f"DATA_AT = ${DATA_AT:04X}", f"DATA_LEN = {len(data)}", f"LOAD_SRC = {load_src}",
           f"E_ROWS = {E_ROWS}", f"E_COLS = {E_COLS}", f"E_FRAME = {E_FRAME}", f"E_SPR = {E_SPR}",
           f"COLREC_AT = {COLREC_AT}", f"ROWREC_AT = {ROWREC_AT}", f"LROW = ${LROW:05X}", f"LCOL = ${LCOL:05X}",
           f"LSPR = ${LSPR:05X}", f"HDR = {HDR}", f"OBJT = ${OBJT:04X}", f"STAGE = ${STAGE:05X}",
           f"ANIM_FIRST = {art['anim_first']}", f"ANIM_N = {art['anim_n']}", f"ANIM_STEPS = {art['anim_steps']}",
           f"TURN_K = {TURN_K}", f"X_MIN = {q(MARGIN)}", f"X_MAX = {q(RW - MARGIN)}", f"Y_MIN = {q(MARGIN)}",
           f"Y_MAX = {q(RH - MARGIN)}", f"NSOLID = {len(SOLID)}", f"FIREV = ${FIREV:04X}", f"MSTEP = {MSTEP}",
           f"STEP_T = {STEP_T}", f"TUNE_LEN = {tune_len}", f"TUNE_NOTES = {tune_notes}",
           f"RUG_X0 = {q(RUG[0])}", f"RUG_X1 = {q(RUG[1])}", f"RUG_Y0 = {q(RUG[2])}", f"RUG_Y1 = {q(RUG[3])}"]
    inc += [f"P_{k} = {v}" for k, v in at.items()]
    inc += [f"L_{k} = ${v:04X}" for k, v in where.items()]
    inc.append("!macro solids {")
    for x0, x1, y0, y1 in solids():
        inc.append(f"        !word {x0}, {x1}, {y0}, {y1}")
    inc.append("}")
    inc += ["!macro tour_from {", f"        !word {int(TOUR_FROM[0] * 65536) & 0xFFFF}",
            f"        !32 {int(TOUR_FROM[1] * 65536)}, {int(TOUR_FROM[2] * 65536)}", "}", f"NTOUR = {len(TOUR)}", "!macro tour {"]
    inc += [f"        !byte {t & 255}, {f & 255} : !word {int(secs * TICKS)}" for t, f, secs in TOUR]
    inc.append("}")
    with open(os.path.join(out, "room.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    load = lambda at, d: struct.pack("<H", at & 0xFFFF) + d
    for name, d in (("room_data.bin", data), ("room.a", load(BANK_A, a)), ("room.b", load(BANK_B, b)),
                    ("room.p", load(STAGE, stages["PAL"])), ("room.n", load(STAGE, stages["NTSC"]))):
        with open(os.path.join(out, name), "wb") as f:
            f.write(d)
    print(f"room: {p.n} of the program memory's 512 entries ({', '.join(f'{k} at {v}' for k, v in at.items())}); "
          f"room_data.bin {len(data)} bytes; {NOBJ} things")

    if strip:                               # the round: `strip` frames of it, evenly spaced, in one picture
        m, at = host(mode, art)
        pal = art["palette"]
        total = sum(1 for _ in tour_frames(m, at, draw=lambda n: False))
        every = max(1, total // strip)
        shots = []
        for n, (t, angle, px, py) in enumerate(tour_frames(m, at, draw=lambda n: n % every == 0)):
            if n % every == 0:
                shots.append(screen(m, 0))
                print(f"  {t:5.1f} s: at ({px / 65536:.2f}, {py / 65536:.2f}) turned {angle / 65536:.3f}")
        cols = 4
        rows_ = (len(shots) + cols - 1) // cols
        rgb = bytearray(cols * 324 * rows_ * 204 * 3)
        for i, img in enumerate(shots):
            for y, row in enumerate(img):
                o = (((i // cols) * 204 + y) * cols * 324 + (i % cols) * 324) * 3
                rgb[o:o + 960] = b"".join(bytes(pal[c]) for c in row)
        png(os.path.join(out, "tour.png"), cols * 324, rows_ * 204, rgb)
        print(f"{os.path.join(out, 'tour.png')}: {len(shots)} of the round's {total} frames ({t:.1f} s)")
    if views:
        m, at = host(mode, art)
        pal = art["palette"]
        for n, (x, y, turns) in enumerate(views):
            st = {}
            m.ran = 0
            m.frame(at, int(turns * 65536) & 0xFFFF, int(x * 65536), int(y * 65536), n & 1, stats=st)
            img = screen(m, n & 1)
            rgb = bytearray()
            for row in img:
                line = b"".join(bytes(pal[c]) * 2 for c in row)
                rgb += line * 2
            path = os.path.join(out, f"preview_{n}.png")
            png(path, 640, 400, rgb)
            print(f"{path}: from ({x}, {y}) turned {turns}: jobs {st['jobs']}, bytes {st['bytes']}, "
                  f"{st['things']} columns of things, {st['commands']} MCP commands")


if __name__ == "__main__":
    main()

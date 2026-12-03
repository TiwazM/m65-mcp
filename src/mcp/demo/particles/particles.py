"""particles: MCP-4's first program on the MEGA65, and its data.

    python3 -I particles.py [outdir] [--preview FRAME ...] [--count FRAMES]

Balls, a rope bridge, a cloth, a lattice of springs, two jelly blocks and a
rigid one on a hilly ground, and a hand of four held particles that the
joystick moves and that takes hold of things: 255 particles, 203 links and
the hand's own, three bodies, position-based dynamics with four iterations
a frame. The physics are the programs of src/mcp/mcp4/particles.py
(MCP4.md, stage 0); what is new here is the other half, which the host
played there and the 45GS02 does in particles.asm:

    the step program (mcp4's predict, with stores added) also writes each
      particle's keys: its place in quarter pixels, its cell of 8 x 8
      pixels, and the pixel of where it was
    the CPU sorts the particles into the cells, finds the pairs that may
      touch from the keys alone, and writes their list into the vertex array
    PCNT gives the program the pairs' number, and one PRUN does the four
      iterations
    the link's pass (mcp4's, with a store added) notes each link's stretch;
      the CPU tears the rope's and the cloth's links that are stretched too
      far, and gives the hand a link of its own to hold things with

Host here does the CPU's part as the 45GS02 does it, step for step, so
a run on the host has the same lists and (the MCP being the model) the same
state to the byte: run.py compares them.

Writes into outdir (default: out/ beside this file):
    particles.inc   constants for ACME
    part_prog.bin   the three programs, in the stream's format
    part_tab.bin    the tables the search and the drawing use
    part_pal.bin    the palette
    part_script.bin what the demo plays left alone: (frames, input) pairs
    part.bg         the picture behind (64,000 bytes in show.inc's order;
                    two bytes before, for BLOAD)
    part.dat        the particles as the demo starts, the ground's heights
                    and the bodies' stiffness, the links and the hand's
                    own (likewise)
    preview_<F>.png with --preview: frame F of a run on the host
--count FRAMES prints what the search does a frame over a run on the host.
Needs src/mcp/sim/fetch.sh run once (SoftFloat), a C compiler and numpy.
"""
import importlib.util
import math
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MCP4 = os.path.abspath(os.path.join(HERE, "..", "..", "mcp4"))
sys.path.insert(0, MCP4)
import stage0 as S                                          # the commands, Prog, Unit (the model with clocks)
from stage0 import np, f32, reg, mem, memraw, vout, pset, pcnt, prun, pend, ein, setctrl

_spec = importlib.util.spec_from_file_location("mcp4_particles", os.path.join(MCP4, "particles.py"))
P = importlib.util.module_from_spec(_spec)                  # (this file has the same name)
_spec.loader.exec_module(P)
MCP4_LINK = P.p_link

W, H = P.W, P.H
NBALLS = 87
HAND_X, HAND_Y, HAND_D = 296, 96, 5     # the hand: four held particles, this far apart
HAND_STEP = 2                           # pixels a frame
HAND_BOX = (4, 310, 4, 170)             # where it may be: x from, to; y from, to
KICK_UP, KICK_SIDE = 2.5, 1.5           # a shake: pixels a frame, to every particle that is not held
GRAB_LEN = 6.0                          # the link from the hand to what it has got hold of
TEAR = {1: 8, 2: 4}                     # a link's stretch in pixels, left after the last iteration, at which it
                                        #   tears: by kind (rope, cloth); the others never do
SELF = {3}                              # the kinds of linked things whose own particles may touch (the lattice:
                                        #   without that it folds flat); a rope or a cloth goes through itself
ITER = 4

# the state memory: a particle an entry of 32 bytes from 0 (mcp4's layout), then
STRETCH_AT = 384 * 32                   # a word a link (the window's bank 6): the link program's note of its stretch
KEYS_AT = 256 * 32                      # a key record of 16 bytes a particle (the window's banks 4 and 5):
K_XQ, K_YQ, K_CX, K_CY, K_PX, K_PY = 0, 2, 4, 6, 8, 10     # s16 each; the search uses their low bytes
QUARTER = 4                             # the keys' places: quarter pixels
CELL = 8                                # pixels; at least the largest r1 + r2 + P.MARGIN
GRID_W, GRID_H = W // CELL + 2, H // CELL + 1               # with an empty column each side and an empty row below
MAXPAIRS = 1024                         # the list's room in the MEGA65's memory (whole pages of 32 pairs)

# what a frame's input is: the joystick's bits, and two more
J_UP, J_DOWN, J_LEFT, J_RIGHT, J_FIRE, J_DROP, J_SHAKE = 1, 2, 4, 8, 16, 32, 64
# left alone the demo plays this, over and over: (frames, input)
SCRIPT = ((255, 0), (45, 0),                                # everything falls and settles
          (30, J_UP), (52, J_LEFT),                         # the hand: up, and through the cloth
          (46, J_DOWN), (1, J_FIRE), (30, J_FIRE | J_UP), (40, J_FIRE | J_LEFT), (10, J_FIRE),  # takes hold, drags
          (40, 0), (48, J_DOWN), (22, J_LEFT), (20, 0),     # lets go; down, through the heap
          (1, J_SHAKE), (150, 0),
          (30, J_UP), (60, J_RIGHT), (20, J_DOWN), (50, J_LEFT), (40, 0),
          (1, J_DROP), (200, 0),                            # the balls again, the links whole
          (1, J_SHAKE | J_RIGHT), (120, 0),
          (64, J_UP), (104, J_RIGHT), (40, J_DOWN), (60, 0),    # and back to where it started
          (1, J_SHAKE | J_LEFT), (240, 0))

# the palette: 0 black, 1 white, then a colour and its light for each kind
KINDS = ((236, 200, 96), (200, 160, 110), (150, 190, 240), (240, 130, 150), (130, 220, 150), (200, 204, 216),
         (255, 96, 72), (255, 255, 255))                    # balls, rope, cloth, lattice, jelly, rigid, hand, held
C_KIND, C_LINK, C_SKY, C_GROUND = 2, 18, 32, 48


class Scene(P.Scene):
    """mcp4's scene with 87 balls for its 96, and the hand: 255 particles,
    so that a particle's number and 'none' fit a byte"""
    def __init__(self):
        self.p, self.rest, self.links, self.bodies = [], {}, [], []
        rnd = random.Random(7)
        for i in range(NBALLS):
            self.add(18 + (i % 16) * 7.5 + rnd.uniform(-1, 1), 8 + (i // 16) * 7.5 + rnd.uniform(-1, 1), 1, 3, 0)
        self.hand = len(self.p)
        for dx, dy in ((0, 0), (HAND_D, 0), (0, HAND_D), (HAND_D, HAND_D)):
            self.add(HAND_X + dx, HAND_Y + dy, 0, 3, 6)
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
        assert len(self.p) == 255


# ---------------------------------------------------------------- the programs
def p_step():
    """mcp4's predict, and the keys. P1: the particle, P2: its key record.
    F15 the damping. (MCTRL rounds toward -infinity: a store of an integer
    is a floor.)"""
    c = P.p_predict()
    p = S.Prog()
    p(*c[:5])                                   # x, y, old x, old y, the inverse mass
    p(reg("FMOVE", 7, 1), mem("FMAX", 7, -8.0),                 # the pixel of where it is (not far above the screen:
      vout(0, S.V_S16, K_PX, 2), vout(7, S.V_S16, K_PY, 2))     #   the drawing looks at one byte)
    p(*c[5:-2])                                 # it moves: the new place
    assert c[-2:] == [pset(1, 8, rel=True), pend()] and not c.open
    p(reg("FMOVE", 8, 0), reg("FMOVE", 9, 1), reg("FMOVE", 10, 0), reg("FMOVE", 11, 1),
      mem("FMUL", 8, float(QUARTER)), mem("FMUL", 9, float(QUARTER)),       # its place in quarter pixels,
      mem("FMAX", 10, 0.0), mem("FMAX", 11, 0.0), mem("FMIN", 10, W - 0.5), mem("FMIN", 11, H - 0.5),
      mem("FMUL", 10, 1.0 / CELL), mem("FMUL", 11, 1.0 / CELL),            # its cell: column 0-39, row 0-24
      vout(8, S.V_S16, K_XQ, 2), vout(9, S.V_S16, K_YQ, 2), vout(10, S.V_S16, K_CX, 2), vout(11, S.V_S16, K_CY, 2),
      pset(1, 8, rel=True), pset(2, 4, rel=True), pend())
    return p


def p_link():
    """mcp4's link, and a note for the CPU: how far the link is stretched as this
    pass finds it, in whole pixels, into the word that the record's bytes 12-13
    point at (P3). A link whose stiffness the CPU has set to 0 does nothing."""
    c = MCP4_LINK()
    at = c.index(S.sub3(12, 11, 10))            # F12 = its length - its rest length
    assert c[4] == S.vnext() and not c.open
    p = S.Prog()
    p(*c[:4], S.pget(3, 12), *c[4:at + 1], vout(12, S.V_S16, 0, 3), *c[at + 1:])
    return p


def p_kick():
    """a shake: every particle that is not held gets a velocity. P1: the
    particle; F13, F14: what its old place moves by"""
    p = S.Prog()
    p(ein(4, 1, P.HW, S.HALF), ein(2, 1, P.OX), ein(3, 1, P.OY), mem("FCMP", 4, 0.0))
    p.skip(S.EQUAL)
    p(reg("FADD", 2, 13), reg("FADD", 3, 14), vout(2, S.V_FP32, 8, 1), vout(3, S.V_FP32, 12, 1))
    p.land()
    p(pset(1, 8, rel=True), pend())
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


# ---------------------------------------------------------------- the scene's data
class Data:
    """everything that is worked out once"""
    def __init__(self):
        sc = self.sc = Scene()
        n = self.n = len(sc.p)
        self.nlinks, self.nbodies = len(sc.links), len(sc.bodies)
        self.cand_at = 16 * (self.nlinks + 1)   # (after the links and the hand's own link)
        first, per = sc.bodies[0][0], sc.bodies[0][1]
        assert all(c == per and f == first + i * per for i, (f, c, _) in enumerate(sc.bodies))
        P.p_link = p_link                       # (p_iter takes the link's pass from there)
        self.progs = (("step", p_step()), ("kick", p_kick()), ("iter", P.p_iter(self.cand_at, first, per, n)))
        P.p_link = MCP4_LINK
        self.at, at = {}, 0
        for name, p in self.progs:
            self.at[name] = at
            at += len(p)
        self.entries = at
        # the state: the particles, entry 255 (not used), then the bodies' stiffness and the ground
        st = bytearray(32 * 256)
        for i, (x, y, w, r, g) in enumerate(sc.p):
            rx, ry = sc.rest.get(i, (0.0, 0.0))
            struct.pack_into("<6fHH", st, 32 * i, x, y, x, y, rx, ry, f32(w) >> 16, f32(r) >> 16)
        self.state = bytes(st)
        self.hs = [P.ground(i * P.TW) for i in range(P.TN)]
        tail = bytearray(32 * 8)                # entries 990-997
        struct.pack_into("<%df" % self.nbodies, tail, 4 * 8 * (P.E_BODY - 990), *[k for _, _, k in sc.bodies])
        struct.pack_into("<%df" % P.TN, tail, 4 * 8 * (P.E_GROUND - 990), *self.hs)
        self.tail = bytes(tail)
        self.linkrec = b"".join(struct.pack("<HHffI", 8 * a, 8 * b, d, k, STRETCH_AT // 4 + l)
                                for l, (a, b, d, k) in enumerate(sc.links))
        # and the hand's link, which holds nothing yet: a record more
        self.grabrec = struct.pack("<HHffI", 8 * sc.hand, 8 * sc.hand, GRAB_LEN, 0.0, STRETCH_AT // 4 + self.nlinks)
        # the search's tables. A radius has a class; a pair of classes a bound on
        # floor(dx^2 / 4) + floor(dy^2 / 4), dx and dy in quarter pixels: under it, the pair is a
        # candidate. Every pair closer than r1 + r2 + P.MARGIN is under it (the keys are floors: the
        # distance made of them is less than the true one + sqrt 2 quarter pixels).
        radii = sorted({r for _, _, _, r, _ in sc.p})
        assert len(radii) == 2 and 2 * radii[-1] + P.MARGIN <= CELL and MAXPAIRS % 32 == 0
        self.rc = bytes(radii.index(r) for _, _, _, r, _ in sc.p)
        bound = lambda r: math.ceil((QUARTER * (r + P.MARGIN) + math.sqrt(2)) ** 2 / 4)
        self.thr = bytes(bound(a + b) for a in radii for b in radii)
        assert max(self.thr) < 256 and max(self.thr) > 31 * 31 // 4
        self.sq = bytes(min(255, d * d // 4) if d < 32 else 255 for d in (min(v, 256 - v) for v in range(256)))
        # which pairs are never candidates. A thing is a body, the hand, or what links connect (the
        # rope, the cloth, the lattice), and has a group; a ball's is 0. Two particles of one thing
        # are no pair if its group is 128 or more. In a thing of SELF (a group under 128) they are
        # one unless a link joins them: for each particle, how much higher its partners' numbers are
        grp, deltas = [0] * n, [[] for _ in range(n)]
        thing = list(range(n))

        def root(i):
            while thing[i] != i:
                i = thing[i]
            return i
        for f, c, _ in sc.bodies:
            for i in range(f + 1, f + c):
                thing[root(i)] = root(f)
        for a, b, _, _ in sc.links:
            thing[root(a)] = root(b)
            deltas[min(a, b)].append(abs(a - b))
        for i in range(sc.hand + 1, sc.hand + 4):
            thing[root(i)] = root(sc.hand)
        names, size = {}, [sum(root(j) == i for j in range(n)) for i in range(n)]
        for i in range(n):
            if size[root(i)] > 1:
                grp[i] = names.setdefault(root(i), len(names) + 1) + (0 if sc.p[i][4] in SELF else 128)
        assert len(names) < 127 and all(len(dl) <= 4 for dl in deltas)
        assert all(g >= 128 for g, (_, _, _, _, k) in zip(grp, sc.p) if k in TEAR)   # (a torn link's two would be a pair)
        self.grp = bytes(grp)
        self.ld = [bytes((dl + [0] * 4)[k] for dl in deltas) for k in range(4)]
        # the drawing's: a colour (its light is the next one) and a shape (0: 3 x 3, 1: a disc of 5)
        self.col = bytes(C_KIND + 2 * (7 if w == 0 and g != 6 else g) for _, _, w, _, g in sc.p)
        self.shape = bytes(1 if r >= 3 else 0 for _, _, _, r, _ in sc.p)
        self.link_a = bytes(a for a, b, _, _ in sc.links) + bytes([sc.hand])       # (the last: the hand's own)
        self.link_b = bytes(b for a, b, _, _ in sc.links) + bytes([sc.hand])
        self.link_col = bytes(C_LINK + sc.p[a][4] for a, b, _, _ in sc.links) + bytes([0])
        self.tear = bytes(TEAR.get(sc.p[a][4], 127) for a, b, _, _ in sc.links) + bytes([127])
        script = bytearray()
        for frames, joy in SCRIPT:
            assert 1 <= frames <= 255
            script += bytes((frames, joy))
        self.script = bytes(script) + b"\0\0"

    def tables(self):
        """part_tab.bin: (name, bytes) in the file's order, each padded to whole pages"""
        t = [("T_SQ", self.sq), ("T_RC", self.rc), ("T_GRP", self.grp)]
        t += [("T_LD%d" % k, self.ld[k]) for k in range(4)]
        t += [("T_COL", self.col), ("T_SHAPE", self.shape), ("T_LINKA", self.link_a), ("T_LINKB", self.link_b),
              ("T_LINKCOL", self.link_col), ("T_TEAR", self.tear)]
        return t


# ---------------------------------------------------------------- the host's run of it
class Host:
    """The demo on the host: the MCP is the model with the hardware's clocks,
    and the 45GS02's part is done here as particles.asm does it."""
    def __init__(self, data=None):
        d = self.d = data or Data()
        u = self.u = S.Unit(17)
        for name, p in d.progs:
            assert u.load(p) == d.at[name]
        u.smem[:len(d.state)] = np.frombuffer(d.state, np.uint8)
        u.smem[32 * 990:32 * 990 + len(d.tail)] = np.frombuffer(d.tail, np.uint8)
        u.vin[:len(d.linkrec) + 16] = np.frombuffer(d.linkrec + d.grabrec, np.uint8)
        u.smem[STRETCH_AT:STRETCH_AT + 2048] = 0
        u.cmd(setctrl(1), pcnt(1, d.nlinks + 1), pcnt(3, d.nbodies))
        self.link_a, self.link_b, self.link_col = bytearray(d.link_a), bytearray(d.link_b), bytearray(d.link_col)
        self.heal = [0] * d.nlinks              # a link just made whole: it may be stretched until it is not
        self.holding = self.shake_next = False
        self.torn = 0
        self.hx, self.hy = HAND_X, HAND_Y
        self.frames = 0
        self.joy_was = 0
        self.script_at, self.script_left = 0, SCRIPT[0][0]
        self.pairs = []                         # the last frame's
        self.tests = self.xfar = self.passed = self.same = self.linked = self.listed = 0
        self.clocks = {}

    def script(self):
        """this frame's input, left alone"""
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

    def frame(self, joy=None):
        d, u = self.d, self.u
        joy = self.script() if joy is None else joy
        new, self.joy_was = joy & ~self.joy_was, joy
        if self.shake_next:                     # (the hand found nothing to take hold of)
            new |= J_SHAKE
            self.shake_next = False
        self.hx = min(HAND_BOX[1], max(HAND_BOX[0], self.hx + HAND_STEP * (bool(joy & J_RIGHT) - bool(joy & J_LEFT))))
        self.hy = min(HAND_BOX[3], max(HAND_BOX[2], self.hy + HAND_STEP * (bool(joy & J_DOWN) - bool(joy & J_UP))))
        if new & J_DROP:                        # the balls as they started, and every link whole again
            u.smem[:32 * NBALLS] = np.frombuffer(d.state[:32 * NBALLS], np.uint8)
            u.vin[:len(d.linkrec)] = np.frombuffer(d.linkrec, np.uint8)
            self.link_col[:d.nlinks] = d.link_col[:d.nlinks]
            self.heal = [1] * d.nlinks
        # the links stretched too far at the last frame's end tear: their stiffness 0, and not drawn
        stretch = bytes(u.smem[STRETCH_AT:STRETCH_AT + 4 * d.nlinks:4])
        for l in range(d.nlinks):
            if stretch[l] >= 128 or stretch[l] < d.tear[l]:
                self.heal[l] = 0
            elif not self.heal[l] and self.link_col[l]:
                u.vin[16 * l + 8:16 * l + 12] = 0
                self.link_col[l] = 0
                self.torn += 1
        # the picture's pixels are of the state as it is now
        self.timed("hand", memraw("FILD", 0, self.hx), memraw("FILD", 1, self.hy),
                   memraw("FILD", 2, self.hx + HAND_D), memraw("FILD", 3, self.hy + HAND_D))
        for k, (fx, fy) in enumerate(((0, 1), (2, 1), (0, 3), (2, 3))):
            self.timed("hand", pset(1, 8 * (d.sc.hand + k)), vout(fx, S.V_FP32, 0, 1), vout(fy, S.V_FP32, 4, 1),
                       vout(fx, S.V_FP32, 8, 1), vout(fy, S.V_FP32, 12, 1))
        if new & J_SHAKE:
            side = KICK_SIDE if joy & J_LEFT else -KICK_SIDE if joy & J_RIGHT else 0.0
            self.timed("shake", mem("FMOVE", 13, side), mem("FMOVE", 14, KICK_UP), pset(1, 0), prun(d.at["kick"], d.n))
        self.timed("step", mem("FMOVE", 15, P.DAMP), pset(1, 0), pset(2, KEYS_AT // 4), prun(d.at["step"], d.n))
        self.keys = bytes(u.smem[KEYS_AT:KEYS_AT + 16 * 256])
        self.pairs = self.search()
        self.listed += len(self.pairs)
        # the hand: lets go; or takes hold of the first particle in the list that is a pair with it
        g = 16 * d.nlinks
        if self.holding and not joy & J_FIRE:
            u.vin[g + 8:g + 12] = 0
            self.holding, self.link_col[d.nlinks] = False, 0
        elif not self.holding and new & J_FIRE:
            hand = range(d.sc.hand, d.sc.hand + 4)
            got = next(((a, b) if a in hand else (b, a) for a, b in self.pairs if a in hand or b in hand), None)
            if got:
                u.vin[g:g + 12] = np.frombuffer(struct.pack("<HHff", 8 * got[0], 8 * got[1], GRAB_LEN, 1.0), np.uint8)
                self.link_a[d.nlinks], self.link_b[d.nlinks] = got
                self.holding, self.link_col[d.nlinks] = True, 1
            else:
                self.shake_next = True
        rec = b"".join(struct.pack("<HHI", 8 * a, 8 * b, 0) for a, b in self.pairs)
        u.vin[d.cand_at:d.cand_at + len(rec)] = np.frombuffer(rec, np.uint8)
        self.timed("iterations", pcnt(0, len(self.pairs)), prun(d.at["iter"], ITER))
        u.ok()
        self.frames += 1

    def key(self, field):
        return self.keys[field:16 * self.d.n:16]

    def search(self):
        """the pairs that may touch, as particles.asm finds them (ids are 1 to 255, 0 is none)"""
        d, n = self.d, self.d.n
        xq, yq, cx, cy = (self.key(f) for f in (K_XQ, K_YQ, K_CX, K_CY))
        head, nxt = [0] * (GRID_W * GRID_H), [0] * (n + 1)
        for j in range(n, 0, -1):               # into the cells' chains, the highest first: a chain rises
            c = cy[j - 1] * GRID_W + cx[j - 1] + 1
            nxt[j], head[c] = head[c], j
        out = []
        thrmax = max(d.thr)
        for i in range(1, n + 1):
            c = cy[i - 1] * GRID_W + cx[i - 1] + 1
            gi = d.grp[i - 1]
            for j in (nxt[i], head[c + GRID_W - 1], head[c + 1], head[c + GRID_W], head[c + GRID_W + 1]):
                while j:
                    self.tests += 1
                    if gi >= 128 and d.grp[j - 1] == gi:    # of one thing that does not touch itself
                        self.same += 1
                        j = nxt[j]
                        continue
                    sx = d.sq[(xq[j - 1] - xq[i - 1]) & 255]
                    self.xfar += sx >= thrmax
                    if sx < thrmax:
                        s = sx + d.sq[(yq[j - 1] - yq[i - 1]) & 255]
                        if s < 256 and s < d.thr[2 * d.rc[i - 1] + d.rc[j - 1]]:
                            self.passed += 1
                            if gi and d.grp[j - 1] == gi:   # of one thing that does: is there a link?
                                lo, dist = (i, j - i) if j > i else (j, i - j)
                                if dist in (d.ld[k][lo - 1] for k in range(4)):
                                    self.linked += 1
                                    j = nxt[j]
                                    continue
                            if len(out) < MAXPAIRS:
                                out.append((i - 1, j - 1))
                    j = nxt[j]
        if not out:                             # (PCNT's 0 would be 4,096: one pair that is far apart)
            out.append((d.sc.hand + 4, d.sc.hand + 4 + 19))
        return out

    def picture(self, bg):
        """the frame buffer as particles.asm draws it from this frame's keys:
        the links' middles, then the particles"""
        d = self.d
        fb = bytearray(bg)
        px = [int.from_bytes(self.keys[16 * i + K_PX:16 * i + K_PX + 2], "little") for i in range(d.n)]
        py = self.key(K_PY)

        def plot(x, y, c):
            fb[(x >> 3) * 1600 + y * 8 + (x & 7)] = c
        for l in range(d.nlinks, -1, -1):       # a link: a line from one particle's pixel to the other's
            a, b, c = self.link_a[l], self.link_b[l], self.link_col[l]
            if not c or py[a] >= 200 or py[b] >= 200:
                continue
            x, y, dx, dy = px[a], py[a], px[b] - px[a], py[b] - py[a]
            if abs(dx) >= 64 or abs(dy) >= 64:
                continue
            if abs(dx) >= abs(dy):              # along x, from the left end
                if dx < 0:
                    x, y, dx, dy = px[b], py[b], -dx, -dy
                err = dx >> 1
                for _ in range(dx + 1):
                    plot(x, y, c)
                    err -= abs(dy)
                    if err < 0:
                        y += 1 if dy > 0 else -1
                        err += dx
                    x += 1
            else:                               # along y, from the upper end
                if dy < 0:
                    x, y, dx, dy = px[b], py[b], -dx, -dy
                err = dy >> 1
                for _ in range(dy + 1):
                    plot(x, y, c)
                    err -= abs(dx)
                    if err < 0:
                        x += 1 if dx > 0 else -1
                        err += dy
                    y += 1
        for i in range(d.n):
            x, y, c, big = px[i], py[i], d.col[i], d.shape[i]
            if not (2 <= x <= 317 and 2 <= y <= 197):
                continue
            for dx in range(-2, 3) if big else range(-1, 2):
                for dy in range(-2, 3) if big else range(-1, 2):
                    if not big or abs(dx) + abs(dy) < 4:
                        plot(x + dx, y + dy, c)
            if big:
                plot(x - 1, y - 1, c + 1)
        return bytes(fb)


# ---------------------------------------------------------------- the picture
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


def lerp(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def palette():
    pal = [[0, 0, 0] for _ in range(256)]
    pal[1] = [255, 255, 255]
    for k, col in enumerate(KINDS):
        pal[C_KIND + 2 * k] = list(col)
        pal[C_KIND + 2 * k + 1] = [min(255, v + 70) for v in col]
    for g in range(6):
        pal[C_LINK + g] = [v * 5 // 9 for v in KINDS[g]]
    for j in range(16):
        pal[C_SKY + j] = [round(v) for v in lerp((10, 10, 34), (58, 40, 84), (j / 15) ** 1.3)]
        pal[C_GROUND + j] = [round(v) for v in lerp((22, 30, 26), (96, 132, 70), (j / 15) ** 1.2)]
    return pal


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(pal[i][ch]) for ch in range(3) for i in range(256))


def background(hs):
    """a dusk sky with a few stars, and the ground the physics has: 320 x 200 palette indices"""
    rnd = random.Random(4)
    img = [[0] * W for _ in range(H)]

    def level(x, y, v, n):
        f = max(0.0, min(0.9999, v)) * (n - 1)
        return min(n - 1, int(f) + (1 if (f - int(f)) * 16 > BAYER[y & 3][x & 3] + 0.5 else 0))
    top = []
    for x in range(W):
        f = x / P.TW
        i = int(f)
        top.append(hs[i] + (hs[i + 1] - hs[i]) * (f - i))
    for y in range(H):
        for x in range(W):
            if y >= int(top[x]):
                depth = y - int(top[x])
                img[y][x] = C_GROUND + level(x, y, 1.0 - depth / 22 + 0.06 * math.sin(x / 7 + y / 3), 16)
            else:
                img[y][x] = C_SKY + level(x, y, (y / 150) ** 1.6 + 0.05 * math.sin(x / 50), 16)
    for _ in range(40):
        x, y = rnd.randrange(W), rnd.randrange(110)
        if y < int(top[x]) - 4:
            img[y][x] = C_SKY + 15 if rnd.random() < 0.6 else 1
    return img


def fb_bytes(img):
    fb = bytearray(64000)
    for y in range(H):
        for x in range(W):
            fb[(x >> 3) * 1600 + y * 8 + (x & 7)] = img[y][x]
    return fb


def fb_png(path, fb, pal, scale=2):
    rgb = np.zeros((H, W, 3), np.uint8)
    a = np.frombuffer(bytes(fb), np.uint8).reshape(40, 200, 8)          # columns of cards
    lut = np.array(pal, np.uint8)
    rgb[:] = lut[a.transpose(1, 0, 2).reshape(H, W)]
    S.png(path, rgb.repeat(scale, axis=0).repeat(scale, axis=1))


def main():
    args = sys.argv[1:]
    frames, count = [], 0
    if "--count" in args:
        k = args.index("--count")
        count, args = int(args[k + 1]), args[:k] + args[k + 2:]
    if "--preview" in args:
        k = args.index("--preview")
        frames, args = [int(a) for a in args[k + 1:]], args[:k]
    out = args[0] if args else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    d = Data()
    pal = palette()
    bg = fb_bytes(background(d.hs))
    prog = b"".join(stream(p, d.at[name]) for name, p in d.progs)
    tabs, inc = bytearray(), ["; particles.inc - written by particles.py"]
    for name, data in d.tables():
        inc.append("%s = TABLES + $%04X" % (name, len(tabs)))
        tabs += data + bytes(-len(data) % 256)
    f32s = lambda v: "$%08X" % f32(v)
    inc += ["TABLES_LEN = %d" % len(tabs), "NPART = %d" % d.n, "NBALLS = %d" % NBALLS, "NLINKS = %d" % d.nlinks,
            "NBODIES = %d" % d.nbodies, "HAND = %d" % d.sc.hand, "HAND_X = %d" % HAND_X, "HAND_Y = %d" % HAND_Y,
            "HAND_D = %d" % HAND_D, "HAND_STEP = %d" % HAND_STEP,
            "HAND_X0 = %d" % HAND_BOX[0], "HAND_X1 = %d" % HAND_BOX[1], "HAND_Y0 = %d" % HAND_BOX[2],
            "HAND_Y1 = %d" % HAND_BOX[3], "ITER = %d" % ITER, "MAXPAIRS = %d" % MAXPAIRS,
            "P_STEP = %d" % d.at["step"], "P_KICK = %d" % d.at["kick"], "P_ITER = %d" % d.at["iter"],
            "PROGLEN = %d" % len(prog), "CAND_AT = %d" % d.cand_at, "LINKS_LEN = %d" % len(d.linkrec),
            "GRAB_AT = %d" % len(d.linkrec),
            "KEYS_W = %d" % (KEYS_AT // 4), "KEYS_BANK = %d" % (KEYS_AT // 2048),
            "K_XQ = %d" % K_XQ, "K_YQ = %d" % K_YQ, "K_CX = %d" % K_CX, "K_CY = %d" % K_CY, "K_PX = %d" % K_PX,
            "K_PY = %d" % K_PY, "GRID_W = %d" % GRID_W, "GRID_H = %d" % GRID_H,
            "THRMAX = %d" % max(d.thr), "THR00 = %d" % d.thr[0], "THR01 = %d" % d.thr[1], "THR10 = %d" % d.thr[2],
            "THR11 = %d" % d.thr[3], "FAR_A = %d" % (d.sc.hand + 4), "FAR_B = %d" % (d.sc.hand + 4 + 19),
            "C_DAMP = " + f32s(P.DAMP), "C_KICK_UP = " + f32s(KICK_UP), "C_KICK_SIDE = " + f32s(KICK_SIDE),
            "C_KICK_MSIDE = " + f32s(-KICK_SIDE), "SCRIPT_LEN = %d" % len(d.script),
            "J_SHAKE = %d" % J_SHAKE, "J_DROP = %d" % J_DROP, "J_FIRE = %d" % J_FIRE,
            "STRETCH_BANK = %d" % (STRETCH_AT // 2048), "C_GRAB_LEN = " + f32s(GRAB_LEN), "C_ONE = " + f32s(1.0)]
    dat = d.state + d.tail + d.linkrec + d.grabrec      # $50000: the state, $52000: entries 990-997, $52100: the links
    inc += ["DAT_STATE = 0", "DAT_TAIL = %d" % len(d.state), "DAT_LINKS = %d" % (len(d.state) + len(d.tail)),
            "TAIL_ENTRY = 990", "TAIL_LEN = %d" % len(d.tail)]
    with open(os.path.join(out, "particles.inc"), "w") as f:
        f.write("\n".join(inc) + "\n")
    for name, data in (("part_prog.bin", prog), ("part_tab.bin", bytes(tabs)), ("part_pal.bin", pal_bytes(pal)),
                       ("part_script.bin", d.script), ("part.bg", b"\0\0" + bg), ("part.dat", b"\0\0" + dat)):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
    print("particles: %d particles, %d links, %d bodies; the programs are %d entries of 512 (step %d, shake %d, the iteration %d)"
          % (d.n, d.nlinks, d.nbodies, d.entries, *[len(p) for _, p in d.progs]))
    if frames or count:
        h = Host(d)
        worst = 0
        for fr in range(max(frames + [count])):
            h.frame()
            worst = max(worst, len(h.pairs))
            if fr + 1 in frames:
                fb_png(os.path.join(out, "preview_%d.png" % (fr + 1)), h.picture(bg), pal)
        n = h.frames
        print("over %d frames on the host, a frame: %.0f tests of two particles, %.0f of them of one thing that does"
              " not touch itself, %.0f too far apart by x alone, %.0f near enough, %.0f of those linked, %.0f pairs in"
              " the list (%d at most)"
              % (n, h.tests / n, h.same / n, h.xfar / n, h.passed / n, h.linked / n, h.listed / n, worst)
              + "; %d links torn in all" % h.torn)
        print("the MCP, by the model's clocks, a frame: " + ", ".join(
            "%s %.3f ms" % (k, S.ms(v) / n) for k, v in h.clocks.items())
            + "; all of it %.2f ms" % (S.ms(sum(h.clocks.values())) / n))


if __name__ == "__main__":
    main()

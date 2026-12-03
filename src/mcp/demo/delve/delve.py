"""delve: the data of the DELVE demo, and the same game on the host.

A cave of 320 x 200 cells, a cell a pixel: rock, wood, sand, water, oil,
fire, smoke. An explorer with a staff of three spells (a digging spark, a
fireball, a stream of water), crates and barrels that are rigid bodies, a
jelly that is a soft body. (See README.md.)

    python3 delve.py [outdir]            writes what delve.asm needs
    python3 delve.py out --preview       the idle script on the host: out/preview.png, out/preview.mp4
    python3 delve.py out --quick         the same, pictures only, with counts
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
from stage0 import np, png, CLOCK                                   # noqa: E402
import stage0 as S                                                  # noqa: E402
import cellunit as C                                                # noqa: E402
import art as A                                                     # noqa: E402
import sound as SND                                                 # noqa: E402
from stage0 import reg, mem, add3, sub3, ein, eout, pset, pend, pidx, cin, cout, vout   # noqa: E402
from art import EMPTY, ROCK, WOOD, SAND, WATER, OIL, FIRE, SMOKE, LIFE, THICK, BEDROCK, DENSE   # noqa: E402

W, H = 320, 200                         # cells: columns, rows; a cell is a pixel
LINE = 256                              # a column's bytes in the state memory: 8 columns a 2 KB of the window
GRIDW = 0
BANKS = W * LINE // 2048                # the grid's 2 KB: 40
PARTW = W * LINE // 4                   # the particles' first word, after the grid
REC = 16                                # a particle's words
N = 128                                 # particles: 32 a 2 KB
PBANK = BANKS                           # the first of their four
STEPS, CSTEPS = 2, 3                    # a frame: steps of the particles, full steps of the cells,
LSTEPS = 1                              #   and passes that move only liquids (the flag)
CRATE = 3                               # the rare bit: 1 in 8

# ---------------------------------------------------------------- the materials
MOVES = (True, False, False, True, True, True, True, True)
HEAVY = (0, 9, 9, 3, 2, 1, -1, -2)      # what sinks under what: oil floats on water
FLOWS = (False, False, False, False, True, True, True, True)


def rule(b, r0, rare, flag):
    """a b over c d. r0: a coin; rare: 1 in 8; flag: a liquid pass, in which only liquids move, sideways,
    and in the upper row only over something: what makes water level and run into holes fast.
    Otherwise:
    Water beside fire puts it out (steam) and is warmed: warmed through it is steam itself. Oil
    beside fire catches, a cell now and then. Wood in a block with fire chars a step each time,
    and charred through it is fire. The event makes every cell of the block count: wood its fuel,
    fire its life, smoke its thickness down, water its warmth up."""
    q = b.m
    if flag:
        if FIRE in q or SMOKE in q:
            return
        for t, u in ((2, 3), (0, 1)):
            x, y = q[t], q[u]
            if x != y and MOVES[x] and MOVES[y] and (FLOWS[x] or FLOWS[y]) and SAND not in (x, y) \
                    and ((q[2] != EMPTY and q[3] != EMPTY) if t == 0 else (q[0] != EMPTY and q[1] != EMPTY)):
                b.swap(t, u)                # (the upper row over something, the lower one under something:
        return                              #   water in the air falls straight)
    r1 = r0
    fire, fuel = FIRE in q, WOOD in q or OIL in q
    if fire and WATER in q:
        for i in range(4):
            if q[i] == FIRE and r0:
                b.become(i, SMOKE)
        b.event = 1
    elif fire:
        for i in range(4):
            if q[i] == OIL and rare and r0:
                b.become(i, FIRE)
        if r0 and rare:                     # over a fire that is fed, a flame; over one that is not, smoke
            for i in (0, 1):
                if q[i] == EMPTY and q[i + 2] == FIRE:
                    b.become(i, FIRE if fuel else SMOKE)
                    break
        b.event = 1 if WOOD in q else r1      # (wood chars at every step it shares with fire)
    elif SMOKE in q and WATER not in q:
        b.event = rare
    q = b.m
    hold = FIRE in q and fuel
    still = True
    for t, u in ((0, 2), (1, 3)):           # down: the heavier of a column sinks; fire and smoke rise on a coin
        if MOVES[q[t]] and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]] and (HEAVY[q[u]] >= 0 or r0) \
                and not (hold and FIRE in (q[t], q[u])) and not (q[u] == FIRE and not rare):
            b.swap(t, u)
            still = False
    for t, u, side, under in ((0, 3, 1, 2), (1, 2, 0, 3)):      # aslant: what cannot sink slides
        if (MOVES[q[t]] and HEAVY[q[t]] > 0 and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]]
                and MOVES[q[side]] and HEAVY[q[t]] > HEAVY[q[side]] and HEAVY[q[under]] >= HEAVY[q[t]]
                and (q[t] != SAND or r1)):
            b.swap(t, u)
            still = False
            break
    for t, u in ((2, 3), (0, 1)):           # sideways, in a block where nothing fell: what flows
        x, y = q[t], q[u]
        if not still or x == y or not (MOVES[x] and MOVES[y]) or not (FLOWS[x] or FLOWS[y]) or SAND in (x, y):
            continue
        if FIRE in (x, y):                  # a flame seldom wanders: it stays by what it burns
            if hold or not rare:
                continue
        elif SMOKE in (x, y):
            if not r1:
                continue
        elif t == 0 and EMPTY in (q[2], q[3]):
            continue                        # a liquid: every step, and in the upper row only over something
        b.swap(t, u)
        break


def records():
    R = S.crecord
    return [R(S.BORN_K, 0, me=EMPTY), R(me=ROCK),
            R(S.BORN_SAME, 0, S.KEEP, S.LESS1, low=FIRE, me=WOOD),           # charred through, it burns
            R(S.BORN_RANDOM, 7, me=SAND),
            R(S.BORN_K, 0, S.KEEP, S.MORE1, high=SMOKE, me=WATER),          # warmed through, it is steam
            R(me=OIL),
            R(S.BORN_K, LIFE, S.KEEP, S.LESS1, low=SMOKE, me=FIRE),         # burnt down, it is smoke
            R(S.BORN_RANDOM, THICK, S.KEEP, S.LESS1, low=EMPTY, me=SMOKE)]  # thinned out, it is gone


_TABLE = None


def table():
    global _TABLE
    if _TABLE is None:
        path = os.path.join(HERE, "out", "table.npy")
        src = os.path.getmtime(__file__)
        if os.path.exists(path) and os.path.getmtime(path) > src:
            _TABLE = np.load(path)
        else:
            _TABLE = C.table(rule, by_columns=True)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            np.save(path, _TABLE)
    return _TABLE


# ---------------------------------------------------------------- the cave
FLOOR = 88                              # the first row of the floor the explorer walks on, up top
START = (30, FLOOR - 1)                 # its feet's cell
WALL_X = (112, 119)                     # the rock between the first tunnel and the chasm
CHASM = (119, 216)
POOL_Y = 176                            # the oil's top row
POST_X = (164, 168)                     # a wooden pillar under the bridge
CRATE_X = (158.0, 190.0)
D_FLOOR = 124                           # the room on the right: its floor; its ceiling, under the water
D_CEIL, RES_Y = 82, (30, 74)


def scene():
    """the grid as it starts, [x, y]"""
    rng = np.random.default_rng(31)
    x, y = np.mgrid[0:W, 0:H]
    n1 = A.noise(W, H, 9, 41).T
    n2 = A.noise(W, H, 3, 42).T
    tex = ((n1 * 7 + n2 * 9 + rng.random((W, H)) * 2.5) % A.ROCK_SHADES).astype(np.uint8)
    dense = A.noise(W, H, 14, 43).T > 0.72
    g = (ROCK | np.where(dense, DENSE + (tex & 3), tex).astype(np.uint8) << 3).astype(np.uint8)
    rough = (A.noise(W, H, 6, 44).T - 0.5) * 10                     # the walls' unevenness, in cells

    def carve(mask):
        g[mask] = EMPTY

    # the first room, where the explorer starts, and the tunnel to the chasm
    carve((((x - 40) / 30.0) ** 2 + ((y - 68) / 22.0) ** 2 < 1 + rough / 30) & (y < FLOOR))
    carve((x >= 62) & (x < WALL_X[0]) & (y >= 64 + rough / 3) & (y < FLOOR))
    # over the tunnel a pocket of sand on wooden planks
    pocket = (x >= 78) & (x < 104) & (y >= 40 + rough / 2) & (y < 61)
    g[pocket] = SAND | (rng.integers(0, 8, (W, H)).astype(np.uint8) << 3)[pocket]
    planks = (x >= 74) & (x < 108) & (y >= 61) & (y < 64)
    g[planks] = WOOD | (A.FUEL_LO + (x // 6) % 3).astype(np.uint8)[planks] << 3
    # the chasm
    carve((x >= CHASM[0] + rough / 2) & (x < CHASM[1] - rough / 2) & (y >= 26 + rough) & (y < 196))
    # its pool of oil, between two banks
    banks = ((x < 132) | (x >= 202)) & (y >= POOL_Y - 4)
    g[banks & (x >= CHASM[0] - 6) & (x < CHASM[1] + 6) & (y < 197)] = ROCK | 5 << 3
    pool = (x >= 132) & (x < 202) & (y >= POOL_Y) & (y < 197)
    g[pool] = OIL | (rng.integers(0, 8, (W, H)).astype(np.uint8) << 3)[pool]
    # the bridge, and a pillar under it that stands in the oil
    g[(x >= CHASM[0] - 4) & (x < CHASM[1] + 4) & (y >= FLOOR) & (y < FLOOR + 3)] = WOOD | 5 << 3
    g[(x >= POST_X[0]) & (x < POST_X[1]) & (y >= FLOOR + 3) & (y < 197)] = WOOD | 5 << 3
    # on the right: a tunnel at the bridge's height into a room, and over the room a reservoir
    carve((x >= CHASM[1] - 4) & (x < 240) & (y >= 64 + rough / 3) & (y < FLOOR))
    carve((x >= 236) & (x < 312 + rough / 3) & (y >= D_CEIL + rough / 4) & (y < D_FLOOR + rough / 5))
    ramp = (x >= 236) & (x < 262) & (y >= FLOOR + (x - 236) * (D_FLOOR - FLOOR) / 26.0) & (y < D_FLOOR + 6)
    g[ramp & (g == EMPTY)] = ROCK | 3 << 3
    res = (x >= 247) & (x < 314) & (y >= RES_Y[0]) & (y < RES_Y[1])
    g[res] = WATER
    # the frame: bedrock
    frame = (x < 3) | (x >= W - 3) | (y < 3) | (y >= H - 3)
    g[frame] = ROCK | BEDROCK << 3
    return g


# ---------------------------------------------------------------- the particles
# A particle: 16 words. Where it is and was (its speed is the difference); PIX its pixel and
# STAT the material it stands in and whether it is on the ground, both written by the program for
# the 45GS02; the halves 1/mass and radius (where mcp4/particles.py's links and contacts look);
# KIND: 0 nothing, 1 a body's, 2 a grain, 4 a spell, -1 a spell that has hit; IX, IY a push the
# 45GS02 gives, used once; WANT the pace a walker keeps on the ground; CTRL a walker's half width
# (0: not one); GRAV, VM its gravity and greatest speed; BUOY what lifts it in a liquid; HH a
# body's height (it looks at the cell under its feet and the one at its head), or a grain's CARRY:
# the cell byte it leaves where it lands
X, Y, OX, OY, PIX, STAT, HALVES, KIND, IX, IY, WANT, CTRL, GRAV, VM, BUOY, HH = range(16)
CARRY = HH
HW, HR = 12, 13                         # the halves' places, as particles.py has them
IN_H, GROUND_H = 10, 11                 # STAT's two s12.4 halves
K_NONE, K_BODY, K_GRAIN, K_SPELL, K_HIT = 0.0, 1.0, 2.0, 4.0, -1.0
DAMP, FRIC, DRAG = 0.996, 0.6, 0.85
G_BODY, G_GRAIN = 0.04, 0.05
VM_BODY, VM_GRAIN, VM_SPELL = 0.9, 1.2, 2.0

PLAYER = 0
CRATES = (1, 5)                         # two crates: four corners each
BARRELS = (9, 13)                       # two barrels: four corners each
JELLY = 17                              # the jelly: a ring of 8 and its middle
J_RING, J_R = 8, 5.0
N_BODY = 26
SPELLS = 26                             # 8 slots for spells in flight
N_SPELL = 8
GRAINS = SPELLS + N_SPELL               # the rest: grains
WALK, JUMP, SWIM = 0.5, -1.35, -0.07


def bodies():
    """the bodies' particles as they start: [x, y, 1/mass, radius, grav, vmax, buoy, ctrl, hh]; links
    [a, b, length, stiffness]; the pairs that may touch"""
    pts, links, groups = [], [], []

    def add(x, y, r, buoy, ctrl=0.0, hh=0.0, vm=VM_BODY):
        pts.append((x, y, 1.0, r, G_BODY, vm, buoy, ctrl, hh))

    def rigid(a, n, k=1.0):
        for i in range(a, a + n):
            for j in range(i + 1, a + n):
                links.append((i, j, float(np.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])), k))

    add(START[0] + 0.5, START[1] + 0.9, 3.0, 0.035, 2.0, 9.0, 1.35)
    groups.append([PLAYER])
    for cx in CRATE_X:                                              # the crates, on the bridge
        a = len(pts)
        for dx, dy in ((-3, -6), (3, -6), (3, 0), (-3, 0)):
            add(cx + dx, FLOOR - 0.6 + dy, 1.0, 0.07)
        rigid(a, 4)
        groups.append(list(range(a, a + 4)))
    for cx in (142.0, 194.0):                                       # the barrels, afloat in the oil
        a = len(pts)
        for dx, dy in ((-2.5, -8), (2.5, -8), (2.5, 0), (-2.5, 0)):
            add(cx + dx, POOL_Y + 2.5 + dy, 1.0, 0.065)
        rigid(a, 4)
        groups.append(list(range(a, a + 4)))
    a = len(pts)                                                    # the jelly, in the room on the right
    jx, jy = 286.0, D_FLOOR - 7.0
    for i in range(J_RING):
        t = 2 * np.pi * i / J_RING
        add(jx + J_R * np.cos(t), jy + J_R * np.sin(t), 1.5, 0.05)
    add(jx, jy, 1.5, 0.05)
    for i in range(J_RING):
        d = lambda p, q: float(np.hypot(pts[p][0] - pts[q][0], pts[p][1] - pts[q][1]))
        links.append((a + i, a + (i + 1) % J_RING, d(a + i, a + (i + 1) % J_RING), 0.5))
        links.append((a + i, a + J_RING, d(a + i, a + J_RING), 0.3))
        if i < J_RING // 2:
            links.append((a + i, a + i + J_RING // 2, d(a + i, a + i + J_RING // 2), 0.15))
    groups.append(list(range(a, a + J_RING + 1)))
    assert len(pts) == N_BODY
    gid = {i: k for k, gr in enumerate(groups) for i in gr}
    pairs = [(i, j) for i in range(N_BODY) for j in range(i + 1, N_BODY) if gid[i] != gid[j]]
    return pts, links, pairs, groups


PTS, LINKS, PAIRS, GROUPS = bodies()
LINKS_AT = 0
PAIRS_AT = 16 * len(LINKS)
LINK_TIMES = 3
BODY_LINKS = {k: [i for i, (a, b, _, _) in enumerate(LINKS) if a in gr] for k, gr in enumerate(GROUPS)}
BODY_PAIRS = {k: [i for i, (a, b) in enumerate(PAIRS) if a in gr or b in gr] for k, gr in enumerate(GROUPS)}


def lists():
    at = lambda i: PARTW + REC * i
    b = b"".join(struct.pack("<HHffI", at(a), at(c), d, k, 0) for a, c, d, k in LINKS)
    return b + b"".join(struct.pack("<HHI", at(a), at(c), 0) for a, c in PAIRS)


def part_bytes():
    """the particles' records as the game starts: the bodies; the rest nothing"""
    rec = np.zeros((N, REC), np.float32)
    for i, (x, y, w, r, g, vm, buoy, ctrl, hh) in enumerate(PTS):
        rec[i, [X, Y, OX, OY]] = (x, y, x, y)
        rec[i, KIND], rec[i, GRAV], rec[i, VM], rec[i, BUOY], rec[i, CTRL], rec[i, HH] = K_BODY, g, vm, buoy, ctrl, hh
    b = bytearray(rec.tobytes())
    for i, (x, y, w, r, *_) in enumerate(PTS):
        b[REC * 4 * i + 24:REC * 4 * i + 28] = struct.pack("<HH", S.f32(w) >> 16, S.f32(r) >> 16)
    return bytes(b)


# ---------------------------------------------------------------- the program
def p_step():
    """A pass is a step of everything. P1: a particle; P2: a column of the grid; P3: the grid.
    C0 counts the pairs, C1 the links, C2 the particles, C3 the times over the links. MCTRL
    rounds toward minus infinity: a place made from a number is its floor."""
    import particles as PT
    p = S.Prog()
    LESS, GREATER, EQUAL = S.LESS, S.GREATER, S.EQUAL
    # ---- each goes on as it went, and falls; what the 45GS02 pushes it by; a walker on the
    # ground keeps its pace; in a liquid, slowed and lifted
    p(pset(1, PARTW), mem("FMOVE", 15, DAMP), mem("FMOVE", 14, 0.0))
    p.label("move")
    p(ein(4, 1, KIND), mem("FCMP", 4, 0.5))
    p.jump(LESS, "mnext")
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY), eout(0, 1, OX), eout(1, 1, OY),
      sub3(5, 0, 2), sub3(6, 1, 3), reg("FMUL", 5, 15), reg("FMUL", 6, 15),
      ein(7, 1, IX), ein(8, 1, IY), reg("FADD", 5, 7), reg("FADD", 6, 8), eout(14, 1, IX), eout(14, 1, IY),
      ein(9, 1, GRAV), reg("FADD", 6, 9),
      ein(10, 1, IN_H, S.S12_4), mem("FCMP", 10, 3.5))
    p.jump(LESS, "dry")
    p(mem("FCMP", 10, 5.5))
    p.jump(GREATER, "dry")
    p(mem("FMUL", 5, DRAG), mem("FMUL", 6, DRAG), ein(11, 1, BUOY), reg("FSUB", 6, 11))
    p.label("dry")
    p(ein(11, 1, CTRL), mem("FCMP", 11, 0.0))                       # a walker: its pace when it wants one,
    p.jump(EQUAL, "clamp")
    p(ein(12, 1, WANT), mem("FCMP", 12, 0.0))
    p.jump(LESS | GREATER, "pace")
    p(ein(13, 1, GROUND_H, S.S12_4), mem("FCMP", 13, 0.5))          #   and on the ground it stands when it wants none
    p.jump(LESS, "clamp")
    p.label("pace")
    p(reg("FMOVE", 5, 12))
    p.label("clamp")
    p(ein(12, 1, VM), reg("FMOVE", 13, 12), mem("FMUL", 13, -1.0),
      reg("FMIN", 5, 12), reg("FMAX", 5, 13), reg("FMIN", 6, 12), reg("FMAX", 6, 13),
      reg("FADD", 0, 5), reg("FADD", 1, 6), eout(0, 1, X), eout(1, 1, Y))
    p.label("mnext")
    p(pset(1, REC, rel=True))
    p.loop(2, "move")
    # ---- the links: the crates and the barrels stiff, the jelly soft; LINK_TIMES times over
    p.label("links")
    p(S.lset(LINKS_AT, 3))
    p.label("link")
    p(*PT.p_link()[:-1])
    p.loop(1, "link")
    p.loop(3, "links")
    # ---- bodies that touch are pushed apart
    c = PT.p_contact()
    p(S.lset(PAIRS_AT, 0))
    p.label("pair")
    p(*c[:16])
    p.jump(GREATER | EQUAL, "apart")
    p(*c[18:-1])
    p.label("apart")
    p.loop(0, "pair")
    # ---- the cells
    p(pset(1, PARTW), mem("FMOVE", 14, 0.0))
    p.label("cell")
    p(ein(4, 1, KIND), mem("FCMP", 4, 0.5))
    p.jump(LESS, "cnext")
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY),
      mem("FMAX", 0, 2.0), mem("FMIN", 0, W - 2.5), mem("FMAX", 1, 2.0), mem("FMIN", 1, H - 2.5),
      mem("FCMP", 4, 1.5))
    p.jump(GREATER, "loose")

    def test(xr, yr):
        """F9 > 0: the body's feet at (Fxr + F11, Fyr) or its head HH higher is in rock, wood or sand"""
        p(add3(6, xr, 11), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)), pidx(2, 3, 6),
          cin(7, 2, yr), sub3(9, yr, 13), cin(8, 2, 9),
          reg("FMOVE", 5, 7), mem("FSUB", 5, 0.5), reg("FMOVE", 6, 7), mem("FSUBR", 6, 3.5), reg("FMUL", 5, 6),
          reg("FMOVE", 6, 8), mem("FSUB", 6, 0.5), reg("FMOVE", 15, 8), mem("FSUBR", 15, 3.5), reg("FMUL", 6, 15),
          reg("FMAX", 5, 6), reg("FMOVE", 9, 5), mem("FCMP", 9, 0.0))

    # a body: its leading edge (a walker's half width, the way it goes) and its height
    p(ein(10, 1, CTRL), sub3(11, 0, 2), mem("FMUL", 11, 64.0), reg("FMIN", 11, 10),
      reg("FMOVE", 12, 10), mem("FMUL", 12, -1.0), reg("FMAX", 11, 12), ein(13, 1, HH))
    test(0, 1)                                                      # where it went: free?
    p.jump(GREATER, "b2")
    p(eout(14, 1, GROUND_H, S.S12_4))
    p.jump(0, "bout")
    p.label("b2")
    test(0, 3)                                                      # across only: free? It stands, or bumped its head
    p.jump(GREATER, "b3")
    p(mem("FMOVE", 12, 0.0), reg("FCMP", 1, 3))
    p.skip(LESS | EQUAL)
    p(mem("FMOVE", 12, 1.0))
    p.land()
    p(eout(12, 1, GROUND_H, S.S12_4),
      reg("FMOVE", 1, 3), reg("FRINT", 1, 1), mem("FADD", 1, 0.99), reg("FMOVE", 3, 1),    # on the floor's top
      sub3(12, 0, 2), mem("FMUL", 12, FRIC), sub3(2, 0, 12))                                # rubbing
    p.jump(0, "bout")
    p.label("b3")
    p(mem("FCMP", 10, 0.0))                                         # a walker on the ground steps up a cell, or two
    p.jump(EQUAL, "b4")
    p(ein(12, 1, GROUND_H, S.S12_4), mem("FCMP", 12, 0.5))          #   (in the air it would climb a ragged wall)
    p.jump(LESS, "b4")
    for up in (1.0, 2.0):
        p(reg("FMOVE", 15, 3), mem("FSUB", 15, up))
        test(0, 15)
        p.jump(GREATER, "up%d" % up)
        p(reg("FMOVE", 1, 3), mem("FSUB", 1, up), reg("FMOVE", 3, 1))
        p.jump(0, "bout")
        p.label("up%d" % up)
    for edge in ("lead", "mid"):                                    # down only: at its leading edge (down a slope
        p.label("b4" if edge == "lead" else "b4m")                  #   under an overhang it slides on), else at its
        if edge == "mid":                                           #   middle (a bump of a wall under its front foot
            p(reg("FMOVE", 11, 14))                                 #   does not hold it)
        test(2, 1)
        p.jump(GREATER, "b4m" if edge == "lead" else "b5")
        p(reg("FMOVE", 0, 2), eout(14, 1, GROUND_H, S.S12_4))
        p.jump(0, "bout")
    p.label("b5")                                                   # neither: it stays; on the ground if it was falling
    p(mem("FMOVE", 12, 0.0), reg("FCMP", 1, 3))                     #   (in a pit, pushing at its side: it may jump out)
    p.skip(LESS | EQUAL)
    p(mem("FMOVE", 12, 1.0))
    p.land()
    p(eout(12, 1, GROUND_H, S.S12_4), reg("FMOVE", 0, 2), reg("FMOVE", 1, 3))
    p.label("bout")
    p(eout(0, 1, X), eout(1, 1, Y), eout(2, 1, OX), eout(3, 1, OY),
      reg("FMOVE", 6, 0), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)), pidx(2, 3, 6), cin(7, 2, 1))
    p.jump(0, "pix")
    # ---- a grain or a spell: does it hit rock, wood, sand, water or oil?
    p.label("loose")
    p(reg("FMOVE", 6, 0), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)), pidx(2, 3, 6), cin(7, 2, 1),
      reg("FMOVE", 5, 7), mem("FSUB", 5, 0.5), reg("FMOVE", 6, 7), mem("FSUBR", 6, 5.5), reg("FMUL", 5, 6),
      mem("FCMP", 5, 0.0))
    p.jump(GREATER, "hit")
    p(eout(0, 1, X), eout(1, 1, Y))
    p.jump(0, "pix")
    p.label("hit")
    p(mem("FCMP", 4, 3.0))
    p.jump(GREATER, "spell")
    p(reg("FMOVE", 6, 2), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)), pidx(2, 3, 6), cin(8, 2, 3),
      mem("FCMP", 8, 0.5))                                          # a grain: into the cell it came from, if that is empty
    p.jump(GREATER, "gone")
    p(ein(9, 1, CARRY), cout(9, 2, 3, S.BYTE))
    p.label("gone")
    p(eout(14, 1, KIND))
    p.jump(0, "cnext")
    p.label("spell")                                                # a spell: it stops where it hit, for the 45GS02
    p(mem("FMOVE", 9, K_HIT), eout(9, 1, KIND), eout(0, 1, X), eout(1, 1, Y))
    p.label("pix")
    p(vout(0, S.V_S16, 4 * PIX, 1), vout(1, S.V_S16, 4 * PIX + 2, 1), eout(7, 1, IN_H, S.S12_4))
    p.label("cnext")
    p(pset(1, REC, rel=True))
    p.loop(2, "cell")
    p(pend())
    return p


# ---------------------------------------------------------------- the 45GS02's tables
F32 = lambda v: struct.unpack("<f", struct.pack("<f", v))[0]
AIM = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]       # right, then clockwise
AIM_OF = {(dx, dy): i for i, (dx, dy) in enumerate(AIM)}
UNIT = [(dx / np.hypot(dx, dy), dy / np.hypot(dx, dy)) for dx, dy in AIM]
HAND = (0, -4)                          # the staff from the feet: its hand,
TIP = [(int(round(5 * ux)), HAND[1] + int(round(5 * uy))) for ux, uy in UNIT]      # and its tip
DIG, BALL, HOSE = range(3)              # the spells
SPEED = (1.8, 1.4)
SPELL_G = (0.0, 0.016)
COOL = (10, 14, 0)
RANGE = (12, 60)                        # frames a spell flies before it fizzles
HOSE_SPEED, HOSE_N = 1.1, 2
SPELL_V = [[(F32(s * ux), F32(s * uy)) for ux, uy in UNIT] for s in SPEED]
HOSE_V = [[(F32(HOSE_SPEED * ux + j), F32(HOSE_SPEED * uy + k - 0.12)) for j, k in
           ((-0.08, 0.05), (0.06, -0.07), (0.0, 0.1), (0.1, 0.0))] for ux, uy in UNIT]

# blasts: a radius, the grains it may throw, how fast; how far it pushes bodies (a shift), harm
B_DIG, B_FIRE, B_BIG = range(3)
B_R = (6, 4, 13)
B_GRAINS = (14, 10, 28)
B_SPEED = (0.7, 0.6, 1.1)
B_SHIFT = (1, 1, 2)
B_HARM = (0, 10, 30)
B_JELLY = (20, 35, 100)
SPAN = {r: [int(np.sqrt(r * r - dy * dy)) for dy in range(-r, r + 1)] for r in set(B_R)}
JIT = (-1, 0, 0, 1)


def _dirs(s):
    t = []
    for iy in range(-4, 5):
        for ix in range(-4, 5):
            d = np.hypot(ix, iy)
            ux, uy = (ix / d, iy / d) if d else (0.0, -1.0)
            t.append((F32(s * ux), F32(s * uy - 0.35 * s)))
    return t


BLAST_V = [_dirs(s) for s in B_SPEED]
HEALTH = 64
JELLY_HP, HOP_EVERY, HOP_V, HOP_UP = 60, 90, 0.5, -0.9
TOUCH_COOL, KNOCK = 30, (0.35, -0.4)
BURN_TO_BREAK = 50
RESPAWN = 120
EMBER = FIRE | LIFE << 3
SAWDUST = SAND | 3 << 3                 # what the spark makes of wood
BARREL_OIL = 12                         # grains of oil a barrel throws
NSFX = 16                               # sound effects a frame may ask for


class Rng:
    """a 16-bit Galois LFSR; its low byte"""

    def __init__(self):
        self.s = 0xACE1

    def __call__(self):
        s = self.s
        s = (s >> 1) ^ (0xB400 if s & 1 else 0)
        self.s = s
        return s & 255


# ---------------------------------------------------------------- the script, when no one plays
J_UP, J_DOWN, J_LEFT, J_RIGHT, J_FIRE = 1, 2, 4, 8, 16
KEY1 = 32                               # 32, 64, 96: the spells chosen with 1, 2, 3
TO = 0                                  # (TO, input, x): that input until the explorer's feet are at column x
SCRIPT = [                              # (frames, input)
    (40, 0),
    (TO, J_RIGHT, 106),                 # along the tunnel, under the planks, to the rock
    (1, KEY1 * 1), (20, J_FIRE | J_RIGHT), (8, 0),                  # the spark through it,
    (1, J_RIGHT | J_UP), (TO, J_RIGHT, 119),                        #   and a jump out of the hole
    (1, KEY1 * 2), (1, J_FIRE | J_UP | J_LEFT), (4, 0),             # a fireball back at the planks
    (TO, J_RIGHT, 138), (1, J_RIGHT | J_UP),                        # over the crates
    (TO, J_RIGHT, 170), (1, J_RIGHT | J_UP),
    (TO, J_RIGHT, 224), (1, J_LEFT), (20, 0),
    (1, J_FIRE | J_DOWN | J_LEFT), (40, 0),                         # the bridge alight behind it
    (TO, J_RIGHT, 252), (10, 0),        # down into the room on the right: the jelly
    (1, J_FIRE | J_RIGHT), (20, 0), (1, J_FIRE | J_RIGHT), (20, 0), (1, J_FIRE | J_RIGHT), (60, 0),
    (TO, J_RIGHT, 272), (10, 0),
    (1, KEY1 * 1), (30, J_FIRE | J_UP),                             # the spark up into the reservoir
    (TO, J_LEFT, 236), (1, J_RIGHT), (150, 0),                      # and away from the flood
    (1, KEY1 * 3), (60, J_FIRE | J_LEFT | J_UP), (200, 0),          # water on what still burns
]
T_END = None


# ---------------------------------------------------------------- the host's game
class Host:
    """the demo's frames on the model: the MCP's part on mcp4's model with clocks, the 45GS02's here"""

    def __init__(self):
        u = self.u = S.Unit(17)
        u.table(table())
        u.records(records())
        u.cmd(S.setctrl(1), pset(3, GRIDW), S.cset(S.CWORDS, H // 4), S.cset(S.CPAIRS, W // 2),
              S.cset(S.CSTRIDE, LINE // 4), S.csel(S.COIN, S.RARE, S.FLAG), S.crate(0, CRATE, 0))
        self.mem = u.smem[:W * LINE].reshape(W, LINE)
        self.rec = u.words(4 * PARTW, REC * N).reshape(N, REC)
        self.raw = u.smem[4 * PARTW:4 * PARTW + 4 * REC * N].reshape(N, 4 * REC)
        self.prog = u.load(p_step())
        self.entries = u.at
        u.vin[:len(lists())] = np.frombuffer(lists(), np.uint8)
        u.cmd(S.pcnt(0, len(PAIRS)), S.pcnt(1, len(LINKS)), S.pcnt(2, N), S.pcnt(3, LINK_TIMES))
        self.frames = 0
        self.clocks = 0
        self.reset = True
        self.sound = SND.Sound()

    def grid(self):
        return self.mem[:, :H]

    # -- the window
    def cell(self, x, y):
        return int(self.mem[x, y])

    def put(self, x, y, b):
        self.mem[x, y] = b

    def wf(self, i, word, v):
        self.rec[i, word] = v

    def whalf(self, i, half, v):
        self.raw[i, 2 * half:2 * half + 2] = np.frombuffer(struct.pack("<H", S.f32(v) >> 16), np.uint8)

    def cut_links(self, body):
        """its links' stiffness 0; its pairs a particle with itself, which pushes nothing"""
        for k in BODY_LINKS[body]:
            self.u.vin[16 * k + 8:16 * k + 12] = 0
        for k in BODY_PAIRS[body]:
            at = PAIRS_AT + 8 * k
            self.u.vin[at + 2:at + 4] = self.u.vin[at:at + 2]

    # -- what the program left
    def read(self):
        r = self.raw
        self.kind = r[:, 4 * KIND + 3].copy()                       # 0 nothing, $3F a body's, $40 a grain or spell, $BF hit
        self.px = r[:, 16:18].copy().view("<i2")[:, 0].astype(int)
        self.py = r[:, 18:20].copy().view("<i2")[:, 0].astype(int)
        self.inm = r[:, 20].astype(int) >> 4                        # (s12.4: the material x 16)
        self.ground = r[:, 22] != 0

    def start(self):
        self.mem[:] = 0
        self.mem[:, :H] = scene()
        self.raw[:] = np.frombuffer(part_bytes(), np.uint8).reshape(N, 4 * REC)
        self.u.vin[:len(lists())] = np.frombuffer(lists(), np.uint8)
        self.t = 0
        self.at, self.left = 0, SCRIPT[0][0]
        self.rnd = Rng()
        self.health, self.dead = HEALTH, 0
        self.facing, self.aim, self.cool, self.spell = 1, 7, 0, DIG
        self.walking = False
        self.alive = [True] * len(GROUPS)                           # player, crates, barrels, jelly
        self.burn = [0] * len(GROUPS)
        self.jhp, self.jtimer, self.touch = JELLY_HP, 0, 0
        self.blasts = []                                            # (x, y, kind) to come at the next frame's start
        self.gcol = np.zeros(N, np.uint8)                           # a grain's colour: the byte it carries
        self.cursor = GRAINS
        self.bspell = [0] * N
        self.blife = [0] * N
        self.joy = 0
        self.steps = 0
        self.read()

    def script(self):
        n, joy = SCRIPT[self.at][:2]
        if n == TO:                                                 # until the explorer is there
            x = SCRIPT[self.at][2]
            if (self.px[PLAYER] >= x) if joy & J_RIGHT else (self.px[PLAYER] <= x):
                self.left = 1
            else:
                return joy
        self.left -= 1
        if not self.left:
            self.at += 1
            if self.at == len(SCRIPT):
                self.at = 0
                self.reset = True
            self.left = SCRIPT[self.at][0]
        return joy

    # -- particles
    def spawn_grain(self, x, y, byte, ix, iy):
        """a grain at cell (x, y), pushed by (ix, iy): into the next free slot; False if none is"""
        for _ in range(N - GRAINS):
            i = self.cursor
            self.cursor = GRAINS if self.cursor == N - 1 else self.cursor + 1
            if self.kind[i] == 0:
                fx, fy = x + 0.5, y + 0.5
                for w, v in ((X, fx), (Y, fy), (OX, fx), (OY, fy), (IX, ix), (IY, iy), (KIND, K_GRAIN),
                             (GRAV, G_GRAIN), (VM, VM_GRAIN), (CARRY, float(byte)), (CTRL, 0.0), (BUOY, 0.0),
                             (WANT, 0.0), (STAT, 0.0), (PIX, 0.0), (HALVES, 0.0)):     # (all 64 bytes: one DMA job)
                    self.wf(i, w, v)
                self.kind[i] = 0x40
                self.gcol[i] = byte
                return True
        return False

    def cast(self):
        px, py = int(self.px[PLAYER]), int(self.py[PLAYER])
        tx, ty = px + TIP[self.aim][0], py + TIP[self.aim][1]
        if self.spell == HOSE:
            self.ask("hiss")
            for k in range(HOSE_N):
                ix, iy = HOSE_V[self.aim][self.rnd() & 3]
                self.spawn_grain(tx, ty, WATER, ix, iy)
            return
        for i in range(SPELLS, SPELLS + N_SPELL):
            if self.kind[i] == 0:
                ix, iy = SPELL_V[self.spell][self.aim]
                fx, fy = tx + 0.5, ty + 0.5
                for w, v in ((X, fx), (Y, fy), (OX, fx), (OY, fy), (IX, ix), (IY, iy), (KIND, K_SPELL),
                             (GRAV, SPELL_G[self.spell]), (VM, VM_SPELL), (CTRL, 0.0), (BUOY, 0.0), (WANT, 0.0),
                             (STAT, 0.0)):
                    self.wf(i, w, v)
                self.kind[i] = 0x40
                self.bspell[i] = self.spell
                self.blife[i] = RANGE[self.spell]
                self.cool = COOL[self.spell]
                self.ask("zap" if self.spell == DIG else "whoosh")
                return

    def break_body(self, k, byte):
        """body k falls apart: its particles are grains that leave `byte`, its links gone"""
        self.alive[k] = False
        self.cut_links(k)
        for i in GROUPS[k]:
            self.wf(i, KIND, K_GRAIN)
            self.wf(i, GRAV, G_GRAIN)
            self.wf(i, VM, VM_GRAIN)
            self.wf(i, CARRY, float(byte))
            self.wf(i, CTRL, 0.0)
            self.whalf(i, HW, 0.0)
            self.whalf(i, HR, 0.0)
            self.kind[i] = 0x40
            self.gcol[i] = byte

    def middle(self, k):
        gr = GROUPS[k]
        return int(self.px[gr[-1 if k == len(GROUPS) - 1 else 0]] + self.px[gr[2 % len(gr)]]) >> 1, \
            int(self.py[gr[-1 if k == len(GROUPS) - 1 else 0]] + self.py[gr[2 % len(gr)]]) >> 1

    def blast(self, cx, cy, kind):
        self.ask(("dig", "burst", "boom")[kind])
        r, left = B_R[kind], B_GRAINS[kind]
        span = SPAN[r]
        for dx in range(-r, r + 1):                                 # (by columns: a column is one place in the window)
            x = cx + dx
            if x < 3 or x > W - 4:
                continue
            s = span[dx + r]
            for dy in range(-s, s + 1):
                y = cy + dy
                if y < 3 or y > H - 4:
                    continue
                b = self.cell(x, y)
                m, v = b & 7, b >> 3
                if m == ROCK:
                    if v == BEDROCK or (v >= DENSE and kind != B_BIG):
                        continue
                    self.put(x, y, EMPTY)
                    if self.rnd() < 20 and left:
                        left -= self.grain_from(x, y, SAND | (v & 7) << 3, dx, dy, kind)
                elif m == WOOD:
                    if kind == B_DIG:                       # dug: sawdust, which falls (a chip of wood would stay
                        self.put(x, y, EMPTY)               #   where it landed, in the air too)
                        if self.rnd() < 64 and left:
                            left -= self.grain_from(x, y, SAWDUST, dx, dy, kind)
                    else:
                        self.put(x, y, EMBER)
                elif m in (SAND, WATER, OIL):
                    if left and self.grain_from(x, y, b, dx, dy, kind):
                        left -= 1
                        self.put(x, y, EMPTY)
                elif m == EMPTY:
                    if kind != B_DIG:
                        if self.rnd() < 128:
                            self.put(x, y, EMBER)
                    elif self.rnd() < 24:
                        self.put(x, y, SMOKE | 6 << 3)
        # bodies pushed, harmed, set off
        sh, reach = B_SHIFT[kind], 2 * r
        for k, gr in enumerate(GROUPS):
            if not self.alive[k]:
                continue
            near = False
            for i in gr:
                dx, dy = int(self.px[i]) - cx, int(self.py[i]) - cy
                if abs(dx) <= reach and abs(dy) <= reach:
                    near = True
                    ix, iy = max(-4, min(4, dx >> sh)), max(-4, min(4, dy >> sh))
                    vx, vy = BLAST_V[kind][(iy + 4) * 9 + ix + 4]
                    self.wf(i, IX, vx)
                    self.wf(i, IY, vy)
            if not near:
                continue
            if k == 0:
                if self.dead == 0 and abs(int(self.px[0]) - cx) <= r + 3 and abs(int(self.py[0]) - 5 - cy) <= r + 6:
                    self.hurt(B_HARM[kind])
            elif k in (1, 2):                                       # a crate
                if kind == B_BIG:
                    self.break_body(k, EMBER)
                elif kind == B_DIG:
                    self.break_body(k, SAWDUST)
                else:
                    self.burn[k] += BURN_TO_BREAK // 2
            elif k in (3, 4):                                       # a barrel: it goes off, at the next frame
                self.alive[k] = False
                self.blasts.append(self.middle(k) + (B_BIG, k))
            else:
                self.jhp = max(0, self.jhp - B_JELLY[kind])

    def hurt(self, n):
        self.health = max(0, self.health - n)

    def grain_from(self, x, y, b, dx, dy, kind):
        j = self.rnd()
        ix = max(-4, min(4, dx + JIT[j & 3]))
        iy = max(-4, min(4, dy + JIT[j >> 2 & 3]))
        vx, vy = BLAST_V[kind][(iy + 4) * 9 + ix + 4]
        return 1 if self.spawn_grain(x, y, b, vx, vy) else 0

    # -- a frame
    def events(self, joy):
        before = self.health
        self.events_(joy)
        if self.health < before:
            self.ask("hurt")

    def events_(self, joy):
        if joy >> 5:
            self.spell = (joy >> 5) - 1
        p = PLAYER
        if self.dead:
            self.dead -= 1
            if self.dead == 0:                                      # again at the start
                self.health = HEALTH
                fx, fy = START[0] + 0.5, START[1] + 0.9
                for w, v in ((X, fx), (Y, fy), (OX, fx), (OY, fy), (IX, 0.0), (IY, 0.0), (WANT, 0.0)):
                    self.wf(p, w, v)
        else:
            dx = (1 if joy & J_RIGHT else 0) - (1 if joy & J_LEFT else 0)
            dy = (1 if joy & J_DOWN else 0) - (1 if joy & J_UP else 0)
            if dx:
                self.facing = dx
            if joy & J_FIRE:
                self.walking = False
                self.wf(p, WANT, 0.0)
                self.aim = AIM_OF[(dx, dy)] if dx or dy else (0 if self.facing > 0 else 4)
                if self.cool == 0:
                    self.cast()
            else:
                self.walking = dx != 0
                self.wf(p, WANT, WALK * dx)
                self.aim = 7 if self.facing > 0 else 5
                if dx and self.ground[p]:                   # a step now and then
                    self.steps += 1
                    if self.steps == SND.STEP_EVERY:
                        self.steps = 0
                        self.ask("step")
                else:
                    self.steps = SND.STEP_EVERY - 1
                if dy < 0:
                    if self.ground[p]:
                        self.wf(p, IY, JUMP)
                        self.ask("jump")
                    elif self.inm[p] in (WATER, OIL):
                        self.wf(p, IY, SWIM)
            if self.cool:
                self.cool -= 1
            if self.inm[p] == FIRE:
                self.hurt(1)
            if self.health == 0:
                self.dead = RESPAWN
                px, py = int(self.px[p]), int(self.py[p])
                for k in range(8):
                    x, y = px + (k & 3) - 2, py - 2 * (k >> 2) - 3
                    if self.cell(x, y) == EMPTY:
                        self.put(x, y, SMOKE | 12 << 3)
                fx, fy = 8.5, 10.5                                  # out of the way until it comes again
                for w, v in ((X, fx), (Y, fy), (OX, fx), (OY, fy), (WANT, 0.0)):
                    self.wf(p, w, v)
        # the jelly
        k = len(GROUPS) - 1
        if self.alive[k]:
            gr = GROUPS[k]
            mid = gr[-1]
            self.jtimer = min(self.jtimer + 1, HOP_EVERY)
            dx = int(self.px[PLAYER]) - int(self.px[mid])
            dy = int(self.py[PLAYER]) - int(self.py[mid])
            if self.jtimer >= HOP_EVERY and not self.dead and abs(dx) < 120 and any(self.ground[i] for i in gr):
                self.jtimer = 0
                self.ask("hop")
                for i in gr:
                    self.wf(i, IX, HOP_V if dx > 0 else -HOP_V)
                    self.wf(i, IY, HOP_UP)
            if self.touch:
                self.touch -= 1
            if not self.dead and abs(dx) < 8 and abs(dy) < 10:
                self.hurt(1)
                if not self.touch:
                    self.touch = TOUCH_COOL
                    self.wf(PLAYER, IX, KNOCK[0] if dx > 0 else -KNOCK[0])
                    self.wf(PLAYER, IY, KNOCK[1])
            for i in gr:
                if self.inm[i] == FIRE and self.jhp:
                    self.jhp -= 1
            if self.jhp == 0:
                self.break_body(k, WATER)
        # crates burn, barrels go off
        for k in (1, 2):
            if self.alive[k]:
                if any(self.inm[i] == FIRE for i in GROUPS[k]):
                    self.burn[k] += 1
                elif self.burn[k]:
                    self.burn[k] += 1
                if self.burn[k] >= BURN_TO_BREAK:
                    self.break_body(k, EMBER)
        for k in (3, 4):
            if self.alive[k] and any(self.inm[i] == FIRE for i in GROUPS[k]):
                self.alive[k] = False
                self.blasts.append(self.middle(k) + (B_BIG, k))
        # the blasts the last frame left
        todo, self.blasts = self.blasts, []
        for x, y, kind, body in todo:
            if body >= 0:                                           # a barrel: its oil thrown out, and the blast
                self.break_body(body, OIL | 3 << 3)
                for j in range(BARREL_OIL):
                    self.grain_from(x, y - 2, OIL | (j & 7) << 3, (j & 3) * 2 - 3, -(j >> 2) - 1, B_BIG)
            self.blast(x, y, kind)

    def after(self):
        """after the MCP's steps: what it left; spells that hit something"""
        self.read()
        for i in range(SPELLS, SPELLS + N_SPELL):
            if self.kind[i] == 0:
                continue
            hit = self.kind[i] == 0xBF
            if not hit:                                             # or a body it flies into
                for k, gr in enumerate(GROUPS):
                    if k and self.alive[k] and any(abs(int(self.px[i]) - int(self.px[j])) < 3 and
                                                    abs(int(self.py[i]) - int(self.py[j])) < 3 for j in gr):
                        hit = True
                        break
            if hit:
                self.blasts.append((int(self.px[i]), int(self.py[i]), B_DIG if self.bspell[i] == DIG else B_FIRE, -1))
                self.wf(i, KIND, K_NONE)
                self.kind[i] = 0
                continue
            self.blife[i] -= 1
            if self.blife[i] == 0:                                  # it fizzles: a wisp
                self.wf(i, KIND, K_NONE)
                self.kind[i] = 0
                if self.cell(int(self.px[i]), int(self.py[i])) == EMPTY:
                    self.put(int(self.px[i]), int(self.py[i]), SMOKE | 8 << 3)

    def ask(self, name):
        if len(self.sfx) < NSFX:
            self.sfx.append(name)

    def frame(self):
        if self.reset:
            self.start()
            self.reset = False
        self.sfx = []                                               # the sound effects this frame asks for
        joy = self.script()
        self.joy = joy
        self.events(joy)
        c0 = self.u.clock()
        self.u.cmd(S.prun(self.prog, STEPS), S.cstep(3, LSTEPS, self.frames & 1, 1), S.cstep(3, CSTEPS, self.frames & 1))
        self.clocks += self.u.clock() - c0
        self.after()
        self.sound.step(self.sfx, self.u.changed())
        self.frames += 1
        self.shown = self.t
        self.t += 1


# ---------------------------------------------------------------- the picture
BG = A.background()


def line(fb, x0, y0, x1, y1, th, c):
    """a line of th pixels' thickness as delve.asm draws it: th lines side by side, each from
    point to point by whole pixels"""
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


def blit(fb, img, x, y, mirror=False):
    if mirror:
        img = img[:, ::-1]
    h, w = img.shape
    for c in range(w):
        if 0 <= x + c < W:
            col = img[:, c]
            cut = fb[y:y + h, x + c]
            cut[col != 0] = col[col != 0]


def compose(h):
    fb = BG.copy()
    g = h.grid().T
    fb[g != 0] = g[g != 0]
    px, py = h.px, h.py
    for k in (1, 2):                                                # crates
        if h.alive[k]:
            a = GROUPS[k]
            c, d = (A.C["crate_d"], A.C["ink"]) if h.burn[k] else (A.C["crate"], A.C["crate_d"])
            for i, j in ((0, 1), (1, 2), (2, 3), (3, 0)):
                line(fb, px[a[i]], py[a[i]], px[a[j]], py[a[j]], 2, c)
            line(fb, px[a[0]], py[a[0]], px[a[2]], py[a[2]], 1, d)
            line(fb, px[a[1]], py[a[1]], px[a[3]], py[a[3]], 1, d)
    for k in (3, 4):                                                # barrels
        if h.alive[k]:
            a = GROUPS[k]
            line(fb, (px[a[0]] + px[a[1]]) >> 1, (py[a[0]] + py[a[1]]) >> 1,
                 (px[a[3]] + px[a[2]]) >> 1, (py[a[3]] + py[a[2]]) >> 1, 4, A.C["barrel"])
            for i, j in ((0, 3), (1, 2), (0, 1), (3, 2)):
                line(fb, px[a[i]], py[a[i]], px[a[j]], py[a[j]], 1, A.C["barrel_d"])
            line(fb, (px[a[0]] * 3 + px[a[3]]) >> 2, (py[a[0]] * 3 + py[a[3]]) >> 2,
                 (px[a[1]] * 3 + px[a[2]]) >> 2, (py[a[1]] * 3 + py[a[2]]) >> 2, 1, A.C["barrel_band"])
    k = len(GROUPS) - 1                                             # the jelly
    if h.alive[k]:
        a = GROUPS[k]
        m = a[-1]
        for i in range(J_RING):
            line(fb, px[m], py[m], px[a[i]], py[a[i]], 3, A.C["jelly"])
        for i in range(J_RING):
            line(fb, px[a[i]], py[a[i]], px[a[(i + 1) % J_RING]], py[a[(i + 1) % J_RING]], 1, A.C["jelly_d"])
        look = 1 if px[PLAYER] > px[m] else 0
        for ex in (-2, 1):
            fb[py[m] - 2, px[m] + ex] = A.C["white"]
            fb[py[m] - 2, px[m] + ex + 1] = A.C["white"]
            fb[py[m] - 1, px[m] + ex + look] = A.C["ink"]
    for i in range(N):                                              # grains in flight
        if h.kind[i] == 0x40 and (i >= GRAINS or i < N_BODY):
            fb[py[i], px[i]] = h.gcol[i]
    for i in range(SPELLS, SPELLS + N_SPELL):                       # spells
        if h.kind[i] == 0x40:
            blit(fb, A.BOLTS["spark" if h.bspell[i] == DIG else "ball"], px[i] - 1, py[i] - 1)
    if not h.dead:                                                  # the explorer and its staff
        x, y = px[PLAYER], py[PLAYER]
        f = "jump" if not h.ground[PLAYER] else ("walk1" if (h.shown >> 3) & 1 else "walk2") if h.walking else "stand"
        blit(fb, A.PLAYER[f], x - 3 if h.facing < 0 else x + A.PLAYER_DX, y + A.PLAYER_DY, h.facing < 0)
        hx, hy = x + HAND[0], y + HAND[1]
        tx, ty = x + TIP[h.aim][0], y + TIP[h.aim][1]
        line(fb, hx, hy, tx, ty, 1, A.C["staff"])
        fb[ty, tx] = A.C["glow"]
    for s, name in enumerate(("dig", "fire", "water")):              # the spells, the chosen one framed
        blit(fb, A.ICONS[name], 6 + 11 * s, 5)
    s = h.spell
    for x in range(5 + 11 * s, 15 + 11 * s):
        fb[4, x] = fb[13, x] = A.C["glow"]
    for y in range(4, 14):
        fb[y, 5 + 11 * s] = fb[y, 14 + 11 * s] = A.C["glow"]
    for x in range(36):                                             # health
        fb[8:10, 42 + x] = A.C["health"] if 2 * x < h.health else A.C["health_d"]
    return fb


def run_preview(out, movie=True, quick=False, frames=None, at=None):
    import subprocess
    h = Host()
    frames = frames or 1080
    at = at or [frames * k // 12 for k in range(12)]
    shots, mv = [], None
    if movie:
        mv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x400",
                               "-r", "60", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18",
                               os.path.join(out, "preview.mp4")], stdin=subprocess.PIPE)
    for f in range(frames):
        h.frame()
        if mv or f in at:
            fb = compose(h)
            if mv:
                mv.stdin.write(np.kron(A.PAL[fb], np.ones((2, 2, 1), np.uint8)).tobytes())
            if f in at:
                shots.append(A.PAL[fb])
                if quick:
                    g = h.grid() & 7
                    print("frame %4d: %s; player (%d, %d) health %d; grains %d" %
                          (f, ", ".join("%s %d" % (A.NAMES[m], int((g == m).sum())) for m in range(2, 8)),
                           h.px[0], h.py[0], h.health, int((h.kind[GRAINS:] == 0x40).sum())))
    if mv:
        mv.stdin.close()
        mv.wait()
        import wave                                                 # and the sound under it, as the host renders it
        with wave.open(os.path.join(out, "preview.wav"), "wb") as wv:
            wv.setnchannels(1)
            wv.setsampwidth(2)
            wv.setframerate(22050)
            wv.writeframes(SND.render(h.sound.w, frames).tobytes())
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", os.path.join(out, "preview.mp4"), "-i",
                        os.path.join(out, "preview.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                        os.path.join(out, "preview_sound.mp4")], check=True)
    h.u.ok()
    while len(shots) % 3:
        shots.append(np.zeros_like(shots[0]))
    rows = [np.concatenate(shots[i:i + 3], 1) for i in range(0, len(shots), 3)]
    png(os.path.join(out, "preview.png"), np.concatenate(rows, 0))
    print("program %d entries; a frame's MCP work %.3f ms by the model (%d frames)" %
          (h.entries, h.clocks / frames / CLOCK * 1e3, frames))
    return h


# ---------------------------------------------------------------- what delve.asm needs
BG_AT, SCENE_AT = 0x40000, 0x50000      # (the disk's loader puts the back wall and the scene there)
FB = (0x60000, 0x70000)
JOB = 29                                # a DMA job's bytes; its destination's bank is byte 25
SPRITES = [("p_" + f, A.PLAYER[f]) for f in A.PLAYER_FRAMES] + [("b_" + k, A.BOLTS[k]) for k in ("spark", "ball")] + \
          [("i_" + k, A.ICONS[k]) for k in ("dig", "fire", "water")]
SPR = {name: i for i, (name, _) in enumerate(SPRITES)}
CONSTS = {"ZERO": 0.0, "K_GRAIN": K_GRAIN, "K_SPELL": K_SPELL, "G_GRAIN": G_GRAIN, "VM_GRAIN": VM_GRAIN,
          "VM_SPELL": VM_SPELL, "G_DIG": SPELL_G[DIG], "G_BALL": SPELL_G[BALL], "WALK_R": WALK, "WALK_L": -WALK,
          "JUMP": JUMP, "SWIM": SWIM, "HOP_R": HOP_V, "HOP_L": -HOP_V, "HOP_UP": HOP_UP, "KNOCK_R": KNOCK[0],
          "KNOCK_L": -KNOCK[0], "KNOCK_UP": KNOCK[1], "START_X": START[0] + 0.5, "START_Y": START[1] + 0.9,
          "OUT_X": 8.5, "OUT_Y": 10.5}


def f32b(v):
    return struct.pack("<f", v)


def stream(prog, start=0):
    """a program's bytes for MPLOAD"""
    out = bytearray()
    for c in prog:
        if isinstance(c[0], str):               # a PLOOP or a PJUMP to a label
            e = start + prog.labels[c[2]]
            c = S.wide(0x2F if c[0] == "PLOOP" else 0x30, c[1], e >> 8, e >> 4 & 15, e & 15)
        form, op, regs, v = c
        out += bytes((op, regs)) + struct.pack("<I", v) if form == 1 else bytes((op, regs)) if form == 0 \
            else bytes((0x90, op, regs, v & 255))
    return bytes(out)


def fb_bytes(img):
    """a picture of 320 x 200 as a frame buffer has it: by columns of characters"""
    return bytes(img.reshape(200, 40, 8).transpose(1, 0, 2).reshape(-1))


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(int(pal[i][ch])) for ch in range(3) for i in range(256))


def script_bytes():
    out = bytearray()
    for e in SCRIPT:
        out += bytes((e[0], e[1])) + (struct.pack("<H", e[2]) if e[0] == TO else b"")
    return bytes(out) + b"\x00\xff"


def write(out):
    os.makedirs(out, exist_ok=True)
    by = lambda vals: "!byte " + ", ".join(str(v & 255) for v in vals)
    tab = b"".join(int(e).to_bytes(4, "little") for e in table())
    for name, part in (("delve.ta1", tab[:65536]), ("delve.ta2", tab[65536:])):
        open(os.path.join(out, name), "wb").write(b"\0\0" + part)
    open(os.path.join(out, "delve.bg"), "wb").write(b"\0\0" + fb_bytes(BG))
    open(os.path.join(out, "delve.scn"), "wb").write(b"\0\0" + scene().tobytes())      # by columns: 200 bytes each
    prog = stream(p_step())
    files = {"prog": prog, "lists": lists(), "recs": b"".join(int(r).to_bytes(4, "little") for r in records()),
             "pal": pal_bytes(A.PAL), "parts": part_bytes()[:4 * REC * N_BODY],
             "fxy": b"".join(f32b(c + 0.5) for c in range(W)), "fbyte": b"".join(f32b(float(b)) for b in range(256)),
             "blastv": b"".join(f32b(vx) + f32b(vy) for k in range(3) for vx, vy in BLAST_V[k]),
             "spellv": b"".join(f32b(vx) + f32b(vy) for s in (DIG, BALL) for vx, vy in SPELL_V[s]),
             "hosev": b"".join(f32b(vx) + f32b(vy) for a in range(8) for vx, vy in HOSE_V[a]),
             "script": script_bytes(),
             "spr": b"".join(img.T.tobytes() for _, img in SPRITES)}
    for name, data in files.items():
        open(os.path.join(out, "delve_%s.bin" % name), "wb").write(data)
    at, spr_at = 0, []
    for _, img in SPRITES:
        spr_at.append(at)
        at += img.size
    inc = ["; delve.inc - written by delve.py"]
    for name, v in (("W", W), ("H", H), ("LINE", LINE), ("BANKS", BANKS), ("PBANK", PBANK), ("NPART", N),
                    ("NBODY", N_BODY), ("SPELLS", SPELLS), ("NSPELL", N_SPELL), ("GRAINS", GRAINS), ("PLAYER", PLAYER),
                    ("JELLY", JELLY), ("JRING", J_RING), ("CWORDS", H // 4), ("CPAIRS", W // 2), ("CSTRIDE", LINE // 4),
                    ("CRATE", CRATE << 4), ("CSTEPS", CSTEPS), ("LSTEPS", LSTEPS), ("STEPS", STEPS),
                    ("NPAIRS", len(PAIRS)), ("NLINKS", len(LINKS)), ("LINK_TIMES", LINK_TIMES), ("PROGLEN", len(prog)),
                    ("LISTLEN", len(lists())), ("PARTLEN", 4 * REC * N_BODY), ("JOB", JOB),
                    ("BG", BG_AT), ("SCENE", SCENE_AT), ("FB0", FB[0]), ("FB1", FB[1]),
                    ("R_X", 4 * X), ("R_Y", 4 * Y), ("R_OX", 4 * OX), ("R_OY", 4 * OY), ("R_PIX", 4 * PIX),
                    ("R_STAT", 4 * STAT), ("R_HALVES", 4 * HALVES), ("R_KIND", 4 * KIND), ("R_IX", 4 * IX),
                    ("R_IY", 4 * IY), ("R_WANT", 4 * WANT), ("R_CTRL", 4 * CTRL), ("R_GRAV", 4 * GRAV), ("R_VM", 4 * VM),
                    ("R_BUOY", 4 * BUOY), ("R_CARRY", 4 * CARRY),
                    ("EMPTY", EMPTY), ("ROCK", ROCK), ("WOOD", WOOD), ("SAND", SAND), ("WATER", WATER), ("OIL", OIL),
                    ("FIRE", FIRE), ("SMOKE", SMOKE), ("BEDROCK", BEDROCK), ("DENSE", DENSE), ("EMBER", EMBER), ("SAWDUST", SAWDUST),
                    ("HEALTH", HEALTH), ("RESPAWN", RESPAWN), ("JELLY_HP", JELLY_HP), ("HOP_EVERY", HOP_EVERY),
                    ("TOUCH_COOL", TOUCH_COOL), ("BURN_TO_BREAK", BURN_TO_BREAK), ("HOSE_N", HOSE_N), ("BARREL_OIL", BARREL_OIL),
                    ("START_PX", START[0]), ("SPR_P", SPR["p_stand"]), ("SPR_B", SPR["b_spark"]), ("SPR_I", SPR["i_dig"]),
                    ("C_CRATE", A.C["crate"]), ("C_CRATE_D", A.C["crate_d"]), ("C_INK", A.C["ink"]),
                    ("C_BARREL", A.C["barrel"]), ("C_BARREL_D", A.C["barrel_d"]), ("C_BAND", A.C["barrel_band"]),
                    ("C_JELLY", A.C["jelly"]), ("C_JELLY_D", A.C["jelly_d"]), ("C_WHITE", A.C["white"]),
                    ("C_STAFF", A.C["staff"]), ("C_GLOW", A.C["glow"]), ("C_HEALTH", A.C["health"]),
                    ("C_HEALTH_D", A.C["health_d"]),
                    ("J_UP", J_UP), ("J_DOWN", J_DOWN), ("J_LEFT", J_LEFT), ("J_RIGHT", J_RIGHT), ("J_FIRE", J_FIRE),
                    ("STEP_EVERY", SND.STEP_EVERY), ("RUMBLE_FROM", SND.RUMBLE_FROM), ("RUMBLE_SHIFT", SND.RUMBLE_SHIFT),
                    ("NSFX", NSFX)) + tuple(("FX_" + n.upper(), i) for i, n in enumerate(SND.FX_NAMES)):
        inc.append("%s = $%x" % (name, v))
    inc += ["!macro b_r { %s }" % by(B_R), "!macro b_grains { %s }" % by(B_GRAINS), "!macro b_shift { %s }" % by(B_SHIFT),
            "!macro b_harm { %s }" % by(B_HARM), "!macro b_jelly { %s }" % by(B_JELLY),
            "!macro cool { %s }" % by(COOL), "!macro range { %s }" % by(RANGE),
            "!macro tipx { %s }" % by(t[0] for t in TIP), "!macro tipy { %s }" % by(t[1] for t in TIP),
            "!macro aimof { %s }" % by(AIM_OF.get((dx, dy), 255) for dy in (-1, 0, 1) for dx in (-1, 0, 1)),
            "!macro jit { %s }" % by(JIT)]
    for r in sorted(SPAN):
        inc.append("!macro span%d { %s }" % (r, by(SPAN[r])))
    inc += ["!macro group_first { %s }" % by(g[0] for g in GROUPS), "!macro group_n { %s }" % by(len(g) for g in GROUPS)]
    data = ["; delve_data.inc - written by delve.py"]
    for k in range(1, len(GROUPS)):                                 # what a body's falling apart cuts
        data.append("CUTL%d: !word %s" % (k, ", ".join(str(PAIRS_AT * 0 + 16 * i + 8) for i in BODY_LINKS[k])))
        data.append("CUTP%d: !word %s" % (k, ", ".join("%d, %d" % (PAIRS_AT + 8 * i + 2, PARTW + REC * PAIRS[i][0])
                                                     for i in BODY_PAIRS[k])))
    inc.append("!macro cut_ptrs { !word 0, 0, %s }" % ", ".join("CUTL%d, CUTP%d" % (k, k) for k in range(1, len(GROUPS))))
    inc.append("!macro cut_ns { !byte 0, 0, %s }" % ", ".join("%d, %d" % (len(BODY_LINKS[k]), len(BODY_PAIRS[k]))
                                                         for k in range(1, len(GROUPS))))
    for name, v in CONSTS.items():
        data.append("F_%s: %s" % (name, by(f32b(v))))
    tmp = np.zeros(REC, np.float32)                                 # a grain's record, what spawn does not fill in
    tmp[KIND], tmp[GRAV], tmp[VM] = K_GRAIN, G_GRAIN, VM_GRAIN
    data.append("GTEMP: %s" % by(tmp.tobytes()))
    for name in SND.FX_NAMES:                                       # the sound's effects: (frame, Hz, control, AD, SR)..., $FF
        v, prio, ev = SND.FX[name]
        data.append("FX_%s: %s, 255" % (name, by(b for f, hz, c, ad, sr in ev for b in (f, SND.sidf(hz) & 255,
                                                                                           SND.sidf(hz) >> 8, c, ad, sr))))
    data += ["FXLO: !byte %s" % ", ".join("<FX_%s" % n for n in SND.FX_NAMES),
             "FXHI: !byte %s" % ", ".join(">FX_%s" % n for n in SND.FX_NAMES),
             "FXV: %s" % by(SND.FX[n][0] for n in SND.FX_NAMES), "FXP: %s" % by(SND.FX[n][1] for n in SND.FX_NAMES),
             "SID1_SET: %s" % by(v for rv in SND.SID1_SET for v in rv), "SID1_END:",
             "SID2_SET: %s" % by(v for rv in SND.SID2_SET for v in rv), "SID2_END:"]
    open(os.path.join(out, "delve_data.inc"), "w").write("\n".join(data) + "\n")
    inc += ["!macro spr_w { %s }" % by(img.shape[1] for _, img in SPRITES),
            "!macro spr_h { %s }" % by(img.shape[0] for _, img in SPRITES),
            "!macro spr_lo { %s }" % by(a for a in spr_at), "!macro spr_hi { %s }" % by(a >> 8 for a in spr_at),
            "!macro spr_last_lo { %s }" % by(a + (img.shape[1] - 1) * img.shape[0] for a, (_, img) in zip(spr_at, SPRITES)),
            "!macro spr_last_hi { %s }" % by((a + (img.shape[1] - 1) * img.shape[0]) >> 8 for a, (_, img) in zip(spr_at, SPRITES))]
    open(os.path.join(out, "delve.inc"), "w").write("\n".join(inc) + "\n")
    # the picture: for each of the window's 40 banks its 8 columns, a DMA job each: 200 cells to a column
    # of pixels (destination step 8), what is 0 left out: the back wall shows there
    lines = ["; delve_dma.inc - written by delve.py: %d jobs" % (BANKS * 9)]
    for b in range(BANKS):
        lines.append("        +picbank %d" % b)
        for x in range(8 * b, 8 * b + 8):
            last = x == W - 1
            lines.append("        +picjob %d, %d, %s" % ((x & 7) * LINE, (x >> 3) * 1600 + (x & 7), "$00" if last else "$04"))
    open(os.path.join(out, "delve_dma.inc"), "w").write("\n".join(lines) + "\n")
    return len(tab), len(prog)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    fr = None
    for a in sys.argv:
        if a.startswith("--frames="):
            fr = int(a.split("=")[1])
    if "--preview" in sys.argv or "--quick" in sys.argv:
        run_preview(out, "--preview" in sys.argv, "--quick" in sys.argv, fr)
    if not [a for a in sys.argv[1:] if a.startswith("--")]:
        n, pl = write(out)
        print("delve: %d x %d cells by columns, %d particles; the table %d bytes, the program %d entries (%d bytes)"
              % (W, H, N, n, len(p_step()), pl))

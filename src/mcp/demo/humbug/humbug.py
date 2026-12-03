"""humbug: the data of the HUMBUG demo, and the same show on the host.

A Christmas tree of cells, ornaments that are particles, and a green
creature that kicks the candle into the tree. (See README.md.)

    python3 humbug.py [outdir]              writes what humbug.asm needs
    python3 humbug.py out --preview         the show on the host: out/preview.png, out/preview.mp4
"""
import os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "mcp4"))
from stage0 import np, png, CLOCK                                   # noqa: E402
import stage0 as S                                                  # noqa: E402
import cellunit as C                                                # noqa: E402
import art as A                                                     # noqa: E402
from stage0 import reg, mem, add3, ein, eout, pset, pend, pidx, cin, cout, vout   # noqa: E402

# ---------------------------------------------------------------- the materials
from art import EMPTY, DECOR, ASH, NEEDLE, WOOD, HOT, FIRE, SMOKE, LIFE, THICK, GLOW, HEAT   # noqa: E402
NAMES = "empty decor ash needle wood hot fire smoke".split()
MOVES = (True, False, True, False, False, False, True, True)     # (ash, fire and smoke)
HEAVY = (0, 9, 3, 9, 9, 9, -1, -2)          # what sinks under what
FLOWS = (False, False, False, False, False, False, True, True)
# (art.py: LIFE a fire's life; THICK a smoke's most; GLOW an ember's glow)
SOLID = 5.5                                 # materials under this (and not empty) stop a particle


def rule(b, r0, r1, rare):
    """a b over c d. r0, r1: coins; rare: 1 in 2^n (CRATE).
    Beside fire, needles catch, one step in eight, and are flame. Wood does not burn away: beside
    a flame it glows (HOT) for a moment and is black wood again, charred. Glowing wood sets needles
    alight as a flame does, so the trunk does not stop the fire, and now and then the wood next to
    it: the glow creeps through a burnt tree for as long as it stands.
    The event makes every cell of the block count: fire its life, glowing wood its heat, smoke its
    thickness, an ember its glow."""
    q = b.m
    fire, glow, needle = FIRE in q, HOT in q, NEEDLE in q
    fuel = needle or WOOD in q or glow
    if fire or glow:
        if r0 and rare:                     # over a fire in the needles, a flame; over any other, or a glow, smoke
            for i in (0, 1):
                if q[i] == EMPTY and q[i + 2] in (FIRE, HOT):
                    b.become(i, FIRE if needle and q[i + 2] == FIRE else SMOKE)
                    break
        elif rare and r1:                   # now and then a needle crumbles to an ember, which falls
            for i in (2, 3, 0, 1):
                if q[i] == NEEDLE:
                    b.become(i, ASH)
                    break
        for i in range(4):
            if q[i] == NEEDLE and rare:     # needles catch
                b.become(i, FIRE)
            elif q[i] == WOOD and ((fire and r1) or (rare and r0 and r1)):
                b.become(i, HOT)            # wood glows: at once beside a flame, seldom beside a glow
        b.event = r1                        # fire burns down, a glow cools
    elif SMOKE in q or ASH in q:
        b.event = rare and r0               # smoke thins, embers cool
    q = b.m
    hold = FIRE in q and fuel                    # a fire stays on what feeds it
    still = True
    for t, u in ((0, 2), (1, 3)):           # down: the heavier of a column sinks; fire and smoke rise on a coin
        if MOVES[q[t]] and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]] and (HEAVY[q[u]] >= 0 or r0) \
                and not (hold and FIRE in (q[t], q[u])) and not (q[u] == FIRE and not r1):
            b.swap(t, u)
            still = False
    for t, u, side, under in ((0, 3, 1, 2), (1, 2, 0, 3)):      # aslant: what cannot sink slides
        if (MOVES[q[t]] and HEAVY[q[t]] > 0 and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]]
                and MOVES[q[side]] and HEAVY[q[t]] > HEAVY[q[side]] and HEAVY[q[under]] >= HEAVY[q[t]]
                and (q[t] != ASH or r1)):
            b.swap(t, u)
            still = False
            break
    for t, u in ((2, 3), (0, 1)):           # sideways, in a block where nothing fell: what flows
        x, y = q[t], q[u]
        if not still or x == y or not (MOVES[x] and MOVES[y]) or not (FLOWS[x] or FLOWS[y]) or ASH in (x, y):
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
    return [R(S.BORN_K, 0, me=EMPTY), R(me=DECOR),
            R(S.BORN_RANDOM, GLOW, S.KEEP, S.LESS1, low=ASH, me=ASH),       # an ember: it cools to ash
            R(me=NEEDLE),                                                   # (its five bits: its green)
            R(S.BORN_K, 0, me=WOOD),                                        # (wood again after a glow: black)
            R(S.BORN_K, HEAT, S.KEEP, S.LESS1, low=WOOD, me=HOT),           # a glow: cooled, it is charred wood
            R(S.BORN_K, LIFE, S.KEEP, S.LESS1, low=SMOKE, me=FIRE),         # burnt down, it is smoke
            R(S.BORN_RANDOM, THICK, S.KEEP, S.LESS1, low=EMPTY, me=SMOKE)]  # thinned out, it is gone


# ---------------------------------------------------------------- the scene
W, H = 160, 100                         # cells: columns, rows
LINE = 128                              # a column's bytes in the state memory
GRIDW = 0                               # the grid's first word
PARTW = W * LINE // 4                   # the particles' first word: after the grid
BANKS = W * LINE // 2048                # of the window's 2 KB, the grid's: 10; the particles are in the next
CRATE = 3                               # the rare bit: 1 in 8
FLOOR = 90                              # the floor's first row
TREE_X, TREE_TOP, TREE_BASE = 108, 14, 80
CANDLE_X, CANDLE_H = 62, 11             # the candle: its column, its height; on a holder on the floor
CANDLE_TOP = FLOOR - 2 - CANDLE_H


TRUNK_N, TRUNK_FOOT, TRUNK_TOP = 7, FLOOR - 5.5, TREE_TOP + 6.0    # the trunk: its nodes, from its foot in the stump


def tree_half(y):
    """the tree's half width at row y: three tiers"""
    tiers = ((TREE_TOP, 38, 1, 15), (32, 60, 6, 22), (52, TREE_BASE, 10, 30))
    h = -1
    for y0, y1, w0, w1 in tiers:
        if y0 <= y < y1:
            h = max(h, w0 + (w1 - w0) * (y - y0) / (y1 - y0))
    return h


def skeleton():
    """the tree's wood: the trunk's nodes [x, y] from its foot to its top, and from each node above
    the foot a branch to each side, sloping down: [node, the end's x, y]. Cells while the tree
    stands; particles and links when it falls"""
    nodes = [(TREE_X + 0.0, TRUNK_FOOT - k * (TRUNK_FOOT - TRUNK_TOP) / (TRUNK_N - 1)) for k in range(TRUNK_N)]
    tips = []
    for k in range(1, TRUNK_N):
        x, y = nodes[k]
        n = max(4.0, 0.78 * tree_half(min(y + 4, TREE_BASE - 1)))
        for side in (-1, 1):
            tips.append((k, x + side * n, min(y + 0.3 * n, TREE_BASE - 1.0)))
    return nodes, tips


def scene():
    """the grid as it starts, [x, y]"""
    rng = np.random.default_rng(24)
    g = np.zeros((W, H), np.uint8)
    dec = lambda v: DECOR | v << 3
    g[:, FLOOR:] = dec(0)                                           # the floor
    for x in range(W):
        g[x, FLOOR] = dec(1 if x % 16 else 2)                       # its boards' edge
        for y in range(FLOOR + 1, H):
            g[x, y] = dec(2 if (x + 5 * (y // 3)) % 16 == 0 or y % 3 == 0 else 0)
    g[0, :] = g[W - 1, :] = dec(3)                                  # the walls' ring
    g[:, 0] = dec(3)
    for x in range(TREE_X - 34, TREE_X + 35):                       # the tree
        for y in range(TREE_TOP, TREE_BASE):
            h = tree_half(y) + rng.uniform(-1.2, 1.2)
            if abs(x + 0.5 - TREE_X) < h:
                g[x, y] = NEEDLE | int(rng.integers(0, A.GREENS)) << 3
    nodes, tips = skeleton()                                        # its wood: the trunk, two cells wide,
    g[TREE_X - 1:TREE_X + 1, int(TRUNK_TOP):FLOOR - 7] = WOOD | 31 << 3
    g[TREE_X - 2:TREE_X + 2, FLOOR - 7:FLOOR - 4] = dec(14)         #   on a stump that does not burn,
    for k, tx, ty in tips:                                          #   and a branch to each side of each node
        x0, y0 = nodes[k]
        n = int(abs(tx - x0))
        for d in range(n + 1):
            x = int(x0) + d if tx > x0 else int(x0) - 1 - d
            g[x, int(y0 + (ty - y0) * d / max(n, 1))] = WOOD | 31 << 3
    g[TREE_X - 6:TREE_X + 6, FLOOR - 4:FLOOR] = dec(5)              # in a pot
    g[TREE_X - 7:TREE_X + 7, FLOOR - 5] = dec(6)
    for x0, x1, y0, c, r in ((124, 138, 80, 7, 9), (134, 146, 84, 8, 10), (78, 90, 82, 10, 7)):   # presents
        g[x0:x1, y0:FLOOR] = dec(c)
        g[(x0 + x1) // 2 - 1:(x0 + x1) // 2 + 1, y0:FLOOR] = dec(r)
        g[x0:x1, (y0 + FLOOR) // 2] = dec(r)
    g[CANDLE_X - 3:CANDLE_X + 3, FLOOR - 1] = dec(11)               # the candle's holder,
    g[CANDLE_X - 2:CANDLE_X + 2, FLOOR - 2] = dec(12)
    g[CANDLE_X - 1:CANDLE_X + 1, CANDLE_TOP:FLOOR - 2] = dec(13)    # and the candle
    return g


FLAME = FIRE | LIFE << 3
# A particle: eight words. Where it is and was (its speed is the difference); PIX: its pixel, two
# s16, for the 45GS02; LIGHT: what it sets its cell to; then two halves: how light it is (1 / its
# mass) and how large (bytes 24 and 26, where mcp4/particles.py's programs look for them)
X, Y, OX, OY, PIX, LIGHT = range(6)
HW, HR = 12, 13
GHOST = 7                               # the last word: not 0, and no cell stops it (the burnt tree's branch ends)
G_, VMAX, DAMP = 0.04, 0.9, 0.995       # gravity a step; no faster than this a step, by x and by y; what speed is kept
BALL_R = 1.75                           # an ornament's radius, in cells
N_BALLS, N_CANES, N_LIGHTS = 22, 3, 13
STAR_LEN, CANE_LEN, LIGHT_GAP = 3.0, A.CANE_LEN / 2, 2.4       # cells
STAR = N_BALLS                          # the star: its middle, and a second particle that makes it a stick
CANES = STAR + 2                        # the candy canes: crook and foot, each
LIGHTS = CANES + 2 * N_CANES            # the garland's lights, a rope
CANDLE = LIGHTS + N_LIGHTS              # the candle: its flame's end, its foot
TREE = CANDLE + 2                       # the burnt tree: the trunk's nodes, then the branches' ends
N_TREE = TRUNK_N + 2 * (TRUNK_N - 1)
N = TREE + N_TREE
# The candle and the tree are the last: the program moves only the first C2 particles. The candle
# stands until the kick, and the tree is cells until it falls
N_START, N_KICKED = CANDLE, TREE
LINKS_AT = 0                            # the vertex array: the links (16 bytes each), then the pairs (8)
LINK_TIMES = 3


def bodies():
    """the particles as they start, [x, y, radius], the links [a, b, length, stiffness] and the
    pairs of ornaments, which may touch"""
    rng = np.random.default_rng(5)
    pts = []
    while len(pts) < N_BALLS:
        y = float(rng.uniform(TREE_TOP + 8, TREE_BASE - 3))
        h = tree_half(int(y)) - 3
        x = TREE_X + float(rng.uniform(-h, h))
        if h > 1 and all((x - a) ** 2 + (y - b) ** 2 > 60 for a, b, _ in pts):
            pts.append((x, y, BALL_R))
    links = []

    def stick(x, y, dx, dy, n, k=1.0):
        a = len(pts)
        pts.append((x, y, 0.0))
        pts.append((x + dx * n, y + dy * n, 0.0))
        links.append((a, a + 1, float(n), k))

    stick(TREE_X + 0.0, TREE_TOP + 0.5, 0, 1, STAR_LEN)             # the star, on the tree's tip
    for x, y in ((TREE_X - 13.5, 58.5), (TREE_X + 6.5, 36.5), (TREE_X + 17.5, 66.5)):
        stick(x, y, 0, 1, CANE_LEN)                                 # the candy canes, hanging
    a = len(pts)                                                    # the garland, slung across the tree
    for i in range(N_LIGHTS):
        u = i / (N_LIGHTS - 1)
        pts.append((TREE_X - 19 + 40 * u, 55 + 13 * u + 5 * np.sin(np.pi * u), 0.0))
        if i:
            d = float(np.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]))
            links.append((a + i - 1, a + i, d, 0.8))
    stick(CANDLE_X + 0.0, CANDLE_TOP - 0.5, 0, 1, float(CANDLE_H))  # the candle: its foot in its own wax
    nodes, tips = skeleton()                                        # the tree: every link stiff
    dist = lambda a, c: float(np.hypot(pts[a][0] - pts[c][0], pts[a][1] - pts[c][1]))
    for x, y in nodes:
        pts.append((x, y, 0.0))
    for k, x, y in tips:
        pts.append((x, y, 0.0))
    for k in range(TRUNK_N - 1):                                    # the trunk: each node to the next, and to the one after
        links.append((TREE + k, TREE + k + 1, dist(TREE + k, TREE + k + 1), 1.0))
    for k in range(TRUNK_N - 2):
        links.append((TREE + k, TREE + k + 2, dist(TREE + k, TREE + k + 2), 1.0))
    for k in range(3, TRUNK_N):                                     #   and its foot to each: it does not bend
        links.append((TREE, TREE + k, dist(TREE, TREE + k), 1.0))
    for i, (k, x, y) in enumerate(tips):                            # a branch's end: to its node, and to the one below
        links.append((TREE + k, TREE + TRUNK_N + i, dist(TREE + k, TREE + TRUNK_N + i), 1.0))
        links.append((TREE + k - 1, TREE + TRUNK_N + i, dist(TREE + k - 1, TREE + TRUNK_N + i), 1.0))
    assert len(pts) == N
    pairs = [(i, j) for i in range(N_BALLS) for j in range(i + 1, N_BALLS)]
    return pts, links, pairs


PTS, LINKS, PAIRS = bodies()
PAIRS_AT = LINKS_AT + 16 * len(LINKS)
# the kick: where the candle's two ends "were" the step before, so how fast each goes (its foot more)
KICK = ((0.75, -0.85), (0.90, -0.60))


FALL = ((TRUNK_N - 1, -0.40), (TRUNK_N - 2, -0.30), (TRUNK_N - 3, -0.20))     # the push that fells the tree: node, speed


def pokes(what):
    """what the 45GS02 writes into records at the kick or at the fall: (particle, old x, old y),
    which is how fast it goes"""
    if what == "kick":
        return [(CANDLE + i, PTS[CANDLE + i][0] - vx, PTS[CANDLE + i][1] - vy) for i, (vx, vy) in enumerate(KICK)]
    return [(TREE + k, PTS[TREE + k][0] - vx, PTS[TREE + k][1]) for k, vx in FALL]


WOODCELLS = [(int(x), int(y)) for x, y in zip(*np.nonzero((scene() & 7) == WOOD))]
# the fallen tree is drawn as lines between its particles: (first, second, how thick in pixels)
SEGS = [(TREE + k, TREE + k + 1, 4) for k in range(TRUNK_N - 1)] + \
       [(TREE + k, TREE + TRUNK_N + i, 2) for i, (k, _, _) in enumerate(skeleton()[1])]
CHARRED = WOOD                          # a cell's byte for burnt wood: the lines' colour


def line(fb, x0, y0, x1, y1, th, c):
    """a line of th pixels' thickness as humbug.asm draws it: th lines side by side, each from
    point to point by whole pixels. (Nothing is drawn if it is longer than 127 either way.)"""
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


def poke_bytes():
    """for humbug.asm: the kick's records, $FF, the fall's, $FF; each a particle and eight bytes"""
    out = bytearray()
    for what in ("kick", "fall"):
        for i, ox, oy in pokes(what):
            out += bytes((i,)) + struct.pack("<ff", ox, oy)
        out.append(255)
    return bytes(out)


def lists():
    """the links and the pairs as the vertex array has them: pointers to the particles' records"""
    at = lambda i: PARTW + 8 * i
    b = b"".join(struct.pack("<HHffI", at(a), at(c), d, k, 0) for a, c, d, k in LINKS)
    return b + b"".join(struct.pack("<HHI", at(a), at(c), 0) for a, c in PAIRS)


def p_step():
    """A pass is one step of everything. P1, P2: particles; P3: the grid (by columns: a column is
    LINE bytes); C0 counts the pairs, C1 the links, C2 the particles. MCTRL rounds toward minus
    infinity: a place made from a number is its floor."""
    import particles as PT
    p = S.Prog()
    # each particle goes on as it went, and falls
    p(pset(1, PARTW), mem("FMOVE", 15, DAMP))
    p.label("move")
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY),
      eout(0, 1, OX), eout(1, 1, OY),
      S.sub3(5, 0, 2), S.sub3(6, 1, 3),
      mem("FMIN", 5, VMAX), mem("FMAX", 5, -VMAX), mem("FMIN", 6, VMAX), mem("FMAX", 6, -VMAX),
      S.fma(0, 5, 15), S.fma(1, 6, 15), mem("FADD", 1, G_),
      eout(0, 1, X), eout(1, 1, Y), pset(1, 8, rel=True))
    p.loop(2, "move")
    # the links: two particles brought to their distance (the sticks stiffly, the garland less
    # so). LINK_TIMES times over (C3), so that a body of many links, the tree, is stiff
    p.label("links")
    p(S.lset(LINKS_AT, 3))
    p.label("link")
    p(*PT.p_link()[:-1])
    p.loop(1, "link")
    p.loop(3, "links")
    # the ornaments: two that touch are pushed apart
    c = PT.p_contact()
    p(S.lset(PAIRS_AT, 0))
    p.label("pair")
    p(*c[:16])
    p.jump(S.GREATER | S.EQUAL, "apart")
    p(*c[18:-1])
    p.label("apart")
    p.loop(0, "pair")
    # the cells: what is where each particle now is?
    p(pset(1, PARTW))
    p.label("cell")
    p(ein(0, 1, X), ein(1, 1, Y), ein(2, 1, OX), ein(3, 1, OY),
      mem("FMAX", 0, 1.0), mem("FMIN", 0, W - 1.5), mem("FMAX", 1, 1.0), mem("FMIN", 1, H - 1.5),
      ein(13, 1, GHOST), mem("FCMP", 13, 0.0))
    p.jump(S.GREATER, "free")                                       # (one that nothing stops)
    p(reg("FMOVE", 6, 0), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)),
      pidx(2, 3, 6),                                                # P2: that column of the grid
      cin(7, 2, 1),                                                 # F7: what is there
      mem("FCMP", 7, float(EMPTY)))
    p.jump(S.EQUAL, "free")
    p(mem("FCMP", 7, SOLID))                                        # fire and smoke do not stop it
    p.jump(S.GREATER, "free")
    p(mem("FCMP", 7, NEEDLE - 0.5))                                 # needles and wood, burning or not, hold it
    p.jump(S.GREATER, "held")
    p(S.sub3(5, 0, 2), S.sub3(6, 1, 3),                             # a hard thing: it stays where it was and bounces,
      mem("FMUL", 6, -0.45), mem("FMUL", 5, 0.7),
      reg("FMOVE", 11, 2), mem("FMUL", 11, 7.3), reg("FMOVE", 12, 11), reg("FRINT", 12, 12),
      reg("FSUB", 11, 12), mem("FSUB", 11, 0.5),                    #   sideways by where it is: -0.5 to 0.5
      S.fma(5, 11, 6),
      reg("FMOVE", 0, 2), reg("FMOVE", 1, 3), S.sub3(2, 0, 5), S.sub3(3, 1, 6),
      eout(0, 1, X), eout(1, 1, Y), eout(2, 1, OX), eout(3, 1, OY))
    p.jump(0, "light")
    p.label("held")                                                 # it hangs where it was
    p(reg("FMOVE", 0, 2), reg("FMOVE", 1, 3))
    p.label("free")
    p(eout(0, 1, X), eout(1, 1, Y))
    p.label("light")
    p(reg("FMOVE", 8, 0), reg("FADD", 8, 0), reg("FMOVE", 9, 1), reg("FADD", 9, 1),
      vout(8, S.V_S16, 4 * PIX, 1), vout(9, S.V_S16, 4 * PIX + 2, 1),   # its pixel, for the 45GS02
      ein(10, 1, LIGHT), mem("FCMP", 10, 0.0))
    p.jump(S.EQUAL, "next")
    p(reg("FMOVE", 6, 0), reg("FRINT", 6, 6), mem("FMUL", 6, float(LINE // 4)),
      pidx(2, 3, 6), cout(10, 2, 1, S.BYTE))                        # a flame sets fire to the cell it is in
    p.label("next")
    p(pset(1, 8, rel=True))
    p.loop(2, "cell")
    p(pend())
    return p


# ---------------------------------------------------------------- the show: what the 45GS02 does, frame by frame
T_WALK, T_KICK, T_CHEER, T_FALL = 90, 250, 310, 600      # ... the burnt tree falls,
T_RUN = T_FALL + 12                                      #   and the creature sees it coming
T_GONE = T_RUN + 62
T_DARK, T_BANNER, T_END = 780, 900, 1300       # the candle goes out; the banner; the show's end
X_STAND, Y_FEET = 82, 2 * FLOOR - A.CH_     # where the creature stands for the kick; its picture's top row
BANNER = "MERRY CHRISTMAS ANYWAY!"
NONE = 255

SPRITES = A.sprites() + [("banner", A.banner(BANNER), 0, 0)]
SPR = {name: i for i, (name, _, _, _) in enumerate(SPRITES)}
BALLS = [SPR["ball_" + t] for t in ("red", "gold", "blue", "silv", "pink")]
BAN_X, BAN_Y = (320 - SPRITES[SPR["banner"]][1].shape[1]) // 2, 5


def cast(t):
    """frame t of the show: the creature's picture (or NONE; 128 more: drawn the other way round,
    looking left), where its left edge is and its top row; whether the banner is up"""
    who, x, y = NONE, 0, Y_FEET
    arrive = T_KICK - 36
    if T_WALK <= t < arrive:
        who = SPR["walk1"] if (t - T_WALK) // 8 % 2 == 0 else SPR["walk2"]
        x = -40 + (X_STAND + 40) * (t - T_WALK) // (arrive - T_WALK)
    elif arrive <= t < T_KICK - 6:
        who, x = SPR["walk2"], X_STAND
    elif T_KICK - 6 <= t < T_KICK + 16:
        who, x = SPR["kick"], X_STAND
    elif T_KICK + 16 <= t < T_CHEER:
        who, x = SPR["walk2"], X_STAND
    elif T_CHEER <= t < T_RUN:
        k = (t - T_CHEER) // 10 % 2
        who, x, y = SPR["cheer2" if k else "cheer1"], X_STAND, Y_FEET - 4 * k
    elif T_RUN <= t < T_GONE:
        who = (SPR["walk1"] if (t - T_RUN) // 5 % 2 == 0 else SPR["walk2"]) | 128
        x = X_STAND - 2 * (t - T_RUN)
    return who, x, y, T_BANNER <= t < T_END - 10


STICKS = {"star": A.stick_table(A.STAR_N, 72.0), "candle": A.stick_table(A.CANDLE_N), "cane": A.stick_table(A.CANE_N)}


def stick(pix, a, kind, halve=False):
    """the picture for the stick whose first particle is a and whose other is the next: by where
    the other is from the first, in pixels (halved for the long candle), held to -16 to 15"""
    dx, dy = pix[a + 1][0] - pix[a][0], pix[a + 1][1] - pix[a][1]
    if halve:
        dx, dy = dx >> 1, dy >> 1
    dx, dy = max(-16, min(15, dx)), max(-16, min(15, dy))
    return SPR[kind + "0"] + int(STICKS[kind][dy + 16, dx + 16])


def at_particle(fb, k, pix, i):
    blit(fb, k, pix[i][0] + SPRITES[k][2], pix[i][1] + SPRITES[k][3])


def blit(fb, k, x, y):
    """picture k (128 more: its columns from the last to the first) with its corner at pixel
    (x, y): a column a job, what is 0 left out, and columns off the screen not drawn"""
    _, img, _, _ = SPRITES[k & 127]
    if k & 128:
        img = img[:, ::-1]
    h, w = img.shape
    assert 0 <= y and y + h <= 200, (SPRITES[k][0], y)
    for c in range(w):
        if 0 <= x + c < 320:
            col = img[:, c]
            cut = fb[y:y + h, x + c]
            cut[col != 0] = col[col != 0]


BG = A.background()


def compose(h, t):
    """the frame the 45GS02 draws after frame t's steps: the room, the cells over it, the pictures"""
    fb = BG.copy()
    img = np.kron(h.grid().T, np.ones((2, 2), np.uint8))
    fb[img != 0] = img[img != 0]
    who, x, y, ban = cast(t)
    pix = h.pixels()
    if t >= T_FALL:                                                 # the burnt tree, fallen or falling: lines
        for a, c, th in SEGS:
            line(fb, pix[a][0], pix[a][1], pix[c][0], pix[c][1], th, CHARRED)
    if who != NONE:
        blit(fb, who, x, y)
    for i in range(N_LIGHTS):                                       # the garland's lights, twinkling
        at_particle(fb, SPR["bulb_gold1"] + (i & 3) * 2 + (((t >> 3) + i) & 1), pix, LIGHTS + i)
    for c in range(N_CANES):
        at_particle(fb, stick(pix, CANES + 2 * c, "cane"), pix, CANES + 2 * c)
    for i in range(N_BALLS):
        at_particle(fb, BALLS[i % 5], pix, i)
    if t >= T_KICK:                                                 # (before the kick the candle is cells)
        at_particle(fb, stick(pix, CANDLE, "candle", True), pix, CANDLE)
    at_particle(fb, stick(pix, STAR, "star"), pix, STAR)
    if ban:
        blit(fb, SPR["banner"], BAN_X, BAN_Y)
    return fb


def preview(out, movie=True, at=(60, 200, 252, 262, 330, 420, 500, 580, 680, 800, 960, 1200)):
    import subprocess
    h = Host()
    shots = []
    mv = None
    if movie:
        mv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x400",
                               "-r", "60", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "18",
                               os.path.join(out, "preview.mp4")], stdin=subprocess.PIPE)
    for f in range(T_END):
        h.frame()
        fb = compose(h, h.shown)
        if mv:
            mv.stdin.write(np.kron(A.PAL[fb], np.ones((2, 2, 1), np.uint8)).tobytes())
        if f in at:
            shots.append(A.PAL[fb])
    if mv:
        mv.stdin.close()
        mv.wait()
        import wave                                                 # and the sound under it, as the host renders it
        with wave.open(os.path.join(out, "preview.wav"), "wb") as wv:
            wv.setnchannels(1)
            wv.setsampwidth(2)
            wv.setframerate(22050)
            wv.writeframes(render_sound(h.sound.w, T_END).tobytes())
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", os.path.join(out, "preview.mp4"), "-i",
                        os.path.join(out, "preview.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                        os.path.join(out, "preview_sound.mp4")], check=True)
    rows = [np.concatenate(shots[i:i + 3], 1) for i in range(0, len(shots), 3)]
    png(os.path.join(out, "preview.png"), np.concatenate(rows, 0))


# ---------------------------------------------------------------- the sound
# Two pairs of SIDs, each pair written alike (right and left). The first: two voices for the
# ornaments' tings, the third for what the script says (steps, the kick, a laugh, the tree's
# creaking and its crash). The second: the fire, as loud as the cells are busy (CCHANGED).
SID_CLOCK = 1.0e6                       # (PAL's and NTSC's are 2% off this: no matter for noises)
TING_HZ = (1046.5, 1174.7, 1318.5, 1568.0, 1760.0, 2093.0)   # an ornament's note by its colour; the star's
N_TING = N_BALLS + 1                    # what rings as it lands: the ornaments and the star
T_CRASH = 681                           # the trunk's top reaches the floor (`humbug.py out` checks that it does)
FIRE_FROM = 128                         # blocks changed a frame: under that the fire is not heard; 16 more, a step louder


def sidf(hz):
    return int(round(hz * 16777216 / SID_CLOCK))


def script():
    """the third voice's doings: (frame, Hz, control, AD, SR), by frame, no two in one"""
    ev = []

    def note(t, hz, ctrl, ad, sr, frames):
        ev.extend(((t, hz, ctrl | 1, ad, sr), (t + frames, hz, ctrl, ad, sr)))

    for k, t in enumerate(range(T_WALK, T_KICK - 36, 8)):           # its steps as it walks in
        note(t, 92 if k % 2 else 80, 0x10, 0x03, 0x00, 3)
    ev += [(T_KICK, 2600, 0x81, 0x05, 0x00), (T_KICK + 1, 200, 0x11, 0x05, 0x00),      # the kick: a smack, a thud going down
           (T_KICK + 2, 150, 0x11, 0x05, 0x00), (T_KICK + 3, 110, 0x11, 0x05, 0x00),
           (T_KICK + 4, 80, 0x11, 0x05, 0x00), (T_KICK + 8, 80, 0x10, 0x05, 0x00)]
    for t in range(T_CHEER + 20, T_FALL - 70, 90):                  # it laughs: ha ha ha ha ha, five a second, each
        for i, hz in enumerate((360, 330, 300, 275, 250)):          #   "ha" a breath of noise and a vowel that falls,
            f = t + 11 * i                                          #   and each beginning lower than the last
            ev.append((f, 3600, 0x81, 0x00, 0xA3))
            ev.extend((f + 1 + k, hz * g, 0x41, 0x00, 0xA3) for k, g in enumerate((1.0, 0.94, 0.87, 0.79)))
            ev.append((f + 5, hz * 0.79, 0x40, 0x00, 0xA3))
    for k, dt in enumerate((0, 12, 22, 31, 39, 46, 52, 58, 63, 68, 72)):   # the tree creaks, faster and faster,
        note(T_FALL + dt, 110 - 4 * k, 0x20, 0x00, 0xF0, 2)
    ev += [(T_CRASH, 420, 0x81, 0x0A, 0x00), (T_CRASH + 2, 260, 0x81, 0x0A, 0x00),    #   and comes down
           (T_CRASH + 5, 160, 0x81, 0x0A, 0x00), (T_CRASH + 9, 100, 0x81, 0x0A, 0x00), (T_CRASH + 45, 100, 0x80, 0x0A, 0x00)]
    ev.sort()
    assert len({e[0] for e in ev}) == len(ev) and ev[-1][0] < T_END
    return ev


SID1_SET = ((0x05, 0x08), (0x06, 0x08), (0x0C, 0x08), (0x0D, 0x08), (0x10, 0x00), (0x11, 0x04), (0x18, 0x0F))
SID2_SET = ((0x00, 0x00), (0x01, 0xC0), (0x05, 0x01), (0x06, 0x00), (0x07, 0x00), (0x08, 0x05), (0x0C, 0xA0), (0x0D, 0xC8),
            (0x04, 0x80), (0x0B, 0x81), (0x18, 0x10))      # (as humbug.asm sets the two pairs up)


class Sound:
    """what humbug.asm's sound routine does, frame by frame: its counts are compared (run.py)"""

    def __init__(self):
        self.rnd, self.fire, self.crk, self.tv = 1, 0, 0, 0
        self.tpend = [0, 0]
        self.prevy, self.prevdy = [0] * N_TING, [0] * N_TING
        self.tings = self.cracks = self.events = self.at = 0
        self.script = script()
        self.frame = 0
        self.w = [(0, s_, r, v) for s_, regs in enumerate((SID1_SET, SID2_SET)) for r, v in regs]   # (frame, pair, register, value)

    def random(self):
        r = self.rnd << 1
        self.rnd = (r & 255) ^ 0x1D if r > 255 else r
        return self.rnd

    def step(self, t, changed, pix):
        f = self.frame
        self.frame += 1
        w = lambda pair, r, v: self.w.append((f, pair, r, v))
        v = changed - FIRE_FROM                                     # the fire: a step a frame toward how busy the cells are
        target = 15 if changed >= 512 else 0 if v < 0 else min(15, v >> 4)
        self.fire += (target > self.fire) - (target < self.fire)
        w(1, 0x18, self.fire | 0x10)
        if self.crk:                                                # a crackle: the more often the louder the fire
            self.crk = 0
            w(1, 0x04, 0x80)
        elif self.random() < self.fire * 8:
            w(1, 0x01, self.random() | 0x60)
            w(1, 0x04, 0x81)
            self.crk = 1
            self.cracks += 1
        for k in (0, 1):                                            # (a ting let go a frame ago is struck now)
            if self.tpend[k]:
                w(0, 0x04 + 7 * k, 0x11)
        self.tpend = [0, 0]
        if t == 0:
            self.prevy, self.prevdy = [p[1] & 255 for p in pix[:N_TING]], [0] * N_TING
            self.at = 0
        else:
            done = False
            for i in range(N_TING):                                 # an ornament that fell and now does not: a ting,
                y = pix[i][1] & 255                                 #   one a frame, the two voices in turn
                dy = (y - self.prevy[i] + 128) % 256 - 128
                if not done and self.prevdy[i] >= 2 and dy <= 0:
                    done = True
                    self.tv ^= 1
                    self.tpend[self.tv] = 1
                    self.tings += 1
                    reg = sidf(TING_HZ[i % 5 if i < N_BALLS else 5])
                    w(0, 7 * self.tv, reg & 255)
                    w(0, 7 * self.tv + 1, reg >> 8)
                    w(0, 7 * self.tv + 4, 0x10)
                self.prevy[i], self.prevdy[i] = y, dy
        while self.at < len(self.script) and self.script[self.at][0] == t:
            _, hz, ctrl, ad, sr = self.script[self.at]
            for r, val in ((0x0E, sidf(hz) & 255), (0x0F, sidf(hz) >> 8), (0x13, ad), (0x14, sr), (0x12, ctrl)):
                w(0, r, val)
            self.events += 1
            self.at += 1


def render_sound(writes, frames, fps=60.0, rate=22050):
    """roughly what the SIDs are told to play, as 16-bit samples: the voices' waves and envelopes,
    no filter but a soft one on the roar. For a listen without the machine; not the SIDs' sound"""
    att = np.array([2, 8, 16, 24, 38, 56, 68, 80, 100, 250, 500, 800, 1000, 3000, 5000, 8000]) / 1000.0
    spf, sub = rate / fps, 8
    n = int(frames * spf)
    regs = [bytearray(25), bytearray(25)]
    env, attack, phase = np.zeros(6), [False] * 6, np.zeros(6)
    out, roar = np.zeros(n), np.zeros(n)
    by_frame = {}
    for f, pair, r, v in writes:
        by_frame.setdefault(f, []).append((pair, r, v))
    for f in range(frames):
        for pair, r, v in by_frame.get(f, ()):
            if r in (4, 11, 18) and v & 1 and not regs[pair][r] & 1:
                attack[3 * pair + (r - 4) // 7] = True              # a gate from 0 to 1: the note begins
            regs[pair][r] = v
        i0, i1 = int(f * spf), int((f + 1) * spf)
        m = i1 - i0
        for k in range(6):
            g = regs[k // 3]
            b = 7 * (k % 3)
            hz = (g[b] | g[b + 1] << 8) * SID_CLOCK / 16777216
            ctrl, ad, sr = g[b + 4], g[b + 5], g[b + 6]
            pts = [env[k]]
            for _ in range(sub):                                    # the envelope, eight points a frame
                dt, e = 1.0 / (fps * sub), pts[-1]
                if ctrl & 1:
                    if attack[k]:
                        e += dt / att[ad >> 4]
                        if e >= 1:
                            e, attack[k] = 1.0, False
                    else:
                        e = (sr >> 4) / 15 + (e - (sr >> 4) / 15) * np.exp(-dt * 5 / (3 * att[ad & 15]))
                else:
                    e *= np.exp(-dt * 5 / (3 * att[sr & 15]))
                pts.append(e)
            env[k] = pts[-1]
            if max(pts) < 1e-4 or not ctrl & 0xF0:
                continue
            e = np.interp(np.arange(m) / m * sub, np.arange(sub + 1), pts)
            if ctrl & 0x80:                                         # noise: a new value 16 times a period
                idx = (phase[k] + np.arange(m) * hz * 16 / rate).astype(np.int64)
                wave = ((idx * 2654435761 >> 7) & 255) / 127.5 - 1
                phase[k] += m * hz * 16 / rate
            else:
                ph = (phase[k] + np.arange(m) * hz / rate) % 1.0
                duty = (g[b + 2] | (g[b + 3] & 15) << 8) / 4096
                wave = np.where(ph < duty, 1.0, -1.0) if ctrl & 0x40 else 2 * ph - 1 if ctrl & 0x20 else 2 * np.abs(2 * ph - 1) - 1
                phase[k] = (phase[k] + m * hz / rate) % 1.0
            vol = (regs[k // 3][0x18] & 15) / 15
            (roar if k == 4 else out)[i0:i1] += wave * e * vol * (0.5 if ctrl & 0x80 else 0.3)
    kern = np.exp(-np.arange(48) / 10.0)
    out += np.convolve(roar, kern / kern.sum(), "same") * 1.6
    return (np.clip(out * 0.6, -1, 1) * 32767).astype("<i2")


class Host:
    """the demo's frames on the model"""

    def __init__(self):
        u = self.u = S.Unit(17)
        u.table(C.table(rule, by_columns=True))
        u.records(records())
        u.cmd(S.setctrl(1), pset(3, GRIDW), S.cset(S.CWORDS, H // 4), S.cset(S.CPAIRS, W // 2),
              S.cset(S.CSTRIDE, LINE // 4), S.csel(S.COIN, S.COIN, S.RARE), S.crate(0, 0, CRATE))
        self.mem = u.smem[4 * GRIDW:4 * GRIDW + W * LINE].reshape(W, LINE)
        self.rec = u.words(4 * PARTW, 8 * N).reshape(N, 8)
        self.pix = u.smem[4 * PARTW:4 * PARTW + 32 * N].reshape(N, 32)
        self.prog = u.load(p_step())
        u.vin[:len(lists())] = np.frombuffer(lists(), np.uint8)
        u.cmd(S.pcnt(0, len(PAIRS)), S.pcnt(1, len(LINKS)), S.pcnt(3, LINK_TIMES))
        self.entries = u.at
        self.frames = self.t = 0
        self.sound = Sound()
        self.reset = True
        self.clocks = 0

    def grid(self):
        return self.mem[:, :H]

    def pixels(self):
        """each particle's pixel, as the program left it"""
        v = self.pix[:, 4 * PIX:4 * PIX + 4].copy().view("<i2")
        return [(int(a), int(b)) for a, b in v]

    def frame(self):
        g = self.grid()
        if self.reset:
            self.mem[:] = 0
            g[:] = scene()
            self.pix[:] = np.frombuffer(part_bytes(), np.uint8).reshape(N, 32)
            self.u.cmd(S.pcnt(2, N_START))                          # the candle stands, the tree is cells
            self.t = 0
            self.reset = False
        t = self.t
        if t == T_KICK:                                             # the candle off its holder
            g[CANDLE_X - 1:CANDLE_X + 1, CANDLE_TOP:FLOOR - 2] = EMPTY
            for i, ox, oy in pokes("kick"):
                self.rec[i, OX], self.rec[i, OY] = ox, oy
            self.u.cmd(S.pcnt(2, N_KICKED))                         # and its particles are let go
        if T_FALL - BANKS <= t < T_FALL:                            # what needles are left drop as ash: 16 columns a frame
            cols = g[16 * (t - (T_FALL - BANKS)):16 * (t - (T_FALL - BANKS)) + 16]
            cols[(cols & 7) == NEEDLE] = ASH
        if t == T_FALL:                                             # the burnt tree falls: its cells are gone,
            for x, y in WOODCELLS:
                g[x, y] = EMPTY
            for i, ox, oy in pokes("fall"):                         #   its top is given a push
                self.rec[i, OX], self.rec[i, OY] = ox, oy
            self.u.cmd(S.pcnt(2, N))                                #   and its particles are let go
        if t < T_KICK:                                              # until then its flame is the 45GS02's doing
            g[CANDLE_X - (t & 1), CANDLE_TOP - 1] = FLAME
        if t == T_DARK:
            self.rec[CANDLE, LIGHT] = 0                             # the candle goes out
        c0 = self.u.clock()
        self.u.cmd(S.prun(self.prog, 2), S.cstep(3, 2, 0))
        self.clocks += self.u.clock() - c0
        self.sound.step(self.t, self.u.changed(), self.pixels())
        self.frames += 1
        self.shown = self.t                                         # (the frame compose() draws)
        self.t += 1
        if self.t == T_END:
            self.reset = True


def quick(out, frames=T_END, at=(262, 330, 400, 480, 560, 640, 760, 900, 1300, 1390)):
    """the physics alone: cells in flat colours, particles as dots"""
    base = np.array([(14, 16, 30), (110, 100, 90), (150, 150, 150), (30, 130, 50), (120, 80, 40), (255, 90, 20),
                     (255, 160, 40), (120, 120, 130)], np.uint8)
    h = Host()
    shots = []
    for f in range(frames):
        h.frame()
        if f in at:
            g = h.grid()
            rgb = base[g.T & 7].copy()
            rgb[(g.T & 7) == ASH] = np.array((90, 90, 90))
            for i, (px, py) in enumerate(h.pixels()):
                x, y = px // 2, py // 2
                rgb[max(y - 1, 0):y + 1, max(x - 1, 0):x + 1] = (255, 255, 0) if i >= LIGHTS else (255, 60, 200) if i >= STAR else (255, 40, 40)
            shots.append(np.kron(rgb, np.ones((2, 2, 1), np.uint8)))
            cnt = [int(((g & 7) == m).sum()) for m in range(8)]
            print("frame %4d: " % f + ", ".join("%s %d" % (NAMES[m], cnt[m]) for m in (ASH, NEEDLE, WOOD, HOT, FIRE, SMOKE)))
    h.u.ok()
    rows = [np.concatenate(shots[i:i + 2], 1) for i in range(0, len(shots), 2)]
    png(os.path.join(out, "quick.png"), np.concatenate(rows, 0))
    print("the particle program %d entries; a frame's MCP work %.3f ms" % (h.entries, h.clocks / frames / CLOCK * 1e3))


# ---------------------------------------------------------------- what humbug.asm needs
ART_AT, BG_AT, DUMP_AT = 0x50000, 0x40000, 0x5A800
JOB = 29                                # a DMA job's bytes; its destination's bank is byte 25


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


def grid_bytes(g):
    b = np.zeros((W, LINE), np.uint8)
    b[:, :H] = g
    return b.tobytes()


def part_bytes():
    """the particles' records as a show starts"""
    rec = np.zeros((N, 8), np.float32)
    for i, (x, y, r) in enumerate(PTS):
        rec[i, :4] = (x, y, x, y)
    rec[CANDLE, LIGHT] = FLAME
    rec[TREE + TRUNK_N:, GHOST] = 1.0
    b = bytearray(rec.tobytes())
    for i, (x, y, r) in enumerate(PTS):
        b[32 * i + 24:32 * i + 28] = struct.pack("<HH", S.f32(1.0) >> 16, S.f32(r) >> 16)
    return bytes(b)


def pal_bytes(pal):
    sw = lambda v: ((v & 15) << 4) | (v >> 4)
    return bytes(sw(int(pal[i][ch])) for ch in range(3) for i in range(256))


def write(out):
    os.makedirs(out, exist_ok=True)
    tab = b"".join(int(e).to_bytes(4, "little") for e in C.table(rule, by_columns=True))
    for name, part in (("humbug.ta1", tab[:65536]), ("humbug.ta2", tab[65536:])):
        open(os.path.join(out, name), "wb").write(b"\0\0" + part)
    open(os.path.join(out, "humbug.bg"), "wb").write(b"\0\0" + fb_bytes(BG))
    art, at = bytearray(), []
    for name, img, dx, dy in SPRITES:                               # a picture: its columns one after the other
        at.append(len(art))
        art += img.T.tobytes()
    grid_at = len(art)
    art += grid_bytes(scene())
    parts_at = len(art)
    art += part_bytes()
    assert ART_AT + len(art) <= DUMP_AT and DUMP_AT + (BANKS + 1) * 2048 <= 0x60000, len(art)
    open(os.path.join(out, "humbug.art"), "wb").write(b"\0\0" + bytes(art))
    open(os.path.join(out, "humbug_pal.bin"), "wb").write(pal_bytes(A.PAL))
    open(os.path.join(out, "humbug_recs.bin"), "wb").write(b"".join(int(r).to_bytes(4, "little") for r in records()))
    prog = stream(p_step())
    open(os.path.join(out, "humbug_lists.bin"), "wb").write(lists())
    open(os.path.join(out, "humbug_sticks.bin"), "wb").write(b"".join(STICKS[k].tobytes() for k in ("star", "candle", "cane")))
    open(os.path.join(out, "humbug_prog.bin"), "wb").write(prog)
    cast_ = bytearray()
    for t in range(T_GONE):
        who, x, y, _ = cast(t)
        cast_ += bytes((0 if who == NONE else who + 1, x + 64, y))
    open(os.path.join(out, "humbug_cast.bin"), "wb").write(cast_)
    by = lambda vals: "!byte " + ", ".join(str(v & 255) for v in vals)
    candle = [(x, y) for x in (CANDLE_X - 1, CANDLE_X) for y in range(CANDLE_TOP, FLOOR - 2)]
    inc = ["; humbug.inc - written by humbug.py", "W = %d" % W, "H = %d" % H, "LINE = %d" % LINE, "BANKS = %d" % BANKS,
           "GRIDW = %d" % GRIDW, "CWORDS = %d" % (H // 4), "CPAIRS = %d" % (W // 2), "CSTRIDE = %d" % (LINE // 4),
           "CRATE = $%03x" % (CRATE << 8), "JOB = %d" % JOB, "NPART = %d" % N, "NBALLS = %d" % N_BALLS,
           "STAR = %d" % STAR, "CANDLE = %d" % CANDLE, "CANES = %d" % CANES, "NCANES = %d" % N_CANES,
           "LIGHTS = %d" % LIGHTS, "NLIGHTS = %d" % N_LIGHTS, "PROGLEN = %d" % len(prog),
           "LISTLEN = %d" % len(lists()), "NPAIRS = %d" % len(PAIRS), "NLINKS = %d" % len(LINKS),
           "T_KICK = %d" % T_KICK, "T_GONE = %d" % T_GONE, "T_DARK = %d" % T_DARK,
           "T_BANNER = %d" % T_BANNER, "T_BANEND = %d" % (T_END - 10), "T_END = %d" % T_END,
           "FLAME = %d" % FLAME,
           "FLAME_X = %d" % CANDLE_X, "FLAME_Y = %d" % (CANDLE_TOP - 1),
           "BG = $%05x" % BG_AT, "ART = $%05x" % ART_AT, "DUMP = $%05x" % DUMP_AT,
           "ART_GRID = ART + %d" % grid_at, "ART_PARTS = ART + %d" % parts_at, "PARTLEN = %d" % (32 * N),
           "SPR_STAR = %d" % SPR["star0"], "SPR_CANDLE = %d" % SPR["candle0"], "SPR_CANE = %d" % SPR["cane0"],
           "SPR_BULB = %d" % SPR["bulb_gold1"], "SPR_BANNER = %d" % SPR["banner"],
           "BAN_X = %d" % BAN_X, "BAN_Y = %d" % BAN_Y,
           "!macro spr_w { %s }" % by(img.shape[1] for _, img, _, _ in SPRITES),
           "!macro spr_wh { %s }" % by(img.shape[1] >> 8 for _, img, _, _ in SPRITES),
           "!macro spr_h { %s }" % by(img.shape[0] for _, img, _, _ in SPRITES),
           "!macro spr_dx { %s }" % by(dx for _, _, dx, _ in SPRITES),
           "!macro spr_dy { %s }" % by(dy for _, _, _, dy in SPRITES),
           "!macro spr_lo { %s }" % by(a for a in at),
           "!macro spr_hi { %s }" % by(a >> 8 for a in at),
           "!macro spr_last_lo { %s }" % by(a + (img.shape[1] - 1) * img.shape[0] for a, (_, img, _, _) in zip(at, SPRITES)),
           "!macro spr_last_hi { %s }" % by((a + (img.shape[1] - 1) * img.shape[0]) >> 8 for a, (_, img, _, _) in zip(at, SPRITES)),
           "!macro ball_pic { %s }" % by(BALLS[i % 5] for i in range(N_BALLS)),
           "!macro candle_cells { %s }" % by(v for c in candle for v in c), "NCANDLE = %d" % len(candle),
           "!macro pokes { %s }" % by(poke_bytes()), "POKE_KICK = 0", "POKE_FALL = %d" % (9 * len(pokes("kick")) + 1),
           "!macro segs { %s }" % by(v for seg in SEGS for v in seg), "NSEGS = %d" % len(SEGS),
           "T_FALL = %d" % T_FALL, "N_START = %d" % N_START, "N_KICKED = %d" % N_KICKED, "LINK_TIMES = %d" % LINK_TIMES,
           "NEEDLE = %d" % NEEDLE, "ASHB = %d" % ASH, "CHARRED = %d" % CHARRED]
    open(os.path.join(out, "humbug_wood.bin"), "wb").write(bytes(v for c in WOODCELLS for v in c))
    sc = b"".join(struct.pack("<HHBBB", t, sidf(hz), ctrl, ad, sr) for t, hz, ctrl, ad, sr in script()) + b"\xff\xff"
    open(os.path.join(out, "humbug_script.bin"), "wb").write(sc)
    inc += ["NTING = %d" % N_TING, "FIRE_FROM = %d" % FIRE_FROM,
            "!macro ting_note { %s }" % by([i % 5 for i in range(N_BALLS)] + [5]),
            "!macro ting_lo { %s }" % by(sidf(hz) for hz in TING_HZ),
            "!macro ting_hi { %s }" % by(sidf(hz) >> 8 for hz in TING_HZ)]
    open(os.path.join(out, "humbug.inc"), "w").write("\n".join(inc) + "\n")
    # the picture: for each of the window's banks, its 16 columns, each as two columns of pixels;
    # a job reads a column's 100 cells twice each (its source moves on by half a byte) and writes
    # 200 pixels a row apart (its destination by 8), leaving out what is 0: the room shows there
    lines = ["; humbug_dma.inc - written by humbug.py: %d jobs" % (BANKS * 33)]
    for b in range(BANKS):
        lines.append("        +picbank %d" % b)
        for x in range(16 * b, 16 * b + 16):
            for h in (0, 1):
                px = 2 * x + h
                last = b == BANKS - 1 and x == 16 * b + 15 and h == 1
                lines.append("        +picjob %d, %d, %s" % ((x & 15) * LINE, (px >> 3) * 1600 + (px & 7), "$00" if last else "$04"))
    open(os.path.join(out, "humbug_dma.inc"), "w").write("\n".join(lines) + "\n")
    return len(tab), len(art), len(prog), len(cast_)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else os.path.join(HERE, "out")
    os.makedirs(out, exist_ok=True)
    if "--quick" in sys.argv:
        quick(out)
    if "--preview" in sys.argv:
        preview(out, "--nomovie" not in sys.argv)
    if not [a for a in sys.argv[1:] if a.startswith("--")]:
        n, a, pl, cl = write(out)
        h = Host()
        crash = None
        for f in range(T_END):
            h.frame()
            if crash is None and f > T_FALL and h.rec[TREE + TRUNK_N - 1, Y] > FLOOR - 1.5:
                crash = f
        assert crash == T_CRASH, "the trunk's top reaches the floor at frame %s, not at T_CRASH" % crash
        print("humbug: %d x %d cells by columns, %d particles; the table %d bytes, the pictures %d, the program %d entries "
              "(%d bytes), the creature's script %d; a frame's MCP work %.3f ms by the model; a show's sound: %d tings, "
              "%d crackles, %d of the script's %d events"
              % (W, H, N, n, a, h.entries, pl, cl, h.clocks / T_END / CLOCK * 1e3, h.sound.tings, h.sound.cracks,
                 h.sound.events, len(script())))

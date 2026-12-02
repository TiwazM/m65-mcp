"""MCP-4 stage 0, workload 2: cells. Sand, water, oil, fire and smoke.

The grid is cut into blocks of 2 x 2 cells. A block's four cells (3 bits
each: 8 materials) and three random bits are the address into a table of
32,768 entries; the entry is the block's four new cells. Every step the cut
moves by one cell, down and right, and back. That is all the unit would do:
what the materials are and how they behave is the table, which software
loads. Here `rule()` writes the table from a few lines about each material.

This is the proposed unit simulated on the host with numpy. Its clocks are
counted from the memory accesses a step needs, not measured: the unit is
not designed yet (MCP4.md).

    python3 cells.py                the run, the counts, out/cells.png
"""
import argparse, os
from stage0 import np, png, OUT, CLOCK

EMPTY, STONE, SAND, WATER, OIL, WOOD, FIRE, SMOKE = range(8)
NAMES = "empty stone sand water oil wood fire smoke".split()
MOVES = (True, False, True, True, True, False, True, True)
HEAVY = (0, 9, 3, 2, 1, 9, -1, -2)        # what sinks under what
FLOWS = (False, False, False, True, True, False, True, True)   # spreads sideways
RARE_BITS = 4                               # the third random bit is set one time in 16


def rule(a, b, c, d, r0, r1, rare):
    """a b over c d: the block a step later. r0, r1: coin tosses; rare: 1 in 16."""
    q = [a, b, c, d]
    # what burns, what puts out, what burns down
    if FIRE in q:
        for i in range(4):
            if q[i] == OIL and r0:
                q[i] = FIRE
            elif q[i] == WOOD and rare:
                q[i] = FIRE
        if WATER in q:
            q = [SMOKE if m == FIRE else m for m in q]
        elif r0 and r1:
            for i in range(4):
                if q[i] == FIRE and (a, b, c, d)[i] == FIRE:
                    q[i] = SMOKE
                    break
    if rare:
        q = [EMPTY if m == SMOKE else m for m in q]
    # down: the heavier of a column sinks (smoke and fire are lighter than nothing; they rise half the time)
    for t, u in ((0, 2), (1, 3)):
        if MOVES[q[t]] and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]]:
            if HEAVY[q[u]] >= 0 or r0:
                q[t], q[u] = q[u], q[t]
    # aslant: what cannot sink slides into the other column's lower cell
    for t, u, side, under in ((0, 3, 1, 2), (1, 2, 0, 3)):
        if (MOVES[q[t]] and HEAVY[q[t]] > 0 and MOVES[q[u]] and HEAVY[q[t]] > HEAVY[q[u]]
                and MOVES[q[side]] and HEAVY[q[t]] > HEAVY[q[side]] and HEAVY[q[under]] >= HEAVY[q[t]]
                and (q[t] != SAND or r1)):
            q[t], q[u] = q[u], q[t]
            break
    # sideways: what flows changes places with its lighter neighbour, half the time
    if r1:
        for t, u in ((2, 3), (0, 1)):
            if q[t] != q[u] and MOVES[q[t]] and MOVES[q[u]] and (FLOWS[q[t]] or FLOWS[q[u]]) \
                    and SAND not in (q[t], q[u]):
                q[t], q[u] = q[u], q[t]
                break
    return q


def table():
    t = np.zeros(1 << 15, np.uint16)
    for k in range(1 << 15):
        a, b, c, d = k & 7, k >> 3 & 7, k >> 6 & 7, k >> 9 & 7
        q = rule(a, b, c, d, k >> 12 & 1, k >> 13 & 1, k >> 14 & 1)
        t[k] = q[0] | q[1] << 3 | q[2] << 6 | q[3] << 9
    return t


class Cells:
    def __init__(self, w, h, tab, seed=1):
        assert w % 2 == 0 and h % 2 == 0
        self.w, self.h, self.tab = w, h, tab
        self.g = np.zeros((h, w), np.uint8)
        self.rng = np.random.default_rng(seed)
        self.steps = 0

    def step(self):
        o = self.steps & 1                 # the cut: at 0, or one cell down and right
        v = self.g[o:self.h - o, o:self.w - o]
        a, b, c, d = v[0::2, 0::2], v[0::2, 1::2], v[1::2, 0::2], v[1::2, 1::2]
        bits = self.rng.integers(0, 4, a.shape).astype(np.uint16)
        bits |= (self.rng.integers(0, 1 << RARE_BITS, a.shape) == 0).astype(np.uint16) << 2
        q = self.tab[a.astype(np.uint16) | b.astype(np.uint16) << 3 | c.astype(np.uint16) << 6
                     | d.astype(np.uint16) << 9 | bits << 12]
        v[0::2, 0::2], v[0::2, 1::2], v[1::2, 0::2], v[1::2, 1::2] = q & 7, q >> 3 & 7, q >> 6 & 7, q >> 9 & 7
        self.steps += 1
        return a.size                      # blocks


PAL = np.array([(14, 16, 30), (96, 98, 110), (224, 190, 110), (60, 120, 230), (120, 84, 40),
                (150, 104, 60), (255, 150, 40), (150, 150, 160)], np.uint8)


def picture(g, scale=2):
    rgb = PAL[g].astype(np.int16)
    yy, xx = np.mgrid[0:g.shape[0], 0:g.shape[1]]
    grain = ((xx * 7 + yy * 13) % 5 - 2) * 4       # a little grain, by the place
    rgb = np.clip(rgb + (grain * (g != EMPTY))[..., None], 0, 255).astype(np.uint8)
    return np.kron(rgb, np.ones((scale, scale, 1), np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--w", type=int, default=160)
    ap.add_argument("--h", type=int, default=100)
    ap.add_argument("--steps", type=int, default=1400)
    a = ap.parse_args()
    tab = table()
    same = sum(1 for k in range(1 << 15) if tab[k] == (k & 0xFFF))
    c = Cells(a.w, a.h, tab)
    g, w, h = c.g, a.w, a.h
    g[0], g[-1], g[:, 0], g[:, -1] = STONE, STONE, STONE, STONE
    g[h * 6 // 10, w // 8:w * 4 // 10] = STONE                     # a shelf
    g[h * 6 // 10 - 12:h * 6 // 10, w // 8] = STONE
    g[h * 45 // 100:h * 47 // 100, w // 2:w * 8 // 10] = WOOD      # a wooden beam
    g[h * 47 // 100:h - 1, w * 62 // 100:w * 64 // 100] = WOOD     # and its post
    g[h - 14:h - 1, w * 66 // 100:w - 1] = OIL                     # a pool of oil
    shots = {a.steps * k // 5 for k in range(1, 5)} | {a.steps - 1}
    strip, blocks = [], 0
    for s in range(a.steps):
        if s < a.steps * 55 // 100:
            g[2, w * 22 // 100:w * 22 // 100 + 3] = SAND           # sand pours
            g[2, w * 45 // 100:w * 45 // 100 + 2] = WATER          # and water
        if s == a.steps * 45 // 100:
            g[h - 16:h - 14, w * 9 // 10:w * 9 // 10 + 3] = FIRE   # a spark over the oil
        blocks += c.step()
        assert (g[0] == STONE).all() and (g[-1] == STONE).all()
        if s in shots:
            strip.append(picture(g))
    png(os.path.join(OUT, "cells.png"), np.concatenate(strip, 0))
    per = blocks / a.steps
    print("grid %d x %d, %d steps; materials: %s" % (w, h, a.steps, ", ".join(NAMES)))
    print("the table: %d entries of 12 bits (%d KB as 16-bit words), of which %d change something" %
          (len(tab), len(tab) * 2 // 1024, len(tab) - same))
    print("left at the end: " + ", ".join("%s %d" % (NAMES[m], int((g == m).sum())) for m in range(8)))
    print("a step: %.0f blocks; a word of four cells read and one written for every two blocks" % per)
    for name, ports in (("the memory's one port", 2.0), ("a port to read and one to write", 1.0)):
        for ww, hh in ((w, h), (2 * w, 2 * h)):
            bl = ww * hh / 4
            print("  %-32s %3d x %3d: %6.0f clocks a step, %.2f ms; %4.1f steps in a millisecond" %
                  (name, ww, hh, bl * ports, bl * ports / CLOCK * 1e3, CLOCK / 1e3 / (bl * ports)))
    for ww, hh in ((w, h), (2 * w, 2 * h)):
        print("  to the screen by DMA, %d x %d bytes: %.2f ms" % (ww, hh, ww * hh * 2 / CLOCK * 1e3))


if __name__ == "__main__":
    main()

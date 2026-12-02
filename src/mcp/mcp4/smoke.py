"""MCP-4 stage 0, workload 3: smoke on a grid of numbers.

Stam's "stable fluids" on N x N cells (N = 64): the smoke and its velocity
are carried along the flow (a look back along the velocity, four cells
blended), then the velocity is made free of divergence (a pressure, by
Jacobi sweeps). Every sum is an MCP program on the model with the
hardware's clocks; the host does what the CPU would (the source, the order
of the PRUNs), and the same step in numpy checks the programs.

A cell is four FP32: u, v (the velocity, cells a step), d (the smoke) and
one more word: the pressure while the step runs, the pixel after it. Two
buffers of N x N cells: the state and the next state, which is also the
scratch for the pressure. 2 x 64 x 64 x 16 bytes = 128 KB.

    python3 smoke.py                the run, its clocks, out/smoke.png
    python3 smoke.py --n 32 --sweeps 20
"""
import argparse, os
from stage0 import *

BETA, DECAY = 0.08, 0.995             # how the smoke lifts the air; what of it is left a step later
DRAG = 0.985                          # what of its velocity the air keeps
LIM = 0.99                            # --advect limited: no faster than this, cells a step
OMEGA = 1.7                           # --solver sor: the over-relaxation
U, V, D, PW = range(4)                # a cell's words


def progs(n):
    row = 4 * n
    lo, hi = 0.5, n - 1.5

    def lerps(*sets):
        """each (a, b, c, e, k): Fa = the field k blended: P2 the upper two cells, P3 the
        lower; F4, F5 the fractions. Step by step for all fields at once: commands go in
        order, so a field's chain written out whole would hold the next field up."""
        out = []
        for a, b, c, e, k in sets:
            out += [ein(a, 2, k), ein(b, 2, 4 + k), ein(c, 3, k), ein(e, 3, 4 + k)]
        for a, b, c, e, k in sets:
            out += [sub3(b, b, a), sub3(e, e, c)]
        for a, b, c, e, k in sets:
            out += [fma(a, b, 4), fma(c, e, 4)]
        out += [sub3(c, c, a) for a, b, c, e, k in sets]
        out += [fma(a, c, 5) for a, b, c, e, k in sets]
        return out

    # advect: P1 the cell, P4 its place in the next state; F12, F13 its column and row
    adv = Prog()
    adv(ein(0, 1, U), ein(1, 1, V), sub3(4, 12, 0), sub3(5, 13, 1),
        mem("FMAX", 4, lo), mem("FMIN", 4, hi), mem("FMAX", 5, lo), mem("FMIN", 5, hi),
        reg("FRINT", 6, 4), reg("FRINT", 7, 5), reg("FSUB", 4, 6), reg("FSUB", 5, 7),
        mem("FMUL", 6, 4.0), mem("FMUL", 7, float(row)), reg("FADD", 7, 6))
    adv.base_at = len(adv)            # the state's first word, as a number: rewritten every frame
    adv(mem("FADD", 7, 0.0), pidx(2, 0, 7), pset(3, row, src=2))
    adv(*lerps((0, 1, 2, 3, U), (8, 9, 10, 11, V), (6, 7, 14, 15, D)))
    adv(reg("FMOVE", 9, 6), mem("FMUL", 9, BETA), reg("FSUB", 8, 9), mem("FMUL", 6, DECAY),
        mem("FMUL", 0, DRAG), mem("FMUL", 8, DRAG),
        vout(0, V_FP32, 0, 4), vout(8, V_FP32, 4, 4), vout(6, V_FP32, 8, 4),
        mem("FADD", 12, 1.0), pset((1, 4), 4, rel=True), pend())

    # advect with the speed limited to under a cell a step: the look back lands in the
    # cell or the one before it, so no number has to be made into a pointer: two
    # compares say which. No column and row either: all is relative to the cell.
    lim = Prog()
    lim(ein(0, 1, U), ein(1, 1, V), reg("FNEG", 4, 0), reg("FNEG", 5, 1),
        mem("FMAX", 4, -LIM), mem("FMIN", 4, LIM), mem("FMAX", 5, -LIM), mem("FMIN", 5, LIM),
        pset(2, 0, src=1), mem("FCMP", 4, 0.0))
    lim.skip(GREATER | EQUAL)
    lim(mem("FADD", 4, 1.0), pset(2, -4, rel=True))
    lim.land()
    lim(mem("FCMP", 5, 0.0))
    lim.skip(GREATER | EQUAL)
    lim(mem("FADD", 5, 1.0), pset(2, -row, rel=True))
    lim.land()
    lim(pset(3, row, src=2))
    lim(*lerps((0, 1, 2, 3, U), (8, 9, 10, 11, V), (12, 13, 14, 15, D)))
    lim(reg("FMOVE", 9, 12), mem("FMUL", 9, BETA), reg("FSUB", 8, 9), mem("FMUL", 12, DECAY),
        mem("FMUL", 0, DRAG), mem("FMUL", 8, DRAG),
        eout(0, 4, U), eout(8, 4, V), eout(12, 4, D), pset((1, 4), 4, rel=True), pend())

    # the pressure in place, over-relaxed, every other cell (red-black): a cell's four
    # neighbours are of the other colour, so each sees the newest values. One or two
    # cells a pass (the cell and the next but one). P1-P3 the rows, at the cell to
    # the left. F15 = omega / 4
    def sor(cells):
        p = Prog()
        sets = ((0, 0), (8, 8))[:cells]
        for r, o in sets:
            p(ein(r, 2, o + PW), ein(r + 1, 2, o + 8 + PW), ein(r + 2, 1, o + 4 + PW), ein(r + 3, 3, o + 4 + PW),
              ein(r + 4, 2, o + 4 + U), ein(r + 5, 2, o + 4 + PW))
        for step in (lambda r, o: (add3(r, r, r + 1), add3(r + 2, r + 2, r + 3), mem("FMUL", r + 5, 1 - OMEGA)),
                     lambda r, o: (reg("FADD", r, r + 2),), lambda r, o: (reg("FSUB", r, r + 4),),
                     lambda r, o: (fma(r + 5, r, 15),), lambda r, o: (eout(r + 5, 2, o + 4 + PW),)):
            for r, o in sets:
                p(*step(r, o))
        p(pset((1, 2, 3), 16, rel=True), pend())
        return p

    # divergence, two cells a pass: P1-P3 the rows above, of and below the cell, at the
    # cell to its left; P4 the scratch's cell. F15 = 0 (the pressure starts there)
    div = Prog()
    for c, (r, o) in enumerate(((0, 0), (8, 4))):
        div(ein(r, 2, o + U), ein(r + 1, 2, o + 8 + U), ein(r + 2, 1, o + 4 + V), ein(r + 3, 3, o + 4 + V))
    div(*[sub3(r + k, r + k, r + k - 1) for r in (0, 8) for k in (1, 3)])
    div(*[add3(r + 1, r + 1, r + 3) for r in (0, 8)], *[mem("FMUL", r + 1, 0.5) for r in (0, 8)])
    for c, r in enumerate((0, 8)):
        div(vout(r + 1, V_FP32, 16 * c + 4 * U, 4), vout(15, V_FP32, 16 * c + 4 * PW, 4))
    div(pset((1, 2, 3, 4), 8, rel=True), pend())

    # Jacobi, two cells a pass: the pressure from word s to word t. P1-P3 the scratch's
    # rows at the cell to the left, P4 the cell. The divergence is the cell's word 0.
    def jacobi(s, t):
        p = Prog()
        p(ein(0, 2, s), ein(1, 2, 8 + s), ein(2, 1, 4 + s), ein(3, 3, 4 + s), ein(4, 2, 4),
          ein(8, 2, 4 + s), ein(9, 2, 12 + s), ein(10, 1, 8 + s), ein(11, 3, 8 + s), ein(12, 2, 8),
          add3(0, 0, 1), add3(2, 2, 3), add3(8, 8, 9), add3(10, 10, 11),
          reg("FADD", 0, 2), reg("FADD", 8, 10), reg("FSUB", 0, 4), reg("FSUB", 8, 12),
          mem("FMUL", 0, 0.25), mem("FMUL", 8, 0.25),
          vout(0, V_FP32, 4 * t, 4), vout(8, V_FP32, 16 + 4 * t, 4),
          pset((1, 2, 3, 4), 8, rel=True), pend())
        return p

    # the pressure's slope off the velocity, two cells a pass: P1-P3 the scratch's rows,
    # P4 the next state's cell. F15 = 0.5
    grad = Prog()
    for c, (r, o) in enumerate(((0, 0), (8, 4))):
        grad(ein(r, 2, o + PW), ein(r + 1, 2, o + 8 + PW), ein(r + 2, 1, o + 4 + PW), ein(r + 3, 3, o + 4 + PW),
             ein(r + 4, 4, o + U), ein(r + 5, 4, o + V))
    grad(*[sub3(r + k, r + k, r + k - 1) for r in (0, 8) for k in (1, 3)])
    grad(*[fms(r + 4 + k, r + 1 + 2 * k, 15) for r in (0, 8) for k in (0, 1)])
    for c, r in enumerate((0, 8)):
        grad(vout(r + 4, V_FP32, 16 * c + 4 * U, 4), vout(r + 5, V_FP32, 16 * c + 4 * V, 4))
    grad(pset((1, 2, 3, 4), 8, rel=True), pend())

    # the picture, four cells a pass: the smoke as a u16 into each cell's last word (its
    # high byte is the pixel). P1 the cell, P2 two cells on
    pic = Prog()
    pic(ein(0, 1, D), ein(1, 1, 4 + D), ein(2, 1, 8 + D), ein(3, 1, 12 + D),
        vout(0, V_U16, 12, 1), vout(1, V_U16, 28, 1), vout(2, V_U16, 12, 2), vout(3, V_U16, 28, 2),
        pset((1, 2), 16, rel=True), pend())

    # the picture twice as wide and high, blended: two cells a pass make 4 x 2 pixels.
    # P1, P2 the cell's row and the one below; P3, P4 the two rows of pixels
    big = Prog()
    big(ein(0, 1, D), ein(2, 1, 4 + D), ein(8, 1, 8 + D), ein(4, 2, D), ein(6, 2, 4 + D), ein(9, 2, 8 + D),
        add3(1, 0, 2), add3(3, 2, 8), add3(5, 4, 6), add3(7, 6, 9),      # sums along the rows
        add3(4, 4, 0), add3(6, 6, 2), add3(5, 5, 1), add3(7, 7, 3),      # and down
        mem("FMUL", 1, 0.5), mem("FMUL", 3, 0.5),
        mem("FMUL", 4, 0.5), mem("FMUL", 6, 0.5), mem("FMUL", 5, 0.25), mem("FMUL", 7, 0.25),
        voutc(0, 0, 3), voutc(1, 0, 4), pset((1, 2), 8, rel=True), pset((3, 4), 1, rel=True), pend())
    # --loops: the same passes over the whole grid in one PRUN each, with the counters:
    # C0 the passes of a row, C1 the rows; at a row's end the pointers step over the ring
    def grid(body, ptrs, step):
        g = Prog()
        g.label("cell")
        g(*body[:-1])                 # (without its PEND)
        g.loop(0, "cell")
        g(pset(ptrs, step, rel=True))
        g.loop(1, "cell")
        return g
    inner = n - 2
    g_adv = grid(lim, (1, 4), 8)(pend())
    g_div = grid(div, (1, 2, 3, 4), 8)(pend())
    g_grad = grid(grad, (1, 2, 3, 4), 8)(pend())
    # all the sweeps: two of them (there and back between the two words), C2 times
    g_jac = Prog()
    for k, (a, b) in enumerate(((PW, V), (V, PW))):
        g_jac.label("j%d" % k)
        g_jac(*jacobi(a, b)[:-1])
        g_jac.loop(0, "j%d" % k)
        g_jac(pset((1, 2, 3, 4), 8, rel=True))
        g_jac.loop(1, "j%d" % k)
        g_jac(pset((1, 2, 3, 4), -inner * row, rel=True))     # back to the first row
    g_jac.loop(2, "j0")
    g_jac(pend())
    return dict(advect=adv, limited=lim, div=div, jacobi0=jacobi(PW, V), jacobi1=jacobi(V, PW),
                sor2=sor(2), sor1=sor(1), grad=grad, pic=pic, big=big,
                g_adv=g_adv, g_div=g_div, g_jac=g_jac, g_grad=g_grad)


def reference(cur, n, sweeps, limited, use_sor):
    """the same step in numpy, float32: the next state, and how much divergence
    the pressure took out of it (what is left over what there was)"""
    f = np.float32
    u, v, d = cur[..., U], cur[..., V], cur[..., D]
    new = np.zeros_like(cur)
    j, i = np.mgrid[1:n - 1, 1:n - 1].astype(f)
    if limited:
        x = i + np.clip(-u[1:-1, 1:-1], f(-LIM), f(LIM))
        y = j + np.clip(-v[1:-1, 1:-1], f(-LIM), f(LIM))
    else:
        x = np.clip(i - u[1:-1, 1:-1], f(0.5), f(n - 1.5))
        y = np.clip(j - v[1:-1, 1:-1], f(0.5), f(n - 1.5))
    i0, j0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - i0, y - j0

    def blend(a):
        top = a[j0, i0] + (a[j0, i0 + 1] - a[j0, i0]) * fx
        bot = a[j0 + 1, i0] + (a[j0 + 1, i0 + 1] - a[j0 + 1, i0]) * fx
        return top + (bot - top) * fy
    nu, nv, nd = blend(u), blend(v), blend(d)
    nv = nv - nd * f(BETA)
    new[1:-1, 1:-1, U], new[1:-1, 1:-1, V], new[1:-1, 1:-1, D] = nu * f(DRAG), nv * f(DRAG), nd * f(DECAY)
    u, v = new[..., U], new[..., V]
    dv = np.zeros((n, n), f)
    dv[1:-1, 1:-1] = ((u[1:-1, 2:] - u[1:-1, :-2]) + (v[2:, 1:-1] - v[:-2, 1:-1])) * f(0.5)
    p = np.zeros((n, n), f)
    jj, ii = np.mgrid[0:n, 0:n]
    inside = (ii > 0) & (ii < n - 1) & (jj > 0) & (jj < n - 1)
    for k in range(sweeps):
        if use_sor:
            for colour in (0, 1):
                m = inside & ((ii + jj) % 2 == colour)
                q = np.zeros((n, n), f)
                q[1:-1, 1:-1] = ((p[1:-1, :-2] + p[1:-1, 2:]) + (p[:-2, 1:-1] + p[2:, 1:-1]) - dv[1:-1, 1:-1])
                p[m] = p[m] * f(1 - OMEGA) + q[m] * f(OMEGA / 4)
        else:
            q = np.zeros((n, n), f)
            q[1:-1, 1:-1] = ((p[1:-1, :-2] + p[1:-1, 2:]) + (p[:-2, 1:-1] + p[2:, 1:-1]) - dv[1:-1, 1:-1]) * f(0.25)
            p = q
    u[1:-1, 1:-1] -= (p[1:-1, 2:] - p[1:-1, :-2]) * f(0.5)
    v[1:-1, 1:-1] -= (p[2:, 1:-1] - p[:-2, 1:-1]) * f(0.5)
    # what is left of the pressure's own equation, against what there was (root mean squares)
    lap = (p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1]) - 4 * p[1:-1, 1:-1]
    left = float(np.sqrt(np.mean((lap - dv[1:-1, 1:-1]) ** 2)) / max(np.sqrt(np.mean(dv[1:-1, 1:-1] ** 2)), 1e-12))
    return new, left


def main():
    global OMEGA
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=64)
    ap.add_argument("--sweeps", type=int, default=10)
    ap.add_argument("--frames", type=int, default=160)
    ap.add_argument("--advect", choices=("general", "limited"), default="limited")
    ap.add_argument("--solver", choices=("jacobi", "sor"), default="sor")
    ap.add_argument("--omega", type=float, default=OMEGA)
    ap.add_argument("--loops", action="store_true", help="a pass over the grid is one PRUN (PCNT, PLOOP)")
    a = ap.parse_args()
    OMEGA = a.omega
    n, row = a.n, 4 * a.n
    assert a.sweeps % 2 == 0 and n % 4 == 0
    limited, use_sor = a.advect == "limited", a.solver == "sor"
    words = n * n * 4
    sbits = max(15, (2 * words * 4 - 1).bit_length())
    u = Unit(sbits)
    pr = progs(n)
    at = {k: u.load(p) for k, p in pr.items()}
    st = u.words(0, 2 * words)
    buf = [st[:words].reshape(n, n, 4), st[words:].reshape(n, n, 4)]
    base = [0, words]
    u.cmd(setctrl(1))                  # toward -inf: FRINT is a floor
    cell = lambda b, i, j: base[b] + (j * n + i) * 4
    inner = n - 2
    worst_err, frames, strip, left = 0.0, [], [], []
    shots = {a.frames // 8, a.frames // 3, a.frames * 2 // 3, a.frames - 1}
    for fr in range(a.frames):
        c, s = fr & 1, 1 - (fr & 1)    # the state; the next state and scratch
        # the source: what the CPU writes through the window
        w = max(2, n // 12)
        sway = int(round(n * 0.08 * np.sin(fr * 0.11)))
        buf[c][n - 4:n - 2, n // 2 - w + sway:n // 2 + w + sway, D] = 0.98
        buf[c][n - 4:n - 2, n // 2 - w + sway:n // 2 + w + sway, V] = -1.2
        buf[c][n - 4:n - 2, n // 2 - w + sway:n // 2 + w + sway, U] = 0.25 * np.sin(fr * 0.23)
        # the next state's ring is still: all zeros (it held the last picture: fills by the DMA, 4 KB)
        for b in (buf[s][0], buf[s][-1], buf[s][:, 0], buf[s][:, -1]):
            b[:] = 0
        want, lf = reference(buf[c].copy(), n, a.sweeps, limited, use_sor)
        if fr >= a.frames // 2:
            left.append(lf)
        t0 = u.clock()
        q0 = u.queued
        u.k.k_prog(at["advect"] + pr["advect"].base_at, *mem("FADD", 7, float(base[c])))
        if a.loops:
            assert limited and not use_sor
            u.time("advect", pcnt(0, inner), pcnt(1, inner), pset(1, cell(c, 1, 1)), pset(4, cell(s, 1, 1)),
                   prun(at["g_adv"], 1), n=inner * inner)
        for j in range(1, n - 1) if not a.loops else ():
            if limited:
                u.time("advect", pset(1, cell(c, 1, j)), pset(4, cell(s, 1, j)), prun(at["limited"], inner), n=inner)
            else:
                u.time("advect", mem("FMOVE", 12, 1.0), mem("FMOVE", 13, float(j)), pset(1, cell(c, 1, j)),
                       pset(4, cell(s, 1, j)), prun(at["advect"], inner), n=inner)
        # from here on the old state is scratch: its ring's pressure words are 0 (two fills by the DMA)
        for b in (buf[c][0], buf[c][-1], buf[c][:, 0], buf[c][:, -1]):
            b[:, PW] = 0
            b[:, V] = 0

        def rows(name, prog, src, dst, count, *setup):
            for j in range(1, n - 1):
                u.time(name, *setup, pset(1, cell(src, 0, j - 1)), pset(2, cell(src, 0, j)), pset(3, cell(src, 0, j + 1)),
                       pset(4, cell(dst, 1, j)), prun(at[prog], inner // 2), n=inner)
        def whole(name, prog, src, dst, *setup, cells=inner * inner):
            u.time(name, *setup, pset(1, cell(src, 0, 0)), pset(2, cell(src, 0, 1)), pset(3, cell(src, 0, 2)),
                   pset(4, cell(dst, 1, 1)), prun(at[prog], 1), n=cells)
        if a.loops:
            whole("divergence", "g_div", s, c, pcnt(0, inner // 2), mem("FMOVE", 15, 0.0))
            whole("solver", "g_jac", c, c, pcnt(2, a.sweeps // 2), cells=inner * inner * a.sweeps)
            whole("gradient", "g_grad", c, s, mem("FMOVE", 15, 0.5))
        else:
            u.cmd(mem("FMOVE", 15, 0.0))
            rows("divergence", "div", s, c, 1)
        if a.loops:
            pass
        elif use_sor:
            u.cmd(mem("FMOVE", 15, OMEGA / 4))
            for k in range(a.sweeps):
                for colour in (0, 1):
                    for j in range(1, n - 1):
                        i0 = 1 if (1 + j) % 2 == colour else 2
                        u.time("solver", pset(1, cell(c, i0 - 1, j - 1)), pset(2, cell(c, i0 - 1, j)),
                               pset(3, cell(c, i0 - 1, j + 1)), prun(at["sor2"], inner // 4),
                               prun(at["sor1"], inner // 2 - 2 * (inner // 4)), n=inner // 2)
        else:
            for k in range(a.sweeps):
                rows("solver", "jacobi%d" % (k & 1), c, c, 1)
        if not a.loops:
            u.cmd(mem("FMOVE", 15, 0.5))
            rows("gradient", "grad", c, s, 1)
        t1 = u.clock()
        queued = u.queued - q0
        u.ok()
        got = buf[s][..., :3]
        worst_err = max(worst_err, float(np.abs(got - want[..., :3]).max()))
        # the picture: a byte a cell, and twice the size, blended, into the scratch
        u.time("picture", pset(1, base[s]), pset(2, base[s] + 8), prun(at["pic"], n * n // 4), n=n * n)
        for j in range(n - 1):
            u.time("picture x 2", pset(1, cell(s, 0, j)), pset(2, cell(s, 0, j + 1)),
                   pset(3, base[c] + (2 * j) * (2 * n) // 4), pset(4, base[c] + (2 * j + 1) * (2 * n) // 4),
                   prun(at["big"], n // 2 - 1), n=n - 2)
        frames.append(t1 - t0)
        if fr in shots:
            small = u.smem[4 * base[s] + 13:4 * base[s] + 4 * words:16].reshape(n, n).copy()
            bigp = u.smem[4 * base[c]:4 * base[c] + 4 * n * n].reshape(2 * n, 2 * n).copy()
            bigp[:, 2 * n - 4:] = 0
            bigp[2 * n - 2:] = 0
            pal = np.stack([np.clip(np.arange(256) * 1.6, 0, 255), np.clip(np.arange(256) * 1.25, 0, 255),
                            np.clip(40 + np.arange(256) * 1.0, 0, 255)], 1).astype(np.uint8)
            strip.append(np.concatenate([pal[np.kron(small, np.ones((4, 4), np.uint8))],
                                         pal[np.kron(bigp, np.ones((2, 2), np.uint8))]], 1))
    png(os.path.join(OUT, "smoke%d-%s-%s%d.png" % (n, a.advect, a.solver, a.sweeps)), np.concatenate(strip, 0))
    cells = inner * inner
    print("grid %d x %d, %d Jacobi sweeps, %d frames; state memory %d KB" % (n, n, a.sweeps, a.frames, (1 << sbits) // 1024))
    print("against numpy in float32: the largest difference in u, v, d over the run %.2g" % worst_err)
    print("program entries: %s = %d of 512" % ({k: len(p) for k, p in pr.items()}, u.at))
    print("%-14s %12s %10s %14s" % ("pass", "clocks/frame", "ms/frame", "clocks a cell"))
    print("advect: %s; solver: %s, %d sweeps: of its equation's residue it leaves %.1f%% (the later half's mean); the fastest air %.2f cells a step" %
          (a.advect, a.solver, a.sweeps, 100 * sum(left) / len(left), float(np.abs(buf[a.frames & 1][1:-1, 1:-1, :2]).max())))
    for k in ("advect", "divergence", "solver", "gradient", "picture", "picture x 2"):
        per = u.clocks[k] / u.count[k]
        print("%-14s %12.0f %10.3f %14.1f%s" % (k, u.clocks[k] / a.frames, ms(u.clocks[k]) / a.frames, per,
                                                 "  (a sweep: %.2f ms)" % ms(per * cells) if k == "solver" else ""))
    print("a step (without the pictures): %.2f ms on average, %.2f the longest: %.1f steps a second" %
          (ms(sum(frames)) / a.frames, ms(max(frames)), 1e3 / (ms(sum(frames)) / a.frames)))
    print("commands through the queue a step: %d" % queued)
    sstat = u.stat()
    print("of all clocks, a load or a store in %.0f%%" % (100 * (sstat["loads"] + sstat["stores"]) / u.clock()))
    tot = sum(u.clocks.values())
    print("of all clocks: waiting for a register %.0f%%, for the iterative unit %.0f%%, for the memory's port %.0f%%" %
          (100 * sstat["wait_reg"] / tot, 100 * sstat["wait_iter"] / tot, 100 * sstat["wait_mem"] / tot))


if __name__ == "__main__":
    main()

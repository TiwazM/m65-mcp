"""MCP-4 stage 1: the workloads' programs on src/vhdl/mcp.vhdl, in nvc.

Everything a run does here goes two ways: into the model with clocks
(stage0.py, clk4.c) and, as bus accesses, into a script for the unit's bench
(src/mcp/sim/tb_mcp.vhdl). The bench then reads the state memory back and
compares every byte with the model's, and reports the clocks of each timed
stretch, which are set beside the model's.

    python3 simcheck.py             all of it (some minutes)
    python3 simcheck.py passes      one kind only: passes, frame, smoke, cells, reset
"""
import os, re, subprocess, sys
from stage0 import *
import particles as P
import smoke as S

SIM = os.path.join(HERE, "..", "sim")
VHDL = os.path.join(HERE, "..", "..", "vhdl")


def stream(c):
    """a command's bytes for MSTREAM or MPLOAD"""
    form, op, regs, v = c
    if form == 0:
        return [op, regs]
    if form == 1:
        return [op, regs] + [v >> (8 * k) & 255 for k in range(4)]
    return [0x90, op, regs, v & 255]


class BusUnit(Unit):
    """A Unit that also writes the bench's script."""
    def __init__(self, sbits=17):
        super().__init__(sbits)
        self.lines = []
        self.seen_s = np.zeros(self.size, np.uint8)
        self.seen_v = np.zeros(16384, np.uint8)
        self.timed = []                  # (name, the model's clocks, bytes of commands, items)

    def W(self, a, v):
        self.lines.append("W %03X %02X" % (a, v & 255))

    def reg32(self, off, v):             # (the cell page: the table's entries, the records, the generator)
        super().reg32(off, v)
        for i in range(4):
            self.W(off + i, v >> (8 * i))

    def table(self, entries, at=0):
        self.lines.append("I")
        self.W(0x20, at & 255)
        self.W(0x21, at >> 8)
        super().table(entries, at)

    def load(self, prog):
        start = self.at
        at = super().load(prog)
        self.W(0x10C, start & 255)
        self.W(0x10D, start >> 8)
        for i, c in enumerate(prog):
            if isinstance(c[0], str):
                e = start + prog.labels[c[2]]
                c = wide(0x2F if c[0] == "PLOOP" else 0x30, c[1], e >> 8, e >> 4 & 15, e & 15)
            for b in stream(c):
                self.W(0x128, b)
        return at

    def sync(self):
        """what the host wrote into the two memories, onto the bus"""
        d = np.nonzero(self.smem[:self.size] != self.seen_s)[0]
        bank = -1
        for a in d:
            if a >> 11 != bank:
                bank = int(a >> 11)
                self.W(0x00E, bank)
            self.W(0x800 + (int(a) & 2047), int(self.smem[a]))
        self.seen_s[:] = self.smem[:self.size]
        d = np.nonzero(self.vin != self.seen_v)[0]
        last = -2
        for a in d:
            if a != last + 1:
                self.W(0x004, int(a) & 255)
                self.W(0x005, int(a) >> 8)
            self.W(0x000, int(self.vin[a]))
            last = a
        self.seen_v[:] = self.vin

    def vfmt(self, fmt):
        super().vfmt(fmt)
        self.lines.append("I")
        self.W(0x008, fmt)

    def vinidx(self, a):
        super().vinidx(a)
        self.lines.append("I")
        self.W(0x006, a & 255)
        self.W(0x007, a >> 8)

    def cmd(self, *cmds):
        self.sync()
        n = 0
        for c in cmds:
            if n >= 8:                   # (the queue holds 16)
                self.lines.append("I")
                n = 0
            super().cmd(c)
            for b in stream(c):
                self.W(0x120, b)
            n += 1
        self.seen_s[:] = self.smem[:self.size]       # (what the unit wrote itself)

    def time(self, name, *cmds, n=1):
        self.sync()
        self.lines += ["I", "T"]
        t = self.clock()
        self.cmd(*cmds)
        self.lines += ["I", "T"]
        self.timed.append((name, self.clock() - t, sum(len(stream(c)) for c in cmds), n))

    def check(self, at, n):
        """the bench reads n bytes of the state memory from `at` and compares"""
        self.lines.append("I")
        bank = -1
        for a in range(at, at + n):
            if a >> 11 != bank:
                bank = a >> 11
                self.W(0x00E, bank)
            self.lines.append("R %03X %02X" % (0x800 + (a & 2047), int(self.smem[a])))

    def run(self, name):
        """the script through the bench: (every read as the model has it, the timed stretches)"""
        assert not self.k.k_status() & 0x28, "a bad command or an aborted program"
        work = os.path.join(OUT, "sim-" + name)
        os.makedirs(work, exist_ok=True)
        script = os.path.join(work, "script.txt")
        with open(script, "w") as f:
            f.write("\n".join(self.lines) + "\n")
        for args in (["-a", os.path.join(VHDL, "mcp_ram.vhdl"), os.path.join(VHDL, "mcp_sram.vhdl"),
                      os.path.join(VHDL, "mcp_cell.vhdl"), os.path.join(VHDL, "mcp_fpu.vhdl"), os.path.join(VHDL, "mcp.vhdl"), os.path.join(SIM, "tb_mcp.vhdl")],
                     ["-e", "tb_mcp", "-gSCRIPT=" + script, "-gFASTBUS=1"]):
            subprocess.run(["nvc", "--std=2008"] + args, cwd=work, check=True, capture_output=True)
        r = subprocess.run(["nvc", "--std=2008", "-r", "tb_mcp", "--exit-severity=failure", "--ieee-warnings=off"],
                           cwd=work, capture_output=True, text=True)
        log = r.stdout + r.stderr
        open(os.path.join(work, "log.txt"), "w").write(log)
        ts = [int(x) for x in re.findall(r"T (\d+)", log)]
        reads = re.search(r"(\d+) reads compared", log)
        ok = "PASS: MCP identical" in log
        print("%s: %s reads of the state against the model: %s" %
              (name, reads.group(1) if reads else "?", "all the same" if ok else "DIFFERENT (%s)" % os.path.join(work, "log.txt")))
        print("  %-38s %10s %10s %8s" % ("", "the model", "the VHDL", "an item"))
        for i, (nm, clk, nbytes, n) in enumerate(self.timed):
            hw = ts[2 * i + 1] - ts[2 * i] - 2 * nbytes      # (less the command's own bytes, two clocks each)
            print("  %-38s %10d %10d %8.1f" % (nm, clk, hw, hw / n))
        return ok


def passes():
    """each particle pass on 128 items, as particles.py --bench sets them up"""
    n = 128
    u = BusUnit(15 + 2)
    st = u.words(0, 8 * 1024)
    for i in range(2 * n):
        st[8 * i:8 * i + 6] = (10.0 + 12 * (i // 2 % 16) + (4.5 if i % 2 else 0), 10.0 + 9 * (i // 32), 0, 0, 1.0, 2.0)
        st[8 * i + 2], st[8 * i + 3] = st[8 * i], st[8 * i + 1] - 0.5
        u.smem[32 * i + 24:32 * i + 28] = np.frombuffer(struct.pack("<HH", f32(1.0) >> 16, f32(3.0) >> 16), np.uint8)
    st[8 * P.E_GROUND:8 * P.E_GROUND + P.TN] = [100.0 + i for i in range(P.TN)]
    for i in range(n):
        u.vin[16 * i:16 * i + 16] = np.frombuffer(struct.pack("<HHffI", 16 * i, 16 * i + 8, 5.0, 0.5, 0), np.uint8)
    u.cmd(setctrl(1))
    for name, f, fmt, setup in (
            ("predict", P.p_predict, None, [mem("FMOVE", 15, P.DAMP), pset(1, 0)]),
            ("a pair that touches", P.p_contact, 3, []),
            ("a link", P.p_link, 3, []),
            ("a shape: centre", P.p_centre, None, [pset(1, 0)]),
            ("a shape: turn", P.p_turn, None, [pset(1, 0)]),
            ("a shape: pull", P.p_pull, None, [mem("FMOVE", 14, 0.25), pset(1, 0)]),
            ("bounds", P.p_bounds, None, [mem("FMOVE", 14, 0.4), mem("FMOVE", 15, 0.5), pset(1, 0), pset(3, 8 * P.E_GROUND)]),
            ("the pixel", P.p_finish, None, [pset(1, 0)])):
        at = u.load(f())
        if fmt is not None:
            u.vfmt(fmt)
            u.vinidx(0)
        u.cmd(*setup)
        u.time(name, prun(at, n), n=n)
    u.check(0, 32 * 2 * n)
    return u.run("passes")


def frame():
    """particles.py's scene, two frames, the iterations as one PRUN with loops"""
    sc = P.Scene()
    n = len(sc.p)
    u = BusUnit(17)
    st = u.words(0, 8 * 1024)
    for i, (x, y, w, r, g) in enumerate(sc.p):
        rx, ry = sc.rest.get(i, (0.0, 0.0))
        st[8 * i:8 * i + 6] = (x, y, x, y, rx, ry)
        u.smem[32 * i + 24:32 * i + 28] = np.frombuffer(struct.pack("<HH", f32(w) >> 16, f32(r) >> 16), np.uint8)
    st[8 * P.E_GROUND:8 * P.E_GROUND + P.TN] = [P.ground(i * P.TW) for i in range(P.TN)]
    st[8 * P.E_BODY:8 * P.E_BODY + len(sc.bodies)] = [k for _, _, k in sc.bodies]
    for i, (pa, pb, d, k) in enumerate(sc.links):
        u.vin[16 * i:16 * i + 16] = np.frombuffer(struct.pack("<HHffI", 8 * pa, 8 * pb, d, k, 0), np.uint8)
    cand_at = 16 * len(sc.links)
    linked = {(min(pa, pb), max(pa, pb)) for pa, pb, _, _ in sc.links}
    for first, cnt, _ in sc.bodies:
        linked |= {(i, j) for i in range(first, first + cnt) for j in range(i + 1, first + cnt)}
    a_pred, a_fin = u.load(P.p_predict()), u.load(P.p_finish())
    a_iter = u.load(P.p_iter(cand_at, sc.bodies[0][0], sc.bodies[0][1], n))
    u.cmd(setctrl(1), pcnt(1, len(sc.links)), pcnt(3, len(sc.bodies)))
    for fr in range(2):
        u.time("predict", mem("FMOVE", 15, P.DAMP), pset(1, 0), prun(a_pred, n), n=n)
        pos = [(float(st[8 * i]), float(st[8 * i + 1])) for i in range(n)]
        cand = P.candidates(sc, pos, linked) or [(96, 115)]
        for i, (pa, pb) in enumerate(cand):
            u.vin[cand_at + 8 * i:cand_at + 8 * i + 4] = np.frombuffer(struct.pack("<HH", 8 * pa, 8 * pb), np.uint8)
        u.time("4 iterations (%d pairs)" % len(cand), pcnt(0, len(cand)), prun(a_iter, 4), n=1)
        u.time("pixels", pset(1, 0), prun(a_fin, n), n=n)
    u.check(0, 32 * n)
    return u.run("frame")


def smoke_steps():
    """smoke.py on 16 x 16 cells, two steps, every pass one PRUN with loops; and a row of
    the advection that makes a pointer from a number (PIDX)"""
    n, row = 16, 64
    words = n * n * 4
    u = BusUnit(17)
    pr = S.progs(n)
    at = {k: u.load(pr[k]) for k in ("g_adv", "g_div", "g_jac", "g_grad", "pic", "advect")}
    st = u.words(0, 2 * words)
    buf = [st[:words].reshape(n, n, 4), st[words:].reshape(n, n, 4)]
    base = [0, words]
    cell = lambda b, i, j: base[b] + (j * n + i) * 4
    inner = n - 2
    rnd = np.random.default_rng(3)
    buf[0][1:-1, 1:-1, :2] = rnd.uniform(-0.9, 0.9, (inner, inner, 2))
    buf[0][1:-1, 1:-1, 2] = rnd.uniform(0, 0.9, (inner, inner))
    u.cmd(setctrl(1))
    for fr in range(2):
        c, s = fr & 1, 1 - (fr & 1)
        for b in (buf[s][0], buf[s][-1], buf[s][:, 0], buf[s][:, -1]):
            b[:] = 0
        u.time("advect", pcnt(0, inner), pcnt(1, inner), pset(1, cell(c, 1, 1)), pset(4, cell(s, 1, 1)),
               prun(at["g_adv"], 1), n=inner * inner)
        for b in (buf[c][0], buf[c][-1], buf[c][:, 0], buf[c][:, -1]):
            b[:, S.PW] = 0
            b[:, S.V] = 0
        rows = lambda src, dst: (pset(1, cell(src, 0, 0)), pset(2, cell(src, 0, 1)), pset(3, cell(src, 0, 2)), pset(4, cell(dst, 1, 1)))
        u.time("divergence", pcnt(0, inner // 2), mem("FMOVE", 15, 0.0), *rows(s, c), prun(at["g_div"], 1), n=inner * inner)
        u.time("4 Jacobi sweeps", pcnt(2, 2), *rows(c, c), prun(at["g_jac"], 1), n=inner * inner * 4)
        u.time("the pressure's slope", mem("FMOVE", 15, 0.5), *rows(c, s), prun(at["g_grad"], 1), n=inner * inner)
        u.time("the picture", pset(1, base[s]), pset(2, base[s] + 8), prun(at["pic"], n * n // 4), n=n * n)
    # one row of the general advection, from the state as it is now into the other buffer
    c, s = 0, 1
    u.lines.append("I")
    u.W(0x10C, (at["advect"] + pr["advect"].base_at) & 255)
    u.W(0x10D, (at["advect"] + pr["advect"].base_at) >> 8)
    for b in stream(mem("FADD", 7, float(base[c]))):
        u.W(0x128, b)
    u.k.k_prog(at["advect"] + pr["advect"].base_at, *mem("FADD", 7, float(base[c])))
    u.time("advect, any speed (a row)", mem("FMOVE", 12, 1.0), mem("FMOVE", 13, 5.0), pset(1, cell(c, 1, 5)),
           pset(4, cell(s, 1, 5)), prun(at["advect"], inner), n=inner)
    u.check(0, 2 * words * 4)
    return u.run("smoke")


def cells():
    """cellworld.py's materials and its particles on 160 x 100 cells: a fire in the oil beside
    wood, sand, water; particles of the three kinds dropped a little above the floor and the
    pool, so that they land. Twelve frames: two steps of the cells, two of every particle."""
    import cellworld as CW
    import cellunit as C
    u = BusUnit(17)
    CW.setup(u)
    rng = np.random.default_rng(5)
    g = CW.grid(u)
    for sl in (np.s_[0], np.s_[-1], np.s_[:, 0], np.s_[:, -1]):
        CW.fill(g, sl, C.STONE, rng=rng)
    CW.fill(g, np.s_[92:99, 60:159], C.OIL, rng=rng)
    CW.fill(g, np.s_[70:99, 110:113], C.WOOD, CW.FUEL)
    CW.fill(g, np.s_[91:93, 100:110], C.FIRE, CW.LIFE)
    CW.fill(g, np.s_[60:70, 20:50], C.SAND, rng=rng)
    CW.fill(g, np.s_[40:60, 30:44], C.WATER, 0)
    CW.fill(g, np.s_[80, 10:56], C.STONE, rng=rng)
    kinds = (C.SAND | 9 << 3, C.FIRE | CW.LIFE << 3, C.WATER)
    n = 24
    rec = u.words(4 * CW.PARTS, 8 * n).reshape(n, 8)
    for i in range(n):
        x0, y0 = float(rng.uniform(4, 150)), float(rng.uniform(84, 96))
        rec[i] = (x0, y0, rng.uniform(-0.6, 0.6), rng.uniform(-0.3, 0.6), x0, y0 - 20, 0.0, kinds[i % 3])
    prog = u.load(CW.p_particles())
    u.cmd(pcnt(0, n))
    for f in range(12):
        u.time("cells, two steps", CW.cstep(3, 2, 0), n=2)
        u.time("particles, two steps of each", prun(prog, 2), n=2 * n)
    landed = int((rec[:, CW.Y] < 80).sum())
    assert landed >= 6, "only %d particles landed" % landed
    u.check(4 * CW.GRID, CW.W * CW.H)
    u.check(4 * CW.PARTS, 32 * n)
    for a in (0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2D):               # the generator, CCHANGED
        u.lines.append("R %03X %02X" % (a, u.cell(a)))
    u.lines.append("R 106 %02X" % u.k.k_mcond())
    return u.run("cells")


def reset():
    """MRESET while a CSTEP runs (the random scripts wait before every MRESET, so they never do this).
    256 steps of 160 x 100 cells are begun and MRESET is written at once: the unit must be idle, the
    cell unit's registers as MRESET leaves them, the table and the records kept, and a CSTEP of
    another region after it right. (The region that was being stepped is left partly stepped: not read.)"""
    import cellworld as CW
    import cellunit as C
    u = BusUnit(17)
    CW.setup(u)
    rng = np.random.default_rng(9)
    CW.fill(CW.grid(u), np.s_[:, :], C.SAND, rng=rng)
    u.sync()
    u.lines.append("I")
    for b in stream(CW.cstep(3, 256, 0)):                          # (to the bench only: the model can't stop half way)
        u.W(0x120, b)
    for a in (0x00E, 0x00E, 0x00E):                                # (a few clocks into it)
        u.W(a, 0)
    u.W(0x107, 0)
    u.k.k_reset(17)
    u.lines.append("I")
    for a in list(range(0x28, 0x2E)) + list(range(0x30, 0x3A)) + list(range(0x40, 0x60)) + [0x10, 0x11, 0x18, 0x19]:
        u.lines.append("R %03X %02X" % (a, u.cell(a)))
    u.lines += ["R 100 %02X" % u.k.k_status(), "R 106 %02X" % u.k.k_mcond()]
    at, words, pairs, stride = 20000, 6, 5, 8
    cells = u.smem[4 * at:4 * at + 2 * pairs * 4 * stride].reshape(2 * pairs, 4 * stride)
    cells[:, :4 * words] = rng.choice([C.EMPTY, C.SAND, C.WATER, C.OIL, C.WOOD, C.FIRE, C.SMOKE], cells[:, :4 * words].shape) \
        | rng.integers(0, 32, cells[:, :4 * words].shape) << 3
    u.cmd(pset(2, at), cset(CWORDS, words), cset(CPAIRS, pairs), cset(CSTRIDE, stride), csel(COIN, COIN, RARE), crate(0, 0, 3))
    u.time("after MRESET: 9 steps", cstep(2, 9, 1), n=9)
    u.check(4 * at, cells.size)
    for a in range(0x28, 0x2E):
        u.lines.append("R %03X %02X" % (a, u.cell(a)))
    return u.run("reset")


if __name__ == "__main__":
    kinds = dict(passes=passes, frame=frame, smoke=smoke_steps, cells=cells, reset=reset)
    ok = all([kinds[k]() for k in (sys.argv[1:] or kinds)])
    sys.exit(0 if ok else 1)

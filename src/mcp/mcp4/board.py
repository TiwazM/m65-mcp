"""MCP-4 stage 1 on a MEGA65: a workload's bus accesses played by the board
test (demo/mcptest.prg), its reads of the state compared with the model's,
and each timed stretch's microseconds (CIA 2) beside the model's clocks.

    python3 board.py BITSTREAM [frames]      the particle scene, its iterations one PRUN
    python3 board.py xemu [frames]           the same in a headless Xemu (demo/xemu.py)

The bitstream is loaded over JTAG first (the test ends in a loop with
interrupts off, so each run wants the core afresh): it replaces what runs
on the board. M65RS=path if m65rs is not MEGA65 Studio's.
"""
import os, subprocess, sys, time
from stage0 import *
import particles as P
from simcheck import BusUnit

M65 = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
DEMO = os.path.join(HERE, "..", "demo")
LINK = []                                # m65rs's connection options (Xemu: its socket)


def m65(*a, check=True):
    r = subprocess.run([M65] + LINK + list(a), capture_output=True, text=True)
    if check and r.returncode:
        sys.exit("m65rs %s: %s" % (" ".join(a), r.stdout + r.stderr))
    return r.stdout + r.stderr


def peek(a):
    return int(m65("peek", a).split("= $")[1].split()[0], 16)


def scene(frames):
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
    # the player's own time, to take off: a stretch with nothing in it, and one with 12 writes
    # that do nothing (MSTREAMRST)
    u.lines += ["I", "T", "I", "T", "I", "T"] + ["W 124 00"] * 12 + ["I", "T"]
    for fr in range(frames):
        timed = fr >= frames - 3             # (the last three frames are timed)
        def untimed(name, *c, n=1):          # (the unit idle first: the queue holds 16 commands, and the
            u.sync()                         #  list must not change under a program that reads it)
            u.lines.append("I")
            u.cmd(*c)
        run = u.time if timed else untimed
        run("predict", mem("FMOVE", 15, P.DAMP), pset(1, 0), prun(a_pred, n), n=n)
        pos = [(float(st[8 * i]), float(st[8 * i + 1])) for i in range(n)]
        u.lines.append("I")
        cand = P.candidates(sc, pos, linked) or [(96, 115)]
        for i, (pa, pb) in enumerate(cand):
            u.vin[cand_at + 8 * i:cand_at + 8 * i + 4] = np.frombuffer(struct.pack("<HH", 8 * pa, 8 * pb), np.uint8)
        run("frame %d: 4 iterations (%d pairs)" % (fr, len(cand)), pcnt(0, len(cand)), prun(a_iter, 4), n=1)
        run("pixels", pset(1, 0), prun(a_fin, n), n=n)
    u.check(0, 32 * n)
    u.lines += ["R 100 %02X" % u.k.k_status()]   # MSTATUS as the model has it: idle, nothing dropped or aborted
    return u


def main():
    bit, frames = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 40
    u = scene(frames)
    out = os.path.join(OUT, "board")
    os.makedirs(out, exist_ok=True)
    rec, exp, nt = bytearray(), bytearray(), 0
    for line in u.lines:
        f = line.split()
        if f[0] in ("W", "R"):
            a, v = int(f[1], 16), int(f[2], 16)
            rec += bytes((1 if f[0] == "W" else 2, a & 255, a >> 8, v if f[0] == "W" else 0))
            if f[0] == "R":
                exp.append(v)
        else:
            rec += bytes((3 if f[0] == "I" else 4, 0, 0, 0))
            nt += f[0] == "T"
    nrec = len(rec) // 4
    assert nrec <= 65535, "%d records: at most 65535 (fewer frames)" % nrec
    assert len(exp) <= 0xA000
    open(os.path.join(out, "records.bin"), "wb").write(rec)
    prg = os.path.join(out, "mcptest.prg")
    subprocess.run(["acme", "-f", "cbm", "-DNREC=%d" % nrec, "-o", prg, os.path.join(DEMO, "mcptest.asm")], check=True)
    print("%d frames: %d records, %d reads, %d stamps" % (frames, nrec, len(exp), nt))
    on_xemu = bit == "xemu"
    if on_xemu:
        sys.path.insert(0, DEMO)
        import xemu
        LINK[:] = xemu.start()
    for attempt in range(0 if on_xemu else 3):
        print(m65("jtag", "bit", bit).strip().splitlines()[-1])
        time.sleep(10)
        if peek("ffdf101") == 0x4D:
            break
    else:
        if not on_xemu:
            sys.exit("no MCP after three loads")
    core = [l for l in m65("info").splitlines() if l.startswith("core:")][0]
    assert peek("ffdf102") == 4, "not an MCP-4 core"
    d7fe = peek("ffd37fe")
    m65("poke", "ffd37fe", "%02x" % (d7fe & 0xEF))          # attic RAM = HyperRAM
    if on_xemu:                              # (the monitor's own load is 16 bytes a frame there)
        m65("raw", "~load 8100000 " + os.path.abspath(os.path.join(out, "records.bin")))
    else:
        m65("load", os.path.join(out, "records.bin") + "@8100000")
    m65("poke", "340", "00")
    m65("prg", "-r", prg)
    for _ in range(120):
        time.sleep(1)
        if peek("340") == 0xA5:
            break
    else:
        sys.exit("the test did not finish ($0340 = $%02X)" % peek("340"))
    m65("save", "40000", "%x" % (0x40000 + len(exp)), os.path.join(out, "hw_reads.bin"))
    m65("save", "4a000", "%x" % (0x4A000 + 4 * nt), os.path.join(out, "hw_stamps.bin"))
    hw = open(os.path.join(out, "hw_reads.bin"), "rb").read()
    bad = [i for i in range(len(exp)) if i >= len(hw) or hw[i] != exp[i]]
    print("%s; %d of %d reads of the state identical to the model's%s" %
          (core, len(exp) - len(bad), len(exp), "" if not bad else ": FAIL, the first at read %d" % bad[0]))
    ts = np.frombuffer(open(os.path.join(out, "hw_stamps.bin"), "rb").read(), "<u4").astype(np.int64)
    # CIA 2 counts the video standard's clock, less the line's ticks a frame it loses (ISSUES.md):
    # 17,062.5 ticks a frame of 59.94 Hz in NTSC, 19,624.5 a frame of 50.12 Hz in PAL
    ntsc = peek("ffd306f") & 0x80
    tick = (1e6 / 59.94 / 17062.5) if ntsc else (1e6 / 50.125 / 19624.5)
    span = lambda i: (int(ts[2 * i] - ts[2 * i + 1]) & 0xFFFFFFFF) * tick     # (the count runs down)
    base, per = span(0), (span(1) - span(0)) / 12
    print("%s: a tick of CIA 2 is %.4f us; the player's own time %.1f us a stretch and %.2f us a byte written" %
          ("NTSC" if ntsc else "PAL", tick, base, per))
    print("  %-34s %10s %10s %10s %8s" % ("", "the model", "the board", "the board", ""))
    print("  %-34s %10s %10s %10s %8s" % ("", "clocks", "us", "clocks", ""))
    for i, (name, clk, nbytes, n) in enumerate(u.timed):
        us = span(i + 2) - base - per * nbytes
        print("  %-34s %10d %10.1f %10.0f %+7.2f%%" % (name, clk, us, us * 40.5, 100 * (us * 40.5 / clk - 1)))
    if on_xemu:
        xemu.stop_mine()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

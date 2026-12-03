"""board_cells: the cell unit's workload on a MEGA65 (the trial core with it, loaded over JTAG),
or in a Xemu with the unit.

simcheck.py's cells scene (fire in oil beside wood, sand, water, 24 particles that land; twelve
frames of two cell steps and two particle steps), played by the board test (demo/mcptest.prg):
the state's bytes against the model's, and the last frames' clocks. The table (131,072 bytes) does
not fit the player's records: it is put into chip RAM at $50000 and copied to CTDATA by a DMA job
with its destination held, as a program would load it.

    python3 board_cells.py BITSTREAM      ("-": the core that is running, loaded afresh)
    python3 board_cells.py xemu           (no board: a headless Xemu, ../demo/xemu.py)
"""
import os, subprocess, sys, time

from stage0 import *
import stage0 as S
from simcheck import BusUnit
import cellworld as CW
import cellunit as C

M65 = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
DEMO = os.path.join(HERE, "..", "demo")
sys.path.insert(0, DEMO)
import xemu                                         # noqa: E402
LINK = []                                           # m65rs's connection options (Xemu: its socket)
OUTB = os.path.join(OUT, "board-cells")
FRAMES, TIMED = 12, 3


def m65(*a):
    r = subprocess.run([M65] + LINK + list(a), capture_output=True, text=True)
    if r.returncode:
        sys.exit("m65rs %s: %s" % (" ".join(a), r.stdout + r.stderr))
    return r.stdout + r.stderr


def peek(a):
    return int(m65("peek", a).split("= $")[1].split()[0], 16)


class BoardUnit(BusUnit):
    def table(self, entries, at=0):                 # (into the model only: the DMA brings it)
        self.entries = [int(e) for e in entries]
        S.Unit.table(self, entries, at)

    def reg32(self, off, v):
        if off == 0x24:
            S.Unit.reg32(self, off, v)
        else:
            super().reg32(off, v)


def scene():
    u = BoardUnit(17)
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
    u.sync()
    u.lines += ["I", "T", "I", "T", "I", "T"] + ["W 124 00"] * 12 + ["I", "T"]    # the player's own time
    for f in range(FRAMES):
        if f >= FRAMES - TIMED:
            u.time("frame %d: the cells, two steps" % f, CW.cstep(3, 2, 0), n=2)
            u.time("frame %d: 24 particles, two steps" % f, prun(prog, 2), n=2 * n)
        else:
            u.lines.append("I")
            u.cmd(CW.cstep(3, 2, 0))
            u.lines.append("I")
            u.cmd(prun(prog, 2))
    u.check(4 * CW.GRID, CW.W * CW.H)
    u.check(4 * CW.PARTS, 32 * n)
    for a in (0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2D):
        u.lines.append("R %03X %02X" % (a, u.cell(a)))
    u.lines += ["R 106 %02X" % u.k.k_mcond(), "R 100 %02X" % u.k.k_status()]
    return u


LOADER = """
* = $2001
        !word +, 2026
        !byte $9e
        !text "8208"
        !byte 0
+       !word 0
* = $2010
        lda #0
        sta $d702
        sta $d704
        lda #>list
        sta $d701
        lda #<list
        sta $d705
        lda #$a5
        sta $0341
        rts
!macro job .src, .cmd {
        !byte $0b, $80, .src >> 20, $81, $ff, $82, $00, $83, $01, $84, $00, $85, $01, $00
        !byte .cmd
        !word $8000
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word $f024                 ; CTDATA, $FFDF024: held
        !byte $0d
        !byte 8
        !word 0
}
list:   +job $50000, $04
        +job $58000, $04
        +job $60000, $04
        +job $68000, $00
"""


def main():
    bit = sys.argv[1]
    os.makedirs(OUTB, exist_ok=True)
    u = scene()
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
    assert nrec <= 65535 and len(exp) <= 0xA000, (nrec, len(exp))
    open(os.path.join(OUTB, "records.bin"), "wb").write(rec)
    prg = os.path.join(OUTB, "mcptest.prg")
    subprocess.run(["acme", "-f", "cbm", "-DNREC=%d" % nrec, "-o", prg, os.path.join(DEMO, "mcptest.asm")], check=True)
    open(os.path.join(OUTB, "loader.asm"), "w").write(LOADER)
    subprocess.run(["acme", "-f", "cbm", "-o", os.path.join(OUTB, "loader.prg"), os.path.join(OUTB, "loader.asm")], check=True)
    tab = b"".join(e.to_bytes(4, "little") for e in u.entries)
    open(os.path.join(OUTB, "table.bin"), "wb").write(tab)
    print("%d frames: %d records, %d reads, %d stamps; the table %d bytes" % (FRAMES, nrec, len(exp), nt, len(tab)))

    if bit == "xemu":                               # (the table is at $50000-$6FFFF: chip RAM of 512 KB, as the core's)
        os.environ["XEMU_ARGS"] = (os.environ.get("XEMU_ARGS", "") + " -ram512").strip()
        LINK[:] = xemu.start()
    for attempt in range(3):
        if bit == "xemu":
            core = "Xemu, MVER $%02X" % peek("ffdf102")
            break
        if bit != "-":                              # ("-": the core that is running, freshly loaded)
            print(m65("jtag", "bit", bit).strip().splitlines()[-1])
            time.sleep(12)
        core = [l for l in m65("info").splitlines() if l.startswith("core:")][0]
        if "20261203" in core and peek("ffdf101") == 0x4D:
            break
        print("the load did not take (%s): again" % core)
    else:
        sys.exit("the trial core did not load in three tries")
    for _ in range(6):                              # (the card's disk may boot its menu: "/" leaves it for BASIC)
        lines = [l.strip() for l in m65("screenshot", "--plain").splitlines() if l.strip()]
        if lines and lines[-1] == "READY.":
            break
        if any("EXIT TO BASIC" in l for l in lines):
            m65("type", "/")
        time.sleep(3)
    assert lines and lines[-1] == "READY.", lines[-3:]
    print(core)
    # the table: into chip RAM, then the DMA to CTDATA
    m65("load", os.path.join(OUTB, "table.bin") + "@50000")
    m65("poke", "341", "00")
    m65("prg", "-r", os.path.join(OUTB, "loader.prg"))
    for _ in range(20):
        time.sleep(0.5)
        if peek("341") == 0xA5:
            break
    else:
        sys.exit("the table's loader did not run")
    for at in (0, 12345, 32767, 20000):             # a few entries read back
        m65("poke", "ffdf020", "%02x" % (at & 255), "%02x" % (at >> 8))
        got = sum(peek("%x" % (0xFFDF024 + i)) << (8 * i) for i in range(3))
        assert got == u.entries[at] & 0x3FFFF, "entry %d: $%05X, wanted $%05X" % (at, got, u.entries[at])
    m65("poke", "ffdf020", "00", "00")
    print("the table is in: four entries read back as written")
    time.sleep(1)
    lines = [l.strip() for l in m65("screenshot", "--plain").splitlines() if l.strip()]
    assert lines and lines[-1] == "READY.", lines[-3:]
    d7fe = peek("ffd37fe")
    m65("poke", "ffd37fe", "%02x" % (d7fe & 0xEF))
    m65("load", os.path.join(OUTB, "records.bin") + "@8100000")
    m65("poke", "340", "00")
    m65("prg", "-r", prg)
    for _ in range(120):
        time.sleep(1)
        if peek("340") == 0xA5:
            break
    else:
        sys.exit("the test did not finish ($0340 = $%02X)" % peek("340"))
    m65("save", "40000", "%x" % (0x40000 + len(exp)), os.path.join(OUTB, "hw_reads.bin"))
    m65("save", "4a000", "%x" % (0x4A000 + 4 * nt), os.path.join(OUTB, "hw_stamps.bin"))
    hw = open(os.path.join(OUTB, "hw_reads.bin"), "rb").read()
    bad = [i for i in range(len(exp)) if i >= len(hw) or hw[i] != exp[i]]
    print("%d of %d reads of the state identical to the model's%s" %
          (len(exp) - len(bad), len(exp), "" if not bad else ": FAIL, the first at read %d" % bad[0]))
    ts = np.frombuffer(open(os.path.join(OUTB, "hw_stamps.bin"), "rb").read(), "<u4").astype(np.int64)
    ntsc = peek("ffd306f") & 0x80
    tick = (1e6 / 59.94 / 17062.5) if ntsc else (1e6 / 50.125 / 19624.5)
    span = lambda i: (int(ts[2 * i] - ts[2 * i + 1]) & 0xFFFFFFFF) * tick
    base, per = span(0), (span(1) - span(0)) / 12
    print("%s; the player's own time %.1f us a stretch and %.2f us a byte written" % ("NTSC" if ntsc else "PAL", base, per))
    print("  %-36s %10s %10s %8s" % ("", "the model", "Xemu" if bit == "xemu" else "the board", ""))
    for i, (name, clk, nbytes, n) in enumerate(u.timed):
        us = span(i + 2) - base - per * nbytes
        print("  %-36s %10d %10.0f %+7.2f%%" % (name, clk, us * 40.5, 100 * (us * 40.5 / clk - 1)))
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        xemu.stop_mine()

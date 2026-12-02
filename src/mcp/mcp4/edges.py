"""MCP-4 stage 0: the new commands at their edges, on the model (MCP4.md,
"Pointers"): the wrap at the memory's end, PSET's three kinds, the
pointers' registers on the bus, a pointer number that does not exist.

    python3 edges.py
"""
from stage0 import *

u = Unit(15)                                    # 32 KB: 8,192 words
w = u.words(0, 8192)
w[0], w[8191] = 7.0, 3.0
at = u.load(Prog()(ein(0, 1, 0), ein(1, 1, 1), eout(0, 1, 2),
                   pset(2, -1), pset((3, 4), 5, src=2), pset(3, 2, rel=True), pend()))
u.cmd(pset(1, 8191), prun(at, 1))
f = u.f.view("<f4")
assert f[0] == 3.0 and f[1] == 7.0, "a load past the end reads the start"
assert w[1] == 3.0, "and a store past the end writes it"
assert list(u.p[1:]) == [8191, 8191, 6, 4], "set to -1; a copy with an offset, wrapped; moved on"
u.k.k_vreg(0x14, 0x34)                          # P2's low bytes at $014, $015
u.k.k_vreg(0x15, 0xF2)
assert u.p[2] == 0x1234, "a pointer written on the bus keeps the bits the memory has"
u.ok()
u.cmd(wide(0x26, 0, 0, 0, 5))                   # VOUT through pointer 5
assert u.k.k_status() & 0x08, "a pointer number that does not exist: a reserved command"

# a pointer from a number: as VOUT's s16, on a base or alone
u = Unit(17)
u.cmd(pset(2, 100), mem("FMOVE", 0, -3.0), mem("FMOVE", 1, 1e9), pidx(1, 2, 0), pidx(3, 0, 1), pidx(4, 2, 1))
assert list(u.p[1:]) == [97, 100, 32767, (100 + 32767) & 32767], list(u.p[1:])
assert u.k.k_mflags() & 1, "beyond 16 bits: the bound, and invalid"

# the list set and moved by a queued command; loops and a jump in a program
u = Unit(17)
for i in range(8):
    u.vin[8 * i:8 * i + 4] = np.frombuffer(struct.pack("<f", float(i + 1)), np.uint8)
p = Prog()
p(lset(8, 0), mem("FMOVE", 0, 0.0), mem("FMOVE", 2, 0.0))
p.label("outer")
p.label("inner")
p(vinw(1, 0), reg("FADD", 0, 1), lset(8))          # F0 += the record's word; the next record
p.loop(0, "inner")                                  # three records ...
p(mem("FADD", 2, 1.0), lset(-24 & 0xFFFF))          # ... and back to the first of them
p.loop(1, "outer")                                  # twice
p(mem("FCMP", 2, 2.0))
p.jump(EQUAL, "done")
p(mem("FMOVE", 0, -1.0))                            # (jumped over)
p.label("done")
p(pend())
u.cmd(pcnt(0, 3), pcnt(1, 2), prun(u.load(p), 1))
u.ok()
assert u.f.view("<f4")[0] == 2 * (2.0 + 3.0 + 4.0), "two rounds of records 1 to 3 (a word each at 8, 16, 24)"
assert u.k.k_mpcnt() == 1
print("the edges are as MCP4.md says")

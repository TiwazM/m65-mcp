"""cellbugs: bugs planted in the model's cell unit, one at a time, and whether mcpgen's stage 7
scripts tell. A script is made from the right model and from the wrong one with the same seed:
they differ as soon as something the script reads, or a place it takes from the state, differs.

    python3 -I src/mcp/mcp4/cellbugs.py [seeds] [commands]
"""
import os, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
MODEL = os.path.join(ROOT, "src", "mcp", "model")
SF = os.path.join(ROOT, "src", "mcp", "ext", "berkeley-softfloat-3")
SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 8
NCMD = sys.argv[2] if len(sys.argv) > 2 else "20000"

M = [  # (what is wrong, the model's text, the wrong text)
    ("the cut is not an address bit", "case MCPC_CUT: b = cut; break;", "case MCPC_CUT: b = 0; break;"),
    ("the flag is not an address bit", "default: b = flag; break;", "default: b = 0; break;"),
    ("a rare bit looks at one bit more", "b = !(byte & ((1u << n) - 1));", "b = !(byte & ((2u << n) - 1));"),
    ("the coin is bit 6", "case MCPC_COIN: b = (int)(byte >> 7); break;", "case MCPC_COIN: b = (int)(byte >> 6 & 1); break;"),
    ("the generator shifts 16", "x ^= x << 13; x ^= x >> 17; x ^= x << 5;", "x ^= x << 13; x ^= x >> 16; x ^= x << 5;"),
    ("CSEL's bits of bit 12 for all three", "switch (s->cset[MCPC_SEL] >> (2 * j) & 3) {", "switch (s->cset[MCPC_SEL] & 3) {"),
    ("CRATE's n of bit 12 for all three", "const int n = s->cset[MCPC_RATE] >> (4 * j) & 7;", "const int n = s->cset[MCPC_RATE] & 7;"),
    ("the generator's byte 0 for all three", "const uint32_t byte = x >> (8 * j) & 0xFF;", "const uint32_t byte = x & 0xFF;"),
    ("an order's number above 23 taken as it comes", "const uint8_t *from = cperm[pn < 24 ? pn : 0];", "const uint8_t *from = cperm[pn % 24];"),
    ("order 1 is order 0", "{0,1,2,3}, {0,1,3,2},", "{0,1,2,3}, {0,1,2,3},"),
    ("the last order is wrong", "{3,2,0,1}, {3,2,1,0}", "{3,2,0,1}, {3,2,0,1}"),
    ("the event's columns changed over", "const int what = (int)(r >> (ev ? 10 : 8) & 3);", "const int what = (int)(r >> (ev ? 8 : 10) & 3);"),
    ("the event is bit 16", "ev = (int)(e >> 17 & 1)", "ev = (int)(e >> 16 & 1)"),
    ("a newborn's random bits and K: or", "case 2: return rnd & (int)(r & 31);", "case 2: return rnd | (int)(r & 31);"),
    ("a newborn's K not given", "case 1: return (int)(r & 31);", "case 1: return v;"),
    ("the random bits from bit 23", "rnd = (int)(x >> 24 & 31)", "rnd = (int)(x >> 23 & 31)"),
    ("born: compared with its own old material", "if (m != (old[from[j]] & 7)) {", "if (m != (old[j] & 7)) {"),
    ("the five bits not carried", "v = old[from[j]] >> 3;", "v = old[j] >> 3;"),
    ("one more stops at 30", "const int bound = what == 1 ? 0 : 31,", "const int bound = what == 1 ? 0 : 30,"),
    ("a count that runs out does not turn", "else if (next != m) { m = next; v = cborn(s, m, v, rnd); }", ""),
    ("turned: not started as the new material", "else if (next != m) { m = next; v = cborn(s, m, v, rnd); }", "else if (next != m) { m = next; }"),
    ("turned into itself: started anew", "else if (next != m) { m = next; v = cborn(s, m, v, rnd); }", "else { m = next; v = cborn(s, m, v, rnd); }"),
    ("low and high changed over", "next = (int)(r >> (what == 1 ? 12 : 16) & 7);", "next = (int)(r >> (what == 1 ? 16 : 12) & 7);"),
    ("three is a count too", "if (what == 1 || what == 2) {", "if (what) {"),
    ("changed: materials only", "changed |= now[j] != old[j];", "changed |= (now[j] & 7) != (old[j] & 7);"),
    ("changed is never cleared", "        s->cchanged = 0;\n", ""),
    ("MCOND after a CSTEP always greater", "s->mcond = s->cchanged ? 4 : 2;", "s->mcond = 4;"),
    ("cut 1 takes the last line, with the one after the region", "for (int li = cut; li + 1 < lines - cut; li += 2)", "for (int li = cut; li < lines; li += 2)"),
    ("cut 1 takes a line's last cell, with the one after it", "for (int ce = cut; ce + 1 < cells - cut; ce += 2) {", "for (int ce = cut; ce < cells; ce += 2) {"),
    ("cut 1 begins at line 0", "for (int li = cut; li + 1 < lines - cut; li += 2)", "for (int li = 0; li + 1 < lines - cut; li += 2)"),
    ("the next line a word too near", "(base + stride) & mask, (base + stride + 1) & mask", "(base + stride - 4) & mask, (base + stride - 3) & mask"),
    ("the cuts do not take turns", "cell_step(s, s->p[d], (a ^ i) & 1, a >> 1 & 1);", "cell_step(s, s->p[d], a & 1, a >> 1 & 1);"),
    ("0 steps are none", "const int n = (t << 4 | u) ? (t << 4 | u) : 256;\n        s->cchanged", "const int n = (t << 4 | u);\n        s->cchanged"),
    ("steps: the low four bits only", "const int n = (t << 4 | u) ? (t << 4 | u) : 256;\n        s->cchanged", "const int n = u ? u : 16;\n        s->cchanged"),
    ("CSTEP's bits 2-3 not looked at", "if (d < 1 || d > 4 || (a & 12)) return X_BAD;", "if (d < 1 || d > 4) return X_BAD;"),
    ("0 words are none, not 4,096", "static int cnum(int v) { return v ? v : 4096; }", "static int cnum(int v) { return v; }"),
    ("CIN: the five bits a place off", "s->f[d] = csmall(u == 0 ? c & 7 : u == 1 ? c : c >> 3);", "s->f[d] = csmall(u == 0 ? c & 7 : u == 1 ? c : c >> 2);"),
    ("CIN: the material's fourth bit too", "s->f[d] = csmall(u == 0 ? c & 7 : u == 1 ? c : c >> 3);", "s->f[d] = csmall(u == 0 ? c & 15 : u == 1 ? c : c >> 3);"),
    ("CIN, COUT: the place not signed", "const uint32_t at = (s->p[a] * 4 + (uint32_t)n) & smask(s);", "const uint32_t at = (s->p[a] * 4 + (uint32_t)(n & 0xFFFF)) & smask(s);"),
    ("CIN, COUT: the place in words", "const uint32_t at = (s->p[a] * 4 + (uint32_t)n) & smask(s);", "const uint32_t at = (s->p[a] * 4 + 4 * (uint32_t)n) & smask(s);"),
    ("COUT's material: the five bits lost", "s->vout[at] = (uint8_t)(u == 0 ? (c & 0xF8) | v :", "s->vout[at] = (uint8_t)(u == 0 ? v :"),
    ("COUT's five bits: the material lost", ": (c & 7) | v << 3);", ": v << 3);"),
    ("COUT: the five bits held to 15", "static const int top[3] = {7, 255, 31};", "static const int top[3] = {7, 255, 15};"),
    ("COUT: no invalid beyond the top", "if (v > top[u]) { v = top[u]; fl |= MCP_FL_INVALID; }", "if (v > top[u]) { v = top[u]; }"),
    ("COUT: below 0 not held", "if (v < 0) { v = 0; fl |= MCP_FL_INVALID; }", "if (v < 0) { fl |= MCP_FL_INVALID; }"),
    ("CIN, COUT: part 3 is taken", "if (a < 1 || a > 4 || u > 2) return X_BAD;", "if (a < 1 || a > 4 || u > 3) return X_BAD;"),
    ("CSET: CRATE keeps all 12 bits", "{0xFFF, 0xFFF, 0xFFF, 0x3F, 0x777}", "{0xFFF, 0xFFF, 0xFFF, 0x3F, 0xFFF}"),
    ("CSET: register 5 is taken", "if (d >= MCPC_NSET) return X_BAD;", "if (d > MCPC_NSET) return X_BAD;"),
    ("the entry's event not kept", "#define MCPC_ENTRY 0x3FFFFu", "#define MCPC_ENTRY 0x1FFFFu"),
    ("CTPTR does not start CTDATA anew", "& 0x7FFF);\n            s->ctn = 0;", "& 0x7FFF);"),
    ("CTPTR wraps at 16,384", "s->ctptr = (uint16_t)((s->ctptr + 1) & 0x7FFF);", "s->ctptr = (uint16_t)((s->ctptr + 1) & 0x3FFF);"),
    ("a record keeps bit 7", "#define MCPC_ATTR 0x77F7Fu", "#define MCPC_ATTR 0x77FFFu"),
    ("MRESET leaves the generator", "    s->cgen = MCPC_SEED;\n", ""),
    ("MRESET clears the records", "    memcpy(s->cattr, cattr, sizeof cattr);\n", ""),
    ("MRESET leaves CSEL", "    s->cset[MCPC_SEL] = MCPC_RARE << 4;             /* a coin, a coin, a rare bit */\n", ""),
    ("d's material from bit 8", "k |= (uint32_t)(old[j] & 7) << (3 * j); }", "k |= (uint32_t)(old[j] & 7) << (j == 3 ? 8 : 3 * j); }"),
    ("the new d from bit 8", "int m = (int)(e >> (3 * j) & 7), v = old[from[j]] >> 3;", "int m = (int)(e >> (j == 3 ? 8 : 3 * j) & 7), v = old[from[j]] >> 3;"),
    ("CCHANGED does not stay at the top", "if (changed && s->cchanged < 0xFFFF) s->cchanged++;", "if (changed) s->cchanged = (s->cchanged + 1) & 0xFFFF;"),
]


def build(tmp, name, c_text, h_text):
    d = os.path.join(tmp, name)
    os.makedirs(d)
    open(os.path.join(d, "mcp_model.c"), "w").write(c_text)
    open(os.path.join(d, "mcp_model.h"), "w").write(h_text)
    open(os.path.join(d, "mcpgen.c"), "w").write(open(os.path.join(MODEL, "mcpgen.c")).read())
    exe = os.path.join(d, "mcpgen")
    subprocess.run(["cc", "-std=gnu99", "-O2", "-I" + os.path.join(SF, "source", "include"), "-o", exe,
                    os.path.join(d, "mcpgen.c"), os.path.join(d, "mcp_model.c"),
                    os.path.join(SF, "build", "Linux-ARM-VFPv2-GCC", "softfloat.a")], check=True)
    return exe


def scripts(exe):
    return [subprocess.run([exe, str(s), NCMD, "7"], capture_output=True).stdout for s in range(1, SEEDS + 1)]


def main():
    c, h = (open(os.path.join(MODEL, f)).read() for f in ("mcp_model.c", "mcp_model.h"))
    with tempfile.TemporaryDirectory() as tmp:
        right = scripts(build(tmp, "right", c, h))
        left = []
        for i, (what, old, new) in enumerate(M):
            n = c.count(old) + h.count(old)
            assert n == 1, f"{what}: the model's text is there {n} times"
            wrong = scripts(build(tmp, f"m{i}", c.replace(old, new), h.replace(old, new)))
            told = sum(a != b for a, b in zip(right, wrong))
            if not told:
                left.append(what)
            print(f"{'caught by %d of %d' % (told, SEEDS) if told else 'NOT CAUGHT':18s} {what}", flush=True)
        print(f"{len(M)} planted, {len(M) - len(left)} caught" + ("; not caught: " + "; ".join(left) if left else ""))


main()

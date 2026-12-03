"""cellbugs_vhdl: bugs planted in the cell unit's VHDL, one at a time; each must make a stage 7 script fail in nvc,
or else one of simcheck.py's own (src/mcp/mcp4/out/sim-reset, sim-cells: run `python3 simcheck.py reset cells` before).

    python3 -I src/mcp/mcp4/cellbugs_vhdl.py [seeds] [commands] [jobs]
"""
import os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
VHDL = os.path.join(ROOT, "src", "vhdl")
RUN = os.path.join(ROOT, "src", "mcp", "sim", "run.sh")
SEEDS = int(sys.argv[1]) if len(sys.argv) > 1 else 2
NCMD = sys.argv[2] if len(sys.argv) > 2 else "6000"
JOBS = int(sys.argv[3]) if len(sys.argv) > 3 else 8
C, M = "mcp_cell.vhdl", "mcp.vhdl"

B = [  # (what is wrong, the file, its text, the wrong text)
    ("the generator shifts 16", C, "v := v xor shift_right(v, 17);", "v := v xor shift_right(v, 16);"),
    ("a rare bit looks at one bit more", C, "if i < n and byte(i) = '1' then", "if i <= n and byte(i) = '1' then"),
    ("the coin is bit 6", C, 'when "00" => b := byte(7);', 'when "00" => b := byte(6);'),
    ("the cut is the flag", C, 'when "10" => b := cut;', 'when "10" => b := flag;'),
    ("CSEL's bits of bit 12 for all three", C, "sel2 := csel(2 * j + 1 downto 2 * j);", "sel2 := csel(1 downto 0);"),
    ("CRATE's n of bit 12 for all three", C, "n := to_integer(crate(4 * j + 2 downto 4 * j));", "n := to_integer(crate(2 downto 0));"),
    ("an order's number above 23 is order 1", C, "if pn > 23 then\n        pn := 0;", "if pn > 23 then\n        pn := 1;"),
    ("the last order is wrong", C, "(3,2,0,1), (3,2,1,0));", "(3,2,0,1), (3,2,0,1));"),
    ("the event is bit 16", C, "e3.ev <= t_entry(17);", "e3.ev <= t_entry(16);"),
    ("born: compared with its own old material", C, "if t_entry(3 * j + 2 downto 3 * j) /= sb(2 downto 0) then",
     "if t_entry(3 * j + 2 downto 3 * j) /= e2.old(j)(2 downto 0) then"),
    ("the five bits not carried", C, "e3.v(j) <= unsigned(sb(7 downto 3));", "e3.v(j) <= unsigned(e2.old(j)(7 downto 3));"),
    ("the event's columns changed over", C, "if e3.ev = '1' then what := r(11 downto 10); else what := r(9 downto 8); end if;",
     "if e3.ev = '0' then what := r(11 downto 10); else what := r(9 downto 8); end if;"),
    ("a count at 0 does not turn", C, "elsif r(14 downto 12) /= e3.m(j) then", "elsif false then"),
    ("one more stops at 30", C, "if e3.v(j) /= 31 then", "if e3.v(j) /= 30 then"),
    ("turned at 31: started as the old material", C,
     "m2 := r(18 downto 16);\n              v2 := born(recs(to_integer(unsigned(m2))), e3.v(j), e3.rnd);",
     "m2 := r(18 downto 16);\n              v2 := born(r, e3.v(j), e3.rnd);"),
    ("a newborn's random bits and K: or", C, 'when "10" => return unsigned(rnd and r(4 downto 0));', 'when "10" => return unsigned(rnd or r(4 downto 0));'),
    ("the random bits from bit 23", C, "e1.rnd <= std_logic_vector(xn(28 downto 24));", "e1.rnd <= std_logic_vector(xn(27 downto 23));"),
    ("changed: every block", C, "if e3.tag.valid = '1' and differ and chg /= x\"FFFF\" then", "if e3.tag.valid = '1' and chg /= x\"FFFF\" then"),
    ("CCHANGED does not stay at the top", C, "if e3.tag.valid = '1' and differ and chg /= x\"FFFF\" then", "if e3.tag.valid = '1' and differ then"),
    ("cut 0: a word's upper cells changed over", C, "p_da := e4_new(1) & e4_new(0) & ca(15 downto 0);", "p_da := e4_new(0) & e4_new(1) & ca(15 downto 0);"),
    ("cut 1: the last word written a word on", C, "p_adr := e4_tag.adr - 1;", "p_adr := e4_tag.adr;"),
    ("cut 1: a line's first cell from the last word", C, "if e4_tag.first = '1' then\n              b0a := e4_tag.side(7 downto 0);",
     "if false then\n              b0a := e4_tag.side(7 downto 0);"),
    ("cut 1: a line's last cell lost", C, "p_da := e4_tag.side(23 downto 16) & e4_new(1) & e4_new(0) & b0a;", "p_da := e4_tag.side(7 downto 0) & e4_new(1) & e4_new(0) & b0a;"),
    ("cut 1: a block across the line's start", C, "e0.tag.valid <= not w_first;", "e0.tag.valid <= '1';"),
    ("cut 1: the last word's cell 0 for its cell 3", C, "pa3 <= wa_r(31 downto 24);", "pa3 <= wa_r(7 downto 0);"),
    ("cut 1 begins at line 0", C, "la <= ptr0 + s15;\n            ra <= ptr0 + s15;", "la <= ptr0;\n            ra <= ptr0;"),
    ("cut 1 takes the last line", C, "pleft <= num(cpairs) - 1;", "pleft <= num(cpairs);"),
    ("the next pair of lines a line on only", C, "la <= la + s15 + s15;\n                ra <= la + s15 + s15;", "la <= la + s15;\n                ra <= la + s15;"),
    ("0 steps are 1", C, "nleft <= to_unsigned(256, 9);", "nleft <= to_unsigned(1, 9);"),
    ("the cuts do not take turns", C, "            cut <= not cut;\n", ""),
    ("the second line's word written into the first", C, "wb_adr <= f_adr(to_integer(f_head)) + s15;", "wb_adr <= f_adr(to_integer(f_head));"),
    ("0 is 0, not 4,096", C, "      return to_unsigned(4096, 13);", "      return to_unsigned(0, 13);"),
    ("CTPTR does not go on", C, "            ctptr <= ctptr + 1;\n", ""),
    ("CTPTR does not start CTDATA anew", C, "ctptr(7 downto 0) <= r_wdata;\n          ctn <= 0;", "ctptr(7 downto 0) <= r_wdata;"),
    ("CRATE keeps all 12 bits", C, 'when 4 => crate <= set_v and x"777";', "when 4 => crate <= set_v;"),
    ("MRESET leaves CSEL", C, '        csel <= "010000";\n        crate <= x"444";\n        gen <= SEED;', '        crate <= x"444";\n        gen <= SEED;'),
    ("MRESET leaves the generator", C, '        crate <= x"444";\n        gen <= SEED;', '        crate <= x"444";'),
    ("the entry's low byte twice", C, "ctbuf(8 * ctn + 7 downto 8 * ctn) <= std_logic_vector(r_wdata);", "ctbuf(7 downto 0) <= std_logic_vector(r_wdata);"),
    ("CSTEP's bits 2-3 not looked at", M, "if d < 1 or d > 4 or cm.regs(3 downto 2) /= \"00\" then     --  unit until it is done", "if d < 1 or d > 4 then"),
    ("CSTEP does not wait for a store", M, "elsif pv /= x\"0000\" or pcd = '1' or pmt = '1' or sd_a.valid = '1' or sd_b.valid = '1'\n                  or pp(d) = '1' then",
     "elsif pv /= x\"0000\" or pcd = '1' or pmt = '1'\n                  or pp(d) = '1' then"),
    ("CSTEP does not wait for its pointer", M, "elsif pv /= x\"0000\" or pcd = '1' or pmt = '1' or sd_a.valid = '1' or sd_b.valid = '1'\n                  or pp(d) = '1' then",
     "elsif pv /= x\"0000\" or pcd = '1' or pmt = '1' or sd_a.valid = '1' or sd_b.valid = '1' then"),
    ("MCOND after a CSTEP changed over", M, "if c_changed = '1' then\n            mcv := x\"04\";", "if c_changed = '0' then\n            mcv := x\"04\";"),
    ("CSET: register 5 is taken", M, "if d > 4 then\n              rv := X_BAD;\n            else\n              cell_set <= '1';", "if d > 5 then\n              rv := X_BAD;\n            else\n              cell_set <= '1';"),
    ("CIN: part 3 is taken", M, "if s < 1 or s > 4 or u4 > 2 then\n              rv := X_BAD;\n            elsif pp(s) = '1' or pv(d) = '1' then",
     "if s < 1 or s > 4 or u4 > 3 then\n              rv := X_BAD;\n            elsif pp(s) = '1' or pv(d) = '1' then"),
    ("CIN does not wait for its pointer", M, "elsif pp(s) = '1' or pv(d) = '1' then", "elsif pv(d) = '1' then"),
    ("CIN: the five bits a place off", M, "fv(ci_e.dst) := i2f('0', x\"00\" & \"000\" & unsigned(ob(7 downto 3)), 0);", "fv(ci_e.dst) := i2f('0', x\"00\" & \"000\" & unsigned(ob(6 downto 2)), 0);"),
    ("CIN: the place not signed", M, "b17 := (ci_b.base & \"00\") + unsigned(resize(signed(cv_r(15 downto 0)), 17));", "b17 := (ci_b.base & \"00\") + resize(unsigned(cv_r(15 downto 0)), 17);"),
    ("CIN: always the word's first byte", M, "ci_c.lane <= b17(1 downto 0);", 'ci_c.lane <= "00";'),
    ("an EIN goes out with a CIN's read", M, "or sd_a.valid = '1' or sd_b.valid = '1' or ci_b.valid = '1' then", "or sd_a.valid = '1' or sd_b.valid = '1' then"),
    ("COUT: the five bits held to 15", M, "when others => top := 31;", "when others => top := 15;"),
    ("COUT: no invalid beyond the top", M, "v8 := std_logic_vector(to_unsigned(top, 8));\n              flv(0) := '1';", "v8 := std_logic_vector(to_unsigned(top, 8));"),
    ("COUT: no invalid below 0", M, "v8 := x\"00\";\n              flv(0) := '1';", "v8 := x\"00\";"),
    ("COUT's material: the five bits lost", M, "v8 := ob(7 downto 3) & co_v(2 downto 0);", 'v8 := "00000" & co_v(2 downto 0);'),
    ("COUT: the byte read a clock early", M, "          when 4 =>\n            co_st <= 5;\n", "          when 4 =>\n            null;\n"),
    ("COUT: the place not signed", M, "b17 := (co_base & \"00\") + unsigned(resize(signed(cv_r(15 downto 0)), 17));", "b17 := (co_base & \"00\") + resize(unsigned(cv_r(15 downto 0)), 17);"),
    ("COUT does not wait for its pointer", M, "elsif pp(s) = '1' then\n              stall := true;\n            else\n              issue(CV_S16, bit_of(t) or bit_of(d)",
     "elsif false then\n              stall := true;\n            else\n              issue(CV_S16, bit_of(t) or bit_of(d)"),
    ("busy does not know a CSTEP", M, "          or cell_run or b2l(co_st /= 0);", "          or b2l(co_st /= 0);"),
    ("MRESET leaves a CSTEP running", M, "        cell_run <= '0';\n        cell_start <= '0';\n        cell_set <= '0';\n        co_st <= 0;", "        cell_start <= '0';\n        cell_set <= '0';\n        co_st <= 0;"),
]
# ("COUT: the byte read a clock early" as written never leaves state 4: it hangs, which the bench tells too)


def one(job):
    i, what, name, old, new, tmp = job
    src = open(os.path.join(VHDL, name)).read()
    n = src.count(old)
    if n != 1:
        return i, what, f"THE TEXT IS THERE {n} TIMES"
    f = os.path.join(tmp, f"m{i}.vhdl")
    open(f, "w").write(src.replace(old, new))
    told = 0
    for seed in range(1, SEEDS + 1):
        env = dict(os.environ, MCP_STAGE="7", MCP_WORK=os.path.join(tmp, f"w{i}_{seed}"),
                   **({"MCP_CELL_RTL": f} if name == C else {"MCP_RTL": f}))
        try:
            p = subprocess.run(["zsh", RUN, str(seed), NCMD], env=env, capture_output=True, text=True, timeout=1200)
            told += p.returncode != 0
        except subprocess.TimeoutExpired:
            told += 1
    if told:
        return i, what, f"caught by {told} of {SEEDS}"
    for own in ("reset", "cells"):                # the scripts of simcheck.py's own
        script = os.path.join(ROOT, "src", "mcp", "mcp4", "out", "sim-" + own, "script.txt")
        work = os.path.join(tmp, f"o{i}_{own}")
        os.makedirs(work)
        files = [os.path.join(VHDL, "mcp_ram.vhdl"), os.path.join(VHDL, "mcp_sram.vhdl"),
                 f if name == C else os.path.join(VHDL, C), os.path.join(VHDL, "mcp_fpu.vhdl"),
                 f if name == M else os.path.join(VHDL, M), os.path.join(ROOT, "src", "mcp", "sim", "tb_mcp.vhdl")]
        subprocess.run(["nvc", "--std=2008", "-a"] + files, cwd=work, capture_output=True)
        subprocess.run(["nvc", "--std=2008", "-e", "tb_mcp", "-gSCRIPT=" + script, "-gFASTBUS=1"], cwd=work, capture_output=True)
        try:
            r = subprocess.run(["nvc", "--std=2008", "-r", "tb_mcp", "--exit-severity=failure", "--ieee-warnings=off"],
                               cwd=work, capture_output=True, text=True, timeout=1200)
            if "PASS: MCP identical" not in r.stdout + r.stderr:
                return i, what, f"caught by {own}'s own"
        except subprocess.TimeoutExpired:
            return i, what, f"caught by {own}'s own"
    return i, what, "NOT CAUGHT"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        with ThreadPoolExecutor(JOBS) as ex:
            res = list(ex.map(one, [(i, *b, tmp) for i, b in enumerate(B)]))
    left = [w for _, w, r in res if r == "NOT CAUGHT" or r.startswith("THE TEXT")]
    for _, w, r in res:
        print(f"{r:22s} {w}")
    print(f"{len(B)} planted, {len(B) - len(left)} caught" + ("; not: " + "; ".join(left) if left else ""))


main()

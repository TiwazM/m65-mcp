/* mcpgen: a random bus script for the M65-MCP (src/vhdl/mcp.vhdl) and the
 * state the model (mcp_exec) says it must leave.
 *
 *   mcpgen [seed] [commands] [stage] > script
 *
 * stage (mcp_model.h): 0 MCP-1, 1 MCP-2's programs, 2 + the wide forms
 * FADD3-FMS (also through their window, $200 + op * 2), 3 + the vector and
 * matrix forms VMOVE-VNORM3, MLOAD-MMUL (half the wide forms at stage 3,
 * by every path, programs too), 4 + MCP-3 stage 1 (the default): vertex
 * uploads through VINDATA, the vertex registers, VIN, VOUT, VOUTC, VNEXT,
 * VPASS, VEND by every path, the result buffer read through its window,
 * 5 + VCLIP and PSKIP (the default; PSKIP mostly in programs, where it
 * acts), 6 + MCP-4's stage 1 (the state memory, the pointers, loops and
 * jumps), 7 + MCP-4's cell unit (below, "the cell unit"). Stage
 * 1 adds programs: loaded through MPLOAD (now and then cut off by
 * MPLOADRST), read back through MPREAD, run by PRUN (the memory-form window
 * or the stream) with random counts and MPLIMIT values; the checkpoints read
 * MPPTR, MPCNT, MPERR and MPLIMIT too, and the script ends with the
 * MPABORT test (A, the bench's own).
 *
 * Script lines (hex, register offsets from $FFDF000):
 *   W aaa vv   write byte vv to aaa
 *   R aaa vv   read aaa, expect vv
 *   I          wait until MSTATUS bit 0 (busy) is clear
 *   O          the overrun test (the bench's own: 40 divides back to back)
 *   A          the MPABORT test (the bench's own, stage 1 on)
 * Commands go in by all three paths: register forms ($180 + opcode), memory
 * forms (four byte writes to $400 + m * 64 + d * 4, now and then only the
 * last one, reusing the bytes held from before) and the stream port
 * ($120-$123, its bytes interleaved with the other paths', now and then cut
 * off by MSTREAMRST). Also MCTRL and MFLAGS writes (queued), MSTATUS writes
 * (the sticky bits) and MRESET. Reserved opcodes and forms appear too. The
 * script waits for the unit at least every 8 commands (the queue holds 16)
 * and, at every checkpoint, reads back F0-F15, MINT, MCOND, MFLAGS, MCTRL,
 * MSTATUS, MQLEN, MID and MVER. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mcp_model.h"

static uint64_t g = 0x9E3779B97F4A7C15ull;
static uint32_t rnd32(void)
{
    g ^= g << 13; g ^= g >> 7; g ^= g << 17;
    return (uint32_t)(g >> 16);
}
#define R(n) (rnd32() % (uint32_t)(n))

static uint32_t bf(float f) { uint32_t v; memcpy(&v, &f, 4); return v; }
static uint32_t pick(void)
{
    switch (R(9)) {
    case 0: return rnd32();
    case 1: return bf((float)((int32_t)rnd32() % 100000) / (float)(1 + R(64)));
    case 2: return bf((float)((int32_t)R(200001) - 100000) + 0.5f);
    case 3: return rnd32() & 0x807FFFFF;
    case 4: return (rnd32() & 0x80000000) | (R(2) ? 0x7F800000 : 0);
    case 5: return 0x7F800000 | (rnd32() & 0x807FFFFF) | 1;
    case 6: return (rnd32() & 0x80000000) | ((uint32_t)(120 + R(20)) << 23) | (rnd32() & 0x7FFFFF);
    case 7: return R(2) ? rnd32() : (R(0x1000000) << R(9));
    default: return bf((float)(int32_t)rnd32() / 65536.0f);
    }
}

static mcp_state m;
static int stage = 5;

/* (stage 3) a vector or matrix form */
static int vector_op(void)
{
    static const int ops[] = {
        MCPW_VMOVE, MCPW_VADD, MCPW_VSUB, MCPW_VMUL, MCPW_VSCALE, MCPW_VDOT3, MCPW_VDOT4,
        MCPW_VCROSS, MCPW_VNORM3, MCPW_MLOAD, MCPW_MSTORE, MCPW_MXV, MCPW_MTXV, MCPW_MMUL
    };
    return ops[R(sizeof ops / sizeof ops[0])];
}

/* (stage 4) a vertex wide form and arguments that mostly make sense: VIN's
 * field 0-2, VOUT's format 0-5, VOUTC's and the 4-byte formats' even offset */
static int vertex_wide(int *regs, int *r2)
{
    int op = MCPW_VIN + (int)R(3);
    if (op == MCPW_VIN && R(6)) *r2 = (int)(R(3) << 4);
    if (op == MCPW_VOUT && R(6)) *regs = (int)(R(6) << 4 | (*regs & 15));
    if (op != MCPW_VIN && R(4)) *r2 &= 0xE0;
    if (stage >= 6 && op != MCPW_VIN && R(2))             /* (stage 6: through a pointer; now and then one there is not) */
        *r2 |= (int)(R(12) ? 1 + R(4) : R(16));
    return op;
}

/* (stage 6) a PSET's operand that mostly makes sense: a small step forward
 * or back, or any number; alone, from a pointer, or onto the pointers
 * themselves; now and then a bit that makes it a reserved command. For the
 * list (no pointer named): an address and a format, or a step. */
static uint32_t pset_v(int d)
{
    uint32_t n = R(3) ? R(64) : R(2) ? (0x1000000 - R(64)) & 0xFFFFFF : R(0x1000000);
    uint32_t v = n;
    if (!d) v = R(2) ? (R(16384) | R(32) << 16) : (R(2) ? R(64) : 0x10000 - R(64)) | MCP_PSET_REL;
    else if (R(3) == 0) v |= (1 + R(4)) << 24;
    else if (R(2)) v |= MCP_PSET_REL;
    if (R(20) == 0) v ^= 1u << (14 + R(18));
    return v;
}

/* (stage 6) one of MCP-4's wide forms: EIN, PGET, PIDX, VINW, EOUT, PCNT,
 * PLOOP, PJUMP. at: the entry it will stand at in a program (-1: none);
 * loops and jumps go to entries near it, counts are small (0 is 4,096:
 * MPLIMIT ends that). */
static int mcp4_wide(int *regs, int *r2, int at)
{
    int op = MCPW_EIN + (int)R(8);
    switch (op) {
    case MCPW_PGET:
        if (R(10)) *regs = (int)((1 + R(4)) << 4 | (*regs & 15));
        break;
    case MCPW_PIDX:
        if (R(10)) *regs = (int)((1 + R(4)) << 4 | R(5));
        break;
    case MCPW_VINW:
        if (R(10)) *r2 &= 0x7F;
        break;
    case MCPW_PCNT:
        if (R(10)) { *regs = (int)(R(4) << 4); *r2 = (int)R(6); }
        break;
    case MCPW_PLOOP: case MCPW_PJUMP: {
        int e = at >= 0 ? at - 12 + (int)R(20) : (int)R(512);
        if (e < 0) e = 0;
        if (e > 511) e = 511;
        if (R(30) == 0) e |= 0x200 << R(3);
        int d = op == MCPW_PLOOP ? (int)(R(12) ? R(4) : R(16)) : (int)(R(4) ? 1u << R(4) : R(4) ? 0 : R(16));
        *regs = d << 4 | e >> 8;
        *r2 = e & 255;
        break;
    }
    default: break;                                       /* EIN, EOUT: any pointer, format and offset */
    }
    return op;
}
static int cur_entry = -1;                  /* the entry a program's command is being made for */

/* ---- (stage 7) the cell unit ----
 * Regions are kept small, so that a CSTEP is some hundreds of clocks: 1-6
 * words a line, 1-6 pairs of lines, a line every 6-12 words (never lines
 * over one another), 1-4 steps. Three of the eight materials are this
 * script's: the cells written through the window are of them, and so is
 * what the table makes of them, whose 648 entries for them are loaded at the
 * start; what else is in the memory finds entries that are 0 or were
 * written later. */
static int mats[3];
static uint32_t cell_entry(void)
{
    uint32_t e = (uint32_t)mats[R(3)] | (uint32_t)mats[R(3)] << 3 | (uint32_t)mats[R(3)] << 6 | (uint32_t)mats[R(3)] << 9;
    if (R(12) == 0) e = R(0x1000);                        /* (now and then any materials) */
    return e | (R(10) ? R(24) : R(32)) << 12 | R(2) << 17 | rnd32() << 18;   /* (the bits above 17 are not kept) */
}
static uint32_t cell_record(void)
{
    uint32_t r = rnd32();
    if (R(3)) r = (r & ~0x77000u) | (uint32_t)mats[R(3)] << 12 | (uint32_t)mats[R(3)] << 16;
    return r;
}
static int cell_byte(void) { return (int)((uint32_t)mats[R(3)] | R(32) << 3); }

/* a cell wide form with arguments that mostly make sense */
static int cell_wide(int *regs, int *r2)
{
    int op = MCPW_CSTEP + (int)R(4);
    switch (op) {
    case MCPW_CSTEP:                                      /* a pointer's region; now and then one there is not, or a bit too many */
        *regs = (int)((R(12) ? 1 + R(4) : R(16)) << 4 | (R(20) ? R(4) : R(16)));
        *r2 = 1 + (int)R(4);
        break;
    case MCPW_CSET: {
        int d = R(12) ? (int)R(5) : R(2) ? 5 : (int)R(16), n = (int)R(4096);   /* (register 5: the first there is not) */
        if (d <= MCPC_PAIRS) n = 1 + (int)R(6);
        else if (d == MCPC_STRIDE) n = 6 + (int)R(7);
        *regs = d << 4 | n >> 8;
        *r2 = n & 255;
        break;
    }
    default:                                              /* CIN, COUT: any register, mostly a pointer and a part there are */
        *regs = (int)(R(16) << 4 | (R(12) ? 1 + R(4) : R(16)));
        *r2 = (int)(R(16) << 4 | (R(12) ? R(3) : R(2) ? 3 : R(16)));          /* (part 3: likewise) */
        break;
    }
    return op;
}

/* (stage 4) a vertex register form (stage 5: VCLIP too) */
static int vertex_reg(void)
{
    static const int ops[] = {MCP_VNEXT, MCP_VPASS, MCP_VEND, MCP_VEND, MCP_VCLIP, MCP_VCLIP};
    return ops[R(stage >= 5 ? 6 : 4)];
}
static uint8_t mbuf[3];                     /* the memory forms' held bytes 0-2 */
static uint8_t wbuf;                        /* the wide forms' held first byte */
static uint8_t sq[64];                      /* stream bytes not written yet */
static int sqn, since_wait;

static long nprun, nerr[5], npasses;
static void note_prun(void) { nprun++; nerr[m.mperr < 5 ? m.mperr : 0]++; npasses += m.mpcnt; }
static void W(int a, int v) { printf("W %03X %02X\n", a, v & 255); }
static void Rd(int a, int v) { printf("R %03X %02X\n", a, v & 255); }
static void I(void) { printf("I\n"); since_wait = 0; }
/* before a write that puts a command into the unit's queue: at most 8
 * between waits (the queue holds 16; a divide takes 33 clocks) */
static void before_cmd(void) { if (since_wait >= 8) I(); }

static int len_of(uint8_t first)
{
    if (first >= 0x80 && first <= 0x8F) return 6;
    if (first == 0x90 && stage >= 1) return 4;
    return 2;
}

/* a stream byte: written now, into the model at the same moment; the byte
 * that completes a command counts as that command */
static void stream_byte(void)
{
    uint8_t b = sq[0];
    int need = len_of(m.sn ? m.sbuf[0] : b);
    int completes = m.sn == need - 1;
    memmove(sq, sq + 1, (size_t)--sqn);
    if (completes) before_cmd();
    W(0x120 + (int)R(4), b);
    mcp_stream(&m, b);
    if (completes) since_wait++;
}

/* a command's bytes in the stream's format: a register form, a memory form
 * (not PRUN: programs are run on purpose), now and then a wide form or a
 * reserved one */
static int cmd_bytes(uint8_t *b, int for_prog)
{
    int r = (int)R(100), regs = (int)R(256);
    if (for_prog && r >= 88 && R(10)) r = (int)R(60);     /* (in programs: bad commands rare) */
    uint32_t v = pick();
    if (for_prog && stage >= 3 && R(6) == 0) {             /* (stage 3: vectors and matrices in programs) */
        b[0] = 0x90; b[1] = (uint8_t)vector_op(); b[2] = (uint8_t)regs; b[3] = (uint8_t)(R(16) << 4);
        return 4;
    }
    if (stage >= 5 && R(for_prog ? 8 : 30) == 0) {         /* (stage 5: PSKIP; in a program it acts) */
        b[0] = 0x90; b[1] = MCPW_PSKIP; b[2] = (uint8_t)(R(3) ? 1u << R(8) : (uint32_t)regs);
        b[3] = (uint8_t)(R(16) << 4);
        return 4;
    }
    if (stage >= 7 && R(6) == 0) {                         /* (stage 7: the cell unit's, by every path) */
        int r2 = 0;
        b[0] = 0x90; b[1] = (uint8_t)cell_wide(&regs, &r2); b[2] = (uint8_t)regs; b[3] = (uint8_t)r2;
        return 4;
    }
    if (stage >= 7 && R(14) == 0) {                        /* (and a small whole number: a place in a line, a material) */
        v = R(3) ? R(48) : R(300);
        b[0] = 0x80 + 12; b[1] = (uint8_t)regs;            /* FILD */
        for (int k = 0; k < 4; k++) b[2 + k] = (uint8_t)(v >> (8 * k));
        return 6;
    }
    if (stage >= 6 && R(5) == 0) {                         /* (stage 6: MCP-4's wide forms, by every path) */
        int r2 = (int)R(256);
        b[0] = 0x90; b[1] = (uint8_t)mcp4_wide(&regs, &r2, for_prog ? cur_entry : -1); b[2] = (uint8_t)regs;
        b[3] = (uint8_t)r2;
        return 4;
    }
    if (stage >= 6 && R(12) == 0) {                        /* (stage 6: PSET) */
        v = pset_v(regs >> 4);
        b[0] = 0x80 + MCPM_PSET; b[1] = (uint8_t)regs;
        for (int k = 0; k < 4; k++) b[2 + k] = (uint8_t)(v >> (8 * k));
        return 6;
    }
    if (stage >= 4 && R(6) == 0) {                         /* (stage 4: the vertex path, by every path) */
        int r2 = (int)(R(16) << 4);
        b[0] = 0x90; b[1] = (uint8_t)vertex_wide(&regs, &r2); b[2] = (uint8_t)regs; b[3] = (uint8_t)r2;
        return 4;
    }
    if (for_prog && r < 12) { b[0] = MCP_PEXIT; b[1] = (uint8_t)(1 << R(4)); return 2; }
    if (for_prog && r < 22) { b[0] = MCP_PEND; b[1] = (uint8_t)regs; return 2; }
    if (r < 60) {
        int op = R(15) ? (int)R(MCP_NREGOPS) : (int)R(0x80);
        if (for_prog && op >= MCP_NREGOPS2 && R(10)) op = MCP_FADD;
        if (stage >= 4 && R(4) == 0) op = vertex_reg();
        if (op == MCP_SETCTRL) regs &= 3;
        b[0] = (uint8_t)op;
        b[1] = (uint8_t)regs;
        return 2;
    }
    if (r < 88) {
        int mf = (int)R(14);
        if (stage >= 1 && mf == MCPM_PRUN) mf = 13;
        if (for_prog && R(60) == 0) { mf = MCPM_PRUN; v = (uint32_t)R(512) | (1 + R(4)) << 16; }  /* (nesting) */
        b[0] = (uint8_t)(0x80 + mf);
        b[1] = (uint8_t)regs;
        for (int k = 0; k < 4; k++) b[2 + k] = (uint8_t)(v >> (8 * k));
        return 6;
    }
    if (r < 94 && stage >= 1) {
        b[0] = 0x90; b[1] = (uint8_t)(stage >= 3 && R(2) ? vector_op()
                                      : stage >= 2 && R(5) ? R(5) : R(2) ? 5 + R(12) : R(0x30));   /* (stage 2: mostly FADD3-FMS; reserved ones near them) */
        b[2] = (uint8_t)regs; b[3] = (uint8_t)(R(16) << 4);
        return 4;
    }
    b[0] = (uint8_t)(0x91 + R(0x6F));
    if (stage < 1) b[0] = (uint8_t)(0x90 + R(0x70));
    b[1] = (uint8_t)regs;
    return 2;
}

static void checkpoint(void)
{
    I();
    for (int d = 0; d < 16; d++)
        for (int k = 0; k < 4; k++)
            Rd(0x400 + 4 * d + k, (int)(m.f[d] >> (8 * k)));
    for (int k = 0; k < 4; k++)
        Rd(0x108 + k, (int)(m.mint >> (8 * k)));
    Rd(0x106, m.mcond);
    Rd(0x105, m.mflags);
    Rd(0x104, m.mctrl);
    Rd(0x100, mcp_status(&m));
    Rd(0x103, 0);
    Rd(0x101, 0x4D);
    Rd(0x102, stage >= 6 ? 0x04 : stage >= 4 ? 0x03 : stage >= 1 ? 0x02 : 0x01);   /* (stage 5: MVER still $03) */
    if (stage >= 1) {
        Rd(0x10C, m.mpptr & 255);
        Rd(0x10D, m.mpptr >> 8);
        Rd(0x10E, m.mpcnt & 255);
        Rd(0x10F, m.mpcnt >> 8);
        Rd(0x110, m.mperr);
        for (int k = 0; k < 3; k++) Rd(0x114 + k, (int)(m.mplimit >> (8 * k)));
    }
    if (stage >= 4) {                                     /* the vertex registers, the current entry */
        static const int regs[] = {0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0C, 0x0D, 0x0E};
        for (int k = 0; k < 9; k++) Rd(regs[k], mcp_vreg_read(&m, regs[k]));
        int e = m.vtxidx & 1023;
        W(0x00E, e >> 6);
        mcp_vreg_write(&m, 0x0E, (uint8_t)(e >> 6));
        for (int k = 0; k < 32; k++) Rd(0x800 + (e & 63) * 32 + k, mcp_window_read(&m, (e & 63) * 32 + k));
    }
    if (stage >= 6) {                                     /* the pointers, and the words they point at */
        for (int k = 0x10; k < 0x20; k++) Rd(k, mcp_vreg_read(&m, k));
        for (int p = 1; p <= 4; p++) {
            int at = (int)(m.p[p] * 4);
            W(0x00E, at >> 11);
            mcp_vreg_write(&m, 0x0E, (uint8_t)(at >> 11));
            for (int k = 0; k < 8; k++)
                Rd(0x800 + ((at + k) & 2047), mcp_window_read(&m, (at + k) & 2047));
        }
    }
    if (stage >= 7) {                                     /* the cell page, and one pointer's region */
        static const int regs[] = {0x20, 0x21, 0x24, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x2D, 0x2E};
        for (int k = 0; k < 13; k++) Rd(regs[k], mcp_vreg_read(&m, regs[k]));   /* ($02E: nothing there) */
        for (int k = 0x30; k < 0x3A; k++) Rd(k, mcp_vreg_read(&m, k));
        for (int k = 0x40; k < 0x60; k++) Rd(k, mcp_vreg_read(&m, k));
        const int words = m.cset[MCPC_WORDS], lines = 2 * m.cset[MCPC_PAIRS], stride = m.cset[MCPC_STRIDE];
        const uint32_t p = m.p[1 + R(4)];
        for (int li = 0; li < lines; li++)
            for (int k = 0; k < 4 * words; k++) {
                int at = (int)((4 * (p + (uint32_t)(li * stride)) + (uint32_t)k) & 0x1FFFF);
                if (k == 0 || !(at & 2047)) {
                    W(0x00E, at >> 11);
                    mcp_vreg_write(&m, 0x0E, (uint8_t)(at >> 11));
                }
                Rd(0x800 + (at & 2047), mcp_window_read(&m, at & 2047));
            }
    }
}

/* (stage 7) a wide form through its window, now */
static void wide_now(int op, int regs, int r2)
{
    before_cmd();
    W(0x200 + op * 2, regs);
    W(0x200 + op * 2 + 1, r2);
    wbuf = (uint8_t)regs;
    mcp_exec_wide(&m, op, regs, r2);
    since_wait++;
}
static void cset_now(int d, int n) { wide_now(MCPW_CSET, d << 4 | n >> 8, n & 255); }
static void mem_now(int mf, int d, uint32_t v)            /* a memory form through its window, now */
{
    const int a = 0x400 + mf * 64 + d * 4;
    for (int b = 0; b < 3; b++) { mbuf[b] = (uint8_t)(v >> (8 * b)); W(a + b, mbuf[b]); }
    before_cmd();
    W(a + 3, (int)(v >> 24));
    mcp_exec(&m, 0x80 + mf, d << 4, v);
    since_wait++;
}
static void reg32(int a, uint32_t v)
{
    for (int k = 0; k < 4; k++) { W(a + k, (int)(v >> (8 * k))); mcp_vreg_write(&m, a + k, (uint8_t)(v >> (8 * k))); }
}
static void ctptr(int at)
{
    W(0x20, at & 255); mcp_vreg_write(&m, 0x20, (uint8_t)at);
    W(0x21, at >> 8); mcp_vreg_write(&m, 0x21, (uint8_t)(at >> 8));
}
/* (stage 7) after MRESET the region is 160 x 100 cells: a small one at once */
static void cells7(void)
{
    if (stage < 7) return;
    cset_now(MCPC_WORDS, 1 + (int)R(6));
    cset_now(MCPC_PAIRS, 1 + (int)R(6));
    cset_now(MCPC_STRIDE, 6 + (int)R(7));
}

/* (stage 6) programs loop: a limit that ends them in a time the bench has */
static void limit6(void)
{
    if (stage < 6) return;
    for (int b = 0; b < 3; b++) W(0x114 + b, 2000 >> (8 * b));
    m.mplimit = 2000;
}

/* a program into program memory at a random place, through MPLOAD */
static void load_program(void)
{
    I();
    int at = (int)R(512), len = 1 + (int)R(30);
    int at_end = R(5) == 0;
    if (at_end) at = 512 - (int)R(8);                     /* (near the end: running past it) */
    W(0x10C, at & 255);
    W(0x10D, at >> 8);
    m.mpptr = (uint16_t)(at & 511);
    int swapped = -1;                                     /* (the regs of an FXCHG just loaded) */
    int newptr = 0, compared = 0;                         /* (stage 6: a pointer just written; an FCMP just loaded) */
    int celled = 0, cellregs = 0, cellr2 = 0;             /* (stage 7: a CSTEP, CIN or COUT just loaded) */
    int stored = 0, cin_then = 0;                         /* (a store through a pointer; a CIN two commands back) */
    int slowptr = 0;
    for (int i = 0; i < len; i++) {
        uint8_t b[6];
        cur_entry = at + i;
        int n = cmd_bytes(b, 1);
        if (stage >= 7 && cin_then) {                     /* (stage 7: two commands after a CIN, an EIN: its read goes */
            b[0] = 0x90; b[1] = MCPW_EIN;                 /*  out in the clock the CIN's does, unless it waits) */
            b[2] = (uint8_t)(((cin_then + R(15)) & 15) << 4 | R(2));
            b[3] = (uint8_t)(R(16) << 4 | R(4));
            n = 4;
            cin_then = 0;
            goto made;
        }
        if (stage >= 7 && celled == MCPW_CIN && R(3) == 0) {      /* (between them a command that takes a clock) */
            b[0] = 0x90; b[1] = MCPW_PCNT; b[2] = (uint8_t)(R(4) << 4); b[3] = (uint8_t)(1 + R(6));
            n = 4;
            cin_then = 1 + (cellregs >> 4);
            goto made;
        }
        if (stage >= 7 && stored && R(2)) {               /* (and right after a store through a pointer, a step of */
            b[0] = 0x90; b[1] = MCPW_CSTEP;               /*  its region: the store is in it) */
            b[2] = (uint8_t)(stored << 4 | (int)R(4)); b[3] = (uint8_t)(1 + R(2));
            n = 4;
            goto made;
        }
        if (stage >= 3 && swapped >= 0 && R(2)) {         /* (stage 3: right after an FXCHG, a read of */
            b[0] = (uint8_t)(R(2) ? MCP_FADD : MCP_FMOVE);  /*  what it swapped, in the clock it lands) */
            b[1] = (uint8_t)(R(2) ? swapped : (swapped >> 4 | (swapped & 15) << 4));
            n = 2;
        }
        if (stage >= 6 && newptr && R(3)) {               /* (stage 6: right after a pointer is written, a load or */
            b[0] = 0x90;                                  /*  a store through it, before its value can be in) */
            b[1] = (uint8_t)(R(2) ? MCPW_EIN : R(3) ? MCPW_EOUT : MCPW_VOUT);
            b[2] = (uint8_t)R(256);
            b[3] = (uint8_t)(b[1] == MCPW_VOUT ? R(8) << 5 | (uint32_t)newptr
                             : R(4) << 4 | R(4) << 2 | (uint32_t)(newptr - 1));
            if (b[1] == MCPW_VOUT) b[2] = (uint8_t)(R(2) << 4 | R(16));     /* (FP32 or its top half) */
            if (stage >= 7 && (R(2) || slowptr)) {        /* (stage 7: or a step of its region, or a cell of it) */
                b[1] = (uint8_t)(MCPW_CSTEP + (R(3) ? 2 + R(2) : 0));
                b[2] = (uint8_t)(b[1] == MCPW_CSTEP ? (uint32_t)newptr << 4 | R(4) : R(16) << 4 | (uint32_t)newptr);
                b[3] = (uint8_t)(b[1] == MCPW_CSTEP ? 1 + R(3) : R(16) << 4 | R(3));
            }
            n = 4;
        } else if (stage >= 7 && celled && R(3)) {        /* (stage 7: right after a CSTEP, a jump on what it left in MCOND; */
            int e = at + i - 6 + (int)R(14);              /*  right after a COUT or a CIN, the same cell again, or what CIN read) */
            if (e < 0) e = 0;
            if (e > 511) e = 511;
            b[0] = 0x90; n = 4;
            if (celled == MCPW_CSTEP) { b[1] = MCPW_PJUMP; b[2] = (uint8_t)((2u << R(2)) << 4 | (uint32_t)e >> 8); b[3] = (uint8_t)e; }
            else if (celled == MCPW_CIN && R(2)) { b[0] = MCP_FADD; b[1] = (uint8_t)(R(16) << 4 | (uint32_t)cellregs >> 4); n = 2; }
            else { b[1] = (uint8_t)(R(2) ? MCPW_CIN : MCPW_COUT); b[2] = (uint8_t)(R(16) << 4 | (cellregs & 15)); b[3] = (uint8_t)(cellr2 & 0xF0) | (uint8_t)R(3); }
        } else if (stage >= 6 && compared && R(3)) {      /* (and right after an FCMP, a jump on it) */
            int e = at + i - 6 + (int)R(14);
            if (e < 0) e = 0;
            if (e > 511) e = 511;
            b[0] = 0x90; b[1] = MCPW_PJUMP; b[2] = (uint8_t)((1u << R(3)) << 4 | (uint32_t)e >> 8); b[3] = (uint8_t)e;
            n = 4;
        }
    made:
        stored = 0;
        if (n == 4 && b[0] == 0x90 && b[1] == MCPW_EOUT) stored = 1 + (b[3] & 3);
        if (n == 4 && b[0] == 0x90 && b[1] == MCPW_VOUT && (b[3] & 15) >= 1 && (b[3] & 15) <= 4) stored = b[3] & 15;
        newptr = 0;
        celled = n == 4 && b[0] == 0x90 && b[1] >= MCPW_CSTEP && b[1] <= MCPW_COUT && b[1] != MCPW_CSET ? b[1] : 0;
        cellregs = b[2]; cellr2 = b[3];
        slowptr = 0;
        if (n == 4 && b[0] == 0x90 && (b[1] == MCPW_PGET || b[1] == MCPW_PIDX) && b[2] >> 4 >= 1 && b[2] >> 4 <= 4) {
            newptr = b[2] >> 4;
            slowptr = stage >= 7 && R(2);                 /* (its value is some clocks away) */
        }
        if (n == 6 && b[0] == 0x80 + MCPM_PSET && b[1] >> 4)
            for (int k = 0; k < 4; k++)
                if (b[1] >> (4 + k) & 1) newptr = k + 1;
        compared = (n == 2 && b[0] == MCP_FCMP) || (n == 6 && b[0] == 0x80 + 7);
        swapped = n == 2 && b[0] == MCP_FXCHG ? b[1] : -1;
        if (i == len - 1 && R(4) && !at_end) { b[0] = MCP_PEND; n = 2; }   /* (mostly ending a pass) */
        if (at_end && (b[0] == MCP_PEND || b[0] == MCP_PEXIT)) { b[0] = MCP_FADD; n = 2; }
        if (R(40) == 0) {                                 /* cut off by MPLOADRST */
            int part = (int)R((uint32_t)n);
            for (int k = 0; k < part; k++) { W(0x128 + (int)R(4), b[k]); mcp_mpload(&m, b[k]); }
            W(0x12C, 0);
            mcp_mpload_restart(&m);
        }
        for (int k = 0; k < n; k++) { W(0x128 + (int)R(4), b[k]); mcp_mpload(&m, b[k]); }
    }
}

static void read_program(void)
{
    I();
    int at = (int)R(512), n = 1 + (int)R(6);
    W(0x10C, at & 255);
    W(0x10D, at >> 8);
    m.mpptr = (uint16_t)at;
    for (int i = 0; i < n; i++) {
        uint8_t b[8];
        mcp_mpread(&m, b);
        for (int k = 0; k < 8; k++) Rd(0x130 + k, b[k]);
        m.mpptr = (uint16_t)((m.mpptr + 1) & 511);         /* (reading $137 advances MPPTR) */
    }
}

/* (stage 7) once a script: more blocks changed in one CSTEP than CCHANGED holds. Materials 0 and 1
 * whose five bits count up and down and turn each into the other, their 128 entries cleared, a
 * region of 8 lines of 256 cells cleared, 256 steps: every block changes in every step. Then the
 * records, the entries and a small region again. */
static void full7(void)
{
    I();
    reg32(0x40, 2u << 8 | 2u << 10 | 0u << 12 | 1u << 16);         /* 0: one more; at 31 it is 1 */
    reg32(0x44, 1u << 8 | 1u << 10 | 0u << 12 | 1u << 16);         /* 1: one less; at 0 it is 0 */
    for (int k = 0; k < 128; k++) {
        ctptr((k & 1) | (k >> 1 & 1) << 3 | (k >> 2 & 1) << 6 | (k >> 3 & 1) << 9 | (k >> 4) << 12);
        reg32(0x24, (uint32_t)((k & 1) | (k >> 1 & 1) << 3 | (k >> 2 & 1) << 6 | (k >> 3 & 1) << 9));
    }
    const uint32_t p = m.p[1];
    for (int li = 0; li < 8; li++)
        for (int k = 0; k < 256; k++) {
            int at = (int)((4 * (p + (uint32_t)(li * 64)) + (uint32_t)k) & 0x1FFFF);
            if (k == 0 || !(at & 2047)) { W(0x00E, at >> 11); mcp_vreg_write(&m, 0x0E, (uint8_t)(at >> 11)); }
            W(0x800 + (at & 2047), 0);
            mcp_window_write(&m, at & 2047, 0);
        }
    cset_now(MCPC_WORDS, 64); cset_now(MCPC_PAIRS, 4); cset_now(MCPC_STRIDE, 64);
    wide_now(MCPW_CSTEP, 1 << 4, 0);
    I();
    for (int a = 0x28; a < 0x2E; a++) Rd(a, mcp_vreg_read(&m, a));
    Rd(0x106, m.mcond);
    if (m.cchanged != 0xFFFF) fprintf(stderr, "mcpgen: the full count was not reached (%u)\n", (unsigned)m.cchanged);
    for (int k = 0; k < 2; k++) reg32(0x40 + 4 * k, cell_record());
    for (int k = 0; k < 128; k++) {
        ctptr((k & 1) | (k >> 1 & 1) << 3 | (k >> 2 & 1) << 6 | (k >> 3 & 1) << 9 | (k >> 4) << 12);
        reg32(0x24, R(3) ? cell_entry() : 0);
    }
    cells7();
}

int main(int argc, char **argv)
{
    long seed = argc > 1 ? atol(argv[1]) : 1, ncmd = argc > 2 ? atol(argv[2]) : 4000;
    stage = argc > 3 ? atoi(argv[3]) : 3;
    g ^= (uint64_t)seed * 0x2545F4914F6CDD1Dull;
    m.stage = stage;
    m.sbits = stage >= 6 ? 17 : 0;                        /* (MCP-4: the state memory is 128 KB) */
    mcp_reset(&m);
    limit6();
    if (stage >= 7) {                                     /* this script's materials; their entries; the records */
        mats[0] = (int)R(8);
        do mats[1] = (int)R(8); while (mats[1] == mats[0]);
        do mats[2] = (int)R(8); while (mats[2] == mats[0] || mats[2] == mats[1]);
        for (int x = 0; x < 8; x++)
            for (int k = 0; k < 81; k++) {
                ctptr(mats[k % 3] | mats[k / 3 % 3] << 3 | mats[k / 9 % 3] << 6 | mats[k / 27] << 9 | x << 12);
                reg32(0x24, cell_entry());
            }
        for (int k = 0; k < 8; k++) reg32(0x40 + 4 * k, cell_record());
        cells7();
    }
    checkpoint();
    for (long c = 0; c < ncmd; c++) {
        if (stage >= 7 && c == ncmd / 2) full7();
        int k = (int)R(stage >= 7 ? 156 : stage >= 6 ? 142 : stage >= 4 ? 132 : stage >= 2 ? 120 : stage >= 1 ? 112 : 100);
        int op, regs = (int)R(256);
        uint32_t v = pick();
        if (k < 38) {                                     /* a register form */
            op = R(12) ? (int)R(MCP_NREGOPS) : (int)R(0x80);
            if (stage >= 4 && R(5) == 0) op = vertex_reg();
            before_cmd();
            W(0x180 + op, regs);
            mcp_exec(&m, op, regs, 0);
            since_wait++;
        } else if (k < 68) {                              /* a memory form (not PRUN) */
            int mf = R(10) ? (int)R(14) : (int)R(16), d = (int)R(16);
            if (stage >= 1 && mf == MCPM_PRUN) mf = 15;
            if (stage >= 6 && mf == 15 && R(8)) v = pset_v(d);
            int a = 0x400 + mf * 64 + d * 4;
            if (R(8)) {
                for (int b = 0; b < 3; b++) {
                    mbuf[b] = (uint8_t)(v >> (8 * b));
                    W(a + b, mbuf[b]);
                }
            }
            v = (v & 0xFF000000u) | (uint32_t)mbuf[2] << 16 | (uint32_t)mbuf[1] << 8 | mbuf[0];
            before_cmd();
            W(a + 3, (int)(v >> 24));
            mcp_exec(&m, 0x80 + mf, d << 4, v);
            since_wait++;
        } else if (k < 88) {                              /* a command into the stream's queue */
            if (sqn <= 40) {
                uint8_t b[6];
                int n = cmd_bytes(b, 0);
                for (int j = 0; j < n; j++) sq[sqn++] = b[j];
            }
        } else if (k < 92) {                              /* MCTRL (queued) */
            before_cmd();
            W(0x104, regs);
            mcp_exec(&m, MCP_SETCTRL, regs & 3, 0);
            since_wait++;
        } else if (k < 95) {                              /* MFLAGS (queued) */
            before_cmd();
            W(0x105, regs);
            mcp_exec(&m, MCP_SETFLAGS, regs, 0);
            since_wait++;
        } else if (k < 97) {                              /* MSTATUS: the sticky bits (at once: wait first) */
            I();
            W(0x100, regs);
            m.sticky = 0;
        } else if (k < 98 && sqn) {                       /* the stream cut off and restarted */
            int n = 1 + (int)R(sqn < 5 ? sqn : 5);
            if (n >= sqn) n = sqn - 1;
            for (int b = 0; b < n; b++) stream_byte();
            W(0x124, 0);
            mcp_stream_restart(&m);
            sqn = 0;
        } else if (k < 99) {                              /* MRESET */
            if (stage >= 4) I();                          /* (the result buffer outlives it: what is */
            W(0x107, regs);                               /*  queued or in flight, it drops) */
            mcp_reset(&m);
            sqn = 0;
            since_wait = 0;
            limit6();
            cells7();
        } else if (k < 102) {                             /* (stage 1) a program loaded */
            load_program();
        } else if (k < 108) {                             /* (stage 1) PRUN */
            int at = R(3) ? (int)m.mpptr - 1 - (int)R(30) : (int)R(512);
            uint32_t count = 1 + R(20);
            if (at < 0) at = (int)R(512);
            if (R(10) == 0 && m.mplimit && m.mplimit <= 400) count = 0;   /* (65,536 passes: the limit ends it) */
            v = (uint32_t)at | count << 16;
            int d = (int)R(16);
            before_cmd();
            if (R(2)) {                                   /* the memory-form window */
                for (int b = 0; b < 4; b++) {
                    if (b < 3) mbuf[b] = (uint8_t)(v >> (8 * b));
                    W(0x400 + MCPM_PRUN * 64 + d * 4 + b, (int)(v >> (8 * b)));
                }
                mcp_exec(&m, 0x80 + MCPM_PRUN, d << 4, v);
                note_prun();
                since_wait++;
            } else if (sqn <= 40) {                       /* the stream */
                sq[sqn++] = 0x80 + MCPM_PRUN;
                sq[sqn++] = (uint8_t)(d << 4);
                for (int b = 0; b < 4; b++) sq[sqn++] = (uint8_t)(v >> (8 * b));
            }
        } else if (k < 110) {                             /* (stage 1) MPLIMIT, while idle */
            uint32_t lim = stage >= 6 ? (R(2) ? 1 + R(300) : 2000) : R(3) == 0 ? 0 : R(2) ? 1 + R(300) : 0x100000;
            I();
            for (int b = 0; b < 3; b++) W(0x114 + b, (int)(lim >> (8 * b)));
            m.mplimit = lim;
        } else if (k < 112) {                             /* (stage 1) MPREAD */
            read_program();
        } else if (k < 120) {                             /* (stage 2) a wide form through its window */
            int wop = stage >= 3 && R(2) ? vector_op() : R(4) ? (int)R(5) : R(2) ? 5 + (int)R(4) : (int)R(0x80);
            int r2 = (int)(R(16) << 4);
            if (stage >= 4 && R(3) == 0) wop = vertex_wide(&regs, &r2);
            if (stage >= 6 && R(3) == 0) { r2 = (int)R(256); wop = mcp4_wide(&regs, &r2, -1); }
            if (stage >= 7 && R(3) == 0) wop = cell_wide(&regs, &r2);
            int a = 0x200 + wop * 2;
            if (R(10) || stage >= 6) {
                wbuf = (uint8_t)regs;
                W(a, wbuf);
            }
            before_cmd();
            W(a + 1, r2);
            uint8_t sticky0 = m.sticky;
            m.sticky = 0;
            mcp_exec_wide(&m, wop, wbuf, r2);
            int bad = m.sticky & 0x08;
            m.sticky |= sticky0;
            since_wait++;
            if (bad) {                                    /* a reserved one: checked at once */
                int d = wbuf >> 4;
                I();
                Rd(0x100, mcp_status(&m));
                for (int k = 0; k < 4; k++) Rd(0x400 + 4 * d + k, (int)(m.f[d] >> (8 * k)));
                W(0x100, 0);
                m.sticky = 0;
            }
        } else if (k < 126) {                             /* (stage 4) vertex data through VINDATA */
            I();
            int at = (int)R(16384), n = 1 + (int)R(64);
            W(0x004, at & 255);
            W(0x005, at >> 8);
            mcp_vreg_write(&m, 0x04, (uint8_t)at);
            mcp_vreg_write(&m, 0x05, (uint8_t)(at >> 8));
            for (int i = 0; i < n; i += 4) {
                uint32_t w = R(3) ? pick() : rnd32();
                if (stage >= 6 && R(3) == 0) w = R(256) | R(256) << 16;   /* (two pointers to where there is data) */
                for (int j = 0; j < 4 && i + j < n; j++) {
                    W((int)R(4), (int)(w >> (8 * j)));
                    mcp_vin_write(&m, (uint8_t)(w >> (8 * j)));
                }
            }
        } else if (k < 129) {                             /* (stage 4) a vertex register */
            static const int regs4[] = {0x06, 0x07, 0x08, 0x08, 0x09, 0x0C, 0x0D, 0x0E, 0x05};
            int a = regs4[R(9)];
            I();
            W(a, regs);
            mcp_vreg_write(&m, a, (uint8_t)regs);
        } else if (k < 132) {                             /* (stage 4) the result buffer, some of it */
            I();
            int bank = (int)R(stage >= 6 ? 64 : 16), at = (int)R(2048), n = 1 + (int)R(32);
            W(0x00E, bank);
            mcp_vreg_write(&m, 0x0E, (uint8_t)bank);
            for (int i = 0; i < n; i++) Rd(0x800 + ((at + i) & 2047), mcp_window_read(&m, at + i));
        } else if (k < 138) {                             /* (stage 6) the state memory written through the window: */
            I();                                          /*  mostly where a pointer points, so that loads find it */
            int p = (int)(R(3) ? m.p[1 + R(4)] * 4 + R(64) * 4 : R(0x20000)) & 0x1FFFC, n = 4 * (1 + (int)R(8));
            W(0x00E, p >> 11);
            mcp_vreg_write(&m, 0x0E, (uint8_t)(p >> 11));
            for (int i = 0; i < n; i += 4) {
                uint32_t w = R(3) ? pick() : rnd32();
                for (int j = 0; j < 4; j++) {
                    int off = (p + i + j) & 2047;
                    W(0x800 + off, (int)(w >> (8 * j)));
                    mcp_window_write(&m, off, (uint8_t)(w >> (8 * j)));
                }
            }
        } else if (k < 142) {                             /* (stage 6) a pointer's register */
            int a = 0x10 + (int)R(16);
            I();
            W(a, regs);
            mcp_vreg_write(&m, a, (uint8_t)regs);
        } else if (k < 147) {                             /* (stage 7) cells of this script's materials through the */
            I();                                          /*  window, where a pointer's region is */
            int p = (int)(m.p[1 + R(4)] * 4 + R(12) * 4 * m.cset[MCPC_STRIDE]) & 0x1FFFF, n = 4 * (1 + (int)R(6));
            for (int i = 0; i < n; i++) {
                int at = (p + i) & 0x1FFFF, b = cell_byte();
                if (i == 0 || !(at & 2047)) { W(0x00E, at >> 11); mcp_vreg_write(&m, 0x0E, (uint8_t)(at >> 11)); }
                W(0x800 + (at & 2047), b);
                mcp_window_write(&m, at & 2047, (uint8_t)b);
            }
        } else if (k < 150) {                             /* (stage 7) entries of the table: at one of this script's */
            I();                                          /*  places or anywhere, a few in a row; now and then one cut off */
            int at = R(2) ? (int)R(32768) : (int)((uint32_t)mats[R(3)] | (uint32_t)mats[R(3)] << 3 | (uint32_t)mats[R(3)] << 6
                                                  | (uint32_t)mats[R(3)] << 9 | R(8) << 12);
            ctptr(at);
            for (int n = 1 + (int)R(4); n > 0; n--) reg32(0x24, R(4) ? cell_entry() : rnd32());
            if (R(4) == 0) {
                int part = 1 + (int)R(3);
                for (int j = 0; j < part; j++) { W(0x24 + j, regs); mcp_vreg_write(&m, 0x24 + j, (uint8_t)regs); }
                const int how = (int)R(4);                /* (CTPTR written, or a byte of it: the next entry starts anew) */
                if (how < 2) {                            /* (then an entry at once, and read back) */
                    W(0x20 + how, regs); mcp_vreg_write(&m, 0x20 + how, (uint8_t)regs);
                    const int here = m.ctptr;
                    reg32(0x24, cell_entry());
                    ctptr(here);
                    for (int j = 0; j < 4; j++) Rd(0x24 + j, mcp_vreg_read(&m, 0x24 + j));
                }
                else if (how == 2) ctptr((int)R(32768));
                else for (int j = part; j < 4; j++) { W(0x24 + j, regs ^ j); mcp_vreg_write(&m, 0x24 + j, (uint8_t)(regs ^ j)); }
            }
        } else if (k < 152) {                             /* (stage 7) a material's record, or a byte of one */
            I();
            if (R(2)) reg32(0x40 + 4 * (int)R(8), cell_record());
            else { int a = 0x40 + (int)R(32); W(a, regs); mcp_vreg_write(&m, a, (uint8_t)regs); }
        } else if (k < 153) {                             /* (stage 7) the generator */
            I();
            reg32(0x28, R(8) ? rnd32() : 0);
        } else if (k < 154) {                             /* (stage 7) the table read at a place */
            I();
            ctptr(R(2) ? (int)R(32768) : (int)((uint32_t)mats[R(3)] | (uint32_t)mats[R(3)] << 3 | (uint32_t)mats[R(3)] << 6
                                               | (uint32_t)mats[R(3)] << 9 | R(8) << 12));
            for (int j = 0; j < 4; j++) Rd(0x24 + j, mcp_vreg_read(&m, 0x24 + j));
        } else {                                          /* (stage 7) the registers' whole width, read back; or a step */
            I();                                          /*  of the region MRESET leaves, 160 x 100; then small again */
            const int which = (int)R(5);                  /*  or any number of steps (0: 256) of a region of one word and a pair */
            if (which == 4) {                             /* or COUT's flags by themselves: MFLAGS cleared, two whole */
                const int d = (int)R(16), t = (d + 1 + (int)R(15)) & 15;      /*  numbers, a COUT of one at the other */
                const int32_t val = R(3) ? (int32_t)R(40) : R(2) ? 32 + (int32_t)R(400) : -(int32_t)(1 + R(9));
                before_cmd();
                W(0x105, 0);
                mcp_exec(&m, MCP_SETFLAGS, 0, 0);
                since_wait++;
                mem_now(12, d, (uint32_t)val);            /* FILD */
                mem_now(12, t, R(64));
                wide_now(MCPW_COUT, d << 4 | (int)(1 + R(4)), t << 4 | (int)R(3));
                I();
                Rd(0x105, m.mflags);
            } else if (which >= 2) {
                for (int d = 0; d < MCPC_NSET; d++) cset_now(d, (int)R(4096));
                I();
                for (int a = 0x30; a < 0x3A; a++) Rd(a, mcp_vreg_read(&m, a));
            } else if (which == 1) {
                const int shape = (int)R(8);              /* (and now and then a register at 0, which is 4,096) */
                if (shape == 0) { cset_now(MCPC_WORDS, 0); cset_now(MCPC_PAIRS, 1); cset_now(MCPC_STRIDE, 0); }
                else if (shape == 1) { cset_now(MCPC_WORDS, 1); cset_now(MCPC_PAIRS, 0); cset_now(MCPC_STRIDE, 2 + (int)R(3)); }
                else { cset_now(MCPC_WORDS, 1 + (int)R(2)); cset_now(MCPC_PAIRS, 1 + (int)R(2)); cset_now(MCPC_STRIDE, shape == 2 ? 0 : 6); }
                wide_now(MCPW_CSTEP, (int)((1 + R(4)) << 4 | R(4)), shape < 2 ? 1 : R(3) ? (int)R(256) : 0);
                I();
                for (int a = 0x28; a < 0x2E; a++) Rd(a, mcp_vreg_read(&m, a));
                Rd(0x106, m.mcond);
            } else {
                cset_now(MCPC_WORDS, 40); cset_now(MCPC_PAIRS, 50); cset_now(MCPC_STRIDE, 40);
                wide_now(MCPW_CSTEP, (int)((1 + R(4)) << 4 | R(4)), 1);
                I();
                for (int a = 0x2C; a < 0x2E; a++) Rd(a, mcp_vreg_read(&m, a));
                Rd(0x106, m.mcond);
            }
            cells7();
        }
        /* the stream's bytes, a few at a time, between the other paths' */
        for (int b = (int)R(7); b > 0 && sqn; b--) stream_byte();
        if (R(30) == 0) checkpoint();
    }
    while (sqn) stream_byte();
    checkpoint();
    printf("O\n");
    if (stage >= 1) printf("A\n");
    if (stage >= 1)
        fprintf(stderr, "mcpgen: %ld PRUN by the window (as many by the stream): %ld ended, %ld past the end, "
                "%ld MPLIMIT, %ld bad commands; %ld passes\n", nprun, nerr[0], nerr[1], nerr[2], nerr[4], npasses);
    return 0;
}

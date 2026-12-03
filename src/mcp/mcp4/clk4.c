/* clk4: the M65-MCP's reference model with the hardware's clocks, for MCP-4's
 * stage 0 (src/mcp/MCP4.md): programs that use the proposed commands are run
 * here on the host and their clocks counted, before any VHDL.
 *
 * WHAT a command does is the model's (../model/mcp_model.c, stage 6).
 * WHEN is this file's: the rules of mcp.vhdl's dispatch as REFERENCE.md 11
 * has them and as Xemu's mcp65_unit.c keeps them (commands in order, one a
 * clock, each in the first clock in which nothing it reads or writes still
 * has a result to come, the iterative unit is free and no sequence runs).
 * The clocks of MCP-3's commands are the hardware's as measured. The clocks
 * of MCP-4's are what src/vhdl/mcp.vhdl's stage 1 does by its design (below,
 * "MCP-4"); they are not yet measured on a board.
 *
 * Commands are taken to be in the queue when the unit wants them: no bus,
 * no overrun. Built as a shared library for stage0.py (ctypes). */
#include "../model/mcp_model.c"

#define LAT_SHORT   1
#define LAT_FMA     5
#define LAT_CONV    7
#define LAT_DIV     20
#define LAT_SPECIAL 5
#define LAT_ILD_ZERO 6
#define LAT_STORE   3
#define SEQ_VMOVE   7
#define SEQ_VARITH  11
#define SEQ_VDOT3   18
#define SEQ_VDOT4   23
#define SEQ_VCROSS  16
#define SEQ_VNORM3  66
#define SEQ_VNORM3_SPECIAL 36
#define SEQ_VNORM3_ITER_AT 17
#define SEQ_MXV     26
#define SEQ_MMUL    71
#define SEQ_VIN     7
#define SEQ_VIN_COLOUR 8
#define SEQ_VOUTC   6
#define SEQ_VPASS   2
#define JUMP_CLOCKS 2

/* MCP-4: as src/vhdl/mcp.vhdl does them (stage 1). A load: the address
 * registered in the clock of the dispatch, the block RAM's clock, its output
 * register's, the write into F: usable 4 clocks on, whatever the format. */
#define LAT_LOAD      4     /* EIN: Fd usable 4 clocks on */
#define LAT_LOAD_INT  4     /* (the integer formats' conversion is in the last of them) */
#define LAT_VINW      3     /* the vertex array's word */
#define LAT_PSET      1     /* a pointer set or moved: usable the next clock */
#define LAT_PGET      3     /* a pointer out of the vertex array */
#define LAT_PIDX      3     /* a pointer from a number: the stores' converter, then the add */
/* the cell unit (MCP4.md, "Stage 3"), as src/vhdl/mcp_cell.vhdl and mcp.vhdl do it: 4 clocks of
 * the memory's port for a word of each of a pair's two lines; 17 more for a step to start and for
 * its pipeline to run empty (a step with no block: 4 in all); 3 for a CSTEP itself. CIN: the
 * converter makes the place (2 clocks), then a load (4). COUT holds the unit: the place's and the
 * value's conversions, then the write (4 clocks in all), or the byte read first (6) */
#define CSTEP_CLOCKS  3
#define CSTEP_STEP    17
#define CSTEP_EMPTY   4
#define LAT_CIN       6
#define SEQ_COUT      4
#define SEQ_COUT_PART 6
#define LOAD_AFTER_STORE 3  /* loads share the stores' port: a load goes once the last store's two
                               clocks to its data are over, and reads after that store's write */

#define BIT(i)   (1U << ((i) & 15))
#define VMASK(i) (0xFU << (4 * ((i) & 3)))
#define ALL_F    0xFFFFU

static mcp_state mcp;
static uint64_t t_free, rdy_f[16], rdy_cond, rdy_mint, it_free, st_free, busy_end;
static uint64_t rdy_p[5], st_last, t_cin = ~(uint64_t)0 - 8;
static uint8_t landed_f[16];           /* this F register's value came from a memory: in the register itself from rdy_f on */
static int lat_load = LAT_LOAD;       /* k_lat(): to see what another register on the read path costs */
static uint64_t n_cmd, n_pass, n_load, n_store, n_iter, w_reg, w_iter, w_mem, n_cell;

static uint64_t max64(uint64_t a, uint64_t b) { return a > b ? a : b; }

struct cost_st {
    uint16_t need, wr;
    uint8_t settled, need_cond, need_mint, need_all, wr_cond, wr_mint, iter, lat, seq, store;
    uint8_t need_p, wr_p, lat_p, load;      /* MCP-4: pointers (bit k: Pk), a load */
    uint8_t lands;                          /* what it writes into F comes from a memory */
    uint32_t span;                          /* a CSTEP: the clocks it holds the unit */
    uint8_t cin, cout;
};

static void core_cost(struct cost_st *k, int cop, int d)
{
    switch (cop) {
    case MCP_FADD: case MCP_FSUB: case MCP_FSUBR: case MCP_FMUL:
        k->lat = LAT_FMA; break;
    case MCP_FDIV: case MCP_FDIVR: case MCP_FSQRT: case MCP_FRECIP:
        k->lat = LAT_DIV; k->iter = (uint8_t)(cop + 1); break;
    case MCP_FRINT: case MCP_FTRUNC: case MCP_ILD: case MCP_XLD:
    case MCP_FTOI: case MCP_FTOX: case MCP_FTOI16:
        k->lat = LAT_CONV; k->iter = (uint8_t)(cop + 1); break;
    default:
        k->lat = LAT_SHORT; break;
    }
    if (cop == MCP_FCMP || cop == MCP_FCLASS) k->need_cond = k->wr_cond = 1;
    else if (cop == MCP_FTOI || cop == MCP_FTOX || cop == MCP_FTOI16) k->need_mint = k->wr_mint = 1;
    else k->wr = BIT(d);
}

static void cost_of(struct cost_st *k, const mcp_cmd *c, int in_prog)
{
    const int d = (c->regs >> 4) & 15, s = c->regs & 15, t = (c->v >> 4) & 15, u = c->v & 15;
    memset(k, 0, sizeof *k);
    if (c->form == 0) {
        switch (c->op) {
        case MCP_SETCTRL: case MCP_PEND: case MCP_VNEXT: case MCP_VEND: break;
        case MCP_SETFLAGS: k->need_all = 1; break;
        case MCP_FXCHG: k->need = k->wr = BIT(d) | BIT(s); k->lat = LAT_SHORT; break;
        case MCP_PEXIT: k->need_cond = (uint8_t)in_prog; break;
        case MCP_VCLIP: k->need = VMASK(s); k->settled = 1; k->need_cond = k->wr_cond = 1; k->store = 1; break;
        case MCP_VPASS:
            if ((mcp.vfmt >> 3) & 3) { k->seq = (uint8_t)(SEQ_VPASS + ((mcp.vfmt >> 3) & 3)); k->store = 1; }
            break;
        case MCP_FCONST: k->need = BIT(d); core_cost(k, MCP_FCONST, d); break;
        default:
            if (c->op < MCP_SETCTRL) { k->need = BIT(d) | BIT(s); core_cost(k, c->op, d); }
            break;
        }
    } else if (c->form == 1) {
        static const uint8_t mem_core[14] = {
            MCP_FMOVE, MCP_FADD, MCP_FSUB, MCP_FSUBR, MCP_FMUL, MCP_FDIV, MCP_FDIVR, MCP_FCMP,
            MCP_FMIN, MCP_FMAX, MCP_FSQRT, MCP_FRECIP, MCP_ILD, MCP_XLD
        };
        const int m = c->op & 15;
        if (m < 14) { k->need = BIT(d); core_cost(k, mem_core[m], d); }
        else if (m == MCPM_PSET && d) {
            const int ps = (c->v >> 24) & 7;
            k->wr_p = (uint8_t)(d << 1);
            k->need_p = (uint8_t)((ps ? 1 << ps : 0) | k->wr_p);
            k->lat_p = LAT_PSET;
        }
    } else if (c->form == 2) {
        switch (c->op) {
        case MCPW_FADD3: case MCPW_FSUB3: case MCPW_FMUL3: case MCPW_FMA: case MCPW_FMS:
            k->need = BIT(d) | BIT(s) | BIT(t); core_cost(k, MCP_FADD, d); break;
        case MCPW_VMOVE: case MCPW_VADD: case MCPW_VSUB: case MCPW_VMUL: case MCPW_VSCALE:
        case MCPW_VDOT3: case MCPW_VDOT4: case MCPW_VCROSS: case MCPW_VNORM3:
        case MCPW_MXV: case MCPW_MTXV: {
            static const uint8_t clocks[9] = {
                SEQ_VMOVE, SEQ_VARITH, SEQ_VARITH, SEQ_VARITH, SEQ_VARITH,
                SEQ_VDOT3, SEQ_VDOT4, SEQ_VCROSS, SEQ_VNORM3
            };
            k->need = VMASK(s) | VMASK(t) | VMASK(d) | BIT(t) | BIT(d);
            k->seq = c->op >= MCPW_MXV ? SEQ_MXV : clocks[c->op - MCPW_VMOVE];
            k->wr = (c->op == MCPW_VDOT3 || c->op == MCPW_VDOT4) ? BIT(d) : VMASK(d);
            break;
        }
        case MCPW_MLOAD: k->need = ALL_F; k->settled = 1; break;
        case MCPW_MSTORE: k->need = k->wr = ALL_F; k->settled = 1; break;
        case MCPW_MMUL: k->need = ALL_F; k->seq = SEQ_MMUL; break;
        case MCPW_PSKIP: k->need_cond = (uint8_t)in_prog; break;
        case MCPW_PJUMP: k->need_cond = (uint8_t)(in_prog && d); break;    /* (PCNT, PLOOP: at once) */
        case MCPW_VIN:
            if (t <= 2 && mcp_vfmt_offset(mcp.vfmt, t) >= 0) {
                k->need = k->wr = VMASK(d);
                k->seq = t == 2 ? SEQ_VIN_COLOUR : SEQ_VIN;
            }
            break;
        case MCPW_VOUT:
            if (d <= 5 && !((d == 0 || d == 5) && (t & 1)) && u <= 4) {
                k->need = BIT(s); k->store = 1;
                k->need_p = (uint8_t)(u ? 1 << u : 0);
            }
            break;
        case MCPW_VOUTC:
            if (!(t & 1) && u <= 4) {
                k->need = VMASK(s); k->seq = SEQ_VOUTC; k->store = 1;
                k->need_p = (uint8_t)(u ? 1 << u : 0);
            }
            break;
        case MCPW_EIN:
            k->need = k->wr = BIT(d);
            k->need_p = (uint8_t)(2 << (u & 3));
            k->lat = (uint8_t)((u >> 2) < 2 ? lat_load : lat_load + LAT_LOAD_INT - LAT_LOAD);
            k->load = k->lands = 1;
            break;
        case MCPW_EOUT:
            k->need = BIT(d); k->store = 1;
            k->need_p = (uint8_t)(2 << (u & 3));
            break;
        case MCPW_PGET:
            if (d >= 1 && d <= 4) { k->need_p = k->wr_p = (uint8_t)(1 << d); k->lat_p = LAT_PGET; }
            break;
        case MCPW_PIDX:
            if (d >= 1 && d <= 4 && s <= 4) {
                k->need = BIT(t);
                k->wr_p = (uint8_t)(1 << d);
                k->need_p = (uint8_t)(k->wr_p | (s ? 1 << s : 0));
                k->lat_p = LAT_PIDX;
            }
            break;
        case MCPW_VINW:
            k->need = k->wr = BIT(d); k->lat = LAT_VINW; k->lands = 1;
            break;
        case MCPW_CSTEP:                    /* it waits for everything that is on its way, then holds the unit */
            if (d >= 1 && d <= 4 && !(s & 12)) {
                const int n = (int)(c->v & 255) ? (int)(c->v & 255) : 256;
                const uint32_t words = (uint32_t)cnum(mcp.cset[MCPC_WORDS]), pairs = (uint32_t)cnum(mcp.cset[MCPC_PAIRS]);
                k->need_all = 1; k->need_p = (uint8_t)(1 << d); k->wr_cond = 1;
                k->span = CSTEP_CLOCKS;
                for (int i = 0; i < n; i++) {
                    const uint32_t cut = (uint32_t)((s ^ i) & 1);
                    k->span += pairs - cut ? 4 * words * (pairs - cut) + CSTEP_STEP : CSTEP_EMPTY;
                }
            }
            break;
        case MCPW_CIN:
            if (s >= 1 && s <= 4 && u <= 2) {     /* (its read goes out two clocks on: no store is in its way) */
                k->need = BIT(d) | BIT(t); k->wr = BIT(d);
                k->need_p = (uint8_t)(1 << s);
                k->lat = LAT_CIN; k->lands = k->cin = 1;
            }
            break;
        case MCPW_COUT:                     /* it holds the unit until its write goes out */
            if (s >= 1 && s <= 4 && u <= 2) {
                k->need = BIT(d) | BIT(t); k->store = k->cout = 1;
                k->need_p = (uint8_t)(1 << s);
                k->seq = u == 1 ? SEQ_COUT : SEQ_COUT_PART;
            }
            break;
        default: break;
        }
    }
}

static int is_nan32(uint32_t v) { return (v & 0x7F800000U) == 0x7F800000U && (v & 0x007FFFFFU); }
static int is_zero(uint32_t v) { return !(v & 0x7FFFFFFFU); }
static int is_special(uint32_t v) { return (v & 0x7F800000U) == 0x7F800000U || is_zero(v); }

static int iter_clocks(int cop, uint32_t a, uint32_t b)
{
    switch (cop) {
    case MCP_FDIV: case MCP_FDIVR: return is_special(a) || is_special(b) ? LAT_SPECIAL : LAT_DIV;
    case MCP_FRECIP: return is_special(b) ? LAT_SPECIAL : LAT_DIV;
    case MCP_FSQRT: return is_special(b) || (b >> 31) ? LAT_SPECIAL : LAT_DIV;
    case MCP_FRINT: case MCP_FTRUNC: return is_special(b) || ((b >> 23) & 0xFF) >= 150 ? LAT_SPECIAL : LAT_CONV;
    case MCP_FTOI: case MCP_FTOX: case MCP_FTOI16: return is_nan32(b) || is_zero(b) ? LAT_SPECIAL : LAT_CONV;
    default: return b ? LAT_CONV : LAT_ILD_ZERO;
    }
}

static int vnorm3_clocks(const uint32_t *v)
{
    const int rm = mcp.mctrl & 3;
    uint8_t fl = 0;
    uint32_t n = mcp_core(MCP_FMUL, v[0], v[0], rm).r;
    n = mcp_fma(v[1], v[1], n, rm, &fl);
    n = mcp_fma(v[2], v[2], n, rm, &fl);
    return is_special(n) ? SEQ_VNORM3_SPECIAL : SEQ_VNORM3;
}

/* the first clock from t on in which the command can go; what made it wait is counted */
static uint64_t clock_for(const struct cost_st *k, uint64_t t)
{
    uint64_t t0 = t, a = t;
    uint16_t need = k->need_all ? ALL_F : k->need;
    for (int r = 0; need; r++, need >>= 1)
        if (need & 1) a = max64(a, rdy_f[r] + (k->settled && !landed_f[r]));
    if (k->need_cond || k->need_all) a = max64(a, rdy_cond);
    if (k->need_mint || k->need_all) a = max64(a, rdy_mint);
    if (k->need_all) a = max64(a, st_free);
    for (int p = 1; p <= 4; p++)
        if (k->need_p >> p & 1) a = max64(a, rdy_p[p]);
    w_reg += a - t0;
    t = a;
    if (k->iter && it_free > t) { w_iter += it_free - t; t = it_free; }
    if (k->load && st_last + LOAD_AFTER_STORE > t) { w_mem += st_last + LOAD_AFTER_STORE - t; t = st_last + LOAD_AFTER_STORE; }
    if (k->load && t == t_cin + 2) { w_mem++; t++; }       /* (a CIN's read goes out in that clock) */
    return t;
}

static int dispatch(struct cost_st *k, const mcp_cmd *c, int in_prog, uint64_t t)
{
    if (k->iter) {
        k->lat = (uint8_t)iter_clocks(k->iter - 1, mcp.f[(c->regs >> 4) & 15], c->form == 1 ? c->v : mcp.f[c->regs & 15]);
        n_iter++;
    } else if (c->form == 2 && c->op == MCPW_VNORM3) {
        k->seq = (uint8_t)vnorm3_clocks(&mcp.f[4 * (c->regs & 3)]);
        if (it_free > t + SEQ_VNORM3_ITER_AT) k->seq += (uint8_t)(it_free - (t + SEQ_VNORM3_ITER_AT));
    }
    const uint64_t in = t + (k->span ? k->span - 1 : k->seq && !k->cout ? k->seq - 1 : k->lat);
    if (k->cin) { t_cin = t; n_load++; }
    uint16_t wr = k->wr;
    for (int r = 0; wr; r++, wr >>= 1)
        if (wr & 1) { rdy_f[r] = in; landed_f[r] = k->lands; }
    if (k->wr_cond) rdy_cond = in;
    if (k->wr_mint) rdy_mint = in;
    for (int p = 1; p <= 4; p++)
        if (k->wr_p >> p & 1) rdy_p[p] = t + k->lat_p;
    if (k->iter) it_free = t + k->lat;
    t_free = t + (k->span ? k->span : k->seq ? k->seq : 1);
    busy_end = max64(busy_end, in + !k->lands);
    if (k->span) { st_free = max64(st_free, t_free); st_last = max64(st_last, in - 2); n_cell += k->span; }
    if (k->store) {
        const uint64_t last = k->cout ? t_free - 3 : k->seq ? t_free - 2 : t;
        st_free = max64(st_free, last + LAT_STORE);
        busy_end = max64(busy_end, last + LAT_STORE + 1);
        st_last = max64(st_last, last);
        n_store++;
    }
    if (k->load) n_load++;
    n_cmd++;
    return exec_cmd(&mcp, c, in_prog);
}

/* PRUN, to its end */
static void run(uint32_t v, uint64_t t)
{
    struct cost_st k;
    unsigned start = v & 511, pc = start;
    uint32_t total = (v >> 16) ? (v >> 16) : 65536, done = 0, executed = 0, limit = mcp.mplimit & 0xFFFFFF;
    int code = 0;
    mcp.mperr = 0;
    t_free = t + JUMP_CLOCKS;
    for (;;) {
        t = t_free;
        if (limit && executed == limit) { code = MCP_ERR_LIMIT; break; }
        const mcp_cmd *c = &mcp.prog[pc];
        cost_of(&k, c, 1);
        t = clock_for(&k, t);
        executed++;
        const int r = dispatch(&k, c, 1, t);
        if (r == X_BAD) { code = MCP_ERR_BADOP; break; }
        if (r == X_EXIT) break;
        if (r == X_END) {
            n_pass++;
            if (++done == total) break;
            pc = start;
            t_free = t + JUMP_CLOCKS;
        } else if (r >= X_JUMP) {
            pc = (unsigned)(r - X_JUMP);
            t_free = t + JUMP_CLOCKS;
        } else if (r >= X_SKIP) {
            pc += (unsigned)(r - X_SKIP + 1);
            if (pc > 511) { code = MCP_ERR_END; break; }
            t_free = t + JUMP_CLOCKS;
        } else if (++pc > 511) { code = MCP_ERR_END; break; }
    }
    mcp.mpcnt = (uint16_t)done;
    if (code) { mcp.mperr = (uint8_t)code; mcp.sticky |= 0x20; }
    t_free = max64(t_free, t + 1);
    busy_end = max64(busy_end, t + 1);
}

/* ---- for stage0.py ---- */

void k_reset(int sbits)
{
    mcp.stage = 7;
    mcp.sbits = sbits;
    mcp_reset(&mcp);
    memset(rdy_f, 0, sizeof rdy_f);
    memset(rdy_p, 0, sizeof rdy_p);
    memset(landed_f, 0, sizeof landed_f);
    rdy_cond = rdy_mint = it_free = st_free = busy_end = st_last = 0;
    t_cin = ~(uint64_t)0 - 8;
    t_free = 1;
    n_cmd = n_pass = n_load = n_store = n_iter = w_reg = w_iter = w_mem = n_cell = 0;
}

void k_lat(int load) { lat_load = load; }
uint8_t *k_smem(void) { return mcp.vout; }
uint8_t *k_vin(void) { return mcp.vin; }
uint32_t *k_freg(void) { return mcp.f; }
uint32_t *k_ptr(void) { return mcp.p; }

void k_prog(int at, int form, int op, int regs, uint32_t v)
{
    mcp_cmd c = { (uint8_t)form, (uint8_t)op, (uint8_t)regs, v };
    mcp.prog[at & 511] = c;
}

void k_vreg(int off, int v) { mcp_vreg_write(&mcp, off, (uint8_t)v); }

/* a command from the queue: it goes in the first clock it can, a PRUN runs to its end */
void k_cmd(int form, int op, int regs, uint32_t v)
{
    mcp_cmd c = { (uint8_t)form, (uint8_t)op, (uint8_t)regs, v };
    if (form == 1 && (op & 15) == MCPM_PRUN) { n_cmd++; run(v, t_free); return; }
    struct cost_st k;
    cost_of(&k, &c, 0);
    dispatch(&k, &c, 0, clock_for(&k, t_free));
}

/* the first clock in which the unit is idle */
uint64_t k_clock(void) { return max64(t_free, busy_end); }

/* commands, passes, loads, stores, iterative operations; clocks waited for a
 * register (or MCOND, a pointer), for the iterative unit, for the memory's port */
void k_stat(uint64_t *o)
{
    o[0] = n_cmd; o[1] = n_pass; o[2] = n_load; o[3] = n_store; o[4] = n_iter;
    o[5] = w_reg; o[6] = w_iter; o[7] = w_mem;
}

/* the cell unit: its table, its materials' records, a register of its page read; the clocks its steps took */
uint32_t *k_ctab(void) { return mcp.ctab; }
uint32_t *k_cattr(void) { return mcp.cattr; }
int k_vread(int off) { return mcp_vreg_read(&mcp, off); }
int k_mcond(void) { return mcp.mcond; }
uint64_t k_cell(void) { return n_cell; }

int k_status(void) { return mcp.sticky | (mcp.mflags & 0x1F ? 0x80 : 0); }
int k_mperr(void) { return mcp.mperr; }
int k_mpcnt(void) { return mcp.mpcnt; }
int k_mflags(void) { return mcp.mflags; }

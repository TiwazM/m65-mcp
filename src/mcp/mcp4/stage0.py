"""MCP-4 stage 0 (src/mcp/MCP4.md): what the three workloads share.

- the commands as Python functions, and Prog, a program being written
- Unit: the reference model with the hardware's clocks (clk4.c), through ctypes
- png(): a picture out of a numpy array

The workloads: particles.py, cells.py, smoke.py. `build()` compiles clk4.c
against the model and SoftFloat (src/mcp/sim/fetch.sh once, before)."""
import ctypes, os, site, struct, subprocess, sys, zlib

try:
    import numpy as np
except ImportError:                      # python3 -I: the user's packages are not on the path
    site.addsitedir(site.getusersitepackages())
    import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
CLOCK = 40.5e6                           # the unit's clock, Hz


def build():
    os.makedirs(OUT, exist_ok=True)
    sf = os.path.join(HERE, "..", "ext", "berkeley-softfloat-3")
    lib = os.path.join(sf, "build", "Linux-ARM-VFPv2-GCC", "softfloat.a")
    if not os.path.exists(lib):
        sys.exit("run src/mcp/sim/fetch.sh first")
    so = os.path.join(OUT, "libclk4.so")
    srcs = [os.path.join(HERE, "clk4.c"), os.path.join(HERE, "..", "model", "mcp_model.c"),
            os.path.join(HERE, "..", "model", "mcp_model.h")]
    if not os.path.exists(so) or any(os.path.getmtime(f) > os.path.getmtime(so) for f in srcs):
        subprocess.run(["cc", "-std=gnu99", "-O2", "-Wall", "-shared", "-fPIC",
                        "-I" + os.path.join(sf, "source", "include"), "-I" + os.path.join(HERE, "..", "model"),
                        "-o", so, srcs[0], lib], check=True)
    return so


def f32(x):
    """x as FP32's bits"""
    return struct.unpack("<I", struct.pack("<f", x))[0]


# ---- commands: (form, op, regs, v) ----

R = dict(FMOVE=0, FADD=1, FSUB=2, FSUBR=3, FMUL=4, FDIV=5, FDIVR=6, FCMP=7, FMIN=8, FMAX=9, FSQRT=10,
         FABS=11, FNEG=12, FRINT=13, FTRUNC=14, FRECIP=0x13, FXCHG=0x14, FCONST=0x15)
M = dict(FMOVE=0, FADD=1, FSUB=2, FSUBR=3, FMUL=4, FDIV=5, FDIVR=6, FCMP=7, FMIN=8, FMAX=9, FSQRT=10,
         FRECIP=11, FILD=12, FXLD=13)
LESS, EQUAL, GREATER = 1, 2, 4           # MCOND after FCMP Fd, Fs: Fd < Fs, =, >
FP32, HALF, S12_4, U16 = 0, 1, 2, 3      # EIN's formats
V_FP32, V_HALF, V_S12_4, V_U16, V_S16, V_S16_16 = range(6)   # VOUT's


def reg(name, d, s): return (0, R[name], d << 4 | s, 0)
def mem(name, d, x): return (1, 0x80 | M[name], d << 4, f32(x))
def memraw(name, d, v): return (1, 0x80 | M[name], d << 4, v)
def wide(op, d, s, t, u=0): return (2, op, d << 4 | s, t << 4 | u)
def add3(d, s, t): return wide(0x00, d, s, t)
def sub3(d, s, t): return wide(0x01, d, s, t)
def mul3(d, s, t): return wide(0x02, d, s, t)
def fma(d, s, t): return wide(0x03, d, s, t)       # Fd = Fs x Ft + Fd
def fms(d, s, t): return wide(0x04, d, s, t)       # Fd = Fd - Fs x Ft
def setctrl(mode): return (0, 0x16, mode, 0)
def pexit(mask): return (0, 0x18, mask, 0)
def pend(): return (0, 0x19, 0, 0)
def vnext(): return (0, 0x1A, 0, 0)
def vend(): return (0, 0x1E, 0, 0)
def pskip(mask, n): return (2, 0x28, mask, n << 4)
def prun(start, passes): return (1, 0x8E, 0, (passes & 0xFFFF) << 16 | start)


def vout(s, fmt, byte, p=0):
    """Fs in VOUT's format fmt to byte `byte` of the entry (p 0) or from the word Pp points at"""
    assert byte % 2 == 0 and byte < 32
    return wide(0x26, fmt, s, byte // 2, p)


def voutc(vs, byte, p=0):
    """Vs's four components as bytes"""
    return wide(0x27, 0, vs, byte // 2, p)


def ein(d, p, off=0, fmt=FP32):
    """Fd = the value `off` places (of the format's size) from the word Pp points at"""
    assert 1 <= p <= 4 and 0 <= off < 256
    return wide(0x29, d, off >> 4, off & 15, fmt << 2 | (p - 1))


def eout(s, p, off=0, fmt=FP32):
    """Fs to `off` places (of the format's size) from the word Pp points at"""
    assert 1 <= p <= 4 and 0 <= off < 256
    return wide(0x2D, s, off >> 4, off & 15, fmt << 2 | (p - 1))


def pset(ps, n=0, src=0, rel=False):
    """the pointers ps (a number or a tuple) = n, or = Psrc + n, or move on by n (rel)"""
    mask = sum(1 << (p - 1) for p in (ps if isinstance(ps, tuple) else (ps,)))
    return (1, 0x8F, mask << 4, (n & 0xFFFFFF) | src << 24 | (0x80000000 if rel else 0))


def lset(at, fmt=None):
    """the list: VINIDX = at and VFMT = fmt; or (no fmt) VINIDX moves on by at"""
    return (1, 0x8F, 0, (at & 0xFFFF) | 0x80000000) if fmt is None else (1, 0x8F, 0, at | fmt << 16)


def pcnt(c, n): return wide(0x2E, c, n >> 8 & 15, n >> 4 & 15, n & 15)      # Cc = and starts from n (0: 4,096)
def pget(p, byte): return wide(0x2A, p, 0, byte // 2)          # Pp = the u16 at `byte` of the record
def pidx(p, src, t): return wide(0x2B, p, src, t)              # Pp = Psrc + int(Ft)
def vinw(d, word): return wide(0x2C, d, 0, word)               # Fd = the record's word, as it is


# the cell unit (MCP4.md, "Stage 3")
CWORDS, CPAIRS, CSTRIDE, CSEL, CRATE = range(5)                 # CSET's registers
COIN, RARE, CUT, FLAG = range(4)                                # CSEL: what an address bit is
MATERIAL, BYTE, GRAIN = range(3)                                # CIN's and COUT's part of a cell
KEEP, LESS1, MORE1 = range(3)                                   # a material's record: what a step does
BORN_SAME, BORN_K, BORN_RANDOM = range(3)                       # and what a cell that becomes it gets


def cstep(p, n=1, cut=0, flag=0):
    """n steps of the region at the word Pp: the first with this cut, then in turn"""
    assert 1 <= p <= 4 and 1 <= n <= 256
    return wide(0x31, p, cut | flag << 1, n >> 4 & 15, n & 15)


def cset(reg, n): return wide(0x32, reg, n >> 8 & 15, n >> 4 & 15, n & 15)
def csel(b12, b13, b14): return cset(CSEL, b12 | b13 << 2 | b14 << 4)
def crate(n12, n13, n14): return cset(CRATE, n12 | n13 << 4 | n14 << 8)
def cin(d, p, t, part=MATERIAL): return wide(0x33, d, p, t, part)     # Fd = the cell int(Ft) bytes from Pp
def cout(s, p, t, part=MATERIAL): return wide(0x34, s, p, t, part)    # that cell = Fs


def crecord(born=BORN_SAME, k=0, quiet=KEEP, event=KEEP, low=None, high=None, me=0):
    """a material's record (me: its own number, what it becomes where nothing is said)"""
    return k | born << 5 | quiet << 8 | event << 10 | (me if low is None else low) << 12 | (me if high is None else high) << 16


class Prog(list):
    """A program: a list of commands. `skip(mask)` puts a PSKIP whose count
    `land()` fills in. `label(name)` names the next entry; `loop(c, name)` is a
    PLOOP back to it and `jump(mask, name)` a PJUMP (mask 0: always): Unit.load
    puts the entries' numbers in."""
    def __init__(self):
        super().__init__()
        self.open = []
        self.labels = {}

    def label(self, name):
        self.labels[name] = len(self)

    def loop(self, c, name):
        self.append(("PLOOP", c, name))

    def jump(self, mask, name):
        self.append(("PJUMP", mask, name))

    def __call__(self, *cmds):
        self.extend(cmds)
        return self

    def skip(self, mask):
        self.open.append(len(self))
        self.append(pskip(mask, 0))

    def land(self):
        at = self.open.pop()
        n = len(self) - at - 1
        assert n <= 15, "a PSKIP reaches 15 commands, not %d" % n
        self[at] = pskip(self[at][2], n)


class Unit:
    """The model with clocks. smem and vin are numpy views of its memories."""
    def __init__(self, sbits=15):
        k = self.k = ctypes.CDLL(build())
        k.k_lat(int(os.environ.get("MCP4_LAT_LOAD", "4")))    # a load's clocks: 4 assumed
        k.k_clock.restype = ctypes.c_uint64
        k.k_cmd.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
        k.k_prog.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
        for name in ("k_smem", "k_vin"):
            getattr(k, name).restype = ctypes.POINTER(ctypes.c_uint8)
        for name in ("k_freg", "k_ptr", "k_ctab", "k_cattr"):
            getattr(k, name).restype = ctypes.POINTER(ctypes.c_uint32)
        k.k_cell.restype = ctypes.c_uint64
        k.k_reset(sbits)
        self.size = 1 << sbits
        self.smem = np.ctypeslib.as_array(k.k_smem(), shape=(1 << 18,))
        self.vin = np.ctypeslib.as_array(k.k_vin(), shape=(16384,))
        self.f = np.ctypeslib.as_array(k.k_freg(), shape=(16,))
        self.p = np.ctypeslib.as_array(k.k_ptr(), shape=(5,))
        self.ctab = np.ctypeslib.as_array(k.k_ctab(), shape=(32768,))       # (the model's own: a look at it)
        self.cattr = np.ctypeslib.as_array(k.k_cattr(), shape=(8,))
        self.smem[:] = 0
        self.vin[:] = 0
        self.at = 0
        self.queued = 0                  # commands that came through the queue
        self.clocks = {}                 # by name: clocks, as time() counts them
        self.count = {}

    def load(self, prog):
        """the program into the program memory after the last one: its first entry"""
        assert not prog.open
        start = self.at
        assert start + len(prog) <= 512, "program memory full: %d entries wanted" % (start + len(prog))
        for i, c in enumerate(prog):
            if isinstance(c[0], str):                # a PLOOP or a PJUMP to a label
                e = start + prog.labels[c[2]]
                c = wide(0x2F if c[0] == "PLOOP" else 0x30, c[1], e >> 8, e >> 4 & 15, e & 15)
            self.k.k_prog(start + i, *c)
        self.at += len(prog)
        return start

    def cmd(self, *cmds):
        self.queued += len(cmds)
        for c in cmds:
            self.k.k_cmd(*c)

    def clock(self):
        return self.k.k_clock()

    def time(self, name, *cmds, n=1):
        """the commands, their clocks added to `name` (n: how many things they did)"""
        t = self.clock()
        self.cmd(*cmds)
        self.clocks[name] = self.clocks.get(name, 0) + self.clock() - t
        self.count[name] = self.count.get(name, 0) + n

    def reg32(self, off, v):
        for i in range(4):
            self.k.k_vreg(off + i, v >> (8 * i) & 255)

    def table(self, entries, at=0):
        """the cell unit's table through CTPTR and CTDATA, as software loads it"""
        self.k.k_vreg(0x20, at & 255); self.k.k_vreg(0x21, at >> 8)
        for e in entries:
            self.reg32(0x24, int(e))

    def records(self, recs):
        """the materials' records, 0 to 7"""
        for m, r in enumerate(recs):
            self.reg32(0x40 + 4 * m, r)

    def seed(self, v): self.reg32(0x28, v)
    def cell(self, off, n=1): return sum(self.k.k_vread(off + i) << (8 * i) for i in range(n))
    def changed(self): return self.cell(0x2C, 2)
    def generator(self): return self.cell(0x28, 4)

    def vfmt(self, fmt): self.k.k_vreg(8, fmt)
    def vinidx(self, a): self.k.k_vreg(6, a & 255); self.k.k_vreg(7, a >> 8)
    def vtxidx(self, n): self.k.k_vreg(12, n & 255); self.k.k_vreg(13, n >> 8)

    def stat(self):
        o = (ctypes.c_uint64 * 8)()
        self.k.k_stat(o)
        return dict(zip(("commands", "passes", "loads", "stores", "iterative", "wait_reg", "wait_iter", "wait_mem"), o))

    def ok(self):
        """no bad command, no aborted program, no invalid operation"""
        assert not self.k.k_status() & 0x28, "MSTATUS %02x MPERR %d" % (self.k.k_status(), self.k.k_mperr())
        assert not self.k.k_mflags() & 1, "an invalid operation (a NaN made)"

    def words(self, at, n):
        """n FP32 of the state memory from byte `at`, as a float32 view"""
        return self.smem[at:at + 4 * n].view("<f4")


def png(path, rgb):
    """rgb: (h, w, 3) uint8"""
    h, w, _ = rgb.shape
    raw = b"".join(b"\0" + rgb[y].tobytes() for y in range(h))

    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def ms(clocks):
    return clocks / CLOCK * 1e3

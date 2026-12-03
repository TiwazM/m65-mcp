"""run: builds the HUMBUG demo and runs it in Xemu, from its disk; or on a MEGA65.

    python3 -I src/mcp/demo/humbug/run.py [build | xemu | board | show]

build: out/humbug.d81 (humbug.py's data, humbug.asm, the disk). On a MEGA65
with a 512 KB core that has MCP-4's cell unit: copy it to the SD card,
MOUNT "HUMBUG.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with the
cell unit and 512 KB ($XEMU, or ~/Documents/GitHub/xemu-mcp's; -ram512;
$XEMU_ARGS: more options, "-videostd 1" for NTSC). It stops the demo after
a few numbers of frames and compares, byte for byte, with the same frames
on the host (humbug.py's Host: the MCP's model, and the 45GS02's part done
in Python): the grid and the particles in the state memory, and the frame
buffer. Then it lets the demo run and prints the frames a second and a
frame's work. Screenshots in out/. $HUMBUG_STOPS: other numbers of frames.

board: the comparison and the timing on a MEGA65 over m65rs's link. The
machine must be at BASIC's READY on a 512 KB core with MCP-4's cell unit:
this loads no core, and stops if it finds another. The demo's files go
into the memory over the link (no disk, nothing written to the SD card),
and at the end ESC leaves the demo for BASIC. $HUMBUG_KEEP: it is left
running.

show: the same way onto the MEGA65, and left running there (ESC leaves it).
Needs ACME, m65rs (MEGA65 Studio), and what humbug.py needs.
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(HERE, "out")
M65RS = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
XEMU = os.environ.get("XEMU", os.path.expanduser("~/Documents/GitHub/xemu-mcp/build/bin/xmega65.native"))
SOCK, PIDFILE = "/tmp/humbug-xemu.sock", "/tmp/humbug-xemu.pid"
LINK = ["-l", SOCK]                             # m65rs's connection: Xemu's socket; on a board, its own choice
STOPS = (120, 262, 330, 420, 520, 596, 625, 660, 760, 1000, 1460)   # frames done: the creature comes, the candle in the
                                                #   air, the tree alight, its needles gone, the burnt tree standing,
                                                #   the last needles swept, falling, down, lying, the banner, again
if os.environ.get("HUMBUG_STOPS"):
    STOPS = tuple(int(v) for v in os.environ["HUMBUG_STOPS"].split(","))
FB = (0x60000, 0x70000)
FILES = (("humbug.ta1", 0x40000), ("humbug.ta2", 0x50000), ("humbug.bg", 0x40000), ("humbug.art", 0x50000))


def run(*args, **kw):
    p = subprocess.run(list(args), capture_output=True, text=True, **kw)
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, args[0], p.stdout, p.stderr)
    return p.stdout


def m65(*args):
    return run(M65RS, *LINK, *args)


def peek(addr):
    a = addr if isinstance(addr, str) else f"{addr:x}"
    return int(m65("peek", a).split("$")[-1].split()[0], 16)


def mem(addr, n):
    f = os.path.join(OUT, "mem.bin")
    m65("save", f"{addr:x}", f"{addr + n:x}", f)
    return open(f, "rb").read()


def build():
    os.makedirs(OUT, exist_ok=True)
    print(run(sys.executable, os.path.join(HERE, "humbug.py"), OUT).strip())
    inc = ["-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"), "-I", OUT]
    run("acme", "-f", "cbm", *inc, "--vicelabels", os.path.join(OUT, "humbug.lbl"), "-o", os.path.join(OUT, "humbug.prg"),
        os.path.join(HERE, "humbug.asm"))
    run("acme", "-f", "cbm", *inc, "-o", os.path.join(OUT, "humbug.tld"), os.path.join(HERE, "loader.asm"))
    run("acme", "-f", "cbm", *inc, "-DSTUB=1", "-o", os.path.join(OUT, "tloader.prg"), os.path.join(HERE, "loader.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "humbug.d81"),
        "HUMBUG", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "humbug.prg") + "=HUMBUG",
        *[os.path.join(OUT, n) + "=" + n.upper() for n in ("humbug.ta1", "humbug.ta2", "humbug.tld", "humbug.bg", "humbug.art")])
    print(f"built {os.path.join(OUT, 'humbug.d81')}")


def stop():
    try:
        os.kill(int(open(PIDFILE).read()), 15)
    except (OSError, ValueError):
        pass
    for f in (PIDFILE, SOCK):
        if os.path.exists(f):
            os.remove(f)


def start():
    if not os.path.exists(XEMU):
        sys.exit(f"no Xemu at {XEMU}: build the mcp branch (make in targets/mega65) or set XEMU")
    stop()
    time.sleep(0.3)
    p = subprocess.Popen([XEMU, "-headless", "-besure", "-fastboot", "-uartmon", SOCK, "-ram512", "-8",
                          os.path.join(OUT, "humbug.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/humbug-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def frames():
    return peek(0x345) | peek(0x346) << 8


def wait_started():
    t0 = time.time()
    while not (peek("ffd3054") & 0x04 and frames() > 2):
        if time.time() - t0 > 240:
            print(m65("screenshot", "--plain"))
            sys.exit("the demo did not start within 240 s")
        time.sleep(0.5)


def stop_at(at, wait=180):
    """the demo stopped when `at` frames are done: the grid and the particles are at DUMP then"""
    m65("poke", "360", f"{at & 255:02x}", f"{at >> 8:02x}")
    m65("poke", "362", "00")
    t0 = time.time()
    while peek(0x362) != 1:
        if time.time() - t0 > wait:
            sys.exit(f"the demo did not stop at frame {at} (it is at {frames()})")
        time.sleep(0.2)


def compare(hb, shots):
    """the demo, running since a moment, stopped at STOPS' frames and compared with the host's
    run; it is left stopped at the last. Returns how many stops differed, and the host"""
    stops = list(STOPS)
    lead = frames() + 90
    if stops[0] < lead:
        stops = [lead] + [s for s in stops if s > lead + 20]
        print(f"the demo is at frame {lead - 90} already: the first stop is at {lead}")
    host = hb.Host()
    bad = 0
    for at in stops:
        stop_at(at)
        while host.frames < at:
            host.frame()
        want = bytes(host.mem.reshape(-1)) + bytes(host.pix.reshape(-1))
        got = mem(hb.DUMP_AT, hb.BANKS * 2048 + 32 * hb.N)
        shown = peek(0x365) | peek(0x366) << 8
        fb = hb.compose(host, host.shown)
        fb_want = hb.fb_bytes(fb)
        fb_got = mem(FB[peek(0x36a)], 64000)
        cut = hb.BANKS * 2048
        d = sum(x != y for x, y in zip(got[:cut], want[:cut]))
        dp = sum(x != y for x, y in zip(got[cut:], want[cut:]))
        df = sum(x != y for x, y in zip(fb_got, fb_want))
        ok = shown == host.t
        snd = (peek(0x370) | peek(0x371) << 8, peek(0x372) | peek(0x373) << 8, peek(0x374), peek(0x375) | peek(0x376) << 8,
               peek(0x377))
        hs = host.sound
        snd_want = (hs.tings, hs.cracks, hs.fire, hs.events, hs.rnd)
        bad += bool(d or dp or df or not ok or snd != snd_want)
        g = host.grid() & 7
        say = lambda n: "the same" if not n else f"{n} BYTES DIFFER"
        print(f"after {at} frames (the show's frame {shown}" + ("" if ok else f", NOT {host.t}") + f"): the grid {say(d)}; "
              f"the particles {say(dp)}; the frame buffer {say(df)}; needles {int((g == hb.NEEDLE).sum())}, "
              f"wood {int((g == hb.WOOD).sum())}, glowing {int((g == hb.HOT).sum())}, fire {int((g == hb.FIRE).sum())}, "
              f"smoke {int((g == hb.SMOKE).sum())}, ash {int((g == hb.ASH).sum())}; the sound "
              + (f"the same ({snd[0]} tings, {snd[1]} crackles, the fire at {snd[2]}, {snd[3]} events)" if snd == snd_want
                 else f"DIFFERS: {snd}, the host {snd_want}"))
        if d or dp or df:
            for name, a, b in (("state", got, want), ("fb", fb_got, fb_want)):
                open(os.path.join(OUT, f"bad_{at}_{name}_there.bin"), "wb").write(a)
                open(os.path.join(OUT, f"bad_{at}_{name}_host.bin"), "wb").write(b)
        if shots:
            hb.png(os.path.join(OUT, f"humbug_{at}.png"), hb.A.PAL[fb].repeat(2, 0).repeat(2, 1))
            m65("screenshot", "-p", os.path.join(OUT, f"humbug_{at}_screen.png"))
    return bad, host, len(stops)


def measure(host):
    """the demo, stopped: let go, and by itself for a while with nothing touching the machine"""
    ntsc = peek("ffd306f") & 0x80
    hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728            # the CIAs' clock
    at = frames()
    m65("poke", "35c", "00", "00")                                 # the longest frame's work: from here, while it stands
    n = 1360 if ntsc else 1300                                     # a whole show
    m65("poke", "360", f"{(at + n) & 255:02x}", f"{(at + n) >> 8:02x}")
    t0 = time.time()
    m65("poke", "362", "00")
    time.sleep(n / (60 if ntsc else 50) * 0.98)
    while peek(0x362) != 1:
        if time.time() - t0 > 120:
            sys.exit("the demo did not run on")
        time.sleep(0.05)
    secs = time.time() - t0
    last, worst = peek(0x35a) | peek(0x35b) << 8, peek(0x35c) | peek(0x35d) << 8
    c = peek(0x347)
    m65("poke", "360", "00", "00")                                 # (and on: it stands at a stop, where it reads no key)
    m65("poke", "362", "00")
    print(f"running: {n} frames in {secs:.1f} s by the host's clock, {n / secs:.1f} frames a second "
          f"({'NTSC' if ntsc else 'PAL'}: a refresh is {1e3 / (59.94 if ntsc else 50.12):.2f} ms)")
    print(f"a frame's work (the MCP's steps, the room, the cells and the pictures to the screen): {last / hz * 1e3:.2f} ms "
          f"the last, {worst / hz * 1e3:.2f} ms the longest over a whole show; of it the MCP's steps "
          f"{host.clocks / host.frames / 40.5e3:.3f} ms by the model")
    print("the MCP: no command dropped, no bad opcode, no program aborted" if c == 0
          else f"THE MCP COMPLAINED: MSTATUS bits ${c:02X}")


def leave():
    m65("poke", "ffd3615", "47")                # ESC, on the virtual keyboard
    time.sleep(0.3)
    m65("poke", "ffd3615", "7f")
    time.sleep(9)
    m65("poke", "7fffc", "00")                  # (the mark for the disk's loader: there is no disk)
    for _ in range(4):                          # (a board's SD card may boot its own menu: "/" leaves that for BASIC)
        if ready():
            break
        if "EXIT TO BASIC" in m65("screenshot", "--plain"):
            m65("type", "/")
        time.sleep(3)


def ready():
    lines = [l.strip() for l in m65("screenshot", "--plain").splitlines() if l.strip()]
    return bool(lines) and lines[-1] == "READY."


def xemu():
    sys.path.insert(0, HERE)
    import humbug
    build()
    start()
    try:
        wait_started()
        bad, host, n = compare(humbug, True)
        measure(host)
        if bad:
            sys.exit(f"{bad} of {n} stops differ from the host's run")
    finally:
        if not os.environ.get("HUMBUG_KEEP"):
            stop()


def raw(name):
    """a file of the disk without its two bytes of address: what the disk's loader would load"""
    f = os.path.join(OUT, name + ".raw")
    open(f, "wb").write(open(os.path.join(OUT, name), "rb").read()[2:])
    return f


def onto_board():
    """the demo into a MEGA65's memory over the link, and started: the machine at READY with the cell unit"""
    build()
    LINK[:] = []
    core = [l for l in m65("info").splitlines() if l.startswith("core:")]
    if peek("ffdf101") != 0x4D or peek("ffdf102") < 4:
        sys.exit(f"the machine's {core[0] if core else 'core'} has no MCP-4: load one that has (this does not)")
    if not ready():
        sys.exit("the machine is not at BASIC's READY: nothing done")
    m65("poke", "ffdf107", "00")                # MRESET: CSET's first register then reads 40
    if peek("ffdf030") != 40:
        sys.exit(f"the machine's {core[0] if core else 'core'} has no cell unit: load one that has (this does not)")
    print(core[0])
    for name, at in FILES[:2]:                  # the table of rules, and into the cell unit
        m65("load", f"{raw(name)}@{at:x}")
    m65("poke", "341", "00")
    m65("prg", "-r", os.path.join(OUT, "tloader.prg"))
    for _ in range(40):
        time.sleep(0.5)
        if peek(0x341) == 0xA5:
            break
    else:
        sys.exit("the table's loader did not run")
    time.sleep(1)
    if not ready():
        sys.exit("not at READY after the table's loader")
    for name, at in FILES[2:]:                  # the room, the pictures and the scene
        m65("load", f"{raw(name)}@{at:x}")
    m65("prg", "-r", os.path.join(OUT, "humbug.prg"))
    wait_started()


def board():
    sys.path.insert(0, HERE)
    import humbug
    onto_board()
    bad, host, n = compare(humbug, False)
    measure(host)
    if not os.environ.get("HUMBUG_KEEP"):
        leave()
        print("left with ESC: " + ("BASIC's READY" if ready() else "NOT AT READY"))
    if bad:
        sys.exit(f"{bad} of {n} stops differ from the host's run")


def main():
    args = sys.argv[1:]
    try:
        if args and args[0] == "build":
            build()
        elif not args or args[0] == "xemu":
            xemu()
        elif args[0] == "board":
            board()
        elif args[0] == "show":
            onto_board()
            print("running on the MEGA65")
        else:
            sys.exit(__doc__)
    except subprocess.CalledProcessError as e:          # (a tool's own message, not a traceback)
        sys.exit(f"{os.path.basename(str(e.cmd))} failed:\n{(e.stderr or e.stdout or '').strip()}")


if __name__ == "__main__":
    main()

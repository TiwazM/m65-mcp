"""run: builds the Christmas demo and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/xmas/run.py [build | xemu [T ...]]

build: out/xmas.d81 (xmas.py's data, xmas.asm, the loader, the disk).
xmas.d81 is what a MEGA65 with the 512 KB core wants: copy it to the SD
card, MOUNT "XMAS.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
the MCP and 512 KB (the mcp branch of TiwazM/xemu_ai_agent with -ram512:
$XEMU, or ~/Documents/GitHub/xemu-mcp's; $XEMU_ARGS: more options,
"-videostd 1" for NTSC). It steps the demo to the times T (default 0, 700,
3000, 9000; a unit is 4 ms) with a screenshot of each in out/, then lets
it run and prints the frame rate and frame 64's time, step by step.
Needs ACME and m65rs (MEGA65 Studio).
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
SOCK, PIDFILE = "/tmp/xmas-xemu.sock", "/tmp/xmas-xemu.pid"


def run(*args, **kw):
    p = subprocess.run(list(args), capture_output=True, text=True, **kw)
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, args[0], p.stdout, p.stderr)
    return p.stdout


def m65(*args):
    return run(M65RS, "-l", SOCK, *args)


def peek(addr):
    return int(m65("peek", addr).split("$")[-1].split()[0], 16)


def m65_bytes(addr, n):
    f = os.path.join(OUT, "peek.bin")
    m65("save", addr, f"{int(addr, 16) + n:x}", f)
    return open(f, "rb").read()


def build():
    os.makedirs(OUT, exist_ok=True)
    print(run(sys.executable, "-I", os.path.join(HERE, "xmas.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "xmas.lbl"), "-o", os.path.join(OUT, "xmas.prg"),
        os.path.join(HERE, "xmas.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "xmas.d81"), "XMAS 2026",
        os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "xmas.prg") + "=XMAS",
        os.path.join(OUT, "xmas.pic") + "=XMAS.PIC", os.path.join(OUT, "xmas.pal") + "=XMAS.PAL")
    print(f"built {os.path.join(OUT, 'xmas.d81')}")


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
                          os.path.join(OUT, "xmas.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/xmas-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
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
    return peek("345") | peek("346") << 8


def wait_running(limit=90):
    """until the demo draws frames (the disk boots, the loader loads, the demo starts)"""
    t0 = time.time()
    while time.time() - t0 < limit:
        if peek("ffd3054") & 0x04 and frames() > 2:    # (full colour: the demo's screen)
            return
        time.sleep(1)
    print(m65("screenshot", "--plain"))
    sys.exit(f"the demo did not start within {limit} s")


def wait_held(limit=30):
    t0 = time.time()
    while peek("340") != 0xA5:
        if time.time() - t0 > limit:
            sys.exit(f"no frame held after {limit} s")
        time.sleep(0.2)


def cia_hz():
    return 27e6 * 65 / 1716 if peek("ffd306f") & 0x80 else 27e6 * 63 / 1728


def cia_ticks(b):
    return (0xFFFF - (b[2] | b[3] << 8)) * 65536 + (0xFFFF - (b[0] | b[1] << 8))


def xemu(times):
    build()
    start()
    try:
        wait_running()
        ntsc = peek("ffd306f") & 0x80
        m65("poke", "370", "01")                    # stepping: every frame held
        wait_held()
        for t in times:
            m65("poke", "371", f"{t & 255:02x}", f"{t >> 8 & 255:02x}")
            m65("poke", "340", "00")
            wait_held()
            m65("poke", "340", "00")                # (twice: both frame buffers hold this time)
            wait_held()
            shot = os.path.join(OUT, f"xmas_{t}.png")
            m65("screenshot", "-p", shot)
            print(f"T {t}: {shot}")
        m65("poke", "370", "00")                    # running
        m65("poke", "340", "00")
        hz, st = cia_hz(), os.path.join(OUT, "stats.bin")

        def sample():
            m65("save", "340", "36c", st)
            b = open(st, "rb").read()
            return b[5] | b[6] << 8, cia_ticks(b[1:5]), b
        time.sleep(2)
        m65("poke", "36c", "00", "00")              # the longest frame: from now
        f1, t1, _ = sample()
        time.sleep(20)                              # (the tree turns once in 7 s, the camera sways in 16)
        f2, t2, b = sample()
        fps = (f2 - f1) / ((t2 - t1) / hz)
        worst = int.from_bytes(m65_bytes("36c", 2), "little") / hz * 1e3
        print(f"running: {f2 - f1} frames in {(t2 - t1) / hz:.2f} s, {fps:.1f} frames a second "
              f"({1000 / fps:.1f} ms a frame; {'NTSC' if ntsc else 'PAL'}); the longest frame's work {worst:.2f} ms")
        print("the MCP: no command dropped, no bad opcode, no program aborted" if b[7] == 0
              else f"THE MCP COMPLAINED: MSTATUS bits ${b[7]:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")
        stamps = [cia_ticks(b[8 + 4 * k:12 + 4 * k]) for k in range(9)]
        steps = ["the camera, Santa, snow layer 0 issued", "half the picture copied (DMA); layer 0 scattered, layer 1 issued",
                 "the other half copied; layer 1 scattered", "the tree issued; the far flakes",
                 "the star; the meshes' results scattered", "the visible faces linked into buckets",
                 "the triangles and baubles drawn", "the near flakes"]
        if any(b[8:44]):
            print("frame 64, step by step:")
            for k, name in enumerate(steps):
                print(f"  {(stamps[k + 1] - stamps[k]) / hz * 1e3:6.2f} ms  {name}")
            print(f"  ({(stamps[8] - stamps[0]) / hz * 1e3:.2f} ms in all, then the wait for the bottom border)")
    finally:
        stop()


def main():
    args = sys.argv[1:]
    try:
        if args and args[0] == "build":
            build()
        elif not args or args[0] == "xemu":
            xemu([int(a) for a in args[1:]] or [0, 700, 3000, 9000])
        else:
            sys.exit(__doc__)
    except subprocess.CalledProcessError as e:          # (a tool's own message, not a traceback)
        sys.exit(f"{os.path.basename(str(e.cmd))} failed:\n{(e.stderr or e.stdout or '').strip()}")


if __name__ == "__main__":
    main()

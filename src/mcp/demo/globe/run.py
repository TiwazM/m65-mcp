"""run: builds the snow globe and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/globe/run.py [build | xemu]

build: out/globe.d81 (globe.py's data, globe.asm, the disk). On a MEGA65
with the 512 KB core: copy it to the SD card, MOUNT "GLOBE.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
the MCP and 512 KB (the mcp branch of TiwazM/xemu_ai_agent with -ram512:
$XEMU, or ~/Documents/GitHub/xemu-mcp's; $XEMU_ARGS: more options,
"-videostd 1" for NTSC). Screenshots in out/ of the snow falling, settled,
and after a shake; then the frame rate and the longest frame over ten
seconds with two shakes in them.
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
SOCK, PIDFILE = "/tmp/globe-xemu.sock", "/tmp/globe-xemu.pid"


def run(*args, **kw):
    p = subprocess.run(list(args), capture_output=True, text=True, **kw)
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, args[0], p.stdout, p.stderr)
    return p.stdout


def m65(*args):
    return run(M65RS, "-l", SOCK, *args)


def peek(addr):
    return int(m65("peek", addr).split("$")[-1].split()[0], 16)


def stats():
    f = os.path.join(OUT, "stats.bin")
    m65("save", "340", "352", f)
    return open(f, "rb").read()


def build():
    os.makedirs(OUT, exist_ok=True)
    print(run(sys.executable, "-I", os.path.join(HERE, "globe.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "globe.lbl"), "-o", os.path.join(OUT, "globe.prg"),
        os.path.join(HERE, "globe.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "globe.d81"),
        "GLOBE", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "globe.prg") + "=GLOBE",
        os.path.join(OUT, "globe.p") + "=GLOBE.P", os.path.join(OUT, "globe.n") + "=GLOBE.N",
        os.path.join(OUT, "globe.dat") + "=GLOBE.DAT")
    print(f"built {os.path.join(OUT, 'globe.d81')}")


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
                          os.path.join(OUT, "globe.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/globe-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def xemu():
    build()
    start()
    try:
        t0 = time.time()
        while not (peek("ffd3054") & 0x04 and (peek("345") | peek("346") << 8) > 2):
            if time.time() - t0 > 120:
                print(m65("screenshot", "--plain"))
                sys.exit("the demo did not start within 120 s")
            time.sleep(0.5)
        ntsc = peek("ffd306f") & 0x80
        hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728

        def shot(name):
            path = os.path.join(OUT, f"globe_{name}.png")
            m65("screenshot", "-p", path)
            print(f"{name}: {path}")
        shot("falling")
        time.sleep(9)
        shot("settled")
        m65("poke", "370", "05")                    # a shake: a tumble and a spin
        time.sleep(0.8)
        shot("shaken")
        time.sleep(2.5)
        shot("swirling")
        time.sleep(6)
        m65("poke", "36c", "00", "00")              # the longest frame: from now
        f = os.path.join(OUT, "stats.bin")

        def sample():
            m65("save", "340", "370", f)
            b = open(f, "rb").read()
            return b[5] | b[6] << 8, (0xFFFF - (b[3] | b[4] << 8)) * 65536 + (0xFFFF - (b[1] | b[2] << 8)), b
        c1, t1, _ = sample()
        m65("poke", "370", "01")
        time.sleep(5)
        m65("poke", "370", "03")
        time.sleep(5)
        c2, t2, b = sample()
        secs = (t2 - t1) / hz
        worst = int.from_bytes(b[0x2C:0x2E], "little") / hz * 1e3
        print(f"running: {c2 - c1} frames in {secs:.2f} s, {(c2 - c1) / secs:.1f} frames a second "
              f"({'NTSC' if ntsc else 'PAL'}); the longest frame's work {worst:.2f} ms")
        print("the MCP: no command dropped, no bad opcode, no program aborted" if b[7] == 0
              else f"THE MCP COMPLAINED: MSTATUS bits ${b[7]:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")
    finally:
        stop()


def main():
    args = sys.argv[1:]
    try:
        if args and args[0] == "build":
            build()
        elif not args or args[0] == "xemu":
            xemu()
        else:
            sys.exit(__doc__)
    except subprocess.CalledProcessError as e:          # (a tool's own message, not a traceback)
        sys.exit(f"{os.path.basename(str(e.cmd))} failed:\n{(e.stderr or e.stdout or '').strip()}")


if __name__ == "__main__":
    main()

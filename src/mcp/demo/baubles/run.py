"""run: builds the ray tracer and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/baubles/run.py [build | xemu]

build: out/baubles.d81 (baubles.py's data, baubles.asm, the disk). On a
MEGA65 with the 512 KB core: copy it to the SD card, MOUNT "BAUBLES.D81"
and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
the MCP and 512 KB (the mcp branch of TiwazM/xemu_ai_agent with -ram512:
$XEMU, or ~/Documents/GitHub/xemu-mcp's; $XEMU_ARGS: more options,
"-videostd 1" for NTSC). It prints how long the frames take to trace and
how fast the loop then plays, with a screenshot of each in out/.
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
SOCK, PIDFILE = "/tmp/baubles-xemu.sock", "/tmp/baubles-xemu.pid"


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
    print(run(sys.executable, "-I", os.path.join(HERE, "baubles.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "baubles.lbl"), "-o", os.path.join(OUT, "baubles.prg"),
        os.path.join(HERE, "baubles.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "baubles.d81"),
        "BAUBLES", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "baubles.prg") + "=BAUBLES")
    print(f"built {os.path.join(OUT, 'baubles.d81')}")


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
                          os.path.join(OUT, "baubles.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/baubles-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def snapshot():
    b = stats()
    return b[5] | b[6] << 8, b


def xemu():
    build()
    start()
    try:
        hz, t0, seen, traced, shot = None, time.time(), 0, [], None
        while True:                                 # tracing: every frame's time as it is done
            if time.time() - t0 > 240:
                print(m65("screenshot", "--plain"))
                sys.exit("not playing after 240 s")
            if not peek("ffd3054") & 0x04:          # (not the demo's screen yet)
                time.sleep(1)
                continue
            hz = hz or (27e6 * 65 / 1716 if peek("ffd306f") & 0x80 else 27e6 * 63 / 1728)
            count, b = snapshot()
            if b[12]:
                break
            if count != seen:
                seen = count
                traced.append(int.from_bytes(b[8:12], "little") / hz)
                if count == 3:
                    time.sleep(0.5)                 # (the fourth frame half traced)
                    shot = os.path.join(OUT, "baubles_tracing.png")
                    m65("screenshot", "-p", shot)
            time.sleep(0.1)
        if not b[17]:
            sys.exit("no attic RAM in this Xemu: it only traces")
        nf = int(open(os.path.join(OUT, "baubles.inc")).read().split("NF = ")[1].split()[0])
        mean = sum(traced) / len(traced)
        print(f"traced: {mean:.3f} s a frame ({min(traced):.3f} to {max(traced):.3f} over the {len(traced)} seen); "
              f"the loop's {nf} frames in about {mean * nf:.0f} s; {shot}")
        time.sleep(1)
        c1, b1 = snapshot()
        time.sleep(6)
        c2, b2 = snapshot()
        ticks = lambda b: (0xFFFF - (b[3] | b[4] << 8)) * 65536 + (0xFFFF - (b[1] | b[2] << 8))
        secs = (ticks(b2) - ticks(b1)) / hz
        shot = os.path.join(OUT, "baubles_playing.png")
        m65("screenshot", "-p", shot)
        print(f"playing: {c2 - c1} frames in {secs:.2f} s, {(c2 - c1) / secs:.1f} frames a second "
              f"(the last one {int.from_bytes(b2[13:17], 'little') / hz * 1e3:.1f} ms); {shot}")
        print("the MCP: no command dropped, no bad opcode, no program aborted" if b2[7] == 0
              else f"THE MCP COMPLAINED: MSTATUS bits ${b2[7]:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")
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

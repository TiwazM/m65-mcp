"""run: builds the snowflake and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/snowflake/run.py [build | xemu [BETA GAMMA]]

build: out/snowflake.d81 (snowflake.py's data, snowflake.asm, the disk).
On a MEGA65 with the 512 KB core: copy it to the SD card, MOUNT
"SNOWFLAKE.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
the MCP and 512 KB (the mcp branch of TiwazM/xemu_ai_agent with -ram512:
$XEMU, or ~/Documents/GitHub/xemu-mcp's; $XEMU_ARGS: more options,
"-videostd 1" for NTSC). It grows one crystal (BETA 0.35 to 0.70, GAMMA
one of snowflake.py's eight; default 0.60 and 0.001, a quick one), prints
how long a step takes, and how many steps the crystal took against the
number the model takes on the host (with numpy, if there is one), with
screenshots in out/.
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
SOCK, PIDFILE = "/tmp/snowflake-xemu.sock", "/tmp/snowflake-xemu.pid"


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
    print(run(sys.executable, "-I", os.path.join(HERE, "snowflake.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "snowflake.lbl"), "-o", os.path.join(OUT, "snowflake.prg"),
        os.path.join(HERE, "snowflake.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "snowflake.d81"),
        "SNOWFLAKE", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "snowflake.prg") + "=SNOWFLAKE",
        os.path.join(OUT, "snowflake.lst") + "=SNOWFLAKE.LST")
    print(f"built {os.path.join(OUT, 'snowflake.d81')}")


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
                          os.path.join(OUT, "snowflake.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/snowflake-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def model_steps(beta, gamma, rstop):
    """the steps the model takes until the arm is rstop cells long (numpy), or None"""
    try:
        import numpy as np
    except ImportError:
        return None
    n, rb = 128, 62
    jj, ii = np.mgrid[0:n, 0:n]
    q, r = ii - 64, jj - 64
    inside = (abs(q) <= rb) & (abs(r) <= rb) & (abs(q + r) <= rb)

    def around(u):
        return sum(np.roll(np.roll(u, -dq, axis=1), -dr, axis=0) for dq, dr in ((1, 0), (-1, 0), (0, -1), (1, -1), (-1, 1), (0, 1)))
    s = np.full((n, n), beta, np.float32)
    s[64, 64] = 1.0
    for count in range(1, 4001):
        frozen = s >= 1
        rec = frozen | (around(frozen.astype(np.float32)) > 0)
        u = np.where(rec, 0, s).astype(np.float32)
        new = np.where(rec, s + np.float32(gamma), np.float32(0.5) * s) + np.float32(1 / 12) * around(u)
        s = np.where(inside, new, np.float32(beta)).astype(np.float32)
        if s[64, 64 + rstop] * (112 / 256) + 16 / 256 >= 127.5 / 256:   # (as the demo sees it: by the colour)
            return count
    return None


def xemu(beta, gamma):
    sys.path.insert(0, HERE)
    import snowflake as sf
    ibeta, igamma = sf.BETAS.index(beta), sf.GAMMAS.index(gamma)
    build()
    start()
    try:
        t0 = time.time()
        while not peek("ffd3054") & 0x04:           # (not the demo's screen yet)
            if time.time() - t0 > 90:
                print(m65("screenshot", "--plain"))
                sys.exit("the demo did not start within 90 s")
            time.sleep(1)
        ntsc = peek("ffd306f") & 0x80
        hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728
        m65("poke", "370", f"{ibeta + 1:02x}", f"{igamma + 1:02x}")
        m65("type", " ")                            # a key: the crystal asked for
        times, seen, shots, t0 = [], 0, 0, time.time()
        while True:
            if time.time() - t0 > 600:
                sys.exit("not done after 600 s")
            b = stats()
            count = b[5] | b[6] << 8
            if (b[12], b[13]) != (ibeta, igamma):
                time.sleep(0.2)
                continue
            if b[14]:
                break
            if count != seen:
                seen = count
                times.append(int.from_bytes(b[8:12], "little") / hz)
                if count // 100 > shots:
                    shots = count // 100
                    m65("screenshot", "-p", os.path.join(OUT, f"snowflake_{shots * 100}.png"))
            time.sleep(0.2)
        shot = os.path.join(OUT, "snowflake_done.png")
        m65("screenshot", "-p", shot)
        mean = sum(times) / len(times)
        print(f"beta {beta}, gamma {gamma}, {'NTSC' if ntsc else 'PAL'}: done after {count} steps; a step {mean * 1e3:.1f} ms "
              f"({1 / mean:.1f} steps a second; {min(times) * 1e3:.1f} to {max(times) * 1e3:.1f} ms); {shot}")
        want = model_steps(beta, gamma, sf.RSTOP["NTSC" if ntsc else "PAL"])
        if want is None:
            print("(no numpy here: the model's count not checked)")
        elif want == count:
            print(f"PASS: the model on the host takes {want} steps too")
        else:
            print(f"FAIL: the model on the host takes {want} steps")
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
            xemu(float(args[1]) if len(args) > 2 else 0.60, float(args[2]) if len(args) > 2 else 0.001)
        else:
            sys.exit(__doc__)
    except subprocess.CalledProcessError as e:          # (a tool's own message, not a traceback)
        sys.exit(f"{os.path.basename(str(e.cmd))} failed:\n{(e.stderr or e.stdout or '').strip()}")


if __name__ == "__main__":
    main()

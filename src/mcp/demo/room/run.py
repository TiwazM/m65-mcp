"""run: builds the room and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/room/run.py [build | xemu]

build: out/room.d81 (room.py's data, room.asm, the disk). On a MEGA65
with the 512 KB core: copy it to the SD card, MOUNT "ROOM.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
the MCP and 512 KB (the mcp branch of TiwazM/xemu_ai_agent with -ram512:
$XEMU, or ~/Documents/GitHub/xemu-mcp's; $XEMU_ARGS: more options,
"-videostd 1" for NTSC). It stands the eye at a few places and compares
the frame buffer, byte for byte, with what room.py's own interpreter of
the programs and the DMA lists draws (screenshots in out/); then it lets
the demo walk its round and prints the frame rate, where a frame's time
goes, and whether the MCP dropped a command.
Needs ACME and m65rs (MEGA65 Studio).
"""
import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(HERE, "out")
M65RS = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
XEMU = os.environ.get("XEMU", os.path.expanduser("~/Documents/GitHub/xemu-mcp/build/bin/xmega65.native"))
SOCK, PIDFILE = "/tmp/room-xemu.sock", "/tmp/room-xemu.pid"
VIEWS = ((5.05, 3.05, 0.582), (3.1, 2.1, 0.75), (1.2, 2.5, 0.90), (4.5, 3.0, 0.60), (3.0, 2.0, 0.125), (2.0, 1.4, 0.30),
         (5.0, 3.15, 0.30), (0.5, 3.6, 0.875))


def run(*args, **kw):
    p = subprocess.run(list(args), capture_output=True, text=True, **kw)
    if p.returncode:
        raise subprocess.CalledProcessError(p.returncode, args[0], p.stdout, p.stderr)
    return p.stdout


def m65(*args):
    return run(M65RS, "-l", SOCK, *args)


def peek(addr):
    return int(m65("peek", addr).split("$")[-1].split()[0], 16)


def mem(addr, n):
    f = os.path.join(OUT, "mem.bin")
    m65("save", f"{addr:x}", f"{addr + n:x}", f)
    return open(f, "rb").read()


def build():
    os.makedirs(OUT, exist_ok=True)
    print(run(sys.executable, "-I", os.path.join(HERE, "room.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "room.lbl"), "-o", os.path.join(OUT, "room.prg"),
        os.path.join(HERE, "room.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "room.d81"),
        "ROOM", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "room.prg") + "=ROOM",
        os.path.join(OUT, "room.a") + "=ROOM.A", os.path.join(OUT, "room.b") + "=ROOM.B",
        os.path.join(OUT, "room.p") + "=ROOM.P", os.path.join(OUT, "room.n") + "=ROOM.N")
    print(f"built {os.path.join(OUT, 'room.d81')}")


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
                          os.path.join(OUT, "room.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/room-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def stand(x, y, turns):
    """the eye at a place (the demo's $0370): two frames later both frame buffers show the view from it"""
    b = struct.pack("<BHii", 1, int(turns * 65536) & 0xFFFF, int(x * 65536), int(y * 65536))
    m65("poke", "371", *[f"{v:02x}" for v in b[1:]])
    m65("poke", "370", "01")
    n = peek(0x345)
    for _ in range(100):
        if (peek(0x345) - n) & 255 >= 4:
            m65("poke", "370", "03")                # and nothing drawn while the frame buffer is read
            time.sleep(0.2)
            return
        time.sleep(0.1)
    sys.exit("the demo stopped drawing frames")


def peek(addr):
    a = addr if isinstance(addr, str) else f"{addr:x}"
    return int(m65("peek", a).split("$")[-1].split()[0], 16)


def xemu():
    sys.path.insert(0, HERE)
    import room
    build()
    start()
    try:
        t0 = time.time()
        while not (peek("ffd3054") & 0x04 and (peek(0x345) | peek(0x346) << 8) > 2):
            if time.time() - t0 > 180:
                print(m65("screenshot", "--plain"))
                sys.exit("the demo did not start within 180 s")
            time.sleep(0.5)
        ntsc = peek("ffd306f") & 0x80
        mode = "NTSC" if ntsc else "PAL"
        hz = room.CLOCK[mode]
        host, at = room.host(mode)
        bad = 0
        for n, (x, y, turns) in enumerate(VIEWS):
            stand(x, y, turns)
            got = mem(room.FB[0], 64000)
            host.frame(at, int(turns * 65536) & 0xFFFF, int(x * 65536), int(y * 65536), 0)
            want = bytes(host.ram[room.FB[0]:room.FB[0] + 64000])
            diff = sum(a != b for a, b in zip(got, want))
            bad += diff > 0
            path = os.path.join(OUT, f"room_{n}.png")
            m65("screenshot", "-p", path)
            print(f"from ({x}, {y}) turned {turns}: {'the same as the host draws it' if not diff else f'{diff} BYTES DIFFER from what the host draws'}; {path}")
        m65("poke", "370", "00")
        time.sleep(1)
        m65("poke", "36c", "00", "00")              # the longest frame: from now

        def sample():
            b = mem(0x340, 0x30)
            return b[5] | b[6] << 8, (0xFFFF - (b[3] | b[4] << 8)) * 65536 + (0xFFFF - (b[1] | b[2] << 8)), b
        c1, t1, _ = sample()
        time.sleep(22)                              # (the round by itself is 19 s)
        c2, t2, _ = sample()
        m65("poke", "370", "03")
        time.sleep(0.2)
        b = mem(0x340, 0x30)
        secs = (t2 - t1) / hz
        worst = int.from_bytes(b[0x2C:0x2E], "little") / hz * 1e3
        print(f"walking: {c2 - c1} frames in {secs:.2f} s, {(c2 - c1) / secs:.1f} frames a second ({mode}); "
              f"the longest frame's work {worst:.2f} ms")
        mk = [b[8 + 2 * k] | b[9 + 2 * k] << 8 for k in range(9)]
        names = ("input, the frame program, its numbers into the others", "the rows' programs (floor, ceiling)",
                 "the rows' jobs copied out; the columns started", "floor and ceiling drawn (DMA)",
                 "(waiting for the columns)", "the columns' jobs copied out, the walls drawn", "the things",
                 "(the bottom border)")
        print("the last frame: " + "; ".join(f"{((mk[k] - mk[k + 1]) & 0xFFFF) / hz * 1e3:.2f} ms {names[k]}" for k in range(8)))
        print("the MCP: no command dropped, no bad opcode, no program aborted" if b[7] == 0
              else f"THE MCP COMPLAINED: MSTATUS bits ${b[7]:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")
        if bad:
            sys.exit(f"{bad} of {len(VIEWS)} views differ from the host's")
    finally:
        if not os.environ.get("ROOM_KEEP"):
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

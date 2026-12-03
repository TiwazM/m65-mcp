"""run: builds the particle demo and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/particles/run.py [build | xemu | input | board | show]

build: out/particles.d81 (particles.py's data, particles.asm, the disk). On
a MEGA65 with a 512 KB core that has MCP-4: copy it to the SD card, MOUNT
"PARTICLES.D81" and BOOT.

xemu (the default): builds, then boots the disk in a headless Xemu with
MCP-4 and 512 KB (the mcp branch of TiwazM/xemu_ai_agent from
mcp-20261202-215056 on, with -ram512: $XEMU, or ~/Documents/GitHub/xemu-mcp's;
$XEMU_ARGS: more options, "-videostd 1" for NTSC). It stops the demo after
a few numbers of frames and compares, byte for byte, with the same frames
on the host (particles.py's Host: the MCP's model, and the 45GS02's search
done in Python): the particles and their keys in the state memory, the
list of pairs, and the frame buffer. Then it lets the demo run and prints
the frame rate and where a frame's time goes: the CPU's search for the
pairs among it. Screenshots in out/. $PARTICLES_STOPS: other numbers of
frames to stop at ("300,520").

input: builds, boots it there, and tries what a hand at the machine would
do: the joystick (m65rs's), the byte at $0373, SPACE and RETURN typed, fire
in the air and fire in the heap, and RUN/STOP to leave.

board: the comparison and the timing on a MEGA65 over m65rs's link. The
machine must be at BASIC's READY on a 512 KB core with MCP-4: this loads
no core, and stops if it finds another. The demo's files go into the
memory over the link (no disk, nothing written to the SD card), and at the
end ESC leaves the demo for BASIC. $PARTICLES_KEEP: it is left running.

show: the same way onto the MEGA65, and left running there for a hand at
the machine (ESC leaves it; with no disk, BOOT does not start it again).
Needs ACME, m65rs (MEGA65 Studio), and what particles.py needs.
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
SOCK, PIDFILE = "/tmp/particles-xemu.sock", "/tmp/particles-xemu.pid"
LINK = ["-l", SOCK]                             # m65rs's connection: Xemu's socket; on a board, its own choice
STOPS = (300, 370, 470, 640, 1000, 1330, 1830)  # frames done: fallen, the hand in the cloth, dragging a block, the
                                                #   shake, the balls dropped again and the links whole, a shake to
                                                #   the right, once through the script
if os.environ.get("PARTICLES_STOPS"):           # (others: "300,520")
    STOPS = tuple(int(v) for v in os.environ["PARTICLES_STOPS"].split(","))
FB = (0x60000, 0x70000)
DUMP, PAIRBUF = 0x54000, 0x8000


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
    print(run(sys.executable, "-I", os.path.join(HERE, "particles.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, "--vicelabels", os.path.join(OUT, "particles.lbl"), "-o", os.path.join(OUT, "particles.prg"),
        os.path.join(HERE, "particles.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "particles.d81"),
        "PARTICLES", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "particles.prg") + "=PARTICLES",
        os.path.join(OUT, "part.bg") + "=PART.BG", os.path.join(OUT, "part.dat") + "=PART.DAT")
    print(f"built {os.path.join(OUT, 'particles.d81')}")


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
                          os.path.join(OUT, "particles.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/particles-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def stats():
    """the demo's page: frames done, the clock when the last was shown (ticks since the start), and the rest"""
    b = mem(0x340, 0x60)
    shown = (0xFFFF - int.from_bytes(b[0x3C:0x3E], "little")) * 65536 + (0xFFFF - int.from_bytes(b[0x3A:0x3C], "little"))
    return {"frames": int.from_bytes(b[5:7], "little"), "shown": shown, "complaints": b[7],
            "marks": [int.from_bytes(b[8 + 2 * k:10 + 2 * k], "little") for k in range(10)],
            "pairs": int.from_bytes(b[0x1C:0x1E], "little"), "most": int.from_bytes(b[0x1E:0x20], "little"),
            "phases": [int.from_bytes(b[0x40 + 4 * k:0x44 + 4 * k], "little") for k in range(8)],
            "pairsum": int.from_bytes(b[0x28:0x2C], "little"), "worst": int.from_bytes(b[0x2C:0x2E], "little"),
            "worst_search": int.from_bytes(b[0x34:0x36], "little"), "drawn": b[0x39]}


def wait_started():
    t0 = time.time()
    while not (peek("ffd3054") & 0x04 and (peek(0x345) | peek(0x346) << 8) > 2):
        if time.time() - t0 > 120:
            print(m65("screenshot", "--plain"))
            sys.exit("the demo did not start within 120 s")
        time.sleep(0.5)


def tried():
    """the input, in a headless Xemu"""
    build()
    start()
    try:
        wait_started()
        hand = lambda: (peek(0x376) | peek(0x377) << 8, peek(0x378))
        frames = lambda: peek(0x345) | peek(0x346) << 8

        def balls(after=14):
            """where the balls are (x, y: their means), through a stop a few frames on"""
            at = frames() + after
            m65("poke", "370", f"{at & 255:02x}", f"{at >> 8:02x}")
            t0 = time.time()
            while peek(0x372) != 1:
                if time.time() - t0 > 20:
                    sys.exit(f"no stop at frame {at} (it is at {frames()})")
                time.sleep(0.05)
            d = mem(DUMP, 32 * 87)
            m65("poke", "370", "00", "00")
            m65("poke", "372", "00")
            p = [struct.unpack_from("<2f", d, 32 * i) for i in range(87)]
            return sum(x for x, _ in p) / 87, sum(y for _, y in p) / 87

        def byte(v):
            m65("poke", "373", f"{v:02x}")
            time.sleep(0.1)
            m65("poke", "373", "00")

        def fire():
            m65("joy", "2", "fire")
            time.sleep(0.1)
            m65("joy", "2", "none")
        print(f"the hand at the start: {hand()}")
        byte(0x80)                              # (someone is at it: the script waits)
        time.sleep(5)
        x0, y0 = balls()
        fire()
        x1, y1 = balls()
        print(f"fire with nothing in reach, which is a shake: the balls' middle from ({x0:.0f}, {y0:.0f}) to "
              f"({x1:.0f}, {y1:.0f}) a few frames on")
        m65("joy", "2", "left")
        time.sleep(1.0)
        m65("joy", "2", "none")
        print(f"the joystick held left for a second: {hand()}")
        time.sleep(1.0)
        print(f"a second later (nobody at it; the script waits): {hand()}")
        m65("poke", "373", "8a")
        time.sleep(0.5)
        m65("poke", "373", "00")
        print(f"$0373 = down and right for half a second: {hand()}")
        for name, do in (("a shake through $0373", lambda: byte(0xC0)), ("a shake to the right through $0373", lambda: byte(0xC8)),
                         ("SPACE typed", lambda: m65("type", " ")),
                         ("RETURN typed", lambda: m65("type", "~M"))):
            time.sleep(4)
            x0, y0 = balls()
            do()
            x1, y1 = balls()
            print(f"{name}: the balls' middle from ({x0:.0f}, {y0:.0f}) to ({x1:.0f}, {y1:.0f}) a few frames on")
        time.sleep(5)                           # into the heap at the left, and fire held there
        m65("joy", "2", "left")
        time.sleep(2.6)
        m65("joy", "2", "down")
        time.sleep(0.5)
        m65("joy", "2", "fire")
        time.sleep(0.5)
        print(f"fire held in the heap, the hand at {hand()}: {'it holds something' if peek(0x37f) else 'IT HOLDS NOTHING'}")
        m65("joy", "2", "up", "fire")
        time.sleep(1.0)
        held = peek(0x37f)
        m65("joy", "2", "none")
        time.sleep(0.3)
        print(f"a second up with it, the hand at {hand()}: {'still held' if held else 'NOT HELD'}; "
              f"let go: {'it holds nothing' if not peek(0x37f) else 'STILL HOLDING'}; links torn so far: {peek(0x37e)}")
        c = peek(0x347)
        print("the MCP: no complaint" if not c else f"THE MCP COMPLAINED: ${c:02X}")
        m65("type", "~C")
        time.sleep(9)
        print("RUN/STOP typed:\n" + "\n".join(l.rstrip() for l in m65("screenshot", "--plain").splitlines() if l.strip()))
    finally:
        stop()


def compare(particles):
    """the demo, running since a moment, stopped at STOPS' frames and compared with the host's
    run; it is left stopped at the last. Returns how many stops differed"""
    m65("poke", "370", f"{STOPS[0] & 255:02x}", f"{STOPS[0] >> 8:02x}")     # (at once: it is running)
    data = particles.Data()
    host = particles.Host(data)
    bg = bytes(particles.fb_bytes(particles.background(data.hs)))
    bad = 0
    for k, at in enumerate(STOPS):
        if k:
            m65("poke", "370", f"{at & 255:02x}", f"{at >> 8:02x}")
            m65("poke", "372", "00")
        t0 = time.time()
        while peek(0x372) != 1:
            if time.time() - t0 > 120:
                sys.exit(f"the demo did not reach frame {at} (it is at {stats()['frames']})")
            time.sleep(0.3)
        while host.frames < at:
            host.frame()
        s = stats()
        sa, sn = particles.STRETCH_AT, 4 * (data.nlinks + 1)
        want = bytes(host.u.smem[:32 * data.n]), host.keys[:16 * data.n], bytes(host.u.smem[sa:sa + sn]), \
            b"".join(struct.pack("<HH", 8 * a, 8 * b) for a, b in host.pairs), host.picture(bg)
        dump = mem(DUMP, 7 * 2048)
        got = dump[:32 * data.n], dump[particles.KEYS_AT:particles.KEYS_AT + 16 * data.n], dump[sa:sa + sn], \
            b"".join(mem(PAIRBUF, 8 * s["pairs"])[8 * i:8 * i + 4] for i in range(s["pairs"])), mem(FB[s["drawn"]], 64000)
        names = ("the particles", "the keys", "the links' stretch", f"the list ({len(host.pairs)} pairs)",
                 f"the frame buffer ({host.torn} links torn so far{', the hand holding' if host.holding else ''})")
        diff = [sum(a != b for a, b in zip(g, w)) + abs(len(g) - len(w)) for g, w in zip(got, want)]
        bad += any(diff)
        print(f"after {at} frames: " + "; ".join(
            f"{n} {'the same' if not d else f'{d} BYTES DIFFER'}" for n, d in zip(names, diff)))
        for name, g, w in zip(("particles", "keys", "stretch", "list", "fb"), got, want):
            if g != w:
                open(os.path.join(OUT, f"bad_{at}_{name}_there.bin"), "wb").write(g)
                open(os.path.join(OUT, f"bad_{at}_{name}_host.bin"), "wb").write(w)
    n = host.frames
    print(f"the host's run of those {n} frames, a frame: {host.tests / n:.0f} tests of two particles, "
          f"{host.same / n:.0f} of them of one thing that does not touch itself, {host.xfar / n:.0f} too far apart "
          f"by x alone, {host.passed / n:.0f} near enough, {host.linked / n:.0f} of those linked, "
          f"{host.listed / n:.0f} pairs in the list; "
          f"the MCP by the model's clocks {particles.S.ms(sum(host.clocks.values())) / n:.2f} ms")
    return bad


def measure(shots):
    """the demo, stopped: let go, and by itself for a while. The times over 30 seconds in which
    nothing is asked of the machine (on a MEGA65 an access through the monitor holds the CPU for
    a part of a frame), then the frame rate over the next stretch (shots: screenshots in it)"""
    ntsc = peek("ffd306f") & 0x80
    hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728            # the CIAs' clock
    ms = lambda ticks: ticks / hz * 1e3
    a = stats()
    m65("poke", "36c", "00", "00")              # the longest frame, the longest search: from now
    m65("poke", "374", "00", "00")
    m65("poke", "370", "00", "00")
    m65("poke", "372", "00")
    time.sleep(30)
    b = stats()
    if shots:
        for name, wait in (("heap", 5.0), ("shaken", 4.0), ("dropped", 6.5), ("thrown", 5.0), ("settled", 4.5)):
            time.sleep(wait)
            path = os.path.join(OUT, f"particles_{name}.png")
            m65("screenshot", "-p", path)
            print(f"{name}: {path}")
    else:
        time.sleep(20)
    c = stats()
    n = c["frames"] - b["frames"]
    secs = (c["shown"] - b["shown"]) / hz
    print(f"running: {n} frames in {secs:.2f} s, {n / secs:.2f} frames a second ({'NTSC' if ntsc else 'PAL'})")
    n = b["frames"] - a["frames"]
    ph = [ms(y - x) / n for x, y in zip(a["phases"], b["phases"])]
    print(f"over {n} frames, a frame's work: {sum(ph):.2f} ms on average, {ms(b['worst']):.2f} ms the longest")
    print(f"of that the CPU's search for the pairs: {sum(ph[1:5]):.2f} ms on average, "
          f"{ms(b['worst_search']):.2f} ms the longest; "
          f"{(b['pairsum'] - a['pairsum']) / n:.0f} pairs a frame, {c['most']} at most since the start")
    names = ("the input, the links that tear, the hand's place, the step program (the CPU waits)",
             "the keys out of the window (DMA)", "the particles into the cells' chains", "the pairs found",
             "the hand's hold, the list into the vertex array, PCNT, PRUN", "the picture behind (DMA)",
             "the links and the particles drawn", "(waiting for the MCP's four iterations)")
    print("a frame, on average: " + "; ".join(f"{ph[k]:.2f} ms {names[k]}" for k in range(8)))
    print("the MCP: no command dropped, no bad opcode, no program aborted" if c["complaints"] == 0
          else f"THE MCP COMPLAINED: MSTATUS bits ${c['complaints']:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")


def xemu():
    sys.path.insert(0, HERE)
    import particles
    build()
    start()
    try:
        wait_started()
        ver = peek("ffdf102")
        if ver < 4:
            sys.exit(f"this Xemu's MCP is MVER {ver}: the demo needs MCP-4")
        bad = compare(particles)
        measure(True)
        if bad:
            sys.exit(f"{bad} of {len(STOPS)} stops differ from the host's run")
    finally:
        if not os.environ.get("PARTICLES_KEEP"):
            stop()


def ready():
    """the screen's last line that has anything on it is BASIC's READY."""
    lines = [l.strip() for l in m65("screenshot", "--plain").splitlines() if l.strip()]
    return bool(lines) and lines[-1] == "READY."


def onto_board():
    """the demo into a MEGA65's memory over the link, and started: the machine at READY with MCP-4"""
    build()
    LINK[:] = []
    core = [l for l in m65("info").splitlines() if l.startswith("core:")]
    if peek("ffdf101") != 0x4D or peek("ffdf102") < 4:
        sys.exit(f"the machine's {core[0] if core else 'core'} has no MCP-4: load one that has (this does not)")
    if not ready():
        sys.exit("the machine is not at BASIC's READY: nothing done")
    print(core[0])
    for name, at in (("part.bg", 0x40000), ("part.dat", 0x50000)):      # what the disk's loader would load
        raw = os.path.join(OUT, name + ".raw")
        open(raw, "wb").write(open(os.path.join(OUT, name), "rb").read()[2:])
        m65("load", f"{raw}@{at:x}")
    m65("prg", "-r", os.path.join(OUT, "particles.prg"))
    wait_started()


def board():
    sys.path.insert(0, HERE)
    import particles
    onto_board()
    bad = compare(particles)
    measure(False)
    if not os.environ.get("PARTICLES_KEEP"):
        m65("poke", "ffd3615", "47")            # ESC, on the virtual keyboard
        time.sleep(0.3)
        m65("poke", "ffd3615", "7f")
        time.sleep(9)
        m65("poke", "7fffc", "00")              # (the mark for the disk's loader: there is no disk)
        print("left with ESC: " + ("BASIC's READY" if ready() else "NOT AT READY"))
    if bad:
        sys.exit(f"{bad} of {len(STOPS)} stops differ from the host's run")


def main():
    args = sys.argv[1:]
    try:
        if args and args[0] == "build":
            build()
        elif not args or args[0] == "xemu":
            xemu()
        elif args[0] == "input":
            tried()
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

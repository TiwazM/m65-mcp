"""run: builds the smoke demo and runs it in Xemu, from its disk.

    python3 -I src/mcp/demo/smoke/run.py [build | xemu | input | board | show]

build: out/smoke.d81 (smoke.py's data, smoke.asm, the disk). On a MEGA65
with a 512 KB core that has MCP-4: copy it to the SD card, MOUNT "SMOKE.D81"
and BOOT. $SMOKE_N = 32 builds the small grid (a step a frame). $SMOKE_RING
set builds a trial that clears both buffers' rings of cells through the
window every step, as mcp4's host did: the state stays the same (the rings
are still anyway) and the step's first part is longer by what that costs.

xemu (the default): builds, then boots the disk in a headless Xemu with
MCP-4 and 512 KB (the mcp branch of TiwazM/xemu_ai_agent from
mcp-20261202-215056 on, with -ram512: $XEMU, or ~/Documents/GitHub/xemu-mcp's;
$XEMU_ARGS: more options, "-videostd 1" for NTSC). It stops the demo after
a few numbers of steps and compares, byte for byte, with the same steps on
the host (smoke.py's Host: the MCP's model, and the 45GS02's part done in
Python): the state memory, all 128 KB of it (both buffers of cells and the
picture among them), and the frame buffer. Then it lets the demo run and
prints the steps a second and where a step's time goes, the passes timed
one by one with $0364 set, beside the model's clocks. Screenshots in out/.
$SMOKE_STOPS: other numbers of steps to stop at ("181,300").

input: builds, boots it there, and tries what a hand at the machine would
do: the joystick (m65rs's), the byte at $0363, SPACE typed, fire, and
RUN/STOP to leave.

board: the comparison and the timing on a MEGA65 over m65rs's link. The
machine must be at BASIC's READY on a 512 KB core with MCP-4: this loads
no core, and stops if it finds another. The demo's files go into the
memory over the link (no disk, nothing written to the SD card), and at the
end ESC leaves the demo for BASIC. $SMOKE_KEEP: it is left running.

show: the same way onto the MEGA65, and left running there for a hand at
the machine (ESC leaves it; with no disk, BOOT does not start it again).
Needs ACME, m65rs (MEGA65 Studio), and what smoke.py needs.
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
SOCK, PIDFILE = "/tmp/smoke-xemu.sock", "/tmp/smoke-xemu.pid"
LINK = ["-l", SOCK]                             # m65rs's connection: Xemu's socket; on a board, its own choice
STOPS = (181, 300, 465, 601, 720, 901)          # steps done: after a puff, the source moved about (the
                                                #   state in either buffer), once through the script, into its second round
if os.environ.get("SMOKE_STOPS"):               # (others: "181,300")
    STOPS = tuple(int(v) for v in os.environ["SMOKE_STOPS"].split(","))
FB, BG, DUMP = 0x60000, 0x70000, 0x40000
PASSES = ("advect", "divergence", "solver", "gradient", "picture")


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
    print(run(sys.executable, "-I", os.path.join(HERE, "smoke.py"), OUT).strip())
    run("acme", "-f", "cbm", "-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"),
        "-I", OUT, *(["-DRING=1"] if os.environ.get("SMOKE_RING") else []),
        "--vicelabels", os.path.join(OUT, "smoke.lbl"), "-o", os.path.join(OUT, "smoke.prg"),
        os.path.join(HERE, "smoke.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "smoke.d81"),
        "SMOKE", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "smoke.prg") + "=SMOKE",
        os.path.join(OUT, "smoke.bg") + "=SMOKE.BG")
    print(f"built {os.path.join(OUT, 'smoke.d81')}")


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
                          os.path.join(OUT, "smoke.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/smoke-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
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
    """the demo's page: steps done, the clock when the last began (ticks since the start), and the rest"""
    b = mem(0x340, 0x50)
    began = (0xFFFF - int.from_bytes(b[0x2A:0x2C], "little")) * 65536 + (0xFFFF - int.from_bytes(b[0x28:0x2A], "little"))
    return {"steps": int.from_bytes(b[5:7], "little"), "began": began, "complaints": b[7],
            "marks": [int.from_bytes(b[8 + 2 * k:10 + 2 * k], "little") for k in range(9)],
            "last": int.from_bytes(b[0x1A:0x1C], "little"), "worst": int.from_bytes(b[0x1C:0x1E], "little"),
            "longest": int.from_bytes(b[0x1E:0x20], "little"),
            "source": (b[0x25], b[0x26]), "clear": int.from_bytes(b[0x2C:0x2E], "little"),
            "dump": int.from_bytes(b[0x2E:0x30], "little"),
            "phases": [int.from_bytes(b[0x30 + 4 * k:0x34 + 4 * k], "little") for k in range(8)]}


def wait_started():
    t0 = time.time()
    while not (peek("ffd3054") & 0x04 and (peek(0x345) | peek(0x346) << 8) > 2):
        if time.time() - t0 > 120:
            print(m65("screenshot", "--plain"))
            sys.exit("the demo did not start within 120 s")
        time.sleep(0.5)


def stop_at(at, wait=120):
    """the demo stopped when `at` steps are done: the state memory is at DUMP then"""
    m65("poke", "360", f"{at & 255:02x}", f"{at >> 8:02x}")
    m65("poke", "362", "00")
    t0 = time.time()
    while peek(0x362) != 1:
        if time.time() - t0 > wait:
            sys.exit(f"the demo did not stop at step {at} (it is at {stats()['steps']})")
        time.sleep(0.2)


def tried(smoke):
    """the input, in a headless Xemu"""
    build()
    start()
    try:
        wait_started()
        steps = lambda: peek(0x345) | peek(0x346) << 8
        source = lambda: (peek(0x365), peek(0x366))

        def amount(after=10):
            """the smoke in the grid, all cells' added up, through a stop a few steps on"""
            at = steps() + after
            stop_at(at, 20)
            d = mem(DUMP + (at & 1) * 16 * smoke.N * smoke.N, 16 * smoke.N * smoke.N)
            m65("poke", "360", "00", "00")
            m65("poke", "362", "00")
            return sum(struct.unpack_from("<f", d, 16 * i + 8)[0] for i in range(smoke.N * smoke.N))

        def byte(v):
            m65("poke", "363", f"{v:02x}")
            time.sleep(0.15)
            m65("poke", "363", "00")

        def fire():
            m65("joy", "2", "fire")
            time.sleep(0.15)
            m65("joy", "2", "none")
        print(f"the source at the start: {source()}")
        m65("joy", "2", "left")
        time.sleep(0.5)
        m65("joy", "2", "none")
        print(f"the joystick held left for half a second: {source()}")
        time.sleep(1.0)
        print(f"a second later (nobody at it; the script waits): {source()}")
        m65("poke", "363", "89")
        time.sleep(0.5)
        m65("poke", "363", "00")
        print(f"$0363 = up and right for half a second: {source()}")
        for name, do in (("nothing", lambda: None), ("a puff through $0363", lambda: byte(0x90)),
                         ("SPACE typed", lambda: m65("type", " ")), ("fire", fire)):
            time.sleep(3)
            a = amount()
            do()
            b = amount()
            print(f"{name}: the smoke in the grid from {a:.0f} to {b:.0f} cells' worth a few steps on")
        c = peek(0x347)
        print("the MCP: no complaint" if not c else f"THE MCP COMPLAINED: ${c:02X}")
        m65("type", "~C")
        time.sleep(9)
        print("RUN/STOP typed:\n" + "\n".join(l.rstrip() for l in m65("screenshot", "--plain").splitlines() if l.strip()))
    finally:
        stop()


def compare(smoke):
    """the demo, running since a moment, stopped at STOPS' steps and compared with the host's
    run; it is left stopped at the last. Returns how many stops differed, and the host"""
    stops = list(STOPS)
    lead = (peek(0x345) | peek(0x346) << 8) + (60 if smoke.N == 64 else 240)     # (it is running: a stop needs a lead)
    if stops[0] < lead:
        stops = [s + (lead - stops[0] + 1) // 2 * 2 for s in stops]
        print(f"the demo is at step {lead - (60 if smoke.N == 64 else 240)} already: the stops moved to {stops}")
    m65("poke", "360", f"{stops[0] & 255:02x}", f"{stops[0] >> 8:02x}")     # (at once)
    data = smoke.Data()
    host = smoke.Host(data)
    bg = bytes(smoke.fb_bytes(smoke.background()))
    cells = 16 * smoke.N * smoke.N                 # a buffer's bytes
    bad = 0
    for k, at in enumerate(stops):
        if k:
            stop_at(at)
        t0 = time.time()
        while peek(0x362) != 1:
            if time.time() - t0 > 120:
                sys.exit(f"the demo did not reach step {at} (it is at {stats()['steps']})")
            time.sleep(0.3)
        while host.steps < at:
            host.step()
        s = stats()
        want, got = host.state(), mem(DUMP, 0x20000)
        b = at & 1                                  # the buffer the state is in; the other has the scratch and the picture
        pic0 = 4 * smoke.pic_base(1 - b) + 4 * smoke.PIC_AT
        pic1 = 4 * smoke.pic_base(1 - b) + smoke.pic_offset(smoke.PIC - 1) + smoke.PIC
        parts = (("the state's cells", b * cells, (b + 1) * cells), ("the picture", pic0, pic1),
                 ("the rest of the 128 KB", 0, 0x20000), ("the frame buffer", None, None))
        assert not b * cells < pic1 <= (b + 1) * cells
        fb_want, fb_got = host.screen(bg), mem(FB, 64000)
        diff = [sum(x != y for x, y in zip(got[lo:hi], want[lo:hi])) for _, lo, hi in parts[:3]]
        diff[2] -= diff[0] + diff[1]
        diff.append(sum(x != y for x, y in zip(fb_got, fb_want)))
        bad += any(diff) or s["source"] != (host.sx, host.sy)
        print(f"after {at} steps: " + "; ".join(
            f"{n} {'the same' if not d else f'{d} BYTES DIFFER'}" for (n, _, _), d in zip(parts, diff))
            + (f"; the source at {s['source']}" if s["source"] == (host.sx, host.sy)
               else f"; THE SOURCE AT {s['source']}, NOT {(host.sx, host.sy)}"))
        if got != want or fb_got != fb_want:
            for name, g, w in (("state", got, want), ("fb", fb_got, fb_want)):
                open(os.path.join(OUT, f"bad_{at}_{name}_there.bin"), "wb").write(g)
                open(os.path.join(OUT, f"bad_{at}_{name}_host.bin"), "wb").write(w)
    return bad, host, len(stops)


def measure(smoke, host, shots, board=False):
    """the demo, stopped: let go, and by itself for a while. First as it is, then with the CPU
    waiting for the unit after every pass, which times the passes.
    On a board an access over the link holds the CPU for part of a frame, and the step it falls into is the
    longest then: there the longest step's work is taken over a stretch with no access (reset while the demo
    stands at a stop, which is after the step's work is taken), and from border to border the steps are
    counted against the clock"""
    ntsc = peek("ffd306f") & 0x80
    hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728            # the CIAs' clock
    ms = lambda ticks: ticks / hz * 1e3
    a = stats()
    print(f"the state memory's 128 KB through the window: {ms(a['clear']):.2f} ms to clear it at the start (a DMA fill "
          f"for each 2 KB), {ms(a['dump']):.2f} ms to copy it out at a stop "
          f"({a['dump'] / hz * 40.5e6 / 131072:.2f} of the CPU's clocks a byte)")
    m65("poke", "360", "00", "00")
    m65("poke", "362", "00")
    time.sleep(2)
    m65("poke", "35c", "00", "00", "00", "00")  # the longest step's work, and from border to border: from now
    a = stats()
    time.sleep(20)
    b = stats()
    n = b["steps"] - a["steps"]
    secs = (b["began"] - a["began"]) / hz
    ph = [ms(y - x) / n for x, y in zip(a["phases"], b["phases"])]
    refresh = 16.683 if ntsc else 19.968
    worst, quiet = b["worst"], ""
    if board:
        each = round(1e3 * secs / refresh / n)
        print(f"running: {n} steps in {secs:.2f} s, {n / secs:.2f} steps a second ({'NTSC' if ntsc else 'PAL'}); from "
              f"bottom border to bottom border {1e3 * secs / n:.2f} ms on average; {1e3 * secs / refresh:.1f} refreshes "
              f"of {refresh:.3f} ms, {1e3 * secs / refresh - each * n:+.1f} over {each} a step (the two reads hold the CPU)")
        stop_at(b["steps"] + 60)
        m65("poke", "35c", "00", "00")          # the longest step's work: from here, while it stands
        m65("poke", "360", "00", "00")
        m65("poke", "362", "00")
        time.sleep(20)
        worst, quiet = stats()["worst"], " (over 20 s with no access to the machine)"
    else:
        print(f"running: {n} steps in {secs:.2f} s, {n / secs:.2f} steps a second ({'NTSC' if ntsc else 'PAL'}); from "
              f"bottom border to bottom border {1e3 * secs / n:.2f} ms on average, {ms(b['longest']):.2f} ms the longest "
              f"(a refresh is {refresh:.2f} ms: {round(ms(b['longest']) / refresh)} of them)")
    print(f"a step's work: {sum(ph[:7]):.2f} ms on average, {ms(worst):.2f} ms the longest{quiet}; "
          f"then {ph[7]:.2f} ms until the next bottom border")
    print(f"  of it: {ph[0]:.3f} ms the input, the source and the advection queued; {ph[1]:.2f} ms the last picture "
          f"to the screen (DMA, while the MCP advects); {sum(ph[2:6]):.3f} ms the other passes queued "
          f"(two waits for room in the queue among them); {ph[6]:.2f} ms waiting for the unit")
    m65("poke", "364", "01")                    # the passes one by one
    time.sleep(2)
    m65("poke", "35c", "00", "00")
    a = stats()
    time.sleep(20)
    b = stats()
    m65("poke", "364", "00")
    n = b["steps"] - a["steps"]
    secs = (b["began"] - a["began"]) / hz
    ph = [ms(y - x) / n for x, y in zip(a["phases"], b["phases"])]
    model = {k: smoke.S.ms(v) / host.steps for k, v in host.clocks.items()}
    there = {"advect": ph[1] + ph[2], "divergence": ph[3], "solver": ph[4], "gradient": ph[5], "picture": ph[6]}
    dma = ph[1]
    print(f"with a wait for the unit after every pass: {n / secs:.2f} steps a second, a step's work "
          f"{sum(ph[:7]):.2f} ms on average" + ("" if board else f", {ms(b['worst']):.2f} ms the longest"))
    print("  %-12s %10s %10s" % ("a pass", "here, ms", "the model"))
    for k in PASSES:
        print("  %-12s %10.3f %10.3f" % (k, there[k], model[k]))
    print("  %-12s %10.3f %10.3f   (here: from the bottom border to the unit idle; the model: its clocks)"
          % ("a step", sum(ph[:7]), sum(model.values())))
    print(f"  (advect here: from its PRUN queued to the unit idle; the source's program, "
          f"{model['source'] * 1e3:.1f} us by the model, is queued {ph[0]:.3f} ms before that"
          + (f"; THE DMA'S {dma:.2f} ms FOR THE PICTURE OUTLAST THE ADVECTION, and the CPU is back only then)"
             if dma > model["advect"] else ")"))
    if shots:
        for name, wait in (("a", 3.0), ("b", 3.0), ("c", 4.0), ("d", 4.0)):
            time.sleep(wait)
            path = os.path.join(OUT, f"smoke_{name}.png")
            m65("screenshot", "-p", path)
            print(f"a screenshot: {path}")
    c = stats()
    print("the MCP: no command dropped, no bad opcode, no program aborted" if c["complaints"] == 0
          else f"THE MCP COMPLAINED: MSTATUS bits ${c['complaints']:02X} (4 a command dropped, 8 a bad opcode, $20 a program aborted)")


def xemu():
    sys.path.insert(0, HERE)
    import smoke
    build()
    start()
    try:
        wait_started()
        ver = peek("ffdf102")
        if ver < 4:
            sys.exit(f"this Xemu's MCP is MVER {ver}: the demo needs MCP-4")
        bad, host, n = compare(smoke)
        measure(smoke, host, True)
        if bad:
            sys.exit(f"{bad} of {n} stops differ from the host's run")
    finally:
        if not os.environ.get("SMOKE_KEEP"):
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
    raw = os.path.join(OUT, "smoke.bg.raw")         # what the disk's loader would load
    open(raw, "wb").write(open(os.path.join(OUT, "smoke.bg"), "rb").read()[2:])
    m65("load", f"{raw}@{BG:x}")
    m65("prg", "-r", os.path.join(OUT, "smoke.prg"))
    wait_started()


def board():
    sys.path.insert(0, HERE)
    import smoke
    onto_board()
    bad, host, n = compare(smoke)
    measure(smoke, host, False, True)
    if not os.environ.get("SMOKE_KEEP"):
        m65("poke", "ffd3615", "47")            # ESC, on the virtual keyboard
        time.sleep(0.3)
        m65("poke", "ffd3615", "7f")
        time.sleep(9)
        m65("poke", "7fffc", "00")              # (the mark for the disk's loader: there is no disk)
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
        elif args[0] == "input":
            sys.path.insert(0, HERE)
            import smoke
            tried(smoke)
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

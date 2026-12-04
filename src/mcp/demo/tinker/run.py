"""run: builds the TINKER demo and runs it in Xemu, from its disk; or on a MEGA65.

    python3 -I src/mcp/demo/tinker/run.py [build | xemu | edit | board | show]

build: out/tinker.d81 (it starts in the editor). On a MEGA65 with a 512 KB
core that has MCP-4 (release v1.5): MOUNT "TINKER.D81" and BOOT.

xemu (the default): a build that runs level 1 at once, booted in a headless
Xemu ($XEMU, else /Applications/xemu-mcp/xmega65; $XEMU_ARGS "-videostd 1"
for NTSC), stopped at a few numbers of frames and compared, byte for byte,
with the same frames on the host (tinker.py's Host: the MCP's model, the
45GS02's part in Python): the particles (through the MCP's window), the
frame buffer drawn, and the 45GS02's counts. Then it measures.
$TINKER_STOPS: other stops (the first built in).

edit: the editor in Xemu, by its joystick, its keys and the cursor put in
place: parts from the tray, dragged, clicked, turned, resized, removed, the
goal moved, then run; at each stop the level's bytes read back, built on the
host, and the frame buffer and particles compared.

board / show: as xemu over m65rs's link on a MEGA65 at READY (no core
loaded, nothing written to the SD card).
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(HERE, "out")
M65RS = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
XEMU = os.environ.get("XEMU", "/Applications/xemu-mcp/xmega65")
SOCK, PIDFILE = "/tmp/tinker-xemu.sock", "/tmp/tinker-xemu.pid"
LINK = ["-l", SOCK]                             # m65rs's connection: Xemu's socket; on a board, its own choice
STOPS = (30, 120, 200, 300, 420, 600)                          # frames done: the ball rolling, the dominoes, the throw, at rest
                                                #   the last needles swept, falling, down, lying, the banner, again
if os.environ.get("TINKER_STOPS"):
    STOPS = tuple(int(v) for v in os.environ["TINKER_STOPS"].split(","))
FB = (0x60000, 0x70000)
FILES = (("tinker.sht", 0x40000),)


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
    f = os.path.join(OUT, "mem-%d.bin" % os.getpid())             # (one a process: a board and Xemu may run at once)
    m65("save", f"{addr:x}", f"{addr + n:x}", f)
    return open(f, "rb").read()


def build(autorun=False):
    os.makedirs(OUT, exist_ok=True)
    print(run(sys.executable, "-I", os.path.join(HERE, "tinker.py"), OUT).strip())
    inc = ["-I", os.path.join(SRC, "mcp", "include"), "-I", os.path.join(HERE, "..", "show"), "-I", OUT]
    first = ["-DFIRST=%d" % STOPS[0]] if autorun and os.environ.get("TINKER_STOPS") else []    # (the first stop built in)
    first += ["-DDEBUG=1"] if os.environ.get("TINKER_DEBUG") else []
    first += ["-DAUTORUN=1"] if autorun else []
    run("acme", "-f", "cbm", *inc, *first, "--vicelabels", os.path.join(OUT, "tinker.lbl"), "-o", os.path.join(OUT, "tinker.prg"),
        os.path.join(HERE, "tinker.asm"))
    run(M65RS, "basic", "tokenize", "-o", os.path.join(OUT, "autoboot.prg"), os.path.join(HERE, "autoboot.bas"))
    run(sys.executable, "-I", os.path.join(SRC, "memm", "tools", "mkd81.py"), os.path.join(OUT, "tinker.d81"),
        "TINKER", os.path.join(OUT, "autoboot.prg") + "=AUTOBOOT.C65", os.path.join(OUT, "tinker.prg") + "=TINKER",
        *[os.path.join(OUT, n) + "=" + n.upper() for n in ("tinker.sht",)])
    print(f"built {os.path.join(OUT, 'tinker.d81')}")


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
                          os.path.join(OUT, "tinker.d81"), *os.environ.get("XEMU_ARGS", "").split()], cwd="/tmp",
                         stdout=open("/tmp/tinker-xemu.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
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
    while not (peek("ffd3054") & 0x04 and (frames() > 2 or peek(0x362) == 1)):
        if time.time() - t0 > 240:
            print(m65("screenshot", "--plain"))
            sys.exit("the demo did not start within 240 s")
        time.sleep(0.5)


def stop_at(at, wait=180):
    """the game stopped when `at` frames are done: the grid is dumped then"""
    if peek(0x362) == 1 and frames() == at:
        return
    m65("poke", "360", f"{at & 255:02x}", f"{at >> 8:02x}")
    m65("poke", "362", "00")
    t0 = time.time()
    while peek(0x362) != 1:
        if time.time() - t0 > wait:
            sys.exit(f"the demo did not stop at frame {at} (it is at {frames()})")
        time.sleep(0.2)


def window(bank):
    """2 KB of the MCP's state memory, through its window (the game stopped, the unit idle)"""
    m65("poke", "ffdf00e", f"{bank:02x}")
    return mem(0xFFDF800, 2048)


def compare(hb, shots):
    """the game, running since a moment, stopped at STOPS' frames and compared with the host's run;
    left stopped at the last. Returns how many stops differed, and the host"""
    stops = list(STOPS)
    lead = frames() + 90
    if os.environ.get("TINKER_STOPS") and frames() <= stops[0]:
        pass                                            # (the first stop is built in: it comes)
    elif stops[0] < lead:
        stops = [lead] + [s for s in stops if s > lead + 20]
        print(f"the game is at frame {lead - 90} already: the first stop is at {lead}")
    parts, goal = hb.unpack(hb.pack(*hb.LEVEL1))
    host = hb.Host(parts, goal)
    st = hb.stage(host)
    bad = 0
    for at in stops:
        stop_at(at)
        while host.frames < at:
            host.frame()
        drawn = peek(0x36a)
        parts_got = b"".join(window(b) for b in range(2))[:4 * hb.REC * host.n]
        parts_want = bytes(host.raw.reshape(-1))
        fb_got = mem(FB[drawn], 64000)
        ed = mem(0x380, 8)
        fb = hb.marks(hb.compose(host, st), host, 1, ed[1] | ed[2] << 8, ed[3])
        fb_want = hb.fb_bytes(fb)
        sv = mem(0x378, 6)
        nk = len(host.ncand) and host.ncand[-1]
        sv_want = bytes((nk & 255, nk >> 8, int(host.solved()), host.n, len(host.level.caps), len(host.level.links)))
        shown = peek(0x365) | peek(0x366) << 8
        dp = sum(x != y for x, y in zip(parts_got, parts_want))
        df = sum(x != y for x, y in zip(fb_got, fb_want))
        ds = sv != sv_want or shown != host.frames
        bad += bool(dp or df or ds)
        say = lambda n: "the same" if not n else f"{n} BYTES DIFFER"
        print(f"after {at} frames (the level's frame {shown}): the particles {say(dp)}; the frame buffer {say(df)}; "
              f"the 45GS02's counts " + ("the same" if not ds else f"DIFFER: {sv.hex()} frame {shown}, the host "
                                         f"{sv_want.hex()} frame {host.frames}") +
              f"; target at {host.pixels()[host.level.target]}{', solved' if host.solved() else ''}")
        if dp or df:
            for name, x, y in (("parts", parts_got, parts_want), ("fb", fb_got, fb_want)):
                open(os.path.join(OUT, f"bad_{at}_{name}_there.bin"), "wb").write(x)
                open(os.path.join(OUT, f"bad_{at}_{name}_host.bin"), "wb").write(y)
        if shots:
            hb.png(os.path.join(OUT, f"tinker_{at}.png"), hb.A.PAL[fb].repeat(2, 0).repeat(2, 1))
            m65("screenshot", "-p", os.path.join(OUT, f"tinker_{at}_screen.png"))
    return bad, host, len(stops)


def measure(host):
    """the demo, stopped: let go, and by itself for a while with nothing touching the machine"""
    ntsc = peek("ffd306f") & 0x80
    hz = 27e6 * 65 / 1716 if ntsc else 27e6 * 63 / 1728            # the CIAs' clock
    at = frames()
    m65("poke", "35c", "00", "00")                                 # the longest frame's work: from here, while it stands
    n = int(os.environ.get("TINKER_MEASURE", 700 if ntsc else 600))  # (from the last stop: no restart of the cave in it)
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
    worst_at = peek(0x35e) | peek(0x35f) << 8
    c = peek(0x347)
    m65("poke", "360", "00", "00")                                 # (and on: it stands at a stop, where it reads no key)
    m65("poke", "362", "00")
    print(f"running: {n} frames in {secs:.1f} s by the host's clock, {n / secs:.1f} frames a second "
          f"({'NTSC' if ntsc else 'PAL'}: a refresh is {1e3 / (59.94 if ntsc else 50.12):.2f} ms)")
    print(f"a frame's work (the pairs, the MCP's steps, the stage and the parts to the screen): {last / hz * 1e3:.2f} ms "
          f"the last, {worst / hz * 1e3:.2f} ms the longest over that while (the game's frame {worst_at}); of it the MCP's steps "
          f"{host.clocks / max(host.frames, 1) / 40.5e3:.3f} ms by the model")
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
    import tinker
    build(autorun=True)
    start()
    try:
        wait_started()
        bad, host, n = compare(tinker, True)
        measure(host)
        if bad:
            sys.exit(f"{bad} of {n} stops differ from the host's run")
    finally:
        if not os.environ.get("TINKER_KEEP"):
            stop()


# ---------------------------------------------------------------- the editor
def label(name):
    for l in open(os.path.join(OUT, "tinker.lbl")):
        f = l.split()
        if len(f) == 3 and f[2] == "." + name:
            v = f[1]
            return int(v.split(":")[1], 16)
    raise KeyError(name)


def halt():
    """the game stopped at the end of its frame"""
    m65("poke", "363", "01")
    t0 = time.time()
    while peek(0x362) != 1:
        if time.time() - t0 > 30:
            sys.exit("the game did not stop")
        time.sleep(0.1)


def go(secs=0.3):
    """on again for a while, then stopped"""
    m65("poke", "362", "00")
    time.sleep(secs)
    halt()


def state(hb):
    """the editor as it stands: mode, cursor, held part, the level's bytes"""
    ed = mem(0x380, 8)
    lv = mem(label("level"), 1 + 8 * hb.MAXPARTS + 8)
    n = lv[0]
    return ed[0], ed[1] | ed[2] << 8, ed[3], (None if ed[4] == 255 else ed[4]), lv[:1 + 8 * n + 8]


def place(x, y):
    """the cursor put there, the game stopped"""
    m65("poke", "381", f"{x & 255:02x}", f"{x >> 8:02x}", f"{y:02x}")


class Edit:
    def __init__(self, hb):
        self.hb, self.bad, self.n = hb, 0, 0

    def check(self, what, run_frames=None):
        """the stopped game against the host: its level built (and run, running), drawn with the editor's marks"""
        hb = self.hb
        mode, cx, cy, held, data = state(hb)
        parts, goal = hb.unpack(data)
        host = hb.Host(parts, goal)
        t = peek(0x365) | peek(0x366) << 8
        while host.frames < t:
            host.frame()
        drawn = peek(0x36a)
        got = b"".join(window(b) for b in range(2))[:4 * hb.REC * host.n]
        dp = sum(x != y for x, y in zip(got, bytes(host.raw.reshape(-1))))
        fb = hb.marks(hb.compose(host, hb.stage(host)), host, mode, cx, cy, held)
        fb_got = mem(FB[drawn], 64000)
        df = sum(x != y for x, y in zip(fb_got, hb.fb_bytes(fb)))
        say = lambda n: "the same" if not n else f"{n} BYTES DIFFER"
        names = [hb.KINDS[k][0] for k, *_ in parts]
        print(f"{what}: {'running, frame %d' % t if mode else 'editing'}, cursor ({cx}, {cy}), "
              f"held {held}, {len(parts)} parts (last: {names[-1] if names else '-'} {parts[-1][1:5] if parts else ''}), "
              f"goal {goal}: particles {say(dp)}, frame buffer {say(df)}")
        self.n += 1
        if dp or df:
            self.bad += 1
            tag = what.split()[0]
            hb.png(os.path.join(OUT, f"edit_{self.n}_{tag}_host.png"), hb.A.PAL[fb].repeat(2, 0).repeat(2, 1))
            m65("screenshot", "-p", os.path.join(OUT, f"edit_{self.n}_{tag}_screen.png"))
        return mode, cx, cy, held, parts, goal


def edit():
    sys.path.insert(0, HERE)
    import tinker as hb
    build()
    start()
    e = Edit(hb)
    expect = lambda ok, what: ok or (print("  NOT AS EXPECTED: " + what), setattr(e, "bad", e.bad + 1))
    try:
        wait_started()
        halt()
        mode, cx, cy, held, parts, goal = e.check("started")
        expect(mode == 0 and (cx, cy) == (160, 100) and len(parts) == 13, "editing, the cursor in the middle, level 1")
        m65("joy", "2", "right", "down")
        go(0.5)
        m65("joy", "2", "none")
        mode, cx2, cy2, *_ = e.check("joystick right and down")
        expect(cx2 > cx + 20 and cy2 > cy + 20, "the cursor moved right and down")
        place(30, 12)                                               # the tray's ball
        m65("joy", "2", "fire")
        go()
        mode, cx, cy, held, parts, goal = e.check("pressed on the ball icon")
        expect(held == 13 and parts[13][:5] == (1, 48, 40, 0, 0), "a new ball, held, at (48, 40)")
        m65("poke", "35c", "00", "00")                              # the longest frame from here: dragging
        for x in range(60, 121, 4):
            place(x, 60)
            go(0.05)
        worst = peek(0x35c) | peek(0x35d) << 8
        hz = 27e6 * 65 / 1716 if peek("ffd306f") & 0x80 else 27e6 * 63 / 1728
        print(f"  dragging (the level built again each frame it moves): the longest frame's work {worst / hz * 1e3:.2f} ms")
        mode, cx, cy, held, parts, goal = e.check("dragged")
        expect(held == 13 and parts[13][1:3] == (138, 88), "the ball at (138, 88)")
        m65("joy", "2", "none")                                     # let go
        go()
        mode, cx, cy, held, parts, goal = e.check("let go")
        expect(held is None and parts[13][1:3] == (138, 88), "put down")
        place(62, 12)                                               # the tray's plank: a click
        m65("joy", "2", "fire")
        go(0.2)
        m65("joy", "2", "none")
        go(0.2)
        place(200, 60)
        go()
        mode, cx, cy, held, parts, goal = e.check("plank clicked, the cursor moved")
        expect(held == 14 and parts[14][:5] == (3, 200, 88, 0, 48), "a plank following the cursor at (200, 88)")
        m65("joy", "2", "fire")                                     # a click puts it down
        go(0.2)
        m65("joy", "2", "none")
        go(0.2)
        place(200, 88)                                              # on it
        go()
        m65("type", "..+")                                          # turned 16, bigger
        go()
        mode, cx, cy, held, parts, goal = e.check("put down, turned, bigger")
        expect(held is None and parts[14][:5] == (3, 200, 88, 16, 56), "the plank turned 16, size 56")
        place(140, 90)                                              # on the ball: removed
        go()
        m65("type", "~T")
        go()
        mode, cx, cy, held, parts, goal = e.check("DEL on the ball")
        expect(len(parts) == 14 and parts[13][0] == 3, "the ball gone, the plank 14th")
        place(240, 60)
        go()
        m65("type", "g")
        go()
        mode, cx, cy, held, parts, goal = e.check("goal moved")
        expect(goal == (226, 50, 254, 70), "the goal around (240, 60)")
        place(200, 88)
        go()
        m65("type", "f<-")
        go()
        mode, cx, cy, held, parts, goal = e.check("plank fixed, turned back 1, smaller")
        expect(parts[13] == (3, 200, 88, 15, 48, hb.FIXED), "the plank fixed, angle 15, size 48")
        m65("type", " ")
        go()
        m65("poke", "360", "3c", "00")                              # stop at its 60th frame
        m65("poke", "362", "00")
        t0 = time.time()
        while peek(0x362) != 1 or (peek(0x365) | peek(0x366) << 8) != 60:
            if time.time() - t0 > 60:
                sys.exit("it did not run to frame 60")
            time.sleep(0.2)
        m65("poke", "360", "00", "00")
        e.check("running")
        m65("type", " ")
        go()
        mode, *_ = e.check("back to the editor")
        expect(mode == 0, "editing")
        m65("type", "l")
        go()
        mode, cx, cy, held, parts, goal = e.check("level 1 again")
        expect(hb.pack(parts, goal) == hb.pack(*hb.LEVEL1), "level 1 as it was")
        print(f"{e.n} stops; " + ("all the same" if not e.bad else f"{e.bad} NOT THE SAME"))
        if e.bad:
            sys.exit(1)
    finally:
        if not os.environ.get("TINKER_KEEP"):
            stop()


def raw(name):
    """a file of the disk without its two bytes of address: what the disk's loader would load"""
    f = os.path.join(OUT, name + ".raw")
    open(f, "wb").write(open(os.path.join(OUT, name), "rb").read()[2:])
    return f


def onto_board(autorun=True):
    """the game into a MEGA65's memory over the link, and started: the machine at READY with MCP-4"""
    build(autorun)
    LINK[:] = []
    core = [l for l in m65("info").splitlines() if l.startswith("core:")]
    if peek("ffdf101") != 0x4D or peek("ffdf102") < 4:
        sys.exit(f"the machine's {core[0] if core else 'core'} has no MCP-4: load one that has (this does not)")
    if not ready():
        sys.exit("the machine is not at BASIC's READY: nothing done")
    print(core[0])
    for name, at in FILES:                      # the sheet
        m65("load", f"{raw(name)}@{at:x}")
    m65("prg", "-r", os.path.join(OUT, "tinker.prg"))
    wait_started()


def board():
    sys.path.insert(0, HERE)
    import tinker
    onto_board()
    bad, host, n = compare(tinker, False)
    measure(host)
    if not os.environ.get("TINKER_KEEP"):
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
        elif args[0] == "edit":
            edit()
        elif args[0] == "show":
            onto_board(False)
            print("running on the MEGA65")
        else:
            sys.exit(__doc__)
    except subprocess.CalledProcessError as e:          # (a tool's own message, not a traceback)
        sys.exit(f"{os.path.basename(str(e.cmd))} failed:\n{(e.stderr or e.stdout or '').strip()}")


if __name__ == "__main__":
    main()

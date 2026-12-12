"""ftpctest: FTPC, the FTP client, in Xemu with an FTP server behind its network.

    python3 -I ftpctest.py [--keep]

The other end of the cable is the container of FTPD's test (the memm
repository: tools/ftpnet, and its ftptest.py for the card image and Xemu's
start) with pyftpdlib's FTP server in it (tools/server.py). Xemu runs as an
ordinary MEGA65, without the 512 KB core's extended memory.

The program is driven by keys (m65rs type) and judged by what is on its
screen (read out of the screen's memory), by what a second reader finds on
the card image (the memm repository's tools/fatcheck.py), and by what the
server has in its directory afterwards.

Needs Docker, m65rs (MEGA65 Studio), the memm repository beside this one
($MEMM), and an Xemu with -ethertap tcp: ($XEMU).
--keep leaves Xemu and the container running at the end.
"""
import hashlib
import importlib.util
import os
import random
import re
import secrets
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MEMM = os.environ.get("MEMM", os.path.expanduser("~/Documents/GitHub/memm"))
spec = importlib.util.spec_from_file_location("ftptest", os.path.join(MEMM, "ftptest.py"))
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)
ft.WORK = WORK = "/tmp/ftpc-test"
ft.SOCK, ft.PIDFILE = WORK + "/xemu.sock", WORK + "/xemu.pid"
ft.IMAGE = "memm-ftpnet"                      # (what make_card runs mtools in)
CONTAINER, IMAGE, PORT = "ftpc-ftpnet", "ftpc-ftpnet", 6566
DISK = os.path.join(HERE, "out", "ftpc.d81")
USER, PASSWORD = "tester", secrets.token_hex(5)
failed = ft.failed
m65, docker = ft.m65, ft.docker

# what the server has: name -> (seed, length), or the name of a file in the card's reference directory
SERVED = {"random.bin": (11, 70001), "empty.dat": (12, 0), "one.bin": (13, 1), "sector.bin": (14, 512),
          "A long name on the server, longer than the panel.bin": (15, 5000), "Games/notes.txt": (16, 300),
          "pub/readme.txt": (17, 1234), "big.dat": (18, 1500000), "m1.bin": (31, 100), "m2.bin": (32, 5000),
          "m3.bin": (33, 66000), "Tree/a.txt": (21, 700), "Tree/Sub/b.bin": (22, 40000), "Tree/Sub/zero.dat": (23, 0),
          "Tree/Sub/Deep/c.bin": (24, 9000)}
TREE = ["a.txt", "Sub/b.bin", "Sub/zero.dat", "Sub/Deep/c.bin", "Sub/Deep/Disk two.d81"]    # (and the empty Tree/Empty)


def ok(what, good, more=""):
    print(("PASS " if good else "FAIL ") + what + (": " + more if more and not good else ""))
    if not good:
        failed.append(what)
    return good


def rows():
    """the screen: 25 rows of (text, the places that are reversed)"""
    m65("save", "--no-pause", "0x0800", "0x0fd0", WORK + "/screen.bin")
    b = open(WORK + "/screen.bin", "rb").read()[:2000]
    out = []
    for r in range(25):
        text, rev = "", []
        for c in b[r * 80:r * 80 + 80]:
            rev.append(c >= 128)
            c &= 127
            text += ("@" if c == 0 else chr(c + 96) if c < 27 else "[" if c == 27 else "]" if c == 29 else chr(c) if 32 <= c < 64
                     else "-" if c == 64 else chr(c) if c < 91 else "|" if c == 93 else "_" if c == 100 else "+")
        out.append((text, rev))
    return out


def panel(side, got=None):
    """a panel's rows: (name, length or <DIR>, under the bar)"""
    got = got or rows()
    x = 40 * side
    return [(t[x + 1:x + 28].rstrip(), t[x + 29:x + 39].strip(), rev[x + 1]) for t, rev in got[2:22]]


def marked(side):
    """the names of a panel's rows that show as marked"""
    x = 40 * side
    return [t[x + 1:x + 28].rstrip() for t, _ in rows()[2:22] if t[x + 28] == "*"]


def foot(side):
    return rows()[22][0][40 * side + 2:40 * side + 39].strip("-").strip()


def status():
    return rows()[23][0].strip()


def head(side):
    return rows()[1][0][40 * side + 2:40 * side + 39].strip("-").strip()


def wait(what, test, seconds=30):
    t0 = time.time()
    while True:
        try:
            good = test()
        except subprocess.CalledProcessError:
            good = False
        if good:
            return ok(what, True)
        if time.time() - t0 > seconds:
            got = rows()
            ok(what, False, "the screen:\n" + "\n".join("    " + t.rstrip() for t, _ in got))
            return False
        time.sleep(0.3)


def says(what, pattern, seconds=30):
    return wait(what, lambda: re.search(pattern, status()), seconds)


def key(text):
    m65("type", text)
    time.sleep(0.15)


def select(side, name):
    """the bar of panel side onto the entry of that name (as the panel shows it)"""
    key("~R" if side else "~L")
    key("~H")
    for _ in range(400):
        under = [n for n, _, bar in panel(side) if bar]
        if under and under[0] == (name if len(name) < 28 else name[:26] + ">"):
            return True
        before = under
        key("~D")
        if [n for n, _, bar in panel(side) if bar] == before:
            break
    ok(f"the bar onto {name}", False, f"panel {side} has no such entry:\n" + "\n".join("    " + str(p) for p in panel(side)))
    return False


def served(name):
    if name.endswith(".d81"):
        return open(WORK + "/ref/MEMM.D81", "rb").read()
    v = SERVED[name]
    return random.Random(v[0]).randbytes(v[1])


def card_dirs():
    """the directories on the card image: their paths in capitals"""
    fat = ft.fatcheck().Fat(WORK + "/sd.img")
    out = set()

    def walk(first, who):
        for name, short, attr, cl, size in fat.entries(first, who or "/"):
            if attr & 0x10 and name not in (".", ".."):
                out.add((who + "/" + name).upper().lstrip("/"))
                walk(cl, who + "/" + name)
    walk(fat.root, "")
    return out


def server_tree(where):
    """what the server has below a directory: {PATH: its bytes, or None for a directory}"""
    r = subprocess.run(["docker", "exec", CONTAINER, "python3", "-c", "import os, sys, json, base64\nout = {}\n"
                        f"top = '/srv/{where}'\nfor d, ds, fs in os.walk(top):\n"
                        "    for n in ds: out[os.path.relpath(os.path.join(d, n), top).upper()] = None\n"
                        "    for n in fs: out[os.path.relpath(os.path.join(d, n), top).upper()] = "
                        "base64.b64encode(open(os.path.join(d, n), 'rb').read()).decode()\n"
                        "print(json.dumps(out))"], capture_output=True, text=True)
    if r.returncode:
        return {"?": r.stderr[:200]}
    import base64
    import json
    return {k: None if v is None else base64.b64decode(v) for k, v in json.loads(r.stdout).items()}


def ref_tree(where):
    """the same of the card's reference directory"""
    out, top = {}, os.path.join(WORK, "ref", where)
    for d, ds, fs in os.walk(top):
        for n in ds:
            out[os.path.relpath(os.path.join(d, n), top).upper()] = None
        for n in fs:
            out[os.path.relpath(os.path.join(d, n), top).upper()] = open(os.path.join(d, n), "rb").read()
    return out


def differ(a, b):
    """how two trees differ, in a few words ('' if they do not)"""
    out = [f"{k} only in the first" for k in a if k not in b] + [f"{k} only in the second" for k in b if k not in a]
    out += [f"{k} differs" for k in a if k in b and a[k] != b[k]]
    return "; ".join(out[:6])


def on_card():
    """what a second reader finds on the card image: FAT object, {PATH: (cluster, length)}, the mistakes it sees"""
    fc = ft.fatcheck()
    fat = fc.Fat(WORK + "/sd.img")
    files, free = fat.check()
    return fc, fat, {k.upper().lstrip("/"): v for k, v in files.items()}, list(fat.errors)


def card_has(what, path, want, one_piece=False):
    fc, fat, files, wrong = on_card()
    if wrong:
        return ok(what, False, "the card's file system: " + "; ".join(wrong[:5]))
    if path.upper() not in files:
        return ok(what, False, f"{path} is not on the card")
    if fat.bytes_of(*files[path.upper()]) != want:
        return ok(what, False, f"{path} on the card is not what the server has")
    if one_piece and fc.pieces(fat, files[path.upper()][0]) != 1:
        return ok(what, False, f"the disk image {path} is in pieces")
    return ok(what, True)


def server_has(what, path, want):
    r = subprocess.run(["docker", "exec", CONTAINER, "cat", "/srv/" + path], capture_output=True)
    return ok(what, r.returncode == 0 and r.stdout == want,
              f"/srv/{path}: " + (r.stderr.decode()[:100] if r.returncode else f"{len(r.stdout)} bytes, not the {len(want)} of the card's file"))


def start():
    """Xemu as an ordinary MEGA65 (no extended memory) with the program's disk in the drive, up to BASIC's READY"""
    ft.stop()
    time.sleep(0.3)
    p = subprocess.Popen([ft.XEMU, "-headless", "-besure", "-fastboot", "-uartmon", ft.SOCK, "-8", DISK, "-sdimg", WORK + "/sd.img",
                          "-ethertap", f"tcp:127.0.0.1:{PORT}"], cwd=WORK, stdout=open(WORK + "/xemu.log", "w"),
                         stderr=subprocess.STDOUT, start_new_session=True)
    open(ft.PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            break
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    else:
        sys.exit(f"{ft.XEMU} did not answer")
    for _ in range(60):
        if any(l == "READY." for l in ft.screen()):
            return
        time.sleep(0.5)
    sys.exit("Xemu did not get to BASIC")


def serve(*options):
    """the FTP server in the container, started (again)"""
    docker("exec", CONTAINER, "python3", "-c", "import os, signal\nfor p in os.listdir('/proc'):\n"
           "    if p.isdigit() and int(p) != os.getpid() and b'server.py' in open(f'/proc/{p}/cmdline', 'rb').read():\n"
           "        os.kill(int(p), signal.SIGKILL)")
    time.sleep(0.5)
    subprocess.run(["docker", "exec", "-d", "-e", "FTP_USER=" + USER, "-e", "FTP_PASS=" + PASSWORD, CONTAINER,
                    "python3", "/tools/server.py", *options], check=True)
    port = options[options.index("--port") + 1] if "--port" in options else "21"
    for _ in range(40):
        if docker("exec", CONTAINER, "python3", "-c",
                  f"import socket; print(socket.create_connection(('10.65.0.1', {port}), 2).recv(99)[:3])").stdout.startswith("b'220"):
            return
        time.sleep(0.25)
    sys.exit("the FTP server in the container did not start")


def login(user, password, what, pattern=r"^Connected", address="10.65.0.1"):
    key("~1")
    for field, text in (("address", address), ("User", user), ("Password", password)):
        if not wait(f"F1 asks: {field}", lambda: field in status(), 10):
            return False
        key("~T" * 30 + text + "~M")
    return says(what, pattern, 40)


def copy(what, side, name, seconds=120):
    if not select(side, name):
        return False
    key("~5")
    return says(what, r"^Copied\.", seconds)


def main():
    keep = "--keep" in sys.argv
    if not os.path.exists(ft.XEMU):
        sys.exit(f"no Xemu at {ft.XEMU}")
    if docker("version").returncode:
        sys.exit("no Docker: it runs the other end of the network")
    subprocess.run(["sh", os.path.join(HERE, "build.sh")], check=True, stdout=subprocess.DEVNULL)
    os.makedirs(WORK, exist_ok=True)
    for image, where in (("memm-ftpnet", os.path.join(MEMM, "tools", "ftpnet")), (IMAGE, os.path.join(HERE, "tools"))):
        r = docker("build", "-q", "-t", image, where)
        if r.returncode:
            sys.exit(f"the container's image {image} did not build:\n{r.stderr}")
    ft.make_card()
    docker("rm", "-f", CONTAINER)
    r = docker("run", "-d", "--rm", "--name", CONTAINER, "--cap-add", "NET_ADMIN", "--device", "/dev/net/tun",
               "-p", f"127.0.0.1:{PORT}:6565", "-v", f"{HERE}/tools:/tools:ro", "-v", f"{WORK}/ref:/ref:ro", IMAGE)
    if r.returncode:
        sys.exit(f"the container did not start:\n{r.stderr}")
    try:
        for _ in range(40):
            if "listening" in docker("logs", CONTAINER).stdout:
                break
            time.sleep(0.25)
        fill = "import random, os\n" + "".join(
            f"os.makedirs(os.path.dirname('/srv/{n}'), exist_ok=True); open('/srv/{n}', 'wb').write(random.Random({s}).randbytes({l}))\n"
            for n, (s, l) in SERVED.items()) + ("import shutil; shutil.copyfile('/ref/MEMM.D81', '/srv/Games/Disk one.d81')\n"
                                                "shutil.copyfile('/ref/MEMM.D81', '/srv/Tree/Sub/Deep/Disk two.d81'); os.mkdir('/srv/Tree/Empty')\n")
        r = docker("exec", CONTAINER, "python3", "-c", fill)
        if r.returncode:
            sys.exit(f"the server's files were not made:\n{r.stderr}")
        serve()
        start()
        m65("type", 'run"ftpc"~M')

        # --- the start
        wait("it starts, and the network gives it an address", lambda: "FTPC" in rows()[0][0] and "10.65.0.65" in rows()[0][0], 40)
        left = {n: l for n, l, _ in panel(0)}
        ok("the left panel: the card's root, directories first", left.get("FTPTEST") == "<DIR>" and left.get("BIG.BIN") == "300000"
           and head(0) == "SD:/" and panel(0)[0][1] == "<DIR>", str(panel(0)[:8]))
        ok("the right panel says that there is no server yet", "no server" in head(1), head(1))
        key("~5")
        says("F5 without a server", r"^No server yet")

        # --- a server that is none, a wrong password
        key("~1")
        wait("F1 asks for the address", lambda: "address" in status(), 10)
        key("10.65.0~M")
        key("~M~M")
        says("an address that is none", r"^That is no address")
        key("~1")
        key("~T" * 12 + "10.65.0.77~M~M~M")
        says("an address nobody has", r"^No machine answers", 20)
        for bad in ("10.65.0.1:0", "10.65.0.1:65536", "10.65.0.1:", "10.65.0.1:21x"):
            key("~1")
            key("~T" * 20 + bad + "~M~M~M")
            says(f"{bad} is no address with a port", r"^That is no address", 20)
        key("~1")
        key("~T" * 20 + "10.65.0.1:2121~M~M~M")
        says("a port nobody listens at: the program names it", r"^No FTP server answers there, at port 2121\.", 30)
        login(USER, "wrong" + PASSWORD[:3], "a wrong password is refused, and the server's words show", r"^The server refuses: 530")
        ok("still no server in the right panel", "no server" in head(1), head(1))

        # --- logging in, the listing
        login(USER, PASSWORD, "logging in with the right one")
        right = {n: l for n, l, _ in panel(1)}
        ok("the right panel: the server's directory, with lengths", right.get("Games") == "<DIR>" and right.get("pub") == "<DIR>"
           and right.get("random.bin") == "70001" and right.get("empty.dat") == "0" and right.get("big.dat") == "1500000"
           and right.get("A long name on the server,>") == "5000" and head(1) == "10.65.0.1 /", f"{head(1)} {panel(1)[:9]}")
        names = [n for n, l, _ in panel(1) if n]
        ok("in order: directories, then names without regard to capitals",
           names == ["Games", "pub", "Tree", "A long name on the server,>", "big.dat", "empty.dat", "m1.bin", "m2.bin", "m3.bin",
                     "one.bin", "random.bin", "sector.bin"], str(names))

        # --- from the server to the card
        for name in ("random.bin", "empty.dat", "one.bin", "sector.bin"):
            if copy(f"{name} copied to the card", 1, name):
                card_has(f"{name} on the card is the server's, byte for byte", name, served(name))
        long_name = "A long name on the server, longer than the panel.bin"
        if copy("a file with a long name copied", 1, long_name):
            card_has("it has its whole name on the card", long_name, served(long_name))
        ok("the left panel shows what came (Hyppo gives names in capitals)", select(0, "RANDOM.BIN") and select(0, "SECTOR.BIN"))
        t0 = time.time()
        if copy("1.5 MB copied to the card", 1, "big.dat", 300):
            print(f"     ({1500000 / 1024 / (time.time() - t0):.0f} KB/s as the test's clock has it, Xemu's speed)")
            card_has("it is the server's, byte for byte", "big.dat", served("big.dat"))

        # --- directories on the server
        select(1, "Games")
        key("~M")
        wait("RETURN enters a directory on the server", lambda: head(1) == "10.65.0.1 /Games", 20)
        ok("it has the way up first", [n for n, _, _ in panel(1) if n] == ["..", "Disk one.d81", "notes.txt"], str(panel(1)[:4]))
        if copy("a disk image copied to the card", 1, "Disk one.d81", 300):
            card_has("it is the server's, and in one piece", "Disk one.d81", open(WORK + "/ref/MEMM.D81", "rb").read(), one_piece=True)
        select(1, "..")
        key("~M")
        wait("the way up leads back", lambda: head(1) == "10.65.0.1 /", 20)

        # --- from the card to the server
        select(0, "FTPTEST")
        key("~M")
        wait("RETURN enters a directory on the card", lambda: head(0) == "SD:/FTPTEST", 20)
        for name, ref in (("A LONG NAME WITH SPACES.BIN", "FTPTEST/A long name with spaces.bin"), ("EMPTY.DAT", "FTPTEST/EMPTY.DAT"),
                          ("ONE.BIN", "FTPTEST/ONE.BIN"), ("SECTOR.BIN", "FTPTEST/SECTOR.BIN"), ("EXACT.BIN", "FTPTEST/EXACT.BIN")):
            want = open(WORK + "/ref/" + ref, "rb").read()
            if not select(0, name):
                continue
            key("~5")
            if says(f"{name} copied to the server", r"^Copied\.", 60):
                listing = docker("exec", CONTAINER, "ls", "/srv").stdout.split("\n")
                server_has(f"{name} on the server is the card's, byte for byte", name if name in listing else name.lower(), want)
        select(0, "..")
        key("~M")
        wait("the way up leads back to the card's root", lambda: head(0) == "SD:/", 20)
        if copy("300,000 bytes copied to the server", 0, "BIG.BIN", 200):
            server_has("they are the card's", "BIG.BIN", open(WORK + "/ref/BIG.BIN", "rb").read())
        ok("the right panel shows what came", "BIG.BIN" in {n for n, _, _ in panel(1)}, str(panel(1)))

        # --- a file that is there already
        docker("exec", CONTAINER, "python3", "-c", "import random; open('/srv/random.bin', 'wb').write(random.Random(99).randbytes(4321))")
        key("~3")
        wait("F3 reads both sides again", lambda: dict((n, l) for n, l, _ in panel(1)).get("random.bin") == "4321", 20)
        select(1, "random.bin")
        key("~5")
        says("a file the card has already: asked first", r"Replace it\? \(Y/N\)")
        key("n")
        time.sleep(1)
        card_has("N: the card's file stays", "random.bin", served("random.bin"))
        key("~5")
        says("asked again", r"Replace it\? \(Y/N\)")
        key("y")
        if says("Y: copied", r"^Copied\.", 60):
            card_has("and the card has the new one", "random.bin", random.Random(99).randbytes(4321))

        # --- stopping a copy
        select(1, "big.dat")
        key("~5")
        says("the big file again: asked", r"Replace it\? \(Y/N\)")
        key("y")
        wait("it is being copied", lambda: status().startswith("Copying big.dat") and "%" in status(), 30)
        key("~C")
        says("RUN/STOP stops the copy", r"^Stopped: not copied", 30)
        card_has("the card still has the old file, whole", "big.dat", served("big.dat"))
        select(1, "one.bin")
        key("~5")
        says("after that: a copy asks as before", r"Replace it\? \(Y/N\)")
        key("y")
        says("and works as before", r"^Copied\.", 60)

        # --- marks: several files at once
        for name in ("m1.bin", "m2.bin", "m3.bin"):
            select(1, name)
            key(" ")
        ok("SPACE marks the entry under the bar, and the bar goes on", marked(1) == ["m1.bin", "m2.bin", "m3.bin"]
           and [n.lower() for n, _, bar in panel(1) if bar] == ["one.bin"] and "3 marked" in foot(1), f"{marked(1)} {foot(1)}")
        select(1, "m2.bin")
        key(" ")
        ok("SPACE again takes the mark away", marked(1) == ["m1.bin", "m3.bin"] and "2 marked" in foot(1), f"{marked(1)} {foot(1)}")
        key("~U ")
        key("~5")
        if says("F5 copies what is marked, and says how many", r"^3 copied\.$", 120):
            for name in ("m1.bin", "m2.bin", "m3.bin"):
                card_has(f"{name} on the card is the server's", name, served(name))
        ok("the marks are gone, the card's panel has the files", not marked(1) and "marked" not in foot(1)
           and {"M1.BIN", "M2.BIN", "M3.BIN"} <= {n for n, _, _ in panel(0)}, f"{marked(1)} {foot(1)}")
        key("~R*")
        n = len([x for x, _, _ in panel(1) if x and x != ".."])
        ok("* marks all of the panel", len(marked(1)) == n and f"{n} marked" in foot(1), f"{marked(1)} {foot(1)}")
        key("*")
        ok("* again: none", not marked(1) and "marked" not in foot(1), f"{marked(1)} {foot(1)}")
        docker("exec", CONTAINER, "python3", "-c", "import random\nfor n, s in (('m1.bin', 41), ('m2.bin', 42), ('m3.bin', 43)):\n"
               "    open('/srv/' + n, 'wb').write(random.Random(s).randbytes(3000))")
        for name in ("m1.bin", "m2.bin", "m3.bin"):
            select(1, name)
            key(" ")
        key("~5")
        says("of several files, one that is there already is asked about by name", r"^m1\.bin is there already\. Replace it\? \(Y/N, A: all\)")
        key("n")
        says("N: the next one is asked about", r"^m2\.bin is there already")
        key("a")
        if says("A: that one and all after it are replaced", r"^2 copied, 1 not replaced\.$", 120):
            card_has("the one not replaced is the old one", "m1.bin", served("m1.bin"))
            card_has("the second is the new one", "m2.bin", random.Random(42).randbytes(3000))
            card_has("the third too", "m3.bin", random.Random(43).randbytes(3000))

        # --- a directory with all that is in it, from the server
        select(1, "Tree")
        key("~5")
        if says("F5 on a directory copies it with all that is in it", r"^5 copied\.$", 400):
            for name in TREE:
                card_has(f"Tree/{name} on the card is the server's" + (", in one piece" if name.endswith(".d81") else ""),
                         "TREE/" + name, served(name if name.endswith(".d81") else "Tree/" + name), one_piece=name.endswith(".d81"))
            ok("its directories are on the card, the empty one too", {"TREE", "TREE/SUB", "TREE/SUB/DEEP", "TREE/EMPTY"} <= card_dirs(),
               str(sorted(card_dirs())))
        ok("the panels are where they were", head(0) == "SD:/" and head(1) == "10.65.0.1 /" and "TREE" in {n for n, _, _ in panel(0)}
           and "Tree" in {n for n, _, _ in panel(1)}, f"{head(0)} | {head(1)}")
        select(1, "Tree")
        key("~5")
        says("the same again: a file that is there is asked about", r"^a\.txt is there already")
        key("a")
        wait("the disk image in it is on its way", lambda: status().startswith("Copying file") and "Disk two" in status(), 200)
        key("~C")
        says("RUN/STOP ends all of it", r"copied, 1 not\. The last: Stopped: not copied\.", 60)
        card_has("the card still has the old disk image, whole", "TREE/Sub/Deep/Disk two.d81", served("x.d81"), one_piece=True)

        # --- a directory from the card to the server
        select(0, "FTPTEST")
        key("~5")
        if says("a directory of the card to the server", r"^6 copied\.$", 300):
            ok("the server has all of it (in the card's capitals)", not differ(ref_tree("FTPTEST"), server_tree("FTPTEST")),
               differ(ref_tree("FTPTEST"), server_tree("FTPTEST")))
        docker("exec", CONTAINER, "sh", "-c", "for f in /srv/FTPTEST/*.BIN '/srv/FTPTEST/SUB DIR/'*; do echo changed > \"$f\"; done")
        select(0, "FTPTEST")
        key("~5")
        says("again: the server's directory is there, its files are asked about", r"^A LONG NAME WITH SPACES\.BIN is there already")
        key("n")
        says("the next", r"^EMPTY\.DAT is there already")
        key("a")
        if says("all but the first replaced", r"^5 copied, 1 not replaced\.$", 300):
            want = ref_tree("FTPTEST")
            want["A LONG NAME WITH SPACES.BIN"] = b"changed\n"
            ok("and the server has them so", not differ(want, server_tree("FTPTEST")), differ(want, server_tree("FTPTEST")))
        select(1, "pub")
        key("~M")
        wait("into another directory of the server", lambda: head(1) == "10.65.0.1 /pub", 20)
        select(0, "BIG.BIN")
        key(" ")
        select(0, "TREE")
        key(" ")
        key("~5")
        if says("a marked file and a marked directory go together", r"^6 copied\.$", 400):
            got = server_tree("pub")
            want = {"README.TXT": served("pub/readme.txt"), "BIG.BIN": open(WORK + "/ref/BIG.BIN", "rb").read(), "TREE": None,
                    "TREE/SUB": None, "TREE/SUB/DEEP": None, "TREE/EMPTY": None}
            want.update({"TREE/" + n.upper(): served(n if n.endswith(".d81") else "Tree/" + n) for n in TREE})
            ok("the server has them, the directories in directories and the empty one too", not differ(want, got), differ(want, got))
        ok("the server's panel shows them where it was", head(1) == "10.65.0.1 /pub"
           and {"TREE", "BIG.BIN", "readme.txt"} <= {n for n, _, _ in panel(1)}, f"{head(1)} {panel(1)[:5]}")
        select(1, "..")
        key("~M")
        wait("and back up", lambda: head(1) == "10.65.0.1 /", 20)

        # --- a server without MLSD, at another port, and nobody in particular
        serve("--no-mlsd", "--port", "2121")
        says("the server goes away: the program says so", r"^The server has closed", 60)
        ok("and the right panel is empty", "no server" in head(1) and not any(n for n, _, _ in panel(1)), str(panel(1)[:3]))
        login("", "", "at its old port there is none now", r"^No FTP server answers there, at port 21\.")
        login("", "", "logging in as nobody (anonymous), at port 2121, on a server that knows only LIST", address="10.65.0.1:2121")
        ok("the panel names the port", head(1) == "10.65.0.1:2121 /", head(1))
        ok("its listing is read all the same", [(n, l) for n, l, _ in panel(1) if n] == [("TREE", "<DIR>"), ("BIG.BIN", "300000"),
           ("readme.txt", "1234")], str(panel(1)[:4]))
        select(1, "TREE")
        key("~5")
        says("a directory from it: its files are asked about", r"^A\.TXT is there already")
        key("a")
        if says("and copied, with LIST's listings", r"^5 copied\.$", 400):
            card_has("one of them", "TREE/Sub/b.bin", served("Tree/Sub/b.bin"))
        if copy("a file from it", 1, "readme.txt"):
            card_has("is what the server has", "readme.txt", served("pub/readme.txt"))
        select(0, "ONE.BIN")
        key("~5")
        says("it does not let nobody store: its refusal shows", r"^The server refuses: 550", 30)

        # --- the end
        fc, fat, files, wrong = on_card()
        ok("the card's file system is whole at the end", not wrong, "; ".join(wrong[:6]))
        ft.system_check("macOS's own check of the card image")
        key("~C")
        ft.expect("RUN/STOP ends the program, and BASIC is back", ["READY."], last=None, seconds=20)
        key("print 6*7~M")
        ft.expect("and works", [" 42"], last=None, seconds=10)
    finally:
        if not keep:
            ft.stop()
            docker("rm", "-f", CONTAINER)
    print(f"\n{len(failed)} failed" if failed else "\nall passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

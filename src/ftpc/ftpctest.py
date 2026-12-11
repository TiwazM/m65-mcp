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
          "pub/readme.txt": (17, 1234), "big.dat": (18, 1500000)}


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
    v = SERVED[name]
    return random.Random(v[0]).randbytes(v[1])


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
    for _ in range(40):
        if docker("exec", CONTAINER, "python3", "-c",
                  "import socket; print(socket.create_connection(('10.65.0.1', 21), 2).recv(99)[:3])").stdout.startswith("b'220"):
            return
        time.sleep(0.25)
    sys.exit("the FTP server in the container did not start")


def login(user, password, what, pattern=r"^Connected"):
    key("~1")
    for field, text in (("address", "10.65.0.1"), ("User", user), ("Password", password)):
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
            for n, (s, l) in SERVED.items()) + "import shutil; shutil.copyfile('/ref/MEMM.D81', '/srv/Games/Disk one.d81')\n"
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
        login(USER, "wrong" + PASSWORD[:3], "a wrong password is refused, and the server's words show", r"^The server refuses: 530")
        ok("still no server in the right panel", "no server" in head(1), head(1))

        # --- logging in, the listing
        login(USER, PASSWORD, "logging in with the right one")
        right = {n: l for n, l, _ in panel(1)}
        ok("the right panel: the server's directory, with lengths", right.get("Games") == "<DIR>" and right.get("pub") == "<DIR>"
           and right.get("random.bin") == "70001" and right.get("empty.dat") == "0" and right.get("big.dat") == "1500000"
           and right.get("A long name on the server,>") == "5000" and head(1) == "10.65.0.1:/", f"{head(1)} {panel(1)[:9]}")
        names = [n for n, l, _ in panel(1) if n]
        ok("in order: directories, then names without regard to capitals",
           names == ["Games", "pub", "A long name on the server,>", "big.dat", "empty.dat", "one.bin", "random.bin", "sector.bin"], str(names))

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
        wait("RETURN enters a directory on the server", lambda: head(1) == "10.65.0.1:/Games", 20)
        ok("it has the way up first", [n for n, _, _ in panel(1) if n] == ["..", "Disk one.d81", "notes.txt"], str(panel(1)[:4]))
        if copy("a disk image copied to the card", 1, "Disk one.d81", 300):
            card_has("it is the server's, and in one piece", "Disk one.d81", open(WORK + "/ref/MEMM.D81", "rb").read(), one_piece=True)
        select(1, "..")
        key("~M")
        wait("the way up leads back", lambda: head(1) == "10.65.0.1:/", 20)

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

        # --- a server without MLSD, and nobody in particular
        serve("--no-mlsd")
        says("the server goes away: the program says so", r"^The server has closed", 60)
        ok("and the right panel is empty", "no server" in head(1) and not any(n for n, _, _ in panel(1)), str(panel(1)[:3]))
        login("", "", "logging in as nobody (anonymous), on a server that knows only LIST")
        ok("its listing is read all the same", [(n, l) for n, l, _ in panel(1) if n] == [("readme.txt", "1234")], str(panel(1)[:4]))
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

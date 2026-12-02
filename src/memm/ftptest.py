"""ftptest: FTPD, the FTP server module, in Xemu with a network behind it.

    python3 -I src/memm/ftptest.py

What is at the other end of the cable is a Linux in a Docker container
(tools/ftpnet): its kernel's TCP, a DHCP server (dnsmasq) and the FTP
clients ftplib, curl, wget, lftp and tnftp. Xemu's Ethernet reaches it over
a TCP connection (-ethertap tcp:127.0.0.1:6565), which tools/ftpnet/bridge.py
passes to a TAP device; the bridge can lose frames on purpose.

The SD card is a copy of Xemu's own image (the copy shares its blocks on
APFS) with test files added by mtools, so every byte the server sends has a
known original.

Needs Docker, and what test.py needs: the Xemu of the mcp branch of
TiwazM/xemu_ai_agent, with -ram512 and -ethertap tcp: ($XEMU, or
~/Documents/GitHub/xemu-mcp's), and m65rs (MEGA65 Studio).
"""
import importlib.util
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "tools", "ftpnet")
DISK = os.path.join(HERE, "out", "memm.d81")
M65RS = os.environ.get("M65RS", "/Applications/mega65studio/m65rs")
XEMU = os.environ.get("XEMU", os.path.expanduser("~/Documents/GitHub/xemu-mcp/build/bin/xmega65.native"))
SDIMG = os.environ.get("SDIMG", os.path.expanduser("~/Library/Application Support/xemu-lgb/mega65/mega65.img"))
WORK = "/tmp/memm-ftp"
SOCK, PIDFILE = WORK + "/xemu.sock", WORK + "/xemu.pid"
CONTAINER, IMAGE, PORT = "memm-ftpnet", "memm-ftpnet", 6565
failed = []


def m65(*args):
    return subprocess.run([M65RS, "-l", SOCK, *args], check=True, capture_output=True, text=True).stdout


def stop():
    try:
        os.kill(int(open(PIDFILE).read()), 15)
    except (OSError, ValueError):
        pass
    for f in (PIDFILE, SOCK):
        if os.path.exists(f):
            os.remove(f)


def start(*options):
    stop()
    time.sleep(0.3)
    p = subprocess.Popen([XEMU, "-headless", "-besure", "-fastboot", "-uartmon", SOCK, "-8", DISK, "-sdimg", WORK + "/sd.img",
                          *options], cwd=WORK, stdout=open(WORK + "/xemu.log", "w"), stderr=subprocess.STDOUT,
                         start_new_session=True)
    open(PIDFILE, "w").write(str(p.pid))
    for _ in range(60):
        time.sleep(0.5)
        try:
            m65("info")
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    sys.exit(f"{XEMU} did not answer")


def screen():
    return [l.rstrip() for l in m65("screenshot", "--plain").splitlines() if l.strip()]


def expect(what, want, after=None, last="READY.", seconds=30):
    """the lines of want on the screen, in order (after: below the last line that starts so), and last as the last"""
    t0 = time.time()
    while True:
        got = screen()
        if after:
            at = [i for i, l in enumerate(got) if l.startswith(after)]
            got = got[at[-1] + 1:] if at else []
        i, missing = 0, []
        for l in want:
            j = next((j for j in range(i, len(got)) if (l.fullmatch(got[j]) if isinstance(l, re.Pattern) else l == got[j])), -1)
            if j < 0:
                missing.append(l.pattern if isinstance(l, re.Pattern) else l)
            else:
                i = j + 1
        if not missing and got and (last is None or got[-1] == last):
            print(f"PASS {what}")
            return True
        if time.time() - t0 > seconds:
            print(f"FAIL {what}: not on the screen:")
            print("\n".join("    " + l for l in missing) or f"    ({last} at the end)")
            print("  the screen:")
            print("\n".join("    " + l for l in screen()))
            failed.append(what)
            return False
        time.sleep(0.5)


def docker(*args, **kw):
    return subprocess.run(["docker", *args], capture_output=True, text=True, **kw)


def client(phase):
    """a part of tools/ftpnet/client.py in the container: its PASS and FAIL lines are ours"""
    r = docker("exec", CONTAINER, "python3", "-u", "/net/client.py", phase)
    print(r.stdout.replace("DONE\n", ""), end="")
    for l in r.stdout.splitlines():
        if l.startswith("FAIL "):
            failed.append(l[5:])
    if not r.stdout.endswith("DONE\n"):
        print(f"FAIL the client's part '{phase}' did not run through:\n{r.stderr}")
        failed.append(phase)


def variable(name):
    """where a variable of the module is in memory: its label, and the module at $60600"""
    m = re.search(r"^\s*%s\s*=\s*\$([0-9a-f]+)" % name, open(os.path.join(HERE, "out", "ftpd.lbl")).read(), re.M)
    return 0x60600 + int(m.group(1), 16) - 0x4000


def held(phase):
    """the client's part phase, which connects, says HELD and waits for the server to end the connection"""
    p = subprocess.Popen(["docker", "exec", CONTAINER, "python3", "-u", "/net/client.py", phase], stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    yield
    out = p.communicate()[0]
    print(out.replace("DONE\n", ""), end="")
    failed.extend(l[5:] for l in out.splitlines() if l.startswith("FAIL "))
    if not out.endswith("DONE\n"):
        failed.append(phase)


def fatcheck():
    spec = importlib.util.spec_from_file_location("fatcheck", os.path.join(HERE, "tools", "fatcheck.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def card_check(what):
    """the card image: its file system whole, and every file the client stored there as it sent it"""
    fc = fatcheck()
    fat = fc.Fat(WORK + "/sd.img")
    files, free = fat.check()
    wrong = list(fat.errors)
    on_card = {k.upper(): v for k, v in files.items()}
    manifest = json.loads(docker("exec", CONTAINER, "cat", "/tmp/manifest").stdout or "{}")
    for path, v in manifest.items():
        if v is None:
            if path in on_card:
                wrong.append(f"{path} was deleted and is there")
            continue
        seed, size = v
        want = open(WORK + "/ref/" + seed[4:], "rb").read() if seed.startswith("ref:") else random.Random(seed).randbytes(size)
        if path not in on_card:
            wrong.append(f"{path} is not there")
        elif fat.bytes_of(*on_card[path]) != want:
            wrong.append(f"{path} is not what was sent")
    for path, v in manifest.items():
        if v and path[-4:-2] == ".D" and path in on_card and fc.pieces(fat, on_card[path][0]) != 1:
            wrong.append(f"the disk image {path} is in pieces")
    if wrong:
        print(f"FAIL {what}: the card's file system and the {len(manifest)} files a second reader finds on it:")
        print("\n".join("    " + w for w in wrong[:12]))
        failed.append(what)
    else:
        print(f"PASS {what}: the file system whole, {sum(1 for v in manifest.values() if v)} stored files as they were sent")


def system_check(what):
    """a third opinion on the card image: macOS's own check of a FAT file system, reading only"""
    r = subprocess.run(["hdiutil", "attach", "-nomount", "-readonly", "-imagekey", "diskimage-class=CRawDiskImage", WORK + "/sd.img"],
                       capture_output=True, text=True)
    devs = [l.split() for l in r.stdout.splitlines() if l.startswith("/dev/")]
    part = next((d[0] for d in devs if len(d) > 1 and "FAT_32" in d[1]), None)
    if not part:
        print(f"     ({what}: fsck_msdos not asked, the image did not attach)")
        return
    try:
        r = subprocess.run(["fsck_msdos", "-n", part.replace("/dev/disk", "/dev/rdisk")], capture_output=True, text=True)
    finally:
        subprocess.run(["hdiutil", "detach", devs[0][0]], capture_output=True)
    lines = [l for l in (r.stdout + r.stderr).splitlines() if not l.startswith("**") and not l.startswith("Warning:")]
    if r.returncode or lines:
        print(f"FAIL {what}: fsck_msdos says\n" + "\n".join("    " + l for l in (r.stdout + r.stderr).splitlines()[-12:]))
        failed.append(what)
    else:
        print(f"PASS {what}: fsck_msdos finds nothing wrong")


def settings():
    """a card with FTPD.CFG: a name and a password; then the settings a client stored, after a new start"""
    stop()
    make_card()                                                 # (a new card: the full one has no room)
    docker("exec", CONTAINER, "rm", "-f", "/tmp/manifest")
    open(WORK + "/ref/FTPD.CFG", "w", newline="").write("; who is let in\r\nUser=tiwaz\r\nPASS=Fir tree 24  \r\n")
    r = docker("run", "--rm", "-e", "MTOOLS_SKIP_CHECK=1", "-v", f"{WORK}:/w", IMAGE, "sh", "-c",
               f"mcopy -o -i /w/sd.img@@{part_offset()} /w/ref/FTPD.CFG ::/")
    if r.returncode:
        print(f"FAIL the settings file onto the card image: {r.stderr}")
        failed.append("settings")
        return
    docker("exec", CONTAINER, "sh", "-c", "ip addr add 10.66.0.1/24 dev tap0")
    start("-ram512", "-ethertap", f"tcp:127.0.0.1:{PORT}")
    expect("a new start", ['WITH WRITING: RUN"FTPW"'])
    m65("type", 'run"ftpw"~M')
    if not expect("with FTPD.CFG on the card: the server says that a password is set",
                  ["A PASSWORD IS SET (FTPD.CFG)", "ONLY FOR CLIENTS IN THIS NETWORK", "FTP://10.65.0.65 - ANY KEY STOPS THE SERVER"],
                  after='RUN"FTPW"', last=None):
        return
    client("auth")
    m65("type", " ")
    expect("stopped", ["THE FTP SERVER HAS STOPPED."], after="CLIENT GONE")
    m65("type", 'run"ftpw"~M')
    if expect("started again: the settings stored by the client count",
              ["A PASSWORD IS SET (FTPD.CFG)", "FOR CLIENTS IN ANY NETWORK (REMOTE=YES)", "FTP://10.65.0.65 - ANY KEY STOPS THE SERVER"],
              after='RUN"FTPW"', last=None):
        client("auth2")
        card_check("the card with the settings")
    m65("type", " ")
    expect("and stopped", ["THE FTP SERVER HAS STOPPED."], after="CLIENT GONE")


def part_offset():
    mbr = open(WORK + "/sd.img", "rb").read(512)
    return [struct.unpack("<I", mbr[454 + 16 * i:458 + 16 * i])[0] for i in range(4) if mbr[450 + 16 * i] in (0x0B, 0x0C)][0] * 512


def tighten(holes=41):
    """every free cluster of the card image given to a file FILLER.BIN, but for some single ones far apart"""
    fc = fatcheck()
    fat = fc.Fat(WORK + "/sd.img")
    fat.check()
    free = [c for c in range(2, fat.maxcl + 1) if fat.fat[c] == 0]
    keep = set(free[1000::len(free) // (holes + 1)][:holes])
    fill = [c for c in free if c not in keep]
    table = list(struct.unpack("<%dI" % (len(fat.raw) // 4), fat.raw))
    for a, b in zip(fill, fill[1:] + [0x0FFFFFFF]):
        table[a] = b
    raw = struct.pack("<%dI" % len(table), *table)
    root, c = [], fat.root
    while 2 <= c <= fat.maxcl:
        root.append(c)
        c = fat.fat[c]
    with open(WORK + "/sd.img", "r+b") as f:
        for k in range(fat.nfats):
            f.seek((fat.fat0 + k * fat.fatsz) * 512)
            f.write(raw)
        for c in root:                  # its entry: the first free place in the root directory
            at = (fat.data + (c - 2) * fat.spc) * 512
            f.seek(at)
            block = f.read(fat.spc * 512)
            slot = next((i for i in range(0, len(block), 32) if block[i] in (0, 0xE5)), None)
            if slot is not None:
                f.seek(at + slot)
                f.write(b"FILLER  BIN" + bytes([0x20]) + bytes(8) + struct.pack("<H", fill[0] >> 16) + bytes(4) +
                        struct.pack("<HI", fill[0] & 0xFFFF, len(fill) * fat.spc * 512))
                break
        else:
            sys.exit("no place for FILLER.BIN in the root directory")
        f.seek(fat.info * 512 + 488)
        f.write(struct.pack("<I", len(keep)))


def make_card():
    """WORK/sd.img: Xemu's image with the test files (WORK/ref) on its FAT32"""
    ref = WORK + "/ref"                                         # (kept if it is there: the container has it mounted)
    os.makedirs(ref + "/FTPTEST/Sub Dir", exist_ok=True)
    rnd = random.Random(65)
    for name, size in (("BIG.BIN", 300000), ("FTPTEST/EMPTY.DAT", 0), ("FTPTEST/ONE.BIN", 1), ("FTPTEST/SECTOR.BIN", 512),
                       ("FTPTEST/EXACT.BIN", 4096), ("FTPTEST/A long name with spaces.bin", 70001),
                       ("FTPTEST/Sub Dir/deep.txt", 1234)):
        open(os.path.join(ref, name), "wb").write(rnd.randbytes(size))
    if os.path.exists(WORK + "/sd.img"):
        os.remove(WORK + "/sd.img")
    if subprocess.run(["cp", "-c", SDIMG, WORK + "/sd.img"], capture_output=True).returncode:
        shutil.copyfile(SDIMG, WORK + "/sd.img")
    mbr = open(WORK + "/sd.img", "rb").read(512)
    starts = [struct.unpack("<I", mbr[454 + 16 * i:458 + 16 * i])[0] for i in range(4) if mbr[450 + 16 * i] in (0x0B, 0x0C)]
    if not starts:
        sys.exit(f"no FAT32 partition in {SDIMG}")
    at = f"/w/sd.img@@{starts[0] * 512}"
    r = docker("run", "--rm", "-e", "MTOOLS_SKIP_CHECK=1", "-v", f"{WORK}:/w", IMAGE, "sh", "-c",   # (the image has no geometry)
               f"mcopy -i {at} /w/ref/BIG.BIN ::/ && mcopy -i {at} -s /w/ref/FTPTEST ::/ && mdir -i {at} -/ ::/FTPTEST")
    if r.returncode:
        sys.exit(f"the test files did not get onto the card image:\n{r.stdout}{r.stderr}")
    shutil.copyfile(DISK, ref + "/MEMM.D81")        # (not on the card: for the client to store there)
    fat = fatcheck().Fat(WORK + "/sd.img")           # the card's count of free clusters: Xemu's image has none
    files, free = fat.check()
    if fat.errors:
        sys.exit("the card image is not whole before the test:\n" + "\n".join(fat.errors))
    with open(WORK + "/sd.img", "r+b") as f:
        f.seek(fat.info * 512 + 488)
        f.write(struct.pack("<I", free))


def main():
    if not os.path.exists(XEMU):
        sys.exit(f"no Xemu at {XEMU}: build the mcp branch (make in targets/mega65) or set XEMU")
    if docker("version").returncode:
        sys.exit("no Docker: it runs the other end of the network")
    subprocess.run(["zsh", os.path.join(HERE, "build.sh")], check=True, stdout=subprocess.DEVNULL)
    os.makedirs(WORK, exist_ok=True)
    r = docker("build", "-q", "-t", IMAGE, NET)
    if r.returncode:
        sys.exit(f"the container's image did not build:\n{r.stderr}")
    make_card()
    docker("rm", "-f", CONTAINER)
    r = docker("run", "-d", "--rm", "--name", CONTAINER, "--cap-add", "NET_ADMIN", "--device", "/dev/net/tun",
               "-p", f"127.0.0.1:{PORT}:{PORT}", "-v", f"{NET}:/net:ro", "-v", f"{WORK}/ref:/ref:ro", IMAGE)
    if r.returncode:
        sys.exit(f"the container did not start:\n{r.stderr}")
    try:
        for _ in range(40):
            if "listening" in docker("logs", CONTAINER).stdout:
                break
            time.sleep(0.25)
        start("-ram512", "-ethertap", f"tcp:127.0.0.1:{PORT}")
        expect("start-up: FTPD loaded high with the others", [
            "MEMM 1.0 - MEGA65 EXTENDED MEMORY MANAGER",
            re.compile(r"FTPD\.MEM LOADED HIGH AT \$60600, \d+ BYTES"),
            re.compile(r"128K EXTENDED MEMORY: 3 MODULES, \d+K FREE"),
            'FTP SERVER: RUN"FTP"'])
        m65("type", 'run"ftp"~M')
        up = ["FTPD 1.1 - THE SD CARD'S FILES FOR AN FTP CLIENT", "READING ONLY: NOTHING ON THE CARD CAN BE CHANGED",
              "NO PASSWORD: ANYONE WHO CAN REACH IT IS LET IN", "ONLY FOR CLIENTS IN THIS NETWORK",
              re.compile(r"ASKING FOR AN ADDRESS \(DHCP\) \.+"), "FOR A BROWSER: HTTP://10.65.0.65",
              "FTP://10.65.0.65 - ANY KEY STOPS THE SERVER"]
        upw = [up[0], "READING AND WRITING: A CLIENT CAN STORE AND DELETE FILES"] + up[2:]
        if not expect("the server: an address from the DHCP server", up, after='RUN"FTP"', last=None):
            return
        client("basic")
        expect("the screen says who came and what was sent", [      # (the last client there was tnftp)
            "CLIENT 10.65.0.1", "  SEND /FTPTEST/EXACT.BIN"], last="CLIENT GONE", seconds=5)
        for _ in held("idle"):          # four minutes and 59 seconds of silence, the quick way
            m65("poke", hex(variable("idlemin")), "0x04")
            m65("poke", hex(variable("idle") + 1), "0x0d")
            m65("poke", hex(variable("idle")), "0xc0")
        docker("exec", CONTAINER, "sh", "-c", "echo 11 > /tmp/drop")
        client("loss")
        docker("exec", CONTAINER, "sh", "-c", "echo 0 > /tmp/drop")
        for _ in held("held"):
            m65("type", " ")
        expect("a key stops it, and BASIC is back", ["THE FTP SERVER HAS STOPPED."], after="CLIENT 10.65.0.1")
        m65("type", 'run"hello"~M')
        expect("the other modules are as they were", ["MODULE HELLO, VERSION 1", "HELLO FROM EXTENDED MEMORY"],
               after='RUN"HELLO"')
        m65("type", 'dir "ftp*"~M')
        expect("and so is the disk drive", [re.compile(r' *\d+ +"FTPD\.MEM" +PRG'), re.compile(r' *\d+ +"FTP" +PRG')], after="DIR")
        m65("type", 'run"ftp"~M')
        if expect("started a second time", up, after='RUN"FTP"', last=None):
            client("again")
            client("webro")
            m65("type", " ")
            expect("and stopped", ["CLIENT GONE", "THE FTP SERVER HAS STOPPED."], after="FTP://")
        m65("type", 'run"ftpw"~M')
        if expect("FTPW: the server that also writes", upw, after='RUN"FTPW"', last=None):
            client("write")
            card_check("the card after the uploads")
            system_check("the card after the uploads")
            client("web")
            card_check("the card after the web side's uploads")
            docker("exec", CONTAINER, "sh", "-c", "echo 11 > /tmp/drop")
            client("wloss")
            docker("exec", CONTAINER, "sh", "-c", "echo 0 > /tmp/drop")
            for _ in held("wheld"):
                time.sleep(1)
                m65("type", " ")
            expect("and BASIC is back", ["THE FTP SERVER HAS STOPPED."], after="  STORE /KEYED.BIN")
            card_check("the card after an upload was cut off by the key")
            m65("type", 'mount "uploaded.d81"~M')
            expect("the uploaded disk image mounts", [], after="MOUNT")
            m65("type", "dir~M")
            expect("and has its directory", [re.compile(r' *\d+ +"MEMM 1\.0 +" .*'), re.compile(r' *\d+ +"FTPW" +PRG')], after="DIR")
            m65("type", 'run"ftpw"~M')
            if expect("the server started from it", upw, after='RUN"FTPW"', last=None):
                client("mounted")
                tighten()
                client("tight")
                card_check("the card when it is full")
                system_check("the card when it is full")
                m65("type", " ")
                expect("and stopped again", ["THE FTP SERVER HAS STOPPED."], after="CLIENT GONE")
                settings()
        docker("rm", "-f", CONTAINER)   # nobody at the other end
        m65("type", 'run"ftp"~M')
        expect("no DHCP server: it says so after five tries and ends", [
            re.compile(r"ASKING FOR AN ADDRESS \(DHCP\) \.\.\.\.\."),
            "NO ANSWER: IS THE CABLE IN, AND A DHCP SERVER ON THE NETWORK?", "THE FTP SERVER HAS STOPPED."],
            after='RUN"FTP"', seconds=40)
        start()
        m65("type", 'run"ftp"~M')
        expect("384K: no manager, no server", ["NO MEMM HERE: A 384K CORE, OR MEMM.SYS HAS NOT RUN"], after='RUN"FTP"')
    finally:
        stop()
        docker("rm", "-f", CONTAINER)
    print(f"{len(failed)} FAILED" if failed else "ALL PASSED")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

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


def make_card():
    """WORK/sd.img: Xemu's image with the test files (WORK/ref) on its FAT32"""
    ref = WORK + "/ref"
    shutil.rmtree(ref, ignore_errors=True)
    os.makedirs(ref + "/FTPTEST/Sub Dir")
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
        up = ["FTPD 1.0 - THE SD CARD'S FILES FOR AN FTP CLIENT (READ-ONLY)", re.compile(r"ASKING FOR AN ADDRESS \(DHCP\) \.+"),
              "FTP://10.65.0.65 - ANY KEY STOPS THE SERVER"]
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
            m65("type", " ")
            expect("and stopped", ["CLIENT GONE", "THE FTP SERVER HAS STOPPED."], after="FTP://")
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

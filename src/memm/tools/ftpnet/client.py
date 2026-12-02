"""client: in the container, what FTP clients see of the MEGA65's server.

    python3 client.py basic | loss | again | held | idle | write | wloss | wheld | mounted | tight | auth | auth2

ftptest.py runs it (docker exec). /ref has the files that were put on the SD
card's image, so what the server sends can be compared byte for byte. Prints
a line PASS or FAIL for every check and ends with 1 if one failed.
"""
import ftplib
import io
import json
import os
import random
import socket
import struct
import subprocess
import sys
import time

HOST = "10.65.0.65"
REF = "/ref"
LONG = "A long name with spaces.bin"
INDIR = ["EMPTY.DAT", "ONE.BIN", "SECTOR.BIN", "EXACT.BIN", LONG, "Sub Dir"]
failed = []


def check(what, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + what + ("" if ok or detail == "" else ": " + str(detail)), flush=True)
    if not ok:
        failed.append(what)


def ref(name):
    return open(os.path.join(REF, name), "rb").read()


def connect():
    ftp = ftplib.FTP()
    ftp.connect(HOST, 21, timeout=60)
    ftp.login()
    return ftp


def fetch(ftp, name):
    buf = io.BytesIO()
    ftp.retrbinary("RETR " + name, buf.write)
    return buf.getvalue()


def refused(ftp, command, code):
    """the reply to command starts with code, a refusal"""
    try:
        got = ftp.sendcmd(command)
    except ftplib.Error as e:
        got = str(e)
    return got.startswith(code), got


def sh(command, seconds=120):
    return subprocess.run(command, shell=True, capture_output=True, timeout=seconds)


def basic():
    r = sh("ping -c 3 -W 2 " + HOST)
    check("ping: three of three", b" 0% packet loss" in r.stdout, r.stdout[-200:])

    ftp = ftplib.FTP()
    welcome = ftp.connect(HOST, 21, timeout=60)
    check("the greeting", welcome.startswith("220 MEGA65 FTP server"), welcome)
    check("login, any name", ftp.login().startswith("230"))
    check("SYST", ftp.sendcmd("SYST").startswith("215 UNIX"))
    check("FEAT", "EPSV" in ftp.sendcmd("FEAT"))
    check("PWD at the start", ftp.pwd() == "/", ftp.pwd())

    names = [n.upper() for n in ftp.nlst()]
    check("NLST of the root: the test files among the system's",
          all(n in names for n in ("MEGA65.ROM", "MEGA65.D81", "FTPTEST", "BIG.BIN")), names)
    lines = []
    ftp.retrlines("LIST", lines.append)
    rows = {l.split(None, 8)[8].upper(): l.split(None, 8) for l in lines}
    check("LIST: a line an entry, as ls -l", len(lines) == len(names) and all(len(r) == 9 for r in rows.values()), lines[:3])
    check("LIST: the directory marked, the file with its size",
          rows.get("FTPTEST", [""])[0].startswith("d") and rows.get("BIG.BIN", ["", "", "", "", ""])[4] == "300000"
          and rows.get("BIG.BIN", [""])[0].startswith("-"), (rows.get("FTPTEST"), rows.get("BIG.BIN")))

    check("CWD", ftp.cwd("FTPTEST").startswith("250"))
    check("PWD after it", ftp.pwd() == "/FTPTEST", ftp.pwd())
    names = sorted(n.upper() for n in ftp.nlst())
    check("NLST of a directory: long names too", names == sorted(n.upper() for n in INDIR), names)
    for name in ("EMPTY.DAT", "ONE.BIN", "SECTOR.BIN", "EXACT.BIN", LONG):
        want = ref("FTPTEST/" + name)
        check(f"SIZE {name}", ftp.size(name) == len(want), ftp.size(name))
        got = fetch(ftp, name)
        check(f"RETR {name}: {len(want)} bytes, the same", got == want, len(got))
    check("a name in other letters: small for capital", fetch(ftp, LONG.lower()) == ref("FTPTEST/" + LONG))
    check("a name in other letters: capital for small", fetch(ftp, "one.bin".upper()) == ref("FTPTEST/ONE.BIN"))

    ftp.cwd("Sub Dir")
    check("a directory in a directory", ftp.pwd() == "/FTPTEST/Sub Dir", ftp.pwd())
    check("RETR there", fetch(ftp, "deep.txt") == ref("FTPTEST/Sub Dir/deep.txt"))
    check("RETR with a path from the root", fetch(ftp, "/BIG.BIN") == ref("BIG.BIN"))
    check("RETR with a path upwards", fetch(ftp, "../ONE.BIN") == ref("FTPTEST/ONE.BIN"))
    ftp.sendcmd("CDUP")
    check("CDUP", ftp.pwd() == "/FTPTEST", ftp.pwd())
    ftp.cwd("/FTPTEST/Sub Dir/../../FTPTEST/./Sub Dir/..")
    check("CWD with . and .. in it", ftp.pwd() == "/FTPTEST", ftp.pwd())
    ftp.cwd("..")
    ftp.cwd("..")
    check("above the root is the root", ftp.pwd() == "/", ftp.pwd())
    lines = []
    ftp.retrlines("LIST -la /FTPTEST/Sub Dir", lines.append)
    check("LIST with options and a path", len(lines) == 1 and lines[0].upper().endswith("DEEP.TXT"), lines)

    check("no such file: 550", *refused(ftp, "RETR NOPE.BIN", "550"))
    check("a directory is no file: 550", *refused(ftp, "RETR FTPTEST", "550"))
    check("no such directory: 550", *refused(ftp, "CWD /FTPTEST/NOPE", "550"))
    check("a file is no directory: 550", *refused(ftp, "CWD /BIG.BIN", "550"))
    check("read-only: STOR is 550", *refused(ftp, "STOR NEW.BIN", "550"))
    check("read-only: DELE is 550", *refused(ftp, "DELE BIG.BIN", "550"))
    check("active mode: PORT is 502", *refused(ftp, "PORT 10,65,0,1,200,1", "502"))
    check("an unknown command: 500", *refused(ftp, "XYZZY", "500"))
    check("RETR without PASV: 425", *refused(ftp, "RETR BIG.BIN", "425"))
    check("and the session goes on", ftp.pwd() == "/", ftp.pwd())

    # a second client while this one is connected
    try:
        socket.create_connection((HOST, 21), timeout=5).close()
        check("a second client is refused", False, "it connected")
    except ConnectionRefusedError:
        check("a second client is refused", True)
    except OSError as e:
        check("a second client is refused", False, e)

    # the client breaks a transfer off
    ftp.voidcmd("TYPE I")
    data = ftp.transfercmd("RETR BIG.BIN")
    part = data.recv(5000)
    data.close()
    try:
        got = ftp.voidresp()
    except ftplib.Error as e:
        got = str(e)
    check("a transfer broken off by the client: 426", got.startswith("426") and len(part) > 0, got)
    check("and the next one is whole", fetch(ftp, "BIG.BIN") == ref("BIG.BIN"))

    # PASV, but the client never connects
    ftp.sendcmd("PASV")
    t0 = time.time()
    try:
        got = ftp.sendcmd("RETR BIG.BIN")
        got = ftp.voidresp()
    except ftplib.Error as e:
        got = str(e)
    check("PASV and no data connection: 425 after ten seconds", got.startswith("425") and 8 < time.time() - t0 < 16,
          (got, round(time.time() - t0, 1)))
    check("QUIT", ftp.quit().startswith("221"))

    # other clients
    t0 = time.time()
    r = sh(f"curl -sS --max-time 100 -o /tmp/curl.bin ftp://{HOST}/BIG.BIN")
    seconds = time.time() - t0
    check("curl (EPSV): 300000 bytes, the same", r.returncode == 0 and open("/tmp/curl.bin", "rb").read() == ref("BIG.BIN"), r.stderr)
    print(f"     ({300000 / seconds / 1000:.0f} KB/s with curl)", flush=True)
    r = sh(f"curl -sS --max-time 60 'ftp://{HOST}/FTPTEST/Sub%20Dir/'")
    check("curl: a directory by its URL", r.returncode == 0 and b"deep.txt" in r.stdout.lower(), r.stdout + r.stderr)
    ok = True
    for i in range(6):
        r = sh(f"curl -sS --max-time 30 -o /tmp/one.bin ftp://{HOST}/FTPTEST/ONE.BIN")
        ok = ok and r.returncode == 0 and open("/tmp/one.bin", "rb").read() == ref("FTPTEST/ONE.BIN")
    check("six clients, one right after the other", ok, r.stderr)
    r = sh(f"wget -q -T 30 -t 1 -O /tmp/wget.bin 'ftp://{HOST}/FTPTEST/{LONG}'")
    check("wget", r.returncode == 0 and open("/tmp/wget.bin", "rb").read() == ref("FTPTEST/" + LONG), r.stderr)
    os.makedirs("/tmp/lftp", exist_ok=True)
    r = sh(f"lftp -c 'set net:max-retries 1; set net:timeout 20; open ftp://{HOST}; cd FTPTEST; "
           f"get -O /tmp/lftp \"{LONG}\"; cls -1'")
    check("lftp: a file and a listing",
          r.returncode == 0 and open("/tmp/lftp/" + LONG, "rb").read() == ref("FTPTEST/" + LONG) and b"EXACT.BIN" in r.stdout.upper(),
          r.stdout + r.stderr)
    r = sh(f"cd /tmp && printf 'binary\\ncd FTPTEST\\nget EXACT.BIN tnftp.bin\\nbye\\n' | tnftp -a -p -i {HOST}")
    check("tnftp, the BSD ftp", os.path.exists("/tmp/tnftp.bin") and open("/tmp/tnftp.bin", "rb").read() == ref("FTPTEST/EXACT.BIN"),
          r.stdout + r.stderr)


def loss():
    """the bridge drops every Nth frame each way (ftptest.py has set /tmp/drop)"""
    before = [int(x) for x in open("/tmp/frames").read().split()]
    t0 = time.time()
    ftp = connect()
    ftp.cwd("FTPTEST")
    names = sorted(n.upper() for n in ftp.nlst())
    check("with frames lost: a listing", names == sorted(n.upper() for n in INDIR), names)
    check("with frames lost: 70001 bytes, the same", fetch(ftp, LONG) == ref("FTPTEST/" + LONG))
    check("with frames lost: 300000 bytes, the same", fetch(ftp, "/BIG.BIN") == ref("BIG.BIN"))
    ftp.quit()
    after = [int(x) for x in open("/tmp/frames").read().split()]
    lost = after[2] - before[2]
    check("frames were lost", lost >= 20, lost)
    print(f"     ({lost} of {after[0] + after[1] - before[0] - before[1]} frames lost, {time.time() - t0:.0f} s)", flush=True)


def again():
    """after the server was stopped and started again"""
    ftp = connect()
    check("started again: a file", fetch(ftp, "FTPTEST/EXACT.BIN") == ref("FTPTEST/EXACT.BIN"))
    ftp.quit()


def held(what="the server stopped: its client is told", seconds=6):
    """connected and silent while the server ends the connection: the client is told"""
    ftp = connect()
    ftp.cwd("FTPTEST")
    print("HELD", flush=True)
    time.sleep(seconds)
    try:
        ftp.pwd()
        check(what, False, "it still answers")
    except (OSError, EOFError, ftplib.Error) as e:
        check(what, isinstance(e, (ConnectionResetError, EOFError)), repr(e))


def idle():
    """(ftptest.py puts the server's clock for it forward to just before its limit)"""
    held("a client silent for five minutes is dropped", 12)
    ftp = connect()
    check("and the next one is served", fetch(ftp, "FTPTEST/ONE.BIN") == ref("FTPTEST/ONE.BIN"))
    ftp.quit()


# --- writing -------------------------------------------------------------------------------
MANIFEST = "/tmp/manifest"      # what is on the card now, for ftptest.py: path -> [seed, size], or null: deleted


def content(seed, size):
    return random.Random(seed).randbytes(size)


def note(path, seed, size):
    m = json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {}
    m[path.upper()] = None if seed is None else [seed, size]      # (the card does not tell the letters apart)
    json.dump(m, open(MANIFEST, "w"))


def stor(ftp, path, data):
    """the server's last word on a STOR, also when it cut the data connection"""
    try:
        return ftp.storbinary("STOR " + path, io.BytesIO(data))
    except ftplib.Error as e:
        return str(e)
    except (OSError, EOFError):
        try:
            return ftp.voidresp()
        except ftplib.Error as e:
            return str(e)


def put(ftp, path, size, seed=None, what=None):
    """the file path stored with size bytes, asked for its size and fetched again"""
    seed = seed if seed is not None else path + str(size)
    data = content(seed, size)
    got = stor(ftp, path, data)
    ok = got.startswith("226")
    if ok:
        note(path if path.startswith("/") else ftp.pwd().rstrip("/") + "/" + path, seed, size)
        ok = ftp.size(path) == size and fetch(ftp, path) == data
    check(what or f"STOR {path}: {size} bytes, and the same back", ok, got)
    return data


def write():
    if os.path.exists(MANIFEST):
        os.remove(MANIFEST)
    ftp = connect()
    check("the greeting of a writing server", ftp.getwelcome().startswith("220 MEGA65 FTP server"), ftp.getwelcome())
    # sizes around a sector and a cluster, with a short name in capitals
    for size in (0, 1, 511, 512, 513, 4095, 4096, 4097, 70001):
        put(ftp, f"/UP{size}.BIN", size)
    t0 = time.time()
    put(ftp, "/BIGUP.BIN", 3000000)
    print(f"     ({3000000 / (time.time() - t0) / 1000 / 2:.0f} KB/s there and back)", flush=True)
    # names
    put(ftp, "/small.txt", 300, what="a name in small letters")
    put(ftp, "/Mixed Case and spaces.Text", 5000, what="a long name with spaces")
    put(ftp, "/two.dots.in.it.bin", 600, what="a name with dots")
    put(ftp, "/" + "N" * 60 + ".BIN", 700, what="a name of 64 characters")
    put(ftp, "/thirteen.char", 13, what="a name of thirteen characters")
    put(ftp, "/twenty-six characters.long", 26, what="a name of twenty-six")
    put(ftp, "/Long name number one.txt", 111, what="two long names that start alike: the first")
    put(ftp, "/Long name number two.txt", 222, what="and the second")
    check("and the first is still itself", fetch(ftp, "/Long name number one.txt") == content("/Long name number one.txt111", 111))
    names = ftp.nlst()
    check("the listing has them, each once",
          all(names.count(n) == 1 for n in ("SMALL.TXT", "MIXED CASE AND SPACES.TEXT", "LONG NAME NUMBER ONE.TXT", "LONG NAME NUMBER TWO.TXT",
                                            "UP0.BIN", "BIGUP.BIN")), names)
    check("a name that cannot be: 553", *refused(ftp, "STOR /what?.bin", "553"))
    check("a name too long: 553", *refused(ftp, "STOR /" + "X" * 65, "553"))
    check("into no directory: 550", *refused(ftp, "STOR /NOPE/FILE.BIN", "550"))
    check("onto a directory: 550", *refused(ftp, "STOR /FTPTEST", "550"))
    # a file again: larger, smaller, empty, and under its name in other letters
    put(ftp, "/UP513.BIN", 9000, seed="again1", what="a file stored again, larger")
    put(ftp, "/UP70001.BIN", 10, seed="again2", what="a file stored again, smaller")
    put(ftp, "/BIGUP.BIN", 0, seed="again3", what="a file stored again, empty")
    put(ftp, "/SMALL.TXT", 1234, seed="again4", what="a file stored again under its name in capitals")
    put(ftp, "/mixed case and SPACES.text", 4321, seed="again5", what="and a long name in other letters")
    names = ftp.nlst()
    check("still each once", all(names.count(n) == 1 for n in ("SMALL.TXT", "MIXED CASE AND SPACES.TEXT", "BIGUP.BIN")), names)
    # in directories
    ftp.cwd("/FTPTEST")
    put(ftp, "in a directory.bin", 8000, what="a file into a directory")
    put(ftp, "Sub Dir/deeper.bin", 100000, what="and into a directory in it")
    check("what was there is as it was", fetch(ftp, "ONE.BIN") == ref("FTPTEST/ONE.BIN") and
          fetch(ftp, "Sub Dir/deep.txt") == ref("FTPTEST/Sub Dir/deep.txt") and fetch(ftp, "/BIG.BIN") == ref("BIG.BIN"))
    # so many entries that the directory needs more clusters
    ftp.cwd("/FTPTEST/Sub Dir")
    ok = True
    for i in range(90):
        data = content(f"many{i}", 50 + 37 * i)
        ok = ok and ftp.storbinary(f"STOR one of many files {i:02d}.dat", io.BytesIO(data)).startswith("226")
        note(f"/FTPTEST/Sub Dir/one of many files {i:02d}.dat", f"many{i}", 50 + 37 * i)
    check("ninety files with long names into one directory", ok)
    names = ftp.nlst()
    check("the listing has all of them", sum(1 for n in names if n.startswith("ONE OF MANY FILES")) == 90, len(names))
    check("and each is itself", all(fetch(ftp, f"one of many files {i:02d}.dat") == content(f"many{i}", 50 + 37 * i) for i in (0, 1, 31, 32, 63, 64, 89)))
    # deleting
    ftp.cwd("/")
    check("DELE", ftp.delete("/UP4096.BIN").startswith("250"))
    note("/UP4096.BIN", None, 0)
    check("it is gone: 550", *refused(ftp, "RETR /UP4096.BIN", "550"))
    check("DELE of a long name", ftp.delete("/FTPTEST/Sub Dir/one of many files 44.dat").startswith("250"))
    note("/FTPTEST/Sub Dir/one of many files 44.dat", None, 0)
    check("DELE of an empty file", ftp.delete("/UP0.BIN").startswith("250"))
    note("/UP0.BIN", None, 0)
    check("DELE of what is not there: 550", *refused(ftp, "DELE /UP4096.BIN", "550"))
    check("DELE of a directory: 550", *refused(ftp, "DELE /FTPTEST", "550"))
    names = ftp.nlst()
    check("the listing is without them", "UP4096.BIN" not in names and "UP0.BIN" not in names and "UP1.BIN" in names, names)
    put(ftp, "/UP4096.BIN", 4096, seed="reborn", what="a name stored again after it was deleted")
    check("STOR without PASV: 425", *refused(ftp, "STOR /NOPASV.BIN", "425"))
    check("no password set: settings cannot be stored over the network, 550", *refused_put(ftp, "/FTPD.CFG", 20, "550"))
    check("nor under their name in small letters", *refused_put(ftp, "/ftpd.cfg", 20, "550"))
    # an upload the client breaks off with a reset: nothing of it is kept
    ftp.voidcmd("TYPE I")
    data = ftp.transfercmd("STOR /BROKEN.BIN")
    data.sendall(content("broken", 200000))
    time.sleep(0.5)
    data.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    data.close()
    try:
        got = ftp.voidresp()
    except ftplib.Error as e:
        got = str(e)
    check("an upload broken off by the client: 426", got.startswith("426"), got)
    check("and no file of it", "BROKEN.BIN" not in ftp.nlst())
    put(ftp, "/AFTER.BIN", 20000, what="and the next upload is whole")
    # a disk image, to be mounted
    image = ref("MEMM.D81")
    t0 = time.time()
    got = ftp.storbinary("STOR /UPLOADED.D81", io.BytesIO(image))
    seconds = time.time() - t0
    check("a disk image stored", got.startswith("226") and fetch(ftp, "/UPLOADED.D81") == image, got)
    note("/UPLOADED.D81", "ref:MEMM.D81", len(image))
    print(f"     ({len(image) / seconds / 1000:.0f} KB/s up)", flush=True)
    put(ftp, "/BIGIMG.D65", 5570560, what="a disk image of 5.5 MB")
    ftp.quit()
    r = sh(f"curl -sS --max-time 60 -T /ref/BIG.BIN ftp://{HOST}/CURLUP.BIN")
    note("/CURLUP.BIN", "ref:BIG.BIN", 300000)
    ftp = connect()
    check("curl -T: 300000 bytes stored", r.returncode == 0 and fetch(ftp, "/CURLUP.BIN") == ref("BIG.BIN"), r.stderr)
    ftp.quit()


def wloss():
    """(the bridge loses every Nth frame each way)"""
    ftp = connect()
    put(ftp, "/LOSSY.BIN", 300000, what="with frames lost: 300000 bytes stored, and the same back")
    ftp.quit()


def wheld():
    """in the middle of an upload when the server is stopped with a key: the client is told"""
    ftp = connect()
    ftp.voidcmd("TYPE I")
    data = ftp.transfercmd("STOR /KEYED.BIN")
    note("/KEYED.BIN", None, 0)
    blob = content("keyed", 20000)
    data.sendall(blob)
    print("HELD", flush=True)
    try:
        for _ in range(150):
            data.sendall(blob)
            time.sleep(0.1)
        check("the server stopped in the middle of an upload: its client is told", False, "it took everything")
    except OSError:
        check("the server stopped in the middle of an upload: its client is told", True)


def mounted():
    """the server was started from the disk image that was uploaded: it is mounted"""
    ftp = connect()
    check("a mounted disk image is not deleted: 550", *refused(ftp, "DELE /UPLOADED.D81", "550"))
    check("nor stored anew: 550", *refused(ftp, "STOR /UPLOADED.D81", "550"))
    check("and is still whole", fetch(ftp, "/UPLOADED.D81") == ref("MEMM.D81"))
    put(ftp, "/WHILE.BIN", 5000, what="another file meanwhile")
    ftp.quit()


def tight():
    """ftptest.py has taken all free clusters away but 40 single ones, far apart"""
    ftp = connect()
    check("a disk image, and no room for it in one piece: 552", *refused_put(ftp, "/NOROOM.D81", 819200, "552"))
    check("and nothing of it is there", "NOROOM.D81" not in ftp.nlst())
    put(ftp, "/PIECES3.BIN", 10000, what="a file in three pieces")
    check("a file that would be in 33 pieces: 552", *refused_put(ftp, "/PIECES33.BIN", 33 * 4096, "552"))
    check("and nothing of it is there", "PIECES33.BIN" not in ftp.nlst())
    put(ftp, "/PIECES30.BIN", 30 * 4096 - 5, what="a file in thirty pieces")
    check("more than is free: 552", *refused_put(ftp, "/TOOMUCH.BIN", 20 * 4096, "552"))
    check("and nothing of that either", "TOOMUCH.BIN" not in ftp.nlst())
    n = 0
    while n < 20:
        if not stor(ftp, f"/FILL{n}.BIN", content(f"fill{n}", 4096)).startswith("226"):
            break
        note(f"/FILL{n}.BIN", f"fill{n}", 4096)
        n += 1
    check("cluster by cluster until the card is full", 5 <= n <= 9, n)
    check("not one more byte: 552", *refused_put(ftp, "/ONEBYTE.BIN", 1, "552"))
    put(ftp, "/NOTHING.BIN", 0, what="but an empty file")
    check("a file deleted makes room", ftp.delete("/PIECES3.BIN").startswith("250"))
    note("/PIECES3.BIN", None, 0)
    put(ftp, "/ROOM.BIN", 3 * 4096, what="for another one")
    check("what was there is as it was", fetch(ftp, "/BIG.BIN") == ref("BIG.BIN"))
    ftp.quit()


def open_only():
    """connected, not logged in"""
    ftp = ftplib.FTP()
    ftp.connect(HOST, 21, timeout=60)
    return ftp


def from_elsewhere():
    """a connection from an address of another network (ftptest.py has given the interface one): let in?"""
    s = socket.socket()
    s.settimeout(5)
    s.bind(("10.66.0.1", 0))
    try:
        s.connect((HOST, 21))
        s.close()
        return True
    except OSError:
        return False


def auth():
    """the card has an FTPD.CFG now: USER=tiwaz, PASS=Fir tree 24"""
    ftp = open_only()
    check("with a password set: nothing before the login, 530", *refused(ftp, "PWD", "530"))
    check("no listing either", *refused(ftp, "PASV", "530"))
    try:
        got = ftp.login("tiwaz", "wrong")
    except ftplib.Error as e:
        got = str(e)
    check("a wrong password: 530", got.startswith("530"), got)
    try:
        got = ftp.login("someone", "Fir tree 24")
    except ftplib.Error as e:
        got = str(e)
    check("a wrong name: 530", got.startswith("530"), got)
    check("still nothing: 530", *refused(ftp, "PWD", "530"))
    try:
        got = ftp.login("tiwaz", "fir tree 24")
    except ftplib.Error as e:
        got = str(e)
    check("the password in other letters, the third try: 421", got.startswith("421"), got)
    time.sleep(1)
    try:
        ftp.pwd()
        check("and the connection is closed", False, "it still answers")
    except (OSError, EOFError, ftplib.Error) as e:
        check("and the connection is closed", isinstance(e, (OSError, EOFError)) or str(e).startswith("421"), repr(e))
    ftp = open_only()
    check("the right name (in capitals) and password: 230", ftp.login("TIWAZ", "Fir tree 24").startswith("230"))
    check("and then everything", fetch(ftp, "/FTPTEST/ONE.BIN") == ref("FTPTEST/ONE.BIN"))
    names = ftp.nlst()
    check("the settings are in the listing now", "FTPD.CFG" in names, names)
    old = fetch(ftp, "/FTPD.CFG")
    check("and can be fetched", b"PASS=Fir tree 24" in old, old)
    put(ftp, "/AUTHED.BIN", 3000, what="a file stored after the login")
    got = stor(ftp, "/FTPD.CFG", b"# changed over FTP\r\npass=Second word\r\nremote=yes\r\n")
    check("new settings stored", got.startswith("226"), got)
    ftp.quit()
    r = sh(f"curl -sS --max-time 30 ftp://{HOST}/FTPTEST/ONE.BIN -o /tmp/anon.bin")
    check("curl without a name: not let in", r.returncode != 0, r.returncode)
    r = sh(f"curl -sS --max-time 30 -u 'tiwaz:Fir tree 24' ftp://{HOST}/FTPTEST/ONE.BIN -o /tmp/authed.bin")
    check("curl with name and password", r.returncode == 0 and open("/tmp/authed.bin", "rb").read() == ref("FTPTEST/ONE.BIN"), r.stderr)
    check("a client from another network is not let in", not from_elsewhere())


def auth2():
    """the server was started again: the settings stored over FTP count (any name, a new password, REMOTE=YES)"""
    ftp = open_only()
    try:
        got = ftp.login("tiwaz", "Fir tree 24")
    except ftplib.Error as e:
        got = str(e)
    check("after a new start the old password is wrong: 530", got.startswith("530"), got)
    check("the new one, with any name: 230", ftp.login("whoever", "Second word").startswith("230"))
    check("and the file stored before is there", fetch(ftp, "/AUTHED.BIN") == content("/AUTHED.BIN3000", 3000))
    ftp.quit()
    check("REMOTE=YES: a client from another network is let in", from_elsewhere())


def refused_put(ftp, path, size, code):
    """a STOR that must not work: at once, or when the data has come"""
    got = stor(ftp, path, content(path, size))
    return got.startswith(code), got


try:
    {"basic": basic, "loss": loss, "again": again, "held": held, "idle": idle, "write": write, "wloss": wloss, "wheld": wheld, "mounted": mounted,
     "tight": tight, "auth": auth, "auth2": auth2}[sys.argv[1]]()
except Exception as e:  # whatever a check did not expect: the part did not run through
    check(f"the part '{sys.argv[1]}' ran through", False, repr(e))
print("DONE", flush=True)
sys.exit(1 if failed else 0)

"""client: in the container, what FTP clients see of the MEGA65's server.

    python3 client.py basic | loss | again | held | idle

ftptest.py runs it (docker exec). /ref has the files that were put on the SD
card's image, so what the server sends can be compared byte for byte. Prints
a line PASS or FAIL for every check and ends with 1 if one failed.
"""
import ftplib
import io
import os
import socket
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


try:
    {"basic": basic, "loss": loss, "again": again, "held": held, "idle": idle}[sys.argv[1]]()
except Exception as e:  # whatever a check did not expect: the part did not run through
    check(f"the part '{sys.argv[1]}' ran through", False, repr(e))
print("DONE", flush=True)
sys.exit(1 if failed else 0)

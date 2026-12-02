"""bridge: in the container, the cable between Xemu's Ethernet and Linux.

It makes a TAP device (tap0, 10.65.0.1/24), starts a DHCP server on it that
hands out 10.65.0.65, and listens on TCP port 6565. Xemu connects there
(-ethertap tcp:127.0.0.1:6565, the port published by docker run); every
Ethernet frame travels as two bytes of length, high byte first, and the
frame.

A number N in /tmp/drop makes it lose every Nth frame in each direction, to
see what the two ends do about it. /tmp/frames counts what passed:
"to-mega65 from-mega65 dropped".
"""
import fcntl
import os
import select
import socket
import struct
import subprocess

TUNSETIFF, IFF_TAP, IFF_NO_PI = 0x400454CA, 0x0002, 0x1000
PORT = 6565


def drop_every():
    try:
        return int(open("/tmp/drop").read().strip() or 0)
    except (OSError, ValueError):
        return 0


def main():
    tap = os.open("/dev/net/tun", os.O_RDWR)
    fcntl.ioctl(tap, TUNSETIFF, struct.pack("16sH", b"tap0", IFF_TAP | IFF_NO_PI))
    subprocess.run(["ip", "addr", "add", "10.65.0.1/24", "dev", "tap0"], check=True)
    subprocess.run(["ip", "link", "set", "tap0", "up"], check=True)
    subprocess.Popen(["dnsmasq", "--keep-in-foreground", "--interface=tap0", "--bind-interfaces", "--port=0",
                      "--dhcp-range=10.65.0.65,10.65.0.65,255.255.255.0,1h", "--dhcp-option=3", "--dhcp-option=6",
                      "--dhcp-authoritative", "--dhcp-leasefile=/tmp/leases", "--log-dhcp",
                      "--log-facility=/tmp/dnsmasq.log"])
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(1)
    print("listening", flush=True)
    conn, buf, count = None, b"", [0, 0, 0]
    while True:
        r, _, _ = select.select([tap, srv] + ([conn] if conn else []), [], [])
        if srv in r:
            if conn:
                conn.close()
            conn, _ = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            buf, count = b"", [0, 0, 0]
            print("xemu connected", flush=True)
        if tap in r:
            frame = os.read(tap, 4096)
            if conn:
                count[0] += 1
                n = drop_every()
                if n and count[0] % n == 0:
                    count[2] += 1
                else:
                    try:
                        conn.sendall(struct.pack(">H", len(frame)) + frame)
                    except OSError:
                        conn = None
        if conn and conn in r:
            try:
                data = conn.recv(65536)
            except OSError:
                data = b""
            if not data:
                conn.close()
                conn = None
                print("xemu gone", flush=True)
                continue
            buf += data
            while len(buf) >= 2 and len(buf) >= 2 + struct.unpack(">H", buf[:2])[0]:
                size = struct.unpack(">H", buf[:2])[0]
                frame, buf = buf[2:2 + size], buf[2 + size:]
                count[1] += 1
                n = drop_every()
                if n and count[1] % n == 0:
                    count[2] += 1
                elif len(frame) >= 14:
                    os.write(tap, frame)
        with open("/tmp/frames.new", "w") as f:    # (whole or not at all: a client reads it meanwhile)
            f.write("%d %d %d\n" % tuple(count))
        os.replace("/tmp/frames.new", "/tmp/frames")


main()

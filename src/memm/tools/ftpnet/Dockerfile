# The other end of the cable for FTPD's test (ftptest.py): a Linux with a TAP
# device, a DHCP server and FTP clients. bridge.py connects the TAP device to
# Xemu's Ethernet (xmega65 -ethertap tcp:127.0.0.1:6565).
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 iproute2 iputils-ping dnsmasq-base curl lftp tnftp wget tcpdump mtools \
    && rm -rf /var/lib/apt/lists/*
COPY bridge.py /bridge.py
CMD ["python3", "-u", "/bridge.py"]

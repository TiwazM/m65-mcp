# The other end of the cable for FTPC's test (ftpctest.py): the container of
# FTPD's test (the memm repository's tools/ftpnet: a TAP device, a DHCP
# server, the bridge to Xemu's Ethernet) with an FTP server in it.
FROM memm-ftpnet
RUN apt-get update && apt-get install -y --no-install-recommends python3-pyftpdlib \
    && rm -rf /var/lib/apt/lists/*

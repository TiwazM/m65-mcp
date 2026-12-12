#!/bin/sh
# FTPC, the FTP client: out/ftpc.prg (with its labels, for the tests) and
# out/ftpc.d81, a disk with it: mount it and RUN"FTPC"
set -e
cd "$(dirname "$0")"
mkdir -p out
acme -f cbm -l out/ftpc.lbl -o out/ftpc.prg ftpc.asm
python3 -I ../memm/tools/mkd81.py out/ftpc.d81 "FTPC 0.2" out/ftpc.prg=FTPC > /dev/null
ls -l out/ftpc.prg out/ftpc.d81

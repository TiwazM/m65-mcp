#!/bin/zsh
# Builds MEMM into out/: the loader, the modules, the examples, the memory
# test, and a disk image with all of it (out/memm.d81).
#   src/memm/build.sh
# Needs ACME 0.97 or later, and m65rs (MEGA65 Studio) for its BASIC 65
# tokeniser: M65RS=path/to/m65rs if it is not /Applications/mega65studio's.
set -e
here=${0:A:h}
out=$here/out
m65rs=${M65RS:-/Applications/mega65studio/m65rs}
mkdir -p $out
acme -f cbm -I $here -o $out/hello.mem $here/modules/hello.asm
acme -f cbm -I $here -o $out/hello.prg $here/examples/hello.asm
mcp=$here/../mcp
acme -f cbm -I $here -I $mcp/include -I $mcp/sdk -o $out/mcplib.mem $here/modules/mcplib.asm
acme -f cbm -I $here -I $mcp/include -I $mcp/sdk -o $out/mcpdemo.prg $here/examples/mcpdemo.asm
acme -f cbm -I $here -l $out/ftpd.lbl -o $out/ftpd.mem $here/modules/ftpd.asm     # (the labels: for ftptest.py)
acme -f cbm -I $here -o $out/ftp.prg $here/examples/ftp.asm
acme -f cbm -I $here -DWRITE=1 -o $out/ftpw.prg $here/examples/ftp.asm
acme -f cbm -I $here -o $out/memtest.prg $here/memtest.asm
acme -f cbm -I $here -DFAULT=1 -o $out/memtest-fault.prg $here/memtest.asm   # (not on the disk: for test.py)
$m65rs basic tokenize -o $out/memm.sys.prg $here/memm.bas > /dev/null
$m65rs basic tokenize -o $out/autoboot.prg $here/autoboot.bas > /dev/null
$m65rs basic tokenize -o $out/autoexec.prg $here/autoexec.bas > /dev/null
python3 -I $here/tools/mkd81.py $out/memm.d81 "MEMM 1.0" \
    $out/autoboot.prg=AUTOBOOT.C65 $out/memm.sys.prg=MEMM.SYS $here/config.sys=CONFIG.SYS,S $out/autoexec.prg=AUTOEXEC.BAT \
    $out/hello.mem=HELLO.MEM $out/mcplib.mem=MCPLIB.MEM $out/ftpd.mem=FTPD.MEM \
    $out/hello.prg=HELLO $out/mcpdemo.prg=MCPDEMO $out/ftp.prg=FTP $out/ftpw.prg=FTPW $out/memtest.prg=MEMTEST

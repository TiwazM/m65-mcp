# FTPC: an FTP client with two panels

The SD card's files on the left, an FTP server's on the right, and a key
that copies the file under the bar to the other side. An ordinary program
for BASIC 65: it needs no extended memory and no coprocessor, so it runs
on the MEGA65's own core as on M65-MCP's.

**State: version 0.1, a first version. It passes its test in Xemu
(`ftpctest.py`, 77 checks), and it has copied files both ways on a
MEGA65 R6 with the release core 0.97 and ROM 920413 (2026-12-11): a disk
image from the card to a server, and five files (0 bytes to 3 MB, a disk
image among them) from the server to the card, each byte for byte the
original by another reader; 3 MB onto the card took about five seconds.**

## Using it

`build.sh` makes `out/ftpc.d81`. Mount it and `RUN"FTPC"`. The MEGA65 needs
a network cable and a network with a DHCP server.

| key | |
|---|---|
| cursor up, down | the bar |
| cursor left, right, TAB | the side |
| HOME | the bar to the first entry |
| RETURN | enters the directory under the bar (`..` leads up) |
| F1 | asks for the FTP server: its address, the user, the password |
| F3 | reads both sides again |
| F5 | copies the file under the bar to the other side |
| RUN/STOP | stops a copy; otherwise ends the program |

The server is given by its address (four numbers, as in `192.168.1.20`).
No user means `anonymous`.

## What it does

- Both directions, with the length in KB and a percentage while it copies.
- A file that is there already is replaced only after a question.
- A disk image (`.D81`, `.D64`, `.D65` ...) is written to the card in one
  piece, as the MEGA65 needs it to mount it, or not at all.
- A copy to the card that fails or is stopped leaves the card as it was:
  the file's data goes into free clusters, and the FAT and the directory
  are written only when all of it has come.
- The lists are in order: directories first, then by name.
- The server's listing is asked for with MLSD, and with LIST where a
  server does not know that (the lines of `ls -l`, or of a Windows server).

## What it does not do

- **Only plain FTP.** No FTPS and no SFTP: the password and the files
  cross the network as they are. That is for a server in your own network.
- No names, only addresses (no DNS).
- Passive mode only.
- Directories are not copied, nothing is deleted, renamed or made.
- The card's names show in capitals (Hyppo gives them so), and a file goes
  to the server under that name.
- A name of more than 120 characters is left out of a list. A list takes
  as many entries as fit in its memory (48 KB for the card's, 64 KB for the
  server's: some 1,500 and 2,000 entries with names of 25 characters); the
  panel says when there were more.
- The date of a file copied to the card is a fixed one.

## Not tried

- A board other than the R6, PAL, a core other than release 0.97.
- On the board: stopping a copy, the question before replacing, a server
  that knows only LIST. (Xemu's test has them.)
- A server in another network (through the router). The code is there.
- A server that lists in the Windows way.
- A card that is full or in many pieces (FTPD's test does that for the
  same code).
- A ROM other than 920413 (the program puts BASIC's memory map back as
  that ROM has it when it ends).

## How it is made

`ftpc.asm` has the overview. The network (Ethernet, DHCP, TCP) and the
card's FAT32, reading and writing, are FTPD's, the FTP server of the memm
repository (`modules/ftpd.asm`, `modules/ftpdw.asm`): `net.asm`,
`fat.asm`, `fatw.asm` and `defs.asm` were cut out of it and changed in a
few places, once. They are copies: a fix in
one place is not in the other. New here: `client.asm` (ARP questions,
connections opened by us, FTP from the asking side) and `panel.asm` (the
lists, the screen, the keys).

## The test

    python3 -I ftpctest.py

Xemu as an ordinary MEGA65, and behind its Ethernet a Docker container
with a DHCP server and pyftpdlib's FTP server. The program is driven by
keys and judged by its screen, by what a second reader finds on the card
image, by macOS's `fsck_msdos`, and by what the server has afterwards. It
needs the memm repository beside this one (its test's container and card
image), Docker, m65rs, and an Xemu with `-ethertap tcp:`, which is so far
only a local change in the xemu-mcp checkout.

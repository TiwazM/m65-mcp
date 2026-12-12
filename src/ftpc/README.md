# FTPC: an FTP client with two panels

The SD card's files on the left, an FTP server's on the right, and a key
that copies what is under the bar, or marked, to the other side: files,
and directories with all that is in them. An ordinary program for
BASIC 65: it needs no extended memory and no coprocessor, so it runs
on the MEGA65's own core as on M65-MCP's.

**State: version 0.2. It passes its test in Xemu (`ftpctest.py`, 128
checks), and it has run on a MEGA65 R6 with ROM 920413:**

- **0.2 on the M65-MCP 1.5 core (2026-12-12):** a server at port 2121; a
  directory of ten files in four directories (3 MB, a disk image and an
  empty directory among them) from the server onto the card in under six
  seconds; three marked files with the question answered N, then A;
  RUN/STOP in the middle of a directory; a marked directory and a marked
  file back to the server, where they were the originals byte for byte.
  Another reader found the card's new directories and files as they
  should be, the disk image in one piece, and the card's count of free
  clusters right after they were deleted again.
- **0.2 on the release core (2026-12-12):** a whole directory with the
  directories in it copied in one go, in ordinary use; it looked right,
  and nothing was compared byte for byte there.
- **0.1 on the release core 0.97 (2026-12-11):** a disk image from the
  card to a server, and five files (0 bytes to 3 MB, a disk image among
  them) from the server to the card, each byte for byte the original by
  another reader; 3 MB onto the card took about five seconds.

## Using it

`build.sh` makes `out/ftpc.d81`. Mount it and `RUN"FTPC"`. The MEGA65 needs
a network cable and a network with a DHCP server.

| key | |
|---|---|
| cursor up, down | the bar |
| cursor left, right, TAB | the side |
| HOME | the bar to the first entry |
| RETURN | enters the directory under the bar (`..` leads up) |
| SPACE | marks the entry under the bar, or takes its mark away; the bar goes on |
| `*` | turns the marks of the panel around: with none marked, all are |
| F1 | asks for the FTP server: its address, the user, the password |
| F3 | reads both sides again |
| F5 | copies what is marked to the other side; with nothing marked, what is under the bar |
| RUN/STOP | stops a copy; otherwise ends the program |

The server is given by its address (four numbers, as in `192.168.1.20`),
and its port after a colon if that is not 21 (`192.168.1.20:2121`). No
user means `anonymous`.

A marked entry shows in yellow with a star before its length. F5 on a
directory, or with a directory among what is marked, copies it with all
that is in it, directories in directories too, and empty ones; a
directory that is there already on the other side is added to.

## What it does

- Both directions, with the length in KB and a percentage while it copies.
- Several files and whole directories in one go; at the end it says how
  many files are copied and how many are not, with the last reason.
- A file that is there already is replaced only after a question. When
  more than one file is copied the question names the file, and `A`
  answers it for all that follow. RUN/STOP ends the whole copy.
- What cannot be copied (a name the card cannot have, a file the server
  refuses) is left out and counted, and the copy goes on; a broken
  connection, a card that cannot be written or is full, end it.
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
- Nothing is deleted or renamed, and no directory is made but for a copy.
- When directories are copied: a path of more than about 200 characters
  below where the copy started is left out, and so is a directory when
  too many wait their turn (their paths have 5.5 KB). On the card a name
  has 64 characters at most. All of that is counted as not copied.
- Going to the server, a file is asked about only if the server has it
  under the very same name, capitals and all.
- The card's names show in capitals (Hyppo gives them so), and a file goes
  to the server under that name.
- A name of more than 120 characters is left out of a list. A list takes
  as many entries as fit in its memory (48 KB for the card's, 64 KB for the
  server's: some 1,500 and 2,000 entries with names of 25 characters); the
  panel says when there were more.
- The date of a file copied to the card is a fixed one.

## Not tried

- A board other than the R6, PAL, a core other than release 0.97.
- On the release core, the checks 0.2 had on M65-MCP's (it has copied a
  directory tree there, see above).
- On the board: a server that knows only LIST, a full card, a directory
  that is there already on the server. (Xemu's test has them.)
- Directories with hundreds of entries, or many levels deep.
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
connections opened by us, FTP from the asking side), `panel.asm` (the
lists, the screen, the keys) and `copy.asm` (F5: files, what is marked,
directories; and making a directory on the card, which FTPD's code did
not do: a cluster with `.` and `..`, then the FAT, then the entry).

A directory is copied without a list of its own: the list at work is
gone through, its files are copied and its directories put aside (their
paths, on a stack); then the one put aside last is entered on both
sides, read into the panel's own list, and gone through in the same way.
The panels are read again when the copy ends.

## The test

    python3 -I ftpctest.py

Xemu as an ordinary MEGA65, and behind its Ethernet a Docker container
with a DHCP server and pyftpdlib's FTP server. The program is driven by
keys and judged by its screen, by what a second reader finds on the card
image, by macOS's `fsck_msdos`, and by what the server has afterwards. It
needs the memm repository beside this one (its test's container and card
image), Docker, m65rs, and an Xemu with `-ethertap tcp:`, which is so far
only a local change in the xemu-mcp checkout.

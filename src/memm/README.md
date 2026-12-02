# MEMM - the MEGA65 Extended Memory Manager

On a core with 512 KB of chip RAM the MEGA65 has 128 KB at `$60000-$7FFFF`
that the ROM, BASIC 65 and Hyppo know nothing about. MEMM puts it to use
the way DOS used its high memory: at start-up a loader fills it with
**modules**, helper code that stays there, and any program can then find a
module by name and call it.

```
MEMM 1.0 - MEGA65 EXTENDED MEMORY MANAGER
HELLO.MEM LOADED HIGH AT $60100, 84 BYTES
MCPLIB.MEM LOADED HIGH AT $60200, 1014 BYTES
FTPD.MEM LOADED HIGH AT $60600, 49152 BYTES
128K EXTENDED MEMORY: 3 MODULES, 78K FREE
```

It needs a core that has the RAM (see "The core" below). On any other
MEGA65 the loader says so and goes on, and a program that asks for a
module is told there is none.

**Where it stands (2026-12-01):** all of it works in Xemu, and its test
passes there. On a MEGA65 it has run on one R6. The first core
(pre-release
[v1-512k](https://github.com/TiwazM/m65-mcp/releases/tag/v1-512k)) was
loaded over JTAG and then flashed into a slot: from the slot `MEMTEST`
for 73 passes without an error (31 before, over JTAG), then what
`test.py` checks, step by step (the start-up, both examples, a reset,
the memory test from the disk, and its twin with the faults, which it
named). The core of release
[v1.2](https://github.com/TiwazM/m65-mcp/releases/tag/v1.2), the same
with the newer 720p, passed those steps loaded over JTAG. That release
has the core file and the disk. `FTPD`, the FTP server, is newer than
that release; it runs in Xemu and on an R6 (see "FTPD" below).

## What is here

| | |
|---|---|
| `memm.bas` | `MEMM.SYS`, the loader, in BASIC 65 |
| `autoboot.bas` | `AUTOBOOT.C65`, which the MEGA65 runs at start-up: it runs `MEMM.SYS` |
| `config.sys` | `CONFIG.SYS`, the modules to load: a line `DEVICEHIGH=NAME` each |
| `autoexec.bas` | `AUTOEXEC.BAT`, a BASIC program the loader runs when it is done, if the disk has one |
| `memm.inc` | for a program (find a module, call it) and for a module (its header) |
| `modules/hello.asm` | `HELLO.MEM`, a first module: three entries |
| `modules/mcplib.asm` | `MCPLIB.MEM`, the M65-MCP SDK's library as a module |
| `modules/ftpd.asm`, `modules/ftpdw.asm`, `modules/ftpdc.asm`, `modules/ftpdh.asm` | `FTPD.MEM`, an FTP server for the SD card's files (see "FTPD" below); the second file is its writing side, the third its settings and the login, the fourth its web side |
| `examples/hello.asm` | a program that calls `HELLO` |
| `examples/mcpdemo.asm` | a program that calculates with the MCP and prints through `MCPLIB` |
| `examples/ftp.asm` | `FTP` and `FTPW`, the programs that start the FTP server |
| `memtest.asm` | `MEMTEST`, a test of the extended memory itself (see "MEMTEST" below) |
| `tools/mkd81.py` | makes the disk image |
| `build.sh`, `test.py` | build everything into `out/`; try it in Xemu |
| `ftptest.py`, `tools/ftpnet/` | the FTP server's test: Xemu, and a Linux in a container at the other end of its network cable |
| `tools/fatcheck.py` | checks the FAT32 file system of an SD card image, for that test |

## Trying it

```
zsh src/memm/build.sh           # out/memm.d81, and the files in it
```

- **In Xemu** (see below): `xmega65 -ram512 -8 src/memm/out/memm.d81`.
  It starts, loads the modules and stops at `READY.`; then `RUN"HELLO"` and
  `RUN"MCPDEMO"`.
- **On a MEGA65** with a 512 KB core: copy `memm.d81` to the SD card, mount
  it, and type `BOOT`. `RUN"MEMTEST"` tests the memory itself.

`python3 -I src/memm/test.py` does the first by itself and compares the
screens, with the extended memory and without: ten checks.

## The memory

```
$60000  the header, one page
          +0   "MEMM"
          +4   the version: 1
          +5   the number of modules
          +6   the first free page (2 bytes), counted from $60000
          +16  the directory, 15 entries of 16 bytes:
                 +0   the name, 8 characters, padded with spaces
                 +8   its first page (2 bytes), counted from $60000
                 +10  its length in bytes (2 bytes)
                 +12  its version
                 +13  the number of its entries
$60100  the modules, each from a page boundary
$7FFFF  the end
```

Nothing is ever unloaded: the loader fills the memory from the bottom,
once. A reset keeps it, and the loader then finds its own header and
loads nothing again.

## A module

A module is assembled to run at `$4000`, and its code is at most 16 KB,
because that is where it shows while it is called: the caller maps it to
`$4000-$7FFF` for the call. It starts with sixteen bytes (`+memm_module` in `memm.inc`
writes them) and then its jump table, three bytes an entry:

```
* = MEMM_WINDOW
        +memm_module "HELLO   ", 1, 3, hello_end    ; name, version, entries, its end
        jmp e_version           ; entry 0
        jmp e_add               ; entry 1
        jmp e_text              ; entry 2
```

On the disk it is an ordinary PRG file (its load address, `$4000`, is not
used). The length in its header may be more than the file has: what is
beyond the file is the module's own memory, which the loader reserves and
does not clear. `FTPD` has its buffers there. That memory may reach beyond
the 16 KB: the rest never shows at `$4000`, but the module can find its
own place in MEMM's directory and have the DMA copy to and from it, as
`FTPD` does with a buffer of 32 KB.

What a module can count on, and what not:

- A, X and Y come from the caller and go back to it, with the flags.
- Interrupts are off for the whole call.
- The first 16 KB of memory (`$0000-$3FFF`) and everything from `$8000` up
  is the caller's: the KERNAL at `$E000`, the I/O at `$D000`, the caller's
  own program if it is below `$4000`. An address the caller hands over
  must be outside `$4000-$7FFF`.
- Printing through the KERNAL (`$FFD2`) works from a module with ROM
  920413, scrolling included. No other KERNAL call has been tried from
  one; disk access in particular changes the memory map itself.
- Hyppo's calls (the trap at `$D640`) work from a module, those for the SD
  card's files among them. Hyppo reads the lower 32 KB as they are mapped
  when it is called, so the page it wants for a directory entry can be one
  of the module's own.
- A module may set its own base page (`TAB`), if it gives the KERNAL its
  page 0 back for every call and before it returns.
- A module cannot call another module.

## A program

```
        !source "memm.inc"
        ...
        ldx #<name              ; "HELLO   ": 8 characters, padded
        ldy #>name
        jsr memm_find           ; carry set: A = 1 no manager, 2 no such module
        bcs none
        lda #3
        sta memm_reg_x          ; what the module gets in X
        lda #4
        sta memm_reg_y
        lda #1                  ; its entry 1
        jsr memm_call
        lda memm_reg_a          ; what it returned in A
        ...
        +memm_library           ; the two routines and their variables: once, below $4000
```

`memm_find` and `memm_call` assume the memory map a program started from
BASIC 65 runs under (`RUN`, or `SYS` with the default `BANK`), and put it
back when they are done. The code that calls them, and `+memm_library`
itself, must be below `$4000`: whatever the program has at `$4000-$7FFF`
is out of sight during a call.

## FTPD

`RUN"FTP"` makes the MEGA65 an FTP server for the files on its SD card
(the FAT32 part, where the disk images are), until a key is pressed. A
client can look around and fetch files. `RUN"FTPW"` starts the same
server with writing allowed: a client can then also store files on the
card and delete files.

```
FTPD 1.1 - THE SD CARD'S FILES FOR AN FTP CLIENT
READING ONLY: NOTHING ON THE CARD CAN BE CHANGED
NO PASSWORD: ANYONE WHO CAN REACH IT IS LET IN
ONLY FOR CLIENTS IN THIS NETWORK
ASKING FOR AN ADDRESS (DHCP) .
FOR A BROWSER: HTTP://192.168.1.65
FTP://192.168.1.65 - ANY KEY STOPS THE SERVER
CLIENT 192.168.1.20
  LIST /
  SEND /MEGA65.D81
CLIENT GONE
```

**Where it stands (2026-12-02):** it runs in Xemu, with a Linux at the
other end of the network, and on one MEGA65, an R6 with the 512 KB core
on a home network (see "Its test" below for both). There it got its
address from the router and sent 510 to 670 KB a second to a computer on
Wi-Fi. Writing (`FTPW`) has run there on the R6's internal SD card: it
takes 565 to 595 KB a second.

The server itself is the module `FTPD.MEM` (21 KB of code and texts, and
27 KB of buffers after it); `FTP` and `FTPW` are the 400 bytes that find it and
call its entry 1, with a 0 or a 1 in A for reading only or writing too.
From a client, with the address the screen shows:

```
curl ftp://192.168.1.65/                        # the root directory
curl -O ftp://192.168.1.65/MEGA65.D81           # a file
curl -T GAME.D81 ftp://192.168.1.65/            # a file onto the card (FTPW)
lftp 192.168.1.65                               # or any other client, in passive mode
```

Any user name and password will do, and none is needed, unless the card
has settings that say otherwise:

### In a browser

The same server answers a browser at `http://` and its address, with a
page for every directory: its directories and files as links, a file's
length beside it. A click on a file fetches it. Started with `FTPW`, the
page also has a button to choose files and takes files dropped on it,
which it stores in the directory shown, one after the other, saying how
far each one is in percent, and a delete button beside every file. With a password in `FTPD.CFG` the
browser asks for the name and password.

| the browser asks | |
|---|---|
| `GET` of a directory | its page |
| `GET` of a file | the file |
| `PUT` of a file | `FTPW`: the request's body becomes the file (a file of that name is replaced) |
| `DELETE` of a file | `FTPW`: it is deleted |

So `curl -T GAME.D81 http://192.168.1.65/` stores a file too, and
`curl -X DELETE` deletes one. What to know:

- **One transfer at a time**, and every answer ends with its connection
  closed. A browser that asks while a file is on its way, its own or
  someone else's, gets a short page that says so and asks again by itself
  every two seconds; a click on a file then starts the download when the
  other transfer is done. While the page stores files it holds clicks on
  its own links back, with a word why: following one would break the
  upload off.
- **Not while FTP transfers** either: the browser's connection uses the
  place of FTP's data connection. From an FTP client's `PASV` to the end
  of its transfer, and for as long as it stays connected after a `PASV`
  without one, a browser gets that same page; and while a browser is
  served, an FTP command waits.
- **HTTP, not HTTPS**: the name and password go over the network as they
  are, as FTP's do.
- The page's storing and deleting needs the browser's JavaScript.

### Its settings: FTPD.CFG

A text file `FTPD.CFG` in the SD card's first directory, read when the
server starts. Without it the server is as described so far.

```
; who is let in
USER=tiwaz
PASS=Fir tree 24
REMOTE=YES
```

- **`PASS=`** sets a password. A client must then log in before the
  server does anything for it: no listing, no file. Three wrong tries
  and the connection is closed. The password is taken as written, small
  and capital letters apart, up to 32 characters.
- **`USER=`** is the name that goes with it, small or capital letters
  alike. Without this line any name will do.
- **`REMOTE=YES`** lets clients from other networks in. Without it the
  server answers a connection only from the network it is in itself: the
  one its address and the mask from the DHCP server describe. That is
  the rule with or without the file.
- A line an entry; lines that start with `;` or `#` are for the reader;
  the first 512 bytes of the file count.
- **Without a password the file is out of reach over the network**: not
  listed, fetched, stored or deleted. Otherwise anyone could set a
  password, or read the name. So the first one is made on a computer, or
  on the card by other means. With a password, the client that has logged
  in sees the file and can store a new one, which counts when the server
  is started the next time.
- FTP sends the password as it is, readable for whoever listens on the
  network. It keeps the other people and devices of a home network out,
  no more: this is not a server for a network one does not trust.

| the client says | |
|---|---|
| `USER`, `PASS` | any, or the name and password of `FTPD.CFG` |
| `PWD`, `CWD`, `CDUP` | the directory; paths with `/`, `.` and `..` |
| `PASV`, `EPSV` | the data connection, opened by the client |
| `LIST`, `NLST` | a directory, as `ls -l` writes it or the names only |
| `RETR`, `SIZE` | a file, its length |
| `SYST`, `FEAT`, `TYPE`, `MODE`, `STRU`, `OPTS`, `NOOP`, `ABOR`, `QUIT` | answered |
| `STOR`, `DELE` | with `FTPW`: a file onto the card (a file of that name is replaced), a file off it. With `FTP`: 550, read-only |
| `MKD`, `RMD`, `RNFR`, `APPE` | 550: not in this version |
| `PORT`, `EPRT` | 502: passive mode only |

How it is made, in short (the source's first page has more):

- The Ethernet controller is polled: a module runs with interrupts off.
- It asks a DHCP server for its address, under the name `MEGA65`.
- It answers ARP and ping. It never asks for an address itself: an answer
  goes to where the question came from, so it needs no netmask and no
  router's address, and works through a router all the same.
- Its TCP has two connections, the control connection and one for data.
  Up to 15 KB of a file are on their way to the client at a time, in
  segments of 1,460 bytes. When the client acknowledges the same byte
  three times, or nothing for half a second, the first segment it has
  not acknowledged is sent again, and then the next one it misses for
  every answer. The wait doubles each time it passes in vain; after the
  ninth the connection is given up.
- The directories come from Hyppo, entry by entry. A file's sectors the
  server reads from the card itself, following the FAT: Hyppo's call
  returns only when the card has answered, and the server would rather
  send while the card reads: it asks for the next sector first and then
  makes the segment. The DMA copies a sector into the file buffer, and a
  segment from there to the Ethernet controller.
- The module is 48 KB, and only its first 16 KB show at `$4000` when it
  is called. The server maps the next 16 KB to `$8000` itself while it
  runs, and puts the KERNAL back at `$E000` only to print. The last
  16 KB are the file buffer, which never shows: the DMA reaches it.

How it writes (`modules/ftpdw.asm` has more):

- The card's FAT32 is written by the server itself, as it is read by it.
  Hyppo can create a file only when its length is known beforehand, with
  a short name, and FTP does not say how long a file will be.
- **The data first, then the FAT, then the directory.** What the client
  sends goes into clusters the FAT has as free. Only when the client has
  sent all of it are the clusters written into the FAT (both copies) and
  then the entry into the directory. An upload that breaks off, by the
  client, the network or a key on the MEGA65, has changed nothing the
  file system knows of.
- One routine writes a sector, and it refuses every sector outside the
  FAT32 partition, and the partition's first one.
- A new file starts where 256 clusters in a row are free (1 MB with
  clusters of 4 KB), looked for from where the card suggests, and goes on
  in the next free clusters. On a card with room, a file is in one piece.
- **A disk image is in one piece, or it is not stored.** Hyppo mounts
  only an image whose clusters follow one another. For a name that ends
  in `.D` and two digits (`.D81`, `.D64`, `.D65`, ...) the server looks
  for room for the whole image in a row (800 KB, or 5.5 MB for a `.D65`)
  and answers 552 at once if the card has none; and if the image turns
  out longer than that room, it ends with 552 where another file would
  go on elsewhere.
- What has come in whole sectors goes to the card in one run, up to 31
  sectors: the card is told the first, the next ones and the last, which
  it writes more than twice as fast as sector by sector. If the upload
  ends in the middle of a run, the card still gets that run's last
  sector, in one of the file's own clusters, so that it is left at
  nothing.
- A name that is not a short one (more than 8 + 3 characters, small
  letters, spaces) gets long name entries and a short name like
  `LONGNA~1.TXT` beside them, as other systems make them.
- A file that is stored again keeps its directory entry; its old
  clusters are given back after the new ones are in place.

What to know about it:

- **One client at a time.** A second one is refused while the first is
  connected, and a client that says nothing for five minutes is dropped.
  A client that opens several connections at once must be told to use
  one.
- **The MEGA65 does nothing else meanwhile**: interrupts are off until a
  key ends the server. BASIC, the mounted disk and the other modules are
  as they were afterwards.
- **Passive mode only**, which is what today's clients use by themselves.
- **DHCP only.** There is no way to give it a fixed address, and it does
  not renew its lease: on a network with short leases, stop and start it.
- **Names come as Hyppo gives them**: in capitals, long names up to 64
  characters. A client may write them in small or capital letters. A
  file with a long name is found by that name only, not by its short one
  (`MEGADE~1.D81`). Every entry is dated 1 January 1980, because Hyppo
  does not pass the date on.
- **Anyone on the network can read the card** while the server runs, and
  with `FTPW` anyone can store files on it and delete files, unless
  `FTPD.CFG` sets a password. Clients from other networks are not let in
  unless it says so. Writing has its own program all the same.
- **Writing, what is not there:** no directories made or removed, no
  renaming, no appending. A name has at most 64 characters, of the ones
  FAT allows. A file is in at most 32 pieces: on a card whose free space
  is more broken up than that, a large upload ends with 552. A file that
  is a directory, marked read-only, or mounted as a disk image is neither
  replaced nor deleted.
- **A stored file is dated 2 December 2026**: the clock is not read yet.
- **A card with little room** makes an upload start slowly: the server
  looks through the FAT for free clusters before it answers, which can
  take a minute on a large card that is nearly full.
- **IPv4 only**, and no fragments: neither is needed on a home network.
- Not tried: the RESTORE key while it runs, and a run of hours.

### Its test

`python3 -I src/memm/ftptest.py` runs the server in Xemu against a real
TCP and real clients: 240 checks, all passing on 2026-12-03.

- The other end of the cable is a Linux in a Docker container
  (`tools/ftpnet`): its kernel's TCP, `dnsmasq` as the DHCP server, and
  the clients Python's `ftplib`, `curl`, `wget`, `lftp` and `tnftp`.
- Xemu's Ethernet reaches it over a TCP connection, `-ethertap
  tcp:127.0.0.1:6565`, an addition to the `mcp` branch's Xemu (see "The
  core" below): Xemu's own way, a TAP device, is for Linux only.
  `bridge.py` in the container passes the frames to a TAP device there,
  and can lose every Nth frame on purpose.
- The SD card is a copy of Xemu's image with test files put on it by
  `mtools`, so every byte the server sends has a known original: files of
  0, 1, 512, 4,096, 70,001 and 300,000 bytes, a long name, a directory in
  a directory.

It checks the listing and every file against the originals, paths and
names in other letters, the refusals (no such file, read-only, active
mode, a second client), a transfer the client breaks off, a client that
never opens the data connection, a silent client, the same downloads with
every eleventh frame lost in both directions, a key that stops the server
with a client connected, a second start, and a start with no DHCP server
and on a machine without the extended memory. In Xemu `curl` gets about
950 KB a second (180 with the first way of sending); that says little
about a MEGA65, whose card takes its time for a sector and Xemu's none.

For writing, it starts the server again with `FTPW` and stores files of
0 to 3,000,000 bytes, with short names, long ones, names in small
letters and names that start alike; stores files again, larger, smaller,
empty and under their name in other letters; puts ninety files with long
names into one directory, which needs more clusters for them; deletes;
breaks an upload off with a reset, and stops the server with a key in the
middle of another; uploads with every eleventh frame lost; stores a disk
image, mounts it, lists it and starts the server from it, which then
refuses to delete or replace it. Then it takes every free cluster of the
card image away but 41 single ones far apart, and stores files in three
and in thirty pieces, one that would need 33 (refused, nothing kept), and
single clusters until the card is full; a disk image is refused there at
once. On the card with room a disk image of 5.5 MB is stored too, and
every stored image must be in one piece.

For the settings it starts on a new card image with an `FTPD.CFG` put
there by `mtools`: nothing is done before the login, a wrong password and
a wrong name are refused and the third try closes the connection, the
right ones let the client in, `curl` with and without them, the settings
fetched and new ones stored, which count after the next start; a client
from another network is refused, and let in with `REMOTE=YES`. Without
the file, the server refuses to store one.

For the web side it asks as a browser does (Python's `http.client`): the
page of the first directory and of others, with and without the slash,
names with spaces, files against their originals, twenty pages in a row;
files of 0 to 3,000,000 bytes and a disk image stored with `PUT` and
fetched again, a long name, a file replaced; `DELETE`; the refusals (no
such file, a directory, a name that cannot be, another method, the
settings); a connection that says nothing, which is closed after five
seconds; an upload that ends before all of it has come, of which nothing
is kept; an FTP client and the web side at the same time; the page of a
read-only server, which has no means to change anything, and its 403;
and with a password, the 401 that makes a browser ask, and the page with
the right name and password. A real browser was pointed at it once, by
hand: the page, a file stored and deleted with the page's own script,
a directory opened.

After the uploads and again on the full card, three readers look at the
card image: `tools/fatcheck.py`, which walks the whole file system (the
FAT's copies alike, every chain as long as its file, no cluster in two
files or in none, long name entries with the checksum of their short
name, the card's count of free clusters right) and compares every stored
file with what was sent; the MEGA65's own reading, through the server;
and macOS's `fsck_msdos`.

On a MEGA65 (2026-12-02), reading: an R6 with the 512 KB core, the disk mounted
from its SD card, a cable to a home router, and a Mac on that network's
Wi-Fi as the client (Python's `ftplib` and `curl`). The address came by
DHCP at the first or second try, ten pings of ten came back, and 31
checks passed: the listing of a card with 93 entries in its root, a disk
image fetched and compared with the file that had been put on the card,
5 MB fetched twice with the same result, long names, a directory, the
refusals, a second client, a transfer broken off, six clients in a row,
a key to stop it and a second start. Not done there: lost frames on
purpose, the silent client, a start without a DHCP server.

The speed there: 112 to 121 KB a second with the first way of sending
(2 KB, then a wait for the answer, and the card read through Hyppo), and
510 to 600 with the one described above: 420 to 490 while a segment was
still made before the card was asked for the next sector, the rest from
asking first. A file of 110 MB came over in 3 minutes 5 seconds, every
byte as in the original. The 5 MB file had the same checksum every
time.

Writing on a MEGA65 (2026-12-02): the same R6, started from its internal
SD card (13 GB, the files it was delivered with), `FTPW` from a disk
image on that card. 29 checks passed: files of 0 to 3,000,000 bytes and
a disk image stored and fetched again, long names, small letters, a file
into a directory, files stored again larger and smaller, deleted files,
an upload broken off, and the refusals (a directory, the mounted disk
image). Uploads ran at 565 to 595 KB a second (255 to 277 when it still
wrote sector by sector), and downloads of the same files at 575 to 682. Then a second reader, MEGA65
Studio's `m65rs sd`, which has its own FAT code, fetched every stored
file from the card: all as sent, the deleted ones gone, the disk image
in one run of 200 clusters. The card's count of free clusters was what a
walk of its whole FAT gave, before and after. The stored disk image
mounted and listed its directory. Not done there: a full or fragmented
card, a directory that needs another cluster checked as such, lost
frames, and a check of the card in another computer.

The web side and the settings on a MEGA65 (2026-12-03): the same R6 and
internal card. A browser on the Mac showed the page of the card's first
directory (106 entries, in half a second), stored a file of 1.5 MB with
the page's script and fetched it back the same (about 500 KB a second up,
600 down), stored and deleted with the page's own functions; `curl`
stored and fetched a disk image and was refused the mounted one. With an
`FTPD.CFG` put on the card, 12 checks: nothing by FTP or for a browser
without the name and password, everything with them, and the settings
deleted again by the client that had logged in. The 29 checks of FTP's
writing passed again on this build, and the second reader found the card
as before, to the cluster. Not done there: a client from another network.
Later that day, from the card the machine is used with: a file of 6 MB
stored by the page showed 81 steps of its percentage in 10.8 seconds;
ten pages in a row, and four times a file stored and at once the page
and the file fetched, all answered; a request during an upload got the
page that says wait, and the upload went on to its end.

Seen once each and not explained: on the very first try the client's
connection failed with "no route to host" right after the pings, and in
a later run one ping of ten got no answer (sixty more all did).

## MEMTEST

`RUN"MEMTEST"` tests the 128 KB themselves: the first thing to run on a
new core, before anything is trusted to that memory.

```
MEMTEST 1.0 - THE 128K OF EXTENDED MEMORY, $60000-$7FFFF
PASS 1
  PATTERNS $00 $FF $55 $AA    OK
  OWN ADDRESS                 OK
  RANDOM DATA                 OK
  MARCH                       OK
  DMA FILL                    OK
  DMA COPY                    OK
  THROUGH THE MAP             OK
  THE LOWER 384K UNCHANGED    OK
  THE VIC-IV SHOWS FROM IT    OK
PASSES 7, ERRORS 0 - ANY KEY STOPS
```

It goes on, pass after pass, until a key is pressed, with other random
numbers in every pass, so it can be left running while the FPGA gets
warm. A pass takes about four seconds on an R6 (five in Xemu). The first
is printed in full, a later one only if it found something.

It writes all of the memory. If MEMM is resident it asks first; when it
stops the memory is empty, and `BOOT` loads the modules again. On a core
with 384 KB it says `NO EXTENDED MEMORY: THIS CORE HAS 384K.` and ends.

| | what it does | what it finds |
|---|---|---|
| `PATTERNS` | every byte written with `$00`, `$FF`, `$55`, `$AA` and read | a bit that does not hold a 0 or a 1 |
| `OWN ADDRESS` | every byte holds a number made of its own address, then the opposite | two addresses that are one byte, or an address that is none: the decoding of the 32 new block RAMs |
| `RANDOM DATA` | 128 KB of random numbers, written and then read, twice | the same at any distance, and whatever depends on the data |
| `MARCH` | a March C-: up through the memory and down, every byte read and at once written with the opposite | a write that changes another byte; a read right after a write |
| `DMA FILL` | the DMA fills it, the CPU reads it | the DMA's way to this memory |
| `DMA COPY` | the DMA copies the ROM (`$20000-$3FFFF`) into it, then its lower half to its upper half; the CPU compares | the same both ways, with data that is not a pattern |
| `THROUGH THE MAP` | written by its address and read through a `MAP` window at `$6000`, then the other way round | the way MEMM's modules are called |
| `THE LOWER 384K UNCHANGED` | `$00200-$5FFFF` summed before the tests and after | a write to the extended memory that lands below it |
| `THE VIC-IV SHOWS FROM IT` | a sprite over a screen in four places of the memory, once all filled squares, once all spaces: it must collide with the first only | the VIC-IV's own way to the memory (its `chipram_size`) |

The VIC-IV's check is in the first pass only, because it shows: the
screen is squares and spaces for a second. It first tries itself on a
screen in the lower memory, and says `NOT TESTED: THE CHECK DOES NOT WORK
HERE` if that fails.

An error names its place, and the first four of each check are shown:

```
  RANDOM DATA                 2 ERRORS
    $6A123 WROTE $58 READ $59
    $6A123 WROTE $F1 READ $F0
  4K BLOCKS WITH ERRORS, FROM $60000: ..........X.....................
```

The last line has a character for each 4 KB, which is one block RAM of
the FPGA. As a rule, errors that stay in the same blocks point at the
build, and errors anywhere, in other places every pass, at timing.

It runs at 40 MHz and with interrupts off while it tests. It does not
test the lower 384 KB, and not whether the memory keeps its contents
over a reset (MEMM's `ALREADY RESIDENT.` after one shows that).

`build.sh` builds a second one, `out/memtest-fault.prg` (`-DFAULT=1`),
that damages what it tests: a bit at `$6A123`, a byte at `$7FFFF`, and a
write to `$41234`. `test.py` runs both: the one must find nothing, the
other exactly that.

## The core

The M65-MCP's core has the RAM since release v1.2: its chip RAM is
built at 512 KB instead of 384 KB. The MEGA65's CPU decodes
`$00000-$7FFFF` as chip RAM as it is, so the change is three numbers: the
size `mempacker` is given in the Makefile, and `chipram_size` in
`gs4510.vhdl` and `viciv.vhdl`. The 384 KB take 96 of the FPGA's block
RAMs, the 512 KB take 128.

- **The R6** (and by its FPGA the R3, R4 and R5) has the room: the build
  uses 186.5 of 365 block-RAM tiles and meets timing, the CPU's clock
  with 0.18 ns to spare in release v1.2's build (1.1 ns in the one
  before it). Build it with
  `NO_FLASHMENU=0 zsh m65build/run-build.sh`.
- **The R2 and the Nexys4 DDR** have not: their FPGA has 135 tiles, and
  the core with 384 KB uses 130.5 of them. The Makefile builds the 512 KB
  for every board, so those two do not build from this source.
- **Xemu** has 384 KB as well; the `mcp` branch of TiwazM/xemu_ai_agent
  has an option for the rest, `-ram512`: for the CPU and the DMA, and its
  VIC-IV shows a text screen from there (MEMTEST's check). A character
  set above `$60000` it does not take from there. For `FTPD`'s test its
  Ethernet also works on macOS, over a TCP connection (`-ethertap
  tcp:HOST:PORT`); that addition is in the local checkout only, not yet
  on GitHub.

Nothing in the system uses the new part: the ROM and BASIC 65 know
384 KB, and on a core without it a write there is dropped. From BASIC 65:

```
POKE $60000,170:POKE $7FFFF,85:PRINT PEEK($60000);PEEK($7FFFF)
```

prints 170 and 85 where the RAM is.

## Limits

- **A freeze does not save this memory.** Hyppo's list of what a freeze
  holds is unchanged, 384 KB of chip RAM, and the SD card's freeze slots
  (512 KB each) have no room for 128 KB more. A program resumed from a
  freeze slot after the machine was off finds no manager, so a program
  should call `memm_find` whenever it starts, not once and remember.
- **Only this core has it.** That is why `memm_find` exists: a program
  that wants to run everywhere carries a fallback.
- **On a MEGA65 it has run on one R6, on two evenings** (2026-11-30 and
  2026-12-01), the core loaded over JTAG and, the first of the two
  builds, from a flash slot, the disk mounted with `MOUNT "MEMM.D81"`.
  Not tried: a mount by the freezer, PAL, and a run of hours.

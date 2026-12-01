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
128K EXTENDED MEMORY: 2 MODULES, 126K FREE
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
has the core file and the disk.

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
| `examples/hello.asm` | a program that calls `HELLO` |
| `examples/mcpdemo.asm` | a program that calculates with the MCP and prints through `MCPLIB` |
| `memtest.asm` | `MEMTEST`, a test of the extended memory itself (see "MEMTEST" below) |
| `tools/mkd81.py` | makes the disk image |
| `build.sh`, `test.py` | build everything into `out/`; try it in Xemu |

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

A module is assembled to run at `$4000` and is at most 16 KB, because that
is where it shows while it is called: the caller maps it to `$4000-$7FFF`
for the call. It starts with sixteen bytes (`+memm_module` in `memm.inc`
writes them) and then its jump table, three bytes an entry:

```
* = MEMM_WINDOW
        +memm_module "HELLO   ", 1, 3, hello_end    ; name, version, entries, its end
        jmp e_version           ; entry 0
        jmp e_add               ; entry 1
        jmp e_text              ; entry 2
```

On the disk it is an ordinary PRG file (its load address, `$4000`, is not
used).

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

This branch's core has the RAM: the M65-MCP's core with its chip RAM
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
  the core with 384 KB uses 130.5 of them. This branch's Makefile builds
  the 512 KB for every board, so those two do not build from it.
- **Xemu** has 384 KB as well; the `mcp` branch of TiwazM/xemu_ai_agent
  has an option for the rest, `-ram512`: for the CPU and the DMA, and its
  VIC-IV shows a text screen from there (MEMTEST's check). A character
  set above `$60000` it does not take from there.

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

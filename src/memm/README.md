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

**Where it stands (2026-11-30):** all of it works in Xemu, and its test
passes there. It has not run on a MEGA65 yet.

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
  it, and type `BOOT`.

`python3 -I src/memm/test.py` does the first by itself and compares the
screens, with the extended memory and without.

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

## The core

This branch's core has the RAM: the M65-MCP's core with its chip RAM
built at 512 KB instead of 384 KB. The MEGA65's CPU decodes
`$00000-$7FFFF` as chip RAM as it is, so the change is three numbers: the
size `mempacker` is given in the Makefile, and `chipram_size` in
`gs4510.vhdl` and `viciv.vhdl`. The 384 KB take 96 of the FPGA's block
RAMs, the 512 KB take 128.

- **The R6** (and by its FPGA the R3, R4 and R5) has the room: the build
  uses 186.5 of 365 block-RAM tiles and meets timing, the CPU's clock
  with 1.1 ns to spare. Build it with
  `NO_FLASHMENU=0 zsh m65build/run-build.sh`.
- **The R2 and the Nexys4 DDR** have not: their FPGA has 135 tiles, and
  the core with 384 KB uses 130.5 of them. This branch's Makefile builds
  the 512 KB for every board, so those two do not build from it.
- **Xemu** has 384 KB as well; the `mcp` branch of TiwazM/xemu_ai_agent
  has an option for the rest, `-ram512` (the CPU's side of it: its VIC-IV
  does not show from there).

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
- **Tested in Xemu only so far**, not on a MEGA65.

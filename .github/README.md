# M65-MCP - the MEGA65 Mathematics Coprocessor

A variant of the [MEGA65 core](https://github.com/MEGA65/mega65-core)
(branch `development`) with an FP32 and vector coprocessor in the spirit of
an early-1990s expansion. It has three instruction groups:

- a scalar FPU: FP32 arithmetic, square root, conversions
- a vector and matrix unit
- a geometry accelerator: transformation, projection, clipping, lighting
  (MCP-3: vertex programs)

Ordinary MEGA65 software reaches it through memory-mapped commands at
`$FFDF000-$FFDFFFF`:

- [`src/mcp/REFERENCE.md`](../src/mcp/REFERENCE.md), the hardware
  reference: registers, commands, memory layout and timing
- [`src/mcp/sdk/`](../src/mcp/sdk/), SDK examples to LOAD and RUN: scalar
  calculations, vectors, matrices, programs in the MCP's memory, what
  happens when a program does not wait, and the MCP from BASIC 65
- without a MEGA65: Xemu with the MCP in it, the `mcp` branch of
  [TiwazM/xemu_ai_agent](https://github.com/TiwazM/xemu_ai_agent), with
  builds for Linux, Windows and macOS on its
  [releases page](https://github.com/TiwazM/xemu_ai_agent/releases)
  ([`src/mcp/README.md`](../src/mcp/README.md), "Without a MEGA65")

Since release v1.2 the core also has **512 KB of chip RAM** in place of
384 KB, and **MEMM**, a manager for the new part
([below](#512-kb-of-chip-ram-and-memm)).

## Getting it

A core file for the MEGA65 R6 is on the
[releases page](https://github.com/TiwazM/m65-mcp/releases). Copy it to the
SD card and put it into a slot with the MEGA65's flash menu (NO SCROLL held
at power-on), as any other core. It is the MEGA65 as before with the MCP
added, since v1.2 with 512 KB of chip RAM, and with HDMI at 720p as an
option (below). The R6 is the only board the MCP is built for.

The newest release,
[v1.2](https://github.com/TiwazM/m65-mcp/releases/tag/v1.2), has the core
file (`.cor`), the same bitstream as a `.bit` for a load over JTAG, and
`memm.d81`, the disk with MEMM and the memory test.

The design and its decisions are in [`src/mcp/MCP.md`](../src/mcp/MCP.md).

- **MCP-1** ([`src/mcp/MCP1.md`](../src/mcp/MCP1.md)), the scalar FPU: built
  and checked in simulation against Berkeley SoftFloat and TestFloat (about
  190 million vectors through the core, all identical); it passes its board
  test on a MEGA65 R6.
- **MCP-2** ([`src/mcp/MCP2.md`](../src/mcp/MCP2.md)): built and passes on the
  board:
  - programs stored in the MCP
  - a fused multiply-add unit with three-register forms
  - a pipeline with a scoreboard
  - vectors and matrices (V0-V3 over the F registers, a 4 x 4 matrix bank)

  Together they take the Mandelbrot benchmark from 61.9 ms to 10.3 ms
  (40 x 25 points; 80 x 50: 243.7 ms to 40.7 ms).
- **MCP-3** ([`src/mcp/MCP3.md`](../src/mcp/MCP3.md)), geometry: a vertex
  array and a result buffer, conversions on the way in and out, clip
  codes, a skip for vertices behind the camera, a faster divider. The
  standard vertex program (in [`mcp.inc`](../src/mcp/include/mcp.inc))
  transforms, clips, projects and lights a vertex in 90 clocks (2.2 µs;
  73 unlit). Built and passes on the board.

See [`src/mcp/README.md`](../src/mcp/README.md).

## 512 KB of chip RAM, and MEMM

The MEGA65 has 384 KB of chip RAM, `$00000-$5FFFF`. Since release v1.2
this core has 512 KB: **128 KB more, at `$60000-$7FFFF`**. The ROM,
BASIC 65 and Hyppo know nothing of the new part, so all of it is free for
programs, and the CPU, the DMA and the VIC-IV reach it as they reach the
rest. From BASIC 65:

```
POKE $60000,170:POKE $7FFFF,85:PRINT PEEK($60000);PEEK($7FFFF)
```

prints 170 and 85 where the RAM is; on a core with 384 KB the writes are
dropped.

**MEMM, the MEGA65 Extended Memory Manager**
([`src/memm`](../src/memm/README.md)), puts that memory to use the way DOS
used its high memory. At start-up `MEMM.SYS` loads the **modules** that
`CONFIG.SYS` names, a line `DEVICEHIGH=MCPLIB.MEM` each, into it, and any
program can then find a module by name and call it:

```
MEMM 1.0 - MEGA65 EXTENDED MEMORY MANAGER
HELLO.MEM LOADED HIGH AT $60100, 84 BYTES
MCPLIB.MEM LOADED HIGH AT $60200, 1014 BYTES
128K EXTENDED MEMORY: 2 MODULES, 126K FREE
```

- **A module** is helper code that stays in the memory: up to 16 KB, a
  short header and a jump table at its start, mapped to `$4000-$7FFF`
  for a call. The first two are `HELLO.MEM`, an example, and
  `MCPLIB.MEM`, the MCP SDK's library, so a program that calculates with
  the MCP need not carry it.
- **A program** includes `memm.inc`: `memm_find` looks a module up by its
  name, `memm_call` calls one of its entries. On a core without the
  memory `memm_find` says that there is no manager, and the program can
  do without.
- **A reset keeps the modules**: the loader finds its own header at
  `$60000` and loads nothing again. When it is done it runs
  `AUTOEXEC.BAT`, a BASIC program, if the disk has one.
- **`FTPD.MEM`**, newer than release v1.2 and so not on its disk, is an
  FTP server for the SD card's files: `RUN"FTP"`, and a client on the
  network can list and fetch them until a key is pressed; `RUN"FTPW"`,
  and it can also store and delete files. A browser gets the same at
  `http://` and the address: a page for every directory, files to click
  and, with `FTPW`, to drop on it. A file `FTPD.CFG` on the card can set
  a name and a password. Reading runs in Xemu and on an
  R6 on a home network, where it sends 510 to 670 KB a second; writing
  has run there on the internal card, at about 580 ([`src/memm`](../src/memm/README.md), "FTPD").
- **`FTPC`** is the other end: an FTP client with two panels, the SD
  card's files on the left and an FTP server's on the right. F5 copies
  what is under the bar or marked to the other side, directories with
  all that is in them. It is not a module but an ordinary program, with
  FTPD's network and card code in it, so it needs neither MEMM nor this
  core: it runs on the MEGA65's own core as well
  ([`src/ftpc`](../src/ftpc/README.md)).
- **`MEMTEST`**, on the same disk, tests the 128 KB themselves: nine
  checks (patterns, addresses, random data, a march, the DMA, a `MAP`
  window, the lower 384 KB unchanged, the VIC-IV showing a screen from
  it), pass after pass until a key is pressed.

To try it: copy `memm.d81` from the
[release](https://github.com/TiwazM/m65-mcp/releases/tag/v1.2) to the SD
card, then `MOUNT "MEMM.D81"` and `BOOT`; after that `RUN"HELLO"`,
`RUN"MCPDEMO"` and `RUN"MEMTEST"`. Without a MEGA65: Xemu's `mcp` branch
(above) with its option `-ram512`.

What to know about it:

- **A freeze does not save the new memory.** Hyppo's list of what a freeze
  holds is as it was, 384 KB, and a freeze slot has no room for more.
- **Only this core has it**, and it is built for the R6 only. The R2 and
  the Nexys4 DDR have no room for the block RAMs; the R3 and R4 have the
  R6's FPGA, but there is no build for them here.
- **Where it stands (2026-12-01):** it works in Xemu, and on one MEGA65
  R6, on two evenings. The core of release v1.2, loaded over JTAG, passed
  `MEMTEST`, MEMM with its examples and the SDK's six examples; the build
  before it
  ([v1-512k](https://github.com/TiwazM/m65-mcp/releases/tag/v1-512k), the
  same but for the 720p work below) did so from a flash slot as well,
  `MEMTEST` for 73 passes without an error.

Two of the demos in [`src/mcp/demo`](../src/mcp/README.md) keep their data
there: `xmas` its two frame buffers, `snowflake` its two grids. How a
module is written, the memory's layout and the limits are in
[`src/memm/README.md`](../src/memm/README.md).

## What differs from the MEGA65 core

The base is `development` at `3c0c27feb` (2026-10-31), still that branch's
newest commit. On top of it:

- **The MCP:** `src/vhdl/mcp*.vhdl`, two hooks in `src/vhdl/iomapper.vhdl`
  (the instance and its chip select, in the fastio slot of the unused vFPGA
  at `$FFDF000`) and three files in `vivado/mega65r6_gen.tcl`. MEGA65 R6
  only. No changes to the 45GS02 or the VIC-IV.
- **512 KB of chip RAM** in place of 384 KB, since v1.2: the MEGA65's CPU
  decodes `$00000-$7FFFF` as chip RAM as it is, so it is three numbers,
  the size `mempacker` is given in the `Makefile` and `chipram_size` in
  `src/vhdl/gs4510.vhdl` and `src/vhdl/viciv.vhdl`. It takes 128 block
  RAMs instead of 96, which the R2 and the Nexys4 DDR have no room for:
  those two do not build from this source
  ([`src/memm`](../src/memm/README.md), "The core").
- **HDMI at 720p** on the R3, R4 and R6: `$D61A` bit 5, or "digital video
  size" on the Video tab of Configure, sends the picture upscaled to 720p
  (4:3 within 16:9) in place of 576p or 480p, for the displays that do not
  show those as 4:3; "720p made for: a 21:9 display" is for ultrawide
  monitors. The 720p is the standard's raster to the clock, 750 lines of
  1980 clocks (PAL) or 1650 (NTSC), which a strict display wants: the
  pixel clock follows the VIC-IV's frame, so the frame rate stays the
  MEGA65's (50.08 or 59.83 Hz), and a change between PAL and NTSC is one
  short drop-out. (Release v1 has the first version: NTSC as
  frames of a varying number of lines, announced as of variable refresh
  rate, which some displays leave black; `$D61A` bit 6, which turned
  that off, is gone here.)
  With it come three fixes to the core: the CIAs' timers power up as
  `$FFFF` (BASIC 65 up to V920413 otherwise stays on a blue screen with
  this `development`), a framing bit of the HDMI packets, and the R4's
  build script. The seven commits are the ones proposed upstream in
  [MEGA65/mega65-core#982](https://github.com/MEGA65/mega65-core/pull/982);
  their messages have the details, and `src/tests/upscaler/` and
  `src/tests/hdmi/` the simulations.
- **`make NO_FLASHMENU=1`** (`Makefile`, `src/hyppo/main.asm`): Hyppo never
  starts the flash menu on its own, so a bitstream loaded over JTAG stays
  loaded instead of the flash menu reconfiguring the FPGA. The default
  (0) is upstream's behaviour, and what a core for a flash slot has to be
  built with: built with 1, a disk image mounted with the freezer reads as
  rubbish ([`src/mcp/ISSUES.md`](../src/mcp/ISSUES.md)).
- **The audio tone generator** (`src/vhdl/audio_out_test_tone.vhdl`): its
  sample-ready toggle synchronised into `pcm_clk` before the edge detect
  (upstream issue #949; Paul Gardner-Stephen's commit, not yet in
  `development`).
- **`m65build/`:** the Vivado build in Docker.

## Layout

| | |
|---|---|
| [`src/mcp/`](../src/mcp/README.md) | The design, the MCP-1 and MCP-2 specs, the reference model, the benches, the board tests and benchmarks |
| `src/vhdl/mcp.vhdl` | The unit: registers, command queue, programs, scoreboard, vectors and matrices |
| `src/vhdl/mcp_fpu.vhdl` | Its arithmetic core |
| `src/vhdl/mcp_ram.vhdl` | Its program memory |
| [`src/memm/`](../src/memm/README.md) | MEMM: the loader, the modules (the FTP server among them), the example programs, MEMTEST, and their tests in Xemu |
| [`src/ftpc/`](../src/ftpc/README.md) | FTPC: an FTP client with two panels for any MEGA65 core, and its test in Xemu |
| `m65build/` | The Vivado build in Docker, and the utilization report |

## Building and testing

Simulation (macOS or Linux: a C compiler, [nvc](https://github.com/nickg/nvc)):

```
src/mcp/sim/fetch.sh                    # once: SoftFloat and TestFloat
src/mcp/sim/run_fpu.sh                  # the model, then the core: TestFloat level 1 + random
src/mcp/sim/run.sh 7 20000              # the whole unit: a random script of 20,000 commands
```

Bitstream (Vivado 2022.2 in Docker, the
[vivado-on-mac](https://github.com/tae2yi/vivado-on-mac) setup; the
submodules checked out):

```
git submodule update --init --recursive
zsh m65build/run-build.sh               # bin/mega65r6.bit, to load over JTAG
NO_FLASHMENU=0 zsh m65build/run-build.sh   # the same for a flash slot
zsh m65build/report-util.sh             # its utilization by hierarchy
```

`m65build` builds with NO_FLASHMENU=1 unless told otherwise, for the board
tests below, which load the bitstream over JTAG.

Board test and benchmarks (ACME, `m65rs` over the MEGA65's USB
JTAG/serial):

```
src/mcp/demo/build.sh                   # mcptest.prg, the records, the expected reads
src/mcp/demo/hwtest.sh bin/mega65r6.bit
python3 -I src/mcp/demo/mandel/bench.py
```

`hwtest.sh` loads the bitstream (volatile; the flash is not touched), runs
a random script on the board and compares every read with the model's.

MEMM and the memory test (ACME, `m65rs`; the test wants the Xemu of the
`mcp` branch):

```
zsh src/memm/build.sh                   # src/memm/out/memm.d81, and the files in it
python3 -I src/memm/test.py             # the disk in Xemu, with the 512 KB and without
python3 -I src/memm/ftptest.py          # the FTP server in Xemu, with a Linux container as its network (needs Docker)
```

FTPC (ACME; its test wants what the FTP server's test wants, and the
[memm repository](https://github.com/TiwazM/memm) beside this one):

```
sh src/ftpc/build.sh                    # src/ftpc/out/ftpc.d81: mount it and RUN"FTPC"
python3 -I src/ftpc/ftpctest.py         # FTPC in Xemu against an FTP server in a container
```

## History

The MCP was first built on top of m65tr3d (a tile-based renderer and a
fixed-point vertex unit for the MEGA65, itself on the MEGA65 core's
`development`). MCP-1 and MCP-2 were built there step by step, beside the
vertex unit; the renderer and then the vertex unit were removed. On
2026-11-12 the history was rebuilt on `development` with only what this
core changes, so a diff against upstream shows exactly that; the steps
before are not in this repository. The repository was called mega-fpu
until 2026-11-12.

## Credits

- The [MEGA65 project](https://mega65.org) and the authors of
  [mega65-core](https://github.com/MEGA65/mega65-core), on which all of this sits.

## Licence

As the MEGA65 core: unless otherwise marked, the VHDL is under the GNU Lesser
General Public License v3 ([`LICENSE.txt`](../LICENSE.txt)). The upstream
core's own README is [`README.md`](../README.md).

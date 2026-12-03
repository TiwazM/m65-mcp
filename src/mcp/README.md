# M65-MCP

The MEGA65 Mathematics Coprocessor.

- **To use it:** [`REFERENCE.md`](REFERENCE.md), the hardware reference
  (registers, commands, memory layout, timing), and [`sdk/`](sdk/), eight
  examples to LOAD and RUN (scalar calculations, vectors, matrices,
  programs in the MCP's memory, what happens when a program does not
  wait, the MCP from BASIC 65, the state memory, the cell unit).
- **Which core:** [the releases](https://github.com/TiwazM/m65-mcp/releases),
  for the MEGA65 R6. v1.5 has MCP-4 (MVER reads `$04`) with its cell
  unit; v1.2 and earlier have MCP-3 (`$03`), and what is marked MCP-4 in
  the reference is not in them.
- **Without a MEGA65:** Xemu with the MCP in it, the `mcp` branch of
  [TiwazM/xemu_ai_agent](https://github.com/TiwazM/xemu_ai_agent), built
  for Linux, Windows and macOS on its
  [releases page](https://github.com/TiwazM/xemu_ai_agent/releases). The
  same model does the arithmetic, and the unit keeps the hardware's
  clocks: it is busy as long, reads too early get the old value, a full
  queue drops commands. Every runner below takes `--xemu`
  ([`demo/xemu.py`](demo/xemu.py)).
- **How it came to be:** the design in [`MCP.md`](MCP.md), and each stage as
  it was specified, built and checked in [`MCP1.md`](MCP1.md) (the scalar
  FPU), [`MCP2.md`](MCP2.md) (programs, multiply-add, vectors and matrices)
  [`MCP3.md`](MCP3.md) (geometry, vertex programs) and
  [`MCP4.md`](MCP4.md) (physics in two dimensions: particles, contacts,
  springs, soft and rigid bodies, cells, smoke).
- **MCP-4,** what release v1.5 adds: a state memory of 128 KB that
  programs read and write through pointers, with loops and jumps in
  programs (the reference's section 15), and the cell unit, a grid of
  cells that the unit steps by a table of rules a program loads
  (section 16). Each was specified and measured on the host with the
  model ([`mcp4/`](mcp4/)), then built and checked in simulation and on
  a MEGA65 R6. Four demos run on it: `demo/particles/`, `demo/smoke/`,
  `demo/cells/` and `demo/humbug/`.
- **What is known to be wrong:** [`ISSUES.md`](ISSUES.md).

MCP-1 is built and checked in simulation and on a MEGA65 R6 (board test:
three random scripts, 35,625 reads, all identical to the model's). MCP-2
([`MCP2.md`](MCP2.md)) is built and checked the same way, in four
stages: programs, the fused multiply-add unit and the three-register
forms, the pipeline and the scoreboard, and vectors and matrices. Their
board reads were all identical: 48,515, 47,389, 29,924 and 28,171. The
Mandelbrot on the board (40 x 25 / 80 x 50 points): MCP-2 10.3 / 40.7 ms,
MCP-1 61.8 / 243.7 ms, C with llvm-mos's soft-float 1.93 / 7.91 s, BASIC
65 7.70 / 30.4 s.

MCP-3 ([`MCP3.md`](MCP3.md)) in four stages: making room (the MCP from
19,316 LUTs to 11,035), the vertex path, geometry, light. Its board reads
were all identical (45,355 and 42,863), and the standard vertex program
on a 528-vertex torus leaves the result buffer byte for byte as the model
does: 73 clocks a vertex unlit, 90 lit. The MCP was then 12,740 LUTs.

MCP-4 ([`MCP4.md`](MCP4.md)) in two steps of hardware: the state memory
with its pointers and loops, and the cell unit. Their board reads were
all identical (89,474 and 95,501, three random scripts each), and so was
the state of a particle scene after 40 frames and of a scene of cells
and particles after twelve. The four demos' state and pictures are the
host's byte for byte at every stop, in Xemu and on the R6. The MCP is
now 16,407 LUTs and 55 block RAMs, of which the cell unit is 1,103 and
18.

## Files

| | |
|---|---|
| `../vhdl/mcp.vhdl` | the unit: the registers, the command queue, the three issue paths, programs and the wide forms (MCP-2 stages 1 and 2), the scoreboard (stage 3a), vectors and matrices: the M bank, the temporaries, the micro-operation ROM and sequencer (stage 3b), the core |
| `../vhdl/mcp_fpu.vhdl` | the arithmetic core: IEEE binary32, three units (MCP-2 stage 3a): the multiply-add pipeline, the short unit, the iterative unit |
| `model/mcp_model.c`, `.h` | the reference: Berkeley SoftFloat 3e plus what SoftFloat lacks (min/max, fixed point, int16, classes, constants), and the unit's state command by command. Its stage 6 is MCP-4's first stage, its stage 7 that with the cell unit, what `mcp.vhdl` is |
| `model/mcpcheck.c` | checks the model against TestFloat and the host's floating point |
| `model/mcpvec.c` | test vectors for the core, with the model's results |
| `model/mcpgen.c` | random bus scripts for the whole unit, with the model's state at each checkpoint |
| `sim/fetch.sh` | fetches and builds SoftFloat and TestFloat (pinned) into `ext/`, which git ignores |
| `sim/run_fpu.sh`, `sim/tb_mcp_fpu.vhdl` | the core's bench |
| `sim/run.sh`, `sim/tb_mcp.vhdl` | the unit's bench, through the fastio bus |
| `include/mcp.inc` | for ACME: addresses, opcodes, macros, the standard vertex programs |
| `demo/build.sh`, `demo/hwtest.sh`, `demo/mcptest.asm` | the board test: an `mcpgen` script run on a MEGA65 |
| `demo/geo/` | the standard vertex program on a torus, against the model, on the board or in nvc |
| `sdk/` | the SDK examples, their macros and print routines, and `run.py` to check them on the board or in Xemu |
| `demo/xemu.py` | starts and stops a headless Xemu with the MCP for the runners (`--xemu`) |
| `mcp4/` | MCP-4: the model with the hardware's clocks (`clk4.c`), the commands for Python (`stage0.py`), and three workloads on them: `particles.py`, `cells.py`, `smoke.py`; `cellunit.py` is the cell unit as specified, bit for bit, with the tools to write a table, `cellworld.py` two workloads on it (materials; particles falling into the cells), and `cellbugs.py` and `cellbugs_vhdl.py` plant bugs in the model's cell unit and in its VHDL to see that the random scripts tell; `edges.py` checks the new commands' edges; `simcheck.py` runs the workloads on the VHDL in nvc and compares state and clocks, `board.py` the particle scene on a MEGA65, `board_cells.py` the cells and particles there |
| `../vhdl/mcp_sram.vhdl` | MCP-4's state memory, a lane of it: block RAM with a port that writes or reads, registered twice, and one that reads |
| `../vhdl/mcp_cell.vhdl` | MCP-4's cell unit: its table, its materials' records, its generator, and the walk through a region of the state memory in blocks of 2 x 2 cells (checked in simulation and on a MEGA65 R6) |
| `demo/mandel/`, `demo/vtime/` | the Mandelbrot benchmark; every command's timing (the reference's tables) |
| `demo/show/` | on the screen: the Mandelbrot at 320 x 200 in 256 colours, and a turning lit torus at 30 frames a second (a vertex program and a face program in the MCP, DMA throughout) |
| `demo/xmas/` | a Christmas demo for the 512 KB core: a lit, turning tree, 1,024 snowflakes in 3D and a palette animation at 50 or 60 frames a second, both frame buffers in the extended memory ([its README](demo/xmas/README.md)) |
| `demo/baubles/` | a ray tracer in the MCP's program memory: three mirrored baubles over a checkered floor, a pass a pixel, a second for a 320 x 200 frame; a loop of 32 traced on the screen, then played from the attic RAM ([its README](demo/baubles/README.md)) |
| `demo/snowflake/` | an ice crystal grown on a hexagonal grid of 128 x 128 FP32 (Reiter's model): the two grids are the extended memory, the MCP does every sum, 13 steps a second ([its README](demo/snowflake/README.md)) |
| `demo/globe/` | a snow globe: 1,280 snowflakes as particles, each moved by a pass of an MCP program a frame (drag, gravity, turbulence, the glass), shaken by the joystick; 50 or 60 frames a second ([its README](demo/globe/README.md)) |
| `demo/room/` | a Christmas living room to walk about in: a raycaster with textured walls, floor, ceiling and things, whose arithmetic the MCP does and whose programs store ready DMA jobs; 50 or 60 frames a second ([its README](demo/room/README.md)) |
| `demo/particles/` | MCP-4's first program: 255 particles (balls, a rope bridge, a cloth, soft and rigid bodies) and a hand that pushes, holds and tears; the MCP does the dynamics in its state memory, the 45GS02 finds the pairs that may touch; 50 or 60 frames a second ([its README](demo/particles/README.md)) |
| `demo/smoke/` | MCP-4's second: smoke as a fluid on 64 x 64 cells of four FP32, the state memory's 128 KB; every pass a looped MCP program, the picture the MCP's own; 25 or 30 steps a second ([its README](demo/smoke/README.md)) |
| `demo/cells/` | MCP-4's cell unit at work: sand, water, oil, wood, fire and smoke on 160 x 100 cells, stepped by one command from a table of rules the program loads; a brush to paint with; 50 or 60 frames a second. For the trial core with the cell unit, or Xemu ([its README](demo/cells/README.md)) |
| `demo/humbug/` | a Christmas show on MCP-4: a tree of cells whose needles burn and whose wood chars; ornaments that are particles and push each other apart, rigid sticks (candy canes, the star, a kicked candle) and a rope of lights made with links, all asking the cells (CIN), the candle's flame setting them alight (COUT); the burnt tree, a rigid body of 39 links, falling over; a room's picture behind, a green creature; the same on the host frame for frame; 50 or 60 frames a second. For the trial core with the cell unit, or Xemu ([its README](demo/humbug/README.md)) |

## Running the checks

A C compiler and [nvc](https://github.com/nickg/nvc). Once:

```
src/mcp/sim/fetch.sh
```

Then:

```
src/mcp/sim/run_fpu.sh                 # the model (mcpcheck), then the core: TestFloat level 1 + random
src/mcp/sim/run_fpu.sh 2 100000        # TestFloat level 2: about 200 million vectors, streamed
src/mcp/sim/run.sh 7 20000             # the whole unit: a random script of 20,000 commands
MCP_FASTBUS=1 src/mcp/sim/run.sh       # at the DMA's best bus rate
```

On the board (ACME, `m65rs` over the MEGA65's USB JTAG/serial):

```
src/mcp/demo/build.sh                  # out/mcptest.prg, the records, the expected reads
src/mcp/demo/hwtest.sh bin/mega65r6.bit
python3 -I src/mcp/demo/mandel/bench.py   # the Mandelbrot timing: MCP-1, MCP-2, C (llvm-mos), BASIC 65
python3 -I src/mcp/demo/mandel/bench.py --grid 80x50   # the same at 80 x 50 points
python3 -I src/mcp/demo/vtime/vtime.py    # every command timed: a program each, 1,000 passes
python3 -I src/mcp/sdk/run.py             # the SDK examples, each screen against what it must print
python3 -I src/mcp/demo/geo/geo.py        # the standard vertex program, lit (--unlit: without the light)
python3 -I src/mcp/demo/geo/geo.py --sim  # the same in nvc, no board
python3 -I src/mcp/demo/show/show.py mandel   # the Mandelbrot on the screen, checked pixel by pixel
python3 -I src/mcp/demo/show/show.py scene    # the turning torus: eight frames checked, then the frame rate
zsh m65build/report-util.sh             # after a build: the MCP's size
```

Without a board, in Xemu (its `mcp` branch built: `make` in its
`targets/mega65`; `XEMU=path/to/xmega65.native` if it is not in
`~/Documents/GitHub/xemu-mcp`):

```
python3 -I src/mcp/sdk/run.py --xemu
src/mcp/demo/hwtest.sh xemu
python3 -I src/mcp/demo/geo/geo.py --xemu
python3 -I src/mcp/demo/vtime/vtime.py --xemu
python3 -I src/mcp/demo/show/show.py mandel --xemu
python3 -I src/mcp/demo/show/show.py scene --xemu
python3 -I src/mcp/demo/xemu.py start              # one Xemu kept for a row of runs (stop: the same with stop)
```

Xemu starts in PAL; `XEMU_ARGS="-videostd 1"` before a command makes it
NTSC (the torus demo's picture, and so its time, depends on the mode: in
NTSC it takes 19.51 ms a frame there and 19.5 on the board).

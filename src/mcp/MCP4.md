# MCP-4: physics in two dimensions

> **A specification, with stage 0 done and stage 1 built and checked in
> simulation.** Decisions 1-8 and the memory's size were taken on
> 2026-12-02 (below). Stage 0 ran three workloads on the reference model
> with the hardware's clocks ("Stage 0"). Stage 1 is the VHDL for the
> memory, the pointers and the loops ("Stage 1"): bit-exact against the
> model in nvc and on a MEGA65 R6, in a core that meets timing.
> [`REFERENCE.md`](REFERENCE.md) has it as section 15, and Xemu's unit
> does it clock for clock.

Specification, 2026-12-02, on Tiwaz's question whether MCP-4 could be a 2D
physics accelerator, for rigid and soft bodies, with this list:

| Engine | Function |
|---|---|
| Particle physics | position, velocity, gravity, acceleration |
| Collision detection | bounding boxes, circles, terrain |
| Collision response | bounce, friction, restitution |
| Constraints | springs, ropes, joints |
| Cellular simulation | sand, water, fire, smoke |

## The answer in short

- **Rows 1 to 4 are one thing.** Particles, contacts, springs, ropes,
  joints, soft and rigid bodies all come out of one method (decision 3)
  and one piece of new hardware (decision 4): programs that read and write
  their state in place, through pointers. The arithmetic is there already.
- **Row 5 is two things.** Sand and water that move cell by cell are rules
  on small integers: a small unit of their own that looks rules up in a
  table (decision 6). Smoke and fluids as numbers on a grid are programs
  again, on the same pointers (decision 7).
- **Stage 0 says it works:** 260 particles with 203 links, three bodies and
  contacts take 6.0 ms a frame; smoke on 64 x 64 cells 28 ms a step and on
  32 x 32 cells 6.6 ms; cells need about 0.2 ms a step for 160 x 100.
- **Stage 1 is built:** the VHDL for the memory, the pointers and the
  loops does what the model does, to the byte and to the clock, in
  simulation and on a MEGA65 R6.

## Why

What a physics step needs, against what MCP-3 has:

- **The arithmetic: there.** GLOBE moves 1,280 particles a frame with it.
- **State that stays: missing.** To use a result again, the DMA copies it
  out of the window and into the vertex array, 2 clocks a byte each way:
  128 clocks for a particle of 32 bytes, every pass. The sums for the
  same particle are 27 (measured below).
- **Two records at once: missing.** A contact or a spring is between two
  particles anywhere in the list, and a program can't set VINIDX.
- **Seeing the last correction: missing.** With copies in between, a
  whole batch sees the old values.
- **Looking something up: missing.** No command reads at a place the
  program works out.

## Decisions (Tiwaz, 2026-12-02)

| | Decision |
|---|---|
| 1 | **Physics is MCP-4.** Extended precision, the 5-byte floats and the BASIC 65 wedge move to a later version. They are not dropped |
| 2 | **Programs, not an engine.** The new hardware is pointers and memory access in place, useful beyond physics. Everything stays programmable wherever practical: no simulation algorithm is hardwired without need |
| 3 | **Position-based dynamics.** Soft bodies, cloth, ropes, springs and things that deform count at least as much as rigid bodies |
| 4 | **The state lives in the unit and is read and written in place: one memory of 128 KB,** shared by particles, fields and cells. The 64 x 64 smoke is what it is for |
| 5 | **The CPU finds the pairs that may touch.** Whether hardware should help is for measurements to say |
| 6 | **Cells are a design goal,** not an experiment: a programmable table of rules on blocks of 2 x 2 cells, with materials acting on each other as in Noita |
| 7 | **Fields are a goal too:** smoke, fire and fluids as numbers on a grid. A 64 x 64 grid with a blended picture is enough to be interesting |
| 8 | **No reciprocal square root** until measurements call for it. Stage 0's figure: it would take a link from 90 clocks to 73 |

And for the design:

- **MCP-3 stays as it is,** VTXIDX's wrap from 1023 to 0 included
  ("Compatibility").
- **What a pointer can reach and what an access does is defined**
  ("Pointers").
- **The new read path is registered from the start.** Stage 0 measured
  what a register more costs: 2% ("Timing of the build").
- **Loops are a general mechanism,** not a row counter for grids
  ("Loops and jumps").
- **The MCP's architecture is not held back by the core's tight paths:**
  they are the SDRAM controller's and the CPU's ("Timing of the build").
- **Step by step:** particles and the memory first; cells and fields stay
  design goals, with their workloads kept running on the model.

### The method (decision 3)

A particle is a place, its place a step ago (the difference is its
velocity), an inverse mass and a radius. A step predicts every particle's
new place, then goes over the constraints a few times, each moving its
particles to where it is satisfied, shared by their inverse masses.

| | As a constraint |
|---|---|
| gravity, acceleration | the prediction: `x += (x - old) x damping`, `y += g` |
| circle against circle | if closer than `r1 + r2`: apart along the line between them |
| walls | `FMIN`/`FMAX` against their sides |
| terrain | a height read from a table at the particle's x, then as a wall |
| bounce, friction | a contact also moves the *old* place |
| a spring, a rope's link, a cloth's thread | two particles to their rest distance, by a stiffness of 0 to 1 |
| a joint | a particle two bodies share, or a link of length 0 |
| a soft body | a lattice of springs; or a shape with a stiffness under 1 |
| a rigid body | a shape with stiffness 1 |

**A shape** is a group of particles that remember where they sit in their
body. Each iteration: the group's centre (a sum), its turn (two more sums,
normalised: a cosine and a sine with no trigonometry), then every particle
is pulled toward its place in the turned body. A box is 9 or 16 circles,
so its sides are bumpy at the scale of a circle: the price for having no
box-against-box cases.

The method is old enough for the machine: Verlet's integration is from
1967, and SHAKE (Ryckaert, Ciccotti and Berendsen, 1977) is this
correcting of distances in turn, for molecules. The shape step is Müller
and others' (2005), the whole as a game method Jakobsen's (2001).

What it does not do: exact polygons, tall stacks that stand for ever,
and anything fast and small going through something thin in one step
(the cure is two steps a frame, or a speed limit).

## The design

Stage 0 built all of this into the model (`model/mcp_model.c`, its stage
6) and wrote the workloads with it; `mcp4/edges.py` checks the edges
named under "Pointers". The opcodes are the model's; they can still move.

### The state memory

The result buffer becomes the state memory: 128 KB. Programs read it as
well as write it. The window shows it 2 KB at a time as before, and is
now also written: a byte written to `$800-$FFF` goes into the memory at
VBANK's 2 KB. VBANK has 6 bits.

**How it maps to block RAM** (checked by synthesizing the memory alone,
Vivado 2022.2, the R6's part): each of the four byte lanes of 32 KB is 8
RAMB36E1 in their 32K x 1 shape, one bit of every address in each. So
there are 32 block RAMs, **no logic at all selects among them** (0 LUTs,
0 flip-flops in the lane), and the unit's port has the block RAMs' own
output registers on. What the first draft feared, a selection among 32
block RAMs on the read path, does not exist. The memory is
`src/vhdl/mcp_sram.vhdl`: one port that writes or reads (the unit's:
stores, loads, the window's writes) and one that reads (the window).

### Pointers

Four pointers, **P1-P4**. Each is the address of a 32-bit word of the
state memory (13 bits for 32 KB, 15 for 128 KB).

- **Bounds:** every pointer and every address made from one is taken
  modulo the memory's size. Past the end is the beginning. No access
  outside the memory is possible, and none raises a flag or stops a
  program.
- **Alignment:** an FP32 is read and written at a multiple of 4 bytes
  from the memory's start, a 16-bit value at a multiple of 2. Nothing can
  straddle.
- **Order:** loads and stores take effect in the order of the program. A
  load after a store to the same place gets what was stored. (In hardware
  loads share the stores' port and wait for the stores before them.)
- **MRESET** sets P1-P4 and the counters to 0 and keeps the memory's
  contents.
- **The bus:** P1-P4 can be read and written at `$010-$01F` (32 bits
  each), written at once like the vertex page's registers: while the unit
  is idle. Window writes likewise. A window read while a program runs
  gets a byte's old or new value, as now.
- **A pointer number that does not exist** (5 and up where the encoding
  allows it) makes the command a reserved one: MSTATUS bit 3, or in a
  program MPERR 4.

### Commands

| Form | Name | Operation |
|---|---|---|
| wide `$29` | EIN | Fd = the value at `off` places from the word Pk points at. `off` is 0-255 (the s and t fields), in units of the format's size. The fourth field has the pointer (bits 0-1: P1-P4) and the format (bits 2-3): FP32; FP32's top half (the low half 0); s16 12.4; u16 x 2^-16. Every conversion is exact, and no flag is raised |
| wide `$2D` | EOUT | the same place = Fd, in the same formats. Conversions to integers as VOUT's: MCTRL's mode, saturated, invalid and inexact |
| wide `$26`, `$27` | VOUT, VOUTC | as now, plus the fourth field: 0 the entry at VTXIDX (as now), 1-4 from the word P1-P4 points at, with no wrap inside an entry |
| memory 15 | PSET | the pointers in the mask d (bit k: P(k+1)) = n (v bits 0-23, signed) + nothing, or + Ps (v bits 24-26: 1-4), or + themselves (v bit 31). One command sets a pointer, copies one with an offset, or moves several on together |
| memory 15, d = 0 | (PSET, the list) | with no pointer named: VINIDX = v bits 0-13 and VFMT = v bits 16-20; or (v bit 31) VINIDX moves on by v bits 0-15. Queued like any command, so a list can be changed between two PRUNs, or inside a program, without waiting for the unit |
| wide `$2A` | PGET | Pd = the 16-bit word at byte 2t of the record at VINIDX: a pointer out of a list |
| wide `$2B` | PIDX | Pd = Ps + int(Ft), or int(Ft) alone (s = 0): a pointer from a number. Ft goes through the stores' converter as VOUT's s16 does: MCTRL's rounding, -32,768 to 32,767 (beyond: the bound, and invalid), a NaN 0 and invalid |
| wide `$2C` | VINW | Fd = word t (0-7) of the record at VINIDX, as it is, whatever VFMT says |
| wide `$2E` | PCNT | counter Cd (0-3) = n, and n is what it starts over from (12 bits in s, t and the fourth field; 0 is 4,096) |
| wide `$2F` | PLOOP | in a program: Cd one less; if that is not 0, on at entry n (0-511); if it is 0, Cd starts over and the program goes on |
| wide `$30` | PJUMP | in a program: on at entry n if `MCOND and d` is not 0 (MCOND's bits 0-3: FCMP's), or always if d is 0 |

EIN and EOUT reach 1 KB from a pointer (255 words). VOUT reaches the 32
bytes it always did. That difference was felt at once: stage 0's first
grid programs needed EOUT to store two cells a pass.

Lists (the pairs that may touch, the links) are records in the vertex
array, walked by VINIDX and VNEXT as vertices are. VFMT gives the
record's size (8 to 32 bytes, as now); PGET and VINW read it raw.

### Loops and jumps

Asked for as a row counter for grids, built as something general: four
counters and two jumps. A program is no longer one pass of straight-line
code that PRUN repeats; it can loop inside itself, nested, and jump
either way.

```
        PCNT   C0, 62           ; cells in a row
        PCNT   C1, 62           ; rows
cell:   ...                     ; one cell
        PLOOP  C0, cell
        PSET   P1 P4, +8        ; over the ring's two cells
        PLOOP  C1, cell
        PEND
```

- **PLOOP** counts down and jumps while there is something left; when a
  counter runs out it starts over by itself, which is what an inner loop
  needs. PCNT sets a counter anywhere, also from the queue: the CPU gives
  a frame's number of pairs that way.
- **PJUMP** is PSKIP without its limit of 15 commands and in both
  directions. Backward with a compare it is a loop until something has
  converged.
- **PEND and PRUN's passes are unchanged**, and are the outermost loop.
- **MPLIMIT guards as before:** it counts commands, so a loop that never
  ends is stopped (MPERR 2).
- A taken PLOOP or PJUMP costs 2 clocks, like a taken PSKIP.

What it did to the workloads, on the model:

| | Commands through the queue | Result | Time |
|---|---|---|---|
| a smoke step, a PRUN a row | 3,908 | | 27.86 ms |
| the same with loops: a PRUN a pass over the grid, all sweeps in one | 24 | the same | 27.81 ms |
| a particle frame, a PRUN a pass | 261 | | 6.00 ms |
| the same with loops: all four iterations in one PRUN | 7 | the state identical after 360 frames | 6.00 ms |

It is not specific to grids: the particle frame's one program does the
contacts (PJUMP past a pair that does not touch), the links, each body's
three passes with the sums between them, and the bounds. Limits found: a
count is a number in the program or from the queue, not from data, so
the bodies of one loop are of one size; four counters were enough (the
deepest nest is three).

### Compatibility

- **MVER** reads `$04`. Every MCP-3 command, register and timing is
  unchanged.
- **VTXIDX** stays 10 bits, wraps from 1023 to 0, and names entries in
  the first 32 KB whatever the memory's size.
- **VOUT and VOUTC** with a fourth field of 0 are MCP-3's. `mcp.inc`
  writes 0 there, and MCP-3's hardware does not look at those bits.
- **VBANK** 0-15 show what they showed.
- **The model:** the old and the new model gave identical scripts and
  states on 48 random runs of 20,000 commands, eight for each of its six
  stages up to MCP-3 (`mcpgen`).

## Stage 0

Done 2026-12-02, on the host: [`mcp4/`](mcp4/).

- **The model** has the commands above.
- **The clocks** are kept by `mcp4/clk4.c`: the rules of the unit's
  dispatch as [`REFERENCE.md`](REFERENCE.md) 11 has them and as Xemu's
  unit keeps them (commands in order, one a clock, each when what it
  reads and writes is in, one iterative unit, sequences alone).
- **MCP-3's commands have the hardware's measured clocks.** The rules
  are a port of Xemu's unit, which had ROOM's floor and ceiling at 2.80 ms
  where the board has 2.82.
- **The new commands' clocks were assumed in stage 0 and are now what
  stage 1's VHDL does** (the figures below were taken again with these;
  they moved by less than 1%):

  | | Clocks |
  |---|---|
  | EIN | 1 to start; Fd usable 4 clocks on, whatever the format (the address registered, the block RAM, its output register, the write) |
  | EOUT, VOUT | as VOUT in MCP-3 |
  | a load after a store | not while a store is on its way: 3 clocks after the store started, and it reads what was stored |
  | VINW | usable 3 clocks on |
  | PSET, PCNT, the list | at once: usable the next clock |
  | PGET, PIDX | the pointer usable 3 clocks on (PIDX: the stores' converter, not the iterative unit) |
  | PLOOP, PJUMP taken | 2 clocks |

- **Checked against the VHDL:** "Stage 1" has the model's clocks beside
  nvc's for every pass.

- **Not modelled:** the bus. Commands are taken to be in the queue when
  the unit wants them ("What stage 0 found" has what that hides).

```
python3 src/mcp/mcp4/particles.py [--bench]
python3 src/mcp/mcp4/smoke.py [--n 32] [--advect general] [--solver sor]
python3 src/mcp/mcp4/cells.py
```

They need `src/mcp/sim/fetch.sh` run once (SoftFloat), a C compiler and
numpy.

### 1. Particles, contacts, springs, soft and rigid bodies

![The scene at five moments](mcp4/particles.png)

96 balls, a rope bridge held at its ends (20 particles), a cloth held at
three points (80), a lattice of springs (16), two jelly blocks and a
rigid one (16 each: shapes): 260 particles, 203 links, three bodies, a
hilly ground read from a table of 41 heights. Four iterations a frame,
one step a frame. The host plays the CPU: it finds the pairs that may
touch with a grid (232 a frame on average, of which 145 touch) and
issues the PRUNs.

Each pass alone, on 256 items of one kind:

| A pass of | Entries | Clocks | µs | Estimated before |
|---|---|---|---|---|
| predict | 18 | 27 | 0.67 | 35 |
| a pair that does not touch | 38 | 29 | 0.72 | 38 |
| a pair that touches | | 99 | 2.44 | 105 |
| a link | 34 | 100 | 2.47 | 95 |
| a link, each end's share worked out once and kept in its record | 30 | 90 | 2.22 | |
| the same with a reciprocal square root (its clocks only) | 28 | 73 | 1.80 | |
| a shape's particle: centre, turn, pull | 6, 12, 18 | 9 + 19 + 31 | 1.46 | 60 |
| bounds: the walls and the ground, in the air | 35 | 68 | 1.68 | 30 |
| bounds, on the ground (bounce, friction) | | 81 | 2.00 | |
| the pixel | 6 | 9 | 0.22 | 30 |

The scene, over 360 frames:

| | Clocks a frame | ms |
|---|---|---|
| predict | 6,998 | 0.17 |
| contacts, 4 x 232 pairs | 67,405 | 1.66 |
| links, 4 x 203 | 81,007 | 2.00 |
| shapes, 4 x 3 bodies | 12,221 | 0.30 |
| bounds, 4 x 260 | 72,107 | 1.78 |
| pixels | 2,342 | 0.06 |
| **a frame** | **242,000** | **5.98 on average, 6.43 the longest** |

- **The programs are 167 of the 512 entries.**
- **The ground was the surprise:** reading a height at a particle's x and
  blending two of them is a chain of twelve results, each waiting for the
  one before. A scene with walls only would be much shorter (not
  measured).
- **57% of the clocks the unit waits for a result** (a register's value
  still to come), none for the memory's port, none to speak of for the
  iterative unit. A pass is as long as its longest chain. Two items in
  one pass would overlap, but one item's sums use nearly all sixteen
  registers.
- **Memory:** 8.3 KB of state, 3.2 KB of links and about 2 KB of pairs
  in the vertex array. A load or a store in 14% of the clocks.
- **Not in it:** friction and bounce between particles (only at the
  ground), a body that keeps its area (a balloon), things that tear. The
  CPU's own time for the pairs is not measured: that needs 45GS02 code.

### 2. Cells: sand, water, oil, fire, smoke

![Sand piles and spills, water pours and spreads, the oil burns off](mcp4/cells.png)

The grid is cut into blocks of 2 x 2 cells. A block's four cells (3 bits
each: 8 materials) and three random bits are the address into a table of
32,768 entries; the entry is the four new cells. Every step the cut
moves a cell down and right, and back. That is all the unit does. What
the materials are is the table, which software loads: `cells.py` writes
it from a dozen lines (what sinks under what, what flows, what burns,
what puts fire out, what fire leaves). 22,273 of its entries change
something.

In the picture: empty, stone, sand, water, oil, wood, fire, smoke on
160 x 100 cells. Sand pours onto a shelf, piles up at its slope and
spills over; water pours and spreads; a spark sets the oil alight and it
burns off to smoke, which rises and thins.

This workload is the unit simulated in numpy. **Its clocks are counted
from the memory accesses, not measured:** there is no design to measure.
A word of the memory holds four cells of a row; two blocks take one word
read and one written from each of two rows.

| | 160 x 100 | 320 x 200 |
|---|---|---|
| blocks a step | 4,000 | 16,000 |
| a step, through the memory's one port (2 clocks a block) | 0.20 ms | 0.79 ms |
| a step, with a port to read and one to write | 0.10 ms | 0.40 ms |
| the grid to the screen by DMA | 0.79 ms | 3.16 ms |
| the grid | 16 KB | 64 KB |

What it asks for:

- **The table:** 32,768 x 12 bits, 48 KB: 12 RAMB36 of its own.
  With two random bits it is half that, and fire and smoke then live
  and die at one rate only.
- **Random bits:** two coin tosses a block and one rare bit (1 in 16),
  from a shift register in the unit.
- **Several steps a frame.** A cell moves one cell a step, so at one
  step a frame sand falls 60 cells a second and never faster. Four steps
  a frame of 160 x 100 are 0.8 ms.
- **What it does poorly:** water levels slowly. A heap of water is still
  a heap 300 steps later, because a block moves a cell sideways by one
  place at most, half the time. Games move liquids several cells a step.
  More steps a frame help; the rule can't.
- **Cells in the state memory:** then programs read them. A particle can
  land on sand (EIN at a place PIDX works out), and can become sand. That
  is the reason to give the grid no memory of its own.

### 3. Smoke on a grid of numbers

![Left: a pixel a cell. Right: the MCP's picture at twice the size, blended](mcp4/smoke.png)

Stam's "stable fluids" on 64 x 64 cells: the smoke and its velocity are
carried along the flow (a look back along the velocity, four cells
blended), then the velocity is made free of divergence by a pressure
(Jacobi sweeps). A cell is four FP32: u, v, the smoke, and one more word
(the pressure while the step runs, the pixel after it). Two buffers: the
state and the next state, which is also the pressure's scratch. The same
step in numpy checks the programs: the largest difference over a run is
7 x 10^-6.

| Pass | Entries | Clocks a cell | ms, 64 x 64 | ms, 32 x 32 |
|---|---|---|---|---|
| advect, speed under a cell a step | 59 | 77.7 | 7.38 | 1.73 |
| advect, any speed (PIDX) | 60 | 108.1 | 10.26 | |
| divergence | 22 | 15.6 | 1.48 | 0.35 |
| a Jacobi sweep | 24 | 18.6 | 1.76 | 0.41 |
| the pressure's slope off the velocity | 26 | 14.6 | 1.38 | 0.33 |
| the picture, a byte a cell | 10 | 2.8 | 0.28 | 0.07 |
| the picture at twice the size, blended | 25 | 18.6 | 1.79 | 0.43 |
| **a step with 10 sweeps** | | | **27.9: 36 a second** | **6.6: 153 a second** |

- **The solver is most of it.** Ten sweeps leave a third to a half of
  the pressure equation's residue (by the run), and the smoke looks right
  with that.
  An in-place red-black solver (`--solver sor`) costs 20.5 clocks a cell
  and sweep and did no better for its clocks at these few sweeps.
- **Limiting the speed saves 30%:** with the air no faster than a cell a
  step the look back lands in the cell or the one before, so two
  compares pick the pointer and no number has to be made into one.
- **27% of the clocks the unit waits for a result,** none for the
  memory's port. A load or a store in 31% of the clocks.
- **The blended picture** is 128 x 128 bytes made by the MCP; the DMA
  doubles it again for the screen. It has to go into the buffer that is
  dead at that moment: at 64 x 64 there is no other room in 128 KB.
- **Not in it:** diffusion, obstacles, heat apart from the smoke, a ring
  that lets the flow out (the ring of cells stands still here).

### What stage 0 found

- **Commands go in order, so a program's order is its speed.** A chain
  written out whole holds up everything after it. Written step by step
  across the fields, advection went from 125 clocks a cell to 78, and the
  shape passes from 70 to 59. No hardware in this.
- **Sixteen registers are the limit, not the memory.** No pass waited for
  the memory's port. Passes wait for their own results, and a second
  item can't overlap because the registers are taken. Not proposed here:
  noted.
- **The queue is too short for a frame's list.** A grid with a still
  ring is one PRUN a row, with three to five commands before it: 3,900
  commands a smoke step. The particle scene queues 260 a frame. The
  queue holds 16 and drops what does not fit, so the CPU would feed it
  all frame long. **Answered by "Loops and jumps":** 24 and 7 commands.
- **VINIDX and VFMT are written at once, not queued,** so the unit had to
  be idle between a contact pass and a link pass: eight waits a frame for
  the CPU. **Answered by PSET's form for the list.**
- **EIN's reach of 255 words** is one word short of a row of 64 cells of
  four words. It cost a pointer a row, and the four were just enough
  (three rows and a destination).
- **A register more on the read path is cheap:** with a load 5 clocks
  instead of 4 the particle frame was 6.12 ms for 6.00 and the smoke step
  28.00 for 27.87; with 6 they were 6.24 and 28.62. (Taken with stage 0's
  first assumptions; stage 1 needed no register more.)

## Stage 1

Built 2026-12-02: `src/vhdl/mcp.vhdl` and `src/vhdl/mcp_sram.vhdl`. What
"The design" describes: the state memory of 128 KB, P1-P4 and their
registers, EIN, EOUT, VOUT's and VOUTC's pointer, PSET and its form for
the list, PGET, PIDX, VINW, the counters with PCNT and PLOOP, PJUMP, the
window's writes, MVER `$04`. **Checked in simulation (nvc) and on a
MEGA65 R6** ("On the board").

How the loads are built:

- **A load is four clocks:** the address is registered in the clock the
  command issues, the block RAM reads, its output register takes the
  word, and the word (converted, for the 16-bit formats) goes into F.
- **Nothing bypasses a load.** Its word lands after the clock's command
  has been looked at, so a command can use it only the clock after:
  there is no path from the memory into a command issuing now.
- **Loads and stores share the unit's port,** and a store has its data
  two clocks after it issues. A load does not issue while a store is on
  its way, which also gives the order: a load after a store reads what
  was stored.
- **A pointer has a value still to come or not,** like an F register:
  PGET and PIDX take three clocks, and whatever uses or changes that
  pointer waits.

### Against the model

- **Random scripts** (`mcpgen`, the model's stage 6; `sim/run.sh`): twenty
  scripts of 20,000 or 30,000 commands, half of them at the DMA's best
  rate, every read identical: 3,130,909 reads. The scripts write the state memory
  through the window, set the pointers' registers, and put the new
  commands through every path (their windows, the stream, programs).
- **MCP-3 is still MCP-3:** the old and the new model gave identical
  scripts and states on 48 random runs of 20,000 commands at the stages
  up to MCP-3.
- **Planted bugs:** 24 copies of the VHDL with one fault each (a wrong
  half, an offset in the wrong unit, a load that does not wait for a
  store, a pointer used before it is in, a counter that does not start
  over, a jump that does not wait for its compare, and so on). The first
  scripts caught 22. The two that got through showed what the scripts
  never did: use a pointer in the clocks right after it is written, and
  jump right after a compare. The generator now does both on purpose, and
  all 24 are caught.

### The workloads on the VHDL

`mcp4/simcheck.py` sends everything a run does two ways, into the model
and as bus accesses into the bench, which reads the state back and
reports each stretch's clocks:

| | State against the model | Clocks: the model, the VHDL |
|---|---|---|
| the particle passes, 128 items each | 8,192 bytes, all the same | predict 3,458 / 3,462; a touching pair 12,674 / 12,678; a link 12,801 / 12,807; bounds 8,706 / 8,709 |
| two frames of the scene, four iterations in one PRUN with loops | 8,320 bytes, all the same | 170,706 / 170,709 and 170,717 / 170,721 |
| two smoke steps on 16 x 16 with loops, and a row of the any-speed advection | 8,192 bytes, all the same | advect 15,330 / 15,330; four sweeps 14,627 / 14,625 |

The differences of a few clocks are the bench's own: it sees the unit go
idle by polling. So stage 0's figures are what the VHDL does.

### The core's build

The v1.2 core's sources with stage 1 in them (`20261202.20`, Vivado
2022.2, for JTAG): **every constraint met.**

| | v1.2 | With stage 1 |
|---|---|---|
| the design's worst slack | +0.160 ns | +0.206 ns (the SDRAM controller's path, as before) |
| the CPU's and the MCP's clock | +0.180 ns | +0.856 ns (the CPU's path to the chip RAM, as before) |
| the MCP's own worst path | +5.25 ns | +5.86 ns (inside the multiply-add unit) |
| **the new read path:** the state memory to an F register | | **+10.03 ns** of 24.69 |
| into the state memory (the window's address) | +14.56 ns | +15.89 ns |
| the MCP: LUTs / flip-flops / RAMB36 | 12,740 / 4,342 / 13 | 15,161 / 4,609 / 37 |
| the chip: LUTs | 88,827 (66.4%) | 91,527 (68.4%) |
| the chip: block RAM tiles of 365 | 186.5 (51.1%) | 210.5 (57.7%) |

- **The slacks of the tight paths moved the right way, by chance:** they
  are another placement's, not an effect of the MCP. What can be said is
  that stage 1 did not hurt them.
- **The read path has 10 ns to spare** as built: the block RAM's output
  register, the 16-bit formats' conversion, the write into F. It needs no
  further register.
- **The state memory as placed:** 32 RAMB36E1, each one bit wide on both
  ports, their output registers on at the unit's port, none cascaded: as
  the synthesis of the memory alone had it.
- **2,421 LUTs for stage 1, not the 600 to 1,000 guessed.** The guess
  counted pointers and a read path; it left out that every F register
  got more sources to be written from, and the address arithmetic of
  eight new commands in the dispatch.

### On the board

2026-12-02, a MEGA65 R6, the trial core `20261202.20` loaded over JTAG
(NTSC):

- **Random scripts** (`demo/build.sh` with `MCP_STAGE=6`, `demo/hwtest.sh`):
  three scripts of 4,000 and 5,000 commands, 25,555, 32,117 and 31,802
  reads, every one identical to the model's. MVER reads `$04`.
- **The particle scene** (`mcp4/board.py`: the board test's player given
  the workload's bus accesses, and a new record that keeps CIA 2's
  count): 40 frames, each four iterations in one PRUN with loops. The
  state after them, 8,320 bytes, and MSTATUS: identical to the model's.

  | A stretch | The model, clocks | The board, clocks |
  |---|---|---|
  | frame 37, four iterations (105 pairs) | 179,691 | 179,527 (-0.09%) |
  | frame 38 (107 pairs) | 180,917 | 180,754 (-0.09%) |
  | frame 39 (112 pairs) | 182,100 | 180,715 (-0.76%) |
  | predict, 260 particles | 6,998 | 6,831 to 6,871 |
  | pixels, 260 particles | 2,343 | 2,178 to 2,218 |

  The board's clocks are CIA 2's ticks, a microsecond each, less the
  player's own time (measured in the same run: 12.7 µs a stretch and
  4.2 µs a byte it writes). A tick is 40 clocks, so the short stretches
  can't be closer than they are. Frame 39's 34 µs are the line's ticks
  the CIAs' clock loses once a video frame ([`ISSUES.md`](ISSUES.md)).
- **A lesson from the first try:** the scene's state came back wrong,
  and it was the test, not the unit. The script sent the next frame's
  list and commands without waiting, the queue of 16 overflowed, and a
  list changed under the program reading it. The model does not know the
  queue. Software for this has to wait as software for MCP-3 does.
- **Not done on the board:** the smoke (workload 3), the planted bugs
  (simulation's business), PAL.

## The memory (decision 4)

What the workloads need of it:

| | State | Elsewhere |
|---|---|---|
| 260 particles | 8.3 KB (1,024 particles: 32 KB) | 5 KB of lists in the vertex array's 16 KB |
| cells, 160 x 100 / 320 x 200 | 16 KB / 64 KB | the table, 48 KB of its own |
| smoke, 32 x 32 | 32 KB | |
| smoke, 64 x 64 | 128 KB | |

And how it is reached:

- **By programs:** one load or one store a clock through one port. The
  busiest workload uses it in 31% of the clocks.
- **By the cell unit:** the same port, 2 clocks a block.
- **By the bus:** 2 KB at a time, 2 clocks a byte. Copying 128 KB out
  and in would take 13 ms: state of this size can only live in the unit.
- **To the screen:** one field of every cell with a DMA step (0.2 ms for
  64 x 64 pixels), or a picture the MCP made (0.8 ms for 128 x 128).

**Decided (Tiwaz, 2026-12-02): 128 KB, one memory for particles, fields
and cells.** It holds the smoke at 64 x 64 in FP32, or cells at
320 x 200 with particles and a 32 x 32 smoke beside them. It is 32
RAMB36, 24 more than the result buffer was ("The state memory" has the
mapping). The cell unit's table will be 12 more, beside it.

## Timing of the build

Checked on 2026-12-02 in the routed design of the v1.2 core
(`20261201.18`), where the margin is and whether it is the MCP's:

| Clock | Worst slack | The path |
|---|---|---|
| clock163 (162 MHz) | **+0.160 ns: the design's worst** | inside the SDRAM controller: `latched_addr` to `sdram_dq_out`'s enable |
| clock41 (40.5 MHz: the CPU's and the MCP's) | +0.180 ns | the CPU's state register to the chip RAM's write enable: 27 levels of logic, 80% of the delay is routing. It ends at the chip RAM, which the 512 KB made larger |
| into the MCP | +4.61 ns | the CPU's write data to the MCP's queue: 90% routing |
| inside the MCP | +5.25 ns | an operand register to the converter (25 levels) |
| out of the MCP's block RAMs | +9.30 ns | the program memory to an F register; the vertex array to a temporary: +9.60 |
| into the MCP's block RAMs | +14.56 ns | the bus address to the result buffer |

- **The tight paths are not the MCP's,** on either clock. The MCP has
  4.6 ns of its 24.7 to spare. (This document first quoted 0.106 ns as
  if it were the MCP's risk. That figure is MCP-3's build of 2026-11-12.
  The build of that day whose report is kept, `20261112.20`, had 0.105 ns,
  inside the HyperRAM controller.)
- **What MCP-4 can still do to the build:** more logic near the CPU
  takes room and routing from the CPU's path to the chip RAM, which has
  0.18 ns. No report can say that in advance: the first build will.
- **The read path:** the address registered in the clock of the dispatch,
  the block RAMs' own output registers on, one more register after the
  selection among them, then the format's conversion and the write. The
  existing unregistered path from the vertex array has 9.6 ns, so each
  of these stages has room. Stage 0 assumed 4 clocks and showed that 5 or
  6 cost 2% and 4%.

## Size

- **Stage 1:** 2,421 LUTs, 267 flip-flops, 24 RAMB36 ("The core's
  build").
- **The cell unit** (a guess): a few hundred LUTs and its table of 12
  RAMB36.

## Verification

As for MCP-1 to MCP-3:

- **The model** has the commands (done).
- **Xemu** (its `mcp` branch, commit 3edc5b6a): the synced model, and the
  unit's clocks for the new commands. Its own checker sets the unit
  beside the VHDL: 228 timed programs (47 of them MCP-4's) at the
  hardware's clocks a pass, MSTATUS idle in the hardware's clock after 99
  kinds of command at 24 delays, and three random scripts with every one
  of 2,622 waits ending in the hardware's clock. In Xemu itself: the
  board test's three scripts (89,474 reads), the particle scene's 40
  frames (the state identical, the times the board's to about 1%), the
  SDK's examples, the vertex program test and ROOM.
- **Random scripts, planted bugs, the workloads' programs in simulation:**
  done for stage 1 ("Stage 1").
- **The board:** random scripts, the particle scene's state after 40
  frames and its timings: done for stage 1 ("On the board").

## Build order

0. **On the host: done.**
1. **Pointers, the memory in place, loops: built, checked in simulation
   and on the board, in a core that meets timing; in the reference
   (section 15), in `mcp.inc`, in an SDK example (`sdk/state.asm`, run on
   the board and in Xemu) and in Xemu.** Left: a core for a flash slot,
   and a first real program on the MEGA65, with the 45GS02 finding the
   pairs.
2. **Fields:** nothing new in hardware is known to be wanted. Workload 3
   on the board, at 64 x 64.
3. **The cell unit:** its table, its random bits, its walk through the
   state memory. Workload 2 on the board.
4. **Later, if measurements ask:** pairs found in hardware (decision 5),
   a reciprocal square root (decision 8), more registers.

Each stage is checked in simulation and on a board before the next.

## Open points

- **Three dimensions.** Nothing in the pointers is 2D only; a 3D particle
  does not fit an entry's 32 bytes with a body place and a pixel.
- **Things that tear:** a link has to be struck from its list, and
  programs can't write the vertex array. The CPU can, from a flag.
- **A sequence holds the issue** until its last result is in
  ([`ISSUES.md`](ISSUES.md)). The new commands are no sequences, so
  stage 0's programs did not meet it.
- **The cell grid and the screen:** the demos' screens are laid out in
  columns of cards, not rows.
- **Liquids that level** faster than a cell a step (workload 2).

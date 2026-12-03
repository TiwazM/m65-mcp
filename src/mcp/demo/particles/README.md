# PARTICLES - MCP-4's first program on the MEGA65

![The hand carries a jelly block off the bridge, in Xemu](particles.png)

255 particles on a hilly ground: 87 balls, a rope bridge held at its ends,
a cloth held at three points, a lattice of springs, two jelly blocks and a
rigid one, and a hand of four held particles that the joystick moves
through them. The hand pushes, takes hold of what it touches and carries
it; the cloth and the rope tear where they are pulled too hard. Position-
based dynamics, four iterations a frame, one step every refresh: 50 a
second in PAL, 60 in NTSC.

The physics are MCP-4's stage 0 workload ([`../../mcp4/particles.py`](../../mcp4/particles.py),
[`MCP4.md`](../../MCP4.md)): the same programs, on the state memory, with
the four iterations as one PRUN. There the host played the CPU. **Here the
45GS02 does it:** every frame it finds the pairs of particles that may
touch, writes their list, and tells the program how many there are. What
that costs was the one figure stage 0 could not give.

| | Xemu, PAL | Xemu, NTSC | MEGA65 R6, NTSC |
|---|---|---|---|
| frames a second | 50.2 | 59.9 | 59.8 |
| a frame's work, on average / the longest | 13.2 / 14.3 ms | 13.1 / 14.3 ms | 13.1 / 14.3 ms |
| **of that, the CPU's search for the pairs** | **3.7 ms** (the longest 4.6) | **3.7 ms** (4.6) | **3.7 ms** (4.6) |
| a refresh | 19.97 ms | 16.68 ms | 16.68 ms |

Each over 30 seconds of the demo playing by itself, in Xemu (the `mcp`
branch with MCP-4, `-ram512`). The MCP reported no dropped command, no
bad opcode and no aborted program. The MEGA65's column: 1,800 frames of the same
script on the R6 (`run.py board`), with the same report from the MCP.

**Where it stands (2026-12-03):** it runs in Xemu, from its disk, in PAL
and in NTSC, and on a MEGA65 R6 in NTSC, put into its memory over the
monitor's link.

- **The state is right.** After 300, 370, 470, 640, 1,000, 1,330 and 1,830
  frames (the demo's own script: the hand through the cloth, a jelly block
  taken off the bridge and carried away, the heap ploughed, three shakes,
  eleven links torn, the balls dropped again and the links made whole) the
  particles and their keys in the state memory, the links' stretch as the
  MCP notes it, the list of pairs and the frame buffer are, byte for byte,
  what the host's run of the same frames has: the MCP's model, and the
  45GS02's part done in Python as the 45GS02 does it.
- **The joystick, the keys and leaving work there:** `run.py input` holds
  Xemu's joystick, types SPACE and RETURN, presses fire in the air (a
  shake) and in the heap (the hand holds something and carries it up), and
  RUN/STOP.
- **On a MEGA65 R6 it does the same** (the MCP-4 trial core
  `20261202.20`, NTSC, the files put into the memory over the monitor's
  link: `run.py board`). At all seven stops the particles, the keys, the
  links' stretch, the list and the frame buffer are the host's, and the
  times are Xemu's: 59.84 frames a second, a frame's work 13.13 ms and
  14.34 the longest, the search 3.69 ms. The version before this one (no
  tearing, no hold, the links one pixel each) had run there too and
  matched at its six stops.
- **The demo clears its key records at its start.** The step program
  writes 12 of a record's 16 bytes, and nothing clears the MCP's state
  memory: the first run on the MEGA65 came after SMOKE, whose cells were
  still in those bytes, and the comparison of the whole records failed on
  them (nothing the demo reads). With the two banks cleared in the
  start's DMA job it passes on a memory filled with other bytes
  beforehand.

## Running it

```
python3 -I src/mcp/demo/particles/run.py build     # out/particles.d81
python3 -I src/mcp/demo/particles/run.py           # the same, then in Xemu: the comparison and the timing
python3 -I src/mcp/demo/particles/run.py input     # the same, then the joystick and the keys tried in Xemu
python3 -I src/mcp/demo/particles/run.py board     # the comparison and the timing on a MEGA65 at READY with MCP-4
python3 -I src/mcp/demo/particles/run.py show      # onto that MEGA65 the same way, and left running
```

- **On a MEGA65** with a 512 KB core that has MCP-4 (MVER 4): copy
  `out/particles.d81` to the SD card, then `MOUNT "PARTICLES.D81"` and
  `BOOT`. It overwrites what MEMM has in the extended memory. On a core
  without the extended memory, without the MCP or with an older one, the
  demo says so and ends.
- **In Xemu:** `xmega65 -ram512 -8 src/mcp/demo/particles/out/particles.d81`
  with a build of the `mcp` branch that has MCP-4 (the pre-release
  `mcp-20261202-215056` or later). `XEMU=` names the binary for `run.py`,
  `XEMU_ARGS="-videostd 1"` makes it NTSC.
- **The hand:** the joystick in port 2, the cursor keys, or W A S D.
- **Fire, held:** the hand takes hold of a particle it touches and keeps
  it until fire is let go: carry a block, pull the bridge, tear the
  cloth. With nothing in reach, fire is a shake.
- **A shake:** SPACE throws everything that is not held up; with left or
  right held, that way.
- **RETURN** drops the balls again from where they started and makes
  every torn link whole.
- Left alone for ten seconds the demo plays by itself. ESC or RUN/STOP
  leaves it for BASIC 65, and `BOOT` starts it again.

Needs ACME, m65rs (MEGA65 Studio), and for the programs and the host's
run what `mcp4/` needs: `src/mcp/sim/fetch.sh` run once, a C compiler,
numpy.

## How a frame is made

Three programs, 222 of the program memory's 512 entries
([`particles.py`](particles.py)):

| Program | A pass | Passes a frame |
|---|---|---|
| step (39 entries) | a particle: `mcp4`'s predict (its velocity, the damping, gravity unless it is held), and its **keys** stored | 255 |
| iteration (172) | `mcp4`'s `p_iter`: the contacts of the list (PJUMP past a pair that does not touch), the 204 links, the three bodies' centres, turns and pulls, the walls and the ground. Two entries are added to the link's pass: it notes each link's stretch for the CPU | 4 |
| shake (11) | a particle that is not held: its old place moved, which is a velocity | 255, when asked for |

A frame ([`particles.asm`](particles.asm)):

1. **The input, and the links that tear** ("Tearing and holding" below).
   The hand's place goes to the MCP as integers (`FILD`), and four stores
   each through P1 put it into the hand's four particles, place and old
   place alike. A shake is one PRUN before the step. The balls dropped
   again and the links made whole are DMA copies into the window and the
   vertex array, while the unit is idle.
2. **The step,** one PRUN, and the CPU waits for it (0.3 ms). It is the
   only wait of the frame.
3. **The search** ("The search" below): the keys come out of the window,
   the CPU makes the list of pairs, and a DMA job writes it into the
   vertex array behind the links.
4. **`PCNT C0`, the pairs' number, and `PRUN` iteration, 4.** Two commands
   for all of the frame's physics: 5.6 ms of the MCP by the model's
   clocks.
5. **Meanwhile the picture.** The DMA copies the picture behind into the
   frame buffer not shown (3.2 ms), and the CPU draws every whole link as
   a line and the particles (a disc of 21 pixels or a square of 9), from
   the pixels that the step stored. They are of where the particles were
   before this step, so the picture is one step behind the state: that is
   what lets it be drawn while the MCP works.
6. **The MCP is done** before the drawing is (it never had to be waited
   for), and at the bottom border the screen RAM is swapped.

What software has to mind ([`REFERENCE.md`](../../REFERENCE.md) 15.6) is
kept by the order alone: the vertex array is written while the unit is
idle, and nothing is queued behind the iterations but the next frame's
commands, which come after the wait for them.

## The search

**The keys.** A particle's entry of 32 bytes is full (its place, its old
place, its place in its body, its inverse mass and radius, and four bytes
that held `mcp4`'s pixel). So the step program stores a second record for
every particle, 16 bytes, through P2, in the window's banks 4 and 5. `VOUT`
in the s16 format with the rounding toward minus infinity is a floor:

| Bytes | |
|---|---|
| 0-1, 2-3 | where it is after the step, x and y in quarter pixels |
| 4-5, 6-7 | its cell of 8 x 8 pixels: column 0-39, row 0-24 (the place clamped to the screen first) |
| 8-9, 10-11 | the pixel of where it was before the step, for the drawing |

A DMA job with a source step of 16 brings one byte of every record into a
page of its own: seven fields, 0.19 ms.

**The cells.** A grid of 40 x 25 cells with an empty column each side and
an empty row below, a byte a cell: the first particle in it. A second
table has each particle's next. The particles go in from the highest
number down, so a chain rises (0.3 ms for all).

**The pairs.** For every particle: those after it in its own cell's
chain, and all in the cells below left, to the right, below and below
right. Two particles are near enough if

```
SQ[dx] + SQ[dy] < the bound for their two radii
```

where dx and dy are the differences of their keys' low bytes (two
particles in neighbouring cells are less than 64 quarter pixels apart, so
a byte is enough), and `SQ[d]` is `d * d / 4` rounded down, or 255 beyond
31. Two table reads, no multiplication, and a difference in x that is too
large alone ends the test early.

- **Every pair closer than r1 + r2 + 1.5 pixels is in the list,** as with
  `mcp4`'s `candidates()`; none further apart than that and 0.7 pixels
  more is (the keys are floors).
- **Things.** A byte a particle says which thing it belongs to: a body,
  the rope, the cloth, the lattice, the hand; a ball belongs to none.
  **Two particles of one thing are no pair,** and the search passes them
  over before it works anything out: a rope or a cloth goes through
  itself. This is where the demo leaves `mcp4`'s list, which keeps two
  particles of a cloth that no link joins. The lattice is the exception:
  without its own contacts it folds flat, so there two particles are a
  pair unless a link joins them (four bytes a particle say how much
  higher its link partners' numbers are).
- **The list** is 8 bytes a pair in the 45GS02's memory, the two
  particles' pointers into the state memory; 1,024 pairs have room, and
  with none at all one pair goes in that is far apart (PCNT's 0 would be
  4,096).

**What it costs,** a frame, over the script's first 1,830 frames (the
counts from the host's run; the times are Xemu's, in NTSC):

| | |
|---|---|
| tests of two particles | 1,653 |
| of them two of one thing, passed over | 1,023 |
| too far apart by x alone | 234 |
| near enough | 233 |
| of those linked (in the lattice) | 25 |
| **pairs in the list** | **208** (359 at most) |
| the keys out of the window (DMA) | 0.19 ms |
| the particles into the cells' chains | 0.31 ms |
| the pairs found | 3.10 ms |
| the list into the vertex array (DMA), PCNT, PRUN | 0.09 ms |
| **the search** | **3.69 ms** on average, 4.64 ms the longest |

- **With every unlinked pair of a thing kept, as `mcp4` has it, the search
  was 4.53 ms** (the demo's first version: 1,536 tests, 260 pairs; in Xemu
  and on the MEGA65 alike). The cloth was the costly thing there: 45% of
  the tests were cloth against cloth, and nearly all of those ended as
  linked neighbours or too far apart.
- **The pairs are found in 126,000 of the CPU's cycles.** By Xemu's table
  of the 45GS02's cycles a particle's own share (its keys, its bound, its
  cell's row, four neighbours looked at) is about 170, two of one thing
  passed over 24, a test that fails on x 31, one that fails on y 56, and
  a pair written about 70.
- **It is two thirds of what the MCP needs for the physics** (5.6 ms for
  the four iterations, by the model's clocks).
- **The frame is the CPU's, not the MCP's:** the search, the picture
  behind and the drawing are 12.6 of its 13.1 ms.

Not tried, and likely to help:

- **A list kept for several frames,** made with a wider margin, as
  molecular dynamics does: it needs a bound on how far anything moves
  meanwhile, and falling balls move 6 pixels a frame here.
- **The cell's address from the MCP** (two `FRINT` and a sum more in the
  step): by a count of the cycles, about 0.3 ms less for the CPU and
  0.1 ms more for the MCP.

## Tearing and holding

`MCP4.md` left open how a thing tears: a link has to go from its list,
and a program cannot write the vertex array. Here the program says and the
CPU does:

- **The note.** A link's record has a pointer in its last word. The link's
  pass takes it (`PGET P3`) and stores there how far the link is
  stretched as that pass finds it, in whole pixels (`VOUT` through P3):
  two entries more, a word a link in the window's bank 6. What stands
  there after the frame's last iteration is what four iterations could
  not put right.
- **The CPU reads a byte of every note** (DMA, a source step of 4) at the
  next frame's start. A link stretched as far as its kind allows tears:
  8 pixels for the rope (it carries the rigid block at 3 or 4, and has 11
  when the hand forces its way through), 4 for the cloth (1 as it hangs,
  2 in a shake, 6 under the hand). The others never tear.
- **A torn link stays in the list with a stiffness of 0:** four bytes
  written into its record through VINDATA. The pass still runs for it and
  moves nothing. It is no longer drawn.
- **RETURN makes the links whole:** their records again by DMA. A link
  made whole may be stretched as far as it is until it has once been
  under its bound; then it can tear again.
- **The hand's hold is a link too,** one record after the others, with a
  stiffness of 0 while it holds nothing. With fire newly pressed the CPU
  looks through the frame's list for a pair that has one of the hand's
  particles in it, and writes that pair into the record with a length of
  6 pixels and a stiffness of 1. With fire let go the stiffness is 0
  again. With no such pair in the list the next frame begins with a
  shake.

All of it, with the DMA job for the notes, is 0.16 ms a frame.

**The links are lines** from one particle's pixel to the other's, drawn
by the CPU a pixel at a time (the frame buffer is columns of cards, so a
step to the right is one byte on, or 1,593 at a card's edge; a row is 8).
204 links are about 1,300 pixels and 1.7 ms a frame more than one pixel
each was. A line longer than 63 pixels either way is not drawn.

## What the memory holds

| | |
|---|---|
| `$02001-$056FF` | the program, its DMA lists and tables, the three MCP programs |
| `$07000-$07C43` | the keys (a page a field), the chains, the cells |
| `$07D00-$07FFF` | the links as they are now: their two particles, their colour (0: torn) |
| `$08000-$09FFF` | the list of pairs |
| `$0A000`, `$0A100` | a link's stretch as the MCP noted it; whether it was just made whole |
| `$0C000`, `$0C800` | two screen RAMs |
| `$40000` | the picture behind (`PART.BG`) |
| `$50000` | the particles as they start, the bodies' stiffness and the ground's heights, the links (`PART.DAT`) |
| `$54000` | at a stop: the state memory's first 14 KB |
| `$60000`, `$70000` | the two frame buffers: the 512 KB core's extended memory |

The MCP: 222 program entries; the state memory's entries 0-254 (the
particles), 256-383 (the keys), 384-409 (the links' stretch), 990-997 (the
bodies' stiffness, the ground: `mcp4`'s places); the vertex array's first
3,264 bytes (the links and the hand's own) and up to 8 KB after them (the
pairs).

For a look at the machine while it runs: `$0345-$0346` count the frames,
`$0347` holds the MCP's complaints (0: none), `$035C-$035D` the last
list's pairs, `$036C-$036D` the longest frame's work in ticks of the CIA's
clock, `$037E` the links torn so far, `$037F` whether the hand holds
something, `$0380-$039F` the ticks of each part of a frame, added up.
Writing a number of frames to `$0370-$0371` stops the demo when that many
are done and copies the state to `$54000`; `$0373` with bit 7 set is the
input. [`particles.asm`](particles.asm)'s head has the rest.

## Not tested

- **From its disk on the MEGA65.** There the program and its two files
  went into the memory over the monitor's link (`run.py board`); the disk
  and its loader ran in Xemu only.
- **A hand at the machine:** a real joystick, the cursor keys and W A S D
  held down (the keyboard's matrix, read as ROOM reads it), SPACE and
  RETURN on the MEGA65. Xemu's joystick, typed keys and the byte at
  `$0373` were used, in Xemu; on the MEGA65 only ESC.
- **PAL on the MEGA65.**
- **The MCP's own time inside the demo:** the iterations are done before
  the drawing is, so the frame's marks do not show them. The 5.6 ms are
  the model's clocks (which the board kept to 0.1% for `mcp4`'s scene:
  `MCP4.md`, "On the board").
- **A full list and an empty one** in this version. The first version ran
  each once against the host (room for 256 pairs only; a bound of 0) and
  matched; the code for them is unchanged, and the demo as it is meets
  neither.

One step is one frame in both video modes, with the same numbers, so in
PAL everything moves at five sixths of NTSC's pace. In NTSC the longest
frame leaves 2.3 ms of the refresh.

## Files

| | |
|---|---|
| `particles.py` | the scene, the three programs (the physics come from `../../mcp4/particles.py`), the tables, the picture behind; `Host`: the demo on the host, the MCP as the model with clocks and the 45GS02's part as the 45GS02 does it (`--count 1830` prints what the search does, `--preview 360 640` draws frames) |
| `particles.asm` | the MEGA65's side: the frame, the search, the links, the drawing, the input |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu: the comparison with the host's run, the timing, the input; `board`: the comparison and the timing on a MEGA65 (it loads no core and writes nothing to the SD card) |

# SMOKE - MCP-4's second program on the MEGA65

![The plume, in Xemu](smoke.png)

Smoke on a grid of numbers: Stam's "stable fluids" on 64 x 64 cells of
four FP32 (the velocity's two parts, the smoke, and a word for the
pressure), in the M65-MCP's state memory. Two buffers of cells are its
128 KB to the last byte. A source blows smoke upward and sways; the
joystick moves it, and fire is a puff. The picture is the MCP's own: the
smoke at twice the size, blended, 124 x 124 bytes, which the DMA enlarges
to 186 x 186 pixels of the screen.

The fluid is MCP-4's stage 0 workload ([`../../mcp4/smoke.py`](../../mcp4/smoke.py),
[`MCP4.md`](../../MCP4.md)): its four looped passes as they are, a PRUN
each. There the host played the CPU and wrote into the state as it
pleased. **Here the 45GS02 does the rest:** 42 commands a step through a
queue of 16, the source, the picture's way to the screen, and the pace.

| | Xemu, PAL | Xemu, NTSC | MEGA65 (R6), NTSC |
|---|---|---|---|
| **steps a second** | **25.1** | **29.8** | **29.9** |
| a step's work, on average / the longest | 29.63 / 29.64 ms | 29.63 / 29.64 ms | 29.68 / 29.65 ms |
| the model's clocks for the same commands | 29.62 ms | 29.62 ms | 29.62 ms |
| left until the bottom border the step waits for | 10.3 ms | 3.9 ms | 3.8 ms |
| **a step is** | **two refreshes, every step** | **two refreshes, every step** | **two refreshes, every step** |

In Xemu (the `mcp` branch with MCP-4, `-ram512`): each over 20 seconds of
the demo playing by itself, timed by CIA 2's timer. On the MEGA65 (an R6
with the MCP-4 core `memm 20261202.20`): the steps a second by a capture
card on the HDMI output, the longest step over 74 seconds in which
nothing touched the machine, the average over 20 seconds with two reads
over the monitor's link in them, which hold the CPU. The MCP reported no
dropped command, no bad opcode and no aborted program, in Xemu and on the
MEGA65.

**Where it stands (2026-12-03):** it runs in Xemu, from its disk, in PAL
and in NTSC, **and on a MEGA65 R6 in NTSC,** put into its memory over the
monitor's link (not from its disk there).

- **The state is right.** After 181, 300, 465, 601, 720 and 901 steps
  (the demo's own script: the source moved about, five puffs, once
  through and into the second round) the state memory, all 131,072 bytes
  of it, and the frame buffer's 64,000 are, byte for byte, what the
  host's run of the same steps has: the MCP's model, and the 45GS02's
  part done in Python as `smoke.asm` does it. In PAL and in NTSC.
- **On the MEGA65 it is the same state:** `run.py board` stops the demo
  there after the same six numbers of steps, and the state memory and the
  frame buffer are again the host's, byte for byte (two runs).
- **On the MEGA65's screen a step is two frames, and no frame is torn:**
  80 seconds of its HDMI picture, recorded at 60 frames a second with
  nothing touching the machine. Of the 3,900 frames with smoke in them
  every second one is new and the one after it the same; no frame shows
  part of a step. (The card repeats a frame every 5.18 s: the MEGA65
  sends 59.81 frames a second, so the demo does 29.9 steps.)
- **The fluid is still the fluid.** The host's run set beside the same
  steps in numpy (float32, `mcp4`'s `reference()`): the largest difference
  in the velocity and the smoke over 200 steps is 4.5 x 10^-6.
- **The times are the model's:** a step's work is the model's clocks to
  0.01 ms, and each pass to 0.03 ms ("What a step costs").
- **The joystick, the keys and leaving work in Xemu:** `run.py input`
  holds Xemu's joystick, sets the byte at `$0363`, types SPACE, presses
  fire and RUN/STOP, and reads the source's place and the smoke back.

## Running it

```
python3 -I src/mcp/demo/smoke/run.py build     # out/smoke.d81
python3 -I src/mcp/demo/smoke/run.py           # the same, then in Xemu: the comparison and the timing
python3 -I src/mcp/demo/smoke/run.py input     # the same, then the joystick and the keys tried in Xemu
python3 -I src/mcp/demo/smoke/run.py board     # the comparison and the timing on a MEGA65 at READY with MCP-4
python3 -I src/mcp/demo/smoke/run.py show      # onto that MEGA65 the same way, and left running
```

- **On a MEGA65** with a 512 KB core that has MCP-4 (MVER 4): copy
  `out/smoke.d81` to the SD card, then `MOUNT "SMOKE.D81"` and `BOOT`. It
  overwrites what MEMM has in the extended memory. On a core without the
  extended memory, without the MCP or with an older one, the demo says so
  and ends. (That way, from the disk, is not tried on a MEGA65 yet:
  `board` and `show` put the demo into the memory over the monitor's link
  instead, with no disk and nothing written to the SD card.)
- **In Xemu:** `xmega65 -ram512 -8 src/mcp/demo/smoke/out/smoke.d81` with
  a build of the `mcp` branch that has MCP-4 (the pre-release
  `mcp-20261202-215056` or later). `XEMU=` names the binary for `run.py`,
  `XEMU_ARGS="-videostd 1"` makes it NTSC.
- **The source:** the joystick in port 2, the cursor keys, or W A S D,
  a cell a step. Held left or right it also blows that way.
- **A puff:** fire or SPACE. For one step the source is a block of 10 x 6
  cells for its 6 x 2, and five times as fast.
- Left alone for 300 steps (ten seconds in NTSC, twelve in PAL) the demo
  plays by itself. ESC or RUN/STOP leaves it for BASIC 65, and `BOOT`
  starts it again.
- **`SMOKE_N=32`** before `run.py` builds the small grid ("The small
  grid").

Needs ACME, m65rs (MEGA65 Studio), and for the programs and the host's
run what `mcp4/` needs: `src/mcp/sim/fetch.sh` run once, a C compiler,
numpy.

## How a step is made

Six programs, 213 of the program memory's 512 entries
([`smoke.py`](smoke.py)). Each is one PRUN of one pass: the loops are
inside.

| Program | Entries | What it does |
|---|---|---|
| src | 9 | **new:** a block of cells (C0 wide, C1 high, from the cell P2 points at) gets F13, F14, F15 as its velocity and smoke |
| adv | 62 | `mcp4`'s `g_adv`: the advection, the speed under a cell a step, from the state into the other buffer |
| div | 25 | `g_div`: the new velocity's divergence, into the old state, which is scratch from here on |
| jac | 56 | `g_jac`: ten Jacobi sweeps of the pressure, there |
| grad | 29 | `g_grad`: the pressure's slope off the new velocity |
| tall | 32 | **new:** the picture. `mcp4`'s `big` turned by a quarter: its six loads from three rows of cells, its sums as they are, its pixels by columns ("The picture") |

The state is in one buffer and the step makes the next state in the
other, so the two swap every step. A table has all of a step's pointers
for both cases (19 words each).

A step ([`smoke.asm`](smoke.asm)), from the first line of the bottom
border:

1. **The input** moves the source. Its block's first cell becomes a
   pointer (a table of the rows, an addition).
2. **The source and the advection are queued:** 13 commands. Two numbers
   for the wind (the sway from a table of 64 steps, and what the stick
   asks for, added by the MCP), the rise, the smoke, two counts, P2 and a
   PRUN; then two counts, P1, P4 and the advection's PRUN.
3. **Meanwhile the DMA brings the last step's picture to the screen**
   (3.5 ms). It is in the buffer the advection is writing just now
   ("The picture" says why that is safe).
4. **The divergence and all the sweeps are queued** behind the advection:
   13 commands.
5. **The pressure's slope and the picture** are 16 more, and the queue
   holds 16. The CPU waits until 13 fit (MQLEN at 3 or less: the
   advection and the divergence are done then), queues them, waits for
   room for the last three, and queues those.
6. **The CPU waits for the unit,** and then for the next bottom border.

**The queue** is the only thing the order has to mind
([`REFERENCE.md`](../../REFERENCE.md) 15.6): before each group of commands
the CPU waits until the group fits, by MQLEN. Nothing is written through
the window while the demo runs, so nothing ever needs the unit idle: the
source is a program like the rest. Waiting for the unit after every pass
instead (`$0364` not 0) makes a step 0.03 ms longer.

## The pace

**A step every second frame:** 25 a second in PAL, 30 in NTSC.

- A step's work is 29.6 ms, more than a refresh in either mode and less
  than two. The step begins at the bottom border, and when it is done the
  CPU waits for the next one: that is the second after it began. Nothing
  counts frames.
- **In NTSC there are 3.9 ms to spare,** in PAL 10.3 ms. A step that ran
  over would take three frames. None does: the longest step from border
  to border is the average's, 33.52 ms in NTSC and 39.90 in PAL, and Xemu
  run for 1,200 video frames (m65rs's `frames`) did 602 steps in either
  mode.
- **On the MEGA65, in NTSC, 3.8 ms are left.** The longest step's work
  in 74 seconds with nothing touching the machine was 29.65 ms, and the
  recorded picture has every step for two frames.
- **The script counts steps, not frames,** so a run is the same every
  time and in both video modes. In PAL the smoke moves at five sixths of
  NTSC's pace.
- Not chosen: a part of a step a frame (the same 30 steps a second, with
  more to keep track of), and running free at 33.7 steps a second, which
  would show some steps for one refresh and some for two.
- **The same code does a step a frame when a step is short enough:** the
  small grid.

## The ring of cells

The outermost cells stand still: no velocity, no smoke, no pressure.
`mcp4`'s host cleared them every step, in both buffers, because its two
pictures wrote over them (a byte into every cell's fourth word, and the
blended picture across the first sixteen rows of a buffer).

**Here nothing clears them, and nothing has to.**

- The passes write inner cells only. That was so already.
- The byte-a-cell picture (`mcp4`'s `pic`) is not made: the blended one
  reads the smoke itself.
- **The blended picture goes into inner cells only.** Eight of its
  columns are 8 x 124 bytes, and the 62 inner cells of a row of cells are
  62 x 16: the same 992. So a row of cells holds eight columns with its
  first and last cell untouched, and the picture fits into sixteen rows
  of cells with no ring in them.
- What the picture leaves in the inner cells is never read: the next
  advection writes the three words it owns before anything reads them,
  and the fourth is written by the divergence a step later.
- So the rings are cleared once, with all of the state memory, when the
  demo starts (64 DMA fills of 2 KB through the window: 3.3 ms).
  `smoke.py --check` finds them zero after every step of the host's run,
  and the state memory compared at the stops has them.

**What clearing them every step would cost** was tried (`SMOKE_RING=1`
builds it: both buffers' rings through the window, 252 DMA jobs, 8 KB):
**0.39 ms a step** of the CPU's time, in Xemu, with the unit idle
meanwhile, so the step's work was 30.02 ms for 29.63. The state stayed
identical.

## The picture

**By columns.** The screen's frame buffer is columns of cards
([`../show/show.inc`](../show/show.inc)): the pixel below one is 8 bytes
on, the pixel beside it mostly somewhere else. So the MCP writes the
picture by columns, 124 bytes each, and one DMA job is one pixel column
of the screen: its source a column of the picture, its destination moving
on by 8.

**Enlarged by the DMA's fraction.** A job's source moves on by 171/256 of
a byte for every byte copied, so three pixels of the screen are two of
the picture: a cell is 3 x 3 pixels, its own value twice and the blend
with its neighbour once. Across, the same: two jobs read one column, the
next job the next. 186 jobs and 8 that set the window's bank, 34,596
bytes.

**It costs 3.5 ms,** not the 0.8 ms that `MCP4.md` reckons for 128 x 128
bytes at two clocks a byte. A byte out of the window takes the DMA four
of the CPU's clocks, not two (all 128 KB copied out at a stop: 13.05 ms,
4.03 clocks a byte), and here every byte is read 2.25 times (one and a
half each way).
A job's own cost is about 20 clocks.

**Where it is, and why the DMA can read it while the MCP works.** The
picture of a step goes into the buffer that is dead by then, as `MCP4.md`
says it must at 64 x 64. That buffer is the next step's destination. So
the picture sits at its end, in rows 46 to 61 of the 64, and the DMA
starts as soon as the next advection is queued: it has the last column
out after 3.6 ms, and the advection, which goes through the rows from the
top, reaches row 46 after 5.3 ms and row 61 after 7.1.

**It is on the screen before the beam is.** The DMA starts in the bottom
border's first line (raster 251) and is done 3.6 ms later; the picture's
first line (raster 58) is 7.6 ms away in PAL and 4.4 ms in NTSC. So one
frame buffer is enough: by this reckoning, and on the MEGA65 in NTSC,
where the margin is the small one, by what its HDMI output shows: no torn
frame in 3,900. The DMA's time there is 3.55 ms.

**One step behind:** the picture shown is of the state before the step
that is running.

## What a step costs

With the CPU waiting for the unit after every pass (`$0364` set), timed
by CIA 2's timer, in Xemu (PAL and NTSC give the same figures to
0.001 ms) and on the MEGA65 (NTSC):

| | Xemu, ms | MEGA65, ms | The model's clocks, ms |
|---|---|---|---|
| the input, the source and the advection queued | 0.07 | 0.07 | (the source's program: 0.002) |
| the advection | 7.34 | 7.37 | 7.37 |
| the divergence | 1.48 | 1.48 | 1.47 |
| ten Jacobi sweeps | 17.56 | 17.57 | 17.59 |
| the pressure's slope | 1.39 | 1.39 | 1.38 |
| the picture | 1.82 | 1.82 | 1.81 |
| **a step's work** | **29.66** (as the demo runs: **29.63**) | **29.69** (as the demo runs: **29.65**) | **29.62** |
| of it, without the picture | | | 27.81: stage 0's 27.9 |

- **The MEGA65's times are Xemu's to 0.04 ms.** A second run there had
  7.34 for the advection and 17.60 for the sweeps, the same sum: the line
  the CIAs' clock stands still for (below) fell into the other pass. The
  state memory through the window costs the same too: 3.34 ms to clear
  it, 13.05 ms to copy it out.

- **The CPU's own share is next to nothing:** 0.07 ms of instructions
  before the advection runs, and the commands of the other passes. The
  DMA's 3.5 ms are inside the advection's 7.3.
- **The step is the MCP's,** and of it the solver's: 59%.
- The CIAs' clock stands still for a raster line every video frame
  ([`ISSUES.md`](../../ISSUES.md)), in Xemu as on the board: a step's
  work spans one or two of those, so its figures are 0.03 to 0.06 ms
  short. The steps a second are by that clock too; what is sure is that
  a step is two refreshes.

## The small grid

`SMOKE_N=32 python3 -I src/mcp/demo/smoke/run.py` builds 32 x 32 cells:
the same programs with other numbers, a picture of 60 x 60 bytes, a cell
6 x 6 pixels (360 DMA jobs: the fraction does not hold over a whole
column).

| | Xemu, PAL | Xemu, NTSC |
|---|---|---|
| steps a second | 50.2: **a step a frame** | 59.9: **a step a frame** |
| a step's work | 8.76 ms | 8.76 ms |
| the model's clocks | 6.95 ms | 6.95 ms |

- Six stops in each mode (between 437 and 1,193 steps) byte-identical to
  the host's run: the state memory and the frame buffer.
- **The picture's way to the screen is longer than the advection here**
  (3.5 ms against 1.7), so the step waits for the DMA, and the picture
  cannot sit in the buffer the advection writes. It has a place of its
  own behind the two buffers, which are a quarter of the memory at this
  size.

## What the memory holds

| | |
|---|---|
| `$02001-$04FFF` | the program, its DMA lists (5 KB for the picture), the six MCP programs |
| `$0C000` | the screen RAM |
| `$40000-$5FFFF` | at a stop: the state memory, all of it |
| `$60000` | the frame buffer: the 512 KB core's extended memory |
| `$70000` | the screen around the picture (`SMOKE.BG`), as loaded |

The MCP: 213 program entries; the state memory's words 0-16,383 and
16,384-32,767, the two buffers; a cell is 16 bytes, u, v, the smoke and
the pressure's word. The picture is in the buffer that does not hold the
state, from row 46's second cell.

For a look at the machine while it runs: `$0345-$0346` count the steps,
`$0347` holds the MCP's complaints (0: none), `$035A-$035B` the last
step's work in ticks of the CIA's clock and `$035C-$035D` the longest,
`$0365-$0366` the source's cell, `$0370-$038F` the ticks of each part of a
step, added up. Writing a number of steps to `$0360-$0361` stops the demo
when that many are done and copies the state memory to `$40000`; `$0363`
with bit 7 set is the input; `$0364` not 0 makes the CPU wait after every
pass. [`smoke.asm`](smoke.asm)'s head has the rest.

On a MEGA65 a read or a write over the monitor's link holds the CPU for
part of a frame. The step it falls into is long (42 ms was seen, three
refreshes), and `$035C` has that from then on: `run.py board` clears it
while the demo stands at a stop and then leaves the machine alone for 20
seconds.

## Not tested

- **On the MEGA65: from its disk, in PAL, and with a hand at it.** It ran
  on an R6 in NTSC, put into the memory over the monitor's link. Not
  tried there: `MOUNT` and `BOOT` from the SD card (the disk's loader, and
  `BOOT` again after leaving), PAL, a joystick, a key other than ESC.
- **Whether the picture tears in PAL.** There it is reckoned from the
  times above (the margin is the wider one), not seen: Xemu's screenshots
  are of whole frames.
- **A hand at the machine:** a real joystick, the cursor keys and W A S D
  held down (the keyboard's matrix, read as PARTICLES reads it). Xemu's
  joystick, SPACE typed, fire and the byte at `$0363` were used.
- **The small grid's input,** and the small grid on the MEGA65.
- **Leaving with ESC:** on the MEGA65 through the virtual keyboard's
  register (`$D615`), which left it at BASIC's READY every time; in Xemu
  with RUN/STOP typed (the same branch).
- **Other numbers of sweeps,** and the advection at any speed (`mcp4`'s
  `advect`, with PIDX): the demo uses neither.

## Files

| | |
|---|---|
| `smoke.py` | the two new programs and the table of pointers (the fluid's programs come from `../../mcp4/smoke.py`), the DMA jobs for the picture, the screen around it; `Host`: the demo on the host, the MCP as the model with clocks and the 45GS02's part as `smoke.asm` does it (`--check 200` sets it beside numpy, `--count 720` prints the model's clocks, `--preview 190 420` draws the screen after those steps) |
| `smoke.asm` | the MEGA65's side: the step, the queue, the picture to the screen, the input |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu: the comparison with the host's run, the timing, the input; `board`: the same on a MEGA65 (it loads no core and writes nothing to the SD card) |

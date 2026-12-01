# SNOWFLAKE - an ice crystal grown by the M65-MCP

![A crystal after 824 steps](snowflake.png)

A snow crystal grows on the screen from one cell of ice: six arms, side
branches, the vapour around it thinning where the ice takes it. Each
crystal has its own two numbers, picked at random, and its own shape; when
an arm reaches the edge of the picture the next one starts.

It is Reiter's model (C. Reiter, "A local cellular model for snow crystal
growth", 2005) on a hexagonal grid of 128 x 128 cells. A cell holds a
number, FP32: the water there, ice at 1 or more.

- A cell that is ice or touches ice is *receptive*: it keeps its water and
  gains `gamma` a step.
- The water of every other cell diffuses to its six neighbours.
- Around the hexagon the cells stay at `beta`, the vapour the crystal
  grows in.

**The 512 KB core's extended memory is the model's memory, all of it:**
two grids of 128 x 128 FP32, 64 KB each, at `$60000` and `$70000`. **The
MCP does every sum of it**: two sweeps of the grid a step, and a third
that turns the water into colours.

| | |
|---|---|
| a step | 77.8 ms: 12.9 steps a second |
| the MCP's passes a step | 4,096 of eight cells for the growth, 680 for the picture |
| a crystal | 180 to 1,800 steps by its `beta`: a quarter of a minute to two and a half |
| crystals | 36 values of `beta` (0.35 to 0.70) x 8 of `gamma` (0.0001 to 0.008) |

Measured in Xemu (the `mcp` branch with `-ram512`), PAL and NTSC alike.

**Where it stands (2026-12-01):** it runs in Xemu from its disk. Two
crystals grown there (`beta` 0.60, `gamma` 0.001 in PAL; 0.45, 0.003 in
NTSC) were done after 315 and 824 steps, exactly the steps the model
takes on the host with those numbers; the MCP reported no dropped command
and no aborted program. On a MEGA65 R6 (the 512 KB core loaded over JTAG,
NTSC) a crystal with `beta` 0.60, `gamma` 0.001 was done after 357 steps,
the model's 357, at 77.8 ms a step as in Xemu, the picture on HDMI as it
should be. Not tried on the machine: PAL.

![Growing](growing.png)

## Running it

```
python3 -I src/mcp/demo/snowflake/run.py build     # out/snowflake.d81
python3 src/mcp/demo/snowflake/run.py              # the same, then one crystal in Xemu
python3 src/mcp/demo/snowflake/run.py xemu 0.45 0.003   # this crystal
```

On a MEGA65 with the 512 KB core: copy `out/snowflake.d81` to the SD
card, `MOUNT "SNOWFLAKE.D81"`, `BOOT`. The line at the top shows the
crystal's `beta` and `gamma` and counts the steps. A key starts the next
crystal at once. ESC or RUN/STOP leaves it for BASIC 65, and `BOOT` starts it again.
It overwrites what MEMM has in the extended memory.

`run.py` grows one crystal in Xemu, prints the time a step takes, and
compares the crystal's steps with the model's on the host (it needs numpy
for that, so it is run without `-I` where numpy is a user's package).

## A step

The grid is too large for the MCP's own memories, so it goes through them
in batches of eight rows, 1,024 cells, sixteen to a sweep.

1. **P1, from S to E.** A cell and its six neighbours: is there ice among
   them? Its result E is the cell's water if not, and minus (the water
   plus `gamma`) if so. One number then tells the next sweep both what
   diffuses, max(E, 0), and what stays.
2. **P3, from E to S.** The cell's new water: what stays, plus a twelfth
   of its six neighbours' diffusing water (alpha is 1). Written back
   inside the hexagon only, so the cells around it stay at `beta`.
3. **P4, S to colours.** A byte a cell: 16 + 112 x the water, so vapour is
   16 to 127 and ice 128 on. The palette's ice is in bands, which show as
   the growth's rings.
4. **The picture.** A cell is two pixels wide, and each row of cells is a
   pixel further right than the one above: the hexagonal grid as it is.

How the programs get by with the MCP's means:

- **A record is three numbers** (three FP32, 12 bytes), but a cell has six
  neighbours. A program walks along a row and keeps what it has seen in
  registers, so each cell needs only the three numbers that are new: the
  cell above right, the cell to the right, the cell below.
- **The programs are unrolled eight cells to a pass**, each cell's result
  stored four bytes further into the entry. An entry of the result buffer
  is then eight FP32 in a row, and the buffer is a piece of the grid's
  memory as it stands: the results go back with plain DMA copies, 2 KB
  at a time.
- **All the moving is DMA lists**, 73 for a step's three sweeps and one
  that draws the picture, made by `snowflake.py`. A batch's records are gathered a byte
  lane at a time (a source step of 4, a destination step of 12), while
  the MCP still works on the batch before. The picture's list is 1,500
  jobs: for each screen line eight, one for the pixels at each place in a
  character (every fourth cell to every character, steps of 4 and 64).
- The CPU starts lists and programs, counts the steps and looks at one
  byte to see whether the crystal is done.

## What the memory holds

| | |
|---|---|
| `$02001-$06FFF` | the program, the MCP's three programs (406 entries), the growth's DMA lists |
| `$10000` | a byte a cell: its colour |
| `$18000` | a batch's records, gathered |
| `$40000` | the frame buffer |
| `$50000` | the lists that draw the picture, for PAL and for NTSC (`SNOWFLAKE.LST`) |
| `$60000` | **S: the water, 128 x 128 FP32** |
| `$70000` | **E: a step's first half, 128 x 128 FP32** |

## Checking it without a MEGA65

`snowflake.py --check 40` runs the three programs and every list of a
step on the host, with an interpreter of the MCP's commands and one of
the DMA's jobs, and compares the grid after each step with the model
written out directly. `--preview 420 0.6 0.0001` draws a crystal after
that many steps through the same lists.

## Files

| | |
|---|---|
| `snowflake.py` | the model, the programs, the lists, the palette; the host's check and preview |
| `snowflake.asm` | the MEGA65's side |
| `autoboot.bas` | the disk's loader: the picture's lists into bank 5, then the program |
| `run.py` | builds, and grows a crystal in Xemu |

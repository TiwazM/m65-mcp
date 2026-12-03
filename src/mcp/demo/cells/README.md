# CELLS - the M65-MCP's cell unit on the MEGA65

Sand, water, oil, wood, fire and smoke on 160 x 100 cells, a byte a cell
in the M65-MCP's state memory. The MCP's cell unit steps them
([`REFERENCE.md`](../../REFERENCE.md), 16; how it came to be:
[`MCP4.md`](../../MCP4.md), "Stage 3"): one command, `CSTEP`, is two
steps of the whole grid. What the materials do is a table of 32,768
rules and eight records that the program loads; the 45GS02 moves a
brush, writes its cells, and brings the grid to the screen.

It needs a core with MCP-4's cell unit and 512 KB of chip RAM: **release
v1.5** (v1.2 and earlier have neither the unit nor MCP-4), or Xemu,
whose `mcp` branch has the unit from commit f51840c8 on. What is said
below of a MEGA65 was seen on the trial core of 2026-12-03, loaded over
JTAG, which v1.5's core follows.

| | Xemu, PAL | Xemu, NTSC | MEGA65 R6, NTSC |
|---|---|---|---|
| frames a second | 49.7 | 59.3 | 59.4 |
| a frame's work, the last / the longest | 7.27 / 7.31 ms | 7.27 / 7.31 ms | 7.27 / 7.31 ms |
| of that, two steps of the cells (the model's clocks) | 0.394 ms | 0.394 ms | 0.394 ms |

(Frames a second by the host's clock over 1,000 or 1,200 frames. The
longest frame over a whole run on the R6, the scene's start among them:
8.31 ms.)

**Where it stands (2026-12-03):** it runs in Xemu from its disk, in PAL
and NTSC, and on a MEGA65 R6 in NTSC, put into its memory over the
monitor's link.

- **The state is right.** After seven numbers of frames (up to 1,800:
  the fire in the oil, up the post and through the tank's floor, the
  water down; the script's wooden beam set alight, water poured on it,
  sand, oil; the scene's second time) the grid's 20,480 bytes and the
  frame buffer's 64,000 are, byte for byte, what the host's run of the
  same frames has: the MCP's model, and the 45GS02's part done in Python
  ([`cells.py`](cells.py)'s `Host`). In Xemu and on the R6.
- **The MCP reported** no dropped command, no bad opcode, no aborted
  program.

## Running it

```
python3 src/mcp/demo/cells/run.py build     # out/cells.d81
python3 src/mcp/demo/cells/run.py           # in Xemu ($XEMU: its mcp branch, f51840c8 or later), against the host
python3 src/mcp/demo/cells/run.py board     # the same on a MEGA65 at READY with the cell unit
python3 src/mcp/demo/cells/run.py show      # onto the MEGA65 and left running
```

On a MEGA65 with such a core: copy `out/cells.d81` to the SD card,
`MOUNT "CELLS.D81"`, `BOOT`.

- **Joystick in port 2, or the cursor keys:** the brush.
- **Fire, or SPACE:** paints three cells square.
- **1 to 8:** what it paints: nothing, stone, sand, water, oil, wood,
  fire, smoke. The brush's frame has that colour.
- **R:** the scene again. **ESC or RUN/STOP:** back to BASIC 65.
- Left alone for ten seconds it plays by itself: it builds a wooden
  beam, sets it alight, pours water and sand, and starts over.

## How it works

- **The grid is in the state memory by columns:** a line of the cell
  unit's region is a column of the picture, 128 bytes on from the last
  (100 cells and 28 unused). So 16 columns are one 2 KB of the MCP's
  window, and the table of rules is written for columns
  (`cellunit.table(rule, by_columns=True)`).
- **A cell's byte is its colour.** Its low three bits are the material,
  its upper five the grain's own: sand's shade, wood's fuel, a fire's
  life, a smoke's thickness, water's warmth. The palette has all 256.
- **The picture is DMA:** a job is a column of pixels. It reads a
  column's 100 cells out of the window, each twice (its source moves on
  by half a byte), and writes 200 pixels a row apart. 320 jobs and ten
  that move the window: 64,000 bytes, about 7 ms. They go into the frame
  buffer that is not shown; at the bottom border the buffers change
  places.
- **The brush writes through the window** while the unit is idle, a byte
  a cell.
- **The table goes in by DMA** with its destination held: 131,072 bytes
  from where the disk's loader put them (`$40000`) to CTDATA.
- **The rules** are [`mcp4/cellworld.py`](../../mcp4/cellworld.py)'s in
  their keen form (`rule_keen`): wood chars in every step it shares a
  block with fire, and a flame that nothing feeds rises more slowly, so
  a beam lit at one end burns. With the plain rules a flame beside wood
  rose away before the wood caught.

A frame, from the bottom border: the input; the scene's own doings (sand
pours for ten seconds, a spark in the oil after half a second); the
brush's cells; `CSTEP`; the picture; the brush's frame. 7.3 ms, of which
the two steps are 0.4.

## Not in it, not tested

- **Particles.** The cell unit's `CIN` and `COUT` let a particle program
  read and write cells (`mcp4/cellworld.py` does it on the model). This
  demo has cells only.
- **From its disk on the MEGA65,** a real joystick and keys there, PAL
  there: the program and the table went into the memory over the
  monitor's link, and the input was the script's.
- **The frame buffer's tearing:** two buffers change places at the
  border, so there should be none; a movie off the HDMI output looks
  right, and no frame of it was checked.
- **Xemu's clocks** for the unit are the hardware's in simulation,
  clock for clock (its `vs_hardware.py`). On the R6 the unit's times
  were measured to a tick of the CIA's clock, which is 40 of the MCP's.

## Files

| | |
|---|---|
| `cells.py` | the data (the table, the scene, the palette, the script, the DMA jobs) and the same run on the host |
| `cells.asm` | the program |
| `run.py` | builds, and runs it in Xemu or on a MEGA65 against the host's run |
| `autoboot.bas` | the disk's loader: the table's two halves, then the program |

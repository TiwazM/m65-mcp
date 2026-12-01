# GLOBE - a snow globe whose snow the M65-MCP moves

![Just shaken](globe.png)

A glass globe with a fir tree and a snowman in it, and 1,280 snowflakes
that are particles: each has a place and a velocity, six FP32, and every
frame one pass of an MCP program moves it. The snow falls and settles on
the mound; a shake stirs it up, the water in the globe turns and spins
down, and the snow settles again.

| | PAL | NTSC |
|---|---|---|
| frames a second | 50.2 | 59.9 |
| the longest frame's work, with two shakes | 13.1 ms | 13.0 ms |
| a refresh | 19.97 ms | 16.68 ms |

Measured in Xemu (the `mcp` branch with `-ram512`). The MCP reported no
dropped command and no aborted program.

**Where it stands (2026-12-01):** it runs in Xemu from its disk. Keys
(a letter, cursor right, cursor up) and the joystick (left, down, fire)
were sent to it there, and each added to the turning and the turbulence
as it should, read back from F12-F15. On a MEGA65 R6 (the 512 KB core
loaded over JTAG, NTSC): 1,201 frames in 20.05 s, 59.89 a second, a
frame's work 12.4 to 12.9 ms after a shake, no complaint from the MCP,
the picture on HDMI as it should be. There it was shaken through the
byte at `$0370`: a real joystick and the keyboard have not been used.

## Running it

```
python3 -I src/mcp/demo/globe/run.py build     # out/globe.d81
python3 -I src/mcp/demo/globe/run.py           # the same, then in Xemu: screenshots and timing
```

On a MEGA65 with the 512 KB core: copy `out/globe.d81` to the SD card,
`MOUNT "GLOBE.D81"`, `BOOT`. Then shake it:

- **joystick in port 2:** left and right spin the water, up and down
  tumble it, fire does both
- **keys:** the cursor keys likewise, any other key both
- left alone for 12 seconds it shakes itself

ESC or RUN/STOP leaves it for BASIC 65, and `BOOT` starts it again. It overwrites what
MEMM has in the extended memory.

## The physics

One pass of the program (90 entries, [`globe.py`](globe.py)) for a flake:

1. **The water drags it.** The water turns as one body: its speed at the
   flake is the turning (a vector, in F12-F14) x the flake's place
   (`VCROSS`). The flake takes up a part of what it lacks of that speed.
2. **Gravity** pulls it down. With the drag that makes a steady fall.
3. **Turbulence** (F15) pushes it about: three numbers between -1/2 and
   1/2 made out of the flake's own place (a sum of its coordinates times
   large numbers, less its whole part: `FRINT`), times the turbulence. No
   two flakes get the same push, and a flake that moves gets another one
   next frame.
4. **It moves**, and stops at the snow on the ground (a mound: lower
   toward the glass) and at the glass, where it loses its speed toward
   the glass and a little more (`VNORM3`, behind a skip that only a flake
   outside takes).
5. **Its pixel and its depth**, for the CPU to draw.

The turning and the turbulence are the CPU's to set, and all it does to
them is four multiplications a frame, in the MCP: they die down. A shake
adds to them.

Where three registers are worked on alike, the program uses three single
commands, not a vector command: three additions overlap and take 7 clocks
together, a `VADD` takes 11 and nothing else starts meanwhile. That
brought the longest frame from 20 ms to 16 with the 1,536 flakes it had
then.

## Where the flakes are

A flake's state is 32 bytes, laid out as an entry of the MCP's result
buffer that is also the next frame's input:

| Bytes | |
|---|---|
| 0-11 | its place: x, y, z (FP32) |
| 12-13, 14-15 | its pixel's x and y |
| 16-27 | its velocity, a frame's |
| 28-29 | its depth, 1 near to 255 far |

Those are two records of 16 bytes for the vertex array: three FP32 and a
word the program does not read (VFMT `$09`). So the state goes round with
plain DMA copies: into the vertex array, and out of the result window
again, 2 KB at a time. It lives at `$50000`. The vertex array holds 512
flakes, so they go through in three batches, and while the MCP works on
one the CPU draws the one before.

| | |
|---|---|
| `$40000` | the picture (for PAL's pixels or NTSC's: the loader picks) |
| `$50000` | the flakes: 1,280 x 32 bytes |
| `$60000`, `$70000` | the two frame buffers: the 512 KB core's extended memory |

## Files

| | |
|---|---|
| `globe.py` | the program, the physics' numbers, the picture, the flakes as they start; `--preview 20 330` draws frames of a run on the host (the program through an interpreter) |
| `globe.asm` | the MEGA65's side |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu |

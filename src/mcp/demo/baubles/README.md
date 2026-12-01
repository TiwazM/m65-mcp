# BAUBLES - a ray tracer on the M65-MCP

![A frame in Xemu](baubles.png)

Three mirrored Christmas baubles over a checkered floor of snow and red,
under a winter sky: the gold one bobs, the red and the green one bounce,
and the floor comes toward the eye. Shadows, the floor and the other balls
mirrored in each ball, the sun in them. Every pixel is traced, and the MCP
does all of it: a pixel is one pass of one program in its program memory.

It first traces the 32 frames of a loop where it can be watched: on the
screen, column by column, under a line that says `RAY TRACING FRAME 05 OF
32 - PLEASE WAIT`. Then it plays the loop back.

![Tracing](tracing.png)

| | PAL | NTSC |
|---|---|---|
| a 320 x 200 frame traced | 1.03 s | 1.03 s |
| a pixel | 16 µs, about 650 of the MCP's clocks | |
| the loop's 32 frames | 33 s | 33 s |
| played back | 25 frames a second | 30 |

Measured in Xemu (the `mcp` branch with `-ram512`), whose timing of the
MCP, the CPU, the DMA and the attic RAM is taken from a MEGA65 R6. The MCP
reported no dropped command and no aborted program.

**Where it stands (2026-12-01):** it runs in Xemu from its disk, and on a
MEGA65 R6 (the 512 KB core loaded over JTAG, NTSC): a frame traced in
1.034 s there (Xemu: 1.033), the loop played at 29.9 frames a second,
every frame 33.4 ms of the twelve looked at, no complaint from the MCP,
the picture on HDMI as it should be. The attic RAM's uneven reading does
not show: a copy fits its two refreshes. Not tried on the machine: PAL.

## Running it

```
python3 -I src/mcp/demo/baubles/run.py build     # out/baubles.d81
python3 -I src/mcp/demo/baubles/run.py           # the same, then in Xemu: the times, two screenshots
```

On a MEGA65 with the 512 KB core: copy `out/baubles.d81` to the SD card,
`MOUNT "BAUBLES.D81"`, `BOOT`. While the loop plays, the keys 1, 2 and 3
show a frame for 2, 3 or 4 refreshes. ESC or RUN/STOP leaves it for BASIC 65, and `BOOT` starts it again.
It overwrites what MEMM has in the extended memory.

## Where the pixels are

| | |
|---|---|
| `$60000`, `$70000` | the two frame buffers: the 512 KB core's extended memory. Tracing draws into the one on the screen; playing copies into the other and swaps |
| `$8000000` on | the loop: a frame every 64 KB of the attic RAM, 2 MB for the 32 |

A frame is 64,000 bytes, so the chip RAM could hold four of them at most:
the loop needs the attic RAM. A machine without it only traces, frame
after frame.

## How

The MCP's programs have no loops and no calls, only skips forward of at
most 15 commands. So the tracer is one long pass, 288 entries, of short
guarded blocks:

1. the ray through the pixel, normalised (`VNORM3`)
2. the three balls and the floor along it, the nearest kept. A ray that
   misses a ball gives the square root of a negative number, a NaN, and
   the compare that follows passes over it: no branch for a miss
3. on the floor: a second ray toward the light against the three balls
   (in shadow or not), the tile from the point's coordinates (`FRINT`),
   a fade into the haze by the distance
4. on a ball: the normal, the mirrored ray, and that ray against the
   balls and the floor again: the sky, a tile, another ball, or the sun
5. the colour as a palette index, dithered by one bit, stored with `VOUT`

The second ray is the same code for a shadow and for a mirror: only its
direction differs.

All sixteen registers are in use: three vectors (the ray's origin, its
direction, one to work in) and seven numbers, of which three are the
vectors' fourth components.

The CPU's part is small. Per frame it writes the balls' places and the
floor's into the program (32 constants). Per column it writes the column's x (one
constant), sets the top row's y and the dither, and issues one `PRUN` of a
pass a row. When the MCP is done, one chained DMA list copies the results
from the result window (a source step of 32) straight down the frame
buffer's column (a step of 8). A finished frame is one DMA copy into the
attic RAM, and a played one is one copy back.

The line at the top is ordinary text: the screen's characters below 256
are text, the frame buffer's are full colour, so one row of the screen RAM
is switched to letters while the tracing lasts.

The palette is made for the scene: a ramp for the sky, ramps for the
tiles lit and in shadow, and for each ball forty colours of what can be
seen in it. The program's result is a ramp and a place in it, not red,
green and blue.

## Files

| | |
|---|---|
| `baubles.py` | the scene, the program, the palette; and an interpreter of the program for the host, which draws `out/preview_<frame>.png` with the program itself (`--preview 0 5`, `--half`) |
| `baubles.asm` | the MEGA65's side |
| `run.py` | builds, and runs it in Xemu |

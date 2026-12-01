# ROOM - a Christmas living room to walk about in

![The room in Xemu](room.png)

A raycaster for the M65-MCP on the 512 KB core: a room with papered walls,
windows with snow falling outside, a door, a chimney breast with the fire
burning in it, a bookcase, a wooden floor with a rug, a beamed ceiling, a
fir tree with its lights, gifts, an armchair, a table, a nutcracker and a
chandelier. Walls, floor, ceiling and things are all textured, at 320 x 200
in 256 colours, a new frame every refresh: 50 a second in PAL, 60 in NTSC.
The joystick walks; left alone, the demo walks a round by itself. "Silent
Night" plays, the fire crackles from where it is, and the walker's steps
are heard.

![The round it walks by itself](round.png)

**The CPU works out nothing of the picture.** The MCP does all of the
arithmetic, and what its programs store in the result buffer are DMA jobs,
ready to run: the DMA draws every pixel. A frame is about 65,000 MCP
commands and about 500 to 1,000 DMA jobs that copy 70,000 to 130,000
bytes; the CPU's own part is the joystick, keeping the walker out of the
furniture, and starting the next thing.

**Where it stands (2026-12-01):** it runs in Xemu, from its disk, in PAL
and in NTSC, and on a MEGA65 R6 (the 512 KB core from a flash slot, NTSC,
the disk mounted from the SD card):

- **The picture is right.** At eight places in the room the frame buffer
  is, byte for byte, what `room.py`'s own interpreter of the programs and
  the DMA lists draws: in Xemu, and on the MEGA65.
- **A frame every refresh.** On the MEGA65 2,396 frames in 39.99 s, 59.92
  a second, over two rounds; a frame's work 8.4 to 13.2 ms where looked at
  (Xemu's longest of a round: 13.22). No complaint from the MCP.
- ESC leaves it there and `BOOT` starts it again.
- The joystick and the keys walk and turn there (Tiwaz tried both).

Not tried on the machine: PAL.

The sound came after that run, and ran there too: 1,799 frames in 30.03 s
(59.91 a second) with it; the tune at its pace (176.6 ms a step, 176.0
asked for with NTSC's clock) and on its notes; the fire's loudness on each
side as `room.py` works it out; the picture still the same byte for byte.
That is what the SIDs are told, measured from the demo's counters; and on
the MEGA65 it has been listened to and found good.

**The DMA's line mode.** The floor and the ceiling are drawn with the
DMA's line mode for the source, with scaling. Xemu's DMA did not have it
as the core does; for this demo its line mode was written again from the
core's VHDL (`gs4510.vhdl`, the states `DMAgicCopyRead` and
`DMAgicCopyWrite`): the major axis's direction, the scaling by the skip
rate, the row's offset on the minor axis, the slope's seventeenth bit.
The MEGA65 then agreed with that reading in every byte, and in time: the
floor and the ceiling take 2.82 ms there and 2.80 in Xemu, so a byte of
such a job costs a copy's two cycles. That change is in the Xemu `mcp`
branch (`targets/mega65/dma65.c`) since 2026-12-01: a build from before
draws the floor wrong.

## Running it

```
python3 -I src/mcp/demo/room/run.py build     # out/room.d81
python3 -I src/mcp/demo/room/run.py           # the same, then in Xemu: the comparison and the timing
```

- **On a MEGA65** with the 512 KB core: copy `out/room.d81` to the SD
  card, then `MOUNT "ROOM.D81"` and `BOOT`. The loader takes about ten
  seconds. It overwrites what MEMM has in the extended memory.
- **In Xemu:** `xmega65 -ram512 -8 src/mcp/demo/room/out/room.d81`, with a
  build that has the line mode (above). `run.py` does that without a
  window. `XEMU_ARGS="-videostd 1"` for NTSC.
- **The keys:** the joystick in port 2, the cursor keys, or W A S D: forward,
  back, turn left, turn right. Fifteen seconds after the last of them the
  demo walks its round again. ESC or RUN/STOP leaves it for BASIC 65, and
  `BOOT` starts it again.

On a core without the extended memory, or without the MCP, the demo says
so and ends.

Needs ACME, Python 3 with numpy (for the pictures) and m65rs (MEGA65
Studio).

## How a frame is made

Five programs, 510 of the program memory's 512 entries ([`room.py`](room.py)
has them):

| Program | A pass | Passes a frame |
|---|---|---|
| frame (130 entries) | the sine and cosine of the view's angle (two Taylor series on half the angle, then the double-angle formulas), and from them every number the other programs need this frame; the walk the joystick asks for, as two fixed-point numbers for the CPU; how loud the fire is on the right and on the left | 1 |
| rows (74) | a screen row of the floor, or of the ceiling: where its line through the floor's picture starts, how fast it goes along it, how much it slants; **the DMA job that copies the row** | 166 |
| columns (180) | a screen column: its ray against the room's four walls and the two boxes in it (the chimney breast, the bookcase), the nearest hit, which wall and where on it, which texture, how tall on the screen; **the job that copies that column of the texture**, stretched | 320 |
| things (102) | a thing: where on the screen, how wide and how tall, how far | 7 |
| thing (24) | a screen column of a thing: **its job**, if no wall is nearer there | up to 497 |

The programs have no loops and no table look-ups; what they have is exact
arithmetic and a result buffer of 32-byte entries. So:

- **An entry is a job.** The result buffer's entries are laid out as
  enhanced DMA jobs of exactly 32 bytes: option bytes, padded with an
  option that does nothing, then the job's twelve bytes. The bytes that
  never change (the option numbers, the padding) are written into all
  1,024 entries once, when the demo starts, by a little program that is
  then overwritten. A pass writes the others: the count, the two
  addresses, the source's step, and for a row the slope's start.
- **Bytes out of floats.** A store writes 16 bits, at an even place. An
  address is three bytes; a step is two bytes with an option number
  between them. The entries are laid out so that every pair of bytes a
  store writes is one number: the address divided by 256 gives its upper
  two bytes as an integer and its lowest as a fraction; a step's high byte
  shares its pair with the padding byte after it. The MCP rounds toward
  minus infinity here, so a store is a floor. The two bank bytes, which
  depend only on which frame buffer is drawn into, a DMA fill with a step
  of 32 puts into the copied list.
- **The lists.** After a program has run, a DMA list copies its entries out
  of the result window into bank 1, where a header (a job that copies one
  byte nowhere, for the options it carries) stands before them and a last
  job after them. Then that list is run: the floor's rows and the
  ceiling's; the walls' columns; the things' columns.
- **Numbers into programs.** What the frame program works out, a DMA list
  writes into the other programs as constants (through MPPTR and MPLOAD,
  from the result window). There are eight such lists, one for each
  eighth of a turn the view can be in: which way a row's line goes through
  the floor's picture, and along which of its axes it is longer, decides
  which numbers go where, and that the MCP cannot branch on cheaply.
- **Nothing waits for nothing.** The columns' program (the longest, about
  1.3 ms) runs while the DMA draws the floor and the ceiling.

### The floor and the ceiling

A screen row of the floor is a straight line through the floor's picture:
it starts where the leftmost column's ray meets the floor at that row's
distance, and goes on by the same step for every pixel. The MEGA65's DMA
can copy along such a line: its line mode, for the source, takes a slope
and walks a slanted line through a picture laid out in 8 x 8 cards; with
scaling, its skip rate (16 bits of a fraction) says how often the line's
longer axis moves on. So a row is one job, 320 bytes and a few more.

The floor's picture is the whole floor, 240 x 160 texels for a room of 6 by
4: the boards, the rug, the stone before the fire, and baked into it the
light of the fire and of the chandelier and the shadows of what stands on
it. The ceiling's is half that in each direction. Both are stored as the
frame buffer is: columns of cards, so that the row below is 8 bytes on and
only the step to the next column of cards needs the DMA's offset.

Two things about that mode decided the rest:

- The line's longer axis moves by one texel at most a pixel. A room 6 by 4,
  at 36 texels a unit, keeps every visible row's step below that.
- Where the first texel ends cannot be set: the mode starts counting when
  the job starts. So a row's job starts up to 16 pixels to the left of the
  screen, by just as many as bring the count into step with the row's own
  start. Each frame buffer has two columns of characters before it for
  that: it is why the frame buffers are at `$50000` and `$70000` with
  nothing above `$4F380` and `$6F380`.

### The walls

A ray against an axis-parallel wall is a division; against a box it is two
pairs of them, and the ray is inside the box between the later entry and
the earlier exit. FMIN and FMAX do that without a branch, and a parallel
ray's infinities fall out right. The distances are measured along the view,
not along the ray, so there is no fish-eye to take out. A wall's texture
is 64 x 64, stored by columns: a column on the screen is one copy with a
fractional source step and a destination step of 8.

The source's step has 8 bits of fraction, which is not much when a wall is
near: a texture's rows would drift by a texel over the screen's height,
and differently in each column. So the program rounds the step as the DMA
will have it and places the texture's middle at the screen's middle with
that step; and the first texel's fraction goes into the job as well
(option `$91`). Very near a wall the wainscot's edge still shows a pixel's
ripple.

Which texture a wall shows is a chain of compares in the columns' program:
the wall's cell (its face's number plus how far along it) against the
handful of cells that are not plain wallpaper.

### The things

Flat pictures that face the eye, 64 x 64 with a see-through colour. The
things program gives each one's place on the screen; the CPU sorts them by
distance (there are seven) and for each, far to near, loads its eight
numbers into F4-F11 (one DMA job from the result window) and runs a pass
for each of its screen columns. A pass reads the wall's distance in that
column (the columns' program stored it in its job's two unused bytes, and
a DMA job with a source step of 32 collects them into the records) and
finishes its entry only if the thing is nearer: an entry not finished is
overwritten by the next. So the jobs that come out are the visible columns
only, in drawing order.

There are entries for 497 such columns a frame. If the things want more
(under the chandelier, say), the farthest goes without.

## What the memory holds

| | |
|---|---|
| `$02001-$07FFF` | the program; the DMA lists that move things about (about 12 KB of them), the palette and its animation (bank 0) |
| `$0C000`, `$0C800` | two screen RAMs |
| `$10000-$18BFF` | the frame's job lists, as copied from the result buffer: rows, columns, things |
| `$40000` | the floor's picture, the ceiling's, three 64 x 64 pictures (`ROOM.A`) |
| `$4F380`, `$6F380` | the guard columns before the frame buffers |
| `$50000`, `$70000` | **the two frame buffers** (the first also takes the programs and their records from the disk, before the first frame) |
| `$60000` | fifteen 64 x 64 pictures: the wall textures and the things (`ROOM.B`) |

The MCP: 510 program entries; a vertex array of 8.6 KB (a record a thing,
a column and a row, and the things' column records); all 1,024 entries of
the result buffer.

## A frame's time

In Xemu the last frame of a round; on the MEGA65 the view the round starts
with (the tree, the gifts and the chandelier in it: 212 columns of things):

| | Xemu, PAL | Xemu, NTSC | MEGA65, NTSC |
|---|---|---|---|
| the joystick, the frame program, its numbers into the others | 0.07 ms | 0.07 ms | 0.07 ms |
| the rows' program, for the floor and for the ceiling | 1.04 | 1.01 | 1.04 |
| their jobs copied out; the columns started | 0.54 | 0.54 | 0.51 |
| floor and ceiling drawn | 2.76 | 2.80 | 2.82 |
| waiting for the columns | 0.54 | 0.45 | 0.46 |
| their jobs copied out; the walls drawn | 4.64 | 3.66 | 2.40 |
| the things | 0.02 | 4.69 | 1.78 |
| the longest frame of the round | 11.61 | 13.22 | 13.2 (of 22 looked at) |
| a refresh | 19.97 | 16.68 | 16.68 |

The walls and the things take what they cover: a wall near the eye is
more bytes, and so is a thing.

## The sound

The MEGA65 has two pairs of SIDs, one on each side.

- **The tune** is "Silent Night" (Gruber, 1818) on two voices of the first
  pair, both sides alike: the melody and broken chords under it, two
  triangle waves struck and left to ring. The demo has no interrupts: once
  a frame the player adds the frame's time to the time into its step and
  plays the next step (half an eighth note, 0.18 s) when that has gone by,
  so the tune keeps its pace whatever the frame rate. A note is let go
  half an eighth before its end, as a SID begins a note only when its gate
  goes from 0 to 1.
- **The fire** has the second pair to itself: low noise through the
  low-pass filter, held, and a crackle of high noise struck at random. How
  loud it is on each side the frame program works out with the rest of
  the frame: 1 / (1 + 0.15 d^2) of full by its distance d, and more of it
  on the side it is on, by how far to the right of the view it lies. The
  CPU writes the two numbers into the two SIDs' volumes. So the fire is
  loud before the hearth, faint across the room, and moves from one ear to
  the other as the view turns.
- **Footsteps** on the first pair's third voice, one every 0.42 s of
  walking: a tap of noise on the boards, a duller and shorter one on the
  rug. A low pulse when the walker is stopped by a wall or a thing (once,
  not while it slides along).

`room.py out --tune` writes `out/tune.wav`, roughly what the tune's two
voices are told to play, to listen to without a MEGA65.

## The pictures

[`art.py`](art.py) draws everything by arithmetic (numpy): no picture
files. It draws in RGB, then chooses 222 colours for all the pictures
together (k-means) and gives each pixel the nearest. Thirty more colours
are animated, a step every fourth frame: the fire is bands of sixteen
colours that rise as the palette moves on; the snow outside the window is
four colours of which one at a time is white; the candles flicker and the
tree's lights blink.

## Files

| | |
|---|---|
| `room.py` | the room, the five programs, the DMA lists, the records, the tune; an interpreter of the programs and of the DMA (its line mode as the core has it), which draws previews (`--preview X Y TURNS`), the round (`--tour N`) and every picture (`--sheet`) |
| `art.py` | the pictures, the palette, its animation |
| `room.asm` | the demo: what strings the programs and lists together, the joystick, the walker's collisions, the sound |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu: the comparison with `room.py`'s drawing, then the timing |

For a look at the machine while it runs: `$0345-$0346` count the frames,
`$0347` holds the MCP's complaints (0: none), `$036C-$036D` the longest
frame's work in ticks of the CIA's clock; writing 1 to `$0370` stands the
eye at the place and angle written to `$0371` on, 3 stops the drawing;
`room.asm`'s head has the rest.

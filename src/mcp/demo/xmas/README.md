# XMAS - a Christmas demo for the M65-MCP on the 512 KB core

![The demo in Xemu](xmas.png)

A fir tree with baubles and gifts turns in front of a winter night, a star
spins on its top, 1,024 snowflakes fall around it, behind it and in front
of it, the aurora and the lettering shimmer, "Jingle Bells" plays, and
every 26 seconds Santa
comes by. 320 x 200 in 256 colours, a new frame every refresh: 50 a second
in PAL, 60 in NTSC.

It is a test as much as a demo. It needs both things this branch adds to
the MEGA65, and leans on them every frame:

- **The M65-MCP** does all of the arithmetic: about 1,340 passes of its
  programs a frame. The demo has no sine table; the MCP works out every
  sine and cosine too.
- **The 512 KB core's extended memory** (`$60000-$7FFFF`) holds both frame
  buffers. Every pixel on the screen is shown from it, the DMA fills and
  copies into it, and the CPU writes the snow into it.

**Where it stands (2026-12-01):** it runs in Xemu (the `mcp` branch with
`-ram512`), from its disk, in PAL and in NTSC, and on a MEGA65 R6 (the
512 KB core loaded over JTAG, NTSC, the disk mounted from the SD card):
1,798 frames in 30.03 s there, 59.87 a second, a frame's work 14.7 to
15.3 ms (frame 64: 15.17 ms, Xemu's 15.14), no complaint from the MCP,
and the picture on HDMI as it should be. So the 512 KB core's VIC-IV does
show full-colour characters out of the extended memory. Not tried on the
machine: PAL. Later that day it ran there from the core in a flash slot
as well, before and after the other three demos, at the same rate, and
ESC left it each time.

That second run found a mistake the first could not: the loop that links
the faces went through 512 places of its tables although the demo has 177
faces since the baubles are pictures. What lies behind the 177 is nothing
on a machine just switched on, and whatever the demo before left there
otherwise: after the snow globe the tree was drawn with a hundred faces of
rubbish, at half the frame rate. It now stops at the faces there are.

## Running it

```
python3 -I src/mcp/demo/xmas/run.py build     # out/xmas.d81
python3 -I src/mcp/demo/xmas/run.py           # the same, then in Xemu: screenshots and timing
```

- **On a MEGA65** with the 512 KB core (the pre-release
  [v1-512k](https://github.com/TiwazM/m65-mcp/releases/tag/v1-512k)): copy
  `out/xmas.d81` to the SD card, then `MOUNT "XMAS.D81"` and `BOOT`. The
  loader takes a few seconds. ESC or RUN/STOP leaves it for BASIC 65, and `BOOT` starts it again.
  It overwrites what MEMM has in the extended memory: `BOOT` MEMM's disk
  again afterwards.
- **In Xemu:** `xmega65 -ram512 -8 src/mcp/demo/xmas/out/xmas.d81`.
  `run.py` does that without a window, steps the demo to a few moments
  with a screenshot of each (`out/xmas_<T>.png`), then lets it run and
  prints the frame rate, the longest frame, and whether the MCP dropped a
  command. `XEMU_ARGS="-videostd 1"` for NTSC.

On a core without the extended memory, or without the MCP, the demo says
so and ends.

Needs ACME, Python 3 and m65rs (MEGA65 Studio); Xemu as for the other
runners ([`../xemu.py`](../xemu.py)).

## What the MCP does

Six programs, 138 entries of its program memory ([`xmas.py`](xmas.py) has
them):

| Program | A pass | Passes a frame |
|---|---|---|
| `sincos` | the sine and cosine of an angle given in turns: two Taylor series on half the angle, then the double-angle formulas | 9 |
| `mkrx`, `mkry` | a rotation about x or y from them, as F0-F15 | 7 |
| vertex | a vertex: its pixel | 123 |
| face | a triangle: its colour (one light and an ambient term, into a ramp of the palette of its own), its place in the drawing order, whether it faces the eye. A bauble is a face too | 177 |
| snow | a snowflake: it falls and comes in again at the top (`FCMP`, `PSKIP`), then its pixel, its depth and its clip codes | 1,024 |

Around them the CPU only strings commands together: the camera's sway is
`FILD` the time, `FMUL` a rate, `sincos`, scale, `sincos` again, `mkrx`,
`MMUL`. The light and the eye are turned into each mesh's own space with
`MTXV` and written into the face program as constants. Santa's place is a
fraction of the time and a sine, read from MINT.

Time is the CIA's clock, not the frame count, so everything moves at the
same speed whatever the frame rate; and every rate is a whole number of
turns in 65,536 units of time, so nothing jumps when the time wraps.

## What the memory holds

| | |
|---|---|
| `$02001-$08FFF` | the program, its DMA lists and the MCP's records (bank 0) |
| `$09600-$0B8FF` | tables: the vertices' pixels, the faces' results and bucket lists, the flakes |
| `$0C000`, `$0C800` | two screen RAMs |
| `$40000` | the picture behind, 64,000 bytes in a frame buffer's order (`XMAS.PIC`) |
| `$50000` | the palette's animation, 128 steps of 128 colours, then the baubles' pictures and Santa's (`XMAS.PAL`) |
| `$60000`, `$70000` | **the two frame buffers** |

The faces are drawn far to near, but distance alone gets a fir tree
wrong: a lower tier's long faces are nearer to the eye than the skirt of
the tier above that hangs over them, and painted over it they make the
tree one cone (which is how it first looked on a MEGA65). So a face's
place in the order is its distance plus a number for its part of the
tree: the trunk and the gifts first, then each tier after the one below,
the star last. The face program adds it; it is a byte of the face's
record.

Santa is pictures too, drawn into the frame: a sleigh (an arm up, an arm
down) and a reindeer in the four frames of a gallop, in a few colours of
their own, each copied a column at a time with the DMA leaving out the
bytes that are 0. He is drawn first, before the snow and the tree, so he
passes behind the tree. (He was three sprites at first, which the VIC-IV
puts in front of everything; Tiwaz asked for him behind the tree and
moving his legs.) Where he is, the MCP says: a fraction of the time for x,
a sine for the height.

The tune is "Jingle Bells" (1857), the chorus and the verse, on three
voices of the SIDs: the melody, a bass on the beats, and a tick of noise
for the sleigh's bells. The demo has no interrupts, so the player is
looked at once a frame and plays a step whenever the CIA's clock says a
step's time has gone (148 ms): the tune keeps its speed whatever the
frame rate, and a note is at most a frame late. `xmas.py out --tune`
writes `out/tune.wav`, roughly what the SIDs are told to play, to listen
to without a MEGA65. The player keeps to the score, in Xemu and on a
MEGA65 (every one of the 256 steps: the right notes at the right time),
and on the MEGA65 it has been listened to and found good.

The baubles are not triangles. The light does not turn with the tree, so a
lit ball looks the same from every side: each bauble is one vertex and one
face for the MCP (where it is, how far), and the CPU copies a ready picture
of a ball in its colour and size there, a column at a time, among the
triangles in depth order.

## A frame

In Xemu, whose CPU, memory, DMA and CIA timing is measured against a
MEGA65 R6 (frame 64):

| | PAL | NTSC |
|---|---|---|
| the camera, Santa, snow layer 0 issued | 0.12 ms | 0.12 ms |
| half the picture copied (DMA) while the MCP does layer 0; its results scattered, layer 1 issued | 1.89 | 1.85 |
| the other half copied; layer 1 scattered | 1.85 | 1.88 |
| the tree issued; meanwhile the flakes behind it drawn | 1.62 | 1.54 |
| the star; the meshes' results scattered | 0.25 | 0.25 |
| the visible faces linked into depth buckets | 0.23 | 0.23 |
| the triangles and baubles drawn, far to near | 6.86 | 8.16 |
| the flakes in front | 1.25 | 1.11 |
| **in all** | **14.06** | **15.14** |
| the longest frame of a whole turn | 14.51 | 15.33 |
| a refresh | 19.97 | 16.68 |

Then it waits for the bottom border, swaps the screen RAM, and the DMA
writes the palette's next step. NTSC's pixels are narrower, so the tree is
more of them wide and takes longer to draw: there the margin is 1.3 ms. If
a MEGA65 turns out slower than that, the demo still runs, at every second
refresh.

The MCP is never what the frame waits for: each of its jobs runs while the
DMA or the CPU does something else.

## Leaving

A demo that has taken the whole machine has no BASIC to return to, and
Hyppo offers a program no reset to ask for. So on ESC (`show.inc`'s
`+show_leave`, which all four demos use) the demo waits for the key to be
let go, puts the VIC-IV's registers it changed back as it found them,
shows the ROM again and jumps through the ROM's own reset. The memories
stay as they are. That reset boots the disk in the drive, which would
start the demo again at once: so the demo first writes the four bytes
`QUIT` to the end of the extended memory (`$7FFFC`), which a reset keeps,
and the disk's loader stops when it finds them there.

Two things learnt on the way: RUN/STOP still held down at the ROM's reset
starts the ROM's monitor instead of BASIC (hence the wait); and writing
all of `$D040-$D07F` back as read puts a thin line down the screen, as
some of those registers read back other things than were written (only
the ones the demos change are put back now).

## Files

| | |
|---|---|
| `xmas.py` | the models, the six programs, the palette and its animation, the picture, the baubles' pictures, Santa's, the tune: everything `xmas.asm` includes, and `out/preview_<T>.png` on request (the frame as the host draws it) |
| `xmas.asm` | the demo |
| `autoboot.bas` | the disk's loader: the picture and the palette into banks 4 and 5, then the demo |
| `run.py` | builds, and runs it in Xemu |

For a look at the machine while it runs: `$0345-$0346` count the frames,
`$0347` holds the MCP's complaints (0: none), `$036C-$036D` the longest
frame's work in ticks of the CIA's clock; `xmas.asm`'s head has the rest.

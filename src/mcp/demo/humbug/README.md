# HUMBUG - a Christmas show on the M65-MCP's cell unit

![the burnt tree falls](humbug.png)

A living room, a Christmas tree with its ornaments, candy canes and a
chain of lights, a candle. A green creature walks in, kicks the candle
into the tree and cheers while it burns. The needles go in a few
seconds; the trunk and the branches char and stand black, the ornaments
still on them, a glow creeping through the wood. Then the burnt tree
falls over, toward the creature, which runs. Then it starts again.

Everything that moves by itself is MCP-4's
([`REFERENCE.md`](../../REFERENCE.md), 15 and 16):

- **The tree, the fire, the smoke and the embers are cells:** 160 x 100
  of them, a byte a cell, stepped twice a frame by one `CSTEP` from a
  table of 32,768 rules that the program loads. The tree is needles
  round a trunk and branches of wood. Beside fire a needle is flame, one
  step in eight. Wood does not burn away: beside a flame it glows for a
  moment and is wood again, charred black; glowing wood lights needles
  as a flame does, and now and then the wood next to it.
- **Everything that hangs in the tree is particles,** in the same memory
  as the cells, moved by one MCP program of 159 entries that loops over
  them and over two lists:
  - **each goes on as it went and falls** (its speed is where it is
    less where it was);
  - **links** bring two particles to their distance. The star, the
    three candy canes and the candle are rigid sticks, two particles
    and a stiff link each, and turn as they fall; the 13 lights are a
    rope of softer links;
  - **contacts:** two of the 22 ornaments that touch are pushed apart
    (231 pairs, tried each step), so they heap up instead of lying in
    one another;
  - **the cells:** each particle asks the cell it is in (`CIN`). In a
    needle or in wood it hangs where it was; off the hard things it
    bounces. So an ornament hangs until the needle under it has burnt,
    is caught by a branch below, and comes down with the tree. The
    candle's flame sets the cell it is in alight (`COUT`): that lights
    the tree where the kicked candle lands.
- **The burnt tree is a rigid body:** 19 particles (seven along the
  trunk, the ends of twelve branches) and 39 stiff links, in the same
  program. While the tree stands they lie still under its wood, which is
  cells. When it falls the 45GS02 takes those cells away, gives the top
  of the trunk a push and lets the particles go: the foot stays in the
  stump, and the tree turns about it until the trunk lies on what is on
  the floor.
- **The 45GS02 directs and draws.** It does the kick and the fall the
  same way: cells taken away, a speed written into a few records, the
  count of particles the program moves raised. Each frame it copies the
  room's picture into the hidden frame buffer, the cells over it (a DMA
  job a column of pixels, leaving out the empty ones), the fallen tree
  as lines from particle to particle, and then the pictures: a job a
  column for the creature, the lights, the canes, the ornaments, the
  candle and the star at the pixels the MCP's program left for them,
  and the banner. A stick's picture is the one of 6, 8 or 16 that is
  turned as its two particles lie.
- **The sound comes from the same state.** The fire's roar is as loud
  as the cell unit says the cells are busy (the count of blocks its last
  step changed), and it crackles the more often the louder. An ornament
  rings when it lands, its note by its colour: the 45GS02 sees in the
  particles' pixels that one fell and now does not. The creature's
  steps, the kick, its laugh, the tree's creaking and its crash are a
  script by the frame.

It needs a core with MCP-4's cell unit and 512 KB of chip RAM: **release
v1.5** (v1.2 and earlier have neither the unit nor MCP-4), or Xemu,
whose `mcp` branch has the unit from commit f51840c8 on. What is said
below of a MEGA65 was seen on the trial core of 2026-12-03, loaded over
JTAG, which v1.5's core follows.

| | Xemu, PAL | Xemu, NTSC | MEGA65 R6, NTSC |
|---|---|---|---|
| frames a second | 49.6 | 59.6 | 59.6 |
| a frame's work, the last / the longest of a show | 11.72 / 15.80 ms | 11.72 / 15.80 ms | 11.72 / 15.80 ms |
| of that, the MCP's steps (the model's clocks) | 1.87 ms | 1.87 ms | 1.87 ms |

A show is 1,300 frames: 22 seconds in NTSC, 26 in PAL. The longest
frames are those in which the tree is drawn as lines; NTSC's refresh is
16.68 ms.

**Where it stands (2026-12-03):**

- **The state and the picture are right.** `run.py` stops the demo at
  eleven numbers of frames (the creature coming, the candle in the air,
  the tree alight, its needles gone, the burnt tree standing, the last
  needles swept, the tree falling, down, lying, the banner, the second
  show) and compares with the same frames on the host
  ([`humbug.py`](humbug.py)'s `Host`: the MCP's model with the 45GS02's
  part done in Python): the grid's 20,480 bytes, the particles' 2,048
  and the frame buffer's 64,000 are the same at every stop, and so are
  the sound routine's counts (tings struck, crackles, how loud the fire
  is, the script's events done, its random number): all eleven stops on
  the R6; in Xemu, where the disk's loading takes longer than the first
  ones, ten in PAL and nine in NTSC.
- **The MCP never complained:** no command dropped, no bad opcode, no
  program aborted.
- **It goes the same way whatever the dice:** from eight different seeds
  of the generator, 10 to 121 of 1,685 needles are left at frame 450
  and 1 to 18 before the fall, and the trunk's top comes to lie in the
  same place.
- **SPACE, the fire button and ESC** were tried in Xemu, on an earlier
  version.
- **Not done on the MEGA65:** the disk (there the files went into the
  memory over the monitor's link), a hand at the keys or a joystick, PAL.
- **The sound was not heard by who wrote it.** What is checked is what
  is written to the SIDs and when. The capture card records no sound
  from the board; `humbug.py out --preview` renders the register writes
  on the host (`out/preview_sound.mp4`), which shows what plays when and
  is not the SIDs' sound. How it sounds on a MEGA65 is for ears to say.

## Running it

```
python3 src/mcp/demo/humbug/run.py build     # out/humbug.d81
python3 src/mcp/demo/humbug/run.py           # in Xemu ($XEMU: its mcp branch, f51840c8 or later), against the host
python3 src/mcp/demo/humbug/run.py board     # the same on a MEGA65 at READY with the cell unit
python3 src/mcp/demo/humbug/run.py show      # onto the MEGA65 and left running
python3 src/mcp/demo/humbug/humbug.py out --preview   # the show on the host: out/preview.mp4, preview_sound.mp4, preview.png
python3 src/mcp/demo/humbug/art.py out       # the pictures, enlarged: out/art.png, out/background.png
```

On a MEGA65: copy `humbug.d81` to the SD card, `MOUNT "HUMBUG.D81"`,
`BOOT`. SPACE or the fire button of a joystick in port 2 starts the show
again; ESC or RUN/STOP leaves it.

## How it is made

- **Materials:** nothing, the room's solid things (floor, pot, presents,
  the tree's stump, the candle and its holder: 15 colours in their five
  bits), ash, needles, wood, glowing wood, fire, smoke. A particle
  passes the last two, hangs in the three before them and bounces off
  the first two after nothing: two compares.
- **Wood that only chars** would wall the fire off: the trunk is two
  cells wide, and no block of 2 x 2 has a flame on one side of it and a
  needle on the other. In a first try half the tree stayed green. So
  wood beside a flame glows, a material of its own for a dozen steps,
  and a glow lights needles too. Cooled, it is wood again with its five
  bits at 0, which the palette shows black.
- **The glow creeps.** Wood beside a glow glows itself one step in 32:
  seldom enough that the tree does not blaze, often enough that embers
  wander through it for as long as it stands. Over a glow, smoke.
- **The last needles are swept.** A few needles the fire missed would
  hang in the air, and hold what hangs on them. In the ten frames before
  the fall the 45GS02 goes through the grid, 16 columns a frame, and
  makes what needles are left ash, which falls.
- **A tree that does not bend** needs more than a link to the next
  node. The trunk's nodes are linked each to the next, to the one after,
  and to the foot; a branch's end to its node and to the one below; and
  the program goes over all links three times a step. Before that the
  trunk curled like a whip.
- **Branches do not prop it up.** With the branch ends stopped by the
  floor and the presents the tree came to rest at 45 degrees. A
  particle's record has a word for it: not 0, and no cell stops it. The
  branch ends have it, so the trunk comes down, and its branches lie
  drawn over what is under them.
- **Lines** are drawn by the 45GS02: from point to point by whole
  pixels, the frame buffer's address going along (a row is 8 bytes on, a
  column 1, or 1,593 into the next character), two or four side by side
  for thickness. 18 lines, about 1,200 pixels, 2.5 ms.
- **The sound** is two pairs of SIDs, each pair written alike for the
  two sides. The first pair's voices 1 and 2 are the tings (one a
  frame, the two in turn; a voice is let go in one frame and struck in
  the next, because a SID must see the gate at 0), its voice 3 the
  script's. The second pair is the fire: noise held through the
  low-pass filter, its volume the fire's loudness, and a voice of high
  noise for the crackles. A frame costs 0.04 ms more with it.
- **The room is a picture, not cells.** An empty cell is byte 0, and the
  DMA jobs that bring the grid to the screen leave 0 out, so the room
  copied in before shows through. The bytes no cell can have (an empty
  cell with bits set, a needle greener than 9, a flame with more life
  than 24 ...) are the pictures' colours: 50 of 111 used.
- **The pictures** are drawn by [`art.py`](art.py), shapes and all;
  nothing is from a file. They are kept by columns, so a column is a DMA
  job with a destination step of 8, and columns off the screen are left
  out: that is how the creature walks in. Running away it is the same
  pictures with the columns from the last to the first.
- **What stands is not in the program.** The candle and the tree are the
  last particles, and the program's count of particles (C2) leaves them
  out until the kick and until the fall. As two particles on top of its
  own wax, the candle was pushed off by its own bounces and lay on the
  floor before the creature arrived.
- **The table of rules needs the memory twice.** The disk's loader loads
  its 131,072 bytes to `$40000-$5FFFF`, calls a few bytes of machine
  code that copy them into the cell unit by DMA
  ([`loader.asm`](loader.asm)), and then loads the room's picture and
  the pictures over them. The cell unit keeps its table over MRESET.
- **Memory:** `$40000` the room (64,000 bytes, as a frame buffer has
  them), `$50000` the pictures, the grid and the particles as a show
  starts, `$5A800` where a stop puts the state, `$60000` and `$70000`
  the two frame buffers.

## Files

| | |
|---|---|
| `humbug.py` | the rules, the scene, the particles and their links, the program, the show's script; the data for `humbug.asm`; the same show on the host, and its preview |
| `art.py` | the room, the creature, the ornaments, the star, the candle, the canes, the banner's letters, the palette |
| `humbug.asm` | the program |
| `loader.asm` | the table of rules into the cell unit |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu or on a MEGA65 against the host's run |

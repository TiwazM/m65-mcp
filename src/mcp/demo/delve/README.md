# DELVE - a cave of falling sand on the M65-MCP's cell unit

A cave of 320 x 200 cells, a cell a pixel: rock, wood, sand, water, oil,
fire and smoke, every cell stepped by MCP-4's cell unit from a table of
rules. An explorer with a staff of three spells: a spark that digs, a
fireball, a stream of water. Crates and barrels are rigid bodies, a jelly
is a soft body; everything that flies is a particle, and every particle
asks the cells where it is.

Inspired by the falling-sand games; its own cave, explorer and look.

Left alone, the explorer plays a script: digs through rock, sets the planks
over a pocket of sand alight (the sand pours into the tunnel behind it),
jumps the crates on a wooden bridge, sets the bridge alight from its far
end. The burning crates fall into the pool of oil below, which blazes; the
barrels afloat in it go off. In the room on the right the jelly hops at it
and melts under fireballs into water; the explorer digs up into the
reservoir over the room, which floods.

## Playing

A joystick in port 2, or W A S D and SPACE: walk, jump (up), and with the
fire button held the stick aims the staff (eight ways; alone, straight
ahead) and casts. 1, 2, 3 choose the spell. R starts the cave again. ESC or
RUN/STOP leaves for BASIC 65. After 30 seconds with no hand at it the
script plays again.

It needs a core with MCP-4's cell unit and 512 KB of chip RAM: **release
v1.5**, or Xemu with the unit (its `mcp` branch from commit f51840c8 on, as
`/Applications/xemu-mcp/xmega65` has it).

```
python3 src/mcp/demo/delve/run.py build     # out/delve.d81
python3 src/mcp/demo/delve/run.py           # in Xemu, against the host
python3 src/mcp/demo/delve/run.py board     # the same on a MEGA65 at READY with the cell unit
python3 src/mcp/demo/delve/run.py show      # onto the MEGA65 and left running
python3 src/mcp/demo/delve/delve.py out --preview    # the script on the host: out/preview.mp4, preview.png
```

On a MEGA65: copy `delve.d81` to the SD card, `MOUNT "DELVE.D81"`, `BOOT`.

## Where it stands

- **The state and the picture are right.** `run.py` stops the game at
  numbers of frames through the whole script and into its next round and
  compares, byte for byte, with the same frames on the host
  ([`delve.py`](delve.py)'s `Host`: the MCP's model, the 45GS02's part in
  Python): the grid's 64,000 cells, the 128 particles, the frame buffer,
  the 45GS02's own state and the sound's counts. All the same in Xemu
  (NTSC and PAL) and on a MEGA65 R6 with release v1.5 (NTSC; the files
  over the link).
- **Speed:** 59 frames a second in NTSC. A frame's work is about 12-13 ms,
  of which the MCP's steps are 4.5 ms; the longest in play is 16.0 ms (a
  barrel going off: a disc of 530 cells, 40 grains). The cave's restart
  takes one frame of 19 ms, once a round.
- **The MCP never complained:** no command dropped, no bad opcode, no
  program aborted.
- **By hand:** played on the MEGA65 R6 with a joystick and with W A S D
  and SPACE, from the disk; in Xemu through its joystick and keys too (the
  joystick takes over from the script, 1 and 2 choose the spell, fire
  casts, R starts the cave again, ESC leaves).
- **The sound** is checked by what is written to the SIDs and when;
  `delve.py out --preview` renders it roughly on the host
  (`out/preview_sound.mp4`). A movie of the R6's HDMI output has the SIDs'
  own sound.

## How it is made

- **The cells:** a byte a cell, its low 3 bits the material, its upper 5
  the grain's own (a shade, wood's fuel, a fire's life, a smoke's
  thickness, water's warmth), kept by columns in the MCP's state memory:
  256 bytes a column, 8 columns to the window's 2 KB. A frame is three
  steps of the whole cave and one pass that moves only liquids (the
  table's flag bit). The rules ([`delve.py`](delve.py)'s `rule`): sand
  heaps, water and oil flow (oil floats), fire stays on what it burns and
  seldom wanders, wood chars and burns through, oil catches now and then,
  water puts fire out and is warmed by it until it is steam, smoke thins.
- **Liquid passes.** In a 2 x 2 table a wall of water standing beside an
  empty shaft drains only at its face, half a cell a step each side, and
  stands. A pass in which only liquids move sideways (the lower row only
  under something, the upper only over something, so falling water falls
  straight) lets it slump: a hole drains 2.2 times as fast for the same
  time a frame. Still, a cell moves one place a pass: a draining pool shows
  a funnel, a heavy stream heaps before it spreads.
- **The particles:** 128 of 16 words after the grid, one MCP program for
  all of them, two steps a frame: each goes on as it went (its push from the
  45GS02 added once, a walker's pace on the ground), the links of the
  crates, the barrels and the jelly (three times over), bodies that touch
  pushed apart (265 pairs), and then each with the cells (`CIN`): a body
  tries where it went, then across only, then a step or two up (the
  explorer), then down only; a grain that hits leaves its byte in the cell
  it came from (`COUT`) and is gone; a spell that hits stops for the 45GS02.
- **The 45GS02** reads each particle's pixel, what it stands in and
  whether it stands, and does the game: spells, blasts (cells in a disc
  made empty, loose ones thrown as grains, bodies near pushed and harmed),
  bodies that fall apart (a crate that burns long enough, a barrel in fire,
  the jelly that melts: their particles grains, their links cut), the
  jelly's hops. Then it draws: the back wall, the cells over it (a DMA job a
  column, empty cells left out), the bodies as lines, the grains, the
  spells, the explorer and its staff, the spells' icons and the health.

## Files

| | |
|---|---|
| `delve.py` | the rules, the cave, the bodies, the MCP program, the script; the same game on the host; the data for `delve.asm` |
| `art.py` | the palette, the back wall, the explorer and the small pictures |
| `sound.py` | the sound effects, and a rough rendering of them on the host |
| `delve.asm` | the program |
| `loader.asm` | the table of rules into the cell unit |
| `autoboot.bas` | the disk's loader |
| `run.py` | builds, and runs it in Xemu or on a MEGA65 against the host's run |
| `shots.py` | frames of the script on the host, side by side, for tuning |

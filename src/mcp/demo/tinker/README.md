# TINKER - a contraption puzzle on the M65-MCP's particles

Parts that are particles, links and capsules (a segment with a radius): a
ball is a capsule whose two ends are one particle, a plank two particles
linked, a domino or a crate four held rigid, a lever a plank pinned at its
middle, a catapult a lever with a lip, walls pinned capsules. One MCP-4
program a step moves the particles, keeps the links, and pushes every two
capsules that may touch apart where they are closest, with a little
friction; the 45GS02 finds those pairs each frame from the particles'
pixels. Balls roll down ramps, dominoes topple onto each other, a lever
tips, a catapult throws.

A contraption puzzle in the spirit of the classic ones; its own parts,
levels and look.

## The editor

It starts in the editor, level 1 standing still. A 1351 mouse in port 1, a
joystick in port 2 (faster the longer it is pushed), or the cursor keys (a
pixel at a time) move the cursor.

- Press on a tray icon (top left) and drag: a new part. Press on a part
  and drag: it moves. Let go: it is put down. A click without moving keeps
  the part on the cursor until the next click.
- Put down over the tray, a part is removed.
- The part held, else the one under the cursor (its box is marked):
  `,` `.` turn it (`<` `>` a little; the mouse's right button a sixteenth
  of a turn), `-` `+` its size, DEL removes it, `F` fixes it (grey: for the
  puzzle to come), `T` makes it the target (the ball that must reach the
  goal).
- `G` the goal around the cursor; `L` level 1 again; CLR (shift HOME) an
  empty level.
- SPACE or the run icon (green): run it. SPACE or the stop icon: back to
  the editor, everything where it started. `R` while it runs: from the
  start again. When the target is in the goal, the goal shows a second box.
- ESC or RUN/STOP leaves for BASIC 65.

A part goes only where all of it is on the stage, and a level holds 40
parts (and 128 particles, 96 capsules, 255 links with the frame's).

It needs a core with MCP-4 and 512 KB of chip RAM: **release v1.5**, or
Xemu with MCP-4 (`/Applications/xemu-mcp/xmega65`).

```
python3 -I src/mcp/demo/tinker/run.py build     # out/tinker.d81
python3 -I src/mcp/demo/tinker/run.py           # level 1 run in Xemu, against the host
python3 -I src/mcp/demo/tinker/run.py edit      # the editor driven in Xemu, against the host
python3 -I src/mcp/demo/tinker/run.py board     # level 1 on a MEGA65 at READY with MCP-4
python3 -I src/mcp/demo/tinker/run.py show      # onto the MEGA65 and left running, in the editor
python3 -I src/mcp/demo/tinker/tinker.py out --movie    # level 1 on the host: out/tinker.png, tinker.mp4
```

On a MEGA65: copy `tinker.d81` to the SD card, `MOUNT "TINKER.D81"`, `BOOT`.

## How it is made

- `tinker.py`: the parts (templates by kind and size), the level format,
  the MCP programs, and the whole game on the host (MCP-4's model with its
  clocks; the 45GS02's part in Python), the same byte for byte.
- `art.py`: the palette, the blueprint sheet, the tray's icons, the
  pictures.
- `tinker.asm`: the game and the editor on the 45GS02 (ACME).
- `run.py`: builds the disk, runs it in Xemu or on a MEGA65 and compares
  with the host at stops: the particles through the MCP's window, the frame
  buffer, the counts.

A level is 8 bytes a part (kind, flags, column, row, angle in 256ths of a
turn, size) after a count, then the goal's box. Loading it, the 45GS02 has
no floating point: for each particle it writes its place in the part (a
table), the angle's cosine and sine (a table) and the anchor as fixed
point, and the MCP's place pass turns and adds.

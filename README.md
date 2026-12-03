# M65-MCP: the MEGA65 core with a mathematics coprocessor

This is the MEGA65's core with the **M65-MCP** in it, for the MEGA65 R6:
a coprocessor at `$FFDF000-$FFDFFFF` that a program gives commands to
and that works while the 45GS02 goes on.

- **What it does:** FP32 arithmetic, vectors and matrices, programs in
  its own memory, a vertex path for 3D, and since release v1.5 physics
  in two dimensions: a state memory of 128 KB that its programs work in,
  particles with links and contacts, and a cell unit that steps a grid
  of sand, water, fire and smoke by rules a program loads.
- **The core has more besides:** 512 KB of chip RAM instead of 384, and
  HDMI at 720p as the standard has it.
- **Releases:** [core files for the MEGA65 R6](https://github.com/TiwazM/m65-mcp/releases),
  with the demos' disks. The latest is v1.5.
- **Using it:** [`src/mcp/README.md`](src/mcp/README.md) is the way in:
  the hardware reference ([`REFERENCE.md`](src/mcp/REFERENCE.md)), eight
  SDK examples to LOAD and RUN ([`sdk/`](src/mcp/sdk/)), an include file
  for ACME, and the demos ([`demo/`](src/mcp/demo/)).
- **Without a MEGA65:** Xemu with the MCP in it, the `mcp` branch of
  [TiwazM/xemu_ai_agent](https://github.com/TiwazM/xemu_ai_agent), built
  for Linux, Windows and macOS on its releases page.
- **MEMM,** the extended memory manager for the 512 KB, has
  [a repository of its own](https://github.com/TiwazM/memm).

What follows is the MEGA65 core's own README.

# MEGA65 = Enhanced C65 running in FPGA.

Please refer to the [main documentation index](https://github.com/MEGA65/mega65-core/blob/master/docs/index.md)
for the index file of the main DOC documentation.  

You will optionally need the a MEGA65 ROM file, if you wish to use BASIC65, you can download diffs
against one original C65 ROM [here](https://files.mega65.org?id=MEGA65ROMdiff). If you are a
registered MEGA65 owner, you can also download [full ROMs](https://files.mega65.org?id=MEGA65ROM).

If you do not have such a file, the MEGA65 contains the free and open-source
OpenROM alternative.

# Downloads

Follow the following links to download the latest releases and development builds:

* [MEGA65R6 Release](https://files.mega65.org?id=CoreMEGA65R6norom)
* [MEGA65R3 Release](https://files.mega65.org?id=CoreMEGA65R3norom)
* [MEGA65R2 Release](https://files.mega65.org?id=CoreMEGA65R2)
* [Nexys4DDR Release](https://files.mega65.org/?id=CoreNEXYS4DDR)
* [Development Builds](https://builder.mega65.org/job/mega65-core/job/development/)

## Automated Build Server

The MEGA65 project maintains an automated build server called [builder](https://builder.mega65.org/).
Here you can find builds of core, tools, and manual.

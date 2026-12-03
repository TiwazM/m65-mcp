; delve - a cave of falling sand, water, oil, wood and fire on the M65-MCP's
; cell unit, an explorer with three spells, crates and barrels that are
; rigid bodies, a jelly that is a soft body. delve.py has the data and the
; same game on the host; art.py draws the pictures; run.py builds and runs
; it.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/delve.prg delve.asm
;
; In the MCP's state memory: 320 x 200 cells by columns, a byte a cell, 256
; bytes a column (8 columns to the window's 2 KB, 40 of them); after them 128
; particles of 64 bytes (the window's 2 KB 40 to 43): the explorer, two
; crates and two barrels (four corners each), the jelly (a ring of eight
; and its middle), 8 spells in flight, 94 grains. A frame, from the bottom
; border:
;   the input (a joystick in port 2, or W A S D and SPACE; when no one plays,
;     the script); what the game does: the explorer walks, jumps, casts;
;     blasts of the last frame (cells made grains, bodies pushed, harmed,
;     broken); bodies that burn or melt fall apart into grains; the jelly
;     hops. All through the MCP's window while the unit is idle
;   the MCP: two steps of the particles (one program: each goes on, its
;     pushes, a walker's pace; links; bodies that touch; then each with the
;     cells: CIN, a body against rock, wood and sand axis by axis, a grain
;     that hits lands in the cell it came from by COUT, a spell that hits
;     stops); then CSTEP: three steps of the cells, and a pass that moves
;     only liquids (the flag)
;   meanwhile the back wall into the frame buffer that is not shown
;   then what the program left (each particle's pixel, what it stands in,
;     whether it is on the ground); spells that hit something
;   then the cells over the back wall (a DMA job a column, empty cells left
;     out), the bodies as lines, the grains, the spells, the explorer, the
;     spells' icons and its health
;   at the next bottom border that buffer is the one shown
;
; 1, 2, 3 choose the spell (dig, fireball, water), R starts the cave again,
; ESC or RUN/STOP leaves for BASIC 65. After 30 s with no hand at it the
; script plays again from the start.
;   $0345-$0346  frames done
;   $0347        the MCP's complaints so far: MSTATUS bits 2, 3, 5; 0: none
;   $035A-$035B  the last frame's work in ticks of CIA 2's clock; $035C-$035D
;                the longest so far (write 0 to start again), $035E-$035F the
;                game's frame it was
;   $0360-$0361  not 0: stop when this many frames are done (the frame just
;                drawn is then on the screen, the grid in the other frame
;                buffer by columns of 200 bytes, and $0362 is 1; write $0362 =
;                0 to go on)
;   $0365-$0366  the game's frame
;   $0368-$0369  the blocks the last CSTEP changed
;   $036A        the frame buffer drawn last: 0 or 1
;   $036B        1: a hand plays; 0: the script
;   $0378        health; $0379-$037A the random number; $037B the jelly's
;                life; $037C the spell; $037D the blasts waiting

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "delve.inc"

SCR0    = $c000
SCR1    = $c800
STATS   = $0340
LAST    = $035a
WORST   = $035c
STOPAT  = $0360
STOPPED = $0362
SHOWT   = $0365
CHANGED = $0368
DRAWN   = $036a
HANDF   = $036b
STATE   = $0378
CHROUT  = $ffd2
IDLE    = 1800              ; frames with no hand at it: then the script again
J_BANK  = 25                ; a job's bytes: its destination's bank,
J_N     = 18                ;   its count,
J_SRC   = 20                ;   its source,
J_DST   = 23                ;   its destination
NQ      = 24                ; blasts that may wait

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the MCP itself: its vertex page, its cell page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form
win     = $12               ; (4) a byte of the window ($FFDF800 and on)
lp      = $16               ; (4) a pixel of the frame buffer drawn
src     = $1a               ; (2) four bytes to go into a record
t0      = $1c               ; (4) scratch
frames  = $20               ; (2) frames done
t       = $22               ; (2) the game's frame
reset_req = $24             ; the cave again
drawn   = $25               ; the frame buffer drawn into: 0 or 1
cx      = $26               ; (2) a cell: its column,
cy      = $28               ;   its row
cv      = $29               ; a byte
pi      = $2a               ; a particle
pj      = $2b               ; another
kb      = $2c               ; a body
rl      = $2d               ; (2) the random number
sp      = $2f               ; (2) the script's place
left    = $31               ; frames left of its entry
joy     = $32               ; this frame's input: bits 0-4 up, down, left, right, fire; 5-6 a spell chosen
health  = $33
dead    = $34               ; not 0: frames until the explorer is back
facing  = $35               ; 1 right, $FF left
aim     = $36               ; 0-7: right, then clockwise
cool    = $37
spell   = $38
walking = $39
jhp     = $3a               ; the jelly's life
jtimer  = $3b
touch   = $3c
cursor  = $3d               ; the next grain's slot to try
ddx     = $3e               ; (2) signed: across
ddy     = $40               ; (2) signed: down
bx      = $42               ; (2) a blast's middle: its column,
by      = $44               ;   its row
bkind   = $45               ;   its kind: 0 dig, 1 fire, 2 a barrel's
br      = $46               ;   its radius
bleft   = $47               ;   the grains it may still throw
bdy     = $48               ;   (signed) this row from its middle
bdx     = $49               ;   (signed) this column from its middle
bspan   = $4a
bsh     = $4b
near    = $4c
gx      = $4d               ; (2) a grain: its cell's column,
gy      = $4f               ;   row,
gb      = $50               ;   byte
gv      = $51               ; (2) its push: 8 bytes, vx and vy
spanp   = $53               ; (2)
colbank = $84               ; a blast's column: its VBANK,
colhi   = $85               ;   its place's high byte
nq      = $55               ; blasts waiting
ntodo   = $56
hand    = $57
idle    = $58               ; (2)
keys    = $5a
qi      = $5b
lx0     = $5c               ; (2) a line: from column,
ly0     = $5e               ;   row,
lx1     = $5f               ; (2) to column,
ly1     = $61               ;   row,
lth     = $62               ;   how thick,
lcol    = $63               ;   its colour
adx     = $64
ady     = $65
sx      = $66
sy      = $67
lo      = $68
lk      = $69
xs      = $6a               ; (2)
ys      = $6c
xl      = $6d
err     = $6e
px      = $6f               ; (2) a picture's left column,
py      = $71               ;   its top row
bw      = $72               ; (2) its columns still to draw
by8     = $74               ; (2) its top row times 8
spr     = $76
mirror  = $77
gi      = $78               ; (2) scratch: a count
gn      = $7a
nsfx    = $7b               ; the sound: effects asked for this frame,
steps   = $7c               ;   frames to the next step,
sv      = $7d               ;   a voice,
fxp     = $7e               ;   (2) an effect's next event,
level   = $80               ;   how loud the cave rumbles,
srnd    = $81               ;   its own random number,
crk     = $82               ;   a crackle sounding
SID1R   = $d400             ; the SIDs: two pairs, right and left
SID1L   = $d440
SID2R   = $d420
SID2L   = $d460
STARTED = $0370             ; effects started (2), crackles (2), the rumble, its random number
CRACKS  = $0372
LEVELV  = $0374
SRNDV   = $0375

!macro wide .op, .b1, .b2 {         ; a wide form: its two bytes
        ldz #.op * 2
        lda #.b1
        sta [wide],z
        inz
        lda #.b2
        sta [wide],z
}
!macro border {                     ; the bottom border's first line
-       lda $d012
        cmp #251
        bne -
}
!macro src .label {
        lda #<.label
        sta src
        lda #>.label
        sta src+1
}
!macro wq .off, .label {            ; the record at win: four bytes at .off = .label's
        +src .label
        lda #.off
        jsr put4
}
!macro wq0 .off {                   ; four bytes at .off = src's
        lda #.off
        jsr put4
}

* = $2001
        !word +, 2026
        !byte $9e
        !text "8208"        ; SYS $2010
        !byte 0
+       !word 0

* = $2010
start:
        ; is this the machine for it? (still under BASIC 65: four bytes of
        ; its base page borrowed, interrupts off)
        sei
        ldx #3
-       lda $fb,x
        sta zsave,x
        dex
        bpl -
        +mcp_ptr $fb, $0007ffff     ; RAM at the end of the extended memory?
        ldz #0
        lda [$fb],z
        tay
        lda #$55
        sta [$fb],z
        lda [$fb],z
        cmp #$55
        bne no_ram
        lda #$aa
        sta [$fb],z
        lda [$fb],z
        cmp #$aa
        bne no_ram
        tya
        sta [$fb],z
        +mcp_ptr $fb, MCP_CTRLPAGE  ; an MCP, and MCP-4?
        ldz #MCP_ID
        lda [$fb],z
        cmp #$4d
        bne no_mcp
        ldz #MCP_VER
        lda [$fb],z
        cmp #4
        bcc old
        ldz #MCP_RESET              ; and its cell unit? After MRESET CSET's first register reads
        sta [$fb],z                 ;   back as 40 (words a line); a unit without it reads 0
        +mcp_ptr $fb, MCP
        ldz #MCP_CREGS
        lda [$fb],z
        cmp #40
        beq go
        ldx #<t_nocell
        ldy #>t_nocell
        bra fail
old:    ldx #<t_old
        ldy #>t_old
        bra fail
no_mcp: ldx #<t_nomcp
        ldy #>t_nomcp
        bra fail
no_ram: ldx #<t_noram
        ldy #>t_noram
fail:   stx msg+1
        sty msg+2
        ldx #3
-       lda zsave,x
        sta $fb,x
        dex
        bpl -
        ldz #0
        cli
        ldx #0
msg:    lda $ffff,x
        beq +
        jsr CHROUT
        inx
        bne msg
+       rts

go:
        +show_remember
        +show_machine
        ldx #$4f                    ; this page's bytes: 0
        lda #0
-       sta STATS,x
        dex
        bpl -
        sta frames
        sta frames+1
        sta drawn
        sta hand
        sta idle
        sta idle+1
        lda #1
        sta reset_req
!ifdef FIRST {                      ; a first stop built in (run.py, for a look at the first frames)
        lda #<FIRST
        sta STOPAT
        lda #>FIRST
        sta STOPAT+1
}
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette palette
        lda #$7f                    ; the clock: CIA 2, both latches $FFFF, B counts A's underflows
        sta $dd0d
        lda #0
        sta $dd0e
        sta $dd0f
        lda #$ff
        sta $dd04
        sta $dd05
        sta $dd06
        sta $dd07
        lda #$51
        sta $dd0f
        lda #$11
        sta $dd0e
        lda #$ff                    ; the joystick in port 2: CIA 1's port A, read
        sta $dc00
        sta $d610                   ; (a key waiting: dropped)
        jsr sound_init

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr vpage, MCP
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr mptr, MCP_MEMFORM
        lda #$0f                    ; (a byte of the window: $FFDF800 and on)
        sta win+3
        lda #$fd
        sta win+2
        lda #0
        sta lp+3
        ldz #MCP_RESET
        sta [ctrl],z                ; MRESET: the generator as it starts. (The table of rules stays)
        ldz #MCP_CRECORDS           ; the materials' records
        ldx #0
-       lda records,x
        sta [vpage],z
        inz
        inx
        cpx #32
        bne -
        ldz #MCP_MPLOADRST          ; the program, from entry 0
        sta [ctrl],z
        +dma dma_prog
        ldx #43                     ; the state memory, all of it that is used: 0
-       txa
        jsr setbank
        +dma dma_zero
        dex
        bpl -
        +wide MCPW_PCNT, (0 << 4) | (NPAIRS >> 8), NPAIRS & 255       ; C0: the pairs
        +wide MCPW_PCNT, (1 << 4) | (NLINKS >> 8), NLINKS & 255       ; C1: the links
        +wide MCPW_PCNT, (2 << 4) | (NPART >> 8), NPART & 255         ; C2: the particles
        +wide MCPW_PCNT, (3 << 4), LINK_TIMES                         ; C3: so many times over the links a step
        ldz #MCP_REGFORM + MCP_SETCTRL      ; rounding toward minus infinity: a place made from a number is its floor
        lda #1
        sta [ctrl],z
        lda #<(MCP_MEMFORM + MCPM_PSET * 64 + 4 * 4)         ; P3 = the grid's first word
        sta mptr
        lda #>(MCP_MEMFORM + MCPM_PSET * 64 + 4 * 4)
        sta mptr+1
        ldq c_grid
        stq [mptr]
        lda #<(MCP_MEMFORM + MCPM_PRUN * 64)                  ; (from here on mptr is PRUN's)
        sta mptr
        lda #>(MCP_MEMFORM + MCPM_PRUN * 64)
        sta mptr+1
        +wide MCPW_CSET, (MCPC_WORDS << 4) | (CWORDS >> 8), CWORDS & 255
        +wide MCPW_CSET, (MCPC_PAIRS << 4) | (CPAIRS >> 8), CPAIRS & 255
        +wide MCPW_CSET, (MCPC_STRIDE << 4) | (CSTRIDE >> 8), CSTRIDE & 255
        +wide MCPW_CSET, (MCPC_SEL << 4), $34                 ; a coin, a rare bit, the flag
        +wide MCPW_CSET, (MCPC_RATE << 4) | (CRATE >> 8), CRATE & 255
        +mcp_wait ctrl
        +border

; --------------------------------------------------------------- a frame
frame_loop:
        jsr read_clock
        stx t0
        sty t0+1
        phx
        phy
        lda reset_req               ; the cave (again) as it starts
        beq +
        jsr begin
        lda #0
        sta reset_req
+       lda #0
        sta nsfx
        jsr input
        jsr events                  ; all through the window, the unit idle

        ldq c_prun                  ; two passes of the particles' program: two steps
        stq [mptr]
        ldz #MCPW_CSTEP * 2         ; a pass for the liquids (the flag), with cut (frames & 1)
        lda frames
        and #1
        ora #$32
        sta [wide],z
        inz
        lda #LSTEPS
        sta [wide],z
        ldz #MCPW_CSTEP * 2         ; and three steps of the cells, the first with that cut: last, so that
        lda frames                  ;   CCHANGED is theirs
        and #1
        ora #$30
        sta [wide],z
        inz
        lda #CSTEPS
        sta [wide],z
        lda drawn                   ; meanwhile: the back wall into the frame buffer not shown
        clc
        adc #^FB0
        sta dma_bg + J_BANK
        sta dma_blit + J_BANK
        sta lp+2
        +dma dma_bg
        +mcp_wait ctrl
        ldz #MCP_STATUS             ; did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        ldz #MCP_CCHANGED
        lda [vpage],z
        sta CHANGED
        inz
        lda [vpage],z
        sta CHANGED+1

        jsr after                   ; what the program left; spells that hit
        jsr picture                 ; the cells over the back wall
        jsr draw                    ; the bodies, the grains, the spells, the explorer, the corner
        jsr sound
        ply
        plx
        stx t0
        sty t0+1
        jsr read_clock              ; the frame's work: the longest so far?
        stx t0+2
        sty t0+3
        sec
        lda t0
        sbc t0+2
        sta LAST
        lda t0+1
        sbc t0+3
        sta LAST+1
        cmp WORST+1
        bcc ++
        bne +
        lda LAST
        cmp WORST
        bcc ++
+       lda LAST
        sta WORST
        lda LAST+1
        sta WORST+1
        lda t                       ; (and the game's frame it was)
        sta WORST+2
        lda t+1
        sta WORST+3
++      lda drawn
        sta DRAWN
        lda hand
        sta HANDF
        lda health
        sta STATE
        lda rl
        sta STATE+1
        lda rl+1
        sta STATE+2
        lda jhp
        sta STATE+3
        lda spell
        sta STATE+4
        lda nq
        sta STATE+5
        inw t
        lda t
        sta SHOWT
        lda t+1
        sta SHOWT+1
        inw frames
        lda frames
        sta STATS+5
        lda frames+1
        sta STATS+6

        lda STOPAT                  ; a stop asked for at this frame?
        ora STOPAT+1
        beq +
        lda frames
        cmp STOPAT
        bne +
        lda frames+1
        cmp STOPAT+1
        bne +
        lda drawn                   ; on the screen meanwhile: the frame just drawn (the one compared),
        bne ++                      ;   the cells into the other buffer
        +show_scrnptr SCR0
        bra +++
++      +show_scrnptr SCR1
+++     jsr dump
        lda #1
        sta STOPPED
-       lda STOPPED
        bne -
+
        +border
        lda drawn                   ; the buffer just drawn is shown; the other is next
        bne +
        +show_scrnptr SCR0
        lda #1
        sta drawn
        jmp frame_loop
+       +show_scrnptr SCR1
        lda #0
        sta drawn
        jmp frame_loop

; ------------------------------------------------------------ the window
!zone window
; VBANK = A (keeps A, X, Y)
setbank:
        ldz #$0e
        sta [vpage],z
        rts

; the window at cell (cx, cy): VBANK, win; Z = 0
cellat: lda cx+1
        lsr
        lda cx
        ror
        lsr
        lsr
        jsr setbank
        lda cx
        and #7
        clc
        adc #$f8
        sta win+1
        lda cy
        sta win
        ldz #0
        rts

getcell:
        jsr cellat
        lda [win],z
        rts

putcell:                            ; (A: the byte)
        pha
        jsr cellat
        pla
        sta [win],z
        rts

; the window at particle X's record: VBANK, win (keeps X)
recbase:
        txa
        lsr
        lsr
        lsr
        lsr
        lsr
        clc
        adc #PBANK
        jsr setbank
        txa
        and #31
        lsr
        lsr
        clc
        adc #$f8
        sta win+1
        txa
        and #3
        asl
        asl
        asl
        asl
        asl
        asl
        sta win
        rts

; four bytes at (src) to the record at win, from its byte A (keeps X)
put4:   taz
        ldy #0
-       lda (src),y
        sta [win],z
        inz
        iny
        cpy #4
        bne -
        rts

; src = A + 4 * the 16-bit number at t0+2 (a float from a table of them)
fsrc:   lda t0+2
        asl
        sta t0
        lda t0+3
        rol
        sta t0+1
        asl t0
        rol t0+1
        rts

; src = FXY + 4 * (gx, 16 bits); = FXY + 4 * gy
src_gx: lda gx
        sta t0+2
        lda gx+1
        sta t0+3
        bra +
src_gy: lda gy
        sta t0+2
        lda #0
        sta t0+3
+       jsr fsrc
        clc
        lda t0
        adc #<FXY
        sta src
        lda t0+1
        adc #>FXY
        sta src+1
        rts

; src = FBYTE + 4 * gb
src_gb: lda gb
        sta t0+2
        lda #0
        sta t0+3
        jsr fsrc
        clc
        lda t0
        adc #<FBYTE
        sta src
        lda t0+1
        adc #>FBYTE
        sta src+1
        rts

; a random number in A: a 16-bit Galois shift register's low byte
!zone random
random: lsr rl+1
        ror rl
        bcc +
        lda rl+1
        eor #$b4
        sta rl+1
+       lda rl
        rts

; health less A, held at 0
!zone hurt
hurt:   sta t0+3
        lda health
        sec
        sbc t0+3
        bcs +
        lda #0
+       sta health
        rts

; ------------------------------------------------------------ the cave as it starts
!zone begin
begin:
        lda #0                      ; the scene's columns into the grid
        sta cx
        sta cx+1
        lda #<SCENE
        sta dma_col + J_SRC
        lda #>SCENE
        sta dma_col + J_SRC + 1
        lda #^SCENE
        sta dma_col + J_SRC + 2
.col:   lda cx+1
        lsr
        lda cx
        ror
        lsr
        lsr
        jsr setbank
        lda cx
        and #7
        clc
        adc #$f8
        sta dma_col + J_DST + 1
        lda #0
        sta dma_col + J_DST
        +dma dma_col
        clc
        lda dma_col + J_SRC
        adc #200
        sta dma_col + J_SRC
        bcc +
        inc dma_col + J_SRC + 1
+       inw cx
        lda cx
        cmp #<W
        bne .col
        lda cx+1
        cmp #>W
        bne .col
        ldx #PBANK + 3              ; the particles: nothing, then the bodies
-       txa
        jsr setbank
        +dma dma_zero
        dex
        cpx #PBANK - 1
        bne -
        lda #PBANK
        jsr setbank
        +dma dma_parts
        lda #0                      ; the links and the pairs into the vertex array, from its start
        ldz #4
        sta [vpage],z
        inz
        sta [vpage],z
        +dma dma_lists
        lda #0
        sta t
        sta t+1
        sta dead
        sta aim
        sta cool
        sta spell
        sta walking
        sta jtimer
        sta touch
        sta nq
        lda #<SCRIPT
        sta sp
        lda #>SCRIPT
        sta sp+1
        lda SCRIPT
        sta left
        lda #$e1
        sta rl
        lda #$ac
        sta rl+1
        lda #HEALTH
        sta health
        lda #1
        sta facing
        lda #7
        sta aim
        lda #JELLY_HP
        sta jhp
        lda #GRAINS
        sta cursor
        ldx #5
-       lda #1
        sta ALIVE,x
        lda #0
        sta BURN,x
        dex
        bpl -
        ldx #NPART - 1
        lda #0
-       sta GCOL,x
        sta BSPELL,x
        sta BLIFE,x
        dex
        bpl -
        jmp readall

; ------------------------------------------------------------ the input
!zone input
; joy: from a hand (joystick, W A S D and SPACE, the keys 1-3), or the script
input:  lda #0
        sta keys
        ldy #8                      ; the keys typed since the last frame
.typed: lda $d610
        beq .held
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       cmp #$31
        bcc .notn
        cmp #$34
        bcs .notn
        sec
        sbc #$30
        asl
        asl
        asl
        asl
        asl
        sta keys                    ; (32, 64, 96: spell 1, 2, 3)
        bra .next
.notn:  ora #$20                    ; R: the cave again
        cmp #$72
        bne .next
        lda #1
        sta reset_req
        lda #$80
        tsb keys
.next:  dey
        bne .typed
.held:  lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        and #$1f
        sta t0
        ldx #1                      ; the keyboard's matrix: column 1 W (row 1), A (2), S (5)
        stx $d614
        lda $d613
        eor #$ff
        sta t0+1
        and #$02
        beq +
        lda #J_UP
        tsb t0
+       lda t0+1
        and #$04
        beq +
        lda #J_LEFT
        tsb t0
+       lda t0+1
        and #$20
        beq +
        lda #J_DOWN
        tsb t0
+       ldx #2                      ; column 2: D (row 2)
        stx $d614
        lda $d613
        and #$04
        bne +
        lda #J_RIGHT
        tsb t0
+       ldx #7                      ; column 7: SPACE (row 4)
        stx $d614
        lda $d613
        and #$10
        bne +
        lda #J_FIRE
        tsb t0
+       lda t0                      ; a hand at it?
        ora keys
        beq .nohand
        lda #1
        sta hand
        lda #0
        sta idle
        sta idle+1
        bra .hand
.nohand:
        lda hand
        beq .script
        inw idle                    ; no hand for a while: the script, from the start
        lda idle
        cmp #<IDLE
        bne .hand
        lda idle+1
        cmp #>IDLE
        bne .hand
        lda #0
        sta hand
        lda #1
        sta reset_req
.hand:  lda keys
        and #$60
        ora t0
        sta joy
        rts
.script:
        jmp script

; the script's input for this frame (Host.script)
!zone script
script: ldy #1
        lda (sp),y
        sta joy
        dey
        lda (sp),y
        bne .counted
        lda joy                     ; until the explorer's feet are at column x
        and #J_RIGHT
        beq .leftw
        ldy #2                      ; (to the right: px >= x)
        lda PXL
        cmp (sp),y
        iny
        lda PXH
        sbc (sp),y
        bcs .there
        bra .out
.leftw: ldy #2                      ; (to the left: px <= x)
        lda (sp),y
        cmp PXL
        iny
        lda (sp),y
        sbc PXH
        bcc .out
.there: lda #1
        sta left
.counted:
        dec left
        bne .out
        ldy #0                      ; the next entry
        lda (sp),y
        beq +
        lda #2
        bra ++
+       lda #4
++      clc
        adc sp
        sta sp
        bcc +
        inc sp+1
+       ldy #0
        lda (sp),y
        bne .load
        iny
        lda (sp),y
        cmp #$ff
        bne .load
        lda #<SCRIPT                ; its end: from the start, and the cave again
        sta sp
        lda #>SCRIPT
        sta sp+1
        lda #1
        sta reset_req
.load:  ldy #0
        lda (sp),y
        sta left
.out:   lda joy
        rts

; ------------------------------------------------------------ what the game does (Host.events)
!zone events
events: lda health                  ; (hurt: the health lower after the events than before)
        pha
        jsr events_
        pla
        cmp health
        beq +
        bcc +
        lda #FX_HURT
        jsr sfx
+       rts

events_:
        lda joy
        lsr
        lsr
        lsr
        lsr
        lsr
        and #3
        beq +
        dec
        sta spell
+       lda dead
        beq .alive
        dec dead
        beq +
        jmp jelly
+       lda #HEALTH                 ; again at the start
        sta health
        ldx #PLAYER
        jsr recbase
        +wq R_X, F_START_X
        +wq R_Y, F_START_Y
        +wq R_OX, F_START_X
        +wq R_OY, F_START_Y
        +wq R_IX, F_ZERO
        +wq R_IY, F_ZERO
        +wq R_WANT, F_ZERO
        jmp jelly
.alive: lda #0                      ; across and down: -1, 0, 1
        sta ddx
        sta ddy
        lda joy
        and #J_RIGHT
        beq +
        inc ddx
+       lda joy
        and #J_LEFT
        beq +
        dec ddx
+       lda joy
        and #J_DOWN
        beq +
        inc ddy
+       lda joy
        and #J_UP
        beq +
        dec ddy
+       lda ddx
        beq +
        sta facing
+       ldx #PLAYER
        jsr recbase
        lda joy
        and #J_FIRE
        beq .walk
        lda #0                      ; casting: it stands
        sta walking
        +wq R_WANT, F_ZERO
        lda ddx
        ora ddy
        beq .straight
        lda ddy                     ; aim: by the stick, (dy + 1) * 3 + dx + 1
        inc
        sta t0
        asl
        clc
        adc t0
        clc
        adc ddx
        inc
        tax
        lda AIMOF,x
        bra .aimed
.straight:
        lda facing
        bmi +
        lda #0
        bra .aimed
+       lda #4
.aimed: sta aim
        lda cool
        bne +
        jsr cast
+       jmp .ctl
.walk:  lda ddx
        beq .stand
        lda #1
        sta walking
        lda ddx
        bmi +
        +wq R_WANT, F_WALK_R
        bra .paced
+       +wq R_WANT, F_WALK_L
        bra .paced
.stand: lda #0
        sta walking
        +wq R_WANT, F_ZERO
.paced: lda facing
        bmi +
        lda #7
        bra ++
+       lda #5
++      sta aim
        lda ddx                     ; a step now and then
        beq .nostep
        lda GND
        beq .nostep
        inc steps
        lda steps
        cmp #STEP_EVERY
        bne .stepped
        lda #0
        sta steps
        lda #FX_STEP
        jsr sfx
        bra .stepped
.nostep:
        lda #STEP_EVERY - 1
        sta steps
.stepped:
        ldx #PLAYER
        jsr recbase
        lda ddy
        bpl .ctl
        lda GND                     ; up: a jump from the ground, a stroke in a liquid
        beq +
        +wq R_IY, F_JUMP
        lda #FX_JUMP
        jsr sfx
        bra .ctl
+       lda INM
        cmp #WATER
        beq +
        cmp #OIL
        bne .ctl
+       +wq R_IY, F_SWIM
.ctl:   lda cool
        beq +
        dec cool
+       lda INM
        cmp #FIRE
        bne +
        lda #1
        jsr hurt
+       lda health
        beq +
        jmp jelly
+       lda #RESPAWN                ; it is gone: a puff of smoke, and out of the way until it comes again
        sta dead
        ldx #0
-       stx kb
        txa
        and #3
        sec
        sbc #2
        sta t0                      ; (signed)
        clc
        adc PXL
        sta cx
        lda #0
        bit t0
        bpl +
        lda #$ff
+       adc PXH
        sta cx+1
        txa
        lsr
        lsr
        asl
        sta t0
        sec
        lda PY
        sbc t0
        sec
        sbc #3
        sta cy
        jsr getcell
        bne +
        lda #SMOKE | 12 << 3
        sta [win],z
+       ldx kb
        inx
        cpx #8
        bne -
        ldx #PLAYER
        jsr recbase
        +wq R_X, F_OUT_X
        +wq R_Y, F_OUT_Y
        +wq R_OX, F_OUT_X
        +wq R_OY, F_OUT_Y
        +wq R_WANT, F_ZERO

; the jelly
jelly:  lda ALIVE+5
        bne +
        jmp crates
+       lda jtimer
        cmp #HOP_EVERY
        bcs +
        inc jtimer
+       sec                         ; the explorer from the jelly's middle
        lda PXL
        sbc PXL + JELLY + JRING
        sta ddx
        lda PXH
        sbc PXH + JELLY + JRING
        sta ddx+1
        sec
        lda PY
        sbc PY + JELLY + JRING
        sta ddy
        lda #0
        sbc #0
        sta ddy+1
        lda jtimer                  ; a hop toward it, now and then, when it is near and the jelly is down
        cmp #HOP_EVERY
        bcc .nohop
        lda dead
        bne .nohop
        jsr absdx
        lda t0+1
        bne .nohop
        lda t0
        cmp #120
        bcs .nohop
        ldx #JELLY
-       lda GND,x
        bne +
        inx
        cpx #JELLY + JRING + 1
        bne -
        bra .nohop
+       lda #0
        sta jtimer
        lda #FX_HOP
        jsr sfx
        ldx #JELLY
-       jsr recbase
        jsr .right
        bmi +
        +wq R_IX, F_HOP_R
        bra ++
+       +wq R_IX, F_HOP_L
++      +wq R_IY, F_HOP_UP
        inx
        cpx #JELLY + JRING + 1
        bne -
.nohop: lda touch
        beq +
        dec touch
+       lda dead                    ; touching it hurts, and pushes the explorer off
        bne .fire
        jsr absdx
        lda t0+1
        bne .fire
        lda t0
        cmp #8
        bcs .fire
        jsr absdy
        lda t0+1
        bne .fire
        lda t0
        cmp #10
        bcs .fire
        lda #1
        jsr hurt
        lda touch
        bne .fire
        lda #TOUCH_COOL
        sta touch
        ldx #PLAYER
        jsr recbase
        jsr .right
        bmi +
        +wq R_IX, F_KNOCK_R
        bra ++
+       +wq R_IX, F_KNOCK_L
++      +wq R_IY, F_KNOCK_UP
.fire:  ldx #JELLY                  ; in fire it burns
-       lda INM,x
        cmp #FIRE
        bne +
        lda jhp
        beq +
        dec jhp
+       inx
        cpx #JELLY + JRING + 1
        bne -
        lda jhp
        bne crates
        lda #5                      ; it melts: water
        ldx #WATER
        jsr break_body
        bra crates
.right: lda ddx+1                   ; N set: not to the right (ddx <= 0)
        bmi +
        lda ddx
        ora ddx+1
        beq +
        lda #0
        rts
+       lda #$80
        rts

; crates burn, barrels go off
crates: ldx #1
.crate: stx kb
        lda ALIVE,x
        beq .cnext
        jsr infire
        bcs .up
        ldx kb
        lda BURN,x
        beq .cnext
.up:    ldx kb
        inc BURN,x
        lda BURN,x
        cmp #BURN_TO_BREAK
        bcc .cnext
        txa
        ldx #EMBER
        jsr break_body
.cnext: ldx kb
        inx
        cpx #3
        bne .crate
.barrel:
        stx kb
        lda ALIVE,x
        beq .bnext
        jsr infire
        bcc .bnext
        ldx kb
        jsr setoff
.bnext: ldx kb
        inx
        cpx #5
        bne .barrel
        ; the blasts the last frame left, and these
        lda nq
        sta ntodo
        lda #0
        sta qi
.blast: lda qi
        cmp ntodo
        beq .done
        tax
        lda QX,x
        sta bx
        lda QXH,x
        sta bx+1
        lda QY,x
        sta by
        lda QK,x
        sta bkind
        lda QB,x
        bmi +
        jsr barrel_out
+       jsr blast
        inc qi
        bra .blast
.done:  ldx #0                      ; those that came meanwhile to the front
        ldy ntodo
-       cpy nq
        beq +
        lda QX,y
        sta QX,x
        lda QXH,y
        sta QXH,x
        lda QY,y
        sta QY,x
        lda QK,y
        sta QK,x
        lda QB,y
        sta QB,x
        inx
        iny
        bra -
+       stx nq
        rts

; t0 = |ddx|, |ddy| (16 bits)
absdx:  lda ddx
        sta t0
        lda ddx+1
        sta t0+1
        bra abs0
absdy:  lda ddy
        sta t0
        lda ddy+1
        sta t0+1
abs0:   bit t0+1
        bpl +
        sec
        lda #0
        sbc t0
        sta t0
        lda #0
        sbc t0+1
        sta t0+1
+       rts

; carry set: a particle of body kb stands in fire
infire: ldx kb
        lda GFIRST,x
        tax
        ldy kb
        lda GN,y
        sta gn
-       lda INM,x
        cmp #FIRE
        beq +
        inx
        dec gn
        bne -
        clc
        rts
+       sec
        rts

; barrel X goes off: at the next frame's start, a blast where it is
setoff: lda #0
        sta ALIVE,x
        lda GFIRST,x                ; its middle: between its first corner and its third
        tay
        ldx nq
        clc
        lda PXL,y
        adc PXL+2,y
        sta QX,x
        lda PXH,y
        adc PXH+2,y
        lsr
        sta QXH,x
        ror QX,x
        clc
        lda PY,y
        adc PY+2,y
        ror
        sta QY,x
        lda #2
        sta QK,x
        lda kb
        sta QB,x
        inc nq
        rts

; a barrel's oil thrown out, it gone: before its blast
barrel_out:
        ldx qi
        lda QB,x
        ldx #OIL | 3 << 3
        jsr break_body
        lda #0
        sta gi
-       lda bx                      ; grains of oil from two rows over its middle
        sta gx
        lda bx+1
        sta gx+1
        lda by
        sec
        sbc #2
        sta gy
        lda gi
        and #7
        asl
        asl
        asl
        ora #OIL
        sta gb
        lda gi
        and #3
        asl
        sec
        sbc #3
        sta bdx
        lda gi
        lsr
        lsr
        eor #$ff                    ; -(j >> 2) - 1
        sta bdy
        jsr grain_from
        inc gi
        lda gi
        cmp #BARREL_OIL
        bne -
        rts

; ------------------------------------------------------------ casting
!zone cast
cast:   lda aim                     ; the staff's tip
        tax
        lda TIPX,x
        sta t0
        clc
        adc PXL
        sta gx
        lda #0
        bit t0
        bpl +
        lda #$ff
+       adc PXH
        sta gx+1
        clc
        lda PY
        adc TIPY,x
        sta gy
        lda spell
        cmp #2
        bne .bolt
        lda #FX_HISS
        jsr sfx
        lda #HOSE_N                 ; water: two grains a frame
        sta gi
-       jsr random
        and #3
        sta t0
        lda aim
        asl
        asl
        ora t0
        sta t0+2
        lda #0
        sta t0+3
        asl t0+2                    ; x 8
        rol t0+3
        asl t0+2
        rol t0+3
        asl t0+2
        rol t0+3
        clc
        lda t0+2
        adc #<HOSEV
        sta gv
        lda t0+3
        adc #>HOSEV
        sta gv+1
        lda #WATER
        sta gb
        jsr spawn
        dec gi
        bne -
        rts
.bolt:  ldx #SPELLS                 ; a spell: in the first free slot
-       lda KIND_,x
        beq +
        inx
        cpx #SPELLS + NSPELL
        bne -
        rts
+       stx pi
        jsr recbase
        jsr src_gx
        +wq0 R_X
        +wq0 R_OX
        jsr src_gy
        +wq0 R_Y
        +wq0 R_OY
        lda spell                   ; its push: SPELLV + (spell * 8 + aim) * 8
        asl
        asl
        asl
        ora aim
        asl
        asl
        asl
        clc
        adc #<SPELLV
        sta src
        lda #>SPELLV
        adc #0
        sta src+1
        +wq0 R_IX
        clc
        lda src
        adc #4
        sta src
        bcc +
        inc src+1
+       +wq0 R_IY
        +wq R_KIND, F_K_SPELL
        lda spell
        bne +
        +wq R_GRAV, F_G_DIG
        bra ++
+       +wq R_GRAV, F_G_BALL
++      +wq R_VM, F_VM_SPELL
        +wq R_CTRL, F_ZERO
        +wq R_BUOY, F_ZERO
        +wq R_WANT, F_ZERO
        +wq R_STAT, F_ZERO
        ldx pi
        lda #$40
        sta KIND_,x
        ldy spell
        tya
        sta BSPELL,x
        lda RANGE,y
        sta BLIFE,x
        lda COOL,y
        sta cool
        lda spell                   ; (FX_ZAP, FX_WHOOSH)
        jmp sfx

; ------------------------------------------------------------ grains
!zone spawn
; a grain at cell (gx, gy) with the byte gb, pushed by (gv): into the next
; free slot. Carry set if there was one. Keeps gx, gy, cx, cy
spawn:  lda #NPART - GRAINS
        sta gn
.try:   ldx cursor
        inx
        cpx #NPART
        bne +
        ldx #GRAINS
+       ldy cursor
        stx cursor
        lda KIND_,y
        beq .free
        dec gn
        bne .try
        clc
        rts
.free:  sty pj                      ; its record: the template's, its place, push and byte put in,
        jsr src_gx                  ;   and all 64 bytes into the window by one DMA job
        ldy #3
-       lda (src),y
        sta GTEMP + R_X,y
        sta GTEMP + R_OX,y
        dey
        bpl -
        jsr src_gy
        ldy #3
-       lda (src),y
        sta GTEMP + R_Y,y
        sta GTEMP + R_OY,y
        dey
        bpl -
        ldy #7
-       lda (gv),y
        sta GTEMP + R_IX,y
        dey
        bpl -
        jsr src_gb
        ldy #3
-       lda (src),y
        sta GTEMP + R_CARRY,y
        dey
        bpl -
        ldx pj
        jsr recbase
        lda win
        sta dma_grec + J_DST
        lda win+1
        sta dma_grec + J_DST + 1
        +dma dma_grec
        ldx pj
        lda #$40
        sta KIND_,x
        lda gb
        sta GCOL,x
        sec
        rts

; a grain from a blast at its column bdx and row bdy from the middle,
; pushed outward (the blast's table of 9 x 9 pushes, a little jittered)
grain_from:
        jsr random
        sta t0+1
        and #3
        tax
        clc
        lda bdx
        adc JIT,x
        jsr clamp4
        sta t0+2                    ; ix
        lda t0+1
        lsr
        lsr
        and #3
        tax
        clc
        lda bdy
        adc JIT,x
        jsr clamp4
        sta t0+3                    ; iy
        jmp push_at

; A (signed) held to -4 to 4 (its own sign: not the flags it comes with)
clamp4: cmp #$80
        bcs +
        cmp #5
        bcc ++
        lda #4
        rts
+       cmp #$fc
        bcs ++
        lda #$fc
++      rts

; gv = BLASTV + bkind * 648 + ((iy + 4) * 9 + ix + 4) * 8, then the grain
push_at:
        jsr bpush
        jmp spawn
bpush:  lda t0+3                    ; (iy + 4) * 9 + ix + 4
        clc
        adc #4
        sta t0
        asl
        asl
        asl
        clc
        adc t0
        clc
        adc t0+2
        clc
        adc #4
        sta t0
        lda #0
        sta t0+1
        asl t0                      ; x 8
        rol t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        ldx bkind
        clc
        lda t0
        adc BV_LO,x
        sta gv
        lda t0+1
        adc BV_HI,x
        sta gv+1
        rts

; body A falls apart: its particles are grains that leave the byte X, its
; links cut and its pairs made a particle with itself
!zone break
break_body:
        sta kb
        stx gb
        tax
        lda #0
        sta ALIVE,x
        txa                         ; its links' stiffness 0 (CUTPTR: two words a body, CUTN two bytes)
        asl
        tax
        lda CUTN,x
        sta gn
        lda CUTN+1,x
        sta gi
        txa
        asl
        tax
        lda CUTPTR,x
        sta t0
        lda CUTPTR+1,x
        sta t0+1
        lda CUTPTR+2,x
        sta gv
        lda CUTPTR+3,x
        sta gv+1
        ldy #0
-       ldz #4                      ; VINPTR
        lda (t0),y
        sta [vpage],z
        iny
        inz
        lda (t0),y
        sta [vpage],z
        iny
        ldz #0
        lda #0
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        dec gn
        bne -
        ldy #0
-       ldz #4                      ; its pairs: the second pointer = the first
        lda (gv),y
        sta [vpage],z
        iny
        inz
        lda (gv),y
        sta [vpage],z
        iny
        ldz #0
        lda (gv),y
        sta [vpage],z
        iny
        lda (gv),y
        sta [vpage],z
        iny
        bne +
        inc gv+1
+       dec gi
        bne -
        jsr src_gb                  ; its particles: grains
        ldx kb
        lda GN,x
        sta gn
        lda GFIRST,x
        tax
-       phx
        jsr recbase
        +wq R_KIND, F_K_GRAIN
        +wq R_GRAV, F_G_GRAIN
        +wq R_VM, F_VM_GRAIN
        +wq R_CTRL, F_ZERO
        +wq R_HALVES, F_ZERO
        jsr src_gb
        +wq0 R_CARRY
        plx
        lda #$40
        sta KIND_,x
        lda gb
        sta GCOL,x
        inx
        dec gn
        bne -
        rts

; ------------------------------------------------------------ a blast
!zone blast
; at (bx, by) of kind bkind: cells in a disc made empty, grains, fire;
; bodies near pushed, harmed, set off
blast:  lda bkind                   ; (FX_DIG, FX_BURST, FX_BOOM)
        clc
        adc #FX_DIG
        jsr sfx
        ldx bkind
        lda B_R,x
        sta br
        lda B_GRAINS,x
        sta bleft
        lda B_SHIFT,x
        sta bsh
        lda SPAN_LO,x
        sta spanp
        lda SPAN_HI,x
        sta spanp+1
        lda br                      ; by columns: a column is one place in the window, a cell
        neg                         ;   one byte of it (Z its row)
        sta bdx
.colm:  lda bdx                     ; x = bx + bdx
        sta t0
        clc
        adc bx
        sta cx
        lda #0
        bit t0
        bpl +
        lda #$ff
+       adc bx+1
        sta cx+1
        bmi .cnextc
        bne +
        lda cx
        cmp #3
        bcc .cnextc
        bra .in
+       lda cx                      ; (x > 255: 316 the last)
        cmp #<(W - 3)
        bcs .cnextc
.in:    lda bdx
        clc
        adc br
        tay
        lda (spanp),y
        sta bspan
        neg
        sta bdy
        lda cx+1                    ; the column's place in the window
        lsr
        lda cx
        ror
        lsr
        lsr
        sta colbank
        lda cx
        and #7
        clc
        adc #$f8
        sta colhi
        jsr .recol
.cell:  clc                         ; y = by + bdy
        lda by
        adc bdy
        sta cy
        cmp #3
        bcc .cnext
        cmp #H - 3
        bcs .cnext
        taz
        lda [win],z
        sta cv
        and #7
        asl
        tax
        jmp (.what,x)
.cnext: lda bdy
        cmp bspan
        beq .cnextc
        inc bdy
        bra .cell
.cnextc:
        lda bdx
        cmp br
        beq .bodies
        inc bdx
        jmp .colm
.bodies:
        jmp bodies
; the window at the blast's column again, Z its row
.recol: lda colbank
        jsr setbank
        lda colhi
        sta win+1
        lda #0
        sta win
        ldz cy
        rts
.what:  !word .empty, .rock, .wood, .loose, .loose, .loose, .cnext, .cnext

.rock:  lda cv
        and #$f8
        cmp #BEDROCK << 3
        beq .cnext
        cmp #DENSE << 3
        bcc +
        lda bkind
        cmp #2
        bne .cnext
+       lda #EMPTY
        sta [win],z
        jsr random
        cmp #20
        bcs .cnext
        lda bleft
        beq .cnext
        lda cv
        and #$38
        ora #SAND
        sta gb
        jsr .grain
        bcc .cnext
        dec bleft
        bra .cnext
.cn:    jmp .cnext
.wood:  lda bkind
        beq +
        lda #EMBER
        sta [win],z
        bra .cn
+       lda #EMPTY                  ; (dug: sawdust, which falls)
        sta [win],z
        jsr random
        cmp #64
        bcs .cn
        lda bleft
        beq .cn
        lda #SAWDUST
        sta gb
        jsr .grain
        bcc .cn
        dec bleft
        bra .cn
.loose: lda bleft
        beq .cn
        lda cv
        sta gb
        jsr .grain
        bcc .cn
        dec bleft
        lda #EMPTY
        sta [win],z
        jmp .cnext
.empty: lda bkind
        beq +
        jsr random
        cmp #128
        bcs .cnext2
        lda #EMBER
        sta [win],z
        jmp .cnext
+       jsr random
        cmp #24
        bcs .cnext2
        lda #SMOKE | 6 << 3
        sta [win],z
.cnext2:
        jmp .cnext
.grain: lda cx                      ; a grain from this cell (keeps cx, cy; the column's window again after)
        sta gx
        lda cx+1
        sta gx+1
        lda cy
        sta gy
        jsr grain_from
        php
        jsr .recol
        plp
        rts

; the bodies near the blast
bodies: lda br
        asl
        sta gn                      ; (the reach: twice the radius)
        lda #0
        sta kb
.body:  ldx kb
        lda ALIVE,x
        bne +
        jmp .bnext
+       lda #0
        sta near
        lda GN,x
        sta gi
        lda GFIRST,x
        sta pi
.part:  ldx pi
        sec                         ; dx, dy from the middle
        lda PXL,x
        sbc bx
        sta ddx
        lda PXH,x
        sbc bx+1
        sta ddx+1
        sec
        lda PY,x
        sbc by
        sta ddy
        lda #0
        sbc #0
        sta ddy+1
        jsr absdx
        lda t0+1
        bne .pnext
        lda t0
        cmp gn
        beq +
        bcs .pnext
+       jsr absdy
        lda t0+1
        bne .pnext
        lda t0
        cmp gn
        beq +
        bcs .pnext
+       lda #1
        sta near
        jsr .push
.pnext: inc pi
        dec gi
        beq +
        jmp .part
+
        lda near
        bne +
        jmp .bnext
+       lda kb                      ; what it does to each
        bne .notp
        lda dead                    ; the explorer: harmed if it is right in it
        beq +
        jmp .bnext
+
        sec
        lda PXL
        sbc bx
        sta ddx
        lda PXH
        sbc bx+1
        sta ddx+1
        sec
        lda PY
        sbc #5
        sta t0
        sec
        lda t0
        sbc by
        sta ddy
        lda #0
        sbc #0
        sta ddy+1
        lda br
        clc
        adc #3
        sta gn+0                    ; (r + 3)
        jsr absdx
        lda t0+1
        bne .reach
        lda t0
        cmp gn
        beq +
        bcs .reach
+       lda br
        clc
        adc #6
        sta gn
        jsr absdy
        lda t0+1
        bne .reach
        lda t0
        cmp gn
        beq +
        bcs .reach
+       ldx bkind
        lda B_HARM,x
        jsr hurt
.reach: lda br                      ; (the reach again)
        asl
        sta gn
        bra .bnext
.notp:  cmp #3
        bcs .notc
        lda bkind                   ; a crate: a barrel's blast breaks it to embers, a spark to wood,
        cmp #2                      ;   fire sets it burning
        bne +
        lda kb
        ldx #EMBER
        jsr break_body
        bra .reach
+       cmp #0
        bne +
        lda kb
        ldx #SAWDUST
        jsr break_body
        bra .reach
+       ldx kb
        lda BURN,x
        clc
        adc #BURN_TO_BREAK / 2
        sta BURN,x
        bra .bnext
.notc:  cmp #5
        bcs .jel
        ldx kb                      ; a barrel: it goes off, at the next frame
        jsr setoff
        bra .reach
.jel:   ldx bkind                   ; the jelly: hurt
        lda jhp
        sec
        sbc B_JELLY,x
        bcs +
        lda #0
+       sta jhp
.bnext: inc kb
        lda kb
        cmp #6
        beq +
        jmp .body
+       rts

; particle pi pushed outward from the blast's middle
.push:
        lda ddx                     ; its push: by where it is, shifted and held to -4 to 4
        ldx bsh
-       cmp #$80
        ror
        dex
        bne -
        jsr clamp4
        sta t0+2
        lda ddy
        ldx bsh
-       cmp #$80
        ror
        dex
        bne -
        jsr clamp4
        sta t0+3
        jsr bpush
!ifdef DEBUG {
        ldy $037f                   ; (debug: particle, dx, dy, ix, iy, gv)
        lda pi
        sta $0380,y
        lda ddx
        sta $0381,y
        lda ddy
        sta $0382,y
        lda t0+2
        sta $0383,y
        lda t0+3
        sta $0384,y
        lda gv
        sta $0385,y
        lda gv+1
        sta $0386,y
        lda bkind
        sta $0387,y
        tya
        clc
        adc #8
        and #$3f
        sta $037f
}
        lda gv
        sta src
        lda gv+1
        sta src+1
        ldx pi
        jsr recbase
        +wq0 R_IX
        clc
        lda src
        adc #4
        sta src
        bcc +
        inc src+1
+       +wq0 R_IY
        rts

; ------------------------------------------------------------ after the MCP (Host.after)
!zone after
; what the program left: each particle's pixel, what it stands in, whether
; it is on the ground, what it is
readall:
        ldx #0
.one:   txa
        and #31
        bne +
        txa
        lsr
        lsr
        lsr
        lsr
        lsr
        clc
        adc #PBANK
        jsr setbank
        lda #$f8
        sta win+1
        lda #0
        sta win
+       ldz #R_PIX
        lda [win],z
        sta PXL,x
        inz
        lda [win],z
        sta PXH,x
        inz
        lda [win],z
        sta PY,x
        ldz #R_STAT
        lda [win],z
        lsr
        lsr
        lsr
        lsr
        sta INM,x
        ldz #R_STAT + 2
        lda [win],z
        sta GND,x
        ldz #R_KIND + 3
        lda [win],z
        sta KIND_,x
        clc
        lda win
        adc #64
        sta win
        bcc +
        inc win+1
+       inx
        cpx #NPART
        bne .one
        rts

after:  jsr readall
        ldx #SPELLS
.spell: stx pi
        lda KIND_,x
        bne +
        jmp .snext
+       cmp #$bf                    ; it hit rock, wood, sand or a liquid
        beq .hit
        lda #1                      ; or a body it flies into
        sta kb
.body:  ldx kb
        lda ALIVE,x
        beq .bn
        lda GN,x
        sta gn
        lda GFIRST,x
        tay
-       ldx pi
        sec
        lda PXL,x
        sbc PXL,y
        sta t0
        lda PXH,x
        sbc PXH,y
        sta t0+1
        jsr abs0
        lda t0+1
        bne +
        lda t0
        cmp #3
        bcs +
        ldx pi
        sec
        lda PY,x
        sbc PY,y
        bcs ++
        neg
++      cmp #3
        bcc .hit
+       iny
        dec gn
        bne -
.bn:    inc kb
        lda kb
        cmp #6
        bne .body
        ldx pi                      ; on it flies, until it fizzles
        dec BLIFE,x
        bne .snext
        jsr .gone
        lda PXL,x
        sta cx
        lda PXH,x
        sta cx+1
        lda PY,x
        sta cy
        jsr getcell
        bne .snext
        lda #SMOKE | 8 << 3
        sta [win],z
        bra .snext
.hit:   ldx pi                      ; a blast here at the next frame's start
        ldy nq
        lda PXL,x
        sta QX,y
        lda PXH,x
        sta QXH,y
        lda PY,x
        sta QY,y
        lda BSPELL,x
        beq +
        lda #1
+       sta QK,y
        lda #$ff
        sta QB,y
        inc nq
        jsr .gone
.snext: ldx pi
        inx
        cpx #SPELLS + NSPELL
        beq +
        jmp .spell
+       rts
.gone:  ldx pi                      ; its slot free (keeps X = pi)
        jsr recbase
        +wq R_KIND, F_ZERO
        ldx pi
        lda #0
        sta KIND_,x
        rts

; ------------------------------------------------------------ the screen
!zone picture
; the cells to the frame buffer that is not shown, over the back wall: the
; jobs' destinations are the first buffer's; their bank is written into each
picture:
        lda #<(dma_pic + JOB)       ; (a bank's first job sets VBANK: not one of them)
        sta src
        lda #>(dma_pic + JOB)
        sta src+1
        lda drawn
        clc
        adc #^FB0
        sta t0+2
        ldx #BANKS
--      ldz #8
-       ldy #J_BANK
        lda t0+2
        sta (src),y
        clc
        lda src
        adc #JOB
        sta src
        bcc +
        inc src+1
+       dez
        bne -
        clc
        lda src
        adc #JOB
        sta src
        bcc +
        inc src+1
+       dex
        bne --
        +dma dma_pic
        rts

; the grid out, at a stop: into the frame buffer not drawn last (not on the screen then), by columns of 200 bytes
!zone dump
dump:   lda #0
        sta cx
        sta cx+1
        lda drawn
        eor #1
        clc
        adc #^FB0
        sta dma_col + J_DST + 2
        lda #<FB0
        sta dma_col + J_DST
        lda #>FB0
        sta dma_col + J_DST + 1
        lda #0
        sta dma_col + J_SRC
        lda #$0d                    ; (the window: $FFDF800 + ...)
        sta dma_col + J_SRC + 2
        lda #$ff
        sta dma_col_src_mb
        lda #$00
        sta dma_col_dst_mb
.col:   lda cx+1
        lsr
        lda cx
        ror
        lsr
        lsr
        jsr setbank
        lda cx
        and #7
        clc
        adc #$f8
        sta dma_col + J_SRC + 1
        +dma dma_col
        clc
        lda dma_col + J_DST
        adc #200
        sta dma_col + J_DST
        bcc +
        inc dma_col + J_DST + 1
+       inw cx
        lda cx
        cmp #<W
        bne .col
        lda cx+1
        cmp #>W
        bne .col
        lda #<SCENE                 ; (the job as begin wants it)
        sta dma_col + J_SRC
        lda #>SCENE
        sta dma_col + J_SRC + 1
        lda #^SCENE
        sta dma_col + J_SRC + 2
        lda #$00
        sta dma_col_src_mb
        lda #$ff
        sta dma_col_dst_mb
        lda #$0d
        sta dma_col + J_DST + 2
        rts

!zone draw
; the bodies, the grains, the spells, the explorer, the corner
draw:   ldx #1                      ; the crates: edges and diagonals
.crate: stx kb
        lda ALIVE,x
        bne +
        jmp .cnext
+       lda BURN,x
        beq +
        lda #C_CRATE_D
        sta t0+2
        lda #C_INK
        sta t0+3
        bra ++
+       lda #C_CRATE
        sta t0+2
        lda #C_CRATE_D
        sta t0+3
++      lda GFIRST,x
        sta pi
        lda #2
        sta lth
        lda t0+2
        sta lcol
        ldx pi
        ldy pi
        iny
        jsr pline                   ; 0-1
        ldx pi
        inx
        ldy pi
        iny
        iny
        jsr pline                   ; 1-2
        ldx pi
        inx
        inx
        ldy pi
        iny
        iny
        iny
        jsr pline                   ; 2-3
        ldx pi
        inx
        inx
        inx
        ldy pi
        jsr pline                   ; 3-0
        lda #1
        sta lth
        lda t0+3
        sta lcol
        ldx pi
        ldy pi
        iny
        iny
        jsr pline                   ; 0-2
        ldx pi
        inx
        ldy pi
        iny
        iny
        iny
        jsr pline                   ; 1-3
.cnext: ldx kb
        inx
        cpx #3
        beq .barrels
        jmp .crate
.barrels:
        stx kb
        lda ALIVE,x
        bne +
        jmp .bnext
+       lda GFIRST,x
        sta pi
        tax                         ; the middle: from between corners 0 and 1 to between 3 and 2, 4 thick
        ldy pi
        iny
        jsr mid1
        stx t0
        lda lx0
        sta lx1
        lda lx0+1
        sta lx1+1
        lda ly0
        sta ly1
        ldx pi
        inx
        inx
        inx
        ldy pi
        iny
        iny
        jsr mid1
        jsr swapl
        lda #4
        sta lth
        lda #C_BARREL
        sta lcol
        jsr line
        lda #1
        sta lth
        lda #C_BARREL_D
        sta lcol
        ldx pi
        ldy pi
        iny
        iny
        iny
        jsr pline                   ; 0-3
        ldx pi
        inx
        ldy pi
        iny
        iny
        jsr pline                   ; 1-2
        ldx pi
        ldy pi
        iny
        jsr pline                   ; 0-1
        ldx pi
        inx
        inx
        inx
        ldy pi
        iny
        iny
        jsr pline                   ; 3-2
        ldx pi                      ; its band: a quarter down
        ldy pi
        iny
        iny
        iny
        jsr quarter
        lda lx0
        sta lx1
        lda lx0+1
        sta lx1+1
        lda ly0
        sta ly1
        ldx pi
        inx
        ldy pi
        iny
        iny
        jsr quarter
        jsr swapl
        lda #C_BAND
        sta lcol
        jsr line
.bnext: ldx kb
        inx
        cpx #5
        beq +
        jmp .barrels
+       jsr jelly_draw
        jsr grains_draw
        jsr spells_draw
        jsr player_draw
        jmp corner

; the line's two ends swapped (the second was made first)
swapl:  ldx #2
-       lda lx0,x
        ldy lx1,x
        sta lx1,x
        sty lx0,x
        dex
        bpl -
        rts

; (lx0, ly0) = the middle of particles X and Y
mid1:   clc
        lda PXL,x
        adc PXL,y
        sta lx0
        lda PXH,x
        adc PXH,y
        lsr
        sta lx0+1
        ror lx0
        clc
        lda PY,x
        adc PY,y
        ror
        sta ly0
        rts

; (lx0, ly0) = (3 * particle X + particle Y) / 4
quarter:
        lda PXL,x
        sta t0
        lda PXH,x
        sta t0+1
        asl t0                      ; x 2
        rol t0+1
        clc
        lda t0
        adc PXL,x
        sta t0
        lda t0+1
        adc PXH,x
        sta t0+1                    ; x 3
        clc
        lda t0
        adc PXL,y
        sta lx0
        lda t0+1
        adc PXH,y
        lsr
        ror lx0
        lsr
        ror lx0
        sta lx0+1
        lda PY,x
        sta t0
        lda #0
        sta t0+1
        asl t0
        rol t0+1
        clc
        lda t0
        adc PY,x
        sta t0
        lda t0+1
        adc #0
        sta t0+1
        clc
        lda t0
        adc PY,y
        sta t0
        lda t0+1
        adc #0
        lsr
        ror t0
        lsr
        ror t0
        lda t0
        sta ly0
        rts

; a line from particle X's pixel to particle Y's, lth thick, in lcol
pline:  lda PXL,x
        sta lx0
        lda PXH,x
        sta lx0+1
        lda PY,x
        sta ly0
        lda PXL,y
        sta lx1
        lda PXH,y
        sta lx1+1
        lda PY,y
        sta ly1
        jmp line

; the jelly: spokes from its middle, its ring, its eyes looking at the explorer
jelly_draw:
        lda ALIVE+5
        bne +
        rts
+       lda #3
        sta lth
        lda #C_JELLY
        sta lcol
        lda #JELLY
        sta pi
-       ldx #JELLY + JRING
        ldy pi
        jsr pline
        inc pi
        lda pi
        cmp #JELLY + JRING
        bne -
        lda #1
        sta lth
        lda #C_JELLY_D
        sta lcol
        lda #JELLY
        sta pi
-       ldx pi
        txa
        inc
        cmp #JELLY + JRING
        bne +
        lda #JELLY
+       tay
        jsr pline
        inc pi
        lda pi
        cmp #JELLY + JRING
        bne -
        lda #0                      ; look = 1 if the explorer is to the right
        sta t0+2
        sec
        lda PXL + JELLY + JRING
        sbc PXL
        lda PXH + JELLY + JRING
        sbc PXH
        bpl +                       ; (px[m] - px[0] < 0: it is to the right)
        bra ++
+       ldy #0
        bra +++
++      ldy #1
+++     sty t0+2
        ldx #JELLY + JRING
        ldy #$fe                    ; the eyes at -2 and 1
        jsr .eye
        ldy #1
.eye:   sty t0+3
        lda PY,x
        sec
        sbc #2
        sta ly0
        tya
        jsr .at
        lda #C_WHITE
        sta lcol
        jsr pset
        inw lx0
        jsr pset
        inc ly0
        lda t0+3
        clc
        adc t0+2
        jsr .at
        lda #C_INK
        sta lcol
        jmp pset
.at:    sta t0                      ; lx0 = px[X] + A (signed)
        clc
        adc PXL,x
        sta lx0
        lda #0
        bit t0
        bpl +
        lda #$ff
+       adc PXH,x
        sta lx0+1
        rts

; the grains in flight: a pixel each in the byte it carries
grains_draw:
        ldx #0
-       lda KIND_,x
        cmp #$40
        bne +
        cpx #NBODY
        bcc ++
        cpx #GRAINS
        bcc +
++      lda PXL,x
        sta lx0
        lda PXH,x
        sta lx0+1
        lda PY,x
        sta ly0
        lda GCOL,x
        sta lcol
        phx
        jsr pset
        plx
+       inx
        cpx #NPART
        bne -
        rts

; the spells in flight
spells_draw:
        ldx #SPELLS
-       lda KIND_,x
        cmp #$40
        bne +
        stx pi
        sec
        lda PXL,x
        sbc #1
        sta px
        lda PXH,x
        sbc #0
        sta px+1
        lda PY,x
        sec
        sbc #1
        sta py
        lda BSPELL,x
        clc
        adc #SPR_B
        tax
        jsr blit
        ldx pi
+       inx
        cpx #SPELLS + NSPELL
        bne -
        rts

; the explorer, its staff toward where it aims and the staff's glowing tip
player_draw:
        lda dead
        beq +
        rts
+       lda GND                     ; its picture: in the air, walking, standing
        bne +
        lda #3
        bra ++
+       lda walking
        beq +
        lda t+1
        lsr
        lda t
        ror
        lsr
        lsr
        and #1
        eor #1
        inc                         ; ((t >> 3) & 1: 1 walk1, else 2 walk2)
        bra ++
+       lda #0
++      clc
        adc #SPR_P
        tax
        lda PY
        sec
        sbc #11
        sta py
        lda facing
        bmi +
        sec
        lda PXL
        sbc #4
        sta px
        lda PXH
        sbc #0
        sta px+1
        jsr blit
        bra ++
+       sec
        lda PXL
        sbc #3
        sta px
        lda PXH
        sbc #0
        sta px+1
        jsr blit_back
++      lda PXL                     ; the staff
        sta lx0
        lda PXH
        sta lx0+1
        lda PY
        sec
        sbc #4
        sta ly0
        ldx aim
        lda TIPX,x
        sta t0
        clc
        adc PXL
        sta lx1
        lda #0
        bit t0
        bpl +
        lda #$ff
+       adc PXH
        sta lx1+1
        clc
        lda PY
        adc TIPY,x
        sta ly1
        lda #1
        sta lth
        lda #C_STAFF
        sta lcol
        jsr line
        lda lx1
        sta lx0
        lda lx1+1
        sta lx0+1
        lda ly1
        sta ly0
        lda #C_GLOW
        sta lcol
        jmp pset

; the corner: the spells' icons, the chosen one framed, the health
corner: ldx #0
-       phx
        txa
        sta t0
        asl
        asl
        clc
        adc t0
        asl
        clc
        adc t0                      ; 11 * s
        clc
        adc #6
        sta px
        lda #0
        sta px+1
        lda #5
        sta py
        txa
        clc
        adc #SPR_I
        tax
        jsr blit
        plx
        inx
        cpx #3
        bne -
        lda spell                   ; its frame: 5 + 11 s to 14 + 11 s, rows 4 to 13
        sta t0
        asl
        asl
        clc
        adc t0
        asl
        clc
        adc t0
        clc
        adc #5
        sta t0+2
        lda #C_GLOW
        sta lcol
        lda #0
        sta lx0+1
        ldx #0
-       txa
        clc
        adc t0+2
        sta lx0
        lda #4
        sta ly0
        jsr pset
        lda #13
        sta ly0
        jsr pset
        inx
        cpx #10
        bne -
        ldx #4
-       stx ly0
        lda t0+2
        sta lx0
        jsr pset
        lda t0+2
        clc
        adc #9
        sta lx0
        jsr pset
        inx
        cpx #14
        bne -
        ldx #0                      ; the health: rows 8 and 9, columns 42 to 77
-       txa
        clc
        adc #42
        sta lx0
        txa
        asl
        cmp health
        lda #C_HEALTH
        bcc +
        lda #C_HEALTH_D
+       sta lcol
        lda #8
        sta ly0
        jsr pset
        inc ly0
        jsr pset
        inx
        cpx #36
        bne -
        rts

; the pixel (lx0, ly0) = lcol, in the frame buffer drawn (keeps X, Y)
!zone pset
pset:   phy
        lda lx0+1                   ; lp = (x >> 3) * 1600 + y * 8 + (x & 7)
        lsr
        lda lx0
        ror
        lsr
        lsr
        asl
        tay
        lda ly0
        sta lp
        lda #0
        asl lp
        rol
        asl lp
        rol
        asl lp
        rol
        sta lp+1
        lda lx0
        and #7
        ora lp
        clc
        adc COLBASE,y
        sta lp
        lda lp+1
        adc COLBASE+1,y
        sta lp+1
        ldz #0
        lda lcol
        sta [lp],z
        ply
        rts

; a line from (lx0, ly0) to (lx1, ly1) in lcol, lth pixels thick: lth lines
; side by side (one above the other if it goes more across than down), each
; from point to point by whole pixels, the frame buffer's address going
; along. Nothing if it is longer than 127 pixels either way
!zone line
line:   sec                         ; across: how far, and which way
        lda lx1
        sbc lx0
        sta adx
        lda lx1+1
        sbc lx0+1
        beq .right
        cmp #$ff
        bne .none
        lda #$ff
        sta sx
        sec
        lda #0
        sbc adx
        sta adx
        beq .none
        bra +
.right: lda #1
        sta sx
+       lda adx
        bmi .none
        sec                         ; down: how far, and which way
        lda ly1
        sbc ly0
        bcs .down
        eor #$ff
        adc #1
        sta ady
        lda #$ff
        sta sy
        bra +
.down:  sta ady
        lda #1
        sta sy
+       lda ady
        bpl +
.none:  rts
+       lda lth                     ; the first of the lines: half the thickness to one side
        lsr
        eor #$ff
        clc
        adc #1
        sta lo
        lda lth
        sta lk
.each:  lda lx0                     ; where this one starts
        sta xs
        lda lx0+1
        sta xs+1
        lda ly0
        sta ys
        lda adx
        cmp ady
        bcc .tall
        clc                         ; (more across: the lines one above the other)
        lda ys
        adc lo
        sta ys
        bra .addr
.tall:  clc                         ; (more down: side by side)
        lda xs
        adc lo
        sta xs
        lda lo
        bpl +
        lda xs+1
        adc #$ff
        sta xs+1
        bra .addr
+       lda xs+1
        adc #0
        sta xs+1
.addr:  lda xs+1                    ; lp = (xs >> 3) * 1600 + ys * 8 + (xs & 7)
        lsr
        lda xs
        ror
        lsr
        lsr
        asl
        tay
        lda ys
        sta lp
        lda #0
        asl lp
        rol
        asl lp
        rol
        asl lp
        rol
        sta lp+1
        lda xs
        and #7
        sta xl
        ora lp
        clc
        adc COLBASE,y
        sta lp
        lda lp+1
        adc COLBASE+1,y
        sta lp+1
        ldz #0
        lda adx
        cmp ady
        bcc .steep
        lsr                         ; more across: a pixel a column, a row on when the error says so
        sta err
        ldx adx
        inx
-       lda lcol
        sta [lp],z
        sec
        lda err
        sbc ady
        bcs +
        adc adx
        sta err
        jsr .stepy
        bra ++
+       sta err
++      jsr .stepx
        dex
        bne -
        bra .next
.steep: lda ady                     ; more down: a pixel a row
        lsr
        sta err
        ldx ady
        inx
-       lda lcol
        sta [lp],z
        sec
        lda err
        sbc adx
        bcs +
        adc ady
        sta err
        jsr .stepx
        bra ++
+       sta err
++      jsr .stepy
        dex
        bne -
.next:  inc lo
        dec lk
        beq +
        jmp .each
+       rts
.stepy: lda sy                      ; a row down is 8 bytes on
        bmi +
        clc
        lda lp
        adc #8
        sta lp
        bcc ++
        inc lp+1
        rts
+       sec
        lda lp
        sbc #8
        sta lp
        bcs ++
        dec lp+1
++      rts
.stepx: lda sx                      ; a column on is a byte on, or, into the next character, 1,593
        bmi .left
        inc xl
        lda xl
        and #7
        beq +
        inw lp
        rts
+       clc
        lda lp
        adc #<1593
        sta lp
        lda lp+1
        adc #>1593
        sta lp+1
        rts
.left:  lda xl
        and #7
        beq +
        dew lp
        dec xl
        rts
+       sec
        lda lp
        sbc #<1593
        sta lp
        lda lp+1
        sbc #>1593
        sta lp+1
        dec xl
        rts

; picture X with its corner at pixel (px, py): a DMA job a column, what is
; 0 left out; columns off the screen are not drawn. blit_back: the same
; with the picture's columns from the last to the first
!zone blit
blit_back:
        lda #1
        sta mirror
        lda SPR_LAST_LO,x
        clc
        adc #<SPRDATA
        sta dma_blit + J_SRC
        lda SPR_LAST_HI,x
        adc #>SPRDATA
        sta dma_blit + J_SRC + 1
        bra +
blit:   lda #0
        sta mirror
        lda SPR_LO,x
        clc
        adc #<SPRDATA
        sta dma_blit + J_SRC
        lda SPR_HI,x
        adc #>SPRDATA
        sta dma_blit + J_SRC + 1
+       stx spr
        lda SPR_H,x
        sta dma_blit + J_N
        lda SPR_W,x
        sta bw
        lda #0
        sta bw+1
        lda py                      ; py * 8
        sta by8
        lda #0
        asl by8
        rol
        asl by8
        rol
        asl by8
        rol
        sta by8+1
.col:   lda px+1                    ; on the screen? 0 to 319
        bmi .skip
        beq .in
        cmp #1
        bne .skip
        lda px
        cmp #<320
        bcs .skip
.in:    lda px+1                    ; px >> 3: 0 to 39
        lsr
        lda px
        ror
        lsr
        lsr
        asl
        tay
        lda px
        and #7
        ora by8
        clc
        adc COLBASE,y
        sta dma_blit + J_DST
        lda by8+1
        adc COLBASE+1,y
        sta dma_blit + J_DST + 1
        +dma dma_blit
.skip:  ldx spr                     ; the picture's next column, or the one before
        lda mirror
        bne .back
        clc
        lda dma_blit + J_SRC
        adc SPR_H,x
        sta dma_blit + J_SRC
        bcc +
        inc dma_blit + J_SRC + 1
        bra +
.back:  sec
        lda dma_blit + J_SRC
        sbc SPR_H,x
        sta dma_blit + J_SRC
        bcs +
        dec dma_blit + J_SRC + 1
+       inw px
        dec bw
        bne .col
        rts

leave:  lda #0                      ; (quiet)
        sta SID1R + $18
        sta SID1L + $18
        sta SID2R + $18
        sta SID2L + $18
        +show_leave

; ------------------------------------------------------------ the sound (sound.py)
!zone sound
sound_init:
        ldx #0
-       ldy SID1_SET,x
        lda SID1_SET+1,x
        sta SID1R,y
        sta SID1L,y
        inx
        inx
        cpx #SID1_END - SID1_SET
        bne -
        ldx #0
-       ldy SID2_SET,x
        lda SID2_SET+1,x
        sta SID2R,y
        sta SID2L,y
        inx
        inx
        cpx #SID2_END - SID2_SET
        bne -
        lda #$ff
        sta VFX
        sta VFX+1
        sta VFX+2
        lda #1
        sta srnd
        lda #0
        sta level
        sta crk
        sta steps
        rts

; effect A asked for this frame (keeps Y; changes X)
sfx:    ldx nsfx
        cpx #NSFX
        bcs +
        sta SFXQ,x
        inc nsfx
+       rts

; effect Y starts on its voice if it matters as much as what plays there, or that is done
fxstart:
        ldx FXV,y
        lda VFX,x
        bmi .take
        phy
        tay
        lda FXP,y
        sta t0
        ply
        lda FXP,y
        cmp t0
        bcc .no
.take:  tya
        sta VFX,x
        lda FXLO,y
        sta VPL,x
        lda FXHI,y
        sta VPH,x
        lda #0
        sta VT,x
        inc STARTED
        bne .no
        inc STARTED+1
.no:    rts

; a random number in A: an 8-bit shift register (the sound's own)
srandom:
        lda srnd
        asl
        bcc +
        eor #$1d
+       sta srnd
        rts

; once a frame, after the MCP's steps
sound:  ldx #0                      ; the effects asked for, in turn
-       cpx nsfx
        beq .play
        phx
        ldy SFXQ,x
        jsr fxstart
        plx
        inx
        bra -
.play:  ldx #0                      ; each voice: its effect's events of this frame
.voice: stx sv
        lda VFX,x
        bmi .vnext
        lda VPL,x
        sta fxp
        lda VPH,x
        sta fxp+1
.ev:    ldx sv
        ldy #0
        lda (fxp),y
        cmp VT,x
        bne .vdone
        lda VOFF,x
        tax
        ldy #1
        lda (fxp),y
        sta SID1R,x
        sta SID1L,x
        iny
        lda (fxp),y
        sta SID1R + 1,x
        sta SID1L + 1,x
        ldy #4
        lda (fxp),y
        sta SID1R + 5,x
        sta SID1L + 5,x
        iny
        lda (fxp),y
        sta SID1R + 6,x
        sta SID1L + 6,x
        ldy #3
        lda (fxp),y
        sta SID1R + 4,x
        sta SID1L + 4,x
        clc
        lda fxp
        adc #6
        sta fxp
        bcc .ev
        inc fxp+1
        bra .ev
.vdone: lda (fxp),y                 ; (Y = 0) its end?
        cmp #$ff
        bne +
        lda #$ff
        sta VFX,x
        bra .vnext
+       lda fxp
        sta VPL,x
        lda fxp+1
        sta VPH,x
        inc VT,x
.vnext: ldx sv
        inx
        cpx #3
        bne .voice
        sec                         ; the rumble: a step a frame toward (CCHANGED - FROM) >> SHIFT, 0 to 15
        lda CHANGED
        sbc #<RUMBLE_FROM
        sta t0
        lda CHANGED+1
        sbc #>RUMBLE_FROM
        sta t0+1
        bcc .zero
        ldx #RUMBLE_SHIFT
-       lsr t0+1
        ror t0
        dex
        bne -
        lda t0+1
        bne .max
        lda t0
        cmp #16
        bcc .have
.max:   lda #15
        bra .have
.zero:  lda #0
.have:  cmp level
        beq .same
        bcc +
        inc level
        bra .same
+       dec level
.same:  lda level
        sta LEVELV
        ora #$10                    ; (the low-pass filter on)
        sta SID2R + $18
        sta SID2L + $18
        lda crk                     ; a crackle: let go a frame after it began; a new one the more often
        beq +                       ;   the louder the cave
        lda #$80
        sta SID2R + $04
        sta SID2L + $04
        lda #0
        sta crk
        bra .out
+       lda level
        asl
        asl
        asl
        sta t0
        jsr srandom
        cmp t0
        bcs .out
        jsr srandom
        ora #$60
        sta SID2R + $01
        sta SID2L + $01
        lda #$81
        sta SID2R + $04
        sta SID2L + $04
        sta crk
        inc CRACKS
        bne .out
        inc CRACKS+1
.out:   lda srnd
        sta SRNDV
        rts

; the CIA's clock (timer A, counting down) into X (low) and Y (high)
read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t_noram:  !text "DELVE NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "DELVE NEEDS THE M65-MCP.", 13, 0
t_old:    !text "DELVE NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0
t_nocell: !text "DELVE NEEDS MCP-4'S CELL UNIT: THIS CORE HAS NONE.", 13, 0

c_grid: !32 0
c_prun: !32 STEPS << 16             ; PRUN: from entry 0, two passes
B_R:      +b_r
B_GRAINS: +b_grains
B_SHIFT:  +b_shift
B_HARM:   +b_harm
B_JELLY:  +b_jelly
COOL:     +cool
RANGE:    +range
TIPX:     +tipx
TIPY:     +tipy
AIMOF:    +aimof
JIT:      +jit
SPAN4:    +span4
SPAN6:    +span6
SPAN13:   +span13
SPAN_LO:  !byte <SPAN6, <SPAN4, <SPAN13     ; by the blast's kind: dig, fire, a barrel's
SPAN_HI:  !byte >SPAN6, >SPAN4, >SPAN13
BV_LO:    !byte <BLASTV, <(BLASTV + 648), <(BLASTV + 1296)
BV_HI:    !byte >BLASTV, >(BLASTV + 648), >(BLASTV + 1296)
GFIRST:   +group_first
GN:       +group_n
CUTPTR:   +cut_ptrs
CUTN:     +cut_ns
SPR_W:    +spr_w
SPR_H:    +spr_h
SPR_LO:   +spr_lo
SPR_HI:   +spr_hi
SPR_LAST_LO: +spr_last_lo
SPR_LAST_HI: +spr_last_hi
VOFF:     !byte 0, 7, 14
VFX:      !fill 3
VPL:      !fill 3
VPH:      !fill 3
VT:       !fill 3
SFXQ:     !fill 16
ALIVE:    !fill 6
BURN:     !fill 6
QX:       !fill NQ
QXH:      !fill NQ
QY:       !fill NQ
QK:       !fill NQ
QB:       !fill NQ
COLBASE:
!for .c, 0, 39 {
        !word .c * 1600
}
banks:
!for .b, 0, BANKS {
        !byte .b
}

; a job: .n bytes from .src (a 28-bit address), which moves on by .sint +
; .sfrac / 256 a byte, to .dst, which moves on by .dint; .skip $07: bytes
; that are 0 are not written ($06: all are)
!macro job .n, .src, .sfrac, .sint, .dst, .dint, .hold, .skip, .cmd {
        !byte $0b, $80, .src >> 20, $81, .dst >> 20, $82, .sfrac, $83, .sint, $84, $00, $85, .dint, $86, $00, .skip, $00
        !byte .cmd
        !word .n
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word .dst & $ffff
        !byte (.dst >> 16) & 15
        !byte .hold
        !word 0
}
!macro vbank .b, .cmd {             ; the window shows the state memory's .b-th 2 KB
        +job 1, banks + .b, 0, 1, MCP + $0e, 1, 0, $06, .cmd
}

dma_prog:                           ; the program into MPLOAD, its address held
        +job PROGLEN, program, 0, 1, MCP + $128, 1, 8, $06, $00

dma_lists:                          ; the links and the pairs into VINDATA, its address held
        +job LISTLEN, lists, 0, 1, MCP, 1, 8, $06, $00

dma_parts:                          ; the bodies' records into the window
        +job PARTLEN, parts, 0, 1, MCP + $800, 1, 0, $06, $00

dma_grec:                           ; a grain's record (GTEMP) into the window: spawn fills in where
        +job 64, GTEMP, 0, 1, MCP + $800, 1, 0, $06, $00

dma_zero:                           ; the window's 2 KB = 0
        !byte $0b, $81, MCP >> 20, $00
        !byte $03
        !word 2048
        !word 0
        !byte 0
        !word $f800
        !byte $0d
        !byte 0
        !word 0

dma_bg:                             ; the back wall into a frame buffer
        +job 64000, BG, 0, 1, FB0, 1, 0, $06, $00

dma_blit:                           ; a column of a picture: blit fills it in
        +job 1, SPRDATA, 0, 1, FB0, 8, 0, $07, $00

dma_col:                            ; a column of the scene into the window (begin), or the grid out (dump)
        !byte $0b, $80
dma_col_src_mb:
        !byte SCENE >> 20, $81
dma_col_dst_mb:
        !byte MCP >> 20, $82, $00, $83, $01, $84, $00, $85, $01, $86, $00, $06, $00
        !byte $00
        !word 200
        !word SCENE & $ffff
        !byte (SCENE >> 16) & 15
        !word $f800
        !byte $0d
        !byte 0
        !word 0

; the cells' picture: a job is a column of pixels (delve_dma.inc)
!macro picbank .b {
        +vbank .b, $04
}
!macro picjob .src, .dst, .cmd {
        +job 200, MCP + $800 + .src, 0, 1, FB0 + .dst, 8, 0, $07, .cmd
}
dma_pic:
!source "delve_dma.inc"

        +show_data
GCOL:     !fill NPART
BSPELL:   !fill NPART
BLIFE:    !fill NPART
KIND_:    !fill NPART
PXL:      !fill NPART
PXH:      !fill NPART
PY:       !fill NPART
INM:      !fill NPART
GND:      !fill NPART
program:  !binary "delve_prog.bin"
lists:    !binary "delve_lists.bin"
parts:    !binary "delve_parts.bin"
records:  !binary "delve_recs.bin"
palette:  !binary "delve_pal.bin"
FXY:      !binary "delve_fxy.bin"
FBYTE:    !binary "delve_fbyte.bin"
BLASTV:   !binary "delve_blastv.bin"
SPELLV:   !binary "delve_spellv.bin"
HOSEV:    !binary "delve_hosev.bin"
SCRIPT:   !binary "delve_script.bin"
SPRDATA:  !binary "delve_spr.bin"
!source "delve_data.inc"
!if * > SCR0 {
        !error "the program runs into the screen RAM"
}

; humbug - a Christmas show on the M65-MCP's cell unit: a tree of cells,
; ornaments that are particles, and a green creature that kicks the candle
; into the tree. humbug.py has the data and the same show on the host;
; art.py draws the pictures; run.py builds and runs it.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/humbug.prg humbug.asm
;
; In the MCP's state memory: 160 x 100 cells by columns (a byte a cell, its
; colour), and after them 64 particles of 32 bytes: the ornaments, which
; push each other apart; the star, the candy canes and the candle, each a
; stick of two particles and a stiff link; the garland's lights, a rope of
; links; and the tree's trunk and branches, a body of stiff links, which
; lies still under the tree's wood until the burnt tree falls. The links
; and the pairs of ornaments are lists in the vertex array. A frame, from
; the bottom border:
;   what the show does at this frame is written through the MCP's window:
;     the standing candle's flame; at the kick its cells taken away, its
;     two particles given a push and let go; before the fall the needles
;     that are left made ash; at the fall the wood's cells taken away, the
;     trunk's top given a push, the tree's particles let go
;   the MCP: two steps of the particles (a program of loops: each goes on
;     and falls; the links, three times over; the pairs that touch; then
;     each asks the cell it is in with CIN, hangs in needles and wood,
;     bounces off hard things, and the candle's flame sets its own cell
;     alight with COUT), then CSTEP, two steps of the cells
;   meanwhile the room's picture is copied into the frame buffer that is
;     not shown; then the cells over it, a column of pixels a DMA job that
;     leaves out what is 0; then the fallen tree, lines from particle to
;     particle; then the pictures, a column a job: the
;     creature, the lights, the canes, the ornaments, the candle and the
;     star where the program left their particles' pixels (a stick's
;     picture is the one turned as its two particles lie), the banner
;   at the next bottom border that buffer is the one shown
;
; SPACE or the fire button of a joystick in port 2 starts the show again.
; ESC or RUN/STOP leaves it, for BASIC 65.
; The disk's loader has put the table of rules into the cell unit, the
; room's picture at $40000 and the pictures and the scene at $50000; the
; frame buffers are $60000 and $70000, the 512 KB core's extended memory.
;   $0345-$0346  frames done
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $035A-$035B  the last frame's work in ticks of CIA 2's clock (from the
;                bottom border to the frame buffer drawn); $035C-$035D the
;                longest so far (write 0 to start again)
;   $0360-$0361  not 0: stop when this many frames are done (the grid and
;                the particles, 11 x 2,048 bytes, are then at DUMP and
;                $0362 is 1; write $0362 = 0 to go on)
;   $0365-$0366  the show's frame
;   $0368-$0369  the blocks the last CSTEP changed
;   $036A        the frame buffer drawn last: 0 or 1
;   $0370-$0371  the sound: tings struck so far; $0372-$0373 crackles;
;                $0374 how loud the fire is, 0 to 15; $0375-$0376 the
;                script's events done; $0377 the random number
;
; Sound: two pairs of SIDs, each pair written alike. The first pair's
; voices 1 and 2 ring when an ornament lands (one that fell and now does
; not: its note by its colour); its voice 3 does what the script says at
; each frame: the creature's steps, the kick, its laugh, the tree's
; creaking and its crash. The second pair is the fire: a roar as loud as
; the cells are busy (CCHANGED), and crackles the more often the louder.

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "humbug.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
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
TINGS   = $0370
CRACKS  = $0372
FIREL   = $0374
EVENTS  = $0375
RNDV    = $0377
SID_R1  = $d400             ; the SIDs: a pair on the right, a pair on the left
SID_R2  = $d420
SID_L1  = $d440
SID_L2  = $d460
CHROUT  = $ffd2
PARTBANK = BANKS            ; the window's 2 KB with the particles
J_BANK  = 25                ; a job's bytes: its destination's bank,
J_N     = 18                ;   its count,
J_SRC   = 20                ;   its source,
J_DST   = 23                ;   its destination

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the MCP itself: its vertex page, its cell page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form
ptr     = $12               ; (4) a byte of the window
t0      = $28               ; (4) scratch
frames  = $2c               ; (2) frames done
t       = $2e               ; (2) the show's frame
reset_req = $39             ; the show starts again
drawn   = $3a               ; the frame buffer drawn into: 0 or 1
cx      = $3b               ; a cell: its column,
cy      = $3c               ;   its row
p       = $3d               ; (2) a job of the picture's list; a place in the creature's script
px      = $40               ; (2) a picture's left column,
py      = $42               ;   its top row
cv      = $43               ; a cell's byte
bw      = $44               ; (2) a picture's columns still to draw
by8     = $46               ; (2) its top row times 8
spr     = $48               ; the picture
pi      = $4a               ; a particle
stk     = $4b               ; (2) a stick's table: its pictures by how it lies
stk_pic = $4d               ; its first picture
stk_half = $4e              ; not 0: its length is halved for the table (the candle)
tw      = $4f               ; t >> 3: the lights' twinkling
ddx     = $50               ; a stick's other end from its first: columns,
ddy     = $51               ;   rows
mirror  = $52               ; a picture drawn from its last column to its first
lp      = $54               ; (4) a pixel of the frame buffer drawn: a line's
sa      = $58               ; a line: its first particle,
sb      = $59               ;   its second,
lth     = $5a               ;   how thick,
adx     = $5b               ;   how far across,
ady     = $5c               ;   and down,
sx      = $5d               ;   which way: 1 or $FF,
sy      = $5e
lo      = $5f               ;   this one of its lth lines: how far beside the middle,
lk      = $60               ;   and how many more
xs      = $61               ; (2) where it starts: its column,
ys      = $63               ;   its row
xl      = $64               ; the column's low bits as it goes
err     = $65
rnd     = $66               ; the sound: a random number,
fire    = $67               ;   how loud the fire is,
crk     = $68               ;   a crackle is sounding,
tv      = $69               ;   which voice rang last,
tpend   = $6a               ; (2) a voice let go last frame, to be struck in this one,
sp      = $6c               ; (2) the script's next event,
thr     = $6e
dyv     = $6f
tdone   = $70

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
!macro before .n, .else {           ; go to .else unless t < .n
        lda t
        cmp #<.n
        lda t+1
        sbc #>.n
        bcs .else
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
        sta t
        sta t+1
        sta drawn
        lda #1
        sta reset_req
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
        sta ptr+3
        lda #0
        sta lp+3
        lda #$fd
        sta ptr+2
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET: the generator as it starts. (The table of rules stays)
        ldz #MCP_CRECORDS           ; the materials' records
        ldx #0
-       lda records,x
        sta [vpage],z
        inz
        inx
        cpx #32
        bne -
        ldz #MCP_MPLOADRST          ; the particles' program, from entry 0
        sta [ctrl],z
        +dma dma_prog
        +dma dma_lists              ; the links and the pairs into the vertex array (VINPTR is 0)
        +wide MCPW_PCNT, (0 << 4) | (NPAIRS >> 8), NPAIRS & 255       ; C0: the pairs
        +wide MCPW_PCNT, (1 << 4) | (NLINKS >> 8), NLINKS & 255       ; C1: the links
        +wide MCPW_PCNT, (3 << 4), LINK_TIMES                         ; C3: so many times over them a step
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
        +wide MCPW_CSET, (MCPC_SEL << 4), $10                 ; a coin, a coin, a rare bit
        +wide MCPW_CSET, (MCPC_RATE << 4) | (CRATE >> 8), CRATE & 255
        +mcp_wait ctrl
        +border

; --------------------------------------------------------------- a frame
frame_loop:
        jsr read_clock
        stx t0
        sty t0+1
        lda reset_req               ; the show (again): the grid and the particles as they start
        beq +
        +dma dma_scene
        +wide MCPW_PCNT, (2 << 4) | (N_START >> 8), N_START & 255     ; C2: the particles but the candle's and the tree's
        lda #0
        sta reset_req
        sta t
        sta t+1
+       jsr input
        jsr events                  ; the candle's flame, the kick: through the window, the unit idle

        ldq c_prun                  ; two passes of the particles' program: two steps
        stq [mptr]
        +wide MCPW_CSTEP, $30, 2    ; two steps of P3's region, the first with cut 0
        lda drawn                   ; meanwhile: the room into the frame buffer not shown
        clc
        adc #^FB0
        sta dma_room + J_BANK
        sta dma_blit + J_BANK
        sta lp+2
        +dma dma_room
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

        jsr picture                 ; the cells over the room
        jsr pixels                  ; where the particles are
        jsr sound
        jsr pictures                ; the creature, the candle, the ornaments, the star, the banner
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
++      lda drawn
        sta DRAWN
        inw t
        lda t
        sta SHOWT
        cmp #<T_END                 ; the show's end: again
        bne +
        lda t+1
        cmp #>T_END
        bne +
        lda #1
        sta reset_req
+       lda t+1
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
        +dma dma_dump               ; the grid and the particles for a look at them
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

; ----------------------------------------------------- what the show does
events:
        +before T_KICK, .kicked     ; until the kick the candle stands, and its flame is put there
        lda t
        and #1
        eor #$ff
        sec
        adc #FLAME_X
        sta cx
        lda #FLAME_Y
        sta cy
        lda #FLAME
        jsr put
.kicked lda t
        cmp #<T_KICK
        bne +
        lda t+1
        cmp #>T_KICK
        bne +
        jsr kick
+       +before T_FALL, .fallen     ; before the tree falls, what needles are left drop as ash:
        +before T_FALL - BANKS, .sweep      ;   16 columns of the grid a frame
        bra +
.sweep  sec
        lda t
        sbc #<(T_FALL - BANKS)
        jsr sweep
        bra +
.fallen lda t
        cmp #<T_FALL
        bne +
        lda t+1
        cmp #>T_FALL
        bne +
        jsr fall
+       lda t                       ; and in the end the candle goes out
        cmp #<T_DARK
        bne +
        lda t+1
        cmp #>T_DARK
        bne +
        jsr dark
+       rts

; the kick: the candle's cells are gone, and its two particles are given
; where they "were" a step ago, which is how fast they go, and are let go
kick:   ldy #0
-       lda CCELLS,y
        sta cx
        lda CCELLS+1,y
        sta cy
        lda #0
        jsr put
        iny
        iny
        cpy #2 * NCANDLE
        bne -
        ldx #POKE_KICK
        jsr pokes
        +wide MCPW_PCNT, (2 << 4) | (N_KICKED >> 8), N_KICKED & 255   ; C2: the candle's particles too
        rts

; the burnt tree falls: its cells are gone, the top of its trunk is given a
; push, and its particles, which were there all the time, are let go
fall:   lda #<WOODLIST
        sta p
        lda #>WOODLIST
        sta p+1
-       ldy #0
        lda (p),y
        sta cx
        iny
        lda (p),y
        sta cy
        lda #0
        jsr put
        clc
        lda p
        adc #2
        sta p
        bcc +
        inc p+1
+       lda p
        cmp #<WOODEND
        bne -
        lda p+1
        cmp #>WOODEND
        bne -
        ldx #POKE_FALL
        jsr pokes
        +wide MCPW_PCNT, (2 << 4) | (NPART >> 8), NPART & 255         ; C2: all the particles
        rts

; records written, from POKES + X on: a particle and eight bytes for its
; third and fourth words (where it was), until $FF
pokes:  lda #PARTBANK
        ldz #$0e
        sta [vpage],z
--      lda POKES,x
        cmp #$ff
        beq ++
        sta t0+2                    ; the record's bytes 8 and on: $F800 + 32 * particle + 8
        and #7
        asl
        asl
        asl
        asl
        asl
        ora #8
        sta ptr
        lda t0+2
        lsr
        lsr
        lsr
        clc
        adc #$f8
        sta ptr+1
        inx
        ldz #0
-       lda POKES,x
        sta [ptr],z
        inx
        inz
        cpz #8
        bne -
        bra --
++      rts

; the needles in the window's 2 KB A (16 columns of the grid) become ash
sweep:  ldz #$0e
        sta [vpage],z
        lda #0
        sta ptr
        lda #$f8
        sta ptr+1
        ldx #8
        ldz #0
-       lda [ptr],z
        and #7
        cmp #NEEDLE
        bne +
        lda #ASHB
        sta [ptr],z
+       inz
        bne -
        inc ptr+1
        dex
        bne -
        rts

; the candle goes out: its record's sixth word, what it sets its cell to, 0
dark:   lda #PARTBANK
        ldz #$0e
        sta [vpage],z
        lda #<($f800 + CANDLE * 32 + 20)
        sta ptr
        lda #>($f800 + CANDLE * 32 + 20)
        sta ptr+1
        ldz #3
        lda #0
-       sta [ptr],z
        dez
        bpl -
        rts

; the cell at column cx, row cy = A, through the window (the unit is
; idle). Keeps Y
put:    sta cv
        lda cx                      ; the window's 2 KB: 16 columns
        lsr
        lsr
        lsr
        lsr
        ldz #$0e
        sta [vpage],z               ; VBANK
        lda cx                      ; the byte: (cx & 15) * 128 + cy
        and #1
        lsr
        ror
        ora cy
        sta ptr
        lda cx
        and #15
        lsr
        clc
        adc #$f8
        sta ptr+1
        ldz #0
        lda cv
        sta [ptr],z
        rts

; ------------------------------------------------------------ the screen

; the cells to the frame buffer that is not shown, over the room: the jobs'
; destinations are the first buffer's; their bank is written into each
picture:
        lda #<(dma_pic + JOB)       ; (a bank's first job sets VBANK: not one of them)
        sta p
        lda #>(dma_pic + JOB)
        sta p+1
        lda drawn
        clc
        adc #^FB0
        sta t0+2
        ldx #BANKS
--      ldz #32
-       ldy #J_BANK
        lda t0+2
        sta (p),y
        clc
        lda p
        adc #JOB
        sta p
        bcc +
        inc p+1
+       dez
        bne -
        clc
        lda p
        adc #JOB
        sta p
        bcc +
        inc p+1
+       dex
        bne --
        +dma dma_pic
        rts

; the particles' pixels, as their program left them in each one's record
; (its fifth word: two s16), out of the window
pixels: lda #PARTBANK
        ldz #$0e
        sta [vpage],z
        lda #<($f800 + 16)
        sta ptr
        lda #>($f800 + 16)
        sta ptr+1
        ldx #0
-       ldz #0
        lda [ptr],z
        sta PIXX,x
        inz
        lda [ptr],z
        sta PIXXH,x
        inz
        lda [ptr],z
        sta PIXY,x
        clc
        lda ptr
        adc #32
        sta ptr
        bcc +
        inc ptr+1
+       inx
        cpx #NPART
        bne -
        rts

; the pictures, into the frame buffer drawn
pictures:
        +before T_FALL, .tree       ; the burnt tree, falling or fallen: lines from particle to particle
        bra .who
.tree   lda #CHARRED
        sta cv
        lda #0
        sta pi
-       lda pi
        asl
        clc
        adc pi
        tay
        lda SEGS,y
        sta sa
        lda SEGS+1,y
        sta sb
        lda SEGS+2,y
        sta lth
        jsr seg
        inc pi
        lda pi
        cmp #NSEGS
        bne -
.who    +before T_GONE, .nobody     ; the creature: the script says which picture and where
        lda t
        asl
        sta p
        lda t+1
        rol
        sta p+1
        clc
        lda p
        adc t
        sta p
        lda p+1
        adc t+1
        sta p+1
        clc
        lda p
        adc #<CAST
        sta p
        lda p+1
        adc #>CAST
        sta p+1
        ldy #0
        lda (p),y
        beq .nobody
        dec
        sta t0+2                    ; (bit 7: looking the other way)
        and #$7f
        tax
        iny
        sec
        lda (p),y                   ; (its column, 64 more than it is)
        sbc #64
        sta px
        lda #0
        sbc #0
        sta px+1
        iny
        lda (p),y
        sta py
        bit t0+2
        bmi +
        jsr blit
        bra .nobody
+       jsr blit_back
.nobody lda t+1                     ; the garland's lights: each of four colours, bright or dim by
        sta tw                      ;   the frame and its place
        lda t
        lsr tw
        ror
        lsr tw
        ror
        lsr tw
        ror
        sta tw
        lda #0
        sta pi
-       lda pi
        and #3
        asl
        sta t0+2
        clc
        lda pi
        adc tw
        and #1
        ora t0+2
        clc
        adc #SPR_BULB
        tax
        clc
        lda pi
        adc #LIGHTS
        tay
        jsr at_part
        jsr blit
        inc pi
        lda pi
        cmp #NLIGHTS
        bne -
        lda #<(STICKS + 2048)       ; the candy canes
        sta stk
        lda #>(STICKS + 2048)
        sta stk+1
        lda #SPR_CANE
        sta stk_pic
        lda #0
        sta stk_half
        sta pi
-       lda pi
        asl
        clc
        adc #CANES
        tay
        jsr stick
        inc pi
        lda pi
        cmp #NCANES
        bne -
        lda #0                      ; the ornaments
        sta pi
-       ldy pi
        ldx BALLPIC,y
        jsr at_part
        jsr blit
        inc pi
        lda pi
        cmp #NBALLS
        bne -
        +before T_KICK, .flying     ; the candle: from the kick on (before it, it is cells)
        bra .star
.flying lda #<(STICKS + 1024)
        sta stk
        lda #>(STICKS + 1024)
        sta stk+1
        lda #SPR_CANDLE
        sta stk_pic
        lda #1
        sta stk_half
        ldy #CANDLE
        jsr stick
.star   lda #<STICKS                ; the star
        sta stk
        lda #>STICKS
        sta stk+1
        lda #SPR_STAR
        sta stk_pic
        lda #0
        sta stk_half
        ldy #STAR
        jsr stick
        +before T_BANEND, .nob2     ; the banner, at the end
        +before T_BANNER, .ban
.nob2   rts
.ban    lda #<BAN_X
        sta px
        lda #>BAN_X
        sta px+1
        lda #BAN_Y
        sta py
        ldx #SPR_BANNER
        jmp blit

; the stick whose first particle is Y and whose other is the next: its
; picture is the one turned as the other lies from the first (the table
; stk, 32 x 32: by rows and columns apart, each held to -16 to 15), drawn at
; the first
stick:  sec
        lda PIXX+1,y
        sbc PIXX,y
        jsr .held
        sta ddx
        sec
        lda PIXY+1,y
        sbc PIXY,y
        jsr .held
        sta ddy                     ; the table's row: stk + 32 * ddy
        lda #0
        sta p+1
        lda ddy
        asl
        asl
        asl
        asl
        rol p+1
        asl
        rol p+1
        clc
        adc stk
        sta p
        lda p+1
        adc stk+1
        sta p+1
        phy
        ldy ddx
        lda (p),y
        ply
        clc
        adc stk_pic
        tax
        jsr at_part
        jmp blit
.held   ldx stk_half                ; A, signed: halved for a long stick, 16 more, and held to 0 to 31
        beq +
        cmp #$80
        ror
+       clc
        adc #16
        cmp #32
        bcc +
        cmp #144
        lda #31
        bcc +
        lda #0
+       rts

; a line from particle sa's pixel to particle sb's in the colour cv, lth
; pixels thick: lth lines side by side (one above the other if it goes
; more across than down), each from point to point by whole pixels, the
; frame buffer's address going along. Nothing if it is longer than 127
; pixels either way. The particles' pixels are never nearer than 2 to the
; picture's edge, so a line of up to 4 stays in it
seg:    ldx sa
        ldy sb
        sec                         ; across: how far, and which way
        lda PIXX,y
        sbc PIXX,x
        sta adx
        lda PIXXH,y
        sbc PIXXH,x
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
.right  lda #1
        sta sx
+       lda adx
        bmi .none
        sec                         ; down: how far, and which way
        lda PIXY,y
        sbc PIXY,x
        bcs .down
        eor #$ff
        adc #1
        sta ady
        lda #$ff
        sta sy
        bra +
.down   sta ady
        lda #1
        sta sy
+       lda ady
        bpl +
.none   rts
+       lda lth                     ; the first of the lines: half the thickness to one side
        lsr
        eor #$ff
        clc
        adc #1
        sta lo
        lda lth
        sta lk
.each   ldx sa                      ; where this one starts
        lda PIXX,x
        sta xs
        lda PIXXH,x
        sta xs+1
        lda PIXY,x
        sta ys
        lda adx
        cmp ady
        bcc .tall
        clc                         ; (more across: the lines one above the other)
        lda ys
        adc lo
        sta ys
        bra .addr
.tall   clc                         ; (more down: side by side)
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
.addr   lda xs+1                    ; lp = (xs >> 3) * 1600 + ys * 8 + (xs & 7)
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
-       lda cv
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
.steep  lda ady                     ; more down: a pixel a row
        lsr
        sta err
        ldx ady
        inx
-       lda cv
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
.next   inc lo
        dec lk
        beq +
        jmp .each
+       rts
.stepy  lda sy                      ; a row down is 8 bytes on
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
.stepx  lda sx                      ; a column on is a byte on, or, into the next character, 1,593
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
.left   lda xl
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

; px, py = where picture X goes for particle Y: the particle's pixel and
; the picture's own way from it. Keeps X
at_part:
        lda SPR_DX,x
        sta px
        lda #0
        bit px
        bpl +
        lda #$ff
+       sta px+1
        clc
        lda px
        adc PIXX,y
        sta px
        lda px+1
        adc PIXXH,y
        sta px+1
        clc
        lda PIXY,y
        adc SPR_DY,x
        sta py
        rts

; picture X with its corner at pixel (px, py): a DMA job a column, what is
; 0 left out; columns off the screen are not drawn. The pixel at (x, y) is
; FB + (x >> 3) * 1600 + y * 8 + (x & 7). blit_back: the same with the
; picture's columns from the last to the first: it looks the other way
blit_back:
        lda #1
        sta mirror
        lda SPR_LAST_LO,x
        sta dma_blit + J_SRC
        lda SPR_LAST_HI,x
        sta dma_blit + J_SRC + 1
        bra +
blit:   lda #0
        sta mirror
        lda SPR_LO,x
        sta dma_blit + J_SRC
        lda SPR_HI,x
        sta dma_blit + J_SRC + 1
+       stx spr
        lda SPR_H,x
        sta dma_blit + J_N
        lda SPR_W,x
        sta bw
        lda SPR_WH,x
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
.col    lda px+1                    ; on the screen? 0 to 319
        bmi .skip
        beq .in
        cmp #1
        bne .skip
        lda px
        cmp #<320
        bcs .skip
.in     lda px+1                    ; px >> 3: 0 to 39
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
.skip   ldx spr                     ; the picture's next column, or the one before
        lda mirror
        bne .back
        clc
        lda dma_blit + J_SRC
        adc SPR_H,x
        sta dma_blit + J_SRC
        bcc +
        inc dma_blit + J_SRC + 1
        bra +
.back   sec
        lda dma_blit + J_SRC
        sbc SPR_H,x
        sta dma_blit + J_SRC
        bcs +
        dec dma_blit + J_SRC + 1
+       inw px
        lda bw
        bne +
        dec bw+1
+       dec bw
        lda bw
        ora bw+1
        bne .col
        rts

; ------------------------------------------------------------ the input

; SPACE or the fire button: the show again. ESC leaves
input:  ldy #8                      ; the keys typed since the last frame
-       lda $d610
        beq .typed
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       cmp #$20
        bne +
        lda #1
        sta reset_req
+       dey
        bne -
.typed  lda $dc00                   ; the joystick: 0 is pushed
        and #$10
        bne +
        lda #1
        sta reset_req
+       rts

leave:  lda #0                      ; (quiet)
        sta SID_R1 + $18
        sta SID_L1 + $18
        sta SID_R2 + $18
        sta SID_L2 + $18
        +show_leave

; ------------------------------------------------------------ the sound

sound_init:
        ldx #0
-       ldy sid1_set,x
        lda sid1_set+1,x
        sta SID_R1,y
        sta SID_L1,y
        inx
        inx
        cpx #sid1_end - sid1_set
        bne -
        ldx #0
-       ldy sid2_set,x
        lda sid2_set+1,x
        sta SID_R2,y
        sta SID_L2,y
        inx
        inx
        cpx #sid2_end - sid2_set
        bne -
        lda #1
        sta rnd
        lda #0
        sta fire
        sta crk
        sta tv
        sta tpend
        sta tpend+1
        lda #<SCRIPT
        sta sp
        lda #>SCRIPT
        sta sp+1
        rts
sid1_set: !byte $18, $00            ; quiet while it is set up
        !byte $05, $08, $06, $08    ; voices 1 and 2, the tings: struck, dying away
        !byte $0c, $08, $0d, $08
        !byte $10, $00, $11, $04    ; voice 3: its pulse a quarter wide, for the laugh's vowel
        !byte $04, $00, $0b, $00, $12, $00
        !byte $17, $00, $18, $0f    ; no filter
sid1_end:
sid2_set: !byte $18, $00
        !byte $00, $00, $01, $c0    ; voice 1, the crackle: noise, high, gone at once
        !byte $05, $01, $06, $00
        !byte $07, $00, $08, $05    ; voice 2, the fire's roar: noise, low, held, through
        !byte $0c, $a0, $0d, $c8    ;   the low-pass filter
        !byte $15, $00, $16, $18, $17, $02
        !byte $04, $80, $0b, $81, $12, $00
        !byte $18, $10              ; (its loudness: every frame)
sid2_end:

; a random number in A: the same ones every time
random: lda rnd
        asl
        bcc +
        eor #$1d
+       sta rnd
        rts

; once a frame, after the MCP's steps and with the particles' pixels read
sound:  lda CHANGED+1               ; the fire: a step a frame toward (CCHANGED - FIRE_FROM) / 16, 0 to 15
        cmp #2
        bcs .s_max
        sec
        lda CHANGED
        sbc #FIRE_FROM
        sta t0+2
        lda CHANGED+1
        sbc #0
        bcc .s_zero
        bne .s_max
        lda t0+2
        lsr
        lsr
        lsr
        lsr
        bra .s_have
.s_max  lda #15
        bra .s_have
.s_zero lda #0
.s_have cmp fire
        beq .s_same
        bcc +
        inc fire
        bra .s_same
+       dec fire
.s_same lda fire
        sta FIREL
        ora #$10                    ; (the low-pass filter on)
        sta SID_R2 + $18
        sta SID_L2 + $18
        lda crk                     ; a crackle: let go a frame after it began; a new one the more often
        beq +                       ;   the louder the fire
        lda #$80
        sta SID_R2 + $04
        sta SID_L2 + $04
        lda #0
        sta crk
        bra .s_ting
+       lda fire
        asl
        asl
        asl
        sta thr
        jsr random
        cmp thr
        bcs .s_ting
        jsr random
        ora #$60
        sta SID_R2 + $01
        sta SID_L2 + $01
        lda #$81
        sta SID_R2 + $04
        sta SID_L2 + $04
        sta crk
        inc CRACKS
        bne .s_ting
        inc CRACKS+1
.s_ting lda tpend                   ; the tings: a voice let go in the last frame is struck now (a note
        beq +                       ;   begins when its gate goes from 0 to 1, and the SID must see the 0)
        lda #$11
        sta SID_R1 + $04
        sta SID_L1 + $04
        lda #0
        sta tpend
+       lda tpend+1
        beq +
        lda #$11
        sta SID_R1 + $0b
        sta SID_L1 + $0b
        lda #0
        sta tpend+1
+       lda #0
        sta tdone
        lda t
        ora t+1
        bne .s_look
        ldx #NTING - 1              ; a show's first frame: where they are, and they stand still
-       lda PIXY,x
        sta PREVY,x
        lda #0
        sta PREVDY,x
        dex
        bpl -
        lda #<SCRIPT                ; and the script from its start, its voice let go
        sta sp
        lda #>SCRIPT
        sta sp+1
        lda #0
        sta SID_R1 + $12
        sta SID_L1 + $12
        bra .s_scr
.s_look ldx #0                      ; an ornament that fell two rows or more and now does not: a ting,
-       sec                         ;   one a frame
        lda PIXY,x
        sbc PREVY,x
        sta dyv
        lda tdone
        bne .s_no
        lda PREVDY,x
        bmi .s_no
        cmp #2
        bcc .s_no
        lda dyv
        beq +
        bpl .s_no
+       jsr ting
.s_no   lda dyv
        sta PREVDY,x
        lda PIXY,x
        sta PREVY,x
        inx
        cpx #NTING
        bne -
.s_scr  ldy #0                      ; the script: every event of this frame into voice 3
        lda (sp),y
        cmp t
        bne .s_out
        iny
        lda (sp),y
        cmp t+1
        bne .s_out
        iny
        lda (sp),y
        sta SID_R1 + $0e
        sta SID_L1 + $0e
        iny
        lda (sp),y
        sta SID_R1 + $0f
        sta SID_L1 + $0f
        iny
        lda (sp),y
        pha
        iny
        lda (sp),y
        sta SID_R1 + $13
        sta SID_L1 + $13
        iny
        lda (sp),y
        sta SID_R1 + $14
        sta SID_L1 + $14
        pla                         ; (its control last: the gate)
        sta SID_R1 + $12
        sta SID_L1 + $12
        inc EVENTS
        bne +
        inc EVENTS+1
+       clc
        lda sp
        adc #7
        sta sp
        bcc .s_scr
        inc sp+1
        bra .s_scr
.s_out  lda rnd
        sta RNDV
        rts

; ornament X rings: the voice that did not ring last is given its note and
; let go, to be struck in the next frame. Keeps X
ting:   lda #1
        sta tdone
        inc TINGS
        bne +
        inc TINGS+1
+       ldy TINGNOTE,x
        lda tv
        eor #1
        sta tv
        beq +
        lda TINGF_LO,y              ; voice 2
        sta SID_R1 + $07
        sta SID_L1 + $07
        lda TINGF_HI,y
        sta SID_R1 + $08
        sta SID_L1 + $08
        lda #$10
        sta SID_R1 + $0b
        sta SID_L1 + $0b
        lda #1
        sta tpend+1
        rts
+       lda TINGF_LO,y              ; voice 1
        sta SID_R1
        sta SID_L1
        lda TINGF_HI,y
        sta SID_R1 + $01
        sta SID_L1 + $01
        lda #$10
        sta SID_R1 + $04
        sta SID_L1 + $04
        lda #1
        sta tpend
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
t_noram:  !text "HUMBUG NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "HUMBUG NEEDS THE M65-MCP.", 13, 0
t_old:    !text "HUMBUG NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0
t_nocell: !text "HUMBUG NEEDS MCP-4'S CELL UNIT: THIS CORE HAS NONE.", 13, 0

c_grid: !32 GRIDW
c_prun: !32 2 << 16                 ; PRUN: from entry 0, two passes
POKES:  +pokes                      ; the kick's and the fall's records
SEGS:   +segs                       ; the fallen tree's lines: two particles and a thickness each
CCELLS: +candle_cells
BALLPIC: +ball_pic
SPR_W:  +spr_w
SPR_WH: +spr_wh
SPR_H:  +spr_h
SPR_DX: +spr_dx
SPR_DY: +spr_dy
SPR_LO: +spr_lo
SPR_HI: +spr_hi
SPR_LAST_LO: +spr_last_lo
SPR_LAST_HI: +spr_last_hi
PIXX:   !fill NPART
PIXXH:  !fill NPART
PIXY:   !fill NPART
PREVY:  !fill NTING                 ; the sound: where each ornament was a frame ago,
PREVDY: !fill NTING                 ;   and how many rows it had come down in that frame
TINGNOTE: +ting_note
TINGF_LO: +ting_lo
TINGF_HI: +ting_hi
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

dma_room:                           ; the room's picture into a frame buffer
        +job 64000, BG, 0, 1, FB0, 1, 0, $06, $00

dma_blit:                           ; a column of a picture: blit fills it in
        +job 1, ART, 0, 1, FB0, 8, 0, $07, $00

dma_scene:                          ; the grid and the particles as they start, through the window
!for .b, 0, BANKS - 1 {
        +vbank .b, $04
        +job 2048, ART_GRID + .b * 2048, 0, 1, MCP + $800, 1, 0, $06, $04
}
        +vbank PARTBANK, $04
        +job PARTLEN, ART_PARTS, 0, 1, MCP + $800, 1, 0, $06, $00

dma_dump:                           ; the grid and the particles out, for a look at them
!for .b, 0, BANKS {
        +vbank .b, $04
        !if .b = BANKS {
                +job 2048, MCP + $800, 0, 1, DUMP + .b * 2048, 1, 0, $06, $00
        } else {
                +job 2048, MCP + $800, 0, 1, DUMP + .b * 2048, 1, 0, $06, $04
        }
}

; the cells' picture: a job is a column of pixels (humbug_dma.inc)
!macro picbank .b {
        +vbank .b, $04
}
!macro picjob .src, .dst, .cmd {
        +job 200, MCP + $800 + .src, $80, 0, FB0 + .dst, 8, 0, $07, .cmd
}
dma_pic:
!source "humbug_dma.inc"

        +show_data
CAST:     !binary "humbug_cast.bin"
program:  !binary "humbug_prog.bin"
lists:    !binary "humbug_lists.bin"
WOODLIST: !binary "humbug_wood.bin"     ; the tree's wood: column and row of each cell
WOODEND:
SCRIPT:   !binary "humbug_script.bin"   ; voice 3: frame, frequency, control, AD, SR; $FFFF ends it
STICKS:   !binary "humbug_sticks.bin"   ; three tables of 1,024: the star's, the candle's, the canes'
records:  !binary "humbug_recs.bin"
palette:  !binary "humbug_pal.bin"
!if * > SCR0 {
        !error "the program runs into the screen RAM"
}

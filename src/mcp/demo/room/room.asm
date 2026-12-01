; room - a Christmas living room to walk about in: a raycaster whose
; arithmetic the M65-MCP does and whose pixels the DMA draws (room.py has
; the programs, the DMA lists and the pictures; run.py builds and runs it).
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/room.prg room.asm
;
; The CPU works out nothing of the picture. A frame:
;   the view's angle, the eye and the walk asked for go to the MCP; its
;     frame program makes this frame's numbers of them, and a DMA list (one
;     of eight, by the octant the view is in) writes those into the other
;     programs
;   the rows program runs for the floor's 83 rows and again for the
;     ceiling's: each pass stores a DMA job, and a list copies the jobs out
;     of the result buffer into bank 1
;   the columns program is started for the 320 columns of the walls (and
;     behind it the things program); meanwhile the DMA runs the rows' jobs:
;     the floor and the ceiling are drawn
;   the columns' jobs are copied out and run: the walls
;   the things, far to near: each one's numbers into the MCP's registers,
;     and a pass a column of it; their jobs copied out and run
;   at the bottom border the screen RAM is swapped
; and between these the CPU reads the joystick, moves the eye by the walk
; the MCP worked out unless something is in the way, and moves the
; palette's animated colours on.
;
; The joystick in port 2, the cursor keys or W A S D walk and turn; left
; alone, the demo walks a round by itself. ESC or RUN/STOP leaves it.
; Sound: "Silent Night" on two voices of the first pair of SIDs, footsteps
; (soft on the rug) and the bump into things on their third; the fire on the
; second pair, as loud on each side as the frame program says (by how far
; it is and where it is from the view).
; The frame buffers are at $50000 and $70000, the latter in the 512 KB
; core's extended memory, as are the textures at $60000.
;   $0341-$0344  CIA 2 timer A, timer B at the last frame's end
;   $0345-$0346  frames drawn
;   $0347        the MCP's complaints so far (MSTATUS bits 2, 3, 5); 0: none
;   $0348-$0359  timer A at nine places of the last frame (see +mark)
;   $035A-$035B  the things' columns in the last frame
;   $035C-$035D  the tune's place (in half eighths), $035E the melody's
;                last note; $0360, $0361 the fire's loudness right and
;                left (0-15); $0362 footsteps so far, $0363 bumps
;   $036C-$036D  the longest frame's work so far, in ticks of the CIA's
;                clock (write 0 to start again); $036E-$036F the last one's
;   $0370        1: stand at the place and angle at $0371 (the angle, 2
;                bytes, 65,536 a turn; x and y, 4 bytes each, 65,536 a
;                unit); 2: the joystick is $0371 (bits 0-3: up, down, left,
;                right); 3: draw nothing (for a look at the frame buffers
;                and at this page: the last frame stands); 0: none of these

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "room.inc"

FB0     = $50000
FB1     = $70000
SCR0    = $c000
SCR1    = $c800
STATS   = $0340
MARKS   = $0348
WORST   = $036c
LAST    = $036e
TEST    = $0370
CHROUT  = $ffd2
WALK    = DATA_AT           ; the walk the frame program asks for: x, y (s15.16)
SID_R1  = $d400             ; the SIDs: a pair on the right, a pair on the left
SID_R2  = $d420
SID_L1  = $d440
SID_L2  = $d460
SOUND   = $035c

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) its vertex page
mptr    = $0a               ; (4) a memory form
lptr    = $0e               ; (4) a byte of the lists in bank 1
aptr    = $12               ; (2) the palette's animation
t0      = $14               ; (4) scratch
t1      = $18               ; (4)
frame   = $1c               ; (2)
back    = $1e               ; the frame buffer not shown: 0 FB0, 1 FB1
fs      = $1f               ; (2) the clock at the frame's start
angle   = $21               ; (2) the view: 65,536 a turn
px      = $23               ; (4) the eye, s15.16
py      = $27               ; (4)
dt      = $2b               ; the last frame's time, in 256 ticks of the clock
rem     = $2c               ; (and what was left over)
turn    = $2d               ; this frame's input: -1, 0, 1
fwd     = $2e
auto    = $2f               ; the walk by itself: not 0
seg     = $30               ; its step
left    = $31               ; (2) what is left of the step, in dt's units
idle    = $33               ; (2) frames since the last input
best    = $35               ; (2) the things: the farthest's distance,
which   = $37               ;   which it is,
total   = $38               ; (2) columns so far
cx      = $3a               ; (2) a place to try: x, y as 8.8
cy      = $3c               ; (2)
mus_acc = $3e               ; (2) the tune: the time into its step,
mus_pos = $40               ; (2)   and the step
step_t  = $42               ; (2) the time walked since the last footstep
foot    = $44               ; which foot
s3on    = $45               ; voice 3 sounds: its waveform, to let it go next frame
moved   = $46               ; this frame the eye moved,
hit     = $47               ;   and was stopped by something;
washit  = $48               ;   the frame before
crk     = $49               ; the fire's crackle sounds
rnd     = $4a

!macro memf .m, .d, .src {          ; a memory form: F.d = F.d op the four bytes at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro vreg .off, .value {          ; a 16-bit register of the vertex page (the MCP idle)
        ldz #.off
        lda #<(.value)
        sta [vpage],z
        inz
        lda #>(.value)
        sta [vpage],z
}
!macro dma1 .list {                 ; a list in bank 1
        lda #1
        sta $d702
        lda #0
        sta $d704
        lda #>(.list)
        sta $d701
        lda #<(.list)
        sta $d705
}
!macro mark .k {                    ; the clock, at place .k of the frame
        lda $dd04
        sta MARKS + 2 * .k
        lda $dd05
        sta MARKS + 2 * .k + 1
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
        +mcp_ptr $fb, MCP_CTRLPAGE  ; an MCP?
        ldz #MCP_ID
        lda [$fb],z
        cmp #$4d
        beq go
        ldx #<t_nomcp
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
        lda #0
        sta STATS
        sta STATS+7
        sta WORST
        sta WORST+1
        sta TEST
        sta frame
        sta frame+1
        sta rem
        sta idle
        sta idle+1
        lda #66
        sta dt
        ; the MCP: its programs and their records are staged where a frame
        ; buffer will be, so they go in first
        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr vpage, MCP_VINDATA
        +mcp_ptr mptr, MCP_MEMFORM
        +mcp_ptr lptr, LSPR
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z
        ldz #MCP_CTRL               ; every result rounded down: FRINT is the floor, and so
        lda #MCP_RD                 ;   is a store as an integer
        sta [ctrl],z
        ldz #8
        lda #1                      ; VFMT: records of three FP32
        sta [vpage],z
        +mcp_wait ctrl
        +dma L_INIT                 ; the program that writes the jobs' constant bytes,
        +dma L_TROW                 ;   for the rows' entries,
        +vreg $0c, E_ROWS
        +memf MCPM_PRUN, 0, c_trow
        +mcp_wait ctrl
        +dma L_TCOL                 ;   the columns',
        +vreg $0c, E_COLS
        +memf MCPM_PRUN, 0, c_tcol
        +mcp_wait ctrl
        +vreg $0c, E_SPR            ;   and the things'
        +memf MCPM_PRUN, 0, c_tspr
        +mcp_wait ctrl
        +dma L_MAIN                 ; the programs, the records, the lists' fixed parts
        +mcp_wait ctrl

        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette L_PALETTE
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
        lda #1
        sta back                    ; the first frame into FB1
        sta $d610                   ; (a key waiting: dropped)
        jsr tour_start
        jsr sound_start
        jsr read_clock
        stx fs
        sty fs+1

; ---------------------------------------------------------------- a frame
frame_loop:
-       lda TEST                    ; (held)
        cmp #3
        beq -
        jsr read_clock              ; how long the last frame took: dt
        stx t0
        sty t0+1
        sec
        lda fs
        sbc t0
        sta t1
        lda fs+1
        sbc t0+1
        sta t1+1
        clc
        lda t1
        adc rem
        sta rem
        lda t1+1
        adc #0
        bne +
        lda #1
+       sta dt
        stx fs
        sty fs+1
        +mark 0
        jsr input                   ; turn, fwd; ESC leaves
        jsr turned                  ; the angle
        ; the frame's numbers
        lda angle
        sta v_angle
        lda angle+1
        sta v_angle+1
        +vreg $0c, E_FRAME
        +memf MCPM_FILD, 0, v_angle
        +memf MCPM_FXLD, 1, px
        +memf MCPM_FXLD, 2, py
        +memf MCPM_FILD, 3, v_fwd
        +memf MCPM_FILD, 10, v_zero
        +memf MCPM_PRUN, 0, c_frame
        +mcp_wait ctrl
        lda angle+1                 ; into the other programs, as this octant of the view has them
        lsr
        lsr
        lsr
        lsr
        lsr
        tax
        lda fr_lo,x
        ldy fr_hi,x
        jsr dma0
        +mark 1
        ; the floor's rows, then the ceiling's
        +vreg $0c, E_ROWS
        +vreg $06, ROWREC_AT
        +memf MCPM_PRUN, 0, c_rows
        jsr walk                    ; (meanwhile: the eye moves, for the next frame)
        +mcp_wait ctrl
        +dma L_CEIL
        +memf MCPM_PRUN, 0, c_rows
        jsr colours                 ; (meanwhile: the palette's animation, and the sound)
        jsr sound
        +mcp_wait ctrl
        +mark 2
        ldx back
        lda rows_lo,x
        ldy rows_hi,x
        jsr dma0
        ; the columns and the things are worked out while the rows are drawn
        +vreg $0c, E_COLS
        +vreg $06, COLREC_AT
        +memf MCPM_PRUN, 0, c_cols
        +memf MCPM_PRUN, 0, c_things
        +mark 3
        +dma1 LROW
        +mark 4
        +mcp_wait ctrl
        +mark 5
        ldx back
        lda cols_lo,x
        ldy cols_hi,x
        jsr dma0
        +dma1 LCOL
        +mark 6
        jsr things
        +mark 7

        jsr read_clock              ; this frame's work: the longest so far?
        stx t0
        sty t0+1
        sec
        lda fs
        sbc t0
        sta LAST
        lda fs+1
        sbc t0+1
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
++      ldz #MCP_STATUS             ; and did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7

-       lda $d012                   ; shown at the bottom border
        cmp #251
        bne -
        lda back
        beq +
        +show_scrnptr SCR1
        lda #0
        sta back
        beq ++
+       +show_scrnptr SCR0
        lda #1
        sta back
++      lda $dd04
        sta STATS+1
        lda $dd05
        sta STATS+2
        lda $dd06
        sta STATS+3
        lda $dd07
        sta STATS+4
        inw frame
        lda frame
        sta STATS+5
        lda frame+1
        sta STATS+6
        +mark 8
        jmp frame_loop

; ------------------------------------------------------------ subroutines

; a DMA list in bank 0: A its low byte, Y its high byte
dma0:   ldx #0
        stx $d702
        stx $d704
        sty $d701
        sta $d705
        rts

; the things, far to near: for each one its numbers into F4-F11, and its
; columns' passes; then the jobs those stored
things:
        ldz #8
        lda #0                      ; VFMT: the things' column records are three s16
        sta [vpage],z
        +vreg $0c, E_SPR
        lda #0
        sta total
        sta total+1
        ldx #NOBJ - 1
-       sta done,x
        dex
        bpl -
.fit    lda #0                      ; more columns than there are entries for their jobs? Then the
        sta t0                      ;   farthest thing goes without, until they fit
        sta t0+1
        ldx #0
-       clc
        lda t0
        adc OBJT,x
        sta t0
        lda t0+1
        adc OBJT+1,x
        sta t0+1
        txa
        clc
        adc #8
        tax
        cpx #NOBJ * 8
        bne -
        lda t0
        cmp #<N_SPR
        lda t0+1
        sbc #>N_SPR
        bcc .next
        jsr farthest
        tya
        asl
        asl
        asl
        tax
        lda #0
        sta OBJT,x
        sta OBJT+1,x
        bra .fit
.next   jsr farthest                ; the farthest one not done that has columns
        bpl +
        jmp .drawn
+       lda #1
        sta done,y
        tya
        asl
        asl
        asl
        tax                         ; its columns, as many as the entries left take (one entry
        sec                         ;   is never used: VTXIDX would wrap to 0 after the last)
        lda #<(N_SPR - 1)
        sbc total
        sta t0
        lda #>(N_SPR - 1)
        sbc total+1
        sta t0+1
        lda OBJT+1,x
        cmp t0+1
        bcc +
        bne ++
        lda OBJT,x
        cmp t0
        bcs ++
+       lda OBJT,x
        sta t0
        lda OBJT+1,x
        sta t0+1
++      lda t0
        ora t0+1
        bne +
        jmp .drawn
+       clc
        lda total
        adc t0
        sta total
        lda total+1
        adc t0+1
        sta total+1
        lda t0
        sta c_thing+2
        lda t0+1
        sta c_thing+3
        tya                         ; its entry in the result window: 64 bytes a thing
        lsr
        ror
        ror
        and #$c0
        sta L_LOAD + LOAD_SRC
        tya
        lsr
        lsr
        clc
        adc #$f8
        sta L_LOAD + LOAD_SRC + 1
        phx
        +dma L_LOAD
        plx
        ldz #6                      ; VINIDX: its first column's record
        lda OBJT+2,x
        sta [vpage],z
        inz
        lda OBJT+3,x
        sta [vpage],z
        +memf MCPM_PRUN, 0, c_thing
        +mcp_wait ctrl
        jmp .next
.drawn  ldz #8
        lda #1
        sta [vpage],z               ; VFMT as it was
        ldz #$0c                    ; how many jobs: VTXIDX - E_SPR
        lda [vpage],z
        sec
        sbc #<E_SPR
        sta t0
        inz
        lda [vpage],z
        sbc #>E_SPR
        sta t0+1
        lda t0
        sta STATS + $1a
        lda t0+1
        sta STATS + $1b
        ora t0
        bne +
        rts
+       clc                         ; their result window's banks out into bank 1 (the first is
        lda t0                      ;   not a whole one)
        adc #63 + SPR_FIRST
        sta t1
        lda t0+1
        adc #0
        sta t1+1
        asl t1
        rol t1+1
        asl t1
        rol t1+1                    ; (t1+1: the banks)
        lda back
        beq +
        lda #SPR_BANKS
+       sta t1                      ; (t1: this frame buffer's lists)
        lda #0
        sta t1+2
-       lda t1
        clc
        adc t1+2
        tax
        lda spr_lo,x
        ldy spr_hi,x
        jsr dma0
        inc t1+2
        lda t1+2
        cmp t1+1
        bne -
        sec                         ; the last job ends the list: its command without the chain bit
        lda t0
        sbc #1
        sta t0
        lda t0+1
        sbc #0
        sta t0+1
        lda #0
        sta t0+2
        ldx #5
-       asl t0
        rol t0+1
        rol t0+2
        dex
        bne -
        clc
        lda t0
        adc #<(LSPR + HDR + 20)
        sta lptr
        lda t0+1
        adc #>(LSPR + HDR + 20)
        sta lptr+1
        lda t0+2
        adc #^(LSPR + HDR + 20)
        sta lptr+2
        lda #0
        ldz #0
        sta [lptr],z
        +dma1 LSPR
        rts

; Y (and the N flag): the farthest thing not done that has columns; $FF: none
farthest:
        lda #$ff
        sta which
        lda #0
        sta best
        lda #$80
        sta best+1
        ldx #0                      ; (X: 8 a thing, Y: the thing)
        ldy #0
.look   lda done,y
        bne .no
        lda OBJT,x
        ora OBJT+1,x
        beq .no
        sec                         ; its distance - best, signed
        lda OBJT+4,x
        sbc best
        lda OBJT+5,x
        sbc best+1
        bvc +
        eor #$80
+       bmi .no
        lda OBJT+4,x
        sta best
        lda OBJT+5,x
        sta best+1
        sty which
.no     txa
        clc
        adc #8
        tax
        iny
        cpy #NOBJ
        bne .look
        ldy which
        rts

; this frame's input: turn and fwd (-1, 0, 1), and v_fwd = fwd x dt. ESC leaves
input:
        lda #0
        sta turn
        sta fwd
        lda $d610                   ; a key: ESC or RUN/STOP leaves
        beq +
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       lda TEST
        cmp #1
        bne +
        jmp .stand
+       cmp #2
        bne +
        lda TEST+1
        jmp .have
+       lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        and #$0f
        sta t0
        lda #0                      ; the keys: column 0 has cursor right (row 2) and down (7),
        sta $d614
        lda $d613
        eor #$ff
        sta t0+1
        and #$04
        beq +
        lda #$08
        tsb t0
+       lda t0+1
        and #$80
        beq +
        lda #$02
        tsb t0
+       lda $d60f                   ;   $D60F cursor left (bit 0) and up (bit 1), which the matrix
        and #$03                    ;   shows as right and down with a shift
        beq +
        pha
        lda #$0a
        trb t0
        pla
        lsr
        bcc ++
        pha
        lda #$04
        tsb t0
        pla
++      lsr
        bcc +
        lda #$01
        tsb t0
+       lda #1                      ;   column 1 has W (row 1), A (2), S (5); column 2 D (2)
        sta $d614
        lda $d613
        eor #$ff
        sta t0+1
        and #$02
        beq +
        lda #$01
        tsb t0
+       lda t0+1
        and #$04
        beq +
        lda #$04
        tsb t0
+       lda t0+1
        and #$20
        beq +
        lda #$02
        tsb t0
+       lda #2
        sta $d614
        lda $d613
        and #$04
        bne +
        lda #$08
        tsb t0
+       lda t0
        beq .none
        ldx #0                      ; someone is at it: no walk by itself
        stx auto
        stx idle
        stx idle+1
.have   lsr                         ; up, down, left, right
        bcc +
        inc fwd
+       lsr
        bcc +
        dec fwd
+       lsr
        bcc +
        dec turn
+       lsr
        bcc +
        inc turn
+       bra .set
.none   lda auto
        bne .tour
        inw idle                    ; left alone for 900 frames: the round again
        lda idle+1
        cmp #>900
        bcc .set
        lda idle
        cmp #<900
        bcc .set
        jsr tour_start
.tour   jsr tour_step
.set    lda #0                      ; v_fwd = fwd x dt
        sta v_fwd
        sta v_fwd+1
        sta v_fwd+2
        sta v_fwd+3
        lda fwd
        beq ++
        bmi +
        lda dt
        sta v_fwd
        rts
+       sec
        lda #0
        sbc dt
        sta v_fwd
        lda #$ff
        sta v_fwd+1
        sta v_fwd+2
        sta v_fwd+3
++      rts
.stand  lda TEST+1                  ; the place and the angle as told
        sta angle
        lda TEST+2
        sta angle+1
        ldx #3
-       lda TEST+3,x
        sta px,x
        lda TEST+7,x
        sta py,x
        dex
        bpl -
        lda #0
        sta auto
        sta v_fwd
        sta v_fwd+1
        sta v_fwd+2
        sta v_fwd+3
        rts

; the angle: + turn x dt x TURN_K
turned:
        lda turn
        beq ++
        lda dt
        sta t0
        lda #0
        sta t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1                    ; (TURN_K is 4)
        lda turn
        bmi +
        clc
        lda angle
        adc t0
        sta angle
        lda angle+1
        adc t0+1
        sta angle+1
        rts
+       sec
        lda angle
        sbc t0
        sta angle
        lda angle+1
        sbc t0+1
        sta angle+1
++      rts

; the walk by itself: a list of steps (turn, fwd, how long), from a place of its own
tour_start:
        ldx #9
-       lda tour_from,x
        sta angle,x                 ; (angle, px, py follow one another)
        dex
        bpl -
        lda #1
        sta auto
        lda #0
        sta seg
        sta idle
        sta idle+1
        bra tour_seg
tour_step:
        sec                         ; this step's time less the frame's
        lda left
        sbc dt
        sta left
        lda left+1
        sbc #0
        sta left+1
        bcs +
        inc seg                     ; the next step; after the last, from the start again
        lda seg
        cmp #NTOUR
        bcc tour_seg
        bra tour_start
+       lda seg
        asl
        asl
        tax
        lda tour,x
        sta turn
        lda tour+1,x
        sta fwd
        rts
tour_seg:
        lda seg
        asl
        asl
        tax
        lda tour,x
        sta turn
        lda tour+1,x
        sta fwd
        lda tour+2,x
        sta left
        lda tour+3,x
        sta left+1
        rts

; the eye moves by the walk the frame program worked out, x and y each for
; itself, unless that puts it into a wall or a thing (so it slides along)
walk:
        lda #0
        sta moved
        sta hit
        lda TEST
        cmp #1
        beq +
        lda fwd
        bne ++
+       rts
++      clc
        lda px
        adc WALK
        sta t0
        lda px+1
        adc WALK+1
        sta t0+1
        sta cx
        lda px+2
        adc WALK+2
        sta t0+2
        sta cx+1
        lda px+3
        adc WALK+3
        sta t0+3
        lda py+1
        sta cy
        lda py+2
        sta cy+1
        lda t0+3
        bne +
        jsr blocked
        bcc ++
+       inc hit
        bra +++
++      ldx #3
-       lda t0,x
        sta px,x
        dex
        bpl -
        inc moved
+++     clc
        lda py
        adc WALK+4
        sta t0
        lda py+1
        adc WALK+5
        sta t0+1
        sta cy
        lda py+2
        adc WALK+6
        sta t0+2
        sta cy+1
        lda py+3
        adc WALK+7
        sta t0+3
        lda px+1
        sta cx
        lda px+2
        sta cx+1
        lda t0+3
        bne +
        jsr blocked
        bcc ++
+       inc hit
        rts
++      ldx #3
-       lda t0,x
        sta py,x
        dex
        bpl -
        inc moved
        rts

; carry set: (cx, cy) is outside the room or inside something
!macro below .v, .c {               ; carry clear: .v < .c (unsigned 16-bit)
        lda .v
        cmp #<(.c)
        lda .v+1
        sbc #>(.c)
}
blocked:
        +below cx, X_MIN
        bcc .yes
        +below cx, X_MAX
        bcs .yes
        +below cy, Y_MIN
        bcc .yes
        +below cy, Y_MAX
        bcs .yes
        ldx #0
-       lda cx                      ; x0 <= cx < x1 and y0 <= cy < y1: inside this one
        cmp solid,x
        lda cx+1
        sbc solid+1,x
        bcc +
        lda cx
        cmp solid+2,x
        lda cx+1
        sbc solid+3,x
        bcs +
        lda cy
        cmp solid+4,x
        lda cy+1
        sbc solid+5,x
        bcc +
        lda cy
        cmp solid+6,x
        lda cy+1
        sbc solid+7,x
        bcc .yes
+       txa
        clc
        adc #8
        tax
        cpx #NSOLID * 8
        bne -
        clc
        rts
.yes    sec
        rts

; the animated colours: a step every fourth frame
colours:
        lda frame
        and #3
        beq +
        rts
+       lda frame
        lsr
        lsr
        sta t0
        lda frame+1
        lsr
        ror t0
        lsr
        ror t0
        lda t0                      ; the step: (frame / 4) mod ANIM_STEPS (a power of 2)
        and #ANIM_STEPS - 1
        sta t0
        lda #0
        sta t0+1
        lda #<L_ANIM                ; its colours: 3 x ANIM_N bytes a step
        sta aptr
        lda #>L_ANIM
        sta aptr+1
        ldx t0
        beq +
-       clc
        lda aptr
        adc #<(3 * ANIM_N)
        sta aptr
        lda aptr+1
        adc #>(3 * ANIM_N)
        sta aptr+1
        dex
        bne -
+       ldy #0
-       lda (aptr),y
        sta $d100 + ANIM_FIRST,y
        iny
        cpy #ANIM_N
        bne -
        ldx #0
-       lda (aptr),y
        sta $d200 + ANIM_FIRST,x
        iny
        inx
        cpx #ANIM_N
        bne -
        ldx #0
-       lda (aptr),y
        sta $d300 + ANIM_FIRST,x
        iny
        inx
        cpx #ANIM_N
        bne -
        rts

; ---------------------------------------------------------------- sound

; the SIDs' voices set up, the tune at its start
sound_start:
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
        bit $d06f                   ; NTSC: the SIDs' clock is another, and so are the notes
        bpl +
        ldx #2 * TUNE_NOTES - 1
-       lda note_lo + 2 * TUNE_NOTES,x
        sta note_lo,x
        dex
        bpl -
+       lda #0
        ldx #mus_acc
-       sta 0,x                     ; (mus_acc to crk)
        inx
        cpx #crk + 1
        bne -
        ldx #7
-       sta SOUND,x
        dex
        bpl -
        lda $d012
        ora #1
        sta rnd
        rts
sid1_set: !byte $18, $00            ; quiet while it is set up
        !byte $05, $0a, $06, $6a    ; voice 1, the melody: struck, rings on, dies away
        !byte $0c, $09, $0d, $39    ; voice 2, the broken chords: softer
        !byte $04, $10, $0b, $10, $12, $00
        !byte $17, $00, $18, $0d    ; no filter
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

; once a frame
sound:
        ; the fire: as loud on each side as the frame program says; a crackle now and then
        lda FIREV
        cmp #16
        bcc +
        lda #15
+       sta SOUND+4
        ora #$10
        sta SID_R2 + $18
        lda FIREV+2
        cmp #16
        bcc +
        lda #15
+       sta SOUND+5
        ora #$10
        sta SID_L2 + $18
        lda crk
        beq +
        lda #$80                    ; (let go: a note begins when its gate goes from 0 to 1)
        sta SID_R2 + $04
        sta SID_L2 + $04
        lda #0
        sta crk
        beq ++
+       jsr random
        cmp #34
        bcs ++
        jsr random
        ora #$60
        sta SID_R2 + $01
        sta SID_L2 + $01
        lda #$81
        sta SID_R2 + $04
        sta SID_L2 + $04
        sta crk
++
        ; voice 3 of the first pair: a bump as the eye is stopped, else footsteps as it moves
        lda s3on
        beq +
        and #$fe
        sta SID_R1 + $12
        sta SID_L1 + $12
        lda #0
        sta s3on
+       lda hit
        beq .feet
        ldx washit
        sta washit
        cpx #0
        bne .feet
        lda #$03                    ; a bump: a low pulse that dies away
        ldx #$06
        ldy #$41
        inc SOUND+7
        jsr voice3
        bra .tune
.feet   lda hit
        sta washit
        lda moved
        bne +
        lda #<(STEP_T / 2)          ; standing: the first step comes soon after setting off
        sta step_t
        lda #>(STEP_T / 2)
        sta step_t+1
        bra .tune
+       clc
        lda step_t
        adc dt
        sta step_t
        lda step_t+1
        adc #0
        sta step_t+1
        lda step_t
        cmp #<STEP_T
        lda step_t+1
        sbc #>STEP_T
        bcc .tune
        lda #0
        sta step_t
        sta step_t+1
        lda foot
        eor #1
        sta foot
        inc SOUND+6
        lda px+1                    ; on the rug?
        cmp #<RUG_X0
        lda px+2
        sbc #>RUG_X0
        bcc .wood
        lda px+1
        cmp #<RUG_X1
        lda px+2
        sbc #>RUG_X1
        bcs .wood
        lda py+1
        cmp #<RUG_Y0
        lda py+2
        sbc #>RUG_Y0
        bcc .wood
        lda py+1
        cmp #<RUG_Y1
        lda py+2
        sbc #>RUG_Y1
        bcs .wood
        lda foot                    ; a soft step: low noise, very short
        ora #$02
        ldx #$01
        bra +
.wood   lda foot                    ; a step on the boards: noise, a little higher for one foot
        asl
        asl
        adc #$0a
        ldx #$02
+       ldy #$81
        jsr voice3
.tune   ; the tune: a step of it when its time has come
        clc
        lda mus_acc
        adc dt
        sta mus_acc
        lda mus_acc+1
        adc #0
        sta mus_acc+1
        lda mus_acc
        cmp #<MSTEP
        lda mus_acc+1
        sbc #>MSTEP
        bcs +
        rts
+       sec
        lda mus_acc
        sbc #<MSTEP
        sta mus_acc
        lda mus_acc+1
        sbc #>MSTEP
        sta mus_acc+1
        lda mus_pos
        sta SOUND
        lda mus_pos+1
        sta SOUND+1
        clc
        lda mus_pos
        adc #<L_TUNE
        sta aptr
        lda mus_pos+1
        adc #>L_TUNE
        sta aptr+1
        ldy #0
        lda (aptr),y                ; the melody: nothing, let go, or a note
        beq ++
        cmp #$ff
        bne +
        lda #$10
        sta SID_R1 + $04
        sta SID_L1 + $04
        bne ++
+       tax
        stx SOUND+2
        lda note_lo,x
        sta SID_R1
        sta SID_L1
        lda note_hi,x
        sta SID_R1 + $01
        sta SID_L1 + $01
        lda #$11
        sta SID_R1 + $04
        sta SID_L1 + $04
++      clc
        lda aptr
        adc #<TUNE_LEN
        sta aptr
        lda aptr+1
        adc #>TUNE_LEN
        sta aptr+1
        lda (aptr),y                ; the broken chords likewise
        beq ++
        cmp #$ff
        bne +
        lda #$10
        sta SID_R1 + $0b
        sta SID_L1 + $0b
        bne ++
+       tax
        lda note_lo,x
        sta SID_R1 + $07
        sta SID_L1 + $07
        lda note_hi,x
        sta SID_R1 + $08
        sta SID_L1 + $08
        lda #$11
        sta SID_R1 + $0b
        sta SID_L1 + $0b
++      inw mus_pos
        lda mus_pos
        cmp #<TUNE_LEN
        lda mus_pos+1
        sbc #>TUNE_LEN
        bcc +
        lda #0
        sta mus_pos
        sta mus_pos+1
+       rts

; voice 3 of the first pair struck: A its pitch (the high byte), X its attack and decay, Y its waveform
voice3: sta SID_R1 + $0f
        sta SID_L1 + $0f
        stx SID_R1 + $13
        stx SID_L1 + $13
        lda #0
        sta SID_R1 + $0e
        sta SID_L1 + $0e
        sta SID_R1 + $10
        sta SID_L1 + $10
        sta SID_R1 + $14
        sta SID_L1 + $14
        lda #$08
        sta SID_R1 + $11
        sta SID_L1 + $11
        tya
        ora #1
        sta SID_R1 + $12
        sta SID_L1 + $12
        sta s3on
        rts

random: lda rnd
        asl
        bcc +
        eor #$1d
+       sta rnd
        rts

note_lo = L_TUNE + 2 * TUNE_LEN     ; the notes for the SID: low bytes, high bytes (PAL's
note_hi = note_lo + TUNE_NOTES      ;   clock; NTSC's behind them)

leave:  lda #0                      ; quiet first
        sta SID_R1 + $18
        sta SID_L1 + $18
        sta SID_R2 + $18
        sta SID_L2 + $18
        ldz #MCP_RESET              ; the MCP as a program expects to find it (rounding to nearest)
        lda #0
        sta [ctrl],z
        +show_leave

; the CIA's clock (timer A, counting down) into X (low) and Y (high)
read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t_noram: !text "ROOM NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp: !text "ROOM NEEDS THE M65-MCP.", 13, 0
c_trow:   !32 ((2 * NROW) << 16) | 0        ; PRUNs: the passes, the first entry
c_tcol:   !32 (320 << 16) | 0
c_tspr:   !32 (N_SPR << 16) | 0
c_frame:  !32 (1 << 16) | P_FRAME
c_rows:   !32 (NROW << 16) | P_ROWS
c_cols:   !32 (320 << 16) | P_COLS
c_things: !32 (NOBJ << 16) | P_THINGS
c_thing:  !32 (1 << 16) | P_THING           ; (the passes written for each thing)
v_angle:  !32 0
v_fwd:    !32 0
v_zero:   !32 0
done:     !fill NOBJ

fr_lo:   !byte <L_FRAME0, <L_FRAME1, <L_FRAME2, <L_FRAME3, <L_FRAME4, <L_FRAME5, <L_FRAME6, <L_FRAME7
fr_hi:   !byte >L_FRAME0, >L_FRAME1, >L_FRAME2, >L_FRAME3, >L_FRAME4, >L_FRAME5, >L_FRAME6, >L_FRAME7
rows_lo: !byte <L_ROWS0, <L_ROWS1
rows_hi: !byte >L_ROWS0, >L_ROWS1
cols_lo: !byte <L_COLS0, <L_COLS1
cols_hi: !byte >L_COLS0, >L_COLS1
spr_lo:  !byte <L_SPR00, <L_SPR01, <L_SPR02, <L_SPR03, <L_SPR04, <L_SPR05, <L_SPR06, <L_SPR07
         !byte <L_SPR10, <L_SPR11, <L_SPR12, <L_SPR13, <L_SPR14, <L_SPR15, <L_SPR16, <L_SPR17
spr_hi:  !byte >L_SPR00, >L_SPR01, >L_SPR02, >L_SPR03, >L_SPR04, >L_SPR05, >L_SPR06, >L_SPR07
         !byte >L_SPR10, >L_SPR11, >L_SPR12, >L_SPR13, >L_SPR14, >L_SPR15, >L_SPR16, >L_SPR17
!if SPR_BANKS != 8 {
        !error "the tables above are for 8 banks of the things' jobs"
}

solid:  +solids                     ; what stands in the room: x0, x1, y0, y1 (8.8), the eye's margin added
tour_from: +tour_from               ; the round: the angle, x, y it starts from,
tour:   +tour                       ;   and its steps: turn, fwd, how long (in 256 ticks of the clock)

        +show_data
code_end:
!if code_end > DATA_AT {
        !error "the program runs into room_data.bin"
}

* = DATA_AT
        !binary "room_data.bin"
data_end:
!if data_end > SCR0 {
        !error "the data runs into the screen RAM"
}

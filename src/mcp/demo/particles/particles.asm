; particles - MCP-4's first program on the MEGA65: 255 particles (balls, a
; rope bridge, a cloth, a lattice of springs, two jelly blocks, a rigid one
; and a hand to push them about with) on a hilly ground. The M65-MCP does the
; physics in its state memory (particles.py has the programs and the scene;
; run.py builds and runs it); the 45GS02 finds the pairs that may touch.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/particles.prg particles.asm
;
; A frame:
;   the links' stretch, as the MCP noted it in the last frame, comes out of
;     the window: a link of the rope or the cloth stretched too far tears
;     (its stiffness in the vertex array becomes 0)
;   the hand's place goes to the MCP (four held particles), a shake if one
;     is asked for, then the step program: a pass a particle moves it and
;     stores its keys (its place in quarter pixels, its cell, its pixel)
;   the keys come out of the state memory's window (DMA, a byte of every
;     record), the CPU sorts the particles into the cells' chains and goes
;     through each particle's cell and four of its neighbours: two particles
;     near enough by their keys, and not of one thing, are a pair
;   with fire newly pressed the hand takes hold of a particle the list has
;     it in a pair with: a link of its own, the last of the links
;   the pairs go into the vertex array (DMA), PCNT says how many, and one
;     PRUN does the four iterations: contacts, links, bodies, the ground
;   while the MCP does that, the DMA puts the picture back into the frame
;     buffer not shown and the CPU draws the links as lines and the
;     particles (where they were before this step)
;   at the bottom border the screen RAM is swapped
;
; The joystick in port 2, the cursor keys or W A S D move the hand. Fire,
; held, takes hold of what the hand touches (with nothing in reach it is a
; shake); SPACE shakes everything (with left or right: that way); RETURN
; drops the balls again and makes the torn links whole. Left alone for ten
; seconds the demo plays by itself. ESC or RUN/STOP leaves it, for BASIC 65.
; Both frame buffers are in the 512 KB core's extended memory, $60000 and
; $70000.
;   $0345-$0346  frames done
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $0348-$035B  CIA 2's timer A at ten places of the last frame (+mark)
;   $035C-$035D  the pairs in the last frame's list; $035E-$035F the most so far
;   $0368-$036B  the pairs, added up over all frames
;   $036C-$036D  the longest frame's work so far, in ticks of the CIA's
;                clock (write 0 to start again); $036E-$036F the last one's
;   $0370-$0371  not 0: stop when this many frames are done (the state
;                memory's first 14 KB are then at $54000 and $0372 is 1;
;                write $0372 = 0 to go on)
;   $0373        bit 7 set: bits 0-6 are the input (up, down, left, right,
;                fire, drop, shake) instead of the joystick's and the keys'
;   $0374-$0375  the longest search so far, in ticks
;   $0376-$0378  the hand: x (2 bytes), y; $0379: the frame buffer drawn
;                into last (0: $60000, 1: $70000)
;   $037A-$037D  CIA 2's timer A and B when the last frame was shown
;   $037E        links torn so far; $037F: 1 while the hand has hold of something
;   $0380-$039F  the ticks between each two of the marks 0 to 8, added up
;                over all frames (eight sums of 32 bits)

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "particles.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
BG      = $40000            ; the picture behind
DAT     = $50000            ; the particles as they start, the ground, the links
DUMP    = $54000            ; where a stop puts the state
SCR0    = $c000
SCR1    = $c800
KEYS    = $7000             ; the keys, a page a field: a particle's is at its number
KXQ     = KEYS              ;   x and y in quarter pixels (the low bytes)
KYQ     = KEYS + $100
KCX     = KEYS + $200       ;   its cell: column 0-39, row 0-24
KCY     = KEYS + $300
KPXL    = KEYS + $400       ;   the pixel of where it was
KPXH    = KEYS + $500
KPY     = KEYS + $600
NEXT    = KEYS + $700       ; the next particle in its cell's chain (ids: 1 to 255, 0 none)
HEAD    = KEYS + $800       ; a cell's first: GRID_W x GRID_H bytes
LIVEA   = KEYS + $d00       ; the links as they are now: their two particles (the last link is the
LIVEB   = KEYS + $e00       ;   hand's own, and changes),
LIVECOL = KEYS + $f00       ;   their colour (0: torn, not drawn)
PAIRBUF = $8000             ; the list: 8 bytes a pair, MAXPAIRS of them
STR     = $a000             ; a link's stretch in pixels as the MCP noted it (a byte each)
HEAL    = $a100             ; not 0: the link was just made whole, and may be stretched until it is not
STATS   = $0340
MARKS   = $0348
PAIRS   = $035c
PAIRSUM = $0368
PHASES  = $0380
WORST   = $036c
LAST    = $036e
STOPAT  = $0370
STOPPED = $0372
TESTJOY = $0373
WORSTS  = $0374
HANDAT  = $0376
DRAWN   = $0379
TORN    = $037e
HELD    = $037f
SHOWN   = $037a
CHROUT  = $ffd2
IDLE_FRAMES = 600           ; without input: then the demo plays by itself

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) its vertex page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form (its low two bytes set for each)
ptr     = $12               ; (4) a pixel in the frame buffer drawn into
p       = $16               ; (2) the cell's row in HEAD, and
p2      = $18               ; (2)   the row below, a cell to the left
npairs  = $1c               ; (2)
zi      = $1e               ; the search's particle: its id,
xi      = $1f               ;   its x key,
yi1     = $20               ;   its y key less one,
gi      = $21               ;   its group,
thr     = $22               ; (2) the bound for a partner of radius class 0, 1,
pil     = $24               ;   its pointer in the state memory (words)
pih     = $25
cxi     = $26               ;   its cell's column
sx      = $27
t0      = $28               ; (4) scratch
frame   = $2c               ; (2)
back    = $2e               ; the frame buffer not shown: 0 FB0, 1 FB1
joy     = $2f               ; this frame's input,
joy_was = $30               ;   the last one's,
new     = $31               ;   what is newly asked for
idle    = $32               ; (2) frames since the last input
script_at = $34
script_left = $35
hx      = $36               ; (2) the hand
hy      = $38
xl      = $39               ; the drawing: a column of pixels (2 bytes),
xh      = $3a
yl      = $3b               ;   the top row's offset in it (2 bytes),
yh      = $3c
colour  = $3d
di      = $3e
oy      = $3f               ; the list's end: its byte in the page
holding = $40               ; the hand has hold of something
shake_next = $41            ; it found nothing to take hold of: a shake, next frame
xal     = $42               ; a link's line: its ends (x 2 bytes, y),
xah     = $43
ya      = $44
xbl     = $45
xbh     = $46
yb      = $47
adx     = $48               ;   how far it goes each way, and whether backward ($80),
ady     = $49
sdx     = $4a
sdy     = $4b
err     = $4c
xc      = $4d               ;   the column in its card (or how many are left in it)

!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the four bytes at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro wide .op, .b1, .b2 {         ; a wide form: its two bytes
        ldz #.op * 2
        lda #.b1
        sta [wide],z
        inz
        lda #.b2
        sta [wide],z
}
!macro mark .k {                    ; the clock, at place .k of the frame
        jsr read_clock
        stx MARKS + 2 * .k
        sty MARKS + 2 * .k + 1
}
!macro add32 .sum, .v {             ; a 32-bit sum += a 16-bit number
        clc
        lda .sum
        adc .v
        sta .sum
        lda .sum+1
        adc .v+1
        sta .sum+1
        bcc +
        inc .sum+2
        bne +
        inc .sum+3
+
}
!macro max16 .most, .v {            ; .most = the larger of it and .v
        lda .v+1
        cmp .most+1
        bcc ++
        bne +
        lda .v
        cmp .most
        bcc ++
+       lda .v
        sta .most
        lda .v+1
        sta .most+1
++
}

; the particles of one cell's chain against the search's: A the chain's
; first (not 0). Two particles are near enough if
;     SQ[dx] + SQ[dy] < thr[the partner's radius class]
; where SQ[d] is floor(d * d / 4) for a difference of up to 31 quarter
; pixels, and 255 beyond. The keys are low bytes; two particles in cells
; side by side are less than 64 quarter pixels apart, so the difference of
; the bytes is the difference. (After the first compare the carry is
; clear, hence yi1.)
; .kind: what the search's particle is. 0 a ball: every one near enough is
; a pair. 1 of a thing that does not touch itself (a body, the cloth, the
; rope, the hand): its own are passed over before anything is worked out.
; 2 of a thing that does (the lattice): found looks whether a link joins
; the two.
!macro chain .kind {
        tax
!if .kind != 1 {
        sec                         ; (and set wherever the loop is entered)
}
.loop
!if .kind = 1 {
        lda T_GRP-1,x
        cmp gi
        beq .next
        sec
}
        lda KXQ-1,x
        sbc xi
        tay
        lda T_SQ,y
        cmp #THRMAX
        bcs .next
        sta sx
        lda KYQ-1,x
        sbc yi1
        tay
        lda T_SQ,y
        clc
        adc sx
        bcs .next
        ldy T_RC-1,x
        cmp thr,y
        bcs .next
!if .kind = 2 {
        jsr found
} else {
        jsr emit
}
.next   lda NEXT-1,x
        tax
        bne .loop
}

; the search's particle against its own cell's chain after it, and the
; cells below left, to the right, below and below right
!macro cells .kind {
        lda NEXT-1,x
        beq +
        +chain .kind
+       ldy cxi
        lda (p2),y                  ; below left
        beq +
        +chain .kind
        ldy cxi
+       iny
        lda (p),y                   ; to the right
        beq +
        +chain .kind
        ldy cxi
        iny
+       lda (p2),y                  ; below
        beq +
        +chain .kind
        ldy cxi
        iny
+       iny
        lda (p2),y                  ; below right
        beq +
        +chain .kind
+
}

; a link's line along x, a pixel a column: .up, the rows go up as it goes
!macro xline .up {
.px     lda colour
        sta [ptr],z
        dey
        beq .done
        sec
        lda err
        sbc ady
        bcs .keep
        adc adx                     ; (the carry is clear) a row on
        sta err
!if .up {
        sec
        lda ptr
        sbc #8
        sta ptr
        bcs .col
        dec ptr+1
} else {
        clc
        lda ptr
        adc #8
        sta ptr
        bcc .col
        inc ptr+1
}
        bra .col
.keep   sta err
.col    dec xc                      ; the next column: in this card,
        beq .card
        inc ptr
        bne .px
        inc ptr+1
        bra .px
.card   lda #8                      ;   or the next card's first
        sta xc
        clc
        lda ptr
        adc #<1593
        sta ptr
        lda ptr+1
        adc #>1593
        sta ptr+1
        bra .px
.done
}
; and along y, a pixel a row: .left, the columns go left as it goes down
!macro yline .left {
.px     lda colour
        sta [ptr],z
        dey
        beq .done
        sec
        lda err
        sbc adx
        bcs .keep
        adc ady                     ; (the carry is clear) a column on
        sta err
!if .left {
        dec xc
        bpl +
        lda #7                      ; into the card to the left
        sta xc
        sec
        lda ptr
        sbc #<1593
        sta ptr
        lda ptr+1
        sbc #>1593
        sta ptr+1
        bra .row
+       lda ptr
        bne +
        dec ptr+1
+       dec ptr
} else {
        inc xc
        lda xc
        cmp #8
        bne +
        lda #0                      ; into the card to the right
        sta xc
        clc
        lda ptr
        adc #<1593
        sta ptr
        lda ptr+1
        adc #>1593
        sta ptr+1
        bra .row
+       inc ptr
        bne .row
        inc ptr+1
}
        bra .row
.keep   sta err
.row    clc
        lda ptr
        adc #8
        sta ptr
        bcc .px
        inc ptr+1
        bra .px
.done
}

; a column of a particle's pixels: ptr = the frame buffer's byte at column
; xl/xh, the top row; then on to the next column. A = the colour
!macro column {
        ldy xl
        lda xh
        bne .hi
        clc
        lda XOL,y
        adc yl
        sta ptr
        lda XOH,y
        adc yh
        sta ptr+1
        bra .go
.hi     clc
        lda XOL2,y
        adc yl
        sta ptr
        lda XOH2,y
        adc yh
        sta ptr+1
.go     inc xl
        bne +
        inc xh
+       lda colour
}
!macro rows3 {                      ; rows 1 to 3 of the five
        ldz #8
        sta [ptr],z
        ldz #16
        sta [ptr],z
        ldz #24
        sta [ptr],z
}
!macro rows5 {
        ldz #0
        sta [ptr],z
        +rows3
        ldz #32
        sta [ptr],z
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
        bcs go
        ldx #<t_old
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
        ldx #$5f                    ; this page's bytes: 0
        lda #0
-       sta STATS,x
        dex
        bpl -
        sta frame
        sta frame+1
        sta joy_was
        sta script_at
        sta ptr+3
        lda SCRIPT
        sta script_left
        lda #<IDLE_FRAMES           ; it plays by itself from the start
        sta idle
        lda #>IDLE_FRAMES
        sta idle+1
        lda #0
        sta holding
        sta shake_next
        ldx #0                      ; the links as they start: all whole, the hand's own holding nothing
-       lda T_LINKA,x
        sta LIVEA,x
        lda T_LINKB,x
        sta LIVEB,x
        lda T_LINKCOL,x
        sta LIVECOL,x
        lda #0
        sta HEAL,x
        sta STR,x
        inx
        bne -
        lda #<HAND_X
        sta hx
        lda #>HAND_X
        sta hx+1
        lda #HAND_Y
        sta hy
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette palette
        lda #^FB0                   ; the picture into both
        sta dma_bg_bank
        +dma dma_bg
        lda #^FB1
        sta dma_bg_bank
        +dma dma_bg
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

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr vpage, MCP_VINDATA
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr mptr, MCP_MEMFORM
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        ldz #MCP_MPPTR
        sta [ctrl],z
        inz
        sta [ctrl],z
        ; the programs into MPLOAD from entry 0; the particles, the bodies'
        ; stiffness and the ground into the state memory through the window,
        ; and 0 where the links' stretch will be noted and where the key
        ; records are; the links and the hand's own into the vertex array
        +dma dma_init
        lda #MCP_RD                 ; toward -infinity: a store of an integer is a floor
        ldz #MCP_REGFORM + MCP_SETCTRL
        sta [ctrl],z
        +wide MCPW_PCNT, $10 | ((NLINKS + 1) >> 8), (NLINKS + 1) & 255      ; C1: the links, and the hand's own
        +wide MCPW_PCNT, $30 | (NBODIES >> 8), NBODIES & 255    ; C3: the bodies
        +mcp_wait ctrl

; ---------------------------------------------------------------- a frame
frame_loop:
        +mark 0
        jsr input                   ; joy, new; the hand moved
        lda new
        and #J_DROP
        beq +
        +dma dma_drop               ; the balls as they started (the unit is idle), and every link
        ldx #NLINKS - 1             ;   whole again: its record, its colour; and time to pull together
-       lda T_LINKCOL,x
        sta LIVECOL,x
        lda #1
        sta HEAL,x
        dex
        cpx #$ff
        bne -
+       jsr tears                   ; the links stretched too far tear
        ; the hand: four held particles, at (hx, hy) and HAND_D on from it
        ; each way. Their places and old places are the same: no velocity
        lda hx
        sta c_hx
        clc
        adc #HAND_D
        sta c_hx5
        lda hx+1
        sta c_hx+1
        adc #0
        sta c_hx5+1
        lda hy
        sta c_hy
        clc
        adc #HAND_D
        sta c_hy5
        +mem MCPM_FILD, 0, c_hx
        +mem MCPM_FILD, 1, c_hy
        +mem MCPM_FILD, 2, c_hx5
        +mem MCPM_FILD, 3, c_hy5
!for .k, 0, 3 {
        +mem MCPM_PSET, 1, c_hand + 4 * .k              ; P1 = the particle
        +wide MCPW_VOUT, (MCPV_F32 << 4) | (2 * (.k & 1)), $01      ; x: F0 or F2
        +wide MCPW_VOUT, (MCPV_F32 << 4) | (1 + (.k & 2)), $21      ; y: F1 or F3
        +wide MCPW_VOUT, (MCPV_F32 << 4) | (2 * (.k & 1)), $41      ; and the old ones
        +wide MCPW_VOUT, (MCPV_F32 << 4) | (1 + (.k & 2)), $61
}
        lda new                     ; a shake: a pass a particle of the kick program
        and #J_SHAKE
        beq ++
        ldx #0                      ; with left: that way (the old place moves right),
        lda joy
        and #$04
        bne +
        ldx #4                      ;   with right,
        lda joy
        and #$08
        bne +
        ldx #8                      ;   or straight up
+       ldy #0
-       lda c_kick_side,x
        sta c_side,y
        inx
        iny
        cpy #4
        bne -
        +mem MCPM_FMOVE, 13, c_side
        +mem MCPM_FMOVE, 14, c_kick_up
        +mem MCPM_PSET, 1, c_zero
        +mem MCPM_PRUN, 0, c_prun_kick
++
        ; the step: every particle moves, and its keys are stored
        +mem MCPM_FMOVE, 15, c_damp
        +mem MCPM_PSET, 1, c_zero
        +mem MCPM_PSET, 2, c_keys
        +mem MCPM_PRUN, 0, c_prun_step
        +mcp_wait ctrl
        +mark 1

        ; the pairs that may touch
        +dma dma_keys               ; the keys out of the window
        +mark 2
        jsr grid                    ; the particles into the cells' chains
        +mark 3
        jsr pairs                   ; the list
        +mark 4
        jsr grab                    ; the hand takes hold, or lets go
        lda #<CAND_AT               ; into the vertex array after the links
        ldz #4
        sta [vpage],z
        lda #>CAND_AT
        inz
        sta [vpage],z
        lda npairs                  ; (8 bytes a pair)
        asl
        sta dma_list_n
        lda npairs+1
        rol
        asl dma_list_n
        rol
        asl dma_list_n
        rol
        sta dma_list_n+1
        +dma dma_list
        ldz #MCPW_PCNT * 2          ; PCNT C0, the pairs
        lda npairs+1
        sta [wide],z
        inz
        lda npairs
        sta [wide],z
        +mem MCPM_PRUN, 0, c_prun_iter      ; the four iterations
        +mark 5

        ; meanwhile: the picture, as the particles were before this step
        lda back
        clc
        adc #^FB0
        sta dma_bg_bank
        sta ptr+2
        +dma dma_bg
        +mark 6
        jsr draw
        +mark 7
        +mcp_wait ctrl
        +mark 8

        ldz #MCP_STATUS             ; did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        ldx #0                      ; the ticks between the marks, added up
        ldy #0
-       sec
        lda MARKS,x
        sbc MARKS+2,x
        sta t0
        lda MARKS+1,x
        sbc MARKS+3,x
        sta t0+1
        clc
        lda PHASES,y
        adc t0
        sta PHASES,y
        lda PHASES+1,y
        adc t0+1
        sta PHASES+1,y
        lda PHASES+2,y
        adc #0
        sta PHASES+2,y
        lda PHASES+3,y
        adc #0
        sta PHASES+3,y
        iny
        iny
        iny
        iny
        inx
        inx
        cpx #16
        bne -
        sec                         ; the search's time: the longest so far?
        lda MARKS+2
        sbc MARKS+10
        sta t0
        lda MARKS+3
        sbc MARKS+11
        sta t0+1
        +max16 WORSTS, t0
        sec                         ; and the frame's work
        lda MARKS
        sbc MARKS+16
        sta LAST
        lda MARKS+1
        sbc MARKS+17
        sta LAST+1
        +max16 WORST, LAST
        lda npairs
        sta PAIRS
        lda npairs+1
        sta PAIRS+1
        +add32 PAIRSUM, npairs
        +max16 PAIRS+2, npairs
        lda hx
        sta HANDAT
        lda hx+1
        sta HANDAT+1
        lda hy
        sta HANDAT+2
        lda back
        sta DRAWN
        lda holding
        sta HELD
        inw frame
        lda frame
        sta STATS+5
        lda frame+1
        sta STATS+6

        lda STOPAT                  ; a stop asked for at this frame?
        ora STOPAT+1
        beq +
        lda frame
        cmp STOPAT
        bne +
        lda frame+1
        cmp STOPAT+1
        bne +
        +dma dma_dump               ; the state for a look at it
        lda #1
        sta STOPPED
-       lda STOPPED
        bne -
+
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
++      +mark 9
        lda $dd04
        sta SHOWN
        lda $dd05
        sta SHOWN+1
        lda $dd06
        sta SHOWN+2
        lda $dd07
        sta SHOWN+3
        jmp frame_loop

; ------------------------------------------------------------ the search

; the particles into their cells' chains, the highest id first: a chain rises
grid:
        +dma dma_heads              ; no cell has any
        ldx #NPART
-       ldy KCY-1,x
        lda ROWL,y
        sta p
        lda ROWH,y
        sta p+1
        ldy KCX-1,x
        lda (p),y
        sta NEXT-1,x
        txa
        sta (p),y
        dex
        bne -
        rts

; the list: each particle against those after it in its own cell's chain,
; and against the cells below left, to the right, below and below right
; (+cells)
pairs:
        lda #>PAIRBUF               ; the list's end: its page in emit's four stores, its byte in oy
        sta e0+2
        sta e1+2
        sta e2+2
        sta e3+2
        lda #0
        sta oy
        lda #$a4                    ; (emit's first instruction: LDY oy)
        sta emit
        lda #oy
        sta emit+1
        ldx #1
.each   stx zi
        lda KXQ-1,x
        sta xi
        lda KYQ-1,x
        sec
        sbc #1
        sta yi1
        lda T_GRP-1,x
        sta gi
        ldy T_RC-1,x
        lda THRA,y
        sta thr
        lda THRB,y
        sta thr+1
        lda P8L-1,x
        sta pil
        lda P8H-1,x
        sta pih
        ldy KCY-1,x
        lda ROWL,y
        sta p
        lda ROWH,y
        sta p+1
        lda ROW2L,y
        sta p2
        lda ROW2H,y
        sta p2+1
        lda KCX-1,x
        sta cxi
        lda gi                      ; by what it is
        bne +
        jmp .ball
+       bpl +
        jmp .apart
+       +cells 2
        jmp .on
.ball   +cells 0
        jmp .on
.apart  +cells 1
.on     ldx zi
        inx                         ; (after id 255: 0)
!if NPART < 255 {
        cpx #NPART + 1
}
        beq +
        jmp .each
+       jsr count
        lda npairs                  ; none at all: one pair that is far apart (PCNT's 0 is 4,096)
        ora npairs+1
        bne +
        ldx #FAR_B + 1
        lda #<(8 * FAR_A)
        sta pil
        lda #>(8 * FAR_A)
        sta pih
        jsr emit
        jsr count
+       rts

; npairs = the list's length: 32 pairs a page, 8 bytes a pair
count:
        sec
        lda e0+2
        sbc #>PAIRBUF
        sta t0
        lsr
        lsr
        lsr
        sta npairs+1
        lda t0
        asl
        asl
        asl
        asl
        asl
        sta npairs
        lda oy
        lsr
        lsr
        lsr
        tsb npairs
        rts

; a pair near enough, the search's particle being of a thing that touches
; itself: the search's particle and X. Not a pair if they are of the same
; thing and have a link between them (the higher one's id so much above the
; lower one's as one of the lower one's four numbers says). Keeps X; the
; carry set
found:
        lda T_GRP-1,x
        beq emit
        cmp gi
        bne emit
        txa
        sec
        sbc zi
        bcs +
        eor #$ff                    ; X is the lower
        adc #1
        stx t0
        ldy t0
        bra ++
+       ldy zi
++      cmp T_LD0-1,y
        beq .no
        cmp T_LD1-1,y
        beq .no
        cmp T_LD2-1,y
        beq .no
        cmp T_LD3-1,y
        beq .no
emit:   ldy oy                      ; (with the list full, MAXPAIRS in it: BRA .no)
        lda pil                     ; the record: the two particles' pointers
e0:     sta PAIRBUF,y
        lda pih
e1:     sta PAIRBUF+1,y
        lda P8L-1,x
e2:     sta PAIRBUF+2,y
        lda P8H-1,x
e3:     sta PAIRBUF+3,y
        tya
        clc
        adc #8
        sta oy
        bcc .no
        inc e0+2                    ; the next page
        inc e1+2
        inc e2+2
        inc e3+2
        lda e0+2
        cmp #>(PAIRBUF + 8 * MAXPAIRS)
        bne .no
        lda #$80
        sta emit
        lda #.no - emit - 2
        sta emit+1
.no     sec
        rts

; ------------------------------------------------------------ the links

; the links' stretch as the last frame's iterations noted it comes out of
; the window; a link stretched as far as its T_TEAR says tears: its
; stiffness in the vertex array 0, its colour 0. (The unit is idle.)
tears:
        +dma dma_stretch
        ldx #NLINKS - 1
.t      lda STR,x
        bmi .slack
        cmp T_TEAR,x
        bcc .slack
        lda HEAL,x                  ; too far: unless it was just made whole, or is torn already
        bne .tnext
        lda LIVECOL,x
        beq .tnext
        lda #0
        sta LIVECOL,x
        inc TORN
        stx t0                      ; VINPTR = its record's byte 8
        txa
        asl
        asl
        asl
        asl
        ora #8
        ldz #4
        sta [vpage],z
        lda t0
        lsr
        lsr
        lsr
        lsr
        inz
        sta [vpage],z
        lda #0
        ldz #0
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        bra .tnext
.slack  lda #0
        sta HEAL,x
.tnext  dex
        cpx #$ff
        bne .t
        rts

; the hand's own link, the last of the list. With fire let go it holds
; nothing (its stiffness 0). With fire newly pressed it takes the first pair
; of the frame's list that has one of the hand's particles in it: from that
; one to the other, GRAB_LEN long. With none there: a shake, next frame.
grab:
        lda holding
        beq .gfree
        lda joy
        and #J_FIRE
        bne .gdone
        lda #<(GRAB_AT + 8)         ; let go
        ldz #4
        sta [vpage],z
        lda #>(GRAB_AT + 8)
        inz
        sta [vpage],z
        lda #0
        ldz #0
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        sta holding
        sta LIVECOL + NLINKS
.gdone  rts
.gfree  lda new
        and #J_FIRE
        beq .gdone
        lda #<PAIRBUF
        sta p
        lda #>PAIRBUF
        sta p+1
        lda npairs
        sta t0
        lda npairs+1
        sta t0+1
.gpair  ldy #0                      ; the first of the pair: one of the hand's?
        jsr .ghand
        bcc .gfirst
        ldy #2                      ; the second?
        jsr .ghand
        bcc .gsecond
        clc
        lda p
        adc #8
        sta p
        bcc +
        inc p+1
+       lda t0
        bne +
        dec t0+1
+       dec t0
        lda t0
        ora t0+1
        bne .gpair
        lda #1                      ; nothing within reach
        sta shake_next
        rts
.gfirst ldy #0                      ; t0+2, t0+3 = the hand's pointer; sx, xi = the other's
        lda (p),y
        sta t0+2
        iny
        lda (p),y
        sta t0+3
        iny
        lda (p),y
        sta sx
        iny
        lda (p),y
        sta xi
        bra .gwrite
.gsecond ldy #0
        lda (p),y
        sta sx
        iny
        lda (p),y
        sta xi
        iny
        lda (p),y
        sta t0+2
        iny
        lda (p),y
        sta t0+3
.gwrite lda #<GRAB_AT               ; the record: the two pointers, the length, a stiffness of 1
        ldz #4
        sta [vpage],z
        lda #>GRAB_AT
        inz
        sta [vpage],z
        ldz #0
        lda t0+2
        sta [vpage],z
        lda t0+3
        sta [vpage],z
        lda sx
        sta [vpage],z
        lda xi
        sta [vpage],z
        ldx #0
-       lda c_grab,x
        sta [vpage],z
        inx
        cpx #8
        bne -
        lda t0+3                    ; and for the drawing: the particles' numbers (a pointer / 8)
        lsr
        ror t0+2
        lsr
        ror t0+2
        lsr
        ror t0+2
        lda t0+2
        sta LIVEA + NLINKS
        lda xi
        lsr
        ror sx
        lsr
        ror sx
        lsr
        ror sx
        lda sx
        sta LIVEB + NLINKS
        lda #1
        sta holding
        sta LIVECOL + NLINKS
        rts
; the pointer at (p),y: the carry clear if it is one of the hand's four
.ghand  sec
        lda (p),y
        sbc #<(8 * HAND)
        tax
        iny
        lda (p),y
        sbc #>(8 * HAND)
        bne +
        cpx #32
        rts
+       sec
        rts

; ------------------------------------------------------------ the picture

; into the frame buffer at ptr's bank: the links' middles, then the
; particles, from the pixels among the keys
draw:
        ldx #NLINKS                 ; (the hand's own link is the last)
        bra .link
.lnext  ldx di
        dex
        cpx #$ff
        bne .link
        jmp .parts
.link   stx di
        lda LIVECOL,x               ; a link that is whole: a line from one particle's pixel to the other's
        beq .lnext
        sta colour
        ldy LIVEA,x
        lda KPY,y
        cmp #200
        bcs .lnext
        sta ya
        lda KPXL,y
        sta xal
        lda KPXH,y
        sta xah
        ldy LIVEB,x
        lda KPY,y
        cmp #200
        bcs .lnext
        sta yb
        lda KPXL,y
        sta xbl
        lda KPXH,y
        sta xbh
        sec                         ; how far in x, and which way
        lda xbl
        sbc xal
        sta adx
        lda xbh
        sbc xah
        beq +
        cmp #$ff
        bne .lskip
        lda adx                     ; (to the left)
        eor #$ff
        clc
        adc #1
        beq .lskip
        sta adx
        lda #$80
+       sta sdx
        lda adx
        cmp #64
        bcs .lskip
        sec                         ; and in y
        lda yb
        sbc ya
        bcs +
        eor #$ff
        adc #1
        sta ady
        lda #$80
        bra ++
+       sta ady
        lda #0
++      sta sdy
        lda ady
        cmp #64
        bcc +
.lskip  jmp .lnext
+       ldz #0
        lda adx
        cmp ady
        bcs +
        jmp .ymajor
+
        ; along x, from the left end
        lda sdx
        jsr .from
        tya                         ; (.from leaves the start's column in Y)
        and #7
        eor #7
        inc
        sta xc                      ; columns left in its card
        lda adx
        lsr
        sta err
        ldy adx
        iny
        lda sdx
        eor sdy
        bmi +
        +xline 0
        jmp .lnext
+       +xline 1
        jmp .lnext
.ymajor lda sdy                     ; along y, from the upper end
        jsr .from
        tya
        and #7
        sta xc
        lda ady
        lsr
        sta err
        ldy ady
        iny
        lda sdx
        eor sdy
        bmi +
        +yline 0
        jmp .lnext
+       +yline 1
        jmp .lnext

; ptr = the frame buffer's byte of the line's start: the first end (A
; positive) or the second. Leaves the start's column (its low byte) in Y,
; Z as it was
.from   bmi +
        ldy xal
        ldx ya
        lda xah
        bra ++
+       ldy xbl
        ldx yb
        lda xbh
++      bne +
        clc
        lda XOL,y
        adc Y8L,x
        sta ptr
        lda XOH,y
        adc Y8H,x
        sta ptr+1
        rts
+       clc
        lda XOL2,y
        adc Y8L,x
        sta ptr
        lda XOH2,y
        adc Y8H,x
        sta ptr+1
        rts

.parts  ldx #0
        bra .part
.pnext  ldx di
        inx
        cpx #NPART
        bne .part
        rts
.part   stx di
        lda KPY,x                   ; wholly on the screen?
        cmp #2
        bcc .pnext
        cmp #198
        bcs .pnext
        sbc #1                      ; (the carry is clear: less 2) the top row
        tay
        lda Y8L,y
        sta yl
        lda Y8H,y
        sta yh
        lda KPXL,x
        ldy KPXH,x
        beq +
        cpy #2
        bcs .pnext
        cmp #318 - 256
        bcs .pnext
        bra ++
+       cmp #2
        bcc .pnext
++      sty xh
        sta xl
        lda T_COL,x
        sta colour
        lda T_SHAPE,x
        bne +
        jmp .small
+       sec                         ; a disc: five columns from two to the left
        lda xl
        sbc #2
        sta xl
        bcs +
        dec xh
+       +column
        +rows3
        +column
        +rows5
        inc                         ; (its light)
        ldz #8
        sta [ptr],z
        +column
        +rows5
        +column
        +rows5
        +column
        +rows3
        jmp .pnext
.small  sec                         ; three by three
        lda xl
        sbc #1
        sta xl
        bcs +
        dec xh
+       +column
        +rows3
        +column
        +rows3
        +column
        +rows3
        jmp .pnext

; ------------------------------------------------------------ the input

; joy = this frame's input (bits 0-3 up, down, left, right; 4 fire; 5 the
; balls dropped again; 6 a shake): a key, the joystick, the cursor keys or W A S D;
; or what $0373 says; or, left alone for IDLE_FRAMES, the script's. new =
; what of it is new this frame. The hand moves. ESC leaves
input:
        lda #0
        sta joy
        ldy #8                      ; the keys typed since the last frame
-       lda $d610
        beq .typed
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       cmp #$20
        bne +
        lda #J_SHAKE
        tsb joy
        bra ++
+       cmp #$0d
        bne ++
        lda #J_DROP
        tsb joy
++      dey
        bne -
.typed  lda TESTJOY
        bpl +
        and #$7f
        sta joy
        jmp .real
+       lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        and #$1f
        tsb joy
        lda #0                      ; the keys: column 0 has cursor right (row 2) and down (7),
        sta $d614
        lda $d613
        eor #$ff
        sta t0
        and #$04
        beq +
        lda #$08
        tsb joy
+       lda t0
        and #$80
        beq +
        lda #$02
        tsb joy
+       lda $d60f                   ;   $D60F cursor left (bit 0) and up (bit 1), which the matrix
        and #$03                    ;   shows as right and down with a shift
        beq +
        pha
        lda #$0a
        trb joy
        pla
        lsr
        bcc ++
        pha
        lda #$04
        tsb joy
        pla
++      lsr
        bcc +
        lda #$01
        tsb joy
+       lda #1                      ;   column 1 has W (row 1), A (2), S (5); column 2 D (2)
        sta $d614
        lda $d613
        eor #$ff
        sta t0
        and #$02
        beq +
        lda #$01
        tsb joy
+       lda t0
        and #$04
        beq +
        lda #$04
        tsb joy
+       lda t0
        and #$20
        beq +
        lda #$02
        tsb joy
+       lda #2
        sta $d614
        lda $d613
        and #$04
        bne +
        lda #$08
        tsb joy
+       lda joy
        beq .none
.real   lda #0                      ; someone is at it
        sta idle
        sta idle+1
        bra .have
.none   lda idle+1
        cmp #>IDLE_FRAMES
        bcc +
        bne .script
        lda idle
        cmp #<IDLE_FRAMES
        bcs .script
+       inw idle
        bra .have
.script ldy script_at               ; (frames, input), over and over
        lda SCRIPT+1,y
        sta joy
        dec script_left
        bne .have
        iny
        iny
        lda SCRIPT,y
        bne +
        ldy #0
        lda SCRIPT
+       sta script_left
        sty script_at
.have   lda joy_was
        eor #$ff
        and joy
        sta new
        lda shake_next              ; (the hand found nothing to take hold of)
        beq +
        lda #J_SHAKE
        tsb new
        lda #0
        sta shake_next
+
        lda joy
        sta joy_was
        and #$08                    ; the hand: right,
        beq +
        clc
        lda hx
        adc #HAND_STEP
        sta hx
        bcc +
        inc hx+1
+       lda joy
        and #$04                    ;   left,
        beq +
        sec
        lda hx
        sbc #HAND_STEP
        sta hx
        bcs +
        dec hx+1
+       lda hx+1                    ;   not out of its box
        bmi .xlow
        bne +
        lda hx
        cmp #HAND_X0
        bcs +
.xlow   lda #HAND_X0
        sta hx
        lda #0
        sta hx+1
+       lda hx+1
        cmp #>HAND_X1
        bcc ++
        bne +
        lda hx
        cmp #<HAND_X1 + 1
        bcc ++
+       lda #<HAND_X1
        sta hx
        lda #>HAND_X1
        sta hx+1
++      lda joy
        and #$02                    ;   down,
        beq +
        clc
        lda hy
        adc #HAND_STEP
        sta hy
+       lda joy
        and #$01                    ;   up
        beq +
        sec
        lda hy
        sbc #HAND_STEP
        sta hy
+       lda hy
        cmp #HAND_Y0
        bcs +
        lda #HAND_Y0
        sta hy
+       cmp #HAND_Y1 + 1
        bcc +
        lda #HAND_Y1
        sta hy
+       rts

leave:  +show_leave

; the CIA's clock (timer A, counting down) into X (low) and Y (high)
read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t_noram: !text "PARTICLES NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp: !text "PARTICLES NEEDS THE M65-MCP.", 13, 0
t_old:   !text "PARTICLES NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0

c_zero:       !32 0
c_keys:       !32 KEYS_W                            ; P2: the key records
c_damp:       !32 C_DAMP
c_prun_step:  !32 (NPART << 16) | P_STEP            ; a pass a particle
c_prun_kick:  !32 (NPART << 16) | P_KICK
c_prun_iter:  !32 (ITER << 16) | P_ITER             ; a pass an iteration
c_kick_up:    !32 C_KICK_UP
c_kick_side:  !32 C_KICK_SIDE
c_kick_mside: !32 C_KICK_MSIDE
c_kick_none:  !32 0
c_side:       !32 0
c_hand:       !for .k, 0, 3 { !32 8 * (HAND + .k) } ; the hand's particles: their words
c_grab:       !32 C_GRAB_LEN, C_ONE                 ; its own link: how long, a stiffness of 1
c_hx:         !32 0                                 ; its numbers, as integers for FILD
c_hy:         !32 0
c_hx5:        !32 0
c_hy5:        !32 0

zero:   !word 0
banks:  !for .b, 0, 15 { !byte .b }

dma_bg:                             ; the picture into a frame buffer
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word 64000
        !word BG & $ffff
        !byte ^BG
        !word 0
dma_bg_bank: !byte ^FB0
        !byte 0
        !word 0

dma_heads:                          ; HEAD = 0
        !byte $0b, $80, $00, $81, $00, $00
        !byte $03
        !word GRID_W * GRID_H
        !word 0
        !byte 0
        !word HEAD
        !byte 0
        !byte 0
        !word 0

dma_list:                           ; the pairs into the vertex array: VINDATA, its address held
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
dma_list_n: !word 0
        !word PAIRBUF
        !byte 0
        !word MCP & $ffff
        !byte (MCP >> 16) & 15
        !byte $08
        !word 0

; a chained job: .n bytes from .src (a 28-bit address) to .dst
!macro job .n, .src, .sstep, .dst, .hold, .cmd {
        !byte $0b, $80, .src >> 20, $81, .dst >> 20, $82, $00, $83, .sstep, $84, $00, $85, $01, $00
        !byte .cmd
        !word .n
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word .dst & $ffff
        !byte (.dst >> 16) & 15
        !byte .hold
        !word 0
}
!macro vbank .b, .cmd {             ; which 2 KB of the state memory the window shows
        +job 1, banks + .b, 1, MCP + $0e, 0, .cmd
}

dma_init:
        +job PROGLEN, program, 1, MCP + $128, 8, $04                ; MPLOAD, its address held
!for .b, 0, 3 {
        +vbank .b, $04
        +job 2048, DAT + DAT_STATE + .b * 2048, 1, MCP + $800, 0, $04
}
        +vbank TAIL_ENTRY / 64, $04
        +job TAIL_LEN, DAT + DAT_TAIL, 1, MCP + $800 + (TAIL_ENTRY & 63) * 32, 0, $04
        +vbank STRETCH_BANK, $04
        +job 2048, 0, 1, MCP + $800, 0, $07                         ; (a fill with 0)
        +vbank KEYS_BANK, $04                                       ; the key records too: the step program
        +job 2048, 0, 1, MCP + $800, 0, $07                         ;   writes 12 of a record's 16 bytes, and
        +vbank KEYS_BANK + 1, $04                                   ;   nothing clears the state memory (what
        +job 2048, 0, 1, MCP + $800, 0, $07                         ;   ran before is still in it)
        +job 2, zero, 1, MCP + 4, 0, $04                            ; VINPTR = 0
        +job LINKS_LEN + 16, DAT + DAT_LINKS, 1, MCP, 8, $00        ; VINDATA, its address held

dma_drop:                           ; the balls' entries as they started; the links' records
        +vbank 0, $04
        +job 2048, DAT + DAT_STATE, 1, MCP + $800, 0, $04
        +vbank 1, $04
        +job NBALLS * 32 - 2048, DAT + DAT_STATE + 2048, 1, MCP + $800, 0, $04
        +job 2, zero, 1, MCP + 4, 0, $04
        +job LINKS_LEN, DAT + DAT_LINKS, 1, MCP, 8, $00

dma_stretch:                        ; the links' stretch: a byte of each word
        +vbank STRETCH_BANK, $04
        +job NLINKS, MCP + $800, 4, STR, 0, $00

; a field of the key records, 16 bytes each: 128 records in a bank of the window
!macro field .f, .to, .first, .n, .cmd {
        +job .n, MCP + $800 + .f, 16, .to + .first, 0, .cmd
}
dma_keys:
        +vbank KEYS_BANK, $04
        +field K_XQ, KXQ, 0, 128, $04
        +field K_YQ, KYQ, 0, 128, $04
        +field K_CX, KCX, 0, 128, $04
        +field K_CY, KCY, 0, 128, $04
        +field K_PX, KPXL, 0, 128, $04
        +field K_PX + 1, KPXH, 0, 128, $04
        +field K_PY, KPY, 0, 128, $04
        +vbank KEYS_BANK + 1, $04
        +field K_XQ, KXQ, 128, NPART - 128, $04
        +field K_YQ, KYQ, 128, NPART - 128, $04
        +field K_CX, KCX, 128, NPART - 128, $04
        +field K_CY, KCY, 128, NPART - 128, $04
        +field K_PX, KPXL, 128, NPART - 128, $04
        +field K_PX + 1, KPXH, 128, NPART - 128, $04
        +field K_PY, KPY, 128, NPART - 128, $00

dma_dump:                           ; the particles, the keys and the links' stretch out, for a look
!for .b, 0, 5 {
        +vbank .b, $04
        +job 2048, MCP + $800, 1, DUMP + .b * 2048, 0, $04
}
        +vbank 6, $04
        +job 2048, MCP + $800, 1, DUMP + 6 * 2048, 0, $00

        +show_data
XOL:    !for .x, 0, 255 { !byte <((.x >> 3) * 1600 + (.x & 7)) }    ; a pixel column's offset in the
XOH:    !for .x, 0, 255 { !byte >((.x >> 3) * 1600 + (.x & 7)) }    ;   frame buffer,
XOL2:   !for .x, 256, 319 { !byte <((.x >> 3) * 1600 + (.x & 7)) }  ;   and from column 256 on
XOH2:   !for .x, 256, 319 { !byte >((.x >> 3) * 1600 + (.x & 7)) }
Y8L:    !for .y, 0, 255 { !byte <(.y * 8) }                         ; a row's offset in its column
Y8H:    !for .y, 0, 255 { !byte >(.y * 8) }
P8L:    !for .i, 0, NPART - 1 { !byte <(.i * 8) }                   ; a particle's pointer: its word
P8H:    !for .i, 0, NPART - 1 { !byte >(.i * 8) }
ROWL:   !for .r, 0, GRID_H - 2 { !byte <(HEAD + .r * GRID_W + 1) }  ; a row of cells: its column 0,
ROWH:   !for .r, 0, GRID_H - 2 { !byte >(HEAD + .r * GRID_W + 1) }
ROW2L:  !for .r, 0, GRID_H - 2 { !byte <(HEAD + (.r + 1) * GRID_W) }    ; and the row below's column -1
ROW2H:  !for .r, 0, GRID_H - 2 { !byte >(HEAD + (.r + 1) * GRID_W) }
THRA:   !byte THR00, THR10          ; the bound by the two radius classes: a partner of class 0,
THRB:   !byte THR01, THR11          ;   of class 1
SCRIPT:   !binary "part_script.bin"
palette:  !binary "part_pal.bin"
program:  !binary "part_prog.bin"
        !align 255, 0
TABLES:   !binary "part_tab.bin"
data_end:
!if data_end > KEYS {
        !error "the program runs into the keys"
}

; snowflake - an ice crystal grown by the M65-MCP: Reiter's model on a
; hexagonal grid of 128 x 128 cells of FP32, the two grids of it filling
; the 512 KB core's extended memory (snowflake.py has the model, the MCP's
; three programs and every DMA list; run.py builds and runs it).
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/snowflake.prg snowflake.asm
;
; A step of the growth:
;   P1 over the grid, 16 batches of 8 rows: a DMA list gathers the batch's
;     records from S ($60000), another fills the vertex array; PRUN, and
;     while the MCP works the next batch is gathered; a list takes the
;     results into E ($70000)
;   P3 likewise, from E into S
;   P4 over S in 4 batches: a byte a cell, its colour, to $10000
;   one list (in bank 5, loaded from the disk) draws the cells: two pixels
;     each, a row shifted a pixel against the one above
; The CPU only starts lists and programs and counts the steps.
; A crystal has its own beta (the vapour around it) and gamma (what ice
; gains a step), picked at random: 36 x 8 of them. It is done when an arm
; reaches the edge of the picture; a few seconds later the next one starts.
; A key starts the next one at once; ESC or RUN/STOP leaves, for BASIC 65.
;   $0341-$0344  CIA 2 timer A, timer B at the last step's end (counting
;                down from $FFFF each since the start)
;   $0345-$0346  this crystal's steps
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $0348-$034B  the last step's time, in ticks of the CIA's clock
;   $034C, $034D this crystal's beta (0-35: 0.35 on) and gamma (0-7)
;   $034E        0 growing, 1 done
;   $034F        crystals done
;   $0370        written nonzero before a crystal starts: its beta + 1,
;                and $0371 its gamma + 1 (not picked at random)

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "snowflake.inc"

S_GRID  = $60000            ; the water: 128 x 128 FP32
E_GRID  = $70000            ; a step's first half
FB      = $40000            ; the frame buffer: 1,000 characters, by rows
DRAW    = $50000            ; the lists that draw (PAL's, NTSC's)
COLRAM  = $ff80000
SCR     = $c000
STATS   = $0340
LAST    = $0348
WANT    = $0370
CHROUT  = $ffd2
MAXSTEPS = 4000

ctrl    = $02               ; (4) the MCP's control page
prun    = $06               ; (4) PRUN
mptr    = $0a               ; (4) a memory form (its low two bytes set for each)
lp      = $0e               ; (4) a 32-bit pointer
tip     = $12               ; (4) the cell that ends a crystal: its colour
t0      = $16               ; (2) scratch
steps   = $18               ; (2)
ibeta   = $1a
igamma  = $1b
rnd     = $1c               ; (2)
fs      = $1e               ; (4) the clock at the step's start
batch   = $22

!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the FP32 at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro sweep .gather, .result, .run, .n {   ; a program over the grid: .n batches, their lists from
        lda #.gather                        ;   .gather and .result on. A batch's records are
        jsr list                            ;   gathered while the MCP works on the one before
        lda #0
        sta batch
-       lda #72                             ; the records into the vertex array
        jsr list
        ldq .run
        stq [prun]
        lda batch
        cmp #.n - 1
        beq +
        clc
        adc #.gather + 1
        jsr list
+       +mcp_wait ctrl
        lda batch
        clc
        adc #.result
        jsr list
        inc batch
        lda batch
        cmp #.n
        bne -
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
        bne no_mcp
        +mcp_ptr $fb, DRAW          ; the lists that draw: loaded?
        ldz #0
        lda [$fb],z
        cmp #$0b
        beq go
        ldx #<t_nodata
        ldy #>t_nodata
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
        lda $d012                   ; (something of a seed, before the machine is ours)
        eor $dc04
        sta rnd_seed
        lda $dc05
        eor $dc08
        ora #1
        sta rnd_seed+1
        +show_remember
        +show_machine
        lda rnd_seed
        sta rnd
        lda rnd_seed+1
        sta rnd+1
        lda #0
        sta STATS
        sta STATS+7
        sta STATS+15
        sta WANT
        sta WANT+1
        +show_screen SCR, FB
        lda $d054
        and #$fd
        sta $d054                   ; characters below 256 are text: the line at the top
        ; the screen RAM: the frame buffer's characters by rows, FB / 64 on
        lda #<SCR
        sta t0
        lda #>SCR
        sta t0+1
        ldx #<(FB / 64)
        ldz #>(FB / 64)
-       ldy #0
        txa
        sta (t0),y
        iny
        tza
        sta (t0),y
        inw t0
        inw t0
        inx
        bne +
        inz
+       cpx #<(FB / 64 + 1000)
        bne -
        cpz #>(FB / 64 + 1000)
        bne -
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
        sta $d610                   ; (a key waiting: dropped)

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr prun, MCP + $400 + MCPM_PRUN * 64
        +mcp_ptr mptr, MCP_MEMFORM
        +mcp_ptr tip, TIP_PAL
        bit $d06f                   ; PAL or NTSC: which list draws, which cell ends a crystal
        bpl +
        +mcp_ptr tip, TIP_NTSC
        lda #<DRAW_NTSC
        sta draw_at
        lda #>DRAW_NTSC
        sta draw_at+1
+       ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda #0
        ldz #MCP_MPPTR
        sta [ctrl],z
        inz
        sta [ctrl],z
        +dma dma_prog               ; the programs into MPLOAD, from entry 0
        +mcp_ptr lp, MCP_VFMT       ; a record: three FP32
        ldz #0
        lda #1
        sta [lp],z
        +mcp_wait ctrl

; ---------------------------------------------------------------- a crystal
crystal:
        lda WANT                    ; its beta and gamma: asked for, or at random
        beq +
        dec
        sta ibeta
        lda WANT+1
        dec
        and #7
        sta igamma
        lda #0
        sta WANT
        beq ++
+
-       jsr random
        and #63
        cmp #NBETA
        bcs -
        sta ibeta
        jsr random
        lda rnd+1
        and #7
        sta igamma
++      lda ibeta
        sta STATS+12
        lda igamma
        sta STATS+13
        lda #0
        sta STATS+14
        sta steps
        sta steps+1
        jsr line
        ; gamma into P1: eight entries, FADD F9, #gamma
        lda igamma
        asl
        asl
        tax
        ldy #0
-       lda gammas,x
        sta t_gamma,y
        inx
        iny
        cpy #4
        bne -
        ldx #0
-       ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda gamma_at,x
        ldz #MCP_MPPTR
        sta [ctrl],z
        lda gamma_at+1,x
        inz
        sta [ctrl],z
        ldz #MCP_MPLOAD
        lda #$80 + MCPM_FADD
        sta [ctrl],z
        lda #$90
        sta [ctrl],z
        ldy #0
--      lda t_gamma,y
        sta [ctrl],z
        iny
        cpy #4
        bne --
        inx
        inx
        cpx #16
        bne -
        ; both grids = beta, a byte lane at a time; one cell of ice in the middle
        lda ibeta
        asl
        asl
        tax
        lda betas,x
        sta fill0
        sta fill4
        lda betas+1,x
        sta fill1
        sta fill5
        lda betas+2,x
        sta fill2
        sta fill6
        lda betas+3,x
        sta fill3
        sta fill7
        +dma dma_fill
        +mcp_ptr lp, MIDDLE
        ldq c_one
        stq [lp]
        +dma dma_clear              ; the picture: black

; ---------------------------------------------------------------- a step
step:
        jsr clock
        ldx #3
-       lda t32,x
        sta fs,x
        dex
        bpl -
        +sweep 0, 16, c_prun1, 16   ; P1: S to E
        +sweep 32, 48, c_prun3, 16  ; P3: E to S
        lda #0                      ; P4: S to colours
        sta batch
-       lda batch
        clc
        adc #64
        jsr list
        +mem MCPM_FMOVE, 4, c_col0
        +mem MCPM_FMOVE, 5, c_col0
        +mem MCPM_FMOVE, 6, c_col0
        +mem MCPM_FMOVE, 15, c_colk
        ldq c_prun4
        stq [prun]
        +mcp_wait ctrl
        lda batch
        clc
        adc #68
        jsr list
        inc batch
        lda batch
        cmp #4
        bne -
        lda #^DRAW                  ; the picture: the list in bank 5
        sta $d702
        lda #0
        sta $d704
        lda draw_at+1
        sta $d701
        lda draw_at
        sta $d705

        inw steps
        jsr line_steps
        jsr clock                   ; the step's time: the clock counts down
        sec
        ldx #0
        ldy #4
-       lda fs,x
        sbc t32,x
        sta LAST,x
        inx
        dey
        bne -
        ldx #3
-       lda t32,x
        sta STATS+1,x
        dex
        bpl -
        lda steps
        sta STATS+5
        lda steps+1
        sta STATS+6
        ldz #MCP_STATUS             ; did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        lda $d610                   ; a key: the next crystal; ESC: leave
        beq +
        sta $d610
        +show_is_quit
        bne next
        jmp leave
next:   jmp crystal
+       ldz #0                      ; an arm at the picture's edge: done
        lda [tip],z
        bmi done
        lda steps+1
        cmp #>MAXSTEPS
        bcc +
        bne done
        lda steps
        cmp #<MAXSTEPS
        bcs done
+       jmp step

done:   lda #1
        sta STATS+14
        inc STATS+15
        ldx #0                      ; to be looked at: eight seconds or so, or until a key
        ldy #2
-       lda $d610
        bne +
        lda $d012
        cmp #251
        bne -
--      lda $d012
        cmp #251
        beq --
        dex
        bne -
        dey
        bne -
        jmp crystal
+       sta $d610
        +show_is_quit
        bne next
leave:  +show_leave

; ------------------------------------------------------------ subroutines

; the DMA list number A of a step (snowflake.py's table at LISTS_AT + 6)
list:
        asl
        tay
        lda #0
        sta $d702
        sta $d704
        lda LISTS_AT + 7,y
        sta $d701
        lda LISTS_AT + 6,y
        sta $d705
        rts

; the CIA's clock into t32: timer A (low, high), timer B (low, high), both
; counting down
clock:
-       ldx $dd06
        lda $dd07
        sta t32+3
        lda $dd05
        sta t32+1
        lda $dd04
        sta t32
        cpx $dd06                   ; (timer B moved meanwhile: again)
        bne -
        stx t32+2
        rts

; a random number: 16 bits, A its low byte
random:
        ldy #8
-       lsr rnd+1
        ror rnd
        bcc +
        lda rnd+1
        eor #$b4
        sta rnd+1
+       dey
        bne -
        lda rnd
        rts

; the line at the top: the crystal's beta and gamma, its steps
line:
        +mcp_ptr lp, COLRAM
        ldx #0
        ldy #0
-       lda t_line,x
        sta SCR,y
        iny
        tya
        taz
        lda #1
        sta [lp],z                  ; white
        lda #0
        sta SCR,y
        iny
        inx
        cpx #40
        bne -
        lda ibeta                   ; beta: 0.35 on, in hundredths
        clc
        adc #BETA0
        ldx #$30
-       cmp #10
        bcc +
        sbc #10
        inx
        bne -
+       ora #$30
        stx SCR + 2 * 13
        sta SCR + 2 * 14
        lda igamma                  ; gamma: six characters of its own
        asl
        sta t0
        asl
        clc
        adc t0
        tax
        ldy #0
-       lda gamma_text,x
        sta SCR + 2 * 23,y
        inx
        iny
        iny
        cpy #12
        bne -
        rts

; the steps in it: four digits
line_steps:
        ldx #2 * 39
-       lda SCR,x
        inc
        cmp #$3a
        bne +
        lda #$30
        sta SCR,x
        dex
        dex
        cpx #2 * 35
        bne -
        rts
+       sta SCR,x
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t32:    !32 0
rnd_seed: !word 0
t_gamma: !32 0
t_noram:  !text "SNOWFLAKE NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "SNOWFLAKE NEEDS THE M65-MCP.", 13, 0
t_nodata: !text "SNOWFLAKE.LST IS NOT LOADED: BOOT THE DISK.", 13, 0
t_line: !scr "snow  beta 0.00  gamma 0.0000  step 0000"
gamma_at: +gamma_sites              ; P1's entries that hold gamma
c_prun1: !32 (128 << 16) | P1       ; a pass is eight cells: a batch is 128
c_prun3: !32 (128 << 16) | P3
c_prun4: !32 (170 << 16) | P4       ; a pass is eight records of three cells
c_col0:  !32 C_COL_0
c_colk:  !32 C_COL_K
c_one:   !32 C_ONE
draw_at: !word DRAW_PAL

dma_prog:                           ; the programs into MPLOAD, its address held
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
        !word PROGLEN
        !word program
        !byte 0
        !word $f128
        !byte $0d
        !byte $08
        !word 0

dma_clear:                          ; the frame buffer: 0
        !byte $0b, $80, $00, $81, $00, $00
        !byte $03
        !word 64000
        !word 0
        !byte 0
        !word FB & $ffff
        !byte ^FB
        !byte 0
        !word 0

; both grids = an FP32: its four bytes, each into every fourth byte
!macro lane_head .cmd {
        !byte $0b, $80, $00, $81, $00, $82, $00, $83, $01, $84, $00, $85, $04, $00
        !byte .cmd
        !word 16384
}
!macro lane_tail .to {
        !byte 0
        !byte 0
        !word .to & $ffff
        !byte ^.to
        !byte 0
        !word 0
}
dma_fill:
        +lane_head $07
fill0:  !byte 0
        +lane_tail S_GRID
        +lane_head $07
fill1:  !byte 0
        +lane_tail S_GRID + 1
        +lane_head $07
fill2:  !byte 0
        +lane_tail S_GRID + 2
        +lane_head $07
fill3:  !byte 0
        +lane_tail S_GRID + 3
        +lane_head $07
fill4:  !byte 0
        +lane_tail E_GRID
        +lane_head $07
fill5:  !byte 0
        +lane_tail E_GRID + 1
        +lane_head $07
fill6:  !byte 0
        +lane_tail E_GRID + 2
        +lane_head $03
fill7:  !byte 0
        +lane_tail E_GRID + 3

        +show_data
code_end:
!if code_end > LISTS_AT {
        !error "the code runs into the lists at LISTS_AT"
}

* = LISTS_AT
        !binary "snowflake_dma.bin" ; two zero bytes, VBANK's values, the lists' addresses, the lists
program:  !binary "snowflake_prog.bin"
betas = tables                      ; NBETA FP32,
gammas = tables + NBETA * 4         ;   NGAMMA FP32,
gamma_text = gammas + NGAMMA * 4    ;   and as six characters each
palette = gamma_text + NGAMMA * 6
tables:   !binary "snowflake_tab.bin"
data_end:
!if data_end > SCR {
        !error "the program runs into the screen RAM"
}

; xmas - a Christmas demo for the M65-MCP on the 512 KB core: a fir tree
; with baubles and gifts turns in front of a winter night, a star spins on
; its top, and snow falls around it, behind it and in front of it.
; (xmas.py has the design, the models, the MCP's six programs and the
; picture; run.py builds and runs it.)
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/xmas.prg xmas.asm
;
; The MCP does all of the arithmetic, the angles' sines and cosines too
; (there is no sine table here). The extended memory holds both frame
; buffers, $60000 and $70000: every pixel on the screen is shown from it.
; The picture behind is at $40000 and the palette's animation at $50000;
; the disk's AUTOBOOT.C65 loads both before it runs this.
;
; Per frame (T: the time, 4 ms a unit, from the CIA's clock):
;   the camera: M = PV x Rx (its tilt sways), kept; Rx kept
;   a snow layer: M = PV x Rx x Ry (it turns slowly about the tree), how
;     far it has fallen into F12, then the snow program over its 512 flakes
;   meanwhile the DMA copies half the picture into the frame buffer not
;     shown; then the flakes' results are scattered into tables (DMA), and
;     the second layer runs while the other half is copied
;   the tree: the light and the eye into its own space (MTXV) and into the
;     face program's constants; M = PV x Rx x Ry; the vertex program over
;     its vertices, the face program over its triangles and baubles;
;     meanwhile the CPU draws the flakes behind the tree; then the star
;     likewise, turning faster
;   the results scattered; the visible faces linked into buckets by their
;     place in the order (their distance, and the tree's tiers one after
;     the other: xmas.py) and drawn far to near, a column at a time, every
;     column one DMA fill
;   the flakes in front of the tree
;   at the bottom border the screen RAM is swapped and the DMA writes the
;     next step of the palette
; And every 26 s Santa comes by, where the MCP says he is: a sleigh and two
; galloping reindeer, pictures copied into the frame before the tree is
; drawn, so he passes behind it.
; And a tune: "Jingle Bells" on three voices of the SIDs (both sides the
; same), a step of it whenever the time has come, looked at once a frame.
; ESC or RUN/STOP leaves it, for BASIC 65.
;   $0340        $A5 while it holds a frame (stepping: below); write 0 to go on
;   $0341-$0344  CIA 2 timer A, timer B at the last frame's end (counting
;                down from $FFFF each since the start)
;   $0345-$0346  frames drawn
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $0348-$036B  frame 64's timestamps (9 of 4 bytes, as $0341): the start,
;                the camera and layer 0 issued, half the picture copied,
;                the other half, the far flakes, the meshes' results
;                scattered, the faces linked, the triangles and baubles
;                drawn, the near flakes
;   $036C-$036D  the longest frame's work so far, in ticks of the CIA's
;                clock (write 0 to start again); $036E-$036F the last one's
;   $0370        written nonzero: stepping. The time is $0371-$0372, not
;                the clock's, and every frame is held ($0340)
;   $0373        the frame buffer on the screen: its bank (6 or 7)
;   $0374        the tune's step (0-255), $0375 the melody's note, $0376
;                the bass's (numbers into the table of notes)

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "xmas.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
BG      = $40000            ; the picture, 64,000 bytes in a frame buffer's order
ANIM    = $50000            ; "XMASPAL1", then from +16 the palette's animation
SCR0    = $c000
SCR1    = $c800
STATS   = $0340
STAMPS  = $0348
WORST   = $036c
LAST    = $036e
STEP    = $0370
STEPN   = $0371
SHOWN   = $0373
TUNEPOS = $0374
SID_R   = $d400             ; a SID on the right, one on the left
SID_L   = $d440
CHROUT  = $ffd2

ctrl    = $02               ; (4) the MCP's control page
fp      = $06               ; (4) F0-F15
wide    = $0a               ; (4) the wide forms
vpage   = $0e               ; (4) the vertex page
prun    = $12               ; (4) PRUN
mptr    = $16               ; (4) a memory form (its low two bytes set for each)
ptr     = $1a               ; (4) a pixel in the frame buffer drawn into
yl      = $20               ; (4) 16.16: the long edge's y
ys      = $24               ; (4)   the short edge's
sl      = $28               ; (4)   their slopes
ss      = $2c               ; (4)
va      = $30               ; the triangle's vertices
vb      = $31
vc      = $32
key     = $33
colptr  = $34               ; (2) the column's pixel at row 0
sub     = $36               ; columns left in this character
n       = $37               ; (2) columns to go
t0      = $39               ; (2) scratch
t1      = $3b
flo     = $3c               ; the face
fhi     = $3d
nlo     = $3e               ; the next one
nhi     = $3f
frame   = $40               ; (2)
back    = $44               ; the frame buffer not shown: 0 FB0, 1 FB1
stamp   = $45               ; frame 64: timestamps wanted
cp      = $46               ; (2) a bauble's picture: its columns' table,
cidx    = $48               ;   where in it,
sy0     = $49               ;   the picture's top row,
size    = $4a               ;   which size
fs      = $4b               ; (2) the clock at the frame's start
fdep    = $51               ; the face's distance
px      = $52               ; (2) a picture's column on the screen (signed),
py      = $54               ;   its top row,
pw      = $55               ;   its columns to go
step    = $56               ; the reindeer's frame (0-3)
mus_t   = $57               ; (2) the tune: the time it was last looked at,
mus_acc = $59               ;   the time into its step,
mus_pos = $5a               ;   the step to come,
mus_on  = $5b               ;   the melody's note held
santa_x = $4d               ; (2) the sleigh on the screen: its x (signed),
santa_y = $4f               ;   its y

!macro wide .op, .ds, .t {          ; a wide form: .op d, s, t
        ldz #.op * 2
        lda #.ds
        sta [wide],z
        inz
        lda #.t << 4
        sta [wide],z
}
!macro reg .op, .d, .s {            ; a register form
        +mcp_op ctrl, .op, .d, .s
}
!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the FP32 (or int32) at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro run .c {                     ; PRUN
        ldq .c
        stq [prun]
}
!macro wait {
        +mcp_wait ctrl
}
!macro vidx .rec, .ent {            ; the record VIN reads next, the entry the stores go to
        lda #<(.rec)
        ldz #6
        sta [vpage],z
        lda #>(.rec)
        inz
        sta [vpage],z
        lda #<(.ent)
        ldz #$0c
        sta [vpage],z
        lda #>(.ent)
        inz
        sta [vpage],z
}
!macro angle .rate {                ; F12, F13 = the cosine and sine of T x .rate turns
        +mem MCPM_FILD, 15, t32
        +mem MCPM_FMUL, 15, .rate
        +run c_prun_sincos
}

; a snow layer: M = PV x Rx x Ry(T x .swirl); F12 = how far it has fallen,
; SNOW_H x (1/2 - T x .fall's fraction); the snow program over the flakes
!macro snow .swirl, .fall {
        +dma dma_put_pvr
        +wide MCPW_MLOAD, 0, 0
        +angle .swirl
        +run c_prun_mkry
        +wide MCPW_MMUL, 0, 0
        +mem MCPM_FILD, 12, t32
        +mem MCPM_FMUL, 12, .fall
        +reg MCP_FRINT, 11, 12
        +reg MCP_FSUB, 12, 11
        +mem MCPM_FSUBR, 12, c_half
        +mem MCPM_FMUL, 12, c_snow_h
        +wait
        +vidx SNOWREC, 0
        +run c_prun_snow
}

; a mesh turned by T x .rate about y: its records from byte .rec of the
; vertex array, its results from entry .ent; .pv, .pf: its two PRUNs
!macro mesh .rate, .rec, .ent, .pv, .pf {
        +dma dma_put_rx                 ; M = Rx x Ry
        +wide MCPW_MLOAD, 0, 0
        +angle .rate
        +run c_prun_mkry
        +wide MCPW_MMUL, 0, 0
        +wait
        +dma dma_le                     ; V0 the light, V1 the eye, both into the mesh's space
        +wide MCPW_MTXV, $00, 0
        +wide MCPW_MTXV, $11, 0
        +wait
        jsr patch_light                 ;   and into the face program
        +dma dma_put_pvr                ; M = PV x Rx x Ry
        +wide MCPW_MLOAD, 0, 0
        +angle .rate
        +run c_prun_mkry
        +wide MCPW_MMUL, 0, 0
        +wait
        +vidx .rec, .ent
        +wide MCPW_MSTORE, 0, 0         ; F12-F15 = the matrix's row 3
        +run .pv
        +run .pf
}

; a layer's flakes on one side of the tree (.far: behind it), drawn into
; the frame buffer: .s its tables, .p the page of them, .n the flakes there
!macro flakes .s, .p, .n, .far {
        ldx #0
.loop   lda .s + $800 + .p * 256,x      ; clip codes: not on the screen
        bne .next
        lda .s + $600 + .p * 256,x      ; the depth
        cmp #SNOW_SPLIT
!if .far {
        bcc .next
} else {
        bcs .next
}
        lda .s + $400 + .p * 256,x      ; y, times 8
        cmp #199
        bcs .next
        asl
        asl
        asl
        sta t0
        lda .s + $400 + .p * 256,x
        lsr
        lsr
        lsr
        lsr
        lsr
        sta t0+1
        ldy .s + .p * 256,x             ; x
        lda .s + $200 + .p * 256,x
        bne .high
        clc
        lda XO0L,y
        adc t0
        sta ptr
        lda XO0H,y
        adc t0+1
        sta ptr+1
        bra .put
.next   inx
!if .n != 256 {
        cpx #.n
}
        bne .loop
        beq .done
.high   cpy #63
        bcs .next
        clc
        lda XO1L,y
        adc t0
        sta ptr
        lda XO1H,y
        adc t0+1
        sta ptr+1
.put    ldy .s + $600 + .p * 256,x
        lda SNOWCOL,y
        ldz #0
        sta [ptr],z
        cpy #SNOW_BIG
        bcs .next
        ldz #8                          ; a near one: two rows,
        sta [ptr],z
        tay
        lda ptr
        and #7
        cmp #7
        beq .next
        tya
        ldz #1                          ;   and two columns, inside a character
        sta [ptr],z
        ldz #9
        sta [ptr],z
        bra .next
.done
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
        +mcp_ptr $fb, ANIM          ; the picture and the palette loaded?
        ldz #0
        ldx #0
-       lda [$fb],z
        cmp signature,x
        bne no_data
        inz
        inx
        cpx #8
        bne -
        jmp go
no_ram: ldx #<t_noram
        ldy #>t_noram
        bra fail
no_mcp: ldx #<t_nomcp
        ldy #>t_nomcp
        bra fail
no_data:
        ldx #<t_nodata
        ldy #>t_nodata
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
        sta STEP
        sta STEPN
        sta STEPN+1
        sta stamp
        sta frame
        sta frame+1
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette palette
        lda #0                      ; the divider: MULTINA = |dy| << 16, MULTINB = dx (16 bits)
        sta $d770
        sta $d771
        sta $d773
        sta $d776
        sta $d777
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
        lda #1
        sta back                    ; the first frame into FB1

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr fp, MCP_FREGS
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr vpage, MCP_VINDATA
        +mcp_ptr prun, MCP + $400 + MCPM_PRUN * 64
        +mcp_ptr mptr, MCP_MEMFORM
        +mcp_ptr ptr, FB0
        bit $d06f                   ; the projection: PAL's pixels or NTSC's
        bpl +
        ldx #2 * TUNE_NOTES - 1     ;   (and the notes for NTSC's clock)
-       lda note_lo + 2 * TUNE_NOTES,x
        sta note_lo,x
        dex
        bpl -
        lda #<(pv + 64)
        sta dma_pv_src
        lda #>(pv + 64)
        sta dma_pv_src+1
        +dma dma_ntsc               ;   and the baubles' pictures for them
+       ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET
        ldz #4
        sta [vpage],z               ; VINPTR = 0
        inz
        sta [vpage],z
        +dma dma_rec                ; the records into VINDATA (one port: the address held)
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda #0
        ldz #MCP_MPPTR
        sta [ctrl],z
        inz
        sta [ctrl],z
        +dma dma_prog               ; the programs into MPLOAD, from entry 0
        lda #VFMT
        ldz #8
        sta [vpage],z
        lda #VPOSEXP
        inz
        sta [vpage],z
        +wait

        jsr get_time
        jsr tune_start

; ---------------------------------------------------------------- a frame
frame_loop:
        jsr get_time
        jsr tune
        jsr read_clock
        stx fs
        sty fs+1
        ldx #0
        jsr timestamp
        ; the camera: M = PV x Rx, its tilt TILT0 + SWAY sin(T x the sway's rate)
        +dma dma_pv
        +wide MCPW_MLOAD, 0, 0
        +angle c_rate_sway
        +reg MCP_FMOVE, 15, 13
        +mem MCPM_FMUL, 15, c_sway
        +mem MCPM_FADD, 15, c_tilt0
        +run c_prun_sincos
        +run c_prun_mkrx
        +wait
        jsr get_f                   ; Rx kept
        ldx #63
-       lda fbuf,x
        sta rxbuf,x
        dex
        bpl -
        +wide MCPW_MMUL, 0, 0
        +wide MCPW_MSTORE, 0, 0
        +wait
        jsr get_f                   ; PV x Rx kept
        ldx #63
-       lda fbuf,x
        sta pvrbuf,x
        dex
        bpl -
        ; Santa: a pass is a turn of T x his rate, f from -1/2 to 1/2: x = x0
        ; + span (f + 1/2), y = y0 + bob sin(3 turns of f)
        +mem MCPM_FILD, 15, t32
        +mem MCPM_FMUL, 15, c_rate_santa
        +reg MCP_FRINT, 14, 15
        +reg MCP_FSUB, 15, 14
        +reg MCP_FMOVE, 11, 15
        +mem MCPM_FMUL, 11, c_santa_span
        +mem MCPM_FADD, 11, c_santa_x0
        +reg MCP_FTOI, 0, 11
        +wait
        ldz #MCP_INT
        ldq [ctrl]
        sta santa_x
        stx santa_x+1
        +mem MCPM_FMUL, 15, c_three
        +run c_prun_sincos
        +mem MCPM_FMUL, 13, c_santa_bob
        +mem MCPM_FADD, 13, c_santa_y
        +reg MCP_FTOI, 0, 13
        +wait
        ldz #MCP_INT
        ldq [ctrl]
        sta santa_y
        +snow c_swirl0, c_fall0
        ldx #4
        jsr timestamp
        ; the picture into the frame buffer not shown, in two halves, each
        ; while the MCP works on a snow layer
        lda back
        clc
        adc #^FB0
        sta dma_bg_bank
        sta dma_bg2_bank
        sta span_bank
        sta ptr+2
        +dma dma_bg
        +wait
        +dma DMA_SNOW0              ; layer 0's results into its tables
        +snow c_swirl1, c_fall1
        ldx #8
        jsr timestamp
        +dma dma_bg2
        +dma dma_heads              ; every bucket empty
        +wait
        +dma DMA_SNOW1
        ldx #12
        jsr timestamp
        ; the tree, and meanwhile Santa (behind everything else) and the
        ; flakes behind the tree
        +mesh c_rate_tree, 0, 0, c_prun_v0, c_prun_f0
        jsr draw_santa
        +flakes SNOWTAB0, 0, 256, 1
        +flakes SNOWTAB0, 1, NS - 256, 1
        +flakes SNOWTAB1, 0, 256, 1
        +flakes SNOWTAB1, 1, NS - 256, 1
        ldx #16
        jsr timestamp
        +wait
        +mesh c_rate_star, (NV0 + NF0) * RSIZE, NV0 + NF0, c_prun_v1, c_prun_f1
        +wait
        +dma DMA_MESH               ; the meshes' results into the tables
        ldx #20
        jsr timestamp

; ------------------------------- the visible faces into their buckets
!macro link .p, .n {                 ; .n faces (1-256) of page .p
        ldx #0
-       lda FVIS + .p * 256,x
        beq +
        ldy FKEY + .p * 256,x
        lda HEADL,y                 ; (the last in is the first out)
        sta NEXTL + .p * 256,x
        lda HEADH,y
        sta NEXTH + .p * 256,x
        txa
        sta HEADL,y
        lda #.p
        sta HEADH,y
+       inx
!if .n != 256 {
        cpx #.n
}
        bne -
}
!if NTRI > 256 {                    ; (only the faces there are: what is behind them in the
        +link 0, 256                ;   tables is whatever was in memory)
        +link 1, NTRI - 256
} else {
        +link 0, NTRI
}
        ldx #24
        jsr timestamp

; ------------------------------------------- far to near, each drawn
!macro face .p {                    ; face X of page .p: its vertices, colour and successor
        lda TA + .p * 256,x
        sta va
        lda TB + .p * 256,x
        sta vb
        lda TC + .p * 256,x
        sta vc
        lda FDEP + .p * 256,x
        sta fdep
        lda FCOL + .p * 256,x
        sta span_val
        lda NEXTL + .p * 256,x
        sta nlo
        lda NEXTH + .p * 256,x
        sta nhi
}
        lda #0                      ; the fills' list: its bank, megabyte and page once
        sta $d702
        sta $d704
        lda #>span_job
        sta $d701
        lda #255
        sta key
kloop:
        ldx key
        lda HEADH,x
        bpl +
        jmp knext                   ; ($FF: empty)
+       sta fhi
        lda HEADL,x
        sta flo
nloop:
        ldx flo
        lda fhi
        bne +
        +face 0
        jmp ++
+       +face 1
++      lda va
        cmp vb
        beq +
        jsr triangle
        bra ++
+       jsr bauble                  ; (a vertex three times: a bauble there)
++      lda nhi
        bmi knext
        sta fhi
        lda nlo
        sta flo
        jmp nloop
knext:
        dec key
        lda key
        cmp #$ff
        beq +
        jmp kloop
+       ldx #28
        jsr timestamp

; ------------------------------------------- the snow in front
        +flakes SNOWTAB0, 0, 256, 0
        +flakes SNOWTAB0, 1, NS - 256, 0
        +flakes SNOWTAB1, 0, 256, 0
        +flakes SNOWTAB1, 1, NS - 256, 0
        ldx #32
        jsr timestamp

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

; ------------------------------------------- shown at the bottom border
-       lda $d012
        cmp #251
        bne -
        lda back
        beq +
        +show_scrnptr SCR1
        lda #^FB1
        sta SHOWN
        lda #0
        sta back
        jmp ++
+       +show_scrnptr SCR0
        lda #^FB0
        sta SHOWN
        lda #1
        sta back
++
        ; the palette's step: (T >> 3) and 127, 384 bytes each from ANIM + 16
        lda t32+1
        sta t0
        lda t32
        lsr t0
        ror
        lsr t0
        ror
        lsr t0
        ror
        and #ASTEPS - 1
        tax
        lsr
        sta t0
        txa
        clc
        adc t0
        tay                         ; the address's high byte: s + s / 2
        txa
        lsr
        lda #$20
        ror                         ; its low byte: $10, or $90 for an odd step
        sta pal_r
        sty pal_r+1
        sta pal_b
        iny
        sty pal_b+1
        dey
        clc
        adc #$80
        sta pal_g
        tya
        adc #0
        sta pal_g+1
        +dma dma_pal

        lda $dd04                   ; the clock at the frame's end, the count
        sta STATS+1
        lda $dd05
        sta STATS+2
        lda $dd06
        sta STATS+3
        lda $dd07
        sta STATS+4
        lda frame
        sta STATS+5
        lda frame+1
        sta STATS+6
        lda $d610                   ; a key: ESC or RUN/STOP leaves
        beq +
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       inw frame
        lda #0
        sta stamp
        lda frame+1
        bne +
        lda frame
        cmp #64
        bne +
        inc stamp                   ; frame 64: its timestamps
+       lda STEP                    ; stepping: hold
        beq +
        lda #$a5
        sta STATS
-       lda STATS
        bne -
+       jmp frame_loop

; ------------------------------------------------------------ subroutines

leave:  lda #0                      ; (quiet first)
        sta SID_R + $18
        sta SID_L + $18
        +show_leave

; The tune. tune_start: the SIDs' voices set up (1 the melody, a pulse; 2
; the bass, a triangle; 3 noise, a tick), the tune at its first step.
tune_start:
        ldx #0
-       ldy sid_set,x
        lda sid_set+1,x
        sta SID_R,y
        sta SID_L,y
        inx
        inx
        cpx #sid_set_end - sid_set
        bne -
        lda t32
        sta mus_t
        lda t32+1
        sta mus_t+1
        lda #0
        sta mus_pos
        sta mus_on
        lda #TUNE_STEP              ; (the first step at once)
        sta mus_acc
        rts
sid_set: !byte $18, $00             ; quiet while it is set up
        !byte $02, $00, $03, $08    ; voice 1: a square wave,
        !byte $05, $09, $06, $86    ;   struck, held, let go in a fifth of a second
        !byte $0c, $07, $0d, $a7    ; voice 2: a soft start, held
        !byte $0e, $00, $0f, $e0    ; voice 3: noise, high,
        !byte $13, $01, $14, $01    ;   gone at once
        !byte $04, $00, $0b, $00, $12, $00
        !byte $17, $00, $18, $0f    ; no filter, full volume
sid_set_end:

; tune: once a frame. The time gone since the last look goes onto the time
; into the step; a step's length of it, and the next step is played. (A
; note is begun by its gate going from 0 to 1, and the SID looks a million
; times a second: off and on in one go it would not see. So the melody's
; note is let go late in its step if another follows, and the bass and the
; tick, which begin on the beat, are let go on the step between.)
tune:
        sec
        lda t32
        sbc mus_t
        tax
        lda t32+1
        sbc mus_t+1
        beq +
-       ldx #0                      ; (the time jumped: stepping, or a long stop)
+       cpx #64
        bcs -
        lda t32
        sta mus_t
        lda t32+1
        sta mus_t+1
        txa
        clc
        adc mus_acc
        sta mus_acc
        cmp #TUNE_GATE
        bcc ++
        lda mus_on
        beq +
        ldx mus_pos
        lda tune_lead,x
        beq +
        lda #$40
        sta SID_R + $04
        sta SID_L + $04
        lda #0
        sta mus_on
+       lda mus_acc
        cmp #TUNE_STEP
        bcs +
++      rts
+       sbc #TUNE_STEP
        sta mus_acc
        ldx mus_pos
        stx TUNEPOS
        inc mus_pos
        ldy tune_lead,x             ; the melody: a note begins here?
        beq +
        sty TUNEPOS + 1
        lda note_lo,y
        sta SID_R
        sta SID_L
        lda note_hi,y
        sta SID_R + $01
        sta SID_L + $01
        lda #$41
        sta SID_R + $04
        sta SID_L + $04
        sta mus_on
+       txa
        lsr
        bcc +
        lda #$10                    ; between the beats: the bass and the tick let go
        sta SID_R + $0b
        sta SID_L + $0b
        lda #$80
        sta SID_R + $12
        sta SID_L + $12
        rts
+       ldy tune_bass,x             ; on the beat: the bass's note, a tick
        beq +
        sty TUNEPOS + 2
        lda note_lo,y
        sta SID_R + $07
        sta SID_L + $07
        lda note_hi,y
        sta SID_R + $08
        sta SID_L + $08
        lda #$11
        sta SID_R + $0b
        sta SID_L + $0b
+       lda #$81
        sta SID_R + $12
        sta SID_L + $12
        rts

; the time into t32: 16 bits, a unit 4,096 ticks of the CIA's clock (the
; two timers count down from $FFFFFFFF: bits 12-27 of what is gone).
; Stepping: STEPN instead.
get_time:
        lda STEP
        beq +
        lda STEPN
        sta t32
        lda STEPN+1
        sta t32+1
        rts
+
-       ldy $dd06
        ldx $dd07
        lda $dd05
        cpy $dd06                   ; (timer B moved meanwhile: again)
        bne -
        eor #$ff
        lsr
        lsr
        lsr
        lsr
        sta t32
        tya
        eor #$ff
        tay
        asl
        asl
        asl
        asl
        ora t32
        sta t32
        tya
        lsr
        lsr
        lsr
        lsr
        sta t32+1
        txa
        eor #$ff
        asl
        asl
        asl
        asl
        ora t32+1
        sta t32+1
        rts

; Santa into the frame: the sleigh at santa_x, santa_y, two reindeer in
; front of it (the far one with the red nose), each in the frame of its
; gallop that the time says. Nothing if he is off the screen: left of -84
; or right of 319.
draw_santa:
        lda santa_x+1
        beq ++                      ; 0-255
        cmp #1
        bne +
        lda santa_x                 ; 256-319
        cmp #64
        bcc ++
-       rts
+       cmp #$ff
        bne -
        lda santa_x                 ; -84 to -1
        cmp #$ac
        bcc -
++      lda span_bank
        sta pic_bank
        lda t32                     ; the sleigh: an arm up or down, eight times a second
        lsr
        lsr
        lsr
        lsr
        tay
        and #3
        sta step
        tya
        lsr
        and #1
        asl
        tax
        lda sleigh_at,x
        sta pic_src
        lda sleigh_at+1,x
        sta pic_src+1
        lda santa_x
        sta px
        lda santa_x+1
        sta px+1
        lda santa_y
        sta py
        lda #32
        jsr picture
        ldx step                    ; the near reindeer
        clc
        lda santa_y
        adc deer_bob,x
        sta py
        txa
        asl
        tax
        lda deer_at,x
        sta pic_src
        lda deer_at+1,x
        sta pic_src+1
        clc
        lda santa_x
        adc #31
        sta px
        lda santa_x+1
        adc #0
        sta px+1
        lda #24
        jsr picture
        lda step                    ; the far one, half a stride on
        clc
        adc #2
        and #3
        tax
        clc
        lda santa_y
        adc deer_bob,x
        sta py
        txa
        asl
        tax
        lda lead_at,x
        sta pic_src
        lda lead_at+1,x
        sta pic_src+1
        clc
        lda santa_x
        adc #52
        sta px
        lda santa_x+1
        adc #0
        sta px+1
        lda #24
        ; (fall through)

; a picture of A columns and SANTA_ROWS rows at px, py: each column on the
; screen one DMA copy with a step of 8, the bytes that are 0 left out
picture:
        sta pw
.col    lda px+1
        beq .low
        cmp #1
        bne .next                   ; left of the screen, or far right
        ldy px
        cpy #64
        bcs .next                   ; 320 and more
        lda XO1L,y
        ldx XO1H,y
        bra .have
.low    ldy px
        lda XO0L,y
        ldx XO0H,y
.have   ldy py                      ; the column's pixel at row 0, and py rows down
        clc
        adc MUL8L,y
        sta pic_dst
        txa
        adc MUL8H,y
        sta pic_dst+1
        +dma pic_job
.next   clc
        lda pic_src
        adc #SANTA_ROWS
        sta pic_src
        bcc +
        inc pic_src+1
+       inw px
        dec pw
        bne .col
        rts
sleigh_at: !word SLEIGH_AT, SLEIGH_AT + 32 * SANTA_ROWS
deer_at:   !for .f, 0, 3 { !word DEER_AT + .f * 24 * SANTA_ROWS }
lead_at:   !for .f, 0, 3 { !word LEAD_AT + .f * 24 * SANTA_ROWS }
deer_bob:  !byte 0, $ff, $fe, $ff   ; a frame's reindeer: this many rows down

; F0-F15 read into fbuf
get_f:
!for .k, 0, 15 {
        ldz #.k * 4
        ldq [fp]
        stq fbuf + .k * 4
}
        rts

; the CIA's clock (timer A, counting down) into X (low) and Y (high)
read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; the CIA's clock into STAMPS + X (frame 64 only)
timestamp:
        lda stamp
        beq +
        lda $dd04
        sta STAMPS,x
        lda $dd05
        sta STAMPS+1,x
        lda $dd06
        sta STAMPS+2,x
        lda $dd07
        sta STAMPS+3,x
+       rts

; the light (F0-F2) and the eye (F4-F6), in the mesh's space, into the face
; program: its six constants from entry FPATCH
patch_light:
        ldz #0
        ldq [fp]
        stq patch+2
        ldz #4
        ldq [fp]
        stq patch+8
        ldz #8
        ldq [fp]
        stq patch+14
        ldz #16
        ldq [fp]
        stq patch+20
        ldz #20
        ldq [fp]
        stq patch+26
        ldz #24
        ldq [fp]
        stq patch+32
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda #FPATCH
        ldz #MCP_MPPTR
        sta [ctrl],z
        lda #0
        inz
        sta [ctrl],z
        ldx #0
-       lda patch,x
        ldz #MCP_MPLOAD
        sta [ctrl],z
        inx
        cpx #36
        bne -
        rts

; a bauble at vertex va: a picture of a lit ball in the colours span_val
; (0-4), its size by its distance (fdep), copied a column at a time (the
; ball's rows there: one DMA copy with a step of 8)
bauble:
        ldy fdep
        lda SPRSIZE,y
        sta size
        asl
        tay
        lda sprcols,y               ; this size's columns: first row, rows
        sta cp
        lda sprcols+1,y
        sta cp+1
        lda span_val                ; its pixels: by colour and size
        asl
        asl
        asl
        ora size
        asl
        tax
        lda SPRDATA,x
        sta spr_src
        lda SPRDATA+1,x
        sta spr_src+1
        ldy size
        ldx va
        sec                         ; the picture's top row
        lda VY,x
        sbc SPRH2,y
        sta sy0
        sec                         ; its left column
        lda VXL,x
        sbc SPRW2,y
        sta t0
        lda VXH,x
        sbc #0
        sta t0+1
        lda SPRW,y
        sta n
        lda t0                      ; that column's pixel at row 0, as for a triangle
        and #7
        sta t1
        eor #7
        sta sub
        lda t0+1
        lsr
        lda t0
        ror
        lsr
        lsr
        tay
        clc
        lda COLL,y
        adc t1
        sta colptr
        lda COLH,y
        adc #0
        sta colptr+1
        lda span_bank
        sta spr_bank
        ldy #0
-       clc
        lda (cp),y
        adc sy0
        tax                         ; the column's first row
        iny
        lda (cp),y
        sta spr_cnt
        iny
        clc
        lda colptr
        adc MUL8L,x
        sta spr_dst
        lda colptr+1
        adc MUL8H,x
        sta spr_dst+1
        lda #<spr_job
        sta $d705                   ; the copy
        clc
        lda spr_src
        adc spr_cnt
        sta spr_src
        bcc +
        inc spr_src+1
+       inw colptr
        dec sub
        bpl +
        lda #7
        sta sub
        clc
        lda colptr
        adc #<1592
        sta colptr
        lda colptr+1
        adc #>1592
        sta colptr+1
+       dec n
        bne -
        rts

; the triangle va, vb, vc in the colour in span_val: sorted by x, then a
; column at a time from the leftmost, the long edge (a to c) against the
; short ones (a to b, then b to c). Every vertex is on the screen (xmas.py
; checks every angle), so an edge's rows are 0-199: a byte.
!macro xcmp_swap .u, .v {           ; if x[.u] > x[.v]: swap them
        ldx .u
        ldy .v
        sec
        lda VXL,y
        sbc VXL,x
        lda VXH,y
        sbc VXH,x
        bpl +                       ; x[.v] >= x[.u]: in order
        stx .v
        sty .u
+
}
!macro columns_xy {                 ; n = x[Y] - x[X]; the Z flag: none
        sec
        lda VXL,y
        sbc VXL,x
        sta n
        lda VXH,y
        sbc VXH,x
        sta n+1
        ora n
}
triangle:
        +xcmp_swap va, vb
        +xcmp_swap vb, vc
        +xcmp_swap va, vb
        ldx va
        ldy vc
        +columns_xy
        bne +
        rts                         ; no width
+       jsr slope                   ; the long edge: a to c
        stq sl
        ldx va
        lda #0
        sta yl
        sta yl+3
        lda #$80
        sta yl+1
        lda VY,x
        sta yl+2                    ; yl = ya + 1/2
        ldq yl
        stq ys
        ldx va                      ; (LDQ loads A, X, Y and Z)
        lda VXL,x                   ; the column's pixel at row 0: its character's + (xa & 7)
        and #7
        sta t1
        eor #7
        sta sub
        lda VXH,x
        lsr
        lda VXL,x
        ror
        lsr
        lsr
        tay
        clc
        lda COLL,y
        adc t1
        sta colptr
        lda COLH,y
        adc #0
        sta colptr+1
        ldy vb                      ; a to b
        +columns_xy
        beq +                       ; xb = xa: no first half
        jsr slope
        stq ss
        jsr columns
+       ldx vb                      ; b to c
        ldy vc
        +columns_xy
        bne +
        rts                         ; xc = xb: done
+       jsr slope
        stq ss
        ldx vb
        lda #0
        sta ys
        sta ys+3
        lda #$80
        sta ys+1
        lda VY,x
        sta ys+2                    ; ys = yb + 1/2
        ; (fall through)

; n columns from colptr: in each the rows between the two edges, one DMA
; fill with a step of 8; then both edges a step on, and the next column
columns:
        lda yl+2
        cmp ys+2
        beq ++                      ; no rows
        bcc +
        sbc ys+2                    ; (carry set) from ys, yl - ys rows
        sta span_cnt
        ldx ys+2
        bra cfill
+       lda ys+2                    ; from yl, ys - yl rows
        sec
        sbc yl+2
        sta span_cnt
        ldx yl+2
cfill:  clc
        lda colptr
        adc MUL8L,x
        sta span_dst
        lda colptr+1
        adc MUL8H,x
        sta span_dst+1
        lda #<span_job
        sta $d705                   ; the fill
++      clc
        ldq yl
        adcq sl
        stq yl
        clc
        ldq ys
        adcq ss
        stq ys
        inw colptr
        dec sub
        bpl +
        lda #7                      ; a new character: 1,600 bytes on from its first pixel
        sta sub
        clc
        lda colptr
        adc #<1592
        sta colptr
        lda colptr+1
        adc #>1592
        sta colptr+1
+       dew n
        bne columns
        rts

; the slope from vertex X to vertex Y (x[Y] > x[X]) into Q, 16.16:
; (|dy| << 16) / dx, negated for dy < 0. The hardware divider: MULTINA =
; |dy| << 16 (its other bytes stay 0), MULTINB = dx
slope:
        sec
        lda VXL,y
        sbc VXL,x
        sta $d774
        lda VXH,y
        sbc VXH,x
        sta $d775
        sec
        lda VY,y
        sbc VY,x
        bcc +                       ; dy < 0
        sta $d772
        lda t0                      ; (the divider's busy flag may be a cycle or two
        lda t0                      ;   behind the inputs)
-       bit $d70f
        bmi -
        ldq $d76c                   ; the whole part
        rts
+       eor #$ff
        adc #1                      ; (carry clear) |dy|
        sta $d772
        lda t0
        lda t0
-       bit $d70f
        bmi -
        lda #0
        tax
        tay
        taz
        sec
        sbcq $d76c                  ; negated
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
signature: !text "XMASPAL1"
t_noram:  !text "XMAS NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "XMAS NEEDS THE M65-MCP.", 13, 0
t_nodata: !text "XMAS.PIC AND XMAS.PAL ARE NOT LOADED: BOOT THE DISK.", 13, 0

t32:    !32 0                       ; the time (16 bits), as an int32 for FILD
c_prun_sincos: !32 (1 << 16) | P_SINCOS
c_prun_mkrx:   !32 (1 << 16) | P_MKRX
c_prun_mkry:   !32 (1 << 16) | P_MKRY
c_prun_v0:     !32 (NV0 << 16) | P_VTX      ; the tree: a pass a vertex,
c_prun_f0:     !32 (NF0 << 16) | P_FACE     ;   a pass a triangle
c_prun_v1:     !32 (NV1 << 16) | P_VTX      ; the star
c_prun_f1:     !32 (NF1 << 16) | P_FACE
c_prun_snow:   !32 (NS << 16) | P_SNOW
c_rate_tree: +C_RATE_TREE
c_rate_star: +C_RATE_STAR
c_rate_sway: +C_RATE_SWAY
c_sway:      +C_SWAY
c_tilt0:     +C_TILT0
c_swirl0:    +C_SWIRL0
c_swirl1:    +C_SWIRL1
c_fall0:     +C_FALL0
c_fall1:     +C_FALL1
c_half:      +C_HALF
c_rate_santa: +C_RATE_SANTA
c_santa_span: +C_SANTA_SPAN
c_santa_x0:   +C_SANTA_X0
c_three:      +C_THREE
c_santa_bob:  +C_SANTA_BOB
c_santa_y:    +C_SANTA_Y
c_snow_h:    +C_SNOW_H
le:          +C_LE                  ; the light and the eye, eye space: F0-F7
fbuf:   !fill 64                    ; F0-F15 as read
rxbuf:  !fill 64                    ; Rx as F0-F15
pvrbuf: !fill 64                    ; PV x Rx
patch:  !byte $84, $00, 0, 0, 0, 0  ; FMUL F0, F1, F2 by the light,
        !byte $84, $10, 0, 0, 0, 0
        !byte $84, $20, 0, 0, 0, 0
        !byte $84, $40, 0, 0, 0, 0  ;   F4, F5, F6 by the eye
        !byte $84, $50, 0, 0, 0, 0
        !byte $84, $60, 0, 0, 0, 0

        !align 63, 0                ; (so both lists are in one page: their address's
span_job:                           ;   other bytes are set once a frame)
        !byte $0b, $85, $08, $00    ; a column: a fill, a step of 8
        !byte $03
span_cnt: !word 0
span_val: !word 0
        !byte 0
span_dst: !word 0
span_bank: !byte 0
        !byte 0
        !word 0
spr_job:
        !byte $0b, $80, $00, $81, $00, $85, $08, $00    ; a bauble's column: a copy, a step of 8
        !byte $00
spr_cnt: !word 0
spr_src: !word 0
        !byte ^ANIM                 ; (its pixels: bank 5)
spr_dst: !word 0
spr_bank: !byte 0
        !byte 0
        !word 0
sprcols:                            ; a size's columns in SPRCOLS
        !for .s, 0, 7 { !word SPRCOLS + .s * BAUBLE_COLS * 2 }

pic_job:                            ; a column of one of Santa's pictures: a copy, a step of 8,
        !byte $0b, $80, $00, $81, $00, $85, $08, $86, $00, $07, $00    ;   the bytes that are 0 not written
        !byte $00
        !word SANTA_ROWS
pic_src: !word 0
        !byte ^ANIM                 ; (bank 5)
pic_dst: !word 0
pic_bank: !byte 0
        !byte 0
        !word 0

dma_ntsc:                           ; the baubles' tables for NTSC over PAL's
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word BAUBLE_TABLEN
        !word SPRW + BAUBLE_TABLEN
        !byte 0
        !word SPRW
        !byte 0
        !byte 0
        !word 0

dma_heads:                          ; HEADH = $FF: every bucket empty
        !byte $0b, $80, $00, $81, $00, $00
        !byte $03
        !word 256
        !word $00ff
        !byte 0
        !word HEADH
        !byte 0
        !byte 0
        !word 0

dma_bg:                             ; the picture into a frame buffer: its left half,
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word 32000
        !word BG & $ffff
        !byte ^BG
        !word 0
dma_bg_bank: !byte ^FB0
        !byte 0
        !word 0
dma_bg2:                            ;   its right half
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word 32000
        !word (BG & $ffff) + 32000
        !byte ^BG
        !word 32000
dma_bg2_bank: !byte ^FB0
        !byte 0
        !word 0

!macro pal_head .cmd {              ; 128 colours of a plane into the palette, from ANIM0:
        !byte $0b, $80, $00, $81, $ff, $00
        !byte .cmd
        !word 128
}
!macro pal_tail .plane {            ;   (between the two, the source's address)
        !byte ^ANIM
        !word $3100 + .plane * 256 + ANIM0
        !byte $0d                   ; $FFD3100
        !byte 0
        !word 0
}
dma_pal:
        +pal_head $04
pal_r:  !word 0
        +pal_tail 0
        +pal_head $04
pal_g:  !word 0
        +pal_tail 1
        +pal_head $00
pal_b:  !word 0
        +pal_tail 2

!macro to_fregs .src, .n {          ; .n bytes into F0... as FMOVE memory forms
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
        !word .n
        !word .src
        !byte 0
        !word $f400
        !byte $0d                   ; $FFDF400
        !byte 0
        !word 0
}
dma_pv:                             ; (its source: pv, or pv + 64 for NTSC)
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
        !word 64
dma_pv_src: !word pv
        !byte 0
        !word $f400
        !byte $0d
        !byte 0
        !word 0
dma_put_rx:  +to_fregs rxbuf, 64
dma_put_pvr: +to_fregs pvrbuf, 64
dma_le:      +to_fregs le, 32

!macro to_port .src, .n, .port {    ; .n bytes into a port of the MCP, its address held
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
        !word .n
        !word .src
        !byte 0
        !word .port
        !byte $0d
        !byte $08                   ; the destination held
        !word 0
}
dma_rec:  +to_port records, NREC * RSIZE, $f000         ; VINDATA
dma_prog: +to_port program, PROGLEN, $f128              ; MPLOAD

        +show_data
code_end:
!if code_end > BLOB_AT {
        !error "the code runs into the DMA lists at BLOB_AT"
}

* = BLOB_AT
        !binary "xmas_dma.bin"      ; VBANK's values, then the lists that scatter the results
program:  !binary "xmas_prog.bin"
pv:       !binary "xmas_pv.bin"
palette:  !binary "xmas_pal.bin"
XO0L = tables                       ; a pixel column's offset in the frame buffer: x 0-255,
XO0H = tables + 256
XO1L = tables + 512                 ;   x 256-319
XO1H = tables + 576
SNOWCOL = tables + 640              ; a flake's colour by its depth
SPRSIZE = tables + 896              ; a bauble's size (0-7) by its distance
SPRW    = tables + 1152             ; per size: its picture's columns,
SPRW2   = SPRW + 8                  ;   half of them,
SPRH2   = SPRW + 16                 ;   half its rows
SPRDATA = SPRW + 24                 ; per colour and size: its pixels' address in bank 5
SPRCOLS = SPRW + 104                ; per size and column: its first row, its rows
                                    ; (BAUBLE_TABLEN bytes; then the same for NTSC)
tune_lead = tune_data               ; the tune: the melody's 256 steps (a number into the
tune_bass = tune_data + 256         ;   notes, 0: the one before goes on), the bass's,
note_lo   = tune_data + 512         ;   the notes for the SID: low bytes, high bytes
note_hi   = note_lo + TUNE_NOTES    ;   (PAL's clock; NTSC's behind them)
tune_data: !binary "xmas_tune.bin"
tables:   !binary "xmas_tab.bin"
COLL:   !for .c, 0, 39 { !byte <(.c * 1600) }       ; a column of characters' offset
COLH:   !for .c, 0, 39 { !byte >(.c * 1600) }
MUL8L:  !for .y, 0, 255 { !byte <(.y * 8) }         ; y x 8
MUL8H:  !for .y, 0, 255 { !byte >(.y * 8) }
TA = tris                           ; a face's vertices
TB = tris + 512
TC = tris + 1024
tris:     !binary "xmas_tri.bin"
records:  !binary "xmas_rec.bin"
data_end:
!if data_end > VXL {
        !error "the program runs into the tables at VXL"
}

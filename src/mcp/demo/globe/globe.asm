; globe - a snow globe: 1,280 snowflakes, each a particle with a place and
; a velocity that one pass of an MCP program moves every frame (globe.py
; has the program, the physics and the picture; run.py builds and runs it).
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/globe.prg globe.asm
;
; The flakes' state is at $50000, 32 bytes each: the two records the
; program reads (place, velocity), and in their spare words the pixel and
; the depth it wrote. A frame, in three batches (512, 512 and 256 flakes):
;   the batch's state into the vertex array (DMA), PRUN, and when the MCP
;     is done the result buffer back over the state (DMA, 2 KB at a time
;     through the window), and the pixels and depths out of it into tables
;     (DMA, a source step of 32)
;   while the MCP works on a batch the CPU draws the one before it; during
;     the first, the DMA puts the picture back under the globe
;   at the bottom border the screen RAM is swapped
; Before the batches the CPU lets the water's turning (F12-F14) and the
; turbulence (F15) die down a little: four multiplications in the MCP. A
; shake adds to them: the joystick in port 2 (left and right spin the
; water, up and down tumble it, fire does both) or the cursor keys and any
; other key; left alone for 12 seconds it shakes itself.
; Both frame buffers are in the 512 KB core's extended memory, $60000 and
; $70000. ESC or RUN/STOP leaves it, for BASIC 65.
;   $0341-$0344  CIA 2 timer A, timer B at the last frame's end (counting
;                down from $FFFF each since the start)
;   $0345-$0346  frames drawn
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $036C-$036D  the longest frame's work so far, in ticks of the CIA's
;                clock (write 0 to start again); $036E-$036F the last one's
;   $0370        written 1-5: a shake (up, down, left, right, both)

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "globe.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
BG      = $40000            ; the picture
STATE   = $50000            ; the flakes: NPART x 32 bytes
SCR0    = $c000
SCR1    = $c800
SXT     = $9000             ; per flake: its pixel's x, y, its depth
SYT     = SXT + NPART
SDT     = SYT + NPART
STATS   = $0340
WORST   = $036c
LAST    = $036e
SHAKE   = $0370
CHROUT  = $ffd2
GLOBE_AT = 8 * 1600         ; the globe is in the characters' columns 8-31
GLOBE_LEN = 24 * 1600

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the vertex page
prun    = $0a               ; (4) PRUN
mptr    = $0e               ; (4) a memory form (its low two bytes set for each)
ptr     = $12               ; (4) a pixel in the frame buffer drawn into
t0      = $16               ; (2) scratch
frame   = $18               ; (2)
back    = $1a               ; the frame buffer not shown: 0 FB0, 1 FB1
fs      = $1b               ; (2) the clock at the frame's start
kick    = $1d               ; this frame's shake: bit 0, 1 tumble (+, -), 2, 3 spin (+, -),
                            ;   4 a tumble the other way, 5 turbulence
idle    = $1e               ; (2) frames since the last shake
joy     = $20               ; the joystick's last state
rnd     = $21

!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the FP32 at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro kicked .bit, .d, .src {      ; with this bit of kick: F.d = F.d + the FP32 at .src
        lda kick
        and #.bit
        beq +
        +mem MCPM_FADD, .d, .src
+
}

; a batch's flakes into the frame buffer: .k the batch, .p the page of its 512
!macro flakes .k, .p {
        ldx #0
-       lda SYT + .k * 512 + .p * 256,x     ; y, times 8
        asl
        asl
        asl
        sta t0
        lda SYT + .k * 512 + .p * 256,x
        lsr
        lsr
        lsr
        lsr
        lsr
        sta t0+1
        ldy SXT + .k * 512 + .p * 256,x     ; x (the globe is left of 256)
        clc
        lda XO0L,y
        adc t0
        sta ptr
        lda XO0H,y
        adc t0+1
        sta ptr+1
        ldy SDT + .k * 512 + .p * 256,x     ; its colour by its depth
        lda FLAKECOL,y
        ldz #0
        sta [ptr],z
        cpy #BIG
        bcs +
        ldz #8                              ; a near one: two rows,
        sta [ptr],z
        tay
        lda ptr
        and #7
        cmp #7
        beq +
        tya
        ldz #1                              ;   and two columns, inside a character
        sta [ptr],z
        ldz #9
        sta [ptr],z
+       inx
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
        lda $d012
        eor $dc04
        ora #1
        sta seed
        +show_remember
        +show_machine
        lda seed
        sta rnd
        lda #0
        sta STATS
        sta STATS+7
        sta WORST
        sta WORST+1
        sta SHAKE
        sta frame
        sta frame+1
        sta idle
        sta idle+1
        sta joy
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette palette
        lda #^FB0                   ; the picture into both
        sta dma_all_bank
        +dma dma_all
        lda #^FB1
        sta dma_all_bank
        +dma dma_all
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
        +mcp_ptr prun, MCP + $400 + MCPM_PRUN * 64
        +mcp_ptr mptr, MCP_MEMFORM
        +mcp_ptr ptr, FB0
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET (the water still: F12-F15 = 0)
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda #0
        ldz #MCP_MPPTR
        sta [ctrl],z
        inz
        sta [ctrl],z
        +dma dma_prog               ; the program into MPLOAD, from entry 0
        lda #VFMT                   ; a record: three FP32 and a word
        ldz #8
        sta [vpage],z
        bit $d06f                   ; NTSC: a frame is shorter and a pixel narrower
        bpl ++
        ldx #c_ntsc - c_pal - 1
-       lda c_ntsc,x
        sta c_pal,x
        dex
        bpl -
        ldy #0
-       ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda ntsc,y
        ldz #MCP_MPPTR
        sta [ctrl],z
        iny
        lda ntsc,y
        inz
        sta [ctrl],z
        iny
        ldx #6
        ldz #MCP_MPLOAD
--      lda ntsc,y
        sta [ctrl],z
        iny
        dex
        bne --
        cpy #NNTSC * 8
        bne -
++      +mcp_wait ctrl

; ---------------------------------------------------------------- a frame
frame_loop:
        jsr read_clock
        stx fs
        sty fs+1
        jsr shaken                  ; kick: this frame's shake, if any
        ; the water's turning and the turbulence die down; a shake adds to them
        +mem MCPM_FMUL, 12, c_spin_decay
        +mem MCPM_FMUL, 13, c_spin_decay
        +mem MCPM_FMUL, 14, c_spin_decay
        +mem MCPM_FMUL, 15, c_turb_decay
        lda kick
        bne +
        jmp no_kick
+       +kicked $01, 12, c_kick
        +kicked $02, 12, c_mkick
        +kicked $04, 13, c_kick
        +kicked $08, 13, c_mkick
        +kicked $10, 14, c_halfkick
        +kicked $20, 15, c_turb_kick
        +mcp_wait ctrl
        +mem MCPM_FMIN, 12, c_spinmax       ; (and not without end)
        +mem MCPM_FMAX, 12, c_mspinmax
        +mem MCPM_FMIN, 13, c_spinmax
        +mem MCPM_FMAX, 13, c_mspinmax
        +mem MCPM_FMIN, 14, c_spinmax
        +mem MCPM_FMIN, 15, c_turbmax
no_kick:
        +mcp_wait ctrl
        lda back
        clc
        adc #^FB0
        sta dma_bg_bank
        sta ptr+2
        ; batch 0, and meanwhile the picture back under the globe
        +dma dma_up0
        ldq c_prun
        stq [prun]
        +dma dma_bg
        +mcp_wait ctrl
        +dma dma_back0
        ; batch 1, and meanwhile batch 0 drawn
        +dma dma_up1
        ldq c_prun
        stq [prun]
        +flakes 0, 0
        +flakes 0, 1
        +mcp_wait ctrl
        +dma dma_back1
        ; batch 2, and meanwhile batch 1
        +dma dma_up2
        ldq c_prun2
        stq [prun]
        +flakes 1, 0
        +flakes 1, 1
        +mcp_wait ctrl
        +dma dma_back2
        +flakes 2, 0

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
        jmp frame_loop

; ------------------------------------------------------------ subroutines

; kick = this frame's shake: asked for at SHAKE, a key, the joystick as it
; is pushed, or after 600 frames with none, one at random
shaken:
        lda #0
        sta kick
        ldx SHAKE
        beq +
        sta SHAKE
        cpx #6
        bcc .kind
+       ldx $d610                   ; a key: ESC leaves
        beq ++
        stx $d610
        txa
        +show_is_quit
        bne .shake
        jmp leave
.shake  ldy #4
-       txa
        cmp keys,y                  ; (up, down, left, right; any other: both)
        beq +
        dey
        bne -
        ldy #5
+       tya
        tax
        bra .kind
++      lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        and #$1f
        tax
        eor joy
        stx joy
        and joy                     ; newly pushed
        beq .none
        ldx #5
        lsr
        lsr
        lsr
        lsr
        lsr                         ; (fire: both)
        bcs .kind
        lda joy
        ldx #1
-       lsr
        bcs .kind
        inx
        cpx #5
        bne -
.kind   lda kinds-1,x
        sta kick
        lda #0
        sta idle
        sta idle+1
        rts
.none   inw idle
        lda idle+1
        cmp #>600
        bcc +
        lda idle
        cmp #<600
        bcc +
        lda rnd                     ; by itself: one of the five
        asl
        bcc ++
        eor #$1d
++      sta rnd
        and #7
        cmp #5
        bcc ++
        sbc #3
++      tax
        inx
        bra .kind
+       rts
keys:   !byte 0, $91, $11, $9d, $1d ; cursor up, down, left, right
kinds:  !byte $21, $22, $24, $28, $31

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
seed:   !byte 0
t_noram: !text "GLOBE NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp: !text "GLOBE NEEDS THE M65-MCP.", 13, 0
c_prun: !32 (512 << 16) | 0         ; a pass a flake: a batch,
c_prun2: !32 (256 << 16) | 0        ;   the last one

c_pal:                              ; a frame's numbers (PAL's; NTSC's copied over them)
c_spin_decay: !32 C_SPIN_DECAY_PAL
c_turb_decay: !32 C_TURB_DECAY_PAL
c_kick:       !32 C_SPIN_KICK_PAL
c_mkick:      !32 C_MKICK_PAL
c_halfkick:   !32 C_HALFKICK_PAL
c_turb_kick:  !32 C_TURB_KICK_PAL
c_spinmax:    !32 C_SPINMAX_PAL
c_mspinmax:   !32 C_MSPINMAX_PAL
c_turbmax:    !32 C_TURBMAX_PAL
c_ntsc: !32 C_SPIN_DECAY_NTSC, C_TURB_DECAY_NTSC, C_SPIN_KICK_NTSC, C_MKICK_NTSC, C_HALFKICK_NTSC
        !32 C_TURB_KICK_NTSC, C_SPINMAX_NTSC, C_MSPINMAX_NTSC, C_TURBMAX_NTSC

zero:   !word 0
banks:  !byte 0, 1, 2, 3, 4, 5, 6, 7

dma_prog:                           ; the program into MPLOAD, its address held
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $00
        !word PROGLEN
        !word program
        !byte 0
        !word $f128
        !byte $0d
        !byte $08
        !word 0

dma_all:                            ; the picture into a frame buffer
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word 64000
        !word BG & $ffff
        !byte ^BG
        !word 0
dma_all_bank: !byte ^FB0
        !byte 0
        !word 0

dma_bg:                             ; the picture under the globe again
        !byte $0b, $80, $00, $81, $00, $00
        !byte $00
        !word GLOBE_LEN
        !word (BG & $ffff) + GLOBE_AT
        !byte ^BG
        !word GLOBE_AT
dma_bg_bank: !byte ^FB0
        !byte 0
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
; batch .k's state (.n flakes) into the vertex array, from its start; the results from entry 0
!macro up .k, .n {
        +job 2, zero, 1, MCP + 4, 0, $04                            ; VINPTR = 0
        +job .n * 32, STATE + .k * 16384, 1, MCP, 8, $04            ; VINDATA, its address held
        +job 2, zero, 1, MCP + 6, 0, $04                            ; VINIDX = 0
        +job 2, zero, 1, MCP + $0c, 0, $00                          ; VTXIDX = 0
}
; batch .k's results back over its state, 2 KB of the result buffer at a
; time; then the pixels and the depths out of it
!macro back .k, .n {
!for .b, 0, .n / 64 - 1 {
        +job 1, banks + .b, 1, MCP + $0e, 0, $04                    ; VBANK
        +job 2048, MCP + $800, 1, STATE + .k * 16384 + .b * 2048, 0, $04
}
        +job .n, STATE + .k * 16384 + 12, 32, SXT + .k * 512, 0, $04
        +job .n, STATE + .k * 16384 + 14, 32, SYT + .k * 512, 0, $04
        +job .n, STATE + .k * 16384 + 28, 32, SDT + .k * 512, 0, $00
}
dma_up0:   +up 0, 512
dma_up1:   +up 1, 512
dma_up2:   +up 2, 256
dma_back0: +back 0, 512
dma_back1: +back 1, 512
dma_back2: +back 2, 256

        +show_data
XO0L:   !for .x, 0, 255 { !byte <((.x >> 3) * 1600 + (.x & 7)) }    ; a pixel column's offset in the
XO0H:   !for .x, 0, 255 { !byte >((.x >> 3) * 1600 + (.x & 7)) }    ;   frame buffer
FLAKECOL: !for .d, 0, 255 { !byte FLAKE0 + (.d >> 5) }              ; a flake's colour by its depth
palette:  !binary "globe_pal.bin"
program:  !binary "globe_prog.bin"
ntsc:     !binary "globe_ntsc.bin"  ; NNTSC times an entry (2 bytes), its command (6)
data_end:
!if data_end > SXT {
        !error "the program runs into the tables at SXT"
}

; baubles - a ray tracer on the M65-MCP: three mirrored baubles over a
; checkered floor, every pixel one pass of one MCP program (baubles.py has
; the program and the scene; run.py builds and runs it).
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/baubles.prg baubles.asm
;
; It traces the NF frames of a loop, each where it can be watched: on the
; screen, column by column, under a line that says which frame it is. Every
; finished frame goes into the attic RAM ($8000000, 64 KB a frame). Then it
; plays the loop back from there, a frame every second refresh.
;
; The MCP traces; the CPU feeds it a column at a time and the DMA moves the
; pixels:
;   per frame: the balls' places and the floor's into the program (NPATCH of
;     its constants, from baubles_frm.bin)
;   per column: its x in the view into the program (one constant), F14 =
;     the top row's y, F15 = the dither, then PRUN: a pass a row; when the
;     MCP is done, one chained DMA list copies byte 0 of the 200 results
;     (the result window, a source step of 32) down the frame buffer's
;     column (a step of 8)
;   the frame done: one DMA copy of its 64,000 bytes into the attic RAM
;   playing: one DMA copy back into the frame buffer not shown (24 ms: the
;     attic RAM is slow to read), shown at the next bottom border
; Both frame buffers are in the 512 KB core's extended memory, $60000 and
; $70000. Without attic RAM it only traces, frame after frame.
; While it plays, the keys 1, 2 and 3 show a frame for 2, 3 or 4 refreshes.
; ESC or RUN/STOP leaves it, for BASIC 65.
;   $0341-$0344  CIA 2 timer A, timer B at the last frame's end (counting
;                down from $FFFF each since the start)
;   $0345-$0346  frames traced and frames played, together
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $0348-$034B  the last traced frame's time, in ticks of the CIA's clock
;   $034C        0 tracing, 1 playing
;   $034D-$0350  the last played frame's time, likewise
;   $0351        attic RAM: 1 there, 0 not

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "baubles.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
ATTIC   = $8000000          ; the loop's frames, 64 KB apart
COLRAM  = $ff80000
SCR0    = $c000
SCR1    = $c800
STATS   = $0340
LAST    = $0348
PHASE   = $034c
LASTP   = $034d
HASATTIC = $0351
CHROUT  = $ffd2

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the vertex page
prun    = $0a               ; (4) PRUN
mptr    = $0e               ; (4) a memory form (its low two bytes set for each)
fptr    = $12               ; (2) this frame's constants
uptr    = $14               ; (2) this column's x in the view
xpix    = $16               ; (2) the column
wp      = $18               ; (2) a DMA job's destination, to set
t0      = $1a               ; (2) scratch
frame   = $1c               ; the loop's frame
back    = $1e               ; playing: the frame buffer not shown: 0 FB0, 1 FB1
odd     = $1f               ; the column's parity (the dither's)
count   = $20               ; (2) frames traced and played
fs      = $22               ; (4) the clock at the frame's start
lp      = $26               ; (4) a 32-bit pointer: the attic RAM, the colour RAM
extra   = $2a               ; playing: refreshes more for each frame

!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the FP32 at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro entry .e {                   ; MPLOAD writes program entry .e next
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda #<(.e)
        ldz #MCP_MPPTR
        sta [ctrl],z
        lda #>(.e)
        inz
        sta [ctrl],z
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
        sta PHASE
        sta frame
        sta count
        sta count+1
        sta extra
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        lda $d054
        and #$fd
        sta $d054                   ; characters below 256 are text: the line at the top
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
        +mcp_ptr vpage, MCP_VINDATA
        +mcp_ptr prun, MCP + $400 + MCPM_PRUN * 64
        +mcp_ptr mptr, MCP_MEMFORM
        +mcp_ptr lp, ATTIC          ; attic RAM?
        ldz #0
        ldx #0
        lda #$55
        sta [lp],z
        lda [lp],z
        cmp #$55
        bne +
        lda #$aa
        sta [lp],z
        lda [lp],z
        cmp #$aa
        bne +
        inx
+       stx HASATTIC
        bit $d06f                   ; the columns' x: for PAL's pixels or NTSC's
        bpl +
        lda #<(u_tab + 1280)
        sta u_at
        lda #>(u_tab + 1280)
        sta u_at+1
+       lda #<frames
        sta fptr
        lda #>frames
        sta fptr+1
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET
        +entry 0
        +dma dma_prog               ; the program into MPLOAD, from entry 0
        +mcp_wait ctrl
        jsr line_on

; ---------------------------------------------------------------- a frame traced
trace:
        jsr line_frame
        jsr clock
        ldx #3
-       lda t32,x
        sta fs,x
        dex
        bpl -
        ; the balls' places: NPATCH commands into the program
        ldy #0
-       ldz #MCP_MPLOADRST
        sta [ctrl],z
        lda (fptr),y
        ldz #MCP_MPPTR
        sta [ctrl],z
        iny
        lda (fptr),y
        inz
        sta [ctrl],z
        iny
        ldx #6
        ldz #MCP_MPLOAD
--      lda (fptr),y
        sta [ctrl],z
        iny
        dex
        bne --
        cpy #<(NPATCH * 8)
        bne -
        lda #0
        sta xpix
        sta xpix+1
        sta odd
        lda u_at
        sta uptr
        lda u_at+1
        sta uptr+1

column:
        lda $d610                   ; a key while it traces: ESC or RUN/STOP leaves
        beq +
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       lda #0                      ; the results from entry 0
        ldz #$0c
        sta [vpage],z
        inz
        sta [vpage],z
        +entry E_U                  ; FMOVE F4, #this column's x
        lda #$80 + MCPM_FMOVE
        ldz #MCP_MPLOAD
        sta [ctrl],z
        lda #$40
        sta [ctrl],z
        ldy #0
-       lda (uptr),y
        sta [ctrl],z
        iny
        cpy #4
        bne -
        +mem MCPM_FMOVE, 14, c_vtop
        +mem MCPM_FMOVE, 15, c_dither
        lda odd
        beq +
        +mcp_op ctrl, MCP_FNEG, 15, 15
+       ldq c_prun
        stq [prun]
        ; meanwhile: where this column is in the frame buffer
        ldy xpix
        lda xpix+1
        bne +
        lda XO0L,y
        ldx XO0H,y
        bra ++
+       lda XO1L,y
        ldx XO1H,y
++      sta t0
        stx t0+1
        ldx #3                      ; four jobs, 64 rows each
-       lda fix_dst_l,x
        sta wp
        lda fix_dst_h,x
        sta wp+1
        clc
        lda t0
        adc fix_off_l,x
        ldy #0
        sta (wp),y
        lda t0+1
        adc fix_off_h,x
        iny
        sta (wp),y
        dex
        bpl -
        +mcp_wait ctrl
        +dma sc_full                ; the results into the column
        clc                         ; the next column
        lda uptr
        adc #4
        sta uptr
        bcc +
        inc uptr+1
+       lda odd
        eor #1
        sta odd
        inw xpix
        lda xpix+1
        beq +
        lda xpix
        cmp #<320
        beq ++
+       jmp column
++
        jsr clock                   ; the frame's time: the clock counts down
        sec
        ldx #0
        ldy #4
-       lda fs,x
        sbc t32,x
        sta LAST,x
        inx
        dey
        bne -
        jsr counted
        lda HASATTIC                ; the frame into the attic RAM: megabyte $80 on, a bank a frame
        beq +
        lda frame
        and #15
        sta store_bank
        lda frame
        lsr
        lsr
        lsr
        lsr
        clc
        adc #ATTIC >> 20
        sta store_mb
        +dma dma_store
+       inc frame                   ; the loop's next frame
        clc
        lda fptr
        adc #<(NPATCH * 8)
        sta fptr
        lda fptr+1
        adc #>(NPATCH * 8)
        sta fptr+1
        lda frame
        cmp #NF
        beq +
        jmp trace
+       lda #0
        sta frame
        lda #<frames
        sta fptr
        lda #>frames
        sta fptr+1
        lda HASATTIC
        bne +
        jmp trace                   ; (nowhere to keep them: tracing on)
+
; ---------------------------------------------------------------- the loop played
        jsr line_off
        lda #1
        sta PHASE
        sta back                    ; (FB0 is on the screen)
play:
        jsr clock
        ldx #3
-       lda t32,x
        sta fs,x
        dex
        bpl -
        lda frame                   ; the frame out of the attic RAM into the buffer not shown
        and #15
        sta load_bank
        lda frame
        lsr
        lsr
        lsr
        lsr
        clc
        adc #ATTIC >> 20
        sta load_mb
        lda back
        clc
        adc #^FB0
        sta load_to
        +dma dma_load
        ldx extra                   ; (asked for: refreshes more)
        beq .shown
.more   lda $d012
        cmp #251
        bne .more
-       lda $d012
        cmp #251
        beq -
        dex
        bne .more
.shown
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
++      jsr clock
        sec
        ldx #0
        ldy #4
-       lda fs,x
        sbc t32,x
        sta LASTP,x
        inx
        dey
        bne -
        jsr counted
        lda $d610                   ; a key: ESC leaves; 1, 2 or 3
        beq ++
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       sec
        sbc #'1'
        cmp #3
        bcs ++
        sta extra
++      inc frame
        lda frame
        cmp #NF
        bne +
        lda #0
        sta frame
+       jmp play

; ------------------------------------------------------------ subroutines

leave:  +show_leave

; a frame more: the count, the clock, the MCP's complaints
counted:
        ldx #3
-       lda t32,x
        sta STATS+1,x
        dex
        bpl -
        inw count
        lda count
        sta STATS+5
        lda count+1
        sta STATS+6
        ldz #MCP_STATUS
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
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

; the line at the top of the screen: text in place of the picture's first
; row of characters, white
line_on:
        +mcp_ptr lp, COLRAM
        ldx #0
        ldy #0
-       lda t_line,x
        sta SCR0,y
        iny
        tya
        taz
        lda #1
        sta [lp],z                  ; the colour
        lda #0
        sta SCR0,y
        iny
        inx
        cpx #40
        bne -
        rts

; the frame's number in it, from 1
line_frame:
        lda frame
        clc
        adc #1
        ldx #$30
-       cmp #10
        bcc +
        sbc #10
        inx
        bne -
+       ora #$30
        stx SCR0 + 2 * 18
        sta SCR0 + 2 * 19
        rts

; the picture's first row again
line_off:
        ldx #0
        ldy #0
-       lda row0_l,x
        sta SCR0,y
        iny
        lda row0_h,x
        sta SCR0,y
        iny
        inx
        cpx #40
        bne -
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t32:    !32 0
t_noram: !text "BAUBLES NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp: !text "BAUBLES NEEDS THE M65-MCP.", 13, 0
t_line: !scr "ray tracing frame 01 of "
        !byte $30 + NF / 10, $30 + NF % 10
        !scr " - please wait"
row0_l: !for .c, 0, 39 { !byte <(FB0 / 64 + .c * 25) }
row0_h: !for .c, 0, 39 { !byte >(FB0 / 64 + .c * 25) }

c_vtop:   !32 C_VTOP                        ; the top row's place in the view
c_prun:   !32 (200 << 16) | 0               ; a pass a row
c_dither: !32 C_DITHER
u_at:     !word u_tab                       ; the columns' x for this video mode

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

dma_store:                          ; the frame on the screen (FB0) into the attic RAM
        !byte $0b, $80, $00, $81
store_mb: !byte ATTIC >> 20
        !byte $00
        !byte $00
        !word 64000
        !word 0
        !byte ^FB0
        !word 0
store_bank: !byte 0
        !byte 0
        !word 0

dma_load:                           ; a frame out of the attic RAM into a frame buffer
        !byte $0b, $80
load_mb: !byte ATTIC >> 20
        !byte $81, $00, $00
        !byte $00
        !word 64000
        !word 0
load_bank: !byte 0
        !word 0
load_to: !byte ^FB0
        !byte 0
        !word 0

; The results into a column, one chained list: VBANK set (a byte through
; the DMA too), then byte 0 of that 2 KB's entries, a source step of 32,
; down the column, a step of 8.
bank_bytes: !byte 0, 1, 2, 3
!macro sc_bank .b {                 ; VBANK = .b
        !byte $0b, $80, $00, $81, $ff, $82, $00, $83, $01, $84, $00, $85, $01, $00
        !byte $04
        !word 1
        !word bank_bytes + .b
        !byte 0
        !word $f00e
        !byte $0d
        !byte 0
        !word 0
}
!macro sc_head .n, .cmd {           ; .n entries' byte 0; then the destination
        !byte $0b, $80, $ff, $81, $00, $82, $00, $83, $20, $84, $00, $85, $08, $00
        !byte .cmd
        !word .n
        !word $f800
        !byte $0d
}
!macro sc_tail {                    ; (into FB0: the frame is traced on the screen)
        !byte ^FB0
        !byte 0
        !word 0
}
sc_full:                            ; entries 0-199 are the column's rows
        +sc_bank 0
        +sc_head 64, $04
d0:     !word 0
        +sc_tail
        +sc_bank 1
        +sc_head 64, $04
d1:     !word 0
        +sc_tail
        +sc_bank 2
        +sc_head 64, $04
d2:     !word 0
        +sc_tail
        +sc_bank 3
        +sc_head 8, $00
d3:     !word 0
        +sc_tail
; the jobs' destinations: where each word is, and what it is from the
; column's first pixel (a row is 8 bytes on)
fix_dst_l:  !byte <d0, <d1, <d2, <d3
fix_dst_h:  !byte >d0, >d1, >d2, >d3
fix_off_l:  !byte <0, <512, <1024, <1536
fix_off_h:  !byte >0, >512, >1024, >1536

        +show_data
XO0L:   !for .x, 0, 255 { !byte <((.x >> 3) * 1600 + (.x & 7)) }    ; a pixel column's offset in the
XO0H:   !for .x, 0, 255 { !byte >((.x >> 3) * 1600 + (.x & 7)) }    ;   frame buffer: x 0-255,
XO1L:   !for .x, 256, 319 { !byte <((.x >> 3) * 1600 + (.x & 7)) }  ;   x 256-319
XO1H:   !for .x, 256, 319 { !byte >((.x >> 3) * 1600 + (.x & 7)) }
palette:  !binary "baubles_pal.bin"
program:  !binary "baubles_prog.bin"
u_tab:    !binary "baubles_u.bin"   ; a column's x in the view: 320 for PAL, 320 for NTSC
frames:   !binary "baubles_frm.bin" ; per frame: NPATCH times an entry (2 bytes), its command (6)
data_end:
!if data_end > SCR0 {
        !error "the program runs into the screen RAM"
}

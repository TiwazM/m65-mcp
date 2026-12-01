; show.inc - a 320 x 200, 256-colour screen for the M65-MCP's display demos
; (ACME, !cpu m65), and a DMA job macro.
;
; The screen is VIC-IV full-colour text: 40 x 25 characters of 8 x 8 pixels,
; a byte a pixel, 16-bit character numbers. The characters are numbered by
; column (the one at column c, row r is FB / 64 + c * 25 + r), so a frame
; buffer FB of 64,000 bytes holds the pixel at (x, y) at
;     FB + (x >> 3) * 1600 + y * 8 + (x & 7)
; and the pixel below one is 8 bytes on: a vertical run is a DMA fill with a
; step of 8. Pixel value 0 shows the background colour ($D021 = 0, black);
; 255 would show the colour RAM's colour (0), so palettes leave it unused.

; the machine to ourselves: no interrupts, no ROM, no MAP, the MEGA65's
; I/O at $D000, 40.5 MHz. (Never returns to BASIC 65.)
!macro show_machine {
        sei
        lda #$35
        sta $01             ; the CPU port: I/O at $D000, no ROM at $A000 or $E000
        lda #0
        tax
        tay
        taz
        map                 ; no MAP: $0000-$FFFF is bank 0, I/O at $D000
        eom
        lda #$47
        sta $d02f
        lda #$53
        sta $d02f           ; the VIC-IV's registers (MEGA65 I/O)
        lda #$04
        sta $d030           ; VIC-III: no C65 ROM at $8000-$FFFF; colours 0-15
                            ;   from the palette RAM, not the VIC-III's palette ROM
        lda #0
        tab                 ; base page at $0000
}

; For a program that can be left: +show_remember before +show_machine keeps
; what +show_leave puts back ($D031 and those of the VIC-IV's registers
; $D040-$D07F that these programs change).
!macro show_remember {
        lda #$47
        sta $d02f
        lda #$53
        sta $d02f           ; (the VIC-IV's registers, should they not be in view)
        lda $d030
        sta show_kept
        lda $d031
        sta show_kept+1
        ldx #$3f
-       lda $d040,x
        sta show_kept+2,x
        dex
        bpl -
}

; A a key from $D610: the Z flag set if it is one that leaves (ESC, RUN/STOP)
!macro show_is_quit {
        cmp #$1b
        beq +
        cmp #$03
+
}

; Back to BASIC 65: the video as +show_remember found it, then the ROM's
; own reset (the machine's memories stay as they are, the 512 KB core's
; extended memory too). The disk in the drive is booted again by that
; reset, so the four bytes "QUIT" go to the end of the extended memory
; ($7FFFC) for the disk's loader to find: it then stops instead of
; starting the program again.
!macro show_leave {
        sei
        ; first the key that asked for it let go: RUN/STOP still down at the
        ; ROM's reset would start its monitor. Half a second, then for as
        ; long as the keyboard's matrix shows a key (five seconds at most)
        ldy #25
.w0     lda $d012
        cmp #251
        bne .w0
.w1     lda $d012
        cmp #251
        beq .w1
        dey
        bne .w0
.w2     ldx #8
.w3     stx $d614           ; (a column of the matrix; $D613: its rows, 0 a key down)
        lda $d613
        cmp #$ff
        bne .w4
        dex
        bpl .w3
        bra .up
.w4     lda $d012
        cmp #251
        bne .w4
.w5     lda $d012
        cmp #251
        beq .w5
        dey
        bne .w2
.up     lda #0
        sta $d015           ; no sprites
        ldy #show_put_end - show_put - 1
-       ldx show_put,y      ; the VIC-IV's registers these programs change, as they were. (Not
        lda show_kept+2,x   ;   all of $D040-$D07F: some read back other things than were
        sta $d040,x         ;   written, and writing those put a line on the screen)
        dey
        bpl -
        lda show_kept+1
        sta $d031
        lda #$fc
        sta show_p
        lda #$ff
        sta show_p+1
        lda #$07
        sta show_p+2
        lda #$00
        sta show_p+3
        ldx #3
        ldz #3
-       lda show_quit,x
        sta [show_p],z
        dex
        dez
        bpl -
        lda #0
        sta $d030           ; as after a reset: no C65 ROM mapped by the VIC-III, the palette ROM's colours
        lda #$2f
        sta $00
        lda #$37
        sta $01             ; the KERNAL at $E000
        lda #0
        tax
        tay
        taz
        map
        eom
        tab
        ldx #$ff
        txs
        jmp ($fffc)
}

; a DMA job (an enhanced F018B list at .list, in bank 0); the CPU waits for it
!macro dma .list {
        lda #0
        sta $d702           ; the list's bank
        sta $d704           ; its megabyte
        lda #>.list
        sta $d701
        lda #<.list
        sta $d705           ; start (enhanced: options first)
}

; the screen: .screen 2,000 bytes of screen RAM in bank 0, .fb the frame
; buffer (chip RAM, 64-byte aligned, below $80000); the frame buffer cleared
!macro show_screen .screen, .fb {
        lda #$40
        sta $d031           ; 320 x 200 (no H640, V400, bit planes, attributes); FAST
        lda $d05d
        and #$7f
        sta $d05d           ; no hot registers: what follows stays as written
        lda $d054
        ora #$47
        sta $d054           ; 16-bit character numbers, full colour, 40.5 MHz
        lda #80
        sta $d058           ; 80 bytes a row of screen RAM
        lda #0
        sta $d059
        lda #40
        sta $d05e           ; 40 characters a row
        lda #25
        sta $d07b           ; 25 rows
        lda #0
        sta $d064           ; colour RAM from its start
        sta $d065
        sta $d070           ; palette bank 0, edited and shown
        sta $d020
        sta $d021           ; black border and background
        +show_scrnptr .screen
        ; the screen RAM: row r, column c = .fb / 64 + c * 25 + r
        lda #<.screen
        sta show_p
        lda #>.screen
        sta show_p+1
        lda #<(.fb / 64)
        sta show_rowbase
        lda #>(.fb / 64)
        sta show_rowbase+1
        ldx #25
--      ldy #0
        lda show_rowbase
        sta show_v
        lda show_rowbase+1
        sta show_v+1
-       lda show_v
        sta (show_p),y
        iny
        lda show_v+1
        sta (show_p),y
        iny
        clc
        lda show_v
        adc #25
        sta show_v
        bcc +
        inc show_v+1
+       cpy #80
        bne -
        clc
        lda show_p
        adc #80
        sta show_p
        bcc +
        inc show_p+1
+       inw show_rowbase
        dex
        bne --
        +dma show_dma_colram
        lda #<.fb
        sta show_dma_clear_dst
        lda #>.fb
        sta show_dma_clear_dst+1
        lda #^.fb
        sta show_dma_clear_dst+2
        +dma show_dma_clear
}

; show the screen RAM at .screen (bank 0)
!macro show_scrnptr .screen {
        lda #<.screen
        sta $d060
        lda #>.screen
        sta $d061
        lda #0
        sta $d062
        sta $d063           ; (bits 4-5: CHRCOUNT's high bits, 0)
}

; the palette: 256 red, 256 green, 256 blue bytes at .pal (nybbles already
; swapped, as the registers want them)
!macro show_palette .pal {
        ldx #0
-       lda .pal,x
        sta $d100,x
        lda .pal+256,x
        sta $d200,x
        lda .pal+512,x
        sta $d300,x
        inx
        bne -
}

; the data the macros use (once, anywhere in bank 0)
!macro show_data {
show_kept:  !fill 66                ; +show_remember's
show_quit:  !text "QUIT"
show_put:   !byte $14, $18, $19, $1d, $1e, $20, $21, $22, $23, $24, $25    ; $D054, $D058-9, $D05D-E, $D060-5,
            !byte $2c, $2d, $2e, $30, $3b                                   ;   $D06C-E, $D070, $D07B
show_put_end:
show_dma_colram:                    ; colour RAM ($FF80000), 2,000 bytes = 0
        !byte $0b, $81, $ff, $00
        !byte $03                   ; fill
        !word 2000
        !word 0                     ; (the value)
        !byte 0
        !word 0
        !byte $08                   ; $FF80000
        !byte 0
        !word 0
show_dma_clear:                     ; a frame buffer, 64,000 bytes = 0
        !byte $0b, $81, $00, $00
        !byte $03
        !word 64000
        !word 0
        !byte 0
show_dma_clear_dst:
        !word 0
        !byte 0
        !byte 0
        !word 0
}

show_p       = $f0              ; (2) the macros' base-page bytes
show_v       = $f2              ; (2)
show_rowbase = $f4              ; (2)

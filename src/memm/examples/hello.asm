; hello.asm - a program that uses a MEMM module: it looks HELLO up, calls
; its three entries and prints what they returned.
;
;   acme -f cbm -I .. -o hello.prg hello.asm       then LOAD "HELLO" and RUN

!cpu m65
!source "memm.inc"

CHROUT = $ffd2

* = $2001
        !word +, 10             ; 10 SYS 8208
        !byte $9e
        !text "8208"
        !byte 0
+       !word 0

* = $2010
        ldx #<name
        ldy #>name
        jsr memm_find
        bcc found
        cmp #1
        bne +
        ldx #<t_none
        ldy #>t_none
        jmp print
+       ldx #<t_nomod
        ldy #>t_nomod
        jmp print

found:  lda #0                  ; entry 0: the module's version
        jsr memm_call
        ldx #<t_version
        ldy #>t_version
        jsr print
        lda memm_reg_a
        jsr decimal
        jsr newline

        lda #3                  ; entry 1: X + Y
        sta memm_reg_x
        lda #4
        sta memm_reg_y
        lda #1
        jsr memm_call
        ldx #<t_sum
        ldy #>t_sum
        jsr print
        lda memm_reg_a
        jsr decimal
        jsr newline

        lda #<buffer            ; entry 2: its greeting, to our buffer
        sta memm_reg_x
        lda #>buffer
        sta memm_reg_y
        lda #2
        jsr memm_call
        ldx memm_reg_a          ; (the length: end the text there)
        lda #0
        sta buffer,x
        ldx #<buffer
        ldy #>buffer
        jsr print
        jmp newline

; the text at X (low), Y (high), up to its 0
print:  stx .p + 1
        sty .p + 2
        ldx #0
.p      lda $ffff,x
        beq +
        jsr CHROUT
        inx
        bne .p
+       rts

newline:
        lda #13
        jmp CHROUT

; A as a decimal number
decimal:
        ldx #0
-       cmp #100
        bcc +
        sbc #100
        inx
        bne -
+       pha
        txa
        beq +
        ora #$30
        jsr CHROUT
        ldx #$ff                ; (hundreds were printed: print the tens even if 0)
+       stx .lead
        pla
        ldx #0
-       cmp #10
        bcc +
        sbc #10
        inx
        bne -
+       pha
        txa
        bne +
        bit .lead
        bpl ++
+       ora #$30
        jsr CHROUT
++      pla
        ora #$30
        jmp CHROUT
.lead   !byte 0

name:   !text "HELLO   "
t_none: !text "NO MEMM HERE: A 384K CORE, OR MEMM.SYS HAS NOT RUN", 13, 0
t_nomod:
        !text "MEMM IS THERE, BUT NO MODULE HELLO", 13, 0
t_version:
        !text "MODULE HELLO, VERSION ", 0
t_sum:  !text "3 + 4 = ", 0
buffer: !fill 40, 0

        +memm_library

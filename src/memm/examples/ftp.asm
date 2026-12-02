; ftp.asm - FTP, the program that starts the FTP server: it looks the module
; FTPD up in extended memory and calls its entry 1, which returns when a key
; is pressed.
;
;   acme -f cbm -I .. -o ftp.prg ftp.asm       then RUN"FTP"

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
        bcc +
        ldx #<t_none
        ldy #>t_none
        cmp #1
        beq print
        ldx #<t_nomod
        ldy #>t_nomod
        bne print
+       lda #1                  ; entry 1: the server
        jmp memm_call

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

name:   !text "FTPD    "
t_none: !text "NO MEMM HERE: A 384K CORE, OR MEMM.SYS HAS NOT RUN", 13, 0
t_nomod:
        !text "MEMM IS THERE, BUT NO MODULE FTPD: IS IT IN CONFIG.SYS?", 13, 0

        +memm_library

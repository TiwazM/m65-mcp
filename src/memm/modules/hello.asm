; hello.asm - HELLO.MEM, a first MEMM module: three entries that show what a
; module is given and what it gives back.
;
;   acme -f cbm -I .. -o hello.mem hello.asm

!cpu m65
!source "memm.inc"

* = MEMM_WINDOW
        +memm_module "HELLO   ", 1, 3, hello_end
        jmp e_version           ; 0: A = this module's version
        jmp e_add               ; 1: A = X + Y
        jmp e_text              ; 2: the greeting to the buffer at X (low), Y (high); A = its length

e_version:
        lda #1
        rts

e_add:
        stx .x
        tya
        clc
.x = * + 1
        adc #0
        rts

e_text:
        stx .to + 1
        sty .to + 2
        ldx #0
-       lda greeting,x
        beq +
.to     sta $ffff,x
        inx
        bne -
+       txa
        rts

greeting:
        !text "HELLO FROM EXTENDED MEMORY", 0
hello_end:

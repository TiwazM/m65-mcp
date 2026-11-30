; memm.inc - MEMM, the MEGA65 Extended Memory Manager: what a program and a
; module need (ACME, !cpu m65). README.md has the layout and the rules.
;
; A program:    !source "memm.inc", and +memm_library once, below $4000.
;               memm_find looks a module up by name; memm_call calls it.
; A module:     * = MEMM_WINDOW, then +memm_module and its jump table.

MEMM_BASE       = $60000        ; the extended memory: $60000-$7FFFF
MEMM_WINDOW     = $4000         ; where a module shows while it is called: $4000-$7FFF
MEMM_ENTRIES    = MEMM_WINDOW + $10     ; a module's jump table, three bytes an entry
MEMM_VERSION    = 1

; The memory map a program called from BASIC 65 runs under (ROM 920413, read
; with the monitor: MAPL $E000, MAPH $8300). The window's map replaces the
; lower half; the upper half, with the KERNAL at $E000, stays.
MEMM_HOME_A     = $00
MEMM_HOME_X     = $e0
MEMM_HOME_Y     = $00
MEMM_HOME_Z     = $83

; a module's first sixteen bytes: "MX", its length, version, number of
; entries and its name (eight characters, padded with spaces)
!macro memm_module .name, .version, .entries, .end {
        !text "MX"
        !word .end - MEMM_WINDOW
        !byte .version, .entries
        !text .name
        !word 0
}

!macro memm_library {
; memm_find: is the manager there, and the module named?
;   in:   X, Y = the address (low, high) of an 8-character name, padded with
;         spaces, outside $4000-$7FFF
;   out:  carry clear: found, and memm_call calls this module from now on
;         carry set: A = 1 no manager (a 384K core, or MEMM.SYS has not run),
;         A = 2 no module of that name
memm_find:
        stx .name + 1
        sty .name + 2
        php
        sei
        lda #$c0                ; the header page at the window: $60000 - $4000 = $5C000
        ldx #$45                ; (block 2, $4000-$5FFF)
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        lda #1
        sta memm_status
        ldx #3
-       lda MEMM_WINDOW,x
        cmp .signature,x
        bne .out
        dex
        bpl -
        lda MEMM_WINDOW + 4
        cmp #MEMM_VERSION
        bne .out
        inc memm_status         ; (2: no such module, until it is found)
        lda MEMM_WINDOW + 5
        beq .out
        sta .left
        lda #$10                ; the directory: sixteen bytes an entry, from $10
.next   sta .at
        tax
        ldy #0
-       lda MEMM_WINDOW,x
.name   cmp $ffff,y
        bne .differs
        inx
        iny
        cpy #8
        bne -
        lda MEMM_WINDOW,x       ; its first page, counted from $60000, to the
        clc                     ; map that shows it at the window:
        adc #$c0                ; ($60000 + 256 * page - $4000) / 256 = $5C0 + page
        sta memm_map_a
        lda MEMM_WINDOW + 1,x
        adc #$05
        and #$0f
        ora #$c0                ; (blocks 2 and 3, $4000-$7FFF)
        sta memm_map_x
        lda #0
        sta memm_status
        beq .out
.differs
        lda .at
        clc
        adc #16
        dec .left
        bne .next
.out    lda #MEMM_HOME_A
        ldx #MEMM_HOME_X
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        ldz #0
        plp
        lda memm_status
        cmp #1                  ; (carry set unless it is 0)
        rts
.signature
        !text "MEMM"
.left   !byte 0
.at     !byte 0

; memm_call: calls an entry of the module memm_find found.
;   in:   A = the entry's number; memm_reg_a, memm_reg_x, memm_reg_y = what
;         the module gets in A, X and Y
;   out:  memm_reg_a, memm_reg_x, memm_reg_y, memm_reg_p = what it returned
;         in A, X, Y and the flags; A, X, Y themselves are not kept
; Interrupts are off while the module shows at $4000-$7FFF, and so is
; whatever the program has there itself.
memm_call:
        sta .n
        asl
        clc
        adc .n
        clc
        adc #<MEMM_ENTRIES
        sta .jsr + 1
        lda #>MEMM_ENTRIES
        adc #0
        sta .jsr + 2
        php
        sei
        lda memm_map_a
        ldx memm_map_x
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        lda memm_reg_a
        ldx memm_reg_x
        ldy memm_reg_y
        ldz #0
.jsr    jsr $ffff
        sta memm_reg_a
        stx memm_reg_x
        sty memm_reg_y
        php
        pla
        sta memm_reg_p
        lda #MEMM_HOME_A
        ldx #MEMM_HOME_X
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        ldz #0
        plp
        rts
.n      !byte 0

memm_status     !byte 0
memm_map_a      !byte 0
memm_map_x      !byte 0
memm_reg_a      !byte 0
memm_reg_x      !byte 0
memm_reg_y      !byte 0
memm_reg_p      !byte 0
}

; mcpdemo.asm - a program that uses the M65-MCP with the SDK's library in
; extended memory: it calculates with the SDK's macros, as the SDK's
; scalar.asm does, and prints through MCPLIB.MEM instead of carrying
; sdklib.asm itself.
;
;   acme -f cbm -I .. -I ../../mcp/include -I ../../mcp/sdk -o mcpdemo.prg mcpdemo.asm

!cpu m65
!source "memm.inc"
!source "mcp.inc"
!source "sdk.inc"

CHROUT = $ffd2
L_INIT = 0                      ; MCPLIB's entries
L_TEXT = 1
L_CR   = 2
L_FREG = 3
L_SIGNED = 6

; the text at .addr, through MCPLIB
!macro lib_text .addr {
        lda #<.addr
        sta memm_reg_x
        lda #>.addr
        sta memm_reg_y
        lda #L_TEXT
        jsr memm_call
}

; the text, F.d as a decimal number, a new line
!macro lib_f .addr, .d {
        +lib_text .addr
        lda #.d
        sta memm_reg_x
        lda #L_FREG
        jsr memm_call
        lda #L_CR
        jsr memm_call
}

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
        ldx #0                  ; (no library: say so with the KERNAL itself)
-       lda t_nolib,x
        beq ++
        jsr CHROUT
        inx
        bne -
++      rts
+       lda #L_INIT             ; the SDK's pointers; is there an MCP?
        jsr memm_call
        lda memm_reg_p
        lsr                     ; (its carry)
        bcc +
        rts
+       +lib_text t_title

        +mcp_enter              ; (interrupts off, the SDK's base page)
        +f_reset
        +f_op MCP_FCONST, 0, MCPC_TWO   ; F0 = sqrt(2)
        +f_op MCP_FSQRT, 0, 0
        +f_load 1, c_radius             ; F1 = the area of a circle of radius 2.5
        +f_op MCP_FMUL, 1, 1
        +f_op MCP_FCONST, 2, MCPC_PI
        +f_op MCP_FMUL, 1, 2
        +f_op MCP_FMOVE, 7, 0           ; MINT = int(1000 x sqrt(2))
        +f_mem MCPM_FMUL, 7, c_1000
        +f_op MCP_FTOI, 0, 7
        +f_wait
        ldz #MCP_INT
        ldq [p_ctl]
        stq v_int
        +mcp_leave

        +lib_f t_sqrt, 0
        +lib_f t_area, 1
        +lib_text t_int
        lda #<v_int
        sta memm_reg_x
        lda #>v_int
        sta memm_reg_y
        lda #L_SIGNED
        jsr memm_call
        lda #L_CR
        jmp memm_call

name:     !text "MCPLIB  "
v_int:    !32 0
c_radius: !32 $40200000         ; 2.5
c_1000:   !32 $447a0000         ; 1000.0
t_nolib:  !text "NEEDS MCPLIB.MEM IN EXTENDED MEMORY (MEMM.SYS, CONFIG.SYS)", 13, 0
t_title:  !text "M65-MCP WITH ITS LIBRARY IN EXTENDED MEMORY", 13, 0
t_sqrt:   !text "SQRT(2)            = ", 0
t_area:   !text "AREA, RADIUS 2.5   = ", 0
t_int:    !text "INT(1000 SQRT(2))  = ", 0

        +memm_library

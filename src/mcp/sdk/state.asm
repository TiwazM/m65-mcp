; state.asm - M65-MCP SDK example 7 (MCP-4): the state memory.
; From MCP-4 on the result buffer is a memory of 128 KB that programs read
; as well as write, through four pointers, and a program can loop inside
; itself. Here: eight numbers are written into the memory through the
; window; one PRUN of one pass goes over them with a loop, adds them up and
; stores the sum so far beside each; two of those are loaded back.
;
;   acme -f cbm -I ../include -o state.prg state.asm    then LOAD and RUN
; Needs a core with MCP-4 (MVER 4): on an older one it says so and stops.

!cpu m65
!source "mcp.inc"
!source "sdk.inc"

P_SUM = 0                       ; the program's first entry
N     = 8

* = $2001
        !word +, 10             ; 10 SYS 8208
        !byte $9e
        !text "8208"
        !byte 0
+       !word 0

* = $2010
        jsr sdk_init
        bcc +
        rts
+       +print t_title
        +mcp_enter
        ldz #MCP_VER
        lda [p_ctl],z
        tax
        +mcp_leave
        cpx #4
        bcs +
        +print t_old
        rts

+       +mcp_enter
        +f_reset
        +p_load sum, sum_end - sum, P_SUM

        ; the numbers into the state memory's words 0 to 7: bytes written to
        ; the window ($FFDF800 on, VBANK's 2 KB: 0 here), while the unit is idle
        +f_wait
        lda #<MCP_VOUTWIN
        sta p_mem
        lda #>MCP_VOUTWIN
        sta p_mem+1
        ldx #0
        ldz #0
-       lda numbers,x
        sta [p_mem],z
        inx
        inz
        cpx #N * 4
        bne -

        ; P1 at the numbers, P2 at the eight words after them, C0 = 8
        +f_op MCP_FCONST, 0, MCPC_ZERO  ; F0 = the sum
        +f_mem MCPM_PSET, 1, c_p1       ; PSET: the pointers in the mask (1: P1) = 0
        +f_mem MCPM_PSET, 2, c_p2       ; (2: P2) = 8
        ldz #MCPW_PCNT * 2              ; PCNT C0, 8: the count is the s, t and fourth fields
        lda #$00
        sta [p_wide],z
        inz
        lda #N
        sta [p_wide],z
        +p_run P_SUM, 1
        +f_wait

        ; two of the sums back: EIN F2 and F3 from the words 2 and 7 after P2's start
        +f_mem MCPM_PSET, 1, c_p2       ; P1 = 8
        ldz #MCPW_EIN * 2               ; EIN F2, FP32 at word 2 from P1
        lda #$20
        sta [p_wide],z
        inz
        lda #$20
        sta [p_wide],z
        ldz #MCPW_EIN * 2               ; EIN F3, FP32 at word 7 from P1
        lda #$30
        sta [p_wide],z
        inz
        lda #$70
        sta [p_wide],z
        +f_wait
        ldz #$14                        ; P2 as the program left it ($FFDF014: its low byte)
        lda [p_vtx],z
        sta v_p2
        +mcp_leave

        +print_f t_sum, 0
        +print_f t_three, 2
        +print_f t_all, 3
        +print t_p2
        lda v_p2
        sta sdk_num
        lda #0
        sta sdk_num+1
        sta sdk_num+2
        sta sdk_num+3
        lda #1
        jsr print_u32
        jmp print_cr

; ---- the program, in the stream's format: a wide form is $90, the op,
; (d << 4) | s, (t << 4) | the fourth field. EIN's and EOUT's fourth field:
; the pointer less one, and the format times four (0: FP32)

sum:
        !byte $90, MCPW_EIN, $10, $00   ; EIN   F1, P1        the next number
        !byte MCP_FADD, $01             ; FADD  F0, F1
        !byte $90, MCPW_EOUT, $00, $01  ; EOUT  F0, P2        the sum so far, beside it
        !byte $80 + MCPM_PSET, $30      ; PSET  P1 P2, +1     both a word on
        !32 MCP_PSET_REL + 1
        !byte $90, MCPW_PLOOP, P_SUM >> 8, P_SUM & 255      ; PLOOP C0, the first entry
        !byte MCP_PEND, 0
sum_end:

numbers:   !32 $3f800000, $40000000, $40400000, $40800000     ; 1.0 to 4.0
           !32 $40a00000, $40c00000, $40e00000, $41000000     ; 5.0 to 8.0
c_p1:      !32 0
c_p2:      !32 N
v_p2:      !byte 0
t_title:  !text 147, "M65-MCP SDK: THE STATE MEMORY", 13, 0
t_old:    !text "THIS CORE'S MCP IS OLDER THAN MCP-4", 13, 0
t_sum:    !text "1 TO 8 ADDED UP      = ", 0
t_three:  !text "  AFTER THREE        = ", 0
t_all:    !text "  AFTER ALL, STORED  = ", 0
t_p2:     !text "P2 AFTER THE LOOP    = ", 0

!source "sdklib.asm"

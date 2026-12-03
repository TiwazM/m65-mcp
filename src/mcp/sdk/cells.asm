; cells.asm - M65-MCP SDK example 8 (MCP-4's cell unit): grains that fall.
; The cell unit steps a grid of cells in the state memory by a table of
; rules that the program loads. Here: two materials, nothing (0) and sand
; (1), on 8 x 8 cells; the one rule is that sand falls into nothing below
; it. Three grains are put in with COUT, each with a number of its own in
; its upper five bits; one CSTEP steps the grid twelve times; CIN reads
; back where the grains are, and that each still has its number.
;
;   acme -f cbm -I ../include -o cells.prg cells.asm    then LOAD and RUN
; Needs a core with the cell unit: on another it says so and stops.

!cpu m65
!source "mcp.inc"
!source "sdk.inc"

; a wide form with its fourth field: .op d, s, and (t << 4) | u. Changes A, Z
!macro cell .op, .d, .s, .tu {
        ldz #.op * 2
        lda #(.d << 4) | .s
        sta [p_wide],z
        inz
        lda #.tu
        sta [p_wide],z
}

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
        +f_reset                        ; (the region, P1-P4 and VBANK as MRESET leaves them)
        ldz #MCP_CREGS                  ; CWORDS reads 40 after it where there is a cell unit
        lda [p_vtx],z
        tax
        +mcp_leave
        cpx #40
        beq +
        +print t_none
        rts

+       +mcp_enter
        ; the two materials' records ($FFDF040 on, four bytes each): all 0, so
        ; a grain's five bits are only carried
        ldz #MCP_CRECORDS
        lda #0
-       sta [p_vtx],z
        inz
        cpz #MCP_CRECORDS + 8
        bne -

        ; the table. It is not cleared when the core starts, so every entry
        ; the grid can address is written: 16 blocks of two materials, twice
        ; (the three more bits are all the cut here: 0 or 7). An entry's
        ; place into CTPTR, then its four bytes to CTDATA
        ldx #0
--      ldz #MCP_CTPTR
        lda rules,x
        sta [p_vtx],z
        inx
        inz
        lda rules,x
        sta [p_vtx],z
        inx
        ldz #MCP_CTDATA
        ldy #4
-       lda rules,x
        sta [p_vtx],z                   ; (CTDATA's four addresses are one port)
        inx
        dey
        bne -
        cpx #32 * 6
        bne --

        ; the region: 8 lines of 8 cells, one after the other; CSTEP will be
        ; told to take it at P1, which is the memory's first word
        +cell MCPW_CSET, MCPC_WORDS, 0, 2       ; two words a line: 8 cells
        +cell MCPW_CSET, MCPC_PAIRS, 0, 4       ; four pairs of lines
        +cell MCPW_CSET, MCPC_STRIDE, 0, 2      ; a line starts two words after the last
        +cell MCPW_CSET, MCPC_SEL, 0, $2a       ; the address's three more bits: the cut

        ; the grid emptied: 64 bytes through the window, while the unit is idle
        +f_wait
        lda #<MCP_VOUTWIN
        sta p_mem
        lda #>MCP_VOUTWIN
        sta p_mem+1
        ldz #0
        lda #0
-       sta [p_mem],z
        inz
        cpz #64
        bne -

        ; three grains. COUT Fd, Ps, Ft: the cell int(Ft) bytes from P1 = Fd,
        ; the whole byte (the fourth field 1): sand, and 5, 9 and 21 above it
        +f_load_n 1, 6, grains
        +cell MCPW_COUT, 1, 1, $21      ; column 2, line 0
        +cell MCPW_COUT, 3, 1, $41      ; column 2, line 1
        +cell MCPW_COUT, 5, 1, $61      ; column 5, line 0

        ; twelve steps, the first with cut 0, then the two cuts in turn
        +cell MCPW_CSTEP, 1, 0, 12
        +f_wait
        ldz #MCP_CCHANGED               ; the blocks those steps changed
        lda [p_vtx],z
        sta v_changed

        ; where the grains are now. CIN's fourth field: 2 the five bits, 0 the material
        +f_load_n 7, 4, places
        +cell MCPW_CIN, 11, 1, $72      ; column 2's last line
        +cell MCPW_CIN, 12, 1, $82      ; the line above it
        +cell MCPW_CIN, 13, 1, $92      ; column 5's last line
        +cell MCPW_CIN, 14, 1, $a0      ; where the first grain started
        +cell MCPW_CSTEP, 1, 0, 2       ; two steps more: nothing moves
        +f_wait
        ldz #MCP_CCHANGED
        lda [p_vtx],z
        sta v_more
        +mcp_leave

        +print t_changed
        lda v_changed
        jsr number
        +print_f t_low, 11
        +print_f t_on, 12
        +print_f t_other, 13
        +print_f t_start, 14
        +print t_more
        lda v_more

number: sta sdk_num
        lda #0
        sta sdk_num+1
        sta sdk_num+2
        sta sdk_num+3
        lda #1
        jsr print_u32
        jmp print_cr

; ---- the rules: for each cut (0, 1) and each block of two materials, the
; entry's place and the entry. a and b are a block's cells in its first
; line, c and d the same two in its second. Sand in a falls into nothing in
; c, and b into d the same way; the order (the entry's bits 12-16) takes
; the five bits along: 14 a and c change places, 5 b and d, 16 both.
rules:
!for .cut, 0, 1 {
  !for .i, 0, 15 {
        !set .a = .i & 1
        !set .b = (.i >> 1) & 1
        !set .c = (.i >> 2) & 1
        !set .d = (.i >> 3) & 1
        !set .fa = .a & (1 - .c)
        !set .fb = .b & (1 - .d)
        !word .a | (.b << 3) | (.c << 6) | (.d << 9) | (.cut * $7000)
        !32 (.a - .fa) | ((.b - .fb) << 3) | ((.c + .fa) << 6) | ((.d + .fb) << 9) | ((.fa * 14 + .fb * 5 - .fa * .fb * 3) << 12)
  }
}

grains:    !32 $42240000, $40000000     ; 41 = sand + 5 * 8, at byte 2
           !32 $42920000, $41200000     ; 73 = sand + 9 * 8, at byte 10
           !32 $43290000, $40a00000     ; 169 = sand + 21 * 8, at byte 5
places:    !32 $42680000, $42480000     ; 58, 50: column 2's lines 7 and 6
           !32 $42740000, $40000000     ; 61: column 5's line 7; 2
v_changed: !byte 0
v_more:    !byte 0
t_title:   !text 147, "M65-MCP SDK: THE CELL UNIT", 13, 0
t_none:    !text "THIS CORE'S MCP HAS NO CELL UNIT", 13, 0
t_changed: !text "BLOCKS CHANGED, 12 STEPS = ", 0
t_low:     !text "LOWEST GRAIN'S FIVE BITS = ", 0
t_on:      !text "  THE ONE ON IT          = ", 0
t_other:   !text "  THE ONE IN COLUMN 5    = ", 0
t_start:   !text "WHERE A GRAIN STARTED    = ", 0
t_more:    !text "CHANGED BY 2 STEPS MORE  = ", 0

!source "sdklib.asm"

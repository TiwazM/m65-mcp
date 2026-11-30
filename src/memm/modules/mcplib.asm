; mcplib.asm - MCPLIB.MEM, the M65-MCP SDK's library as a MEMM module: the
; SDK's pointers, and printing a register, a vector or a number through the
; KERNAL. It is src/mcp/sdk/sdklib.asm behind a jump table, so a program
; that uses the MCP need not carry those routines itself.
;
;   acme -f cbm -I .. -I ../../mcp/include -I ../../mcp/sdk -o mcplib.mem mcplib.asm
;
; The entries (memm.inc's memm_call; A, X, Y are memm_reg_a, _x, _y):
;   0  init       the SDK's pointers into its base page ($1600); carry set
;                 in memm_reg_p, and a message, if the core has no MCP
;   1  text       the zero-terminated text at X (low), Y (high)
;   2  new line
;   3  register   F(X) as a decimal number, six places
;   4  vector     V(X)'s first A components: (x, y, z)
;   5  unsigned   the 32-bit number at X (low), Y (high), A digits at least
;   6  signed     the signed 32-bit number at X (low), Y (high)
;   7  hex        A as two hex digits
; A text or a number the program hands over must be outside $4000-$7FFF.

!cpu m65
!source "memm.inc"
!source "mcp.inc"
!source "sdk.inc"

* = MEMM_WINDOW
        +memm_module "MCPLIB  ", 1, 8, mcplib_end
        jmp sdk_init
        jmp e_text
        jmp print_cr
        jmp print_freg
        jmp print_vec
        jmp e_unsigned
        jmp e_signed
        jmp print_hex

e_text: txa                     ; (print_str wants the address in A, X)
        pha
        tya
        tax
        pla
        jmp print_str

e_unsigned:
        jsr number
        jmp print_u32

e_signed:
        jsr number
        jmp print_s32

; the number at X, Y to sdk_num; A is kept
number: stx .from + 1
        sty .from + 2
        ldx #3
.from   ldy $ffff,x
        sty sdk_num,x
        dex
        bpl .from
        rts

!source "sdklib.asm"
mcplib_end:

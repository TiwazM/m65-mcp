; loader - the HUMBUG demo's table of rules into the M65-MCP's cell unit:
; 131,072 bytes from $40000-$5FFFF to CTDATA by DMA, its address held, with
; CTPTR at 0 first. The disk's loader calls it (SYS $1600) between loading
; the table and loading what goes to the same memory afterwards. With
; -DSTUB=1 it is a program to RUN instead, which writes $A5 to $0341 when
; it is done (run.py, on a board).
;
;   acme -f cbm -I ../../include -o out/humbug.tld loader.asm

!cpu m65
!source "mcp.inc"
TABLE = $40000

!ifdef STUB {
* = $2001
        !word +, 2026
        !byte $9e
        !text "8208"        ; SYS $2010
        !byte 0
+       !word 0
* = $2010
} else {
* = $1600
}
        lda #0
        sta $d702           ; the list's bank
        sta $d704           ; its megabyte
        lda #>list
        sta $d701
        lda #<list
        sta $d705           ; an enhanced list
!ifdef STUB {
        lda #$a5
        sta $0341
}
        rts

!macro job .n, .src, .dst, .hold, .cmd {
        !byte $0b, $80, .src >> 20, $81, .dst >> 20, $00
        !byte .cmd
        !word .n
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word .dst & $ffff
        !byte (.dst >> 16) & 15
        !byte .hold
        !word 0
}
list:   +job 2, zero, MCP + MCP_CTPTR, 0, $04
        +job $8000, TABLE, MCP + MCP_CTDATA, 8, $04
        +job $8000, TABLE + $8000, MCP + MCP_CTDATA, 8, $04
        +job $8000, TABLE + $10000, MCP + MCP_CTDATA, 8, $04
        +job $8000, TABLE + $18000, MCP + MCP_CTDATA, 8, $00
zero:   !word 0

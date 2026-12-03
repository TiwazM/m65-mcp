; cells - the M65-MCP's cell unit on the MEGA65: sand, water, oil, wood,
; fire and smoke on 160 x 100 cells in the MCP's state memory, stepped by
; CSTEP from a table of 32,768 rules (src/mcp/MCP4.md, "Stage 3"). cells.py
; has the data and the same run on the host; run.py builds and runs it.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/cells.prg cells.asm
;
; A frame, from the bottom border:
;   the input moves the brush and chooses its material; the scene's own
;     doings (sand pours for a while, a spark in the oil) and the brush's
;     cells are written through the MCP's window
;   CSTEP: two steps of the grid, a cut each
;   the grid comes to the screen: it is in the state memory by columns, a
;     byte a cell, and a cell's byte is its colour; a DMA job is a column of
;     pixels (each cell twice down, each column of cells twice across), into
;     the frame buffer that is not shown
;   the brush's frame is drawn there, and at the next bottom border that
;     buffer is the one shown
;
; The joystick in port 2 or the cursor keys move the brush; fire or SPACE
; paints three cells square. 1 to 8 choose what: nothing, stone, sand,
; water, oil, wood, fire, smoke. R starts the scene again. Left alone for
; ten seconds the demo plays by itself. ESC or RUN/STOP leaves it, for
; BASIC 65.
; The table of rules is loaded to $40000-$5FFFF by the disk's loader and
; goes from there to the cell unit (CTDATA) by DMA; the frame buffers are
; $60000 and $70000, the 512 KB core's extended memory.
;   $0345-$0346  frames done
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $035A-$035B  the last frame's work in ticks of CIA 2's clock (from the
;                bottom border to the frame buffer drawn); $035C-$035D the
;                longest so far (write 0 to start again)
;   $0360-$0361  not 0: stop when this many frames are done (the grid, its
;                20,480 bytes, is then at $40000 and $0362 is 1; write
;                $0362 = 0 to go on)
;   $0363        bit 7 set: bits 0-4 are the input (up, down, left, right,
;                fire) instead of the joystick's and the keys'
;   $0364        not 0: this material (1-8, as the keys) is chosen, once
;   $0365-$0367  the brush: its column, its row, its material
;   $0368-$0369  the blocks the last CSTEP changed

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "cells.inc"

FB0     = $60000            ; the frame buffers: the extended memory
FB1     = $70000
TABLE   = $40000            ; the table of rules, as loaded: 131,072 bytes
DUMP    = $40000            ; where a stop puts the grid (the table is in the unit by then)
SCR0    = $c000
SCR1    = $c800
STATS   = $0340
LAST    = $035a
WORST   = $035c
STOPAT  = $0360
STOPPED = $0362
TESTJOY = $0363
TESTMAT = $0364
BRUSHAT = $0365
CHANGED = $0368
CHROUT  = $ffd2
J_FIRE  = $10

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the MCP itself: its vertex page, its cell page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form
ptr     = $12               ; (4) a byte of the window, or a pixel
t0      = $28               ; (4) scratch
frames  = $2c               ; (2) frames done
sframe  = $2e               ; (2) frames of this scene
joy     = $30               ; this frame's input
idle    = $32               ; (2) frames since the last input
script_at = $34
script_left = $35
bx      = $36               ; the brush: its middle cell
by      = $37
mat     = $38               ; its material, 0-7
reset_req = $39             ; the scene starts again
drawn   = $3a               ; the frame buffer drawn into: 0 or 1
cx      = $3b               ; a cell: its column,
cy      = $3c               ;   its row
p       = $3d               ; (2) a job of the picture's list
px      = $40               ; (2) a pixel: its column,
py      = $42               ;   its row
cv      = $43               ; a cell's byte

!macro wide .op, .b1, .b2 {         ; a wide form: its two bytes
        ldz #.op * 2
        lda #.b1
        sta [wide],z
        inz
        lda #.b2
        sta [wide],z
}
!macro border {                     ; the bottom border's first line
-       lda $d012
        cmp #251
        bne -
}

* = $2001
        !word +, 2026
        !byte $9e
        !text "8208"        ; SYS $2010
        !byte 0
+       !word 0

* = $2010
start:
        ; is this the machine for it? (still under BASIC 65: four bytes of
        ; its base page borrowed, interrupts off)
        sei
        ldx #3
-       lda $fb,x
        sta zsave,x
        dex
        bpl -
        +mcp_ptr $fb, $0007ffff     ; RAM at the end of the extended memory?
        ldz #0
        lda [$fb],z
        tay
        lda #$55
        sta [$fb],z
        lda [$fb],z
        cmp #$55
        bne no_ram
        lda #$aa
        sta [$fb],z
        lda [$fb],z
        cmp #$aa
        bne no_ram
        tya
        sta [$fb],z
        +mcp_ptr $fb, MCP_CTRLPAGE  ; an MCP, and MCP-4?
        ldz #MCP_ID
        lda [$fb],z
        cmp #$4d
        bne no_mcp
        ldz #MCP_VER
        lda [$fb],z
        cmp #4
        bcc old
        ldz #MCP_RESET              ; and its cell unit? After MRESET CSET's first register reads
        sta [$fb],z                 ;   back as 40 (words a line) at $030; a unit without it reads 0
        +mcp_ptr $fb, MCP
        ldz #$30
        lda [$fb],z
        cmp #40
        beq go
        ldx #<t_nocell
        ldy #>t_nocell
        bra fail
old:    ldx #<t_old
        ldy #>t_old
        bra fail
no_mcp: ldx #<t_nomcp
        ldy #>t_nomcp
        bra fail
no_ram: ldx #<t_noram
        ldy #>t_noram
fail:   stx msg+1
        sty msg+2
        ldx #3
-       lda zsave,x
        sta $fb,x
        dex
        bpl -
        ldz #0
        cli
        ldx #0
msg:    lda $ffff,x
        beq +
        jsr CHROUT
        inx
        bne msg
+       rts

go:
        +show_remember
        +show_machine
        ldx #$4f                    ; this page's bytes: 0
        lda #0
-       sta STATS,x
        dex
        bpl -
        sta frames
        sta frames+1
        sta script_at
        sta drawn
        lda SCRIPT
        sta script_left
        lda #<IDLE                  ; it plays by itself from the start
        sta idle
        lda #>IDLE
        sta idle+1
        lda #START_X
        sta bx
        lda #START_Y
        sta by
        lda #START_MAT
        sta mat
        lda #1
        sta reset_req
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0      ; (shown: FB0)
        +show_palette palette
        lda #$7f                    ; the clock: CIA 2, both latches $FFFF, B counts A's underflows
        sta $dd0d
        lda #0
        sta $dd0e
        sta $dd0f
        lda #$ff
        sta $dd04
        sta $dd05
        sta $dd06
        sta $dd07
        lda #$51
        sta $dd0f
        lda #$11
        sta $dd0e
        lda #$ff                    ; the joystick in port 2: CIA 1's port A, read
        sta $dc00
        sta $d610                   ; (a key waiting: dropped)

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr vpage, MCP
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr mptr, MCP_MEMFORM
        lda #$0f                    ; (a byte of the window: $FFDF800 and on)
        sta ptr+3
        lda #$fd
        sta ptr+2
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET: the generator as it starts, CTPTR 0
        +dma dma_table              ; the table of rules into CTDATA: 131,072 bytes
        ldz #MCP_CRECORDS           ; the materials' records
        ldx #0
-       lda records,x
        sta [vpage],z
        inz
        inx
        cpx #32
        bne -
        lda #<(MCP_MEMFORM + MCPM_PSET * 64 + 4 * 4)         ; P3 = the grid's first word
        sta mptr
        lda #>(MCP_MEMFORM + MCPM_PSET * 64 + 4 * 4)
        sta mptr+1
        ldq c_grid
        stq [mptr]
        +wide MCPW_CSET, (MCPC_WORDS << 4) | (CWORDS >> 8), CWORDS & 255
        +wide MCPW_CSET, (MCPC_PAIRS << 4) | (CPAIRS >> 8), CPAIRS & 255
        +wide MCPW_CSET, (MCPC_STRIDE << 4) | (CSTRIDE >> 8), CSTRIDE & 255
        +wide MCPW_CSET, (MCPC_SEL << 4), $10                 ; a coin, a coin, a rare bit
        +wide MCPW_CSET, (MCPC_RATE << 4) | (CRATE >> 8), CRATE & 255
        +mcp_wait ctrl
        +border

; --------------------------------------------------------------- a frame
frame_loop:
        jsr read_clock
        stx t0
        sty t0+1
        lda reset_req               ; the scene (again): the grid as it starts
        beq +
        +dma dma_scene
        lda #0
        sta reset_req
        sta sframe
        sta sframe+1
+       jsr input                   ; joy; the brush moved, its material chosen
        lda sframe+1                ; the scene's own: sand pours for a while,
        cmp #>TAP_END
        bcc .tap
        bne +
        lda sframe
        cmp #<TAP_END
        bcs +
.tap    ldy #0
-       lda TAPS,y
        sta cx
        lda TAPS+1,y
        sta cy
        lda #SAND
        jsr put
        iny
        iny
        cpy #2 * NTAP
        bne -
+       lda sframe+1                ;   and then a spark
        cmp #>SPARK_AT
        bne +
        lda sframe
        cmp #<SPARK_AT
        bne +
        ldy #0
-       lda SPARKS,y
        sta cx
        lda SPARKS+1,y
        sta cy
        lda #FIRE
        jsr put
        iny
        iny
        cpy #2 * NSPARK
        bne -
+       lda joy                     ; the brush: three cells square of its material
        and #J_FIRE
        beq ++
        lda bx
        dec
        sta cx
--      lda by
        dec
        sta cy
-       lda mat
        jsr put
        inc cy
        lda by
        inc
        cmp cy
        bcs -
        inc cx
        lda bx
        inc
        cmp cx
        bcs --
++
        +wide MCPW_CSTEP, $30, 2    ; two steps of P3's region, the first with cut 0
        +mcp_wait ctrl
        ldz #MCP_STATUS             ; did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        ldz #MCP_CCHANGED
        lda [vpage],z
        sta CHANGED
        inz
        lda [vpage],z
        sta CHANGED+1

        jsr picture                 ; the grid into the frame buffer not shown, and the brush's frame
        jsr frame_marks
        jsr read_clock              ; the frame's work: the longest so far?
        stx t0+2
        sty t0+3
        sec
        lda t0
        sbc t0+2
        sta LAST
        lda t0+1
        sbc t0+3
        sta LAST+1
        cmp WORST+1
        bcc ++
        bne +
        lda LAST
        cmp WORST
        bcc ++
+       lda LAST
        sta WORST
        lda LAST+1
        sta WORST+1
++      lda bx
        sta BRUSHAT
        lda by
        sta BRUSHAT+1
        lda mat
        sta BRUSHAT+2
        inw sframe
        inw frames
        lda frames
        sta STATS+5
        lda frames+1
        sta STATS+6

        lda STOPAT                  ; a stop asked for at this frame?
        ora STOPAT+1
        beq +
        lda frames
        cmp STOPAT
        bne +
        lda frames+1
        cmp STOPAT+1
        bne +
        +dma dma_dump               ; the grid for a look at it
        lda #1
        sta STOPPED
-       lda STOPPED
        bne -
+
        +border
        lda drawn                   ; the buffer just drawn is shown; the other is next
        bne +
        +show_scrnptr SCR0
        lda #1
        sta drawn
        jmp frame_loop
+       +show_scrnptr SCR1
        lda #0
        sta drawn
        jmp frame_loop

; the cell at column cx, row cy = material A as the brush leaves it: its
; byte from the table, with a grain from the place and the frame where the
; material has one. Through the window (the unit is idle). Keeps Y
put:    tax
        lda BRUSH_FIX,x
        sta cv
        lda BRUSH_GRAIN,x
        beq +
        lda cy
        asl
        clc
        adc cx
        clc
        adc frames
        and #3
        asl
        asl
        asl
        ora cv
        sta cv
+       lda cx                      ; the window's 2 KB: 16 columns
        lsr
        lsr
        lsr
        lsr
        ldz #$0e
        sta [vpage],z               ; VBANK
        lda cx                      ; the byte: (cx & 15) * 128 + cy
        and #1
        lsr
        ror
        ora cy
        sta ptr
        lda cx
        and #15
        lsr
        clc
        adc #$f8
        sta ptr+1
        ldz #0
        lda cv
        sta [ptr],z
        rts

; the grid to the frame buffer that is not shown: the jobs' destinations
; are the first buffer's; for the second their bank is written into each
picture:
        lda #<(dma_pic + JOB)       ; (a bank's first job sets VBANK: not one of them)
        sta p
        lda #>(dma_pic + JOB)
        sta p+1
        lda drawn
        clc
        adc #^FB0
        sta t0+2
        ldx #BANKS
--      ldz #32
-       ldy #22
        lda t0+2
        sta (p),y
        clc
        lda p
        adc #JOB
        sta p
        bcc +
        inc p+1
+       dez
        bne -
        clc
        lda p
        adc #JOB
        sta p
        bcc +
        inc p+1
+       dex
        bne --
        +dma dma_pic
        rts

; the brush's frame: twelve pixels round its nine cells, in its material's
; colour, into the frame buffer drawn
frame_marks:
        ldx mat
        lda CURSOR_COL,x
        sta cv
        ldy #0
-       lda bx                      ; the pixel: 2 * bx + its place's column, 2 * by + its row
        asl
        sta px
        lda #0
        rol
        sta px+1
        clc
        lda FRAME_DX,y
        bpl +
        dec px+1
+       adc px
        sta px
        bcc +
        inc px+1
+       lda by
        asl
        clc
        adc FRAME_DY,y
        sta py
        phy
        jsr plot
        ply
        iny
        cpy #12
        bne -
        rts

; the pixel at (px, py) of the frame buffer drawn = cv:
; FB + (px >> 3) * 1600 + py * 8 + (px & 7)
plot:   lda px+1                    ; px >> 3: 0 to 39
        lsr
        lda px
        ror
        lsr
        lsr
        asl
        tax
        lda py                      ; py * 8
        sta ptr
        lda #0
        asl ptr
        rol
        asl ptr
        rol
        asl ptr
        rol
        sta ptr+1
        lda px
        and #7
        ora ptr
        sta ptr
        clc
        lda ptr
        adc COLBASE,x
        sta ptr
        lda ptr+1
        adc COLBASE+1,x
        sta ptr+1
        lda ptr+2                   ; (ptr is the window's pointer too: its upper half put back)
        pha
        lda ptr+3
        pha
        lda drawn
        clc
        adc #^FB0
        sta ptr+2
        lda #0
        sta ptr+3
        ldz #0
        lda cv
        sta [ptr],z
        pla
        sta ptr+3
        pla
        sta ptr+2
        rts

; ------------------------------------------------------------ the input

; joy = this frame's input (bits 0-3 up, down, left, right; 4 fire): a key,
; the joystick, the cursor keys; or what $0363 says; or, left alone for
; IDLE frames, the script's (whose bits 5-7 choose a material). The brush
; moves. ESC leaves
input:
        lda #0
        sta joy
        ldy #8                      ; the keys typed since the last frame
-       lda $d610
        beq .typed
        sta $d610
        +show_is_quit
        bne +
        jmp leave
+       cmp #$20
        bne +
        lda #J_FIRE
        tsb joy
        bra .next
+       cmp #$52                    ; R: the scene again
        beq .again
        cmp #$72
        bne +
.again  lda #1
        sta reset_req
        bra .hand
+       cmp #$31                    ; 1 to 8: the material
        bcc .next
        cmp #$39
        bcs .next
        sec
        sbc #$31
        sta mat
.hand   lda #0
        sta idle
        sta idle+1
.next   dey
        bne -
.typed  lda TESTMAT
        beq +
        dec
        and #7
        sta mat
        lda #0
        sta TESTMAT
+       lda TESTJOY
        bpl +
        and #$1f
        sta joy
        jmp .real
+       lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        and #$1f
        tsb joy
        lda #0                      ; the keys: column 0 has cursor right (row 2) and down (7),
        sta $d614
        lda $d613
        eor #$ff
        sta t0+2
        and #$04
        beq +
        lda #$08
        tsb joy
+       lda t0+2
        and #$80
        beq +
        lda #$02
        tsb joy
+       lda $d60f                   ;   $D60F cursor left (bit 0) and up (bit 1), which the matrix
        and #$03                    ;   shows as right and down with a shift
        beq +
        pha
        lda #$0a
        trb joy
        pla
        lsr
        bcc ++
        pha
        lda #$04
        tsb joy
        pla
++      lsr
        bcc +
        lda #$01
        tsb joy
+       lda joy
        beq .none
.real   lda #0                      ; someone is at it
        sta idle
        sta idle+1
        bra .have
.none   lda idle+1
        cmp #>IDLE
        bcc +
        bne .script
        lda idle
        cmp #<IDLE
        bcs .script
+       inw idle
        bra .have
.script ldy script_at               ; (frames, input), over and over; at the end the scene again
        lda SCRIPT+1,y
        sta joy
        dec script_left
        bne +
        iny
        iny
        lda SCRIPT,y
        bne ++
        ldy #0
        lda #1
        sta reset_req
        lda SCRIPT
++      sta script_left
        sty script_at
+       lda joy                     ; its bits 5-7: a material
        lsr
        lsr
        lsr
        lsr
        lsr
        beq +
        sta mat
+       lda joy
        and #$1f
        sta joy
.have   lda joy
        and #$08                    ; the brush: right,
        beq +
        lda bx
        cmp #X1
        bcs +
        inc bx
+       lda joy
        and #$04                    ;   left,
        beq +
        lda bx
        cmp #X0 + 1
        bcc +
        dec bx
+       lda joy
        and #$02                    ;   down,
        beq +
        lda by
        cmp #Y1
        bcs +
        inc by
+       lda joy
        and #$01                    ;   up
        beq +
        lda by
        cmp #Y0 + 1
        bcc +
        dec by
+       rts

leave:  +show_leave

; the CIA's clock (timer A, counting down) into X (low) and Y (high)
read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; ------------------------------------------------------------------ data

zsave:  !fill 4
t_noram:  !text "CELLS NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "CELLS NEEDS THE M65-MCP.", 13, 0
t_old:    !text "CELLS NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0
t_nocell: !text "CELLS NEEDS MCP-4'S CELL UNIT: THIS CORE HAS NONE.", 13, 0

c_grid: !32 GRIDW
BRUSH_FIX:   +brush_fix
BRUSH_GRAIN: +brush_grain
CURSOR_COL:  +cursor_col
TAPS:        +tap_cells
SPARKS:      +spark_cells
FRAME_DX: !byte -3, 4, -3, 4, -2, 3, -2, 3, -3, 4, -3, 4
FRAME_DY: !byte -3, -3, 4, 4, -3, -3, 4, 4, -2, -2, 3, 3
COLBASE:
!for .c, 0, 39 {
        !word .c * 1600
}
banks:
!for .b, 0, BANKS - 1 {
        !byte .b
}

; a job: .n bytes from .src (a 28-bit address), which moves on by .sint +
; .sfrac / 256 a byte, to .dst, which moves on by .dint
!macro job .n, .src, .sfrac, .sint, .dst, .dint, .hold, .cmd {
        !byte $0b, $80, .src >> 20, $81, .dst >> 20, $82, .sfrac, $83, .sint, $84, $00, $85, .dint, $00
        !byte .cmd
        !word .n
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word .dst & $ffff
        !byte (.dst >> 16) & 15
        !byte .hold
        !word 0
}
!macro vbank .b, .cmd {             ; the window shows the state memory's .b-th 2 KB
        +job 1, banks + .b, 0, 1, MCP + $0e, 1, 0, .cmd
}

dma_table:                          ; the table of rules: CTDATA, its address held
        +job $8000, TABLE, 0, 1, MCP + MCP_CTDATA, 1, 8, $04
        +job $8000, TABLE + $8000, 0, 1, MCP + MCP_CTDATA, 1, 8, $04
        +job $8000, TABLE + $10000, 0, 1, MCP + MCP_CTDATA, 1, 8, $04
        +job $8000, TABLE + $18000, 0, 1, MCP + MCP_CTDATA, 1, 8, $00

dma_scene:                          ; the grid as it starts, through the window
!for .b, 0, BANKS - 1 {
        +vbank .b, $04
        !if .b = BANKS - 1 {
                +job 2048, grid + .b * 2048, 0, 1, MCP + $800, 1, 0, $00
        } else {
                +job 2048, grid + .b * 2048, 0, 1, MCP + $800, 1, 0, $04
        }
}

dma_dump:                           ; the grid out, for a look at it
!for .b, 0, BANKS - 1 {
        +vbank .b, $04
        !if .b = BANKS - 1 {
                +job 2048, MCP + $800, 0, 1, DUMP + .b * 2048, 1, 0, $00
        } else {
                +job 2048, MCP + $800, 0, 1, DUMP + .b * 2048, 1, 0, $04
        }
}

; the picture: a job is a column of pixels (cells_dma.inc)
!macro picbank .b {
        +vbank .b, $04
}
!macro picjob .src, .dst, .cmd {
        +job 200, MCP + $800 + .src, $80, 0, FB0 + .dst, 8, 0, .cmd
}
dma_pic:
!source "cells_dma.inc"

        +show_data
SCRIPT:   !binary "cells_script.bin"
records:  !binary "cells_recs.bin"
palette:  !binary "cells_pal.bin"
grid:     !binary "cells_grid.bin"
!if * > SCR0 {
        !error "the program runs into the screen RAM"
}

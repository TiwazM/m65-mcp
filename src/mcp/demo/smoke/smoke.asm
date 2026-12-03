; smoke - MCP-4's second program on the MEGA65: smoke on a grid of numbers,
; 64 x 64 cells of four FP32 in the M65-MCP's state memory (Stam's "stable
; fluids": src/mcp/mcp4/smoke.py's passes, each one PRUN with loops).
; smoke.py has the programs and the same run on the host; run.py builds and
; runs it.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/smoke.prg smoke.asm
;
; A step, from the bottom border:
;   the input moves the source; its block of cells gets a velocity and smoke
;     (the src program), and the advection is queued behind it
;   while the MCP does that, the DMA brings the last step's picture to the
;     screen: it is in the buffer the advection is now writing, 46 rows of
;     cells from where that starts (at 32 x 32: in a place of its own)
;   the divergence and the Jacobi sweeps are queued, and when the queue has
;     room again the pressure's slope and the picture (the tall program,
;     into the buffer that is dead by then)
;   the CPU waits for the unit, then for the next bottom border: at 64 x 64
;     that is the second one after the step began
; The queue holds 16 commands and a step is 42: before each group the CPU
; waits until the group fits (MQLEN). With $0364 not 0 it waits for the
; unit after every pass instead, and the marks time the passes.
;
; The joystick in port 2, the cursor keys or W A S D move the source; fire
; or SPACE is a puff. Left alone for ten seconds the demo plays by itself.
; ESC or RUN/STOP leaves it, for BASIC 65.
; The frame buffer is in the 512 KB core's extended memory, $60000; the
; screen around the picture is loaded to $70000.
;   $0345-$0346  steps done
;   $0347        the MCP's complaints so far: MSTATUS bits 2 (a command
;                dropped), 3 (a bad opcode), 5 (a program aborted); 0: none
;   $0348-$0359  CIA 2's timer A at nine places of the last step (+mark):
;                0 the bottom border, 1 the source and the advection queued,
;                2 the picture on the screen, 3 the advection done, 4 the
;                divergence, 5 the sweeps, 6 the slope, 7 the picture made
;                (the unit idle), 8 the next bottom border. (3 to 6 are
;                when their commands were queued, unless $0364 is set)
;   $035A-$035B  the last step's work, marks 0 to 7, in ticks of the CIA's
;                clock; $035C-$035D the longest so far (write 0 to start
;                again); $035E-$035F the longest step from border to border
;                (likewise)
;   $0360-$0361  not 0: stop when this many steps are done (the state
;                memory, all 128 KB, is then at $40000 and $0362 is 1;
;                write $0362 = 0 to go on)
;   $0363        bit 7 set: bits 0-4 are the input (up, down, left, right,
;                fire) instead of the joystick's and the keys'
;   $0364        not 0: the CPU waits for the unit after every pass
;   $0365-$0366  the source: its top left cell's column and row
;   $0368-$036B  CIA 2's timer A and B when the last step began
;   $036C-$036D  the ticks the clearing of the state memory took at the
;                start; $036E-$036F those of the last stop's copy of it
;   $0370-$038F  the ticks between each two of the marks 0 to 8, added up
;                over all steps (eight sums of 32 bits)

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "smoke.inc"

FB      = $60000            ; the frame buffer: the extended memory
BG      = $70000            ; the screen around the picture, as loaded
DUMP    = $40000            ; where a stop puts the state memory
SCR     = $c000
STATS   = $0340
MARKS   = $0348
LAST    = $035a
WORST   = $035c
LONGEST = $035e
STOPAT  = $0360
STOPPED = $0362
TESTJOY = $0363
TIMED   = $0364
SRCAT   = $0365
BEGAN   = $0368
T_CLEAR = $036c
T_DUMP  = $036e
PHASES  = $0370
CHROUT  = $ffd2

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) its vertex page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form (its low two bytes set for each)
t0      = $28               ; (4) scratch
step    = $2c               ; (2) steps done
par     = $2e               ; which buffer holds the state: 0 or 1
joy     = $2f               ; this step's input,
joy_was = $30               ;   the last one's,
new     = $31               ;   what is newly asked for
idle    = $32               ; (2) steps since the last input
script_at = $34
script_left = $35
sx      = $36               ; the source: its top left cell
sy      = $37
bx      = $38               ; this step's block: the same, or the puff's
by      = $39

!macro mem .m, .d, .src {           ; a memory form: F.d = F.d op the four bytes at .src
        lda #<(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr
        lda #>(MCP_MEMFORM + .m * 64 + .d * 4)
        sta mptr+1
        ldq .src
        stq [mptr]
}
!macro wide .op, .b1, .b2 {         ; a wide form: its two bytes
        ldz #.op * 2
        lda #.b1
        sta [wide],z
        inz
        lda #.b2
        sta [wide],z
}
!macro pcnt .c, .n {                ; PCNT: counter .c = and starts over from .n
        +wide MCPW_PCNT, (.c << 4) | (.n >> 8), .n & 255
}
!macro pset4 .q {                   ; P1-P4 = the four words at .q
        +mem MCPM_PSET, 1, .q
        +mem MCPM_PSET, 2, .q + 4
        +mem MCPM_PSET, 4, .q + 8
        +mem MCPM_PSET, 8, .q + 12
}
!macro room .n {                    ; wait until the queue has room for .n commands more
        ldz #MCP_QLEN
-       lda [ctrl],z
        cmp #17 - .n
        bcs -
}
!macro mark .k {                    ; the clock, at place .k of the step
        jsr read_clock
        stx MARKS + 2 * .k
        sty MARKS + 2 * .k + 1
}
!macro pass_done .k {               ; a pass queued: its mark, with TIMED after the unit is idle
        lda TIMED
        beq +
        +mcp_wait ctrl
+       +mark .k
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
        bcs go
        ldx #<t_old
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
        sta step
        sta step+1
        sta joy_was
        sta script_at
        lda SCRIPT
        sta script_left
        lda #<IDLE_STEPS            ; it plays by itself from the start
        sta idle
        lda #>IDLE_STEPS
        sta idle+1
        lda #SRC_X
        sta sx
        lda #SRC_Y
        sta sy
        +show_screen SCR, FB
        +show_palette palette
        +dma dma_bg                 ; the screen around the picture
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
        +mcp_ptr vpage, MCP_VINDATA
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr mptr, MCP_MEMFORM
        ldz #MCP_RESET
        lda #0
        sta [ctrl],z                ; MRESET
        ldz #MCP_MPLOADRST
        sta [ctrl],z
        ldz #MCP_MPPTR
        sta [ctrl],z
        inz
        sta [ctrl],z
        +dma dma_prog               ; the programs into MPLOAD from entry 0
        jsr read_clock
        stx t0
        sty t0+1
        ldx #0                      ; the state memory, all of it: 0. Nothing else clears it,
-       txa                         ;   and the ring of cells stays as it is here for good
        ldz #$0e
        sta [vpage],z               ; VBANK
        +dma dma_clear
        inx
        cpx #64
        bne -
        jsr read_clock              ; (what that took)
        stx t0+2
        sty t0+3
        sec
        lda t0
        sbc t0+2
        sta T_CLEAR
        lda t0+1
        sbc t0+3
        sta T_CLEAR+1
        lda #MCP_RD                 ; toward -infinity, as the host's run has it
        ldz #MCP_REGFORM + MCP_SETCTRL
        sta [ctrl],z
        +mcp_wait ctrl
        +border
        +mark 0

; ---------------------------------------------------------------- a step
step_loop:
        lda $dd04
        sta BEGAN
        lda $dd05
        sta BEGAN+1
        lda $dd06
        sta BEGAN+2
        lda $dd07
        sta BEGAN+3
        jsr input                   ; joy, new; the source moved
        lda step                    ; the state is in buffer 0 or 1: this step's pointers
        and #1
        sta par
        bne +
        ldx #Q_LEN - 1
-       lda ptrs0,x
        sta q,x
        dex
        bpl -
        lda #PIC_BANK0              ; (the last picture: in the other one)
        bra ++
+       ldx #Q_LEN - 1
-       lda ptrs1,x
        sta q,x
        dex
        bpl -
        lda #PIC_BANK1
++      ldx #0
-       sta pic_banks,x
        inc
        inx
        cpx #PIC_BANKS
        bne -

!ifdef RING {
        ; a trial (run.py's ring): both buffers' rings of cells cleared through
        ; the window every step, as mcp4's host did. The unit is idle here
        ldx #63
-       txa
        ldy par                     ; (first the next state's 32 banks, then the state's)
        bne +
        eor #$20
+       sta ring_banks,x
        dex
        bpl -
        +dma dma_ring
}
        ; the source: a block of cells gets a velocity and smoke
        lda step                    ; its sway,
        and #SWAY_N - 1
        asl
        asl
        tax
        ldy #0
-       lda SWAY,x
        sta c_sway,y
        inx
        iny
        cpy #4
        bne -
        ldx #8                      ; the wind the stick asks for: none,
        lda joy
        and #$0c
        beq +
        cmp #$0c
        beq +
        ldx #0                      ;   to the right,
        and #$08
        bne +
        ldx #4                      ;   to the left
+       ldy #0
-       lda c_winds,x
        sta c_wind,y
        inx
        iny
        cpy #4
        bne -
        +mem MCPM_FMOVE, 13, c_sway
        +mem MCPM_FADD, 13, c_wind
        +mem MCPM_FMOVE, 15, c_smoke
        lda new
        and #J_FIRE
        beq +
        sec                         ; a puff: a larger block around it, and faster
        lda sx
        sbc #PUFF_DX
        sta bx
        sec
        lda sy
        sbc #PUFF_DY
        sta by
        +mem MCPM_FMOVE, 14, c_puff_rise
        +pcnt 0, PUFF_W
        +pcnt 1, PUFF_H
        bra ++
+       lda sx
        sta bx
        lda sy
        sta by
        +mem MCPM_FMOVE, 14, c_rise
        +pcnt 0, SRC_W
        +pcnt 1, SRC_H
++      ldy by                      ; P2 = the block's first cell: the buffer + ROWLEN * by + 4 * bx
        lda bx
        asl
        asl
        clc
        adc ROWL,y
        sta c_src
        lda ROWH,y
        adc #0
        sta c_src+1
        clc
        lda c_src
        adc q + Q_BASE0
        sta c_src
        lda c_src+1
        adc q + Q_BASE0 + 1
        sta c_src+1
        +mem MCPM_PSET, 2, c_src
        +mem MCPM_PRUN, 0, c_prun_src

        ; the advection: from the state into the other buffer
        +pcnt 0, INNER
        +pcnt 1, INNER
        +mem MCPM_PSET, 1, q + Q_ADV0
        +mem MCPM_PSET, 8, q + Q_ADV1
        +mem MCPM_PRUN, 0, c_prun_adv
        +mark 1

        ; meanwhile the last step's picture, out of that other buffer's end
        +dma dma_pic
        +mark 2
        +pass_done 3

        ; the new velocity's divergence into the old state, which is scratch
        ; from here on, and the pressure there: all sweeps in one PRUN
        +room 13
        +pcnt 0, INNER / 2
        +mem MCPM_FMOVE, 15, c_zero
        +pset4 q + Q_DIV0
        +mem MCPM_PRUN, 0, c_prun_div
        +pass_done 4
        +pcnt 2, SWEEPS / 2
        +pset4 q + Q_JAC0
        +mem MCPM_PRUN, 0, c_prun_jac
        +pass_done 5

        ; the pressure's slope off the new velocity; then the picture of the
        ; new smoke into the scratch, which is dead by then
        +room 13
        +mem MCPM_FMOVE, 15, c_half
        +pset4 q + Q_GRAD0
        +mem MCPM_PRUN, 0, c_prun_grad
        +pass_done 6
        +pcnt 1, 4
        +pcnt 2, PIC_GROUPS
        +pset4 q + Q_TALL0
        +mem MCPM_PRUN, 0, c_prun_tall
        +room 3
        +pcnt 1, PIC_REST           ; (the columns of cells that do not fill a row of cells)
        +pcnt 2, 1
        +mem MCPM_PRUN, 0, c_prun_tall
        +mcp_wait ctrl
        +mark 7

        ldz #MCP_STATUS             ; did the MCP complain?
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        sec                         ; the step's work: the longest so far?
        lda MARKS
        sbc MARKS+14
        sta LAST
        lda MARKS+1
        sbc MARKS+15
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
++      lda sx
        sta SRCAT
        lda sy
        sta SRCAT+1
        inw step
        lda step
        sta STATS+5
        lda step+1
        sta STATS+6

        lda STOPAT                  ; a stop asked for at this step?
        ora STOPAT+1
        beq +
        lda step
        cmp STOPAT
        bne +
        lda step+1
        cmp STOPAT+1
        bne +
        jsr dump                    ; the state memory for a look at it
        lda #1
        sta STOPPED
-       lda STOPPED
        bne -
        +mark 7                     ; (the wait for the border from here)
+
        +border
        +mark 8
        sec                         ; from border to border: the longest so far?
        lda MARKS
        sbc MARKS+16
        sta t0
        lda MARKS+1
        sbc MARKS+17
        sta t0+1
        cmp LONGEST+1
        bcc ++
        bne +
        lda t0
        cmp LONGEST
        bcc ++
+       lda t0
        sta LONGEST
        lda t0+1
        sta LONGEST+1
++      ldx #0                      ; the ticks between the marks, added up
        ldy #0
-       sec
        lda MARKS,x
        sbc MARKS+2,x
        sta t0
        lda MARKS+1,x
        sbc MARKS+3,x
        sta t0+1
        clc
        lda PHASES,y
        adc t0
        sta PHASES,y
        lda PHASES+1,y
        adc t0+1
        sta PHASES+1,y
        lda PHASES+2,y
        adc #0
        sta PHASES+2,y
        lda PHASES+3,y
        adc #0
        sta PHASES+3,y
        iny
        iny
        iny
        iny
        inx
        inx
        cpx #16
        bne -
        lda MARKS+16                ; this border is the next step's beginning
        sta MARKS
        lda MARKS+17
        sta MARKS+1
        jmp step_loop

; the state memory, 64 times 2 KB through the window, to DUMP
dump:
        jsr read_clock
        stx t0
        sty t0+1
        ldx #0
-       txa
        ldz #$0e
        sta [vpage],z               ; VBANK
        txa
        asl
        asl
        asl
        sta dma_dump_dst+1
        txa
        lsr
        lsr
        lsr
        lsr
        lsr
        clc
        adc #^DUMP
        sta dma_dump_dst+2
        +dma dma_dump
        inx
        cpx #64
        bne -
        jsr read_clock              ; (what that took)
        stx t0+2
        sty t0+3
        sec
        lda t0
        sbc t0+2
        sta T_DUMP
        lda t0+1
        sbc t0+3
        sta T_DUMP+1
        rts

; ------------------------------------------------------------ the input

; joy = this step's input (bits 0-3 up, down, left, right; 4 fire): a key,
; the joystick, the cursor keys or W A S D; or what $0363 says; or, left
; alone for IDLE_STEPS, the script's. new = what of it is new this step.
; The source moves. ESC leaves
input:
        lda #0
        sta joy
        ldy #8                      ; the keys typed since the last step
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
+       dey
        bne -
.typed  lda TESTJOY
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
        sta t0
        and #$04
        beq +
        lda #$08
        tsb joy
+       lda t0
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
+       lda #1                      ;   column 1 has W (row 1), A (2), S (5); column 2 D (2)
        sta $d614
        lda $d613
        eor #$ff
        sta t0
        and #$02
        beq +
        lda #$01
        tsb joy
+       lda t0
        and #$04
        beq +
        lda #$04
        tsb joy
+       lda t0
        and #$20
        beq +
        lda #$02
        tsb joy
+       lda #2
        sta $d614
        lda $d613
        and #$04
        bne +
        lda #$08
        tsb joy
+       lda joy
        beq .none
.real   lda #0                      ; someone is at it
        sta idle
        sta idle+1
        bra .have
.none   lda idle+1
        cmp #>IDLE_STEPS
        bcc +
        bne .script
        lda idle
        cmp #<IDLE_STEPS
        bcs .script
+       inw idle
        bra .have
.script ldy script_at               ; (steps, input), over and over
        lda SCRIPT+1,y
        sta joy
        dec script_left
        bne .have
        iny
        iny
        lda SCRIPT,y
        bne +
        ldy #0
        lda SCRIPT
+       sta script_left
        sty script_at
.have   lda joy_was
        eor #$ff
        and joy
        sta new
        lda joy
        sta joy_was
        and #$08                    ; the source: right,
        beq +
        lda sx
        cmp #SRC_X1
        bcs +
        inc sx
+       lda joy
        and #$04                    ;   left,
        beq +
        lda sx
        cmp #SRC_X0 + 1
        bcc +
        dec sx
+       lda joy
        and #$02                    ;   down,
        beq +
        lda sy
        cmp #SRC_Y1
        bcs +
        inc sy
+       lda joy
        and #$01                    ;   up
        beq +
        lda sy
        cmp #SRC_Y0 + 1
        bcc +
        dec sy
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
t_noram: !text "SMOKE NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp: !text "SMOKE NEEDS THE M65-MCP.", 13, 0
t_old:   !text "SMOKE NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0

c_zero:       !32 0
c_half:       !32 C_HALF
c_smoke:      !32 C_SMOKE
c_rise:       !32 C_RISE
c_puff_rise:  !32 C_PUFF_RISE
c_winds:      !32 C_WIND, C_MWIND, 0            ; the stick to the right, to the left, neither
c_wind:       !32 0
c_sway:       !32 0
c_src:        !32 0                             ; P2 for the source: its block's first cell
c_prun_src:   !32 (1 << 16) | P_SRC             ; each one pass: the loops are inside
c_prun_adv:   !32 (1 << 16) | P_ADV
c_prun_div:   !32 (1 << 16) | P_DIV
c_prun_jac:   !32 (1 << 16) | P_JAC
c_prun_grad:  !32 (1 << 16) | P_GRAD
c_prun_tall:  !32 (1 << 16) | P_TALL

q:      !fill Q_LEN                 ; this step's pointers: one of
ptrs0:  +pointers0                  ;   the state in buffer 0,
ptrs1:  +pointers1                  ;   in buffer 1
pic_banks: !fill PIC_BANKS          ; the 2 KB of the window that hold the last picture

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

dma_bg:                             ; the screen around the picture into the frame buffer
        +job 64000, BG, 0, 1, FB, 1, 0, $00

dma_prog:                           ; the programs: MPLOAD, its address held
        +job PROGLEN, program, 0, 1, MCP + $128, 1, 8, $00

dma_clear:                          ; 2 KB of the window = 0
        !byte $0b, $80, $00, $81, $ff, $00
        !byte $03
        !word 2048
        !word 0
        !byte 0
        !word (MCP + $800) & $ffff
        !byte ((MCP + $800) >> 16) & 15
        !byte 0
        !word 0

dma_dump:                           ; 2 KB of the window out
        !byte $0b, $80, $ff, $81, $00, $00
        !byte $00
        !word 2048
        !word (MCP + $800) & $ffff
        !byte ((MCP + $800) >> 16) & 15
dma_dump_dst:
        !word 0
        !byte ^DUMP
        !byte 0
        !word 0

; the picture to the screen. It is in the state memory by columns, a byte a
; pixel; a job is a pixel column of the screen: its source moves on by
; PIC_FRAC / 256 of a byte (a cell becomes three pixels), its destination
; by 8 (a row down, in a frame buffer of columns of cards)
!macro picbank .k {                 ; the window shows the picture's .k-th 2 KB
        +job 1, pic_banks + .k, 0, 1, MCP + $0e, 1, 0, $04
}
!macro picjob .n, .src, .dst, .cmd {
        +job .n, MCP + $800 + .src, PIC_FRAC, 0, FB + .dst, 8, 0, .cmd
}
dma_pic:
!source "smoke_dma.inc"

!ifdef RING {
!if N != 64 {
        !error "the ring trial is for 64 x 64 cells"
}
; the ring of a buffer: its first and last row of cells, and the first and
; last cell of every row between; a bank of the window is two rows
ring_banks: !fill 64
!macro ringbank .k {
        +job 1, ring_banks + .k, 0, 1, MCP + $0e, 1, 0, $04
}
!macro ringfill .at, .n, .cmd {
        !byte $0b, $80, $00, $81, $ff, $84, $00, $85, $01, $00
        !byte .cmd
        !word .n
        !word 0
        !byte 0
        !word (MCP + $800 + .at) & $ffff
        !byte ((MCP + $800) >> 16) & 15
        !byte 0
        !word 0
}
dma_ring:
!for .k, 0, 63 {
        +ringbank .k
        !if (.k & 31) = 0 {
                +ringfill 0, 1040, $07
                +ringfill 2032, 16, $07
        }
        !if (.k & 31) = 31 {
                +ringfill 0, 16, $07
                !if .k = 63 {
                        +ringfill 1008, 1040, $03
                } else {
                        +ringfill 1008, 1040, $07
                }
        }
        !if (.k & 31) > 0 and (.k & 31) < 31 {
                +ringfill 0, 16, $07
                +ringfill 1008, 32, $07
                +ringfill 2032, 16, $07
        }
}
}

        +show_data
ROWL:   !for .y, 0, N - 1 { !byte <(.y * ROWLEN) }     ; a row of cells: its first word, from the buffer's
ROWH:   !for .y, 0, N - 1 { !byte >(.y * ROWLEN) }
SCRIPT:   !binary "smoke_script.bin"
SWAY:     !binary "smoke_sway.bin"
palette:  !binary "smoke_pal.bin"
program:  !binary "smoke_prog.bin"
data_end:
!if data_end > $7000 {
        !error "the program is too long"
}

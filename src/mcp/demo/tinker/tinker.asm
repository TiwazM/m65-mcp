; tinker - a contraption puzzle on the M65-MCP's particles: parts that are
; particles, links and capsules, pushed apart where they touch. tinker.py has
; the parts, the levels, the programs and the same game on the host; art.py
; draws; run.py builds and runs it.
;
;   acme -f cbm -I ../../include -I ../show -I out -o out/tinker.prg tinker.asm
;
; In the MCP's state memory: up to 128 particles of 32 bytes (the window's 2
; KB 0 and 1). In its vertex array: the contacts to try this frame (16 bytes
; each, from 0) and the links (16 bytes each, from LINKS_AT).
;
; Loading a level: for each part (the frame's three walls, then the level's)
; its particles' records get their place in the part, the angle's cosine and
; sine and the anchor (s12.4), the MCP's place pass turns and adds; then each
; record's KEEP and FRIC. The links into the vertex array; the capsules into
; tables here. The stage drawn once: the sheet, the goal, the frame, the
; walls, the levers' posts.
;
; A frame: the pairs of capsules that may touch (from the particles' pixels,
; boxes in whole pixels) into the vertex array; the MCP's steps; meanwhile the
; stage into the frame buffer not shown; then the particles' pixels; the
; moving capsules as lines, the balls and the pivots as pictures.
;
; It starts in the editor: the level standing still, a cursor (a 1351 mouse
; in port 1, a joystick in port 2, the cursor keys a pixel at a time) and a
; tray of parts at the top. Press on a tray icon or on a part and drag it,
; let go to put it down; a click without moving keeps it on the cursor until
; the next click; put down on the tray, it is gone. The part held, else the
; one under the cursor (its box marked): , . turn it (< > a little; the
; mouse's right button too), - + its size, DEL removes it, F fixes it, T
; makes it the target (the ball for the goal). G: the goal here; L: level 1
; again; CLR: an empty level. SPACE or the run icon: run it; SPACE or the
; stop icon: back to the editor, everything where it started. R while it
; runs: from the start again. ESC or RUN/STOP leaves for BASIC 65.
;   $0345-$0346  frames done
;   $0347        the MCP's complaints so far (MSTATUS bits 2, 3, 5)
;   $035A-$035B  the last frame's work in ticks of CIA 2's clock; $035C-$035D
;                the longest (write 0 to start again), $035E-$035F its frame
;   $0360-$0361  not 0: stop when the level has run this many frames ($0362
;                is 1 then; write 0 to go on)
;   $0363        not 0: stop after this frame, running or editing
;   $0365-$0366  the level's frame (frames it has run)
;   $036A        the frame buffer drawn last: 0 or 1
;   $0378        contacts tried this frame (2); $037A solved (1: the target
;                ball in the goal); $037B particles; $037C capsules; $037D links
;   $0380        0 editing, 1 running; $0381-$0383 the cursor (column, row);
;                $0384 the part held ($FF none); $0385 the part the keys act
;                on; $0386 the buttons (1 left or fire, 2 right)
; The level being edited is at `level` (tinker.lbl): its parts' count, 8
; bytes a part, the goal's box.

!cpu m65
!source "mcp.inc"
!source "show.inc"
!source "tinker.inc"

SCR0    = $c000
SCR1    = $c800
STATS   = $0340
LAST    = $035a
WORST   = $035c
STOPAT  = $0360
STOPPED = $0362
SHOWT   = $0365
DRAWN   = $036a
STATE   = $0378
STOPREQ = $0363
MODE    = $0380             ; 0 editing, 1 running
CX      = $0381             ; (2) the cursor: its tip's column,
CY      = $0383             ;   row
HELD    = $0384             ; the part held ($ff none)
SEL     = $0385             ; the part the keys act on: the held one, else the one under the cursor
BUTTONS = $0386             ; 1 the left button or fire, 2 the right
LASTB   = $0387             ;   last frame's
OFFX    = $0388             ; (2) the held part's anchor less the cursor
OFFY    = $038a             ; (2)
JHELD   = $038c             ; frames the joystick has been pushed (faster and faster)
MOX     = $038d             ; the mouse's pots, last frame
MOY     = $038e
STICKY  = $038f             ; the held part stays on the cursor with no button down (a click picked it up)
MOVED   = $0390             ; the held part has moved since it was picked up
CHROUT  = $ffd2
J_BANK  = 25                ; a job's bytes: its destination's bank,
J_N     = 18                ;   its count,
J_SRC   = 20                ;   its source,
J_DST   = 23                ;   its destination
OFS     = 32                ; boxes are kept 32 more across and down: never below 0

ctrl    = $02               ; (4) the MCP's control page
vpage   = $06               ; (4) the MCP itself: its vertex page
wide    = $0a               ; (4) its wide forms
mptr    = $0e               ; (4) a memory form (PRUN's)
win     = $12               ; (4) a byte of the window ($FFDF800 and on)
lp      = $16               ; (4) a pixel of the frame buffer drawn (or of the stage)
src     = $1a               ; (2)
t0      = $1c               ; (4) scratch
frames  = $20               ; (2)
t       = $22               ; (2) the level's frame
reset_req = $24
drawn   = $25
pi      = $26               ; a particle
ci      = $27               ; a capsule,
cj      = $28               ;   another
np      = $29               ; particles,
nc      = $2a               ;   capsules,
nl      = $2b               ;   links
nk      = $2c               ; (2) contacts this frame
nb      = $2e               ; bodies
ent     = $2f               ; a template
kind    = $30
ax      = $31               ; (2) a part's anchor: column,
ay      = $33               ;   row,
ang     = $34               ;   angle
cnt     = $35
rowp    = $36               ; (2) a template's row
dp      = $38               ; (2) a contact's place in the buffer
lx0     = $3a               ; (2) a line: from column,
ly0     = $3c               ;   row,
lx1     = $3d               ; (2) to column,
ly1     = $3f               ;   row,
lth     = $40               ;   thickness,
lcol    = $41               ;   colour
adx     = $42
ady     = $43
sx      = $44
sy      = $45
lo      = $46
lk      = $47
xs      = $48               ; (2)
ys      = $4a
xl      = $4b
err     = $4c
px      = $4d               ; (2) a picture's left column,
py      = $4f               ;   its top row
bw      = $50
by8     = $51               ; (2)
spr     = $53
flags   = $54
target  = $55
lpart   = $56               ; (2) the level's next part
nparts  = $58
k       = $59
P       = $5a               ; the pair's capsule that rubs,
Q       = $5b               ;   the other
pp      = $5c               ; (2) a part in the level's bytes
qq      = $5e               ; (2) another place there
press   = $60               ; buttons pressed this frame (not last)
spd     = $61               ; the joystick's speed
bx0     = $62               ; (2) a part's box: columns,
bx1     = $64               ; (2)
by0     = $66               ;   rows
by1     = $67
best    = $68               ; (2)
bi      = $6a               ; a body
kk      = $6b               ; a key
nx      = $6c               ; (2) a new anchor: column,
ny      = $6e               ; (2)   row
tmp     = $70               ; (2)
fsp     = $72               ; (2) a level's particles,
fsc     = $74               ; (2)   capsules,
fsl     = $76               ; (2)   links
jb      = $78               ; the joystick's bits
grow    = $79               ; a box's margin

!macro wide .op, .b1, .b2 {
        ldz #.op * 2
        lda #.b1
        sta [wide],z
        inz
        lda #.b2
        sta [wide],z
}
!macro border {
-       lda $d012
        cmp #251
        bne -
}

* = $2001
        !word +, 2026
        !byte $9e
        !text "8208"
        !byte 0
+       !word 0

* = $2010
start:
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
        ldx #$5f
        lda #0
-       sta STATS,x
        dex
        bpl -
        sta frames
        sta frames+1
        sta drawn
        lda #1
        sta reset_req
!ifdef AUTORUN {
        sta MODE                    ; (running from the start: run.py's comparison of level 1)
}
        lda #160                    ; the cursor in the middle
        sta CX
        lda #100
        sta CY
        lda #$ff
        sta HELD
        sta SEL
        sta $dc00                   ; (CIA 1's port A pulls no keyboard column: $DC00, $DC01 the joysticks)
        lda $d620                   ; the mouse's pots as they are
        sta MOX
        lda $d621
        sta MOY
        +dma dma_level1             ; level 1 to edit
!ifdef FIRST {
        lda #<FIRST
        sta STOPAT
        lda #>FIRST
        sta STOPAT+1
}
        +show_screen SCR1, FB1
        +show_screen SCR0, FB0
        +show_palette palette
        lda #$7f                    ; the clock: CIA 2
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
        lda #$ff
        sta $d610

        +mcp_ptr ctrl, MCP_CTRLPAGE
        +mcp_ptr vpage, MCP
        +mcp_ptr wide, MCP_WIDE
        +mcp_ptr mptr, MCP_MEMFORM + MCPM_PRUN * 64
        lda #$0f
        sta win+3
        lda #$fd
        sta win+2
        lda #0
        sta lp+3
        ldz #MCP_RESET
        sta [ctrl],z
        ldz #MCP_MPLOADRST          ; the programs, from entry 0: the place pass, then a step
        sta [ctrl],z
        +dma dma_prog
        +wide MCPW_PCNT, (3 << 4), ITERS                  ; C3: times over the links and contacts a step
        ldz #MCP_REGFORM + MCP_SETCTRL                    ; toward minus infinity: a pixel is a floor
        lda #1
        sta [ctrl],z
        +mcp_wait ctrl
        +border

; --------------------------------------------------------------- a frame
frame_loop:
        jsr read_clock
        phx
        phy
        jsr input
        lda reset_req
        beq +
        jsr begin
        lda #0
        sta reset_req
+       lda drawn                   ; the frame buffer not shown
        clc
        adc #^FB0
        sta dma_stage + J_BANK
        sta dma_blit + J_BANK
        sta lp+2
        lda MODE
        bne .run
        +dma dma_stage              ; editing: the level as it starts, standing still
        jsr draw
        jsr marks
        jmp .drawn
.run:   jsr pairs                   ; the contacts to try
        +dma dma_contacts
        lda nk                      ; C0: the contacts; C2: the particles
        sta t0
        lda nk+1
        sta t0+1
        jsr pcnt0
        jsr pcnt2
        ldq c_step                  ; PRUN: the steps
        stq [mptr]
        +dma dma_stage              ; meanwhile: the stage into the frame buffer
        +mcp_wait ctrl
        ldz #MCP_STATUS
        lda [ctrl],z
        and #$2c
        ora STATS+7
        sta STATS+7
        jsr readall                 ; where everything is now
        jsr draw
        jsr goal
        jsr marks
        inw t                       ; (the level's frames: those it has run)
.drawn: ply
        plx
        stx t0
        sty t0+1
        jsr read_clock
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
        lda t
        sta WORST+2
        lda t+1
        sta WORST+3
++      lda drawn
        sta DRAWN
        lda nk
        sta STATE
        lda nk+1
        sta STATE+1
        lda np
        sta STATE+3
        lda nc
        sta STATE+4
        lda nl
        sta STATE+5
        lda t
        sta SHOWT
        lda t+1
        sta SHOWT+1
        inw frames
        lda frames
        sta STATS+5
        lda frames+1
        sta STATS+6
        lda STOPREQ                 ; asked to stop now,
        bne .stop
        lda MODE                    ;   or at a frame of the level's run
        beq +
        lda STOPAT
        ora STOPAT+1
        beq +
        lda t
        cmp STOPAT
        bne +
        lda t+1
        cmp STOPAT+1
        bne +
.stop:  lda #0
        sta STOPREQ
        lda drawn                   ; (the frame just drawn on the screen meanwhile)
        bne ++
        +show_scrnptr SCR0
        bra +++
++      +show_scrnptr SCR1
+++     lda #1
        sta STOPPED
-       lda STOPPED
        bne -
+
        +border
        lda drawn
        bne +
        +show_scrnptr SCR0
        lda #1
        sta drawn
        jmp frame_loop
+       +show_scrnptr SCR1
        lda #0
        sta drawn
        jmp frame_loop

; Cn = (t0, t0+1): C0 and C2 by their own entry points
pcnt0:  ldz #MCPW_PCNT * 2
        lda t0+1
        and #$0f
        ora #(0 << 4)
        sta [wide],z
        inz
        lda t0
        sta [wide],z
        rts
pcnt2:  ldz #MCPW_PCNT * 2
        lda #(2 << 4)
        sta [wide],z
        inz
        lda np
        sta [wide],z
        rts

; ------------------------------------------------------------ the window
!zone window
setbank:
        ldz #$0e
        sta [vpage],z
        rts

; the window at particle X's record (keeps X)
recbase:
        txa
        lsr
        lsr
        lsr
        lsr
        lsr
        lsr
        jsr setbank
        txa
        and #63
        lsr
        lsr
        lsr
        clc
        adc #$f8
        sta win+1
        txa
        and #7
        asl
        asl
        asl
        asl
        asl
        sta win
        ldz #0
        rts

; the particles' pixels: PXL/PXH (columns, s16), PYL/PYH (rows), from the
; records' last word
readall:
        ldx #0
.one:   cpx np
        beq .done
        txa
        and #63
        bne +
        jsr recbase
+       ldz #PIXB
        lda [win],z
        sta PXL,x
        inz
        lda [win],z
        sta PXH,x
        inz
        lda [win],z
        sta PYL,x
        inz
        lda [win],z
        sta PYH,x
        clc
        lda win
        adc #32
        sta win
        bcc +
        inc win+1
+       inx
        bra .one
.done:  rts

; ------------------------------------------------------------ loading a level
!zone begin
; the level from its start: built, then the stage drawn
begin:  jsr build
        jmp stage

; the level's bytes made into particles, links and capsules, placed; carry
; set if a part of the level has a particle off the stage (or too near its
; edge: its line would leave the frame buffer)
build:  lda #0
        sta t
        sta t+1
        sta np
        sta nc
        sta nl
        sta nb
        lda #$ff
        sta target
        lda #0                      ; the particles' records: 0
        jsr setbank
        +dma dma_zero
        lda #1
        jsr setbank
        +dma dma_zero
        ldx #0                      ; the frame's walls
-       stx k
        txa
        asl
        asl
        clc
        adc k                       ; x 5
        tay
        lda FRAMEP,y
        sta ent
        lda FRAMEP+1,y
        sta ax
        lda FRAMEP+2,y
        sta ax+1
        lda FRAMEP+3,y
        sta ay
        lda FRAMEP+4,y
        sta ang
        lda #NKINDS - 1             ; (the frame's kind: the last)
        sta kind
        lda #FIXED
        sta flags
        jsr add_part
        ldx k
        inx
        cpx #NFRAME
        bne -
        lda #<level                 ; the level's parts
        sta lpart
        lda #>level
        sta lpart+1
        ldy #0
        lda (lpart),y
        sta nparts
        inw lpart
.part:  lda nparts
        bne +
        jmp .placed
+       ldy #0
        lda (lpart),y
        sta kind
        iny
        lda (lpart),y
        sta flags
        iny
        lda (lpart),y
        sta ax
        iny
        lda (lpart),y
        sta ax+1
        iny
        lda (lpart),y
        sta ay
        iny
        iny
        lda (lpart),y
        sta ang
        iny
        lda (lpart),y               ; its size: the template
        sta t0
        ldx kind
        jsr entry_of
        jsr add_part
        clc
        lda lpart
        adc #8
        sta lpart
        bcc +
        inc lpart+1
+       dec nparts
        jmp .part
.placed:
        ldy #0                      ; the goal's box: x0, y0, x1, y1 (s16 each; the rows' high bytes 0)
        lda (lpart),y
        sta goalx0
        iny
        lda (lpart),y
        sta goalx0+1
        iny
        lda (lpart),y
        sta goaly0
        iny
        iny
        lda (lpart),y
        sta goalx1
        iny
        lda (lpart),y
        sta goalx1+1
        iny
        lda (lpart),y
        sta goaly1
        lda np                      ; the MCP turns and adds: the place pass
        sta t0
        jsr pcnt2
        ldq c_place
        stq [mptr]
        +mcp_wait ctrl
        ldx #0                      ; each record's KEEP and FRIC (they held the angle's cosine and sine)
-       cpx np
        beq +
        jsr recbase
        lda PROWL,x
        sta rowp
        lda PROWH,x
        sta rowp+1
        ldy #8
        ldz #R_KEEP
--      lda (rowp),y
        sta [win],z
        iny
        inz
        cpy #16
        bne --
        inx
        bra -
+       lda nl                      ; C1: the links (at least one: a particle to itself, which pulls nothing)
        bne +
        jsr dummy_link
+       ldz #MCPW_PCNT * 2
        lda #(1 << 4)
        sta [wide],z
        inz
        lda nl
        sta [wide],z
        jsr readall
        lda nb                      ; the level's parts on the stage: columns 4 to 315, rows 4 to 195
        cmp #NFRAME + 1
        bcc .ok
        ldx #NFRAME
        lda BFIRST,x
        tax
.in:    cpx np
        beq .ok
        lda PYH,x
        bne .off
        lda PYL,x
        cmp #4
        bcc .off
        cmp #196
        bcs .off
        lda PXH,x
        beq +
        cmp #1
        bne .off
        lda PXL,x
        cmp #<316
        bcs .off
        bra ++
+       lda PXL,x
        cmp #4
        bcc .off
++      inx
        bra .in
.ok:    clc
        rts
.off:   sec
        rts

; the template of kind X, size t0: the kind's first and its size's place
; (the first if none is that size); A = ent = it
entry_of:
        stx t0+2
        lda KFIRST,x
        sta ent
        lda KNS,x
        sta t0+1
        lda KSZAT,x
        tax
-       lda KSZ,x
        cmp t0
        beq +
        inc ent
        inx
        dec t0+1
        bne -
        ldx t0+2
        lda KFIRST,x
        sta ent
+       lda ent
        rts

; the part of template ent at (ax, ay), angle ang, of kind kind, flags flags
add_part:
        ldx nb
        lda kind
        sta BKIND,x
        lda np
        sta BFIRST,x
        lda flags
        and #TARGET
        beq +
        lda np
        sta target
+       ldx ent                     ; its particles
        lda E_NP,x
        sta cnt
        lda E_PT_LO,x
        sta rowp
        lda E_PT_HI,x
        sta rowp+1
        ldx np
.pt:    lda rowp
        sta PROWL,x
        lda rowp+1
        sta PROWH,x
        jsr recbase
        ldy #0                      ; its place in the part: X, Y
-       lda (rowp),y
        sta [win],z
        iny
        inz
        cpy #8
        bne -
        lda ang                     ; the angle's cosine and sine: KEEP, FRIC (for the place pass)
        sta t0
        lda #0
        sta t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        clc
        lda t0
        adc #<COSF
        sta src
        lda t0+1
        adc #>COSF
        sta src+1
        ldy #0
        ldz #R_KEEP
-       lda (src),y
        sta [win],z
        iny
        inz
        cpy #4
        bne -
        clc
        lda t0
        adc #<SINF
        sta src
        lda t0+1
        adc #>SINF
        sta src+1
        ldy #0
-       lda (src),y
        sta [win],z
        iny
        inz
        cpy #4
        bne -
        ldy #16                     ; its 1/mass and radius halves
        ldz #R_HALVES
-       lda (rowp),y
        sta [win],z
        iny
        inz
        cpy #20
        bne -
        lda ax                      ; the anchor, s12.4: 16 x column, 16 x row
        sta t0
        lda ax+1
        sta t0+1
        ldy #4
-       asl t0
        rol t0+1
        dey
        bne -
        ldz #PIXB
        lda t0
        sta [win],z
        inz
        lda t0+1
        sta [win],z
        lda ay
        sta t0
        lda #0
        sta t0+1
        ldy #4
-       asl t0
        rol t0+1
        dey
        bne -
        inz
        lda t0
        sta [win],z
        inz
        lda t0+1
        sta [win],z
        ldy #15                     ; its friction's class: 0 if its FRIC is 0 (the float's top byte, row byte 15)
        lda (rowp),y
        beq +
        lda #1
+       sta PFC,x
        clc
        lda rowp
        adc #20
        sta rowp
        bcc +
        inc rowp+1
+       inx
        dec cnt
        beq +
        jmp .pt
+       ldx ent                     ; its links into the vertex array
        lda E_NL,x
        sta cnt
        beq .caps
        lda E_LK_LO,x
        sta rowp
        lda E_LK_HI,x
        sta rowp+1
.lk:    lda nl                      ; VINPTR = LINKS_AT + 16 x nl
        sta t0
        lda #0
        sta t0+1
        ldy #4
-       asl t0
        rol t0+1
        dey
        bne -
        ldz #4
        lda t0
        sta [vpage],z
        inz
        lda t0+1
        clc
        adc #>LINKS_AT
        sta [vpage],z
        ldy #0
        jsr .ptr                    ; its two particles' words,
        ldy #1
        jsr .ptr
        ldy #2                      ; its length and stiffness,
        ldz #0
-       lda (rowp),y
        sta [vpage],z
        iny
        cpy #10
        bne -
        lda #0                      ; and 0
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        sta [vpage],z
        inc nl
        clc
        lda rowp
        adc #10
        sta rowp
        bcc +
        inc rowp+1
+       dec cnt
        bne .lk
.caps:  ldx ent                     ; its capsules into the tables
        lda E_NC,x
        sta cnt
        lda E_CP_LO,x
        sta rowp
        lda E_CP_HI,x
        sta rowp+1
        ldx nc
-       ldy #0
        clc
        lda (rowp),y
        adc np
        sta CA,x
        iny
        clc
        lda (rowp),y
        adc np
        sta CB,x
        iny
        lda (rowp),y
        sta CR,x
        iny
        lda (rowp),y
        sta CST,x
        lda nb
        sta CBODY,x
        clc
        lda rowp
        adc #4
        sta rowp
        bcc +
        inc rowp+1
+       inx
        dec cnt
        bne -
        stx nc
        ldx ent
        clc
        lda np
        adc E_NP,x
        sta np
        inc nb
        rts
.ptr:   lda (rowp),y                ; the word of the part's particle (row byte Y) + np: 8 x it, into VINDATA
        clc
        adc np
        sta t0
        lda #0
        sta t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        ldz #0
        lda t0
        sta [vpage],z
        lda t0+1
        sta [vpage],z
        rts

dummy_link:                         ; particle 0 to itself, stiffness 0
        ldz #4
        lda #<LINKS_AT
        sta [vpage],z
        inz
        lda #>LINKS_AT
        sta [vpage],z
        ldz #0
        ldx #16
        lda #0
-       sta [vpage],z
        dex
        bne -
        lda #1
        sta nl
        rts

; ------------------------------------------------------------ the stage
!zone stage
; what does not move, into the stage ($50000): the sheet (with the frame's
; bars and the tray), the goal, the walls, the levers' posts
stage:  +dma dma_sheet
        lda #^STAGE
        sta lp+2
        lda #C_GOAL                 ; the goal: its four sides
        sta lcol
        lda #1
        sta lth
        lda goalx0
        sta lx0
        lda goalx0+1
        sta lx0+1
        lda goaly0
        sta ly0
        lda goalx1
        sta lx1
        lda goalx1+1
        sta lx1+1
        lda goaly0
        sta ly1
        jsr hline
        lda goaly1
        sta ly0
        sta ly1
        jsr hline
        lda goalx0
        sta lx1
        lda goalx0+1
        sta lx1+1
        lda goaly0
        sta ly0
        lda goaly1
        sta ly1
        jsr vline
        lda goalx1
        sta lx0
        sta lx1
        lda goalx1+1
        sta lx0+1
        sta lx1+1
        jsr vline
        ldx #0                      ; the walls (not the frame's)
.wall:  cpx nc
        beq .posts
        lda CST,x
        beq .wn
        ldy CBODY,x
        lda BKIND,y
        cmp #NKINDS - 1
        beq .wn
        stx ci
        tay
        lda KCOL,y
        sta lcol
        ldy CR,x
        lda THICK,y
        sta lth
        jsr cline
        ldx ci
.wn:    inx
        bra .wall
.posts: lda #C_POST                 ; the levers' posts: from below the pivot to the floor
        sta lcol
        lda #2
        sta lth
        ldx #0
.post:  cpx nb
        beq .done
        stx k
        ldy BKIND,x
        lda KLEVER,y
        beq .pn
        lda BFIRST,x
        clc
        adc #2
        tay
        lda PXL,y
        sta lx0
        sta lx1
        lda PXH,y
        sta lx0+1
        sta lx1+1
        lda PYL,y
        clc
        adc #2
        sta ly0
        lda #189
        sta ly1
        jsr line
.pn:    ldx k
        inx
        bra .post
.done:  rts

; a line along capsule X: its two particles' pixels
cline:  ldy CA,x
        lda PXL,y
        sta lx0
        lda PXH,y
        sta lx0+1
        lda PYL,y
        sta ly0
        ldy CB,x
        lda PXL,y
        sta lx1
        lda PXH,y
        sta lx1+1
        lda PYL,y
        sta ly1
        jmp line

; a row of pixels from (lx0, ly0) to (lx1, ly0); a column from (lx0, ly0) to (lx0, ly1)
hline:  jmp line
vline:  jmp line

; the pixel (lx0, ly0) = lcol (keeps X, Y)
pset:   phy
        lda lx0+1
        lsr
        lda lx0
        ror
        lsr
        lsr
        asl
        tay
        lda ly0
        sta lp
        lda #0
        asl lp
        rol
        asl lp
        rol
        asl lp
        rol
        sta lp+1
        lda lx0
        and #7
        ora lp
        clc
        adc COLBASE,y
        sta lp
        lda lp+1
        adc COLBASE+1,y
        sta lp+1
        ldz #0
        lda lcol
        sta [lp],z
        ply
        rts

; ------------------------------------------------------------ the pairs
!zone pairs
; each capsule's box (its particles' pixels, the less and the greater, OFS
; more, grown by its reach), then each two of different parts, one of which
; can move, whose boxes overlap: into the contacts' buffer, the one that can
; move first (tinker.py's Host.candidates)
pairs:  ldx #0
.box:   cpx nc
        bne +
        jmp .search
+       stx ci
        ldy CR,x
        lda REACH,y
        sta t0+2
        ldy CA,x                    ; columns
        lda PXL,y
        sta va
        lda PXH,y
        sta va+1
        ldy CB,x
        lda PXL,y
        sta vb
        lda PXH,y
        sta vb+1
        jsr minmax
        ldx ci
        clc
        lda va
        adc #OFS
        sta t0
        lda va+1
        adc #0
        sta t0+1
        sec
        lda t0
        sbc t0+2
        sta BX0L,x
        lda t0+1
        sbc #0
        sta BX0H,x
        clc
        lda vb
        adc #OFS
        sta t0
        lda vb+1
        adc #0
        sta t0+1
        clc
        lda t0
        adc t0+2
        sta BX1L,x
        lda t0+1
        adc #0
        sta BX1H,x
        ldy CA,x                    ; rows
        lda PYL,y
        sta va
        lda PYH,y
        sta va+1
        ldy CB,x
        lda PYL,y
        sta vb
        lda PYH,y
        sta vb+1
        jsr minmax
        ldx ci
        clc
        lda va
        adc #OFS
        sta t0
        lda va+1
        adc #0
        sta t0+1
        sec
        lda t0
        sbc t0+2
        sta BY0L,x
        lda t0+1
        sbc #0
        sta BY0H,x
        clc
        lda vb
        adc #OFS
        sta t0
        lda vb+1
        adc #0
        sta t0+1
        clc
        lda t0
        adc t0+2
        sta BY1L,x
        lda t0+1
        adc #0
        sta BY1H,x
        inx
        jmp .box
.search:
        lda #0
        sta nk
        sta nk+1
        lda #<CBUF
        sta dp
        lda #>CBUF
        sta dp+1
        lda #0
        sta ci
.i:     lda ci
        cmp nc
        bne +
        jmp .end
+       clc
        adc #1
        sta cj
.j:     lda cj
        cmp nc
        bne +
        jmp .inext
+       ldx ci
        ldy cj
        lda CBODY,x                 ; one part's own: no
        cmp CBODY,y
        beq .jn
        lda CST,x                   ; neither can move: no
        and CST,y
        bne .jn
        lda BX1L,x                  ; i's right < j's left: apart
        cmp BX0L,y
        lda BX1H,x
        sbc BX0H,y
        bcc .jn
        lda BX1L,y                  ; j's right < i's left
        cmp BX0L,x
        lda BX1H,y
        sbc BX0H,x
        bcc .jn
        lda BY1L,x                  ; i's bottom < j's top
        cmp BY0L,y
        lda BY1H,x
        sbc BY0H,y
        bcc .jn
        lda BY1L,y                  ; j's bottom < i's top
        cmp BY0L,x
        lda BY1H,y
        sbc BY0H,x
        bcc .jn
        jsr record
.jn:    inc cj
        jmp .j
.inext: inc ci
        jmp .i
.end:   lda nk                      ; none: one that pushes nothing (particle 0 against itself)
        ora nk+1
        bne +
        ldy #15
        lda #0
-       sta (dp),y
        dey
        bpl -
        lda #1
        sta nk
+       lda nk                      ; the DMA job's count: 16 a contact
        sta t0
        lda nk+1
        sta t0+1
        ldy #4
-       asl t0
        rol t0+1
        dey
        bne -
        lda t0
        sta dma_contacts + J_N
        lda t0+1
        sta dma_contacts + J_N + 1
        ldz #4                      ; VINPTR = 0
        lda #0
        sta [vpage],z
        inz
        sta [vpage],z
        rts

; va = the less, vb = the greater (signed, 16 bits)
minmax: sec
        lda vb
        sbc va
        lda vb+1
        sbc va+1
        bpl +
        lda va
        ldy vb
        sta vb
        sty va
        lda va+1
        ldy vb+1
        sta vb+1
        sty va+1
+       rts

; the contact of capsules ci and cj into the buffer at dp (if there is room)
record: lda nk+1
        beq +
        rts                         ; (NKMAX = 256)
+       ldx ci                      ; P: the one that can move (ci, unless ci cannot)
        ldy cj
        lda CST,x
        beq +
        stx Q
        sty P
        bra ++
+       stx P
        sty Q
++      ldx P
        lda CA,x
        jsr .word
        ldx P
        lda CB,x
        jsr .word
        ldx Q
        lda CA,x
        jsr .word
        ldx Q
        lda CB,x
        jsr .word
        ldx ci                      ; the radii's sum: RSUM[CR(ci) x NRAD + CR(cj)]
        lda CR,x
        sta t0
        asl
        asl
        clc
        adc t0                      ; x 5 (NRAD)
        ldx cj
        clc
        adc CR,x
        asl
        asl
        tax
        ldy #8
-       lda RSUM,x
        sta (dp),y
        inx
        iny
        cpy #12
        bne -
        ldx ci                      ; how much they rub: MUF[PFC(CA ci) x 2 + PFC(CA cj)]
        ldy CA,x
        lda PFC,y
        asl
        sta t0
        ldx cj
        ldy CA,x
        lda PFC,y
        clc
        adc t0
        asl
        asl
        tax
        ldy #12
-       lda MUF,x
        sta (dp),y
        inx
        iny
        cpy #16
        bne -
        clc
        lda dp
        adc #16
        sta dp
        bcc +
        inc dp+1
+       inw nk
        lda #0
        sta wpos
        rts
.word:  sta t0                      ; particle A's word (8 x A) at dp + wpos
        lda #0
        sta t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        asl t0
        rol t0+1
        ldy wpos
        lda t0
        sta (dp),y
        iny
        lda t0+1
        sta (dp),y
        iny
        sty wpos
        rts

; ------------------------------------------------------------ drawing
!zone draw
; the moving capsules as lines, the balls and the pivots as pictures
draw:   ldx #0
.cap:   cpx nc
        beq .bodies
        lda CST,x
        bne .cn
        lda CA,x
        cmp CB,x
        beq .cn
        stx ci
        ldy CBODY,x
        lda BKIND,y
        tay
        lda KCOL,y
        sta lcol
        ldy CR,x
        lda THICK,y
        sta lth
        jsr cline
        ldx ci
.cn:    inx
        bra .cap
.bodies:
        ldx #0
.body:  cpx nb
        beq .done
        stx k
        ldy BKIND,x
        lda KBALL,y
        beq .lev
        dec                         ; (1 a ball: picture 0, radius 5; 2 a light ball: picture 1, radius 4)
        sta spr
        ldy BFIRST,x
        ldx spr
        sec
        lda PXL,y
        sbc SPRR,x
        sta px
        lda PXH,y
        sbc #0
        sta px+1
        sec
        lda PYL,y
        sbc SPRR,x
        sta py
        lda PYH,y
        sbc #0
        jsr fitblit
        bra .bn
.lev:   lda KLEVER,y
        beq .bn
        lda BFIRST,x
        clc
        adc #2
        tay
        lda #2
        sta spr
        sec
        lda PXL,y
        sbc #1
        sta px
        lda PXH,y
        sbc #0
        sta px+1
        sec
        lda PYL,y
        sbc #1
        sta py
        lda PYH,y
        sbc #0
        jsr fitblit
.bn:    ldx k
        inx
        bra .body
.done:  rts

; picture spr at (px, py) if it is all on the screen (A: py's high byte)
fitblit:
        bne .no                     ; (above the top, or far below)
        lda px+1
        bmi .no
        ldx spr
        clc                         ; px + w <= 320
        lda px
        adc SPRW,x
        sta t0
        lda px+1
        adc #0
        sta t0+1
        lda t0+1
        beq +
        cmp #1
        bne .no
        lda t0
        cmp #<(W + 1)
        bcs .no
+       clc                         ; py + h <= 200
        lda py
        adc SPRH,x
        bcs .no
        cmp #H + 1
        bcs .no
        jmp blit
.no:    rts

; ------------------------------------------------------------ the goal
!zone goal
; solved: the target ball's pixel inside the goal's box
goal:   lda #0
        sta STATE+2
        ldx target
        cpx #$ff
        beq .no
        lda PYH,x                   ; (a row below 0 or past 255: not in it)
        bne .no
        lda PYL,x
        cmp goaly0
        bcc .no
        lda goaly1
        cmp PYL,x
        bcc .no
        lda PXL,x                   ; goalx0 <= x <= goalx1 (16 bits)
        cmp goalx0
        lda PXH,x
        sbc goalx0+1
        bcc .no
        lda goalx1
        cmp PXL,x
        lda goalx1+1
        sbc PXH,x
        bcc .no
        lda #1
        sta STATE+2
.no:    rts

; ------------------------------------------------------------ the input
!zone input
; the pointer; editing, the part under the cursor; the keys; then editing,
; the buttons (pick up, drag, put down, the tray); running, the stop icon
input:  jsr pointer
        lda MODE
        bne +
        jsr hover
+       jsr keys
        lda MODE
        bne +
        jmp drag
+       lda press
        and #1
        beq +
        jsr tray_at
        bcc +
        cmp #NTRAY - 1
        bne +
        jmp to_edit
+       rts

leave:  +show_leave

to_run: lda #1
        sta MODE
        sta reset_req
        lda #$ff
        sta HELD
        sta SEL
        lda #0
        sta STICKY
        rts
to_edit:
        lda #0
        sta MODE
        lda #1
        sta reset_req
        rts

; the cursor: moved by the mouse in port 1 (a 1351: its pots count its
; moves) and by the joystick in port 2 (faster the longer it is pushed);
; the buttons: the mouse's left or the joystick's fire 1, the mouse's right 2
pointer:
        lda $d620
        ldy MOX
        sta MOX
        jsr mdelta
        jsr addx
        lda $d621
        ldy MOY
        sta MOY
        jsr mdelta
        neg                         ; (its count goes up as it goes up)
        jsr addy
        lda $dc00                   ; the joystick: 0 is pushed
        eor #$ff
        sta jb
        and #$0f
        bne +
        sta JHELD
        bra .buttons
+       lda JHELD
        cmp #24
        bcs +
        inc JHELD
+       lda JHELD                   ; 1 a frame, 4 after 24
        lsr
        lsr
        lsr
        inc
        sta spd
        lda jb
        lsr                         ; up
        bcc +
        pha
        lda spd
        neg
        jsr addy
        pla
+       lsr                         ; down
        bcc +
        pha
        lda spd
        jsr addy
        pla
+       lsr                         ; left
        bcc +
        pha
        lda spd
        neg
        jsr addx
        pla
+       lsr                         ; right
        bcc .buttons
        lda spd
        jsr addx
.buttons:
        lda BUTTONS
        sta LASTB
        lda jb                      ; fire
        and #$10
        lsr
        lsr
        lsr
        lsr
        sta tmp+1
        lda $dc01                   ; port 1: the mouse's left button is fire, its right up
        eor #$ff
        tax
        and #$10
        beq +
        lda #1
        tsb tmp+1
+       txa
        and #$01
        beq +
        lda #2
        tsb tmp+1
+       lda tmp+1
        sta BUTTONS
        lda LASTB
        eor #$ff
        and BUTTONS
        sta press
        rts

; A: a pot's count now, Y: before: the mouse's move, signed (the 1351
; counts 2 a step; bit 0 is noise)
mdelta: sty tmp
        sec
        sbc tmp
        and #$7f
        cmp #$40
        bcs +
        lsr
        rts
+       ora #$c0
        cmp #$ff
        beq +
        sec
        ror
        rts
+       lda #0
        rts

; the cursor's column + A (signed), kept to 0..312
addx:   ldx #0
        cmp #$80
        bcc +
        dex
+       clc
        adc CX
        sta CX
        txa
        adc CX+1
        sta CX+1
        bpl +
        lda #0
        sta CX
        sta CX+1
        rts
+       beq +
        lda CX
        cmp #<313
        bcc +
        lda #<312
        sta CX
+       rts

; its row + A (signed), kept to 0..189
addy:   ldx #0
        cmp #$80
        bcc +
        dex
+       clc
        adc CY
        sta tmp
        txa
        adc #0
        bmi .ylo
        bne .yhi
        lda tmp
        cmp #190
        bcc +
.yhi:   lda #189
        bra +
.ylo:   lda #0
+       sta CY
        rts

; SEL: the held part, else the level's part under the cursor: of the boxes
; that hold the cursor's tip, the smallest across and down ($ff none)
hover:  lda HELD
        sta SEL
        cmp #$ff
        bne .hdone
        lda #$ff
        sta best
        sta best+1
        ldx #NFRAME
.hb:    cpx nb
        beq .hdone
        stx bi
        jsr bodybox
        lda CX                      ; bx0 <= CX <= bx1, by0 <= CY <= by1
        cmp bx0
        lda CX+1
        sbc bx0+1
        bcc .hn
        lda bx1
        cmp CX
        lda bx1+1
        sbc CX+1
        bcc .hn
        lda CY
        cmp by0
        bcc .hn
        lda by1
        cmp CY
        bcc .hn
        sec                         ; its size: across + down
        lda bx1
        sbc bx0
        sta tmp
        lda bx1+1
        sbc bx0+1
        sta tmp+1
        sec
        lda by1
        sbc by0
        clc
        adc tmp
        sta tmp
        lda tmp+1
        adc #0
        sta tmp+1
        lda tmp                     ; less than the best so far?
        cmp best
        lda tmp+1
        sbc best+1
        bcs .hn
        lda tmp
        sta best
        lda tmp+1
        sta best+1
        lda bi
        sec
        sbc #NFRAME
        sta SEL
.hn:    ldx bi
        inx
        bra .hb
.hdone: rts

; body X's box: its particles' pixels (on the stage: rows in a byte), its
; kind's KGROW more each way, kept on the screen
bodybox:
        ldy BKIND,x
        lda KGROW,y
        sta grow
        lda BFIRST,x
        tay
        inx
        cpx nb
        beq +
        lda BFIRST,x
        bra ++
+       lda np
++      sta t0+2
        lda #$ff
        sta bx0
        sta bx0+1
        sta by0
        lda #0
        sta bx1
        sta bx1+1
        sta by1
-       lda PXL,y
        cmp bx0
        lda PXH,y
        sbc bx0+1
        bcs +
        lda PXL,y
        sta bx0
        lda PXH,y
        sta bx0+1
+       lda bx1
        cmp PXL,y
        lda bx1+1
        sbc PXH,y
        bcs +
        lda PXL,y
        sta bx1
        lda PXH,y
        sta bx1+1
+       lda PYL,y
        cmp by0
        bcs +
        sta by0
+       lda by1
        cmp PYL,y
        bcs +
        lda PYL,y
        sta by1
+       iny
        cpy t0+2
        bne -
        sec                         ; grown by KGROW, kept on the screen
        lda bx0
        sbc grow
        sta bx0
        lda bx0+1
        sbc #0
        sta bx0+1
        bpl +
        lda #0
        sta bx0
        sta bx0+1
+       clc
        lda bx1
        adc grow
        sta bx1
        lda bx1+1
        adc #0
        sta bx1+1
        beq +
        lda bx1
        cmp #<W
        bcc +
        lda #<(W - 1)
        sta bx1
+       sec
        lda by0
        sbc grow
        bcs +
        lda #0
+       sta by0
        clc
        lda by1
        adc grow
        cmp #H
        bcc +
        lda #H - 1
+       sta by1
        rts

; the keys typed: SPACE runs or stops; running, R from the start; editing,
; the table's
keys:   ldy #8
.k:     lda $d610
        bne +
        rts
+       sta $d610
        +show_is_quit
        bne +
        jmp leave
+       phy
        jsr key
        ply
        dey
        bne .k
        rts

key:    sta kk
        cmp #$20
        bne +
        lda MODE
        beq ++
        jmp to_edit
++      jmp to_run
+       lda MODE
        beq .edit
        lda kk
        ora #$20
        cmp #$72
        bne +
        lda #1
        sta reset_req
+       rts
.edit:  ldx #0
-       lda KEYS,x
        cmp kk
        beq +
        inx
        cpx #NKEYS
        bne -
        rts
+       txa
        asl
        tax
        jmp (KEYGO,x)

KEYS:   !byte $11, $91, $1d, $9d, $2c, $2e, $3c, $3e, $2d, $2b, $14, $66, $46, $74, $54, $67, $47, $6c, $4c, $93
NKEYS = * - KEYS
KEYGO:  !word k_down, k_up, k_right, k_left, k_turnl, k_turnr, k_nudgel, k_nudger, k_smaller, k_bigger, k_del
        !word k_fix, k_fix, k_target, k_target, k_goal, k_goal, k_level1, k_level1, k_clear

k_down: lda #1
        jmp addy
k_up:   lda #$ff
        jmp addy
k_right:
        lda #1
        jmp addx
k_left: lda #$ff
        jmp addx
k_turnl:
        lda #$f8
        bra turn
k_turnr:
        lda #8
        bra turn
k_nudgel:
        lda #$ff
        bra turn
k_nudger:
        lda #1
; the part the keys act on, turned by A (256 a turn)
turn:   sta kk
        jsr selp
        bcs +
        jsr backup
        ldy #6
        lda (pp),y
        clc
        adc kk
        sta (pp),y
        jmp rebuild
+       rts

; pp = the part the keys act on, carry clear; carry set if none
selp:   lda SEL
        cmp level
        bcs +
        jsr partptr
        clc
+       rts

k_smaller:
        lda #$ff
        bra resize
k_bigger:
        lda #1
; its size the next of its kind's sizes, up or down (A: 1 or -1)
resize: sta kk
        jsr selp
        bcs .rno
        ldy #0
        lda (pp),y
        tax
        lda KNS,x
        sta tmp+1                   ; its kind's sizes
        lda KSZAT,x
        sta tmp                     ;   the first's place
        ldy #7
        lda (pp),y
        ldx tmp
        ldy #0
-       cmp KSZ,x                   ; Y: its size's place among them
        beq +
        inx
        iny
        cpy tmp+1
        bne -
        rts
+       tya
        clc
        adc kk
        cmp tmp+1                   ; (-1 is $ff: past the last too)
        bcs .rno
        clc
        adc tmp
        tax
        jsr backup
        lda KSZ,x
        ldy #7
        sta (pp),y
        jmp rebuild
.rno:   rts

k_del:  jsr selp
        bcs +
        lda SEL
        jmp delete_part
+       rts

k_fix:  jsr selp                    ; (fixed: for the puzzle; the editor marks it grey)
        bcs +
        ldy #1
        lda (pp),y
        eor #FIXED
        sta (pp),y
+       rts

k_target:                           ; the target: this part (no other); again, none
        jsr selp
        bcs .tno
        jsr backup
        ldy #1
        lda (pp),y
        and #TARGET
        sta kk
        ldx #0
-       cpx level
        beq +
        txa
        jsr partptr
        ldy #1
        lda (pp),y
        and #$ff - TARGET
        sta (pp),y
        inx
        bra -
+       lda kk
        bne +
        lda SEL
        jsr partptr
        ldy #1
        lda (pp),y
        ora #TARGET
        sta (pp),y
+       jmp rebuild
.tno:   rts

k_goal: jsr backup                  ; the goal's box, its size kept, around the cursor (on the stage)
        lda level
        jsr partptr
        sec
        ldy #4
        lda (pp),y
        ldy #0
        sbc (pp),y
        sta tmp                     ; across
        sec
        ldy #6
        lda (pp),y
        ldy #2
        sbc (pp),y
        sta tmp+1                   ; down
        lda tmp
        lsr
        sta kk
        sec
        lda CX
        sbc kk
        sta nx
        lda CX+1
        sbc #0
        sta nx+1
        bmi .x4
        bne +
        lda nx
        cmp #4
        bcs +
.x4:    lda #4
        sta nx
        lda #0
        sta nx+1
+       sec                         ; at most 315 - across
        lda #<315
        sbc tmp
        sta qq
        lda #>315
        sbc #0
        sta qq+1
        lda qq
        cmp nx
        lda qq+1
        sbc nx+1
        bcs +
        lda qq
        sta nx
        lda qq+1
        sta nx+1
+       lda tmp+1
        lsr
        sta kk
        sec
        lda CY
        sbc kk
        bcc +
        cmp #4
        bcs ++
+       lda #4
++      sta ny
        lda #195
        sec
        sbc tmp+1
        cmp ny
        bcs +
        sta ny
+       ldy #0
        lda nx
        sta (pp),y
        iny
        lda nx+1
        sta (pp),y
        iny
        lda ny
        sta (pp),y
        iny
        lda #0
        sta (pp),y
        iny
        clc
        lda nx
        adc tmp
        sta (pp),y
        iny
        lda nx+1
        adc #0
        sta (pp),y
        iny
        clc
        lda ny
        adc tmp+1
        sta (pp),y
        iny
        lda #0
        sta (pp),y
        jmp rebuild

k_level1:
        jsr backup
        +dma dma_level1
        bra k_cleared
k_clear:                            ; no parts; the goal kept
        jsr backup
        lda level
        jsr partptr
        ldy #7
-       lda (pp),y
        sta level+1,y
        dey
        bpl -
        lda #0
        sta level
k_cleared:
        lda #$ff
        sta HELD
        sta SEL
        lda #0
        sta STICKY
        jmp rebuild

; the buttons, editing: the right turns the part by 16; the left picks up
; the part under the cursor, or a new one from the tray, or runs; held, it
; follows the cursor; let go (or, picked up by a click, the next click) it
; is put down, over the tray removed
drag:   lda press
        and #2
        beq +
        lda #16
        jsr turn
+       lda HELD
        cmp #$ff
        bne .held
        lda press
        and #1
        beq .out
        jsr tray_at
        bcc .pick
        cmp #NTRAY - 1
        bne +
        jmp to_run
+       jmp new_part
.pick:  lda SEL
        cmp #$ff
        beq .out
        sta HELD
        jsr grip
.out:   rts
.held:  lda STICKY
        bne .sticky
        lda BUTTONS
        and #1
        bne .follow
        lda MOVED
        bne .drop
        lda #1
        sta STICKY
        bra .follow
.sticky:
        lda press
        and #1
        beq .follow
.drop:  jsr in_tray
        bcc +
        lda HELD
        jsr delete_part
+       lda #$ff
        sta HELD
        lda #0
        sta STICKY
        rts
.follow:
        clc                         ; its anchor: the cursor and the offset
        lda CX
        adc OFFX
        sta nx
        lda CX+1
        adc OFFX+1
        sta nx+1
        clc
        lda CY
        adc OFFY
        sta ny
        lda #0
        adc OFFY+1
        sta ny+1
        bne .out                    ; (rows 0 to 255)
        lda HELD
        jsr partptr
        ldy #2
        lda (pp),y
        cmp nx
        bne +
        iny
        lda (pp),y
        cmp nx+1
        bne +
        iny
        lda (pp),y
        cmp ny
        beq .out
+       jsr backup
        ldy #2
        lda nx
        sta (pp),y
        iny
        lda nx+1
        sta (pp),y
        iny
        lda ny
        sta (pp),y
        iny
        lda #0
        sta (pp),y
        jsr rebuild
        bcs +                       ; (it does not go there: it stays)
        lda #1
        sta MOVED
+       rts

; the held part's anchor less the cursor; not moved, not on the cursor by itself
grip:   lda HELD
        jsr partptr
        sec
        ldy #2
        lda (pp),y
        sbc CX
        sta OFFX
        iny
        lda (pp),y
        sbc CX+1
        sta OFFX+1
        sec
        iny
        lda (pp),y
        sbc CY
        sta OFFY
        iny
        lda (pp),y
        sbc #0
        sta OFFY+1
        lda #0
        sta MOVED
        sta STICKY
        rts

; the tray's icon under the cursor: carry set, A its place
tray_at:
        lda CY
        cmp #TRAY_Y
        bcc .ano
        cmp #TRAY_Y + 14
        bcs .ano
        lda CX+1
        bne .ano
        sec
        lda CX
        sbc #TRAY_X
        bcc .ano
        sta tmp
        and #TRAY_STEP - 1
        cmp #14
        bcs .ano
        lda tmp
        lsr
        lsr
        lsr
        lsr
        cmp #NTRAY
        bcs .ano
        sec
        rts
.ano:   clc
        rts

; the cursor over the tray (a part put down there goes): carry set
in_tray:
        lda CY
        cmp #TRAY_Y + 16
        bcs .ino
        lda CX+1
        bne .ino
        lda CX
        cmp #TRAY_X + TRAY_STEP * NTRAY
        bcs .ino
        sec
        rts
.ino:   clc
        rts

; a new part of kind A, from the tray: after the others, held
new_part:
        sta kind
        lda level
        cmp #MAXPARTS
        bcs .nno
        jsr backup
        lda level
        jsr partptr                 ; (where the goal is: the goal 8 bytes on)
        ldy #7
-       lda (pp),y
        pha
        dey
        bpl -
        ldy #8
-       pla
        sta (pp),y
        iny
        cpy #16
        bne -
        ldy #0                      ; its kind, no flags
        lda kind
        sta (pp),y
        iny
        lda #0
        sta (pp),y
        lda CX+1                    ; its anchor: the cursor, but 48 in and 40 down at least
        bne +
        lda CX
        cmp #48
        bcs +
        lda #48
        ldx #0
        bra ++
+       lda CX
        ldx CX+1
++      ldy #2
        sta (pp),y
        iny
        txa
        sta (pp),y
        lda CY
        cmp #40
        bcs +
        lda #40
+       iny
        sta (pp),y
        iny
        lda #0
        sta (pp),y
        iny
        sta (pp),y                  ; turned 0
        iny
        ldx kind
        lda KDEF,x                  ; its size
        sta (pp),y
        lda level
        sta HELD
        inc level
        jsr grip
        jsr rebuild
        bcc .nno
        lda #$ff                    ; (no room for it)
        sta HELD
.nno:   rts

; part A removed: the parts after it and the goal 8 bytes back
delete_part:
        pha
        jsr backup
        pla
        jsr partptr
        clc
        lda pp
        adc #8
        sta qq
        lda pp+1
        adc #0
        sta qq+1
        ldy #0
-       lda (qq),y
        sta (pp),y
        inw pp
        inw qq
        lda qq
        cmp #<(level + LEVELSIZE)
        bne -
        lda qq+1
        cmp #>(level + LEVELSIZE)
        bne -
        dec level
        lda #$ff
        sta HELD
        sta SEL
        lda #0
        sta STICKY
        jmp rebuild

; pp = part A's bytes (A the count of parts: the goal's) (keeps X, Y)
partptr:
        sta pp
        lda #0
        sta pp+1
        asl pp
        rol pp+1
        asl pp
        rol pp+1
        asl pp
        rol pp+1
        clc
        lda pp
        adc #<(level + 1)
        sta pp
        lda pp+1
        adc #>(level + 1)
        sta pp+1
        rts

backup: +dma dma_backup
        rts

; after a change to the level's bytes (backup has them as they were): if
; the level fits the tables and its parts are on the stage, built and its
; stage drawn, carry clear; else as it was, carry set
rebuild:
        jsr fits
        bcs +
        jsr build
        bcs +
        jsr stage
        clc
        rts
+       +dma dma_restore
        jsr build
        jsr stage
        sec
        rts

; the level's particles, capsules and links within the tables (and the
; frame's): carry clear
fits:   lda level
        cmp #MAXPARTS + 1
        bcc +
        rts
+       sta cnt
        lda #FNP
        sta fsp
        lda #FNC
        sta fsc
        lda #FNL
        sta fsl
        lda #0
        sta fsp+1
        sta fsc+1
        sta fsl+1
        lda #<(level + 1)
        sta pp
        lda #>(level + 1)
        sta pp+1
.fp:    lda cnt
        beq .fsum
        ldy #7
        lda (pp),y
        sta t0
        ldy #0
        lda (pp),y
        cmp #NKINDS - 1             ; (no frame in a level)
        bcc +
        rts
+       tax
        jsr entry_of
        tax
        clc
        lda fsp
        adc E_NP,x
        sta fsp
        bcc +
        inc fsp+1
+       clc
        lda fsc
        adc E_NC,x
        sta fsc
        bcc +
        inc fsc+1
+       clc
        lda fsl
        adc E_NL,x
        sta fsl
        bcc +
        inc fsl+1
+       clc
        lda pp
        adc #8
        sta pp
        bcc +
        inc pp+1
+       dec cnt
        bra .fp
.fsum:  lda fsp+1
        bne .fno
        lda fsp
        cmp #NPMAX + 1
        bcs .fno
        lda fsc+1
        bne .fno
        lda fsc
        cmp #NCMAX + 1
        bcs .fno
        lda fsl+1
        bne .fno
        clc
        rts
.fno:   sec
        rts

; ------------------------------------------------------------ the marks
!zone marks
; editing: the box of the part the keys act on (grey if fixed); running:
; the stop sign over the run icon, and a box inside the goal's when it is
; solved; then the cursor
marks:  lda MODE
        bne .run
        jsr hover
        jsr selp
        bcs .cursor
        ldy #1
        lda (pp),y
        and #FIXED
        beq +
        lda #C_POST
        bra ++
+       lda #C_TEXT
++      sta lcol
        lda SEL
        clc
        adc #NFRAME
        tax
        jsr bodybox
        jsr boxlines
        bra .cursor
.run:   lda #<(TRAY_X + TRAY_STEP * (NTRAY - 1))
        sta px
        lda #>(TRAY_X + TRAY_STEP * (NTRAY - 1))
        sta px+1
        lda #TRAY_Y
        sta py
        lda #4
        sta spr
        jsr blit
        lda STATE+2
        beq .cursor
        lda #C_GOAL
        sta lcol
        clc
        lda goalx0
        adc #2
        sta bx0
        lda goalx0+1
        adc #0
        sta bx0+1
        sec
        lda goalx1
        sbc #2
        sta bx1
        lda goalx1+1
        sbc #0
        sta bx1+1
        lda goaly0
        clc
        adc #2
        sta by0
        lda goaly1
        sec
        sbc #2
        sta by1
        jsr boxlines
.cursor:
        lda CX
        sta px
        lda CX+1
        sta px+1
        lda CY
        sta py
        lda #3
        sta spr
        lda #0
        jmp fitblit

; the box (bx0, by0) to (bx1, by1): four lines a pixel wide in lcol
boxlines:
        lda #1
        sta lth
        lda by0
        sta ly0
        sta ly1
        jsr .row
        lda by1
        sta ly0
        sta ly1
        jsr .row
        lda bx0
        sta lx0
        sta lx1
        lda bx0+1
        sta lx0+1
        sta lx1+1
        jsr .col
        lda bx1
        sta lx0
        sta lx1
        lda bx1+1
        sta lx0+1
        sta lx1+1
.col:   lda by0
        sta ly0
        lda by1
        sta ly1
        jmp line
.row:   lda bx0
        sta lx0
        lda bx0+1
        sta lx0+1
        lda bx1
        sta lx1
        lda bx1+1
        sta lx1+1
        jmp line

; ------------------------------------------------------------ lines (DELVE's)
!zone line
; a line from (lx0, ly0) to (lx1, ly1) in lcol, lth thick: lth lines side by
; side, each from point to point by whole pixels, the frame buffer's address
; going along; nothing if longer than 127 either way
line:   sec
        lda lx1
        sbc lx0
        sta adx
        lda lx1+1
        sbc lx0+1
        beq .right
        cmp #$ff
        bne .none
        lda #$ff
        sta sx
        sec
        lda #0
        sbc adx
        sta adx
        beq .none
        bra +
.right: lda #1
        sta sx
+       lda adx
        bmi .none
        sec
        lda ly1
        sbc ly0
        bcs .down
        eor #$ff
        adc #1
        sta ady
        lda #$ff
        sta sy
        bra +
.down:  sta ady
        lda #1
        sta sy
+       lda ady
        bpl +
.none:  rts
+       lda lth
        lsr
        eor #$ff
        clc
        adc #1
        sta lo
        lda lth
        sta lk
.each:  lda lx0
        sta xs
        lda lx0+1
        sta xs+1
        lda ly0
        sta ys
        lda adx
        cmp ady
        bcc .tall
        clc
        lda ys
        adc lo
        sta ys
        bra .addr
.tall:  clc
        lda xs
        adc lo
        sta xs
        lda lo
        bpl +
        lda xs+1
        adc #$ff
        sta xs+1
        bra .addr
+       lda xs+1
        adc #0
        sta xs+1
.addr:  lda xs+1
        lsr
        lda xs
        ror
        lsr
        lsr
        asl
        tay
        lda ys
        sta lp
        lda #0
        asl lp
        rol
        asl lp
        rol
        asl lp
        rol
        sta lp+1
        lda xs
        and #7
        sta xl
        ora lp
        clc
        adc COLBASE,y
        sta lp
        lda lp+1
        adc COLBASE+1,y
        sta lp+1
        ldz #0
        lda adx
        cmp ady
        bcc .steep
        lsr
        sta err
        ldx adx
        inx
-       lda lcol
        sta [lp],z
        sec
        lda err
        sbc ady
        bcs +
        adc adx
        sta err
        jsr .stepy
        bra ++
+       sta err
++      jsr .stepx
        dex
        bne -
        bra .next
.steep: lda ady
        lsr
        sta err
        ldx ady
        inx
-       lda lcol
        sta [lp],z
        sec
        lda err
        sbc adx
        bcs +
        adc ady
        sta err
        jsr .stepx
        bra ++
+       sta err
++      jsr .stepy
        dex
        bne -
.next:  inc lo
        dec lk
        beq +
        jmp .each
+       rts
.stepy: lda sy
        bmi +
        clc
        lda lp
        adc #8
        sta lp
        bcc ++
        inc lp+1
        rts
+       sec
        lda lp
        sbc #8
        sta lp
        bcs ++
        dec lp+1
++      rts
.stepx: lda sx
        bmi .left
        inc xl
        lda xl
        and #7
        beq +
        inw lp
        rts
+       clc
        lda lp
        adc #<1593
        sta lp
        lda lp+1
        adc #>1593
        sta lp+1
        rts
.left:  lda xl
        and #7
        beq +
        dew lp
        dec xl
        rts
+       sec
        lda lp
        sbc #<1593
        sta lp
        lda lp+1
        sbc #>1593
        sta lp+1
        dec xl
        rts

; ------------------------------------------------------------ pictures
!zone blit
; picture spr with its corner at (px, py): a DMA job a column, 0 left out
blit:   ldx spr
        lda SPRLO,x
        sta dma_blit + J_SRC
        lda SPRHI,x
        sta dma_blit + J_SRC + 1
        lda SPRH,x
        sta dma_blit + J_N
        lda SPRW,x
        sta bw
        lda py
        sta by8
        lda #0
        asl by8
        rol
        asl by8
        rol
        asl by8
        rol
        sta by8+1
.col:   lda px+1
        lsr
        lda px
        ror
        lsr
        lsr
        asl
        tay
        lda px
        and #7
        ora by8
        clc
        adc COLBASE,y
        sta dma_blit + J_DST
        lda by8+1
        adc COLBASE+1,y
        sta dma_blit + J_DST + 1
        +dma dma_blit
        ldx spr
        clc
        lda dma_blit + J_SRC
        adc SPRH,x
        sta dma_blit + J_SRC
        bcc +
        inc dma_blit + J_SRC + 1
+       inw px
        dec bw
        bne .col
        rts

read_clock:
-       ldy $dd05
        ldx $dd04
        cpy $dd05
        bne -
        rts

; ------------------------------------------------------------------ data
zsave:  !fill 4
t_noram:  !text "TINKER NEEDS A CORE WITH 512K OF CHIP RAM.", 13, 0
t_nomcp:  !text "TINKER NEEDS THE M65-MCP.", 13, 0
t_old:    !text "TINKER NEEDS MCP-4: THIS CORE'S M65-MCP IS OLDER.", 13, 0

c_place: !32 (1 << 16) | PLACE_AT
c_step:  !32 (STEPS << 16) | STEP_AT
SPRW:   !byte 11, 9, 3, 7, 14       ; the ball, the light ball, a pivot, the cursor, the stop sign
SPRH:   !byte 11, 9, 3, 10, 14
SPRR:   !byte 5, 4, 1, 0, 0
SPRLO:  !byte <SBALL, <SLIGHT, <SPIVOT, <SCURSOR, <SSTOP
SPRHI:  !byte >SBALL, >SLIGHT, >SPIVOT, >SCURSOR, >SSTOP
COLBASE:
!for .c, 0, 39 {
        !word .c * 1600
}
va:     !word 0
vb:     !word 0
wpos:   !byte 0
goalx0: !word 0
goaly0: !byte 0
goalx1: !word 0
goaly1: !byte 0

!macro job .n, .src, .sfrac, .sint, .dst, .dint, .hold, .skip, .cmd {
        !byte $0b, $80, .src >> 20, $81, .dst >> 20, $82, .sfrac, $83, .sint, $84, $00, $85, .dint, $86, $00, .skip, $00
        !byte .cmd
        !word .n
        !word .src & $ffff
        !byte (.src >> 16) & 15
        !word .dst & $ffff
        !byte (.dst >> 16) & 15
        !byte .hold
        !word 0
}
dma_prog:                           ; the programs into MPLOAD, its address held
        +job PROGLEN, programs, 0, 1, MCP + $128, 1, 8, $06, $00
dma_contacts:                       ; the contacts into VINDATA, its address held (pairs sets the count)
        +job 16, CBUF, 0, 1, MCP, 1, 8, $06, $00
dma_stage:                          ; the stage into a frame buffer
        +job 64000, STAGE, 0, 1, FB0, 1, 0, $06, $00
dma_sheet:                          ; the sheet into the stage
        +job 64000, SHEET, 0, 1, STAGE, 1, 0, $06, $00
dma_blit:                           ; a column of a picture: blit fills it in
        +job 1, SBALL, 0, 1, FB0, 8, 0, $07, $00
dma_backup:                         ; the level's bytes as they were before a change
        +job LEVELSIZE, level, 0, 1, level_old, 1, 0, $06, $00
dma_restore:
        +job LEVELSIZE, level_old, 0, 1, level, 1, 0, $06, $00
dma_level1:
        +job LEVELSIZE, level1, 0, 1, level, 1, 0, $06, $00
dma_zero:                           ; the window's 2 KB = 0
        !byte $0b, $81, MCP >> 20, $00
        !byte $03
        !word 2048
        !word 0
        !byte 0
        !word $f800
        !byte $0d
        !byte 0
        !word 0

        +show_data
programs: !binary "tinker_prog.bin"
palette:  !binary "tinker_pal.bin"
level1:   !binary "level1.bin"
          !fill LEVELSIZE - (* - level1)
level:    !fill LEVELSIZE           ; the level being edited
level_old: !fill LEVELSIZE
!source "tinker_data.inc"
PXL:    !fill NPMAX
PXH:    !fill NPMAX
PYL:    !fill NPMAX
PYH:    !fill NPMAX
PFC:    !fill NPMAX
PROWL:  !fill NPMAX
PROWH:  !fill NPMAX
CA:     !fill NCMAX
CB:     !fill NCMAX
CR:     !fill NCMAX
CST:    !fill NCMAX
CBODY:  !fill NCMAX
BX0L:   !fill NCMAX
BX0H:   !fill NCMAX
BX1L:   !fill NCMAX
BX1H:   !fill NCMAX
BY0L:   !fill NCMAX
BY0H:   !fill NCMAX
BY1L:   !fill NCMAX
BY1H:   !fill NCMAX
BKIND:  !fill 64
BFIRST: !fill 64
CBUF:   !fill 16 * 256
!if * > SCR0 {
        !error "the program runs into the screen RAM"
}

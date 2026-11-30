; memtest.asm - MEMTEST: a test of the 128 KB of extended memory,
; $60000-$7FFFF, of a core built with 512 KB of chip RAM. README.md has
; what it tests and how to read what it prints.
;
;   acme -f cbm -I . -o memtest.prg memtest.asm     then LOAD "MEMTEST" and RUN
;
; It writes all of that memory, so MEMM's modules are gone after it (it
; asks first if MEMM is there): BOOT loads them again.
;
; -DFAULT=1 builds a MEMTEST that damages what it tests, to show that the
; tests notice: a flipped bit at $6A123 in the random data, a wrong byte at
; $7FFFF in the march, and a write to $41234, which is not extended memory.
;
; How it is built. A pass runs with interrupts off and with the base page
; at the program's own (bpage), where the pointers into the memory are.
; Everything a pass writes outside the extended memory is between vars and
; vars_end, both on a page boundary; the rest of $00200-$5FFFF is summed
; before and after the tests, so nothing between the two sums may write
; anywhere else (no KERNAL, no code that changes itself). The results are
; printed when the pass is over, with the base page back at 0.

!cpu m65
!source "memm.inc"

CHROUT  = $ffd2
GETIN   = $ffe4

TESTS   = 7                     ; the tests that count errors
KEPT    = 4                     ; the errors of each that are kept to be shown

; the base page (offsets into bpage)
p       = $10                   ; the place in extended memory (4 bytes)
q       = $14                   ; a place in the lower memory (4 bytes)
m       = $18                   ; a place in the window of the map (2 bytes)
val     = $1a                   ; what is written
want    = $1b                   ; what should be read
got     = $1c                   ; what was read
eoff    = $1d                   ; where: the low byte of the address
key     = $1e                   ; own address: what the page adds to a byte
seed    = $20                   ; the random numbers (2 bytes)
s1      = $22                   ; the sum of the lower memory (2 bytes)
s2      = $24                   ; and the sum of its sums (2 bytes)
w       = $26                   ; the window of the map, 0-15
mapa    = $27
maph    = $28
endp    = $29                   ; a sum's end: page (1 byte), bank (1 byte)

; p at $60000, Z = 0
!macro first {
        lda #0
        sta p
        sta p + 1
        sta p + 3
        lda #6
        sta p + 2
        ldz #0
}

; to the next byte, and to .loop until $7FFFF is done (A and Y are kept)
!macro next .loop {
        inz
        bne .loop
        inc p + 1
        bne .loop
        inc p + 2
        ldx p + 2
        cpx #8
        bne .loop
}

; p at $7FF00, Z = $FF
!macro last {
        lda #0
        sta p
        sta p + 3
        lda #$ff
        sta p + 1
        lda #7
        sta p + 2
        ldz #$ff
}

; to the byte before, and to .loop until $60000 is done
!macro previous .loop {
        dez
        cpz #$ff
        bne .loop
        dec p + 1
        ldx p + 1
        cpx #$ff
        bne .loop
        dec p + 2
        ldx p + 2
        cpx #5
        bne .loop
}

; p and Z at one address
!macro at .address {
        lda #0
        sta p
        sta p + 3
        lda #(.address >> 8) & $ff
        sta p + 1
        lda #.address >> 16
        sta p + 2
        ldz #.address & $ff
}

; the next random byte in A (a 16-bit xorshift: 7, 9, 8)
!macro random {
        lda seed + 1
        lsr
        lda seed
        ror
        eor seed + 1
        sta seed + 1
        ror
        eor seed
        sta seed
        eor seed + 1
        sta seed + 1
}

!macro print .text {
        ldx #<.text
        ldy #>.text
        jsr print
}

* = $2001
        !word +, 10             ; 10 SYS 8208
        !byte $9e
        !text "8208"
        !byte 0
+       !word 0

* = $2010
        lda #65                 ; 40 MHz: a memory that is too slow shows there
        sta $00
        lda #$47                ; the VIC-IV's registers
        sta $d02f
        lda #$53
        sta $d02f
        jsr nokeys
        +print t_title

        ; is the memory there? A core with 384K drops what is written to it.
        jsr enter
        +at $60000
        jsr probe
        bcs +
        +at $7ffff
        jsr probe
+       php
        jsr leave
        plp
        bcc +
        +print t_none
        rts

        ; MEMM's header at $60000: ask before it is erased
+       jsr enter
        +at $60000
        ldx #0
-       lda [p],z
        cmp t_memm,x
        bne +
        inz
        inx
        cpx #4
        bne -
+       stx count
        jsr leave
        lda count
        cmp #4
        bne start
        +print t_ask
-       jsr getkey
        beq -
        and #$df                ; (y from the key queue, Y from the KERNAL)
        cmp #$59
        beq +
        +print t_no
        rts
+       +print t_yes

start:  lda #0
        ldx #2
-       sta passes,x
        sta total,x
        dex
        bpl -

pass:   jsr enter
        ldx #TESTS * 4 - 1      ; this pass's errors: none yet
        lda #0
-       sta errors,x
        dex
        bpl -
        ldx #3
-       sta blocks,x
        dex
        bpl -
        sta lower
        sta cur

        jsr sum                 ; the lower memory before the tests
        lda s1
        sta before
        lda s1 + 1
        sta before + 1
        lda s2
        sta before + 2
        lda s2 + 1
        sta before + 3

        jsr patterns            ; test 0
        inc cur
        jsr address             ; test 1
        inc cur
        jsr randoms             ; test 2
        inc cur
        jsr march               ; test 3
        inc cur
        jsr dmafill             ; test 4
        inc cur
        jsr dmacopy             ; test 5
        inc cur
        jsr mapped              ; test 6

!ifdef FAULT {
        lda #$00                ; a write that is not to extended memory
        sta q
        sta q + 3
        lda #$12
        sta q + 1
        lda #$04
        sta q + 2
        ldz #$34
        lda [q],z
        eor #$ff
        sta [q],z
}
        jsr sum                 ; the lower memory after them
        ldx #0
        lda s1
        cmp before
        bne +
        lda s1 + 1
        cmp before + 1
        bne +
        lda s2
        cmp before + 2
        bne +
        lda s2 + 1
        cmp before + 3
        beq ++
+       inx
++      stx lower

        lda passes              ; the VIC-IV: in the first pass only (it shows)
        ora passes + 1
        ora passes + 2
        bne +
        jsr vic
+       jsr leave

        inc passes
        bne +
        inc passes + 1
        bne +
        inc passes + 2
+       jsr report
        jsr getkey
        lbeq pass

        ; a key: leave the memory empty, and say how it went
        jsr enter
        lda #0
        jsr fill
        jsr leave
        jsr nokeys
        +print t_line
        +print t_stopped
        ldx #2
-       lda passes,x
        sta number,x
        dex
        bpl -
        jsr decimal
        ldx #<t_passes
        ldy #>t_passes
        lda passes + 1
        ora passes + 2
        bne +
        lda passes
        cmp #1
        bne +
        ldx #<t_pass1
        ldy #>t_pass1
+       jsr print
        lda total
        ora total + 1
        ora total + 2
        bne +
        +print t_noerrors
        jmp ++
+       ldx #2
-       lda total,x
        sta number,x
        dex
        bpl -
        jsr decimal
        ldx #<t_errors
        ldy #>t_errors
        lda total + 1
        ora total + 2
        bne +
        lda total
        cmp #1
        bne +
        ldx #<t_error
        ldy #>t_error
+       jsr print
++      +print t_cleared
        rts

; ---------------------------------------------------------------- the tests

; interrupts off and the base page here; and back
enter:  sei
        lda #>bpage
        tab
        rts

leave:  lda #0
        tab
        ldz #0
        cli
        rts

; is there memory at p, Z? Carry set: no. (What was there is put back.)
probe:  lda [p],z
        tax
        lda #$55
        sta [p],z
        lda [p],z
        cmp #$55
        bne +
        lda #$aa
        sta [p],z
        lda [p],z
        cmp #$aa
        bne +
        txa
        sta [p],z
        clc
        rts
+       sec
        rts

; A to all of the memory
fill:   sta val
        +first
        lda val
-       sta [p],z
        +next -
        rts

; is all of it A?
verify: sta want
        +first
-       lda [p],z
        cmp want
        beq +
        jsr bad
+       +next -
        rts

; a byte that is not what it should be: A what was read, want what was
; expected, at p and Z (bad) or p and Y (bady). Keeps X, Y and Z.
bady:   sty eoff
        bra +
bad:    stz eoff
+       sta got
        phx
        phy
        ldx cur
        inc errors,x
        bne +
        inc errors + TESTS,x
        bne +
        inc errors + 2 * TESTS,x
+       lda kept,x
        cmp #KEPT
        bcs +
        asl                     ; five bytes each
        asl
        clc
        adc kept,x
        adc first5,x
        tay
        lda eoff
        sta list,y
        lda p + 1
        sta list + 1,y
        lda p + 2
        sta list + 2,y
        lda want
        sta list + 3,y
        lda got
        sta list + 4,y
        inc kept,x
+       lda p + 2               ; its 4 KB, one block RAM of the FPGA: 0-31
        lsr
        lda p + 1
        ror
        lsr
        lsr
        lsr
        pha
        and #7
        tay
        pla
        lsr
        lsr
        lsr
        tax
        lda blocks,x
        ora bits,y
        sta blocks,x
        ply
        plx
        rts

; test 0: every byte holds $00, $FF, $55 and $AA
patterns:
        lda #$00
        jsr +
        lda #$ff
        jsr +
        lda #$55
        jsr +
        lda #$aa
+       pha
        jsr fill
        pla
        jmp verify

; test 1: every byte holds a number made of its own address, then the
; opposite: a byte that is another byte as well, or none, shows
address:
        lda #$00
        jsr +
        lda #$ff
+       sta val
        jsr ownfill
        jmp ownverify

; what a page's bytes are made of: the page, the bank and val, in key
ownkey: lda p + 2
        and #1
        beq +
        lda #$55
+       eor p + 1
        eor val
        sta key
        rts

ownfill:
        +first
--      jsr ownkey
-       tza
        eor key
        sta [p],z
        inz
        bne -
        inc p + 1
        bne --
        inc p + 2
        ldx p + 2
        cpx #8
        bne --
        rts

ownverify:
        +first
--      jsr ownkey
-       tza
        eor key
        sta want
        lda [p],z
        cmp want
        beq +
        jsr bad
+       inz
        bne -
        inc p + 1
        bne --
        inc p + 2
        ldx p + 2
        cpx #8
        bne --
        rts

; test 2: random numbers, other ones in every pass, twice
randoms:
        lda passes
        eor #$e1
        ora #1
        ldx passes + 1
        jsr +
        lda passes
        eor #$5e
        ora #1
        tax
        lda passes + 1
        eor #$ed
+       sta start1
        stx start1 + 1
        sta seed
        stx seed + 1
        +first
-       +random
        sta [p],z
        +next -
!ifdef FAULT {
        +at $6a123              ; a bit that does not hold
        lda [p],z
        eor #$01
        sta [p],z
}
        lda start1
        sta seed
        lda start1 + 1
        sta seed + 1
        +first
-       +random
        sta want
        lda [p],z
        cmp want
        beq +
        jsr bad
+       +next -
        rts

; test 3: a march (March C-): up through the memory and down again, every
; byte read and then written with the opposite, with $00/$FF and $55/$AA
march:  lda #$00
        jsr +
        lda #$55
+       sta marchd
        jsr fill                ; up: write d
        lda marchd
        jsr up                  ; up: read d, write not d
!ifdef FAULT {
        +at $7ffff              ; a byte that lost what was written
        lda #$3c
        sta [p],z
}
        lda marchd
        eor #$ff
        jsr up                  ; up: read not d, write d
        lda marchd
        jsr down                ; down: read d, write not d
        lda marchd
        eor #$ff
        jsr down                ; down: read not d, write d
        lda marchd
        jmp verify              ; up: read d

; upwards: read A, write its opposite
up:     sta want
        eor #$ff
        sta val
        +first
-       lda [p],z
        cmp want
        beq +
        jsr bad
+       lda val
        sta [p],z
        +next -
        rts

; downwards: the same
down:   sta want
        eor #$ff
        sta val
        +last
-       lda [p],z
        cmp want
        beq +
        jsr bad
+       lda val
        sta [p],z
        +previous -
        rts

; test 4: the DMA fills it, the CPU reads it
dmafill:
        lda #$a5
        jsr +
        lda #$5a
+       pha
        sta job_from
        lda #$03                ; fill
        sta job_what
        lda #$06
        sta job_tobank
        jsr dma64
        inc job_tobank
        jsr dma64
        pla
        jmp verify

; test 5: the DMA copies the ROM, $20000-$3FFFF, to it, and then its lower
; half to its upper half; the CPU compares
dmacopy:
        lda #$00                ; copy
        sta job_what
        sta job_from
        lda #$02
        sta job_frombank
        lda #$06
        sta job_tobank
        jsr dma64
        inc job_frombank
        inc job_tobank
        jsr dma64
        +first
        lda #$02
        jsr romcompare
        lda #$06                ; from the memory itself
        sta job_frombank
        jsr dma64
        +first
        inc p + 2
        lda #$02

; is p onwards, to $7FFFF, what is in the ROM from bank A onwards?
romcompare:
        sta q + 2
        lda #0
        sta q
        sta q + 1
        sta q + 3
-       lda [q],z
        sta want
        lda [p],z
        cmp want
        beq +
        jsr bad
+       inz
        bne -
        inc q + 1
        bne +
        inc q + 2
+       inc p + 1
        bne -
        inc p + 2
        ldx p + 2
        cpx #8
        bne -
        rts

; a DMA job over 64 KB, as two of 32 KB (a count of 0 is not asked for)
dma64:  lda #$00
        jsr +
        lda #$80
+       sta job_to + 1
        ldx job_what
        bne +
        sta job_from + 1        ; (a copy: from the same place in its bank)
+       lda #0
        sta $d702               ; the job is in bank 0,
        sta $d704               ; megabyte 0
        lda #>job
        sta $d701
        lda #<job
        sta $d705               ; and starts
        rts

; test 6: through the map, as MEMM's modules are called: written by its
; address and read through the window at $6000-$7FFF, 8 KB at a time,
; then written through the window and read by its address
mapped: lda #$00
        sta val
        jsr ownfill
        lda #$00
        jsr window
        lda #$ff
        sta val
        lda #$80
        jsr window
        jmp ownverify

; A = $00: compare what shows at the window with what ownfill wrote;
; $80: write there what ownverify expects
window: sta maphow
        +first
        lda #0
        sta w
---     lda w                   ; the map's offset, in pages:
        lsr                     ; ($60000 + w * $2000 - $6000) / 256 = $5A0 + w * $20
        lsr
        lsr
        sta maph
        lda w
        asl
        asl
        asl
        asl
        asl
        clc
        adc #$a0
        sta mapa
        lda maph
        adc #$05
        ora #$80                ; (block 3, $6000-$7FFF)
        tax
        lda mapa
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        ldz #0
        lda #$00
        sta m
        lda #$60
        sta m + 1
--      jsr ownkey
        ldy #0
        bit maphow
        bmi .write
-       tya
        eor key
        sta want
        lda (m),y
        cmp want
        beq +
        jsr bady
+       iny
        bne -
        beq +
.write  tya
        eor key
        sta (m),y
        iny
        bne .write
+       inc p + 1
        bne +
        inc p + 2
+       inc m + 1
        lda m + 1
        cmp #$80
        bne --
        inc w
        lda w
        cmp #16
        lbne ---
        lda #MEMM_HOME_A        ; the map of a program run from BASIC 65 again
        ldx #MEMM_HOME_X
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        ldz #0
        rts

; the lower memory, $00200-$5FFFF without this program's own variables,
; as two sums: s1 of the bytes, s2 of s1 after every byte
sum:    lda #0
        sta s1
        sta s1 + 1
        sta s2
        sta s2 + 1
        sta q
        sta q + 2
        sta q + 3
        lda #$02
        sta q + 1
        lda #>vars
        ldx #0
        jsr +
        lda #>vars_end
        sta q + 1
        lda #$00
        ldx #6
+       sta endp
        stx endp + 1
        ldz #0
-       lda [q],z
        clc
        adc s1
        sta s1
        bcc +
        inc s1 + 1
+       clc
        adc s2
        sta s2
        lda s1 + 1
        adc s2 + 1
        sta s2 + 1
        inz
        bne -
        inc q + 1
        bne +
        inc q + 2
+       lda q + 1
        cmp endp
        bne -
        lda q + 2
        cmp endp + 1
        bne -
        rts

; the VIC-IV: does it show what is in this memory? A sprite is put over a
; screen that is all filled squares, then all spaces: it must collide with
; the first and not with the second. First with a screen in this program,
; to see that the check works at all, then with screens in four places of
; the extended memory. vicstate: 0 it does, 1 it does not, 2 not tested.
vic:    ldx #9
-       ldy vicreg,x            ; what is changed, to put it back
        lda $d000,y
        sta vicsaved,x
        dex
        bpl -
        lda #160                ; sprite 0, in the middle of the screen,
        sta $d000
        lda #140
        sta $d001
        lda $d010
        and #$fe
        sta $d010
        lda #<pointers          ; its data where the pointer here says
        sta $d06c
        lda #>pointers
        sta $d06d
        lda #$80                ; (pointers of 16 bits)
        sta $d06e
        lda #1
        sta $d015
        lda #0
        sta late
        sta vicstate

        lda #<vscreen           ; the check itself
        sta $d060
        lda #>vscreen
        sta $d061
        lda #0
        sta $d062
        lda #$a0
        jsr ownscreen
        jsr touched
        beq .unsure
        lda #$20
        jsr ownscreen
        jsr untouched
        bne .unsure
        lda late
        bne .unsure

        ldx #3                  ; and the memory
--      stx vplace
        lda #0
        sta p
        sta p + 3
        sta $d060
        lda vpage,x
        sta $d061
        lda vbank,x
        sta $d062
        lda #$a0
        jsr highscreen
        jsr touched
        beq .no
        lda #$20
        jsr highscreen
        jsr untouched
        bne .no
        ldx vplace
        dex
        bpl --
        bra .done
.no     lda #1
        sta vicstate
        bra .done
.unsure lda #2
        sta vicstate
.done   ldx #9
-       ldy vicreg,x
        lda vicsaved,x
        sta $d000,y
        dex
        bpl -
        ldz #0
        rts

; A to the 2048 bytes of the screen in this program
ownscreen:
        ldx #<vscreen
        stx m
        ldx #>vscreen
        stx m + 1
        ldx #8
        ldy #0
-       sta (m),y
        iny
        bne -
        inc m + 1
        dex
        bne -
        rts

; A to the 2048 bytes of the screen in extended memory that vplace names
highscreen:
        ldx vplace
        ldy vpage,x
        sty p + 1
        ldy vbank,x
        sty p + 2
        ldx #8
        ldz #0
-       sta [p],z
        inz
        bne -
        inc p + 1
        dex
        bne -
        rts

; does the sprite touch what the screen shows? Not zero: it does. Where it
; should (touched), that is asked up to eight times: $D01F is empty again
; once anyone has read it, and a monitor that draws the screen reads it.
; Where it should not (untouched), once.
touched:
        lda #8
        bne +
untouched:
        lda #1
+       sta tries
-       jsr frame
        jsr frame
        lda $d01f               ; (reading it empties it)
        jsr frame
        jsr frame
        lda $d01f
        and #1
        bne +
        dec tries
        bne -
+       rts

; waits for the next picture to begin; late is set if none does
frame:  lda #0
        sta wait
        sta wait + 1
        sta wait + 2
-       bit $d011               ; until the raster is past line 255,
        bmi +
        jsr .tick
        bcc -
        rts
+
-       bit $d011               ; and until it is at the top again
        bpl +
        jsr .tick
        bcc -
+       rts
.tick   inc wait
        bne +
        inc wait + 1
        bne +
        inc wait + 2
+       lda wait + 2
        cmp #$10
        bcc +
        sta late
+       rts

; ------------------------------------------------------------- the results

; after a pass: all of it for the first, only what failed for the others,
; then the line that says how far it is
report: lda #0
        sta failed
        ldx #TESTS - 1
-       lda errors,x
        ora errors + TESTS,x
        ora errors + 2 * TESTS,x
        beq +
        inc failed
        clc                     ; all errors so far ($FFFFFF: more than that)
        lda total
        adc errors,x
        sta total
        lda total + 1
        adc errors + TESTS,x
        sta total + 1
        lda total + 2
        adc errors + 2 * TESTS,x
        sta total + 2
        bcc +
        lda #$ff
        sta total
        sta total + 1
        sta total + 2
+       dex
        bpl -
        lda lower
        beq +
        inc failed
        jsr one
+       lda first
        beq +
        lda vicstate
        cmp #1
        bne +
        inc failed
        jsr one
+       lda first
        ora failed
        lbeq .status

        +print t_line
        +print t_pass
        ldx #2
-       lda passes,x
        sta number,x
        dex
        bpl -
        jsr decimal
        jsr newline
        ldx #0
.test   stx count
        lda errors,x
        ora errors + TESTS,x
        ora errors + 2 * TESTS,x
        sta some
        ora first
        lbeq .next
        txa
        asl
        tax
        lda names + 1,x
        tay
        lda names,x
        tax
        jsr print
        lda some
        bne +
        +print t_ok
        jmp .next
+       ldx count
        lda errors,x
        sta number
        lda errors + TESTS,x
        sta number + 1
        lda errors + 2 * TESTS,x
        sta number + 2
        jsr decimal
        ldx #<t_errorsn
        ldy #>t_errorsn
        lda number + 1
        ora number + 2
        bne +
        lda number
        cmp #1
        bne +
        ldx #<t_error1
        ldy #>t_error1
+       jsr print
        ldx count               ; the first of them
        lda first5,x
        sta at
        lda kept,x
        sta left
-       +print t_at
        ldx at
        lda list + 2,x
        ora #$30
        jsr CHROUT
        ldx at
        lda list + 1,x
        jsr hex
        ldx at
        lda list,x
        jsr hex
        +print t_wrote
        ldx at
        lda list + 3,x
        jsr hex
        +print t_read
        ldx at
        lda list + 4,x
        jsr hex
        jsr newline
        lda at
        clc
        adc #5
        sta at
        dec left
        bne -
.next   ldx count
        inx
        cpx #TESTS
        lbne .test

        lda lower
        ora first
        beq ++
        +print t_lower
        lda lower
        bne +
        +print t_ok
        jmp ++
+       +print t_changed
++      lda first
        beq ++
        +print t_vic
        ldx #<t_ok
        ldy #>t_ok
        lda vicstate
        beq +
        ldx #<t_vicno
        ldy #>t_vicno
        cmp #1
        beq +
        ldx #<t_vicunsure
        ldy #>t_vicunsure
+       jsr print
++      lda blocks
        ora blocks + 1
        ora blocks + 2
        ora blocks + 3
        beq .status
        +print t_blocks         ; which of the 32 block RAMs
        ldx #0
--      stx count
        ldy #0
-       sty left
        lda blocks,x
        and bits,y
        beq +
        lda #$58                ; X
        !byte $2c
+       lda #$2e                ; .
        jsr CHROUT
        ldx count
        ldy left
        iny
        cpy #8
        bne -
        inx
        cpx #4
        bne --
        jsr newline

.status lda #0
        sta first
        +print t_line
        +print t_passesn
        ldx #2
-       lda passes,x
        sta number,x
        dex
        bpl -
        jsr decimal
        +print t_errorsso
        ldx #2
-       lda total,x
        sta number,x
        dex
        bpl -
        jsr decimal
        +print t_anykey
        rts

; one more error in total
one:    inc total
        bne +
        inc total + 1
        bne +
        inc total + 2
        bne +
        lda #$ff
        sta total
        sta total + 1
        sta total + 2
+       rts

; the text at X (low), Y (high), up to its 0
print:  stx .p + 1
        sty .p + 2
        ldx #0
.p      lda $ffff,x
        beq +
        jsr CHROUT
        inx
        bne .p
+       rts

newline:
        lda #13
        jmp CHROUT

; A as two hexadecimal digits
hex:    pha
        lsr
        lsr
        lsr
        lsr
        jsr +
        pla
        and #$0f
+       cmp #10
        bcc +
        adc #6
+       adc #$30
        jmp CHROUT

; number (3 bytes) as a decimal number
decimal:
        lda #0
        sta .shown
        ldx #0
--      ldy #$30
-       lda number
        cmp tens,x
        lda number + 1
        sbc tens + 1,x
        lda number + 2
        sbc tens + 2,x
        bcc +
        lda number
        sbc tens,x
        sta number
        lda number + 1
        sbc tens + 1,x
        sta number + 1
        lda number + 2
        sbc tens + 2,x
        sta number + 2
        iny
        bne -
+       cpy #$30
        bne +
        lda .shown
        beq ++
+       sty .shown
        phx
        tya
        jsr CHROUT
        plx
++      inx
        inx
        inx
        cpx #21
        bne --
        lda number
        ora #$30
        jmp CHROUT
.shown  !byte 0

; a key, from the MEGA65's queue of typed keys or from the KERNAL: 0 none
getkey: lda $d610
        beq +
        pha
        jsr nokeys
        pla
        rts
+       jsr GETIN
        cmp #0
        rts

; forgets what was typed
nokeys: ldx #0
-       lda $d610
        beq +
        sta $d610
        dex
        bne -
+
-       jsr GETIN
        cmp #0
        bne -
        rts

tens:   !24 10000000, 1000000, 100000, 10000, 1000, 100, 10
bits:   !byte 1, 2, 4, 8, 16, 32, 64, 128
first5: !for .i, 0, TESTS - 1 { !byte .i * 5 * KEPT }
vicreg: !byte $00, $01, $10, $15, $60, $61, $62, $6c, $6d, $6e
vpage:  !byte $00, $f8, $00, $f8       ; the screens: $60000, $6F800, $70000, $7F800
vbank:  !byte $06, $06, $07, $07
names:  !word t_n0, t_n1, t_n2, t_n3, t_n4, t_n5, t_n6

t_memm: !text "MEMM"
t_title:
        !text "MEMTEST 1.0 - THE 128K OF EXTENDED MEMORY, $60000-$7FFFF", 13, 0
t_none: !text "NO EXTENDED MEMORY: THIS CORE HAS 384K.", 13, 0
t_ask:  !text "MEMM IS RESIDENT THERE, AND THE TEST ERASES IT. GO ON (Y/N)? ", 0
t_yes:  !text "Y", 13, 0
t_no:   !text "N", 13, "NOT TESTED.", 13, 0
t_line: !byte 27, $4a, 27, $51, 0       ; to the start of the line, and the line empty
t_pass: !text "PASS ", 0
t_n0:   !text "  PATTERNS $00 $FF $55 $AA    ", 0
t_n1:   !text "  OWN ADDRESS                 ", 0
t_n2:   !text "  RANDOM DATA                 ", 0
t_n3:   !text "  MARCH                       ", 0
t_n4:   !text "  DMA FILL                    ", 0
t_n5:   !text "  DMA COPY                    ", 0
t_n6:   !text "  THROUGH THE MAP             ", 0
t_lower:
        !text "  THE LOWER 384K UNCHANGED    ", 0
t_vic:  !text "  THE VIC-IV SHOWS FROM IT    ", 0
t_ok:   !text "OK", 13, 0
t_changed:
        !text "NO: IT CHANGED", 13, 0
t_vicno:
        !text "NO", 13, 0
t_vicunsure:
        !text "NOT TESTED: THE CHECK DOES NOT WORK HERE", 13, 0
t_error1:
        !text " ERROR", 13, 0
t_errorsn:
        !text " ERRORS", 13, 0
t_at:   !text "    $", 0
t_wrote:
        !text " WROTE $", 0
t_read: !text " READ $", 0
t_blocks:
        !text "  4K BLOCKS WITH ERRORS, FROM $60000: ", 0
t_passesn:
        !text "PASSES ", 0
t_errorsso:
        !text ", ERRORS ", 0
t_anykey:
        !text " - ANY KEY STOPS", 0
t_stopped:
        !text "STOPPED AFTER ", 0
t_pass1:
        !text " PASS: ", 0
t_passes:
        !text " PASSES: ", 0
t_noerrors:
        !text "NO ERRORS.", 13, 0
t_error:
        !text " ERROR.", 13, 0
t_errors:
        !text " ERRORS.", 13, 0
t_cleared:
        !text "THE EXTENDED MEMORY IS CLEARED.", 13, 0

; ------------------------------------------------------------ the variables
; (all that a pass writes: see the top)

        !align 255, 0
vars:
bpage:  !fill 256, 0            ; the base page of a pass

passes: !24 0                   ; the passes done
total:  !24 0                   ; all errors so far
first:  !byte 1                 ; the first pass is reported in full
errors: !fill TESTS * 3, 0      ; this pass's errors of each test: low bytes, middle, high
kept:   !fill TESTS, 0          ; how many of them are in the list
list:   !fill TESTS * KEPT * 5, 0       ; the first of each: address (3), wrote, read
blocks: !32 0                   ; the 4 KB blocks with errors, one bit each
lower:  !byte 0                 ; 1: the lower memory changed
before: !32 0                   ; its sums before the tests
vicstate:
        !byte 0
cur:    !byte 0                 ; the test that runs
count:  !byte 0
left:   !byte 0
at:     !byte 0
some:   !byte 0
failed: !byte 0
number: !24 0
start1: !word 0
marchd: !byte 0
maphow: !byte 0
late:   !byte 0
wait:   !24 0
vplace: !byte 0
tries:  !byte 0
vicsaved:
        !fill 10, 0

job:    !byte $0b               ; a DMA job: the list as the F018B has it,
        !byte $80, $00          ; from megabyte 0
        !byte $81, $00          ; to megabyte 0
        !byte $00
job_what:
        !byte $03               ; $03 fill, $00 copy
        !word $8000             ; 32 KB
job_from:
        !word $0000             ; (a fill: the low byte is what to fill with)
job_frombank:
        !byte $00
job_to: !word $0000
job_tobank:
        !byte $06
        !byte $00
        !word $0000

        !align 15, 0            ; (the VIC-IV takes the table's address without its low four bits)
pointers:
        !for .i, 1, 8 { !word sprite / 64 }
        !align 63, 0
sprite: !fill 64, $ff           ; a sprite that is all there
vscreen:
        !fill 2048, $20         ; a screen in this program
        !align 255, 0
vars_end:

!if * > $6000 { !error "the program reaches the window of the map at $6000" }

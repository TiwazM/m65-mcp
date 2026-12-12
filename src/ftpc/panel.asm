; panel.asm - the two panels: their lists, how they are drawn, the keys, and
; what the keys do (but for F5: copy.asm).
;
; A list is kept outside the program's 64 KB, where the processor reaches
; it through a 32-bit address: the entries one after the other from the
; bottom of its memory, and from the top down an index of two bytes an
; entry (where the entry is), in the order the panel shows them:
; directories first, then by name. A new entry is put where it belongs
; (ent_add looks that up by halving), so a list is in order at all times.
;
; An entry:  +0  $80 a directory, $C0 the way up, 0 a file; $20 more: marked
;            +1  its length, four bytes, low first
;            +5  how long its name is
;            +6  its name, 120 characters at most

P_COUNT         = 0             ; 2: entries
P_TOP           = 2             ; 2: the first one that shows
P_CUR           = 4             ; 2: the one under the bar
P_USED          = 6             ; 2: bytes of entries
P_BHI           = 8             ; where the entries start: the middle byte,
P_BBANK         = 9             ; and the top one
P_TBANK         = 10            ; where the index ends, in units of 64 KB
P_SIZE          = 11            ; 2: the room for both
P_FULL          = 13            ; an entry found no room
P_MARKED        = 14            ; 2: entries that are marked
PV              = 16            ; (the second list's variables are so far behind the first's)

!zone
lists_init:
        lda #$40                ; the card's: $44000-$4FFFF
        sta pan+P_BHI
        lda #$04
        sta pan+P_BBANK
        lda #$05
        sta pan+P_TBANK
        lda #<$c000
        sta pan+P_SIZE
        lda #>$c000
        sta pan+P_SIZE+1
        lda #$00                ; the server's: $50000-$5FFFF
        sta pan+PV+P_BHI
        lda #$05
        sta pan+PV+P_BBANK
        lda #$06
        sta pan+PV+P_TBANK
        lda #<$ff00
        sta pan+PV+P_SIZE
        lda #>$ff00
        sta pan+PV+P_SIZE+1
        rts

; the list panel is empty (the bar stays where it is: list_clamp sees to it)
list_clear:
        ldx panel
        lda #0
        sta pan+P_COUNT,x
        sta pan+P_COUNT+1,x
        sta pan+P_USED,x
        sta pan+P_USED+1,x
        sta pan+P_FULL,x
        sta pan+P_MARKED,x
        sta pan+P_MARKED+1,x
        rts

; ip = where the index has entry n16 of the list panel
!zone
idx_ptr:
        lda n16
        asl
        sta ip
        lda n16+1
        rol
        sta ip+1
        clc
        lda ip
        adc #2
        sta ip
        bcc +
        inc ip+1
+       sec
        lda #0
        sbc ip
        sta ip
        lda #0
        sbc ip+1
        sta ip+1
        ldx panel
        lda pan+P_TBANK,x
        sbc #0
        sta ip+2
        lda #0
        sta ip+3
        rts

; rp = entry n16 of the list panel
rec_ptr:
        jsr idx_ptr
        ldz #0
        lda [ip],z
        sta rp
        inz
        lda [ip],z
        ldz #0
        ldx panel
        clc
        adc pan+P_BHI,x
        sta rp+1
        lda pan+P_BBANK,x
        adc #0
        sta rp+2
        lda #0
        sta rp+3
        rts

; does the entry in nrec come before the one at rp? Carry clear: yes.
!zone
ent_cmp:
        ldz #0
        lda [rp],z
        and #$c0
        sta u0
        lda nrec
        and #$c0
        cmp u0
        beq .names
        bcs .before             ; the way up before directories, those before files
        sec
        rts
.names  ldz #5
        lda [rp],z
        sta u1
        ldy #0
.chr    cpy nrec+5
        beq .newend
        cpy u1
        beq .after              ; (the other one is the shorter)
        tya
        clc
        adc #6
        taz
        lda [rp],z
        jsr upper
        sta u2
        lda nrec+6,y
        jsr upper
        cmp u2
        bcc .before
        bne .after
        iny
        bne .chr
.newend cpy u1
        beq .after
.before ldz #0
        clc
        rts
.after  ldz #0
        sec
        rts

; the entry in nrec into the list panel, at its place. Without room for it
; the list is marked as cut.
!zone
ent_add:
        ldx panel
        clc                     ; what it needs: itself, and two bytes of the index
        lda nrec+5
        adc #8
        sta m16
        lda #0
        adc #0
        sta m16+1
        lda pan+P_COUNT,x       ; what is in use
        asl
        sta lo16
        lda pan+P_COUNT+1,x
        rol
        sta lo16+1
        clc
        lda lo16
        adc pan+P_USED,x
        sta lo16
        lda lo16+1
        adc pan+P_USED+1,x
        sta lo16+1
        bcs .full
        clc
        lda lo16
        adc m16
        sta lo16
        lda lo16+1
        adc m16+1
        sta lo16+1
        bcs .full
        lda pan+P_SIZE,x
        cmp lo16
        lda pan+P_SIZE+1,x
        sbc lo16+1
        bcs .room
.full   lda #1
        sta pan+P_FULL,x
        rts
.room   lda #0                  ; its place: between lo16 and hi16, halved until they meet
        sta lo16
        sta lo16+1
        lda pan+P_COUNT,x
        sta hi16
        lda pan+P_COUNT+1,x
        sta hi16+1
.search lda lo16
        cmp hi16
        bne +
        lda lo16+1
        cmp hi16+1
        beq .found
+       clc
        lda lo16
        adc hi16
        sta n16
        lda lo16+1
        adc hi16+1
        ror
        sta n16+1
        ror n16
        jsr rec_ptr
        jsr ent_cmp
        bcs +
        lda n16
        sta hi16
        lda n16+1
        sta hi16+1
        bra .search
+       clc
        lda n16
        adc #1
        sta lo16
        lda n16+1
        adc #0
        sta lo16+1
        bra .search
.found  ldx panel               ; the index from there on moves one down
        sec
        lda pan+P_COUNT,x
        sbc lo16
        sta cnt
        lda pan+P_COUNT+1,x
        sbc lo16+1
        sta cnt+1
        asl cnt
        rol cnt+1
        sec
        lda pan+P_COUNT,x
        sbc #1
        sta n16
        lda pan+P_COUNT+1,x
        sbc #0
        sta n16+1
        jsr idx_ptr
        lda ip
        sta dl+9
        lda ip+1
        sta dl+10
        lda ip+2
        sta dl+11
        sec
        lda ip
        sbc #2
        sta dl+12
        lda ip+1
        sbc #0
        sta dl+13
        lda ip+2
        sbc #0
        sta dl+14
        lda #0
        sta dl+1
        sta dl+3
        jsr dma_go
        lda #<nrec              ; the entry behind the last one
        ldy #>nrec
        jsr dsrc_win
        ldx panel
        lda pan+P_USED,x
        sta dl+12
        clc
        lda pan+P_USED+1,x
        adc pan+P_BHI,x
        sta dl+13
        lda pan+P_BBANK,x
        adc #0
        sta dl+14
        lda #0
        sta dl+3
        clc
        lda nrec+5
        adc #6
        sta cnt
        lda #0
        adc #0
        sta cnt+1
        jsr dma_go
        lda lo16                ; and where it is into the index
        sta n16
        lda lo16+1
        sta n16+1
        jsr idx_ptr
        ldx panel
        ldz #0
        lda pan+P_USED,x
        sta [ip],z
        inz
        lda pan+P_USED+1,x
        sta [ip],z
        ldz #0
        clc
        lda pan+P_USED,x
        adc cnt
        sta pan+P_USED,x
        lda pan+P_USED+1,x
        adc cnt+1
        sta pan+P_USED+1,x
        inc pan+P_COUNT,x
        bne +
        inc pan+P_COUNT+1,x
+       rts

; the way up, "..", into the list panel
add_up: lda #0
        ldx #4
-       sta nrec,x
        dex
        bne -
        lda #$c0
        sta nrec
        lda #2
        sta nrec+5
        lda #'.'
        sta nrec+6
        sta nrec+7
        jmp ent_add

; the bar of the list panel is on an entry there is, and that entry shows
!zone
list_clamp:
        ldx panel
        lda pan+P_COUNT,x
        ora pan+P_COUNT+1,x
        bne +
        lda #0
        sta pan+P_CUR,x
        sta pan+P_CUR+1,x
        sta pan+P_TOP,x
        sta pan+P_TOP+1,x
        rts
+       lda pan+P_CUR,x
        cmp pan+P_COUNT,x
        lda pan+P_CUR+1,x
        sbc pan+P_COUNT+1,x
        bcc list_view
        sec
        lda pan+P_COUNT,x
        sbc #1
        sta pan+P_CUR,x
        lda pan+P_COUNT+1,x
        sbc #0
        sta pan+P_CUR+1,x
; the entry under the bar of list X shows
list_view:
        lda pan+P_CUR,x
        cmp pan+P_TOP,x
        lda pan+P_CUR+1,x
        sbc pan+P_TOP+1,x
        bcs +
        lda pan+P_CUR,x
        sta pan+P_TOP,x
        lda pan+P_CUR+1,x
        sta pan+P_TOP+1,x
        rts
+       sec
        lda pan+P_CUR,x
        sbc pan+P_TOP,x
        sta m16
        lda pan+P_CUR+1,x
        sbc pan+P_TOP+1,x
        bne +
        lda m16
        cmp #ROWS
        bcc ++
+       sec
        lda pan+P_CUR,x
        sbc #ROWS-1
        sta pan+P_TOP,x
        lda pan+P_CUR+1,x
        sbc #0
        sta pan+P_TOP+1,x
++      rts

; The entry under the bar of the panel with the bar: into nrec, and its name
; into line with a 0 after it. Carry clear: that panel is empty.
!zone
get_sel:
        ldx active
        stx panel
        lda pan+P_COUNT,x
        ora pan+P_COUNT+1,x
        bne +
        clc
        rts
+       lda pan+P_CUR,x
        sta n16
        lda pan+P_CUR+1,x
        sta n16+1
        ; (into get_ent)

; the same of entry n16 of the list panel (there is one). rp stays at it.
get_ent:
        jsr rec_ptr
        ldx #0
        ldz #0
-       lda [rp],z
        sta nrec,x
        inz
        inx
        cpx #6
        bne -
        ldy #0
-       cpy nrec+5
        beq +
        lda [rp],z
        sta nrec+6,y
        sta line,y
        inz
        iny
        bne -
+       lda #0
        sta line,y
        ldz #0
        sec
        rts

; has the list panel an entry with the name in nrec, letter for letter? Carry set: yes.
!zone
find_name:
        lda #0
        sta n16
        sta n16+1
.next   ldx panel
        lda n16
        cmp pan+P_COUNT,x
        lda n16+1
        sbc pan+P_COUNT+1,x
        bcs .none
        jsr rec_ptr
        ldz #5
        lda [rp],z
        cmp nrec+5
        bne .differ
        ldy #0
-       cpy nrec+5
        beq .found
        tya
        clc
        adc #6
        taz
        lda [rp],z
        cmp nrec+6,y
        bne .differ
        iny
        bne -
.differ ldz #0
        inw n16
        bra .next
.found  ldz #0
        sec
        rts
.none   ldz #0
        clc
        rts

; --- the card's directory, into the left panel's list -----------------------------------
!zone
loc_list:
        jsr loc_read
        bcs +
        lda #0                  ; it is gone: the root
        sta cwd
        jsr loc_read
+       lda #0
        sta panel
        jmp list_clamp

; the directory cwd read into the left panel's list. Carry clear: there is
; no such directory.
loc_read:
        lda #0
        sta panel
        jsr list_clear
        ldy #0                  ; Hyppo goes there
-       lda cwd,y
        sta npath,y
        beq +
        iny
        bne -
+       sty nplen
        jsr goto_all
        bcs +
        rts
+       lda nplen
        beq +
        jsr add_up
+       lda #H_OPENDIR
        jsr hyppo
        bcc .done
        sta lfd
.next   ldx lfd
        ldy #>dirent
        lda #H_READDIR
        jsr hyppo
        bcc .end
        lda dirent+D_ATTR
        and #A_VOLUME
        bne .next
        lda dirent              ; not "." and ".."
        cmp #'.'
        bne +
        lda dirent+D_NAMELEN
        cmp #1
        beq .next
        cmp #2
        bne +
        lda dirent+1
        cmp #'.'
        beq .next
+       lda dirent+D_NAMELEN
        beq .next
        cmp #121
        bcs .next
        sta nrec+5
        tax
-       lda dirent-1,x
        sta nrec+5,x
        dex
        bne -
        ldx #3
-       lda dirent+D_LENGTH,x
        sta nrec+1,x
        dex
        bpl -
        lda #0
        sta nrec
        lda dirent+D_ATTR
        and #A_DIR
        beq +
        lda #$80
        sta nrec
+       lda #0
        sta panel
        jsr ent_add
        bra .next
.end    ldx lfd
        lda #H_CLOSEDIR
        jsr hyppo
.done   ldz #0
        sec
        rts

; --- the panels on the screen ---------------------------------------------------------------
draw:   ldx #0
        jsr draw_panel
        ldx #PV
        ; (into draw_panel)

; panel X: its frame with where it is, its entries, how many there are
!zone
draw_panel:
        stx panel
        lda #0
        sta rev
        cpx #0
        beq +
        lda #40
+       sta pcol
        lda #ROW_TOP
        ldx pcol
        jsr at
        lda #$70
        jsr emit_raw
        lda #$40
        ldx #38
        jsr fill
        lda #$6e
        jsr emit_raw
        lda pcol
        clc
        adc #2
        tax
        lda #ROW_TOP
        jsr at
        lda panel
        cmp active
        bne +
        lda #$80
        sta rev
+       lda #34
        sta lim
        lda #' '
        jsr emit
        lda panel
        bne .server
        ldx #<t_sd
        ldy #>t_sd
        jsr sprintl
        ldx #<cwd
        ldy #>cwd
        lda cwd
        bne +
        ldx #<t_slash
        ldy #>t_slash
+       jsr sprintl
        bra .titled
.server lda connected
        bne +
        ldx #<t_noserver
        ldy #>t_noserver
        jsr sprintl
        bra .titled
+       ldx #<(fields+F_HOST)
        ldy #>(fields+F_HOST)
        jsr sprintl
        lda #' '
        jsr emit
        ldx #<rcwd
        ldy #>rcwd
        jsr sprintl
.titled lda #' '
        jsr emit
        lda #0
        sta rev
        sta prow
.row    ldx panel
        clc
        lda pan+P_TOP,x
        adc prow
        sta n16
        lda pan+P_TOP+1,x
        adc #0
        sta n16+1
        clc
        lda prow
        adc #ROW_FIRST
        ldx pcol
        jsr at
        lda #$5d
        jsr emit_raw
        ldx panel
        lda n16
        cmp pan+P_COUNT,x
        lda n16+1
        sbc pan+P_COUNT+1,x
        bcc .entry
        lda #C_TEXT
        jsr row_colour
        lda #$20
        ldx #38
        jsr fill
        bra .edge
.entry  jsr rec_ptr
        ldz #0
        lda [rp],z
        and #$20
        beq .plain
        lda #C_MARK
        bra .col
.plain  lda #C_TEXT
.col    jsr row_colour
        lda panel
        cmp active
        bne +
        ldx panel
        lda n16
        cmp pan+P_CUR,x
        bne +
        lda n16+1
        cmp pan+P_CUR+1,x
        bne +
        lda #$80
        sta rev
+       jsr rec_ptr
        jsr draw_entry
        lda #0
        sta rev
.edge   lda #$5d
        jsr emit_raw
        inc prow
        lda prow
        cmp #ROWS
        lbne .row
        lda #ROW_END
        ldx pcol
        jsr at
        lda #$6d
        jsr emit_raw
        lda #$40
        ldx #38
        jsr fill
        lda #$7d
        jsr emit_raw
        lda pcol
        clc
        adc #2
        tax
        lda #ROW_END
        jsr at
        lda #' '
        jsr emit
        ldx panel
        lda pan+P_COUNT,x
        sta num
        lda pan+P_COUNT+1,x
        sta num+1
        lda #0
        sta num+2
        sta num+3
        jsr sdec
        ldx #<t_entries
        ldy #>t_entries
        jsr sprint
        ldx panel
        lda pan+P_MARKED,x
        ora pan+P_MARKED+1,x
        beq .nomark
        lda pan+P_MARKED,x
        sta num
        lda pan+P_MARKED+1,x
        sta num+1
        lda #0
        sta num+2
        sta num+3
        jsr sdec
        ldx #<t_marked
        ldy #>t_marked
        jsr sprint
.nomark ldx panel
        lda pan+P_FULL,x
        beq +
        ldx #<t_cut
        ldy #>t_cut
        jsr sprint
+       rts

; the 38 places of a row from out on get the colour A
row_colour:
        pha
        lda #38
        sta cnt
        lda #0
        sta cnt+1
        pla
        jmp colour

; the entry at rp: its name in 27 places, a star if it is marked, its length in ten
!zone
draw_entry:
        ldz #5
        lda [rp],z
        sta u0
        ldz #0
        ldx #0
.name   cpx #27
        beq .named
        cpx u0
        bcs .pad
        cpx #26                 ; (a name that does not fit ends in a mark)
        bne +
        lda u0
        cmp #28
        bcc +
        lda #'>'
        bra .put
+       txa
        clc
        adc #6
        taz
        lda [rp],z
        ldz #0
.put    jsr emit
        inx
        bra .name
.pad    lda #' '
        jsr emit
        inx
        bra .name
.named  ldz #0
        lda [rp],z
        sta u1
        and #$20
        beq .nostar
        lda #'*'
        bra .star
.nostar lda #' '
.star   jsr emit
        lda u1
        asl
        bpl +
        ldx #<t_up
        ldy #>t_up
        jmp sprint
+       lda u1
        bpl +
        ldx #<t_dir
        ldy #>t_dir
        jmp sprint
+       ldz #1
        ldx #0
-       lda [rp],z
        sta num,x
        inz
        inx
        cpx #4
        bne -
        ldz #0
        ; (into rnum)

; num to the screen, in ten places with the blanks before it
rnum:   lda out
        pha
        lda out+1
        pha
        lda #<tmp
        sta out
        lda #>tmp
        sta out+1
        lda #0
        sta outn
        sta outn+1
        sta sink
        jsr put_dec
        pla
        sta out+1
        pla
        sta out
        sec
        lda #10
        sbc outn
        beq +
        tax
        lda #$20
        jsr fill
+       ldx #0
-       lda tmp,x
        jsr emit
        inx
        cpx outn
        bne -
        rts

; --- the keys -----------------------------------------------------------------------------------
!zone
main:   jsr pump
        lda connected
        beq .keys
        lda conns+c_state       ; is the server still there?
        cmp #3
        bne .lost
        lda conns+c_flags
        and #CF_FINGOT
        bne .lost
        sec                     ; a word to it every 40 seconds or so: a silent client is shown out
        lda ticks
        sbc noop_at
        lda ticks+1
        sbc noop_at+1
        cmp #9
        bcc .keys
        ldx #<t_noop
        ldy #>t_noop
        jsr ftp0
        bra main
.lost   jsr dropped
        jsr draw
        ldx #<t_lost
        ldy #>t_lost
        jsr status
.keys   lda $d610
        beq main
        sta $d610
        ldx #0
-       cmp keytab,x
        beq +
        inx
        cpx #KEYS
        bne -
        bra main
+       txa
        asl
        tax
        jsr (keyvec,x)
        jsr draw
        jmp main

keytab: !byte $11, $91, $9d, $1d, $09, $13, $0d, $f1, $f3, $f5, $03, $1b, $20, $2a
KEYS = * - keytab
keyvec: !word k_down, k_up, k_left, k_right, k_tab, k_home, k_open, k_server, k_reread, k_copy, quit, quit, k_mark, k_all

!zone
k_down: ldx active
        clc
        lda pan+P_CUR,x
        adc #1
        sta m16
        lda pan+P_CUR+1,x
        adc #0
        sta m16+1
        lda m16
        cmp pan+P_COUNT,x
        lda m16+1
        sbc pan+P_COUNT+1,x
        bcs +
        lda m16
        sta pan+P_CUR,x
        lda m16+1
        sta pan+P_CUR+1,x
+       jmp list_view

k_up:   ldx active
        lda pan+P_CUR,x
        ora pan+P_CUR+1,x
        beq ++
        lda pan+P_CUR,x
        bne +
        dec pan+P_CUR+1,x
+       dec pan+P_CUR,x
++      jmp list_view

k_home: ldx active
        lda #0
        sta pan+P_CUR,x
        sta pan+P_CUR+1,x
        jmp list_view

k_left: lda #0
        sta active
        rts

k_right:
        lda #PV
        sta active
        rts

k_tab:  lda active
        eor #PV
        sta active
        rts

; SPACE: the entry under the bar is marked, or not any more; the bar goes on
!zone
k_mark: jsr get_sel
        bcs .is
        rts
.is     lda nrec
        and #$40
        bne .down               ; (not the way up)
        ldx active
        ldz #0
        lda [rp],z
        eor #$20
        sta [rp],z
        and #$20
        beq .off
        inc pan+P_MARKED,x
        bne .down
        inc pan+P_MARKED+1,x
        bra .down
.off    lda pan+P_MARKED,x
        bne .low
        dec pan+P_MARKED+1,x
.low    dec pan+P_MARKED,x
.down   jmp k_down

; *: what is marked in the panel with the bar is not any more, and the other way round
k_all:  ldx active
        lda #$20
        ; (into marks)

; the marks of list X: all of them turned around (A = $20), or taken away (A = 0)
!zone
marks:  stx panel
        sta u3
        lda #0
        sta pan+P_MARKED,x
        sta pan+P_MARKED+1,x
        sta ji
        sta ji+1
.next   ldx panel
        lda ji
        cmp pan+P_COUNT,x
        lda ji+1
        sbc pan+P_COUNT+1,x
        bcs .done
        lda ji
        sta n16
        lda ji+1
        sta n16+1
        jsr rec_ptr
        ldz #0
        lda [rp],z
        and #$40
        bne .skip
        lda [rp],z
        and u3
        eor u3
        and #$20
        sta u2                  ; (the mark as it is to be)
        lda [rp],z
        and #$df
        ora u2
        sta [rp],z
        lda u2
        beq .skip
        ldx panel
        inc pan+P_MARKED,x
        bne .skip
        inc pan+P_MARKED+1,x
.skip   inw ji
        bra .next
.done   rts

; both sides read again
!zone
k_reread:
        jsr loc_list
        lda connected
        beq +
        jsr rem_list
+       rts

; the server asked for: its address, the user, the password
!zone
k_server:
        lda #0
        sta fmask
        ldx #<t_ask_host
        ldy #>t_ask_host
        lda #F_HOST
        jsr input
        bcc .no
        ldx #<t_ask_user
        ldy #>t_ask_user
        lda #F_USER
        jsr input
        bcc .no
        lda #$80
        sta fmask
        ldx #<t_ask_pass
        ldy #>t_ask_pass
        lda #F_PASS
        jsr input
        bcc .no
        jmp connect
.no     ldx #<t_blank
        ldy #>t_blank
        jmp status

; A line typed into the field A, after the question at X (low), Y (high).
; What the field has is there to begin with. fmask $80: stars show instead
; of what is typed. Carry set: RETURN. Clear: RUN/STOP or ESC.
!zone
input:  stx vec
        sty vec+1
        sta foff
        tax
        ldy #0
-       lda fields,x
        beq +
        inx
        iny
        bne -
+       sty flen
.show   ldx vec
        ldy vec+1
        jsr status
        ldx foff
        ldy flen
        beq .cursor
-       lda fields,x
        bit fmask
        bpl +
        lda #'*'
+       jsr emit
        inx
        dey
        bne -
.cursor lda #$a0
        jsr emit_raw
.key    jsr waitkey
        cmp #13
        beq .ok
        cmp #3
        beq .cancel
        cmp #$1b
        beq .cancel
        cmp #$14
        bne +
        lda flen
        beq .key
        dec flen
        clc
        lda foff
        adc flen
        tax
        lda #0
        sta fields,x
        bra .show
+       cmp #$20
        bcc .key
        cmp #$7f
        bcs .key
        ldy flen
        cpy #FIELD_MAX
        bcs .key
        pha
        clc
        lda foff
        adc flen
        tax
        pla
        sta fields,x
        lda #0
        sta fields+1,x
        inc flen
        bra .show
.ok     sec
        rts
.cancel clc
        rts

; the question at X (low), Y (high): carry set if the answer is Y
!zone
confirm:
        jsr status
        jsr waitkey
        cmp #'y'
        beq +
        cmp #'Y'
        beq +
        clc
        rts
+       sec
        rts

; RETURN: the directory under the bar is entered
!zone
k_open: jsr get_sel
        bcs +
.rts    rts
+       lda nrec
        bpl .rts                ; (a file: nothing to enter)
        lda active
        bne .server
        lda #0
        sta argx
        jsr resolve
        bcc .rts
        jsr goto_all
        bcs +
        ldx #<t_nodir
        ldy #>t_nodir
        jmp status
+       ldy #0
-       lda npath,y
        sta cwd,y
        beq +
        iny
        bne -
+       lda #0
        sta pan+P_CUR
        sta pan+P_CUR+1
        sta pan+P_TOP
        sta pan+P_TOP+1
        jmp loc_list
.server lda nrec
        and #$40
        beq +
        ldx #<t_cdup
        ldy #>t_cdup
        jsr ftp0
        bra ++
+       ldx #<t_cwd
        ldy #>t_cwd
        jsr ftp1
++      cmp #'2'
        beq +
        ldx #<t_refused
        ldy #>t_refused
        jmp status_reply
+       lda #0
        sta pan+PV+P_CUR
        sta pan+PV+P_CUR+1
        sta pan+PV+P_TOP
        sta pan+PV+P_TOP+1
        jsr rem_pwd
        jmp rem_list

; --- the panels' texts -----------------------------------------------------------------------
t_sd:           !text "SD:", 0
t_slash:        !text "/", 0
t_noserver:     !text "no server: F1", 0
t_entries:      !text " entries ", 0
t_marked:       !text " marked ", 0
t_cut:          !text "(and more) ", 0
t_up:           !text "      <UP>", 0
t_dir:          !text "     <DIR>", 0
t_kb:           !text " KB  ", 0
t_pct:          !text "%   ", 0
t_ask_host:     !text "The FTP server's address[:port]: ", 0
t_ask_user:     !text "User (none: anonymous): ", 0
t_ask_pass:     !text "Password: ", 0
t_lost:         !text "The server has closed the connection.", 0
t_nodir:        !text "That directory cannot be entered.", 0

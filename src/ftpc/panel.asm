; panel.asm - the two panels: their lists, how they are drawn, the keys, and
; what the keys do.
;
; A list is kept outside the program's 64 KB, where the processor reaches
; it through a 32-bit address: the entries one after the other from the
; bottom of its memory, and from the top down an index of two bytes an
; entry (where the entry is), in the order the panel shows them:
; directories first, then by name. A new entry is put where it belongs
; (ent_add looks that up by halving), so a list is in order at all times.
;
; An entry:  +0  $80 a directory, $C0 the way up, 0 a file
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
        lda #0                  ; it is gone: the root
        sta cwd
        sta npath
        sta nplen
        jsr goto_all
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
        lda #0
        sta panel
        jmp list_clamp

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
        lda #':'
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
        lda #$20
        ldx #38
        jsr fill
        bra .edge
.entry  lda panel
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
        lda pan+P_FULL,x
        beq +
        ldx #<t_cut
        ldy #>t_cut
        jsr sprint
+       rts

; the entry at rp: its name in 27 places, its length in ten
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
.named  lda #' '
        jsr emit
        ldz #0
        lda [rp],z
        sta u1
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

keytab: !byte $11, $91, $9d, $1d, $09, $13, $0d, $f1, $f3, $f5, $03, $1b
KEYS = * - keytab
keyvec: !word k_down, k_up, k_left, k_right, k_tab, k_home, k_open, k_server, k_reread, k_copy, quit, quit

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

; both sides read again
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

; F5: the file under the bar is copied to the other side
!zone
k_copy: lda connected
        bne +
        ldx #<t_needserver
        ldy #>t_needserver
        jmp status
+       jsr get_sel
        bcs +
        rts
+       lda nrec
        bpl +
        ldx #<t_isdir
        ldy #>t_isdir
        jmp status
+       ldx #3
-       lda nrec+1,x
        sta total,x
        dex
        bpl -
        lda active
        lbeq upload
        ; (into download)

; --- a file from the server onto the card ------------------------------------------------
; Its data goes into free clusters as it comes; the FAT and the directory
; are written when all of it is there (FTPD's way: fatw.asm).
!zone
download:
        lda #0
        sta argx
        jsr resolve
        bcc .name
        jsr stor_check          ; may it be, and is it there already?
        cmp #0
        beq +
        cmp #3
        beq .card
        cmp #4
        beq .maynot
.name   ldx #<t_badname
        ldy #>t_badname
        jmp status
.card   ldx #<t_e_read
        ldy #>t_e_read
        jmp status
.maynot ldx #<t_maynot
        ldy #>t_maynot
        jmp status
+       lda o_exists
        beq +
        ldx #<t_over
        ldy #>t_over
        jsr confirm
        bcs +
        ldx #<t_blank
        ldy #>t_blank
        jmp status
+       jsr stor_alloc          ; room for it
        cmp #0
        beq +
        cmp #5
        bne .card
        ldx #<t_e_one
        ldy #>t_e_one
        jmp status
+       jsr data_open
        bcs +
        ldx #<t_nodata2
        ldy #>t_nodata2
        jmp status_reply
+       jsr stor_buffer
        lda #4
        sta xkind
        lda #0
        sta xdone
        sta xerr
        sta hold
        lda ticks
        sta w_last
        lda ticks+1
        sta w_last+1
        ldx #<t_retr
        ldy #>t_retr
        jsr ftp1
        cmp #'1'
        beq .go
        lda #0
        sta rx_on
        sta xkind
        jsr data_break
        jsr store_stop
        ldx #<t_refused
        ldy #>t_refused
        jmp status_reply
.go     jsr copy_begin
.loop   jsr pump
        jsr store_step
        lda xerr
        bne .err
        lda xdone
        bne .done
        ldx #3
-       lda e_size,x
        sta pdone,x
        dex
        bpl -
        jsr progress
        jsr stopkey
        bcc .loop
        lda #8
        sta xerr
.err    lda #0
        sta rx_on
        sta xkind
        jsr data_break
        jsr store_stop
        jsr settle
        jmp copy_failed
.done   lda #0
        sta rx_on
        sta xkind
        jsr data_done
        jsr ftp_final
        jsr loc_list
        ldx #<t_copied
        ldy #>t_copied
        jmp status

; --- a file from the card to the server ---------------------------------------------------
!zone
upload: lda #0
        sta argx
        jsr resolve
        bcc .nofile
        jsr find_file
        bcc .nofile
        lda dirent+D_ATTR
        and #A_DIR
        beq +
.nofile ldx #<t_nofile
        ldy #>t_nofile
        jmp status
+       ldx #3
-       lda dirent+D_LENGTH,x
        sta remaining,x
        sta total,x
        lda dirent+D_CLUSTER,x
        sta f_cluster,x
        dex
        bpl -
        lda #PV                 ; has the server a file of that name?
        sta panel
        jsr find_name
        bcc +
        ldx #<t_over
        ldy #>t_over
        jsr confirm
        bcs +
        ldx #<t_blank
        ldy #>t_blank
        jmp status
+       jsr file_open
        bcs +
        ldx #<t_e_read
        ldy #>t_e_read
        jmp status
+       jsr data_open
        bcs +
        ldx #<t_nodata2
        ldy #>t_nodata2
        jmp status_reply
+       lda #3
        sta xkind
        lda #0
        sta xdone
        sta xerr
        sta hold
        ldx #<t_stor
        ldy #>t_stor
        jsr ftp1
        cmp #'1'
        beq .go
        lda #0
        sta xkind
        jsr data_break
        ldx #<t_refused
        ldy #>t_refused
        jmp status_reply
.go     jsr copy_begin
.loop   jsr pump
        lda conns+CONN+c_state
        cmp #3
        bne .broken
        lda conns+CONN+c_flags  ; (the server closes it in the middle: it cannot go on)
        and #CF_FINGOT
        bne .broken
        jsr file_step
        lda xerr
        bne .err
        lda xdone
        bne .sent
        jsr .prog
        jsr stopkey
        bcc .loop
.stop   lda #8
        sta xerr
        bra .err
.broken lda #0
        sta xerr
.err    lda #0
        sta xkind
        sta hold
        jsr sd_idle
        jsr data_break
        jsr settle
        jsr rem_list
        jmp copy_failed
.sent   lda #0                  ; all of it is in the buffer: our FIN after its last byte,
        sta hold
        lda conns+CONN+c_flags
        ora #CF_CLOSE
        sta conns+CONN+c_flags
        lda #CONN
        sta cx
        jsr tcp_out
.drain  lda conns+CONN+c_state  ; and the wait until the server has all of it and has closed too
        beq .closed
        jsr pump
        jsr .prog
        jsr stopkey
        bcc .drain
        bra .stop
.closed lda conns+CONN+c_flags
        and #CF_ABORT
        bne .broken
        lda #0
        sta xkind
        jsr ftp_final
        cmp #'2'
        beq +
        ldx #<t_refused
        ldy #>t_refused
        jsr status_reply
        jmp rem_list
+       jsr rem_list
        ldx #<t_copied
        ldy #>t_copied
        jmp status

; how far it is: what has left the card, less what the server has not acknowledged yet
.prog   sec
        lda total
        sbc remaining
        sta pdone
        lda total+1
        sbc remaining+1
        sta pdone+1
        lda total+2
        sbc remaining+2
        sta pdone+2
        lda total+3
        sbc remaining+3
        sta pdone+3
        sec
        lda conns+CONN+c_txlen
        sbc conns+CONN+c_txack
        sta m16
        lda conns+CONN+c_txlen+1
        sbc conns+CONN+c_txack+1
        sta m16+1
        sec
        lda pdone
        sbc m16
        sta pdone
        lda pdone+1
        sbc m16+1
        sta pdone+1
        bcs +
        lda pdone+2
        bne ++
        dec pdone+3
++      dec pdone+2
+       jmp progress

; --- what a copy says while it runs, and when it fails ---------------------------------------
!zone
copy_begin:
        ldx #<t_copying
        ldy #>t_copying
        jsr status
        lda #40
        sta lim
        ldx #<line
        ldy #>line
        jsr sprintl
        lda #$ff
        sta plast
        lda #0
        ldx #3
-       sta pdone,x
        dex
        bpl -
        rts

; pdone of total, a few times a second: in KB, and as a percentage
!zone
progress:
        lda ticks
        and #$f0
        cmp plast
        bne +
.rts    rts
+       sta plast
        lda #ROW_STATUS
        ldx #52
        jsr at
        lda pdone+1
        sta num
        lda pdone+2
        sta num+1
        lda pdone+3
        sta num+2
        lda #0
        sta num+3
        lsr num+2
        ror num+1
        ror num
        lsr num+2
        ror num+1
        ror num
        jsr sdec
        ldx #<t_kb
        ldy #>t_kb
        jsr sprint
        ldx #3
-       lda pdone,x
        sta pa,x
        lda total,x
        sta pb,x
        dex
        bpl -
.scale  lda pb+3                ; both halved until the length is below 512
        ora pb+2
        bne +
        lda pb+1
        cmp #2
        bcc .scaled
+       lsr pb+3
        ror pb+2
        ror pb+1
        ror pb
        lsr pa+3
        ror pa+2
        ror pa+1
        ror pa
        bra .scale
.scaled lda pb
        ora pb+1
        beq .rts                ; (a length of 0, or one the listing did not say)
        lda pb                  ; (never more than all of it)
        cmp pa
        lda pb+1
        sbc pa+1
        bcs +
        lda pb
        sta pa
        lda pb+1
        sta pa+1
+       lda #0                  ; a hundred times what is done ...
        sta m16
        sta m16+1
        ldx #100
-       clc
        lda m16
        adc pa
        sta m16
        lda m16+1
        adc pa+1
        sta m16+1
        dex
        bne -
        lda #0                  ; ... divided by the length
        sta pq
-       lda m16
        cmp pb
        lda m16+1
        sbc pb+1
        bcc +
        sec
        lda m16
        sbc pb
        sta m16
        lda m16+1
        sbc pb+1
        sta m16+1
        inc pq
        bne -
+       lda pq
        sta num
        lda #0
        sta num+1
        sta num+2
        sta num+3
        jsr sdec
        ldx #<t_pct
        ldy #>t_pct
        jmp sprint

; why a copy ended early: xerr
!zone
copy_failed:
        lda xerr
        cmp #9
        bcc +
        lda #4
+       asl
        tax
        lda .why+1,x
        tay
        lda .why,x
        tax
        jmp status
.why    !word t_e_broken, t_e_gone, t_e_broken, t_e_read, t_e_write, t_e_full, t_e_pieces, t_e_one, t_e_stop

; --- the panels' texts -----------------------------------------------------------------------
t_sd:           !text "SD:", 0
t_slash:        !text "/", 0
t_noserver:     !text "no server: F1", 0
t_entries:      !text " entries ", 0
t_cut:          !text "(and more) ", 0
t_up:           !text "      <UP>", 0
t_dir:          !text "     <DIR>", 0
t_kb:           !text " KB  ", 0
t_pct:          !text "%   ", 0
t_ask_host:     !text "The FTP server's address: ", 0
t_ask_user:     !text "User (none: anonymous): ", 0
t_ask_pass:     !text "Password: ", 0
t_lost:         !text "The server has closed the connection.", 0
t_nodir:        !text "That directory cannot be entered.", 0
t_needserver:   !text "No server yet: F1 asks for one.", 0
t_isdir:        !text "A directory is not copied in this version: RETURN enters it.", 0
t_badname:      !text "The card cannot have a file of that name.", 0
t_maynot:       !text "Not replaced: a directory, a read-only file, or a mounted disk image.", 0
t_over:         !text "There is a file of that name on the other side. Replace it? (Y/N)", 0
t_nodata2:      !text "No connection for the file. ", 0
t_nofile:       !text "The card has no such file.", 0
t_copying:      !text "Copying ", 0
t_copied:       !text "Copied.", 0
t_e_broken:     !text "The connection broke: not copied.", 0
t_e_gone:       !text "The server sent nothing for a minute: not copied.", 0
t_e_read:       !text "The card cannot be read.", 0
t_e_write:      !text "The card cannot be written.", 0
t_e_full:       !text "The card is full: not copied.", 0
t_e_pieces:     !text "The card's free room is in too many pieces: not copied.", 0
t_e_one:        !text "No room for a disk image in one piece: not copied.", 0
t_e_stop:       !text "Stopped: not copied.", 0

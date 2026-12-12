; copy.asm - F5: what is marked in the panel with the bar, or what is under
; the bar, goes to the other side: files, and directories with all that is
; in them.
;
; The list at work is gone through from its first entry: a file is copied
; there and then, a directory is put aside (job_push: its path, from where
; the copy started, onto a stack). When the list is through, the directory
; put aside last is taken up (job_enter): it is entered on both sides, and
; made where it is to go; its entries are read into the panel's own list,
; and that list is gone through in the same way. So one list a side is all
; that is ever needed, and each directory is read once. The panels show
; where the copy started all the while, and are read again at its end.

!macro inc16 .a {
        inc .a
        bne .d
        inc .a+1
.d
}

!zone
k_copy: lda connected
        bne .conn
        ldx #<t_needserver
        ldy #>t_needserver
        jmp status
.conn   lda #0
        ldx #jleft + 1 - halt
.zero   sta halt,x
        dex
        bpl .zero
        sta jrel
        lda #<STACK
        sta stk
        lda #>STACK
        sta stk+1
        ldx active
        stx jsrc
        lda pan+P_MARKED,x
        ora pan+P_MARKED+1,x
        beq .bar
        inc jmulti
        bra .go
.bar    jsr get_sel             ; nothing is marked: what is under the bar, as if it were
        bcs .some
        rts
.some   lda nrec
        and #$40
        beq .notup
        rts
.notup  ldz #0
        lda [rp],z
        ora #$20
        sta [rp],z
        ldx active
        inc pan+P_MARKED,x
        lda nrec
        bpl .go
        inc jmulti              ; (a directory: more than one file, as likely as not)
.go     ldy #0
.lb     lda cwd,y
        sta lbase,y
        beq .lbd
        iny
        bne .lb
.lbd    ldy #0
.rb     lda rcwd,y
        sta rbase,y
        beq .rbd
        iny
        bne .rb
.rbd    lda #1
        sta jmarked
        jsr job_list
.pop    lda jstop
        bne .end
        lda stk
        cmp #<STACK
        bne .more
        lda stk+1
        cmp #>STACK
        beq .end
.more   jsr job_pop
        jsr job_enter
        bcc .pop
        lda #0
        sta jmarked
        jsr job_list
        bra .pop
.end    ldy #0                  ; back to where it started
.cb     lda lbase,y
        sta cwd,y
        beq .cbd
        iny
        bne .cb
.cbd    lda jdeep
        bne .deep
        ldx jsrc                ; the list it came from is as it was, but for the marks
        lda #0
        jsr marks
        lda jsrc
        beq .server
        jsr loc_list
        bra .sum
.server jsr alive
        bcc .sum
        jsr rem_list
        bra .sum
.deep   jsr alive               ; the lists were used for the directories: both again
        bcc .card
        ldx #<rbase
        ldy #>rbase
        jsr text_line
        ldx #<t_cwd
        ldy #>t_cwd
        jsr ftp1
        jsr rem_pwd
        jsr rem_list
.card   jsr loc_list
.sum    jmp summary

; is the server still there? Carry set: yes.
!zone
alive:  lda conns+c_state
        cmp #3
        bne .no
        lda conns+c_flags
        and #CF_FINGOT
        bne .no
        sec
        rts
.no     clc
        rts

; the list jsrc gone through: its files copied, its directories put aside.
; jmarked: only what is marked.
!zone
job_list:
        lda #0
        sta ji
        sta ji+1
.next   lda jstop
        lbne .rts
        ldx jsrc
        stx panel
        lda ji
        cmp pan+P_COUNT,x
        lda ji+1
        sbc pan+P_COUNT+1,x
        lbcs .rts
        lda ji
        sta n16
        lda ji+1
        sta n16+1
        jsr get_ent
        inw ji
        lda nrec
        and #$40
        bne .next               ; (the way up)
        lda jmarked
        beq .take
        lda nrec
        and #$20
        beq .next
.take   lda nrec
        bpl .file
        jsr job_push
        bra .next
.file   ldx #3
.len    lda nrec+1,x
        sta total,x
        dex
        bpl .len
        +inc16 jn
        lda jsrc
        bne .down
        jsr upload
        bra .did
.down   jsr download
.did    lda jres
        bne .notok
        +inc16 jok
        bra .check
.notok  cmp #3
        bne .bad
        +inc16 jleft
        bra .check
.bad    +inc16 jbad
        lda jres
        cmp #2
        bne .check
        sta jstop
.check  jsr stopkey             ; RUN/STOP between two files
        lda halt
        beq .conn
        lda jstop
        bne .conn
        inc jstop
        lda #2
        ldx #<t_stopped
        ldy #>t_stopped
        jsr failed
.conn   jsr alive
        lbcs .next
        lda #1
        sta jstop
.rts    rts

; the directory in nrec (its name in line) is for later: its path from
; where the copy started, with its length after it, onto the stack
!zone
job_push:
        ldy #0
.have   lda jrel,y
        beq .had
        iny
        bne .have
.had    sty u0                  ; u0: how long the path to here is, u1: with the name
        tya
        beq .first
        iny                     ; (a slash between them)
.first  tya
        clc
        adc nrec+5
        bcs .deep
        cmp #201
        bcs .deep
        sta u1
        sec                     ; room for it and its length?
        adc stk
        sta m16
        lda #0
        adc stk+1
        sta m16+1
        lda m16
        cmp #<STACK_END
        lda m16+1
        sbc #>STACK_END
        bcs .many
        ldy #0
.path   cpy u0
        beq .sep
        lda jrel,y
        sta (stk),y
        iny
        bne .path
.sep    cpy #0
        beq .name
        lda #'/'
        sta (stk),y
        iny
.name   ldx #0
.chr    cpx nrec+5
        beq .end
        lda line,x
        sta (stk),y
        iny
        inx
        bne .chr
.end    lda u1
        sta (stk),y
        lda m16
        sta stk
        lda m16+1
        sta stk+1
        lda #1
        sta jdeep
        rts
.deep   ldx #<t_toodeep
        ldy #>t_toodeep
        bra .not
.many   ldx #<t_toomany
        ldy #>t_toomany
.not    lda #1
        jsr failed
        +inc16 jbad
        rts

; the directory put aside last: off the stack, into jrel
!zone
job_pop:
        lda stk
        bne .low
        dec stk+1
.low    dec stk
        ldy #0
        lda (stk),y
        sta u1
        sec
        lda stk
        sbc u1
        sta stk
        bcs .copy
        dec stk+1
.copy   cpy u1
        beq .end
        lda (stk),y
        sta jrel,y
        iny
        bne .copy
.end    lda #0
        sta jrel,y
        rts

; The directory jrel on both sides: entered where it comes from, made (if it
; is not there) and entered where it goes, and its entries read into the
; list of the side it comes from. Going to the server, the server's list has
; what is there already (nothing, if the directory was made just now), for
; the question before a file is replaced. Carry clear: it is left out.
!zone
job_enter:
        ldy #0                  ; on the card: where the copy started, and jrel
.l1     lda lbase,y
        beq .l2
        sta cwd,y
        iny
        bne .l1
.l2     lda #'/'
        sta cwd,y
        iny
        ldx #0
.l3     lda jrel,x
        sta cwd,y
        beq .l4
        inx
        iny
        cpy #236
        bcc .l3
        lbra .deep
.l4     ldy #0                  ; on the server: the same, from its root
.r1     lda rbase,y
        beq .r2
        sta line,y
        iny
        bne .r1
.r2     cpy #0
        beq .r3
        lda line-1,y
        cmp #'/'
        beq .r4
.r3     lda #'/'
        sta line,y
        iny
.r4     ldx #0
.r5     lda jrel,x
        sta line,y
        beq .r6
        inx
        iny
        cpy #250
        bcc .r5
        lbra .deep
.r6     lda jsrc
        beq .up
        ldx #<t_cwd             ; from the server: its directory entered,
        ldy #>t_cwd
        jsr ftp1
        cmp #'2'
        beq .d1
        lda #$81
        ldx #<t_nordir
        ldy #>t_nordir
        lbra .fail
.d1     jsr mkdir               ; the card's made,
        cmp #0
        beq .d2
        cmp #1
        bne .card
        lda #1
        ldx #<t_nomkdir
        ldy #>t_nomkdir
        lbra .fail
.card   lda #2
        ldx #<t_e_write
        ldy #>t_e_write
        lbra .fail
.d2     jsr rem_list            ; and the server's read
        lda lerr
        beq .d3
        lda #1
        sta jres
        jsr keep_line
        bra .count
.d3     lda pan+PV+P_FULL
        lbne .cut
        sec
        rts
.up     jsr loc_read            ; to the server: the card's directory read,
        bcs .u1
        lda #1
        ldx #<t_noldir
        ldy #>t_noldir
        bra .fail
.u1     ldx #<t_mkd             ; the server's made, if it will, and entered
        ldy #>t_mkd
        jsr ftp1
        sta mkdig
        ldx #<t_cwd
        ldy #>t_cwd
        jsr ftp1
        cmp #'2'
        beq .u2
        lda #$81
        ldx #<t_nomkd
        ldy #>t_nomkd
        bra .fail
.u2     lda mkdig
        cmp #'2'
        bne .u3
        lda #PV                 ; made just now: nothing is in it
        sta panel
        jsr list_clear
        bra .u4
.u3     jsr rem_list            ; it was there: what has it?
.u4     lda pan+P_FULL
        bne .cut
        sec
        rts
.cut    lda #1                  ; not all of it is in the list: said, and what is there is copied
        ldx #<t_cut2
        ldy #>t_cut2
        jsr failed
        +inc16 jbad
        sec
        rts
.deep   lda #1
        ldx #<t_toodeep
        ldy #>t_toodeep
.fail   jsr failed
.count  +inc16 jbad
        lda jres
        cmp #2
        bne .left
        sta jstop
.left   clc
        rts

; --- what is said about a copy -----------------------------------------------------------------
; It did not work: the text at X (low), Y (high) says why. A = 1: the next
; file may still work, 2: none will; with $80, the server's last reply shows
; after the text. The line is kept for the end.
!zone
failed: pha
        and #$7f
        sta jres
        pla
        bmi .reply
        jsr status
        bra keep_line
.reply  jsr status_reply
keep_line:
        ldx #77
.keep   lda SCREEN + ROW_STATUS * COLS + 1,x
        sta jmsg,x
        dex
        bpl .keep
        lda #1
        sta jwhy
        rts

; the end: how it went
!zone
summary:
        lda jmulti
        bne .multi
        lda jwhy                ; one file: what was said about it, or that it is copied
        bne .said
        lda jok
        beq .blank
        ldx #<t_copied
        ldy #>t_copied
        jmp status
.blank  ldx #<t_blank
        ldy #>t_blank
        jmp status
.said   jsr .blank
        bra .msg
.multi  jsr .blank              ; more: how many are copied, how many not, and the last reason
        lda jok
        ldy jok+1
        jsr .number
        ldx #<t_ncopied
        ldy #>t_ncopied
        jsr sprint
        lda jleft
        ora jleft+1
        beq .noleft
        ldx #<t_comma
        ldy #>t_comma
        jsr sprint
        lda jleft
        ldy jleft+1
        jsr .number
        ldx #<t_nleft
        ldy #>t_nleft
        jsr sprint
.noleft lda jbad
        ora jbad+1
        beq .nobad
        ldx #<t_comma
        ldy #>t_comma
        jsr sprint
        lda jbad
        ldy jbad+1
        jsr .number
        ldx #<t_nbad
        ldy #>t_nbad
        jsr sprint
        bra .msg
.nobad  lda #'.'
        jsr emit
        lda jwhy
        beq .rts
        lda #' '
        jsr emit
.msg    ldx #0
.chr    lda out
        cmp #<(SCREEN + ROW_STATUS * COLS + 79)
        lda out+1
        sbc #>(SCREEN + ROW_STATUS * COLS + 79)
        bcs .rts
        lda jmsg,x
        jsr emit_raw
        inx
        cpx #78
        bne .chr
.rts    rts
.number sta num
        sty num+1
        lda #0
        sta num+2
        sta num+3
        jmp sdec

; The file in line is on the other side already: may it be replaced?
; A = 1: yes. 0: no. 2: no, and the copy ends (RUN/STOP).
!zone
ask_replace:
        lda jall
        bne .yes
        lda jmulti
        bne .multi
        ldx #<t_over
        ldy #>t_over
        jsr confirm
        bcs .yes
.no     lda #0
        rts
.yes    lda #1
        rts
.multi  ldx #<t_blank           ; one of many: its name, and an answer for all that follow
        ldy #>t_blank
        jsr status
        lda #33
        sta lim
        ldx #<line
        ldy #>line
        jsr sprintl
        ldx #<t_over2
        ldy #>t_over2
        jsr sprint
        jsr waitkey
        cmp #3
        bne .key
        sta halt
        lda #2
        rts
.key    jsr upper
        cmp #'Y'
        beq .yes
        cmp #'A'
        bne .no
        sta jall
        bra .yes

; --- a file from the server onto the card ------------------------------------------------
; The file in line (its length in total) into the card's directory cwd.
; Its data goes into free clusters as it comes; the FAT and the directory
; are written when all of it is there (FTPD's way: fatw.asm). jres says how
; it went.
!zone
download:
        lda #0
        sta jres
        sta argx
        jsr resolve
        bcc .name
        jsr stor_check          ; may it be, and is it there already?
        cmp #0
        beq .may
        cmp #3
        beq .card
        cmp #4
        beq .maynot
.name   lda #1
        ldx #<t_badname
        ldy #>t_badname
        jmp failed
.card   lda #2
        ldx #<t_e_read
        ldy #>t_e_read
        jmp failed
.maynot lda #1
        ldx #<t_maynot
        ldy #>t_maynot
        jmp failed
.may    lda o_exists
        beq .room
        jsr ask_replace
        cmp #1
        beq .room
        cmp #2
        beq .halt
        lda #3
        sta jres
        ldx #<t_blank
        ldy #>t_blank
        jmp status
.halt   lda #2
        ldx #<t_e_stop
        ldy #>t_e_stop
        jmp failed
.room   jsr stor_alloc          ; room for it
        cmp #0
        beq .conn
        cmp #5
        bne .card
        lda #1
        ldx #<t_e_one
        ldy #>t_e_one
        jmp failed
.conn   jsr data_open
        bcs .open
        lda #$81
        ldx #<t_nodata2
        ldy #>t_nodata2
        jmp failed
.open   jsr stor_buffer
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
        lda #$81
        ldx #<t_refused
        ldy #>t_refused
        jmp failed
.go     jsr copy_begin
.loop   jsr pump
        jsr store_step
        lda xerr
        bne .err
        lda xdone
        bne .done
        ldx #3
.size   lda e_size,x
        sta pdone,x
        dex
        bpl .size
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
        jmp ftp_final

; --- a file from the card to the server ---------------------------------------------------
; The file in line, of the card's directory cwd, into the server's
; directory. The server's list says whether it has one of that name.
!zone
upload: lda #0
        sta jres
        sta argx
        jsr resolve
        bcc .nofile
        jsr find_file
        bcc .nofile
        lda dirent+D_ATTR
        and #A_DIR
        beq .isfile
.nofile lda #1
        ldx #<t_nofile
        ldy #>t_nofile
        jmp failed
.isfile ldx #3
.size   lda dirent+D_LENGTH,x
        sta remaining,x
        sta total,x
        lda dirent+D_CLUSTER,x
        sta f_cluster,x
        dex
        bpl .size
        lda #PV                 ; has the server a file of that name?
        sta panel
        jsr find_name
        bcc .new
        jsr ask_replace
        cmp #1
        beq .new
        cmp #2
        beq .halt
        lda #3
        sta jres
        ldx #<t_blank
        ldy #>t_blank
        jmp status
.halt   lda #2
        ldx #<t_e_stop
        ldy #>t_e_stop
        jmp failed
.new    jsr file_open
        bcs .conn
        lda #2
        ldx #<t_e_read
        ldy #>t_e_read
        jmp failed
.conn   jsr data_open
        bcs .open
        lda #$81
        ldx #<t_nodata2
        ldy #>t_nodata2
        jmp failed
.open   lda #3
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
.refuse lda #$81
        ldx #<t_refused
        ldy #>t_refused
        jmp failed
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
        lbne .refuse
        rts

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
        bcs .progd
        lda pdone+2
        bne .prog2
        dec pdone+3
.prog2  dec pdone+2
.progd  jmp progress

; --- what a copy says while it runs, and when it fails ---------------------------------------
!zone
copy_begin:
        ldx #<t_copying
        ldy #>t_copying
        jsr status
        lda #40
        sta u0
        lda jmulti
        beq .name
        ldx #<t_file            ; one of many: the how manieth
        ldy #>t_file
        jsr sprint
        lda jn
        sta num
        lda jn+1
        sta num+1
        lda #0
        sta num+2
        sta num+3
        jsr sdec
        lda #':'
        jsr emit
        lda #' '
        jsr emit
        lda #30
        sta u0
.name   lda u0
        sta lim
        ldx #<line
        ldy #>line
        jsr sprintl
        lda #$ff
        sta plast
        lda #0
        ldx #3
.zero   sta pdone,x
        dex
        bpl .zero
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

; why a copy ended early: xerr. Too many pieces, and no room for a disk
; image in one piece, are this file's trouble; the rest ends the copying.
!zone
copy_failed:
        ldy xerr
        cpy #9
        bcc .known
        ldy #4
.known  tya
        asl
        tax
        lda .ends,y
        pha
        lda .why+1,x
        tay
        lda .why,x
        tax
        pla
        jmp failed
.why    !word t_e_broken, t_e_gone, t_e_broken, t_e_read, t_e_write, t_e_full, t_e_pieces, t_e_one, t_e_stop
.ends   !byte 2, 2, 2, 2, 2, 2, 1, 1, 2

; --- a directory made on the card ---------------------------------------------------------------
; The directory cwd names is made, if it is not there: a cluster with its
; two entries "." and "..", then the FAT, then its entry in the directory
; above it (store_finish, as for a file). A = 0: it is there now. 1: it
; cannot be (no name for one, or a file has the name). 2: the card cannot
; be read or written, or is full.
!zone
mkdir:  ldy #0
.path   lda cwd,y
        sta npath,y
        beq .pathd
        iny
        bne .path
.pathd  sty nplen
        jsr w_lookup
        cmp #0
        bne .none
        lda fent+11
        and #$10
        beq .cannot
        lda #0
        rts
.none   cmp #1
        beq .make
        cmp #4
        lbeq .card
.cannot lda #1
        rts
.make   lda #0
        sta a_nofree
        sta a_whole
        sta a_need+1
        sta o_exists
        sta xerr
        ldx #3
.zero   sta e_size,x
        dex
        bpl .zero
        lda #1
        sta a_need
        jsr alloc_start         ; a free cluster
        lbcc .card
        jsr alloc_next
        lbcc .card
        ldx #0
        txa
.clear  sta secbuf,x
        sta secbuf+256,x
        inx
        bne .clear
        ldx #10
        lda #' '
.blank  sta secbuf,x
        sta secbuf+32,x
        dex
        bne .blank
        lda #'.'
        sta secbuf
        sta secbuf+32
        sta secbuf+33
        lda #$10
        sta secbuf+11
        sta secbuf+43
        +mov32 e_cluster, a_first       ; ".": itself
        lda #<secbuf
        sta ent
        lda #>secbuf
        sta ent+1
        jsr ent_file
        +mov32 e_cluster, d_dir         ; "..": the one above, 0 if that is the root
        +cmp32 d_dir, fs_root
        bne .above
        lda #0
        sta e_cluster
        sta e_cluster+1
        sta e_cluster+2
        sta e_cluster+3
.above  lda #<(secbuf + 32)
        sta ent
        lda #>(secbuf + 32)
        sta ent+1
        jsr ent_file
        lda #0                  ; (secbuf is not the sector of a directory being read here)
        sta dc_dirty
        +mov32 cl, a_first
        jsr cl2lba
        lda fs_spc
        sta i2
.write  lda #<secbuf
        ldy #>secbuf
        jsr sd_write
        bcc .card
        +inc32 lba
        dec i2
        beq .wrote
        ldx #63                 ; the cluster's other sectors: empty
        lda #0
.empty  sta secbuf,x
        dex
        bpl .empty
        bra .write
.wrote  lda #1
        sta e_isdir
        jsr store_finish
        lda #0
        sta e_isdir
        lda xerr
        bne .card
        rts
.card   lda #2
        rts

; --- the copying's texts ------------------------------------------------------------------------
t_needserver:   !text "No server yet: F1 asks for one.", 0
t_badname:      !text "The card cannot have a file of that name.", 0
t_maynot:       !text "Not replaced: a directory, a read-only file, or a mounted disk image.", 0
t_over:         !text "There is a file of that name on the other side. Replace it? (Y/N)", 0
t_over2:        !text " is there already. Replace it? (Y/N, A: all)", 0
t_nodata2:      !text "No connection for the file. ", 0
t_nofile:       !text "The card has no such file.", 0
t_copying:      !text "Copying ", 0
t_file:         !text "file ", 0
t_copied:       !text "Copied.", 0
t_ncopied:      !text " copied", 0
t_comma:        !text ", ", 0
t_nleft:        !text " not replaced", 0
t_nbad:         !text " not. The last: ", 0
t_stopped:      !text "Stopped.", 0
t_nordir:       !text "The server's directory cannot be entered. ", 0
t_noldir:       !text "The card's directory cannot be read.", 0
t_nomkd:        !text "The server does not take the directory. ", 0
t_nomkdir:      !text "The card cannot have a directory of that name.", 0
t_toodeep:      !text "A directory's path is too long: left out.", 0
t_toomany:      !text "Too many directories wait their turn: one is left out.", 0
t_cut2:         !text "A directory has more entries than fit into memory: not all are copied.", 0
t_e_broken:     !text "The connection broke: not copied.", 0
t_e_gone:       !text "The server sent nothing for a minute: not copied.", 0
t_e_read:       !text "The card cannot be read.", 0
t_e_write:      !text "The card cannot be written.", 0
t_e_full:       !text "The card is full: not copied.", 0
t_e_pieces:     !text "The card's free room is in too many pieces: not copied.", 0
t_e_one:        !text "No room for a disk image in one piece: not copied.", 0
t_e_stop:       !text "Stopped: not copied.", 0

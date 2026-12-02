; ftpdc.asm - FTPD's settings: the file FTPD.CFG in the SD card's first
; directory, read when the server starts, and who is let in by it.
; ftpd.asm takes it in with !source.
;
;   USER=name       the name a client must give (any name, if there is no such line)
;   PASS=word       the password: with it, nothing is done for a client before it has
;                   logged in. Without this line, anyone is let in.
;   REMOTE=YES      clients from other networks than the MEGA65's own are let in too
;
; A line an entry, capitals or small letters for what is before the "=", up to 32
; characters after it. Lines that start with # or ; are for the reader. The first
; 512 bytes of the file count.
;
; Without a password the file is out of reach over the network: not listed, not
; fetched, not stored, not deleted. Otherwise anyone could set a password, or read
; the name. With one, the client that has logged in can fetch it and store a new
; one, which counts when the server is started the next time.

; --- variables --------------------------------------------------------------------------------
!set va = cvars
        +v ~cfg_auth, 1         ; a password is set
        +v ~cfg_remote, 1       ; clients from other networks too
        +v ~cfg_user, 33        ; its length, and the name
        +v ~cfg_pass, 33
        +v ~given, 33           ; the name the client gave
        +v ~logged, 1
        +v ~fails, 1
        +v ~mymask, 4           ; the network's mask, from the DHCP server
        +v ~listroot, 1         ; the listing under way is of the first directory
        +v ~cfg_key, 8
        +v ~cfg_klen, 1
        +v ~cfg_val, 33
        +v ~cfg_vlen, 1
!if va > cvars + $100 { !error "too many variables for the settings" }

!zone
; FTPD.CFG read, if it is there
cfg_load:
        lda #0
        sta cfg_auth
        sta cfg_remote
        sta cfg_user
        sta cfg_pass
        jsr fs_mount
        lbcc .done
        lda #0
        sta fat_valid
        sta fat_dirty
        sta dc_dirty
        sta dc_err
        +mov32 d_dir, fs_root
        ldx #7
-       lda cfg_name+1,x
        sta wname,x
        dex
        bpl -
        lda #8
        sta wlen
        jsr dir_find
        lbcc .done
        lda fent+11
        and #$18
        lbne .done
        lda fent+26
        sta cl
        lda fent+27
        sta cl+1
        lda fent+20
        sta cl+2
        lda fent+21
        and #$0f
        sta cl+3
        jsr cl_valid
        lbcc .done
        jsr cl2lba
        lda #<secbuf
        ldy #>secbuf
        jsr sd_read_to
        lbcc .done
        lda #<secbuf            ; ent goes through it, up to fp
        sta ent
        lda #>secbuf
        sta ent+1
        lda #<(secbuf+512)
        sta fp
        lda #>(secbuf+512)
        sta fp+1
        lda fent+30
        ora fent+31
        bne .next
        lda fent+29
        cmp #2
        bcs .next
        clc
        lda fent+28
        adc #<secbuf
        sta fp
        lda fent+29
        adc #>secbuf
        sta fp+1
.next   jsr .eof                ; a line: what is before its "="
        lbcs .done
        ldy #0
        lda (ent),y
        cmp #33
        bcs +
        inw ent                 ; (the line's end, spaces)
        bra .next
+       cmp #'#'
        lbeq .skip
        cmp #';'
        lbeq .skip
        ldx #0
-       jsr .eof
        lbcs .done
        ldy #0
        lda (ent),y
        cmp #'='
        beq .value
        cmp #13
        beq .next
        cmp #10
        beq .next
        jsr upper
        cpx #8
        bcs +
        sta cfg_key,x
        inx
+       inw ent
        bra -
.value  inw ent
        stx cfg_klen
        ldx #0                  ; and what is after it, up to the line's end
-       jsr .eof
        bcs +
        ldy #0
        lda (ent),y
        cmp #13
        beq +
        cmp #10
        beq +
        cpx #32
        bcs ++
        sta cfg_val,x
        inx
++      inw ent
        bra -
+
.trim   cpx #0                  ; (spaces at its end are not meant)
        beq +
        lda cfg_val-1,x
        cmp #' '
        bne +
        dex
        bra .trim
+       stx cfg_vlen
        ldx #<.kuser
        ldy #>.kuser
        jsr .is
        bne +
        ldx cfg_vlen
        stx cfg_user
        lbeq .next
-       lda cfg_val-1,x
        sta cfg_user,x
        dex
        bne -
        lbra .next
+       ldx #<.kpass
        ldy #>.kpass
        jsr .is
        bne +
        ldx cfg_vlen
        stx cfg_pass
        lbeq .next
        lda #1
        sta cfg_auth
-       lda cfg_val-1,x
        sta cfg_pass,x
        dex
        bne -
        lbra .next
+       ldx #<.kremote
        ldy #>.kremote
        jsr .is
        lbne .next
        lda cfg_vlen
        lbeq .next
        lda cfg_val
        jsr upper
        cmp #'Y'
        beq +
        cmp #'1'
        beq +
        cmp #'O'                ; ON
        lbne .next
        lda cfg_val+1
        jsr upper
        cmp #'N'
        lbne .next
+       lda #1
        sta cfg_remote
        lbra .next
.skip   jsr .eof
        bcs .done
        ldy #0
        lda (ent),y
        cmp #13
        lbeq .next
        cmp #10
        lbeq .next
        inw ent
        bra .skip
.done   rts
.eof    lda ent                 ; (carry set: at the end)
        cmp fp
        lda ent+1
        sbc fp+1
        rts
; is the key the text at X, Y (with a 0 after it)? Z set: yes.
.is     stx src
        sty src+1
        ldy #0
-       lda (src),y
        beq +
        cpy cfg_klen
        bcs .isnot
        cmp cfg_key,y
        bne .isnot
        iny
        bne -
+       cpy cfg_klen
        rts
.isnot  lda #1
        rts
.kuser  !text "USER", 0
.kpass  !text "PASS", 0
.kremote
        !text "REMOTE", 0

cfg_name:
        !text "/FTPD.CFG"

; may npath be touched? Not FTPD.CFG in the first directory while there is no
; password. Carry set: yes.
!zone
cfg_guard:
        lda cfg_auth
        bne .yes
        lda nplen
        cmp #9
        bne .yes
        ldx #8
-       lda npath,x
        jsr upper
        cmp cfg_name,x
        bne .yes
        dex
        bpl -
        clc
        rts
.yes    sec
        rts

; is the directory entry from Hyppo one a listing leaves out? Carry set: yes.
cfg_hidden:
        lda cfg_auth
        bne .shown
        lda listroot
        beq .shown
        lda dirent+D_NAMELEN
        cmp #8
        bne .shown
        ldx #7
-       lda dirent,x
        jsr upper
        cmp cfg_name+1,x
        bne .shown
        dex
        bpl -
        sec
        rts
.shown  clc
        rts

; is the client that sent the frame in rxb in our network (or does that not
; matter)? Carry set: yes.
!zone
cfg_local:
        lda cfg_remote
        bne .yes
        ldy #3
-       lda rxb+26,y
        eor myip,y
        and mymask,y
        bne .no
        dey
        bpl -
.yes    sec
        rts
.no     clc
        rts

; --- logging in ------------------------------------------------------------------------------
!zone
c_user: lda cfg_auth
        bne +
        ldx #<r_user
        ldy #>r_user
        jmp reply
+       lda #0
        sta logged
        ldx argx                ; the name, for when the password comes
        ldy #0
-       lda line,x
        beq +
        cpy #32
        bcs +
        sta given+1,y
        inx
        iny
        bne -
+       sty given
        ldx #<r_needpass
        ldy #>r_needpass
        jmp reply

c_pass: lda cfg_auth
        bne +
        ldx #<r_pass
        ldy #>r_pass
        jmp reply
+       lda cfg_user            ; the name, if one is asked for: letters small or capital
        beq .word
        cmp given
        bne .wrong
        tax
-       lda given,x
        jsr upper
        sta t0
        lda cfg_user,x
        jsr upper
        cmp t0
        bne .wrong
        dex
        bne -
.word   ldx argx                ; the password: as it is written
        ldy #0
-       lda line,x
        beq +
        cpy cfg_pass
        bcs .wrong
        cmp cfg_pass+1,y
        bne .wrong
        inx
        iny
        bne -
+       cpy cfg_pass
        bne .wrong
        lda #1
        sta logged
        lda #0
        sta fails
        ldx #<r_pass
        ldy #>r_pass
        jmp reply
.wrong  lda #0
        sta logged
        inc fails
        lda fails
        cmp #3
        bcs +
        ldx #<r_wrong
        ldy #>r_wrong
        jmp reply
+       lda conns+c_flags       ; the third time: that was it
        ora #CF_CLOSE
        sta conns+c_flags
        ldx #<r_toomany
        ldy #>r_toomany
        jmp reply

; the command at vec: is it one for a client that has not logged in?
; Carry set: yes (or no password is asked for).
login_ok:
        lda cfg_auth
        beq .yes
        lda logged
        bne .yes
        ldx #.freeend-.free-2
-       lda vec
        cmp .free,x
        bne +
        lda vec+1
        cmp .free+1,x
        beq .yes
+       dex
        dex
        bpl -
        clc
        rts
.yes    sec
        rts
.free   !word c_user, c_pass, c_quit, c_syst, c_feat, c_ok
.freeend

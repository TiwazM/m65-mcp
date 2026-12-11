; fat.asm - the card's FAT32, read: taken from FTPD (the memm repository's
; modules/ftpd.asm).

; --- a file's sectors, read from the card here ------------------------------------------------
!zone
; the card is at nothing: waited for, a second at most. Keeps X and Y.
sd_idle:
        lda #0
        sta sdw
        sta sdw+1
        lda #64
        sta sdw+2
-       lda $d680
        and #$03
        beq +
        inc sdw
        bne -
        inc sdw+1
        bne -
        dec sdw+2
        bne -
+       rts

; the sector lba asked for
sd_ask: jsr sd_idle
        ldx #3
-       lda lba,x
        sta $d681,x
        dex
        bpl -
        lda #$02
        sta $d680
        rts

; the sector lba read, and waited for. Carry set: it is in the card's buffer.
sd_read:
        jsr sd_ask
        jsr sd_idle
        lda $d680
        and #$63
        cmp #1
        bcs +
        sec
        rts
+       clc
        rts

; the card's layout: its partition table, and the FAT32 partition Hyppo
; has as the current disk. Carry set: known.
fs_mount:
        lda #0
        ldx #3
-       sta lba,x
        dex
        bpl -
        jsr sd_read
        lbcc .bad
        jsr far_sd
        inc ptr+1               ; the table is in the sector's second half
        ldz #$fe
        lda [ptr],z
        cmp #$55
        lbne .bad
        inz
        lda [ptr],z
        cmp #$aa
        lbne .bad
        lda disk                ; so many FAT32 partitions come before ours
        sta t0
        lda #4
        sta t1
        ldz #$c2                ; an entry's kind
.part   lda [ptr],z
        cmp #$0b
        beq +
        cmp #$0c
        bne .other
+       lda t0
        beq .ours
        dec t0
.other  tza
        clc
        adc #16
        taz
        dec t1
        bne .part
        lbra .bad
.ours   tza                     ; its first sector
        clc
        adc #4
        taz
        ldx #0
-       lda [ptr],z
        sta lba,x
        sta fs_fat,x
        sta fs_part,x
        inz
        inx
        cpx #4
        bne -
        jsr sd_read             ; the partition's first sector says the rest
        lbcc .bad
        jsr far_sd
        ldz #11
        lda [ptr],z             ; sectors of 512 bytes
        lbne .bad
        inz
        lda [ptr],z
        cmp #2
        lbne .bad
        inz
        lda [ptr],z             ; sectors a cluster: a power of two
        sta fs_spc
        lbeq .bad
        ldx #0
-       lsr
        bcs +
        inx
        bra -
+       lbne .bad
        stx fs_shift
        clc                     ; the FAT comes after the reserved sectors
        ldz #14
        lda [ptr],z
        adc fs_fat
        sta fs_fat
        inz
        lda [ptr],z
        adc fs_fat+1
        sta fs_fat+1
        bcc +
        inc fs_fat+2
        bne +
        inc fs_fat+3
+       ldx #3
-       lda fs_fat,x
        sta fs_data,x
        dex
        bpl -
        ldz #16
        lda [ptr],z             ; and the clusters after so many FATs
        lbeq .bad
        sta t0
.fats   clc
        ldz #36
        ldx #0
        ldy #4
-       lda [ptr],z
        adc fs_data,x
        sta fs_data,x
        inz
        inx
        dey
        bne -
        dec t0
        bne .fats
        clc                     ; for writing: where the partition ends,
        ldz #32
        ldx #0
        ldy #4
-       lda [ptr],z
        adc fs_part,x
        sta fs_end,x
        inz
        inx
        dey
        bne -
        ldz #36                 ; how long a FAT is and how many there are,
        ldx #0
-       lda [ptr],z
        sta fs_fatsz,x
        inz
        inx
        cpx #4
        bne -
        ldz #16
        lda [ptr],z
        sta fs_nfats
        ldz #44                 ; where the root directory starts,
        ldx #0
-       lda [ptr],z
        sta fs_root,x
        inz
        inx
        cpx #4
        bne -
        clc                     ; the sector with the count of free clusters,
        ldz #48
        lda [ptr],z
        adc fs_part
        sta fs_info
        inz
        lda [ptr],z
        adc fs_part+1
        sta fs_info+1
        lda fs_part+2
        adc #0
        sta fs_info+2
        lda fs_part+3
        adc #0
        sta fs_info+3
        sec                     ; and the last cluster: the sectors after the FATs, in clusters
        ldx #0
        ldy #4
-       lda fs_end,x
        sbc fs_data,x
        sta fs_maxcl,x
        inx
        dey
        bne -
        ldx fs_shift
        beq +
-       lsr fs_maxcl+3
        ror fs_maxcl+2
        ror fs_maxcl+1
        ror fs_maxcl
        dex
        bne -
+       inc fs_maxcl            ; (the first one is cluster 2)
        bne +
        inc fs_maxcl+1
        bne +
        inc fs_maxcl+2
        bne +
        inc fs_maxcl+3
+       ldz #0
        lda fs_spc
        lbeq .bad
        lda #1
        sta fs_ok
        sec
        rts
.bad    ldz #0
        clc
        rts

!zone
; the file whose first cluster is in f_cluster and whose length is in
; remaining, ready to be read. Carry clear: the card cannot be read.
file_open:
        lda #0
        sta sd_busy
        lda fs_ok
        bne +
        jsr fs_mount
        bcs +
        rts
+       lda remaining
        ora remaining+1
        ora remaining+2
        ora remaining+3
        bne cluster_enter
        sec
        rts

; the cluster f_cluster is the one to read now: its first sector, and from
; the FAT how many clusters follow it without a gap and which one then.
; Carry clear: there is no such cluster, or the FAT cannot be read.
cluster_enter:
        lda f_cluster+3
        and #$0f
        sta f_cluster+3
        cmp #$0f                ; the marks at the top: the chain's end, a bad cluster
        bne +
        lda f_cluster+2
        and f_cluster+1
        cmp #$ff
        bne +
        lda f_cluster
        cmp #$f0
        lbcs .bad
+       sec
        lda f_cluster
        sbc #2
        sta f_sec
        lda f_cluster+1
        sbc #0
        sta f_sec+1
        lda f_cluster+2
        sbc #0
        sta f_sec+2
        lda f_cluster+3
        sbc #0
        sta f_sec+3
        lbcc .bad               ; (clusters 0 and 1 are none)
        ldx fs_shift
        beq +
-       asl f_sec
        rol f_sec+1
        rol f_sec+2
        rol f_sec+3
        dex
        bne -
+       clc
        ldx #0
        ldy #4
-       lda f_sec,x
        adc fs_data,x
        sta f_sec,x
        inx
        dey
        bne -
        lda fs_spc
        sta f_insec
        lda f_cluster           ; the FAT's sector with this cluster's word: 128 words a sector
        asl
        lda f_cluster+1
        rol
        sta lba
        lda f_cluster+2
        rol
        sta lba+1
        lda f_cluster+3
        rol
        sta lba+2
        lda #0
        rol
        sta lba+3
        clc
        ldx #0
        ldy #4
-       lda lba,x
        adc fs_fat,x
        sta lba,x
        inx
        dey
        bne -
        jsr sd_read
        lbcc .bad
        jsr far_sd
        lda f_cluster           ; the word's place in the sector
        and #$7f
        sta t0
        asl
        asl
        sta ptr
        lda t0
        and #$40
        beq +
        inc ptr+1
+       ldx #3
-       lda f_cluster,x
        sta want,x
        dex
        bpl -
        lda #0
        sta f_run
.word   inw want                ; the next cluster, if there is no gap
        bne +
        inw want+2
+       ldz #3
        ldx #3
-       lda [ptr],z
        sta f_after,x
        dex
        dez
        bpl -
        ldz #0
        lda f_after+3
        and #$0f
        sta f_after+3
        lda t0                  ; the sector's last word: so far we know
        cmp #127
        beq .known
        ldx #3
-       lda f_after,x
        cmp want,x
        bne .known
        dex
        bpl -
        inc f_run
        inc t0
        clc
        lda ptr
        adc #4
        sta ptr
        bcc .word
        inc ptr+1
        bra .word
.known  sec
        rts
.bad    ldz #0
        clc
        rts

!zone
; a sector of the file has been taken: where the next one is. Carry clear:
; the file ends before its length does, or the FAT cannot be read.
file_advance:
        inc f_sec
        bne +
        inc f_sec+1
        bne +
        inc f_sec+2
        bne +
        inc f_sec+3
+       dec f_insec
        bne .same
        lda f_run
        beq +
        dec f_run               ; the next cluster follows this one
        inc f_cluster
        bne ++
        inc f_cluster+1
        bne ++
        inc f_cluster+2
        bne ++
        inc f_cluster+3
++      lda fs_spc
        sta f_insec
.same   sec
        rts
+       ldx #3                  ; elsewhere: the FAT's word has it
-       lda f_after,x
        sta f_cluster,x
        dex
        bpl -
        jmp cluster_enter

!zone
; a file being sent, a step: a sector the card has read into the send
; buffer, and the next one asked for while there is room for it. The
; buffer takes them one after the other and starts at its beginning again
; when all of it is acknowledged (tcp_in does that). The card is asked
; before anything is sent, so that it reads while the segment is made.
file_step:
        lda #0
        sta fresh
        lda sd_busy
        lbeq .idle
        lda $d680
        and #$03
        beq +
        sec                     ; two seconds for a sector: then it will not come
        lda ticks
        sbc sd_since
        cmp #120
        lbcs .fail
        rts
+       lda $d680
        and #$60
        lbne .fail
        lda #0
        sta sd_busy
        sta cnt                 ; 512 bytes of it, or what is left of the file
        lda #2
        sta cnt+1
        lda remaining+3
        ora remaining+2
        bne +
        lda remaining+1
        cmp #2
        bcs +
        sta cnt+1
        lda remaining
        sta cnt
+       jsr dsrc_sd
        lda conns+CONN+c_txlen
        ldy conns+CONN+c_txlen+1
        jsr ddst_far
        jsr dma_go
        clc
        lda conns+CONN+c_txlen
        adc cnt
        sta conns+CONN+c_txlen
        lda conns+CONN+c_txlen+1
        adc cnt+1
        sta conns+CONN+c_txlen+1
        sec
        lda remaining
        sbc cnt
        sta remaining
        lda remaining+1
        sbc cnt+1
        sta remaining+1
        lda remaining+2
        sbc #0
        sta remaining+2
        lda remaining+3
        sbc #0
        sta remaining+3
        ora remaining+2
        ora remaining+1
        ora remaining
        beq +
        jsr file_advance
        bcc .fail
+       inc fresh
.idle   lda remaining
        ora remaining+1
        ora remaining+2
        ora remaining+3
        bne +
        lda #1                  ; all of it is in the buffer
        sta xdone
        bra .last
+       jsr .room
        bcc .ask
        lda conns+CONN+c_txack  ; the buffer is full: what is acknowledged makes room
        ora conns+CONN+c_txack+1
        beq .last
        jsr buf_slide
        jsr .room
        bcc .ask
.last   lda hold                ; nothing more for now: the last bytes too, a short segment
        beq .send
        lda #0
        sta hold
        bra .out
.room   lda conns+CONN+c_txlen  ; (carry clear: a sector fits)
        cmp #<(FBUF_SIZE - 511)
        lda conns+CONN+c_txlen+1
        sbc #>(FBUF_SIZE - 511)
        rts
.ask    lda #1
        sta hold
        ldx #3
-       lda f_sec,x
        sta lba,x
        dex
        bpl -
        jsr sd_ask
        lda #1
        sta sd_busy
        lda ticks
        sta sd_since
.send   lda fresh
        beq .rts
.out    lda #CONN
        sta cx
        jmp tcp_out
.rts    rts
.fail   lda #3
        sta xerr
        lda #1
        sta xdone
        lda #0
        sta hold
        sta sd_busy
        rts

; what the data connection has acknowledged leaves its buffer: the rest
; moves to the front
!zone
buf_slide:
        sec
        lda conns+CONN+c_txlen
        sbc conns+CONN+c_txack
        sta cnt
        sta conns+CONN+c_txlen
        lda conns+CONN+c_txlen+1
        sbc conns+CONN+c_txack+1
        sta cnt+1
        sta conns+CONN+c_txlen+1
        lda conns+CONN+c_txack
        ldy conns+CONN+c_txack+1
        jsr dsrc_far
        lda #0
        tay
        jsr ddst_far
        jsr dma_go
        sec
        lda conns+CONN+c_txsent
        sbc conns+CONN+c_txack
        sta conns+CONN+c_txsent
        lda conns+CONN+c_txsent+1
        sbc conns+CONN+c_txack+1
        sta conns+CONN+c_txsent+1
        sec
        lda conns+CONN+c_txmax
        sbc conns+CONN+c_txack
        sta conns+CONN+c_txmax
        lda conns+CONN+c_txmax+1
        sbc conns+CONN+c_txack+1
        sta conns+CONN+c_txmax+1
        lda #0
        sta conns+CONN+c_txack
        sta conns+CONN+c_txack+1
        rts

; --- paths ---------------------------------------------------------------------------------------
!zone
; npath = the path the command's argument names: from the root if it starts
; with a slash, from the client's directory if not; "." and ".." worked out.
; Carry clear: too long.
resolve:
        ldx argx
        ldy #0
        jsr rget
        cmp #'/'
        beq .comp
-       lda cwd,y
        beq .comp
        sta npath,y
        iny
        bne -
.comp   jsr rget
        cmp #'/'
        bne +
        inx
        bne .comp
+       cmp #0
        beq .done
        stx t1                  ; a part of it: from t1 up to t2
-       jsr rget
        beq +
        cmp #'/'
        beq +
        inx
        bne -
+       stx t2
        sec
        txa
        sbc t1
        sta t0
        ldx t1
        jsr rget
        cmp #'.'
        bne .append
        lda t0
        cmp #1
        beq .skip               ; ".": here
        cmp #2
        bne .append
        inx
        jsr rget
        dex
        cmp #'.'
        bne .append
-       cpy #0                  ; "..": the last part away
        beq .skip
        dey
        lda npath,y
        cmp #'/'
        bne -
        bra .skip
.append lda #'/'
        sta npath,y
        iny
-       cpx t2
        beq .skip
        jsr rget
        sta npath,y
        inx
        iny
        cpy #240
        bcc -
        clc
        rts
.skip   ldx t2
        bra .comp
.done   lda #0
        sta npath,y
        sty nplen
        sec
        rts


; the character at X of the name resolve reads
rget:   lda line,x
        rts

; Hyppo's current directory becomes npath, all of it, or its first walklen
; characters: from the root, part by part. Carry clear: there is no such
; directory.
goto_all:
        lda nplen
        sta walklen
goto:   ldx disk
        lda #H_CDROOT
        jsr hyppo
        bcc .fail
        ldy #0
.next   cpy walklen
        bcs .ok
        iny                     ; (past the slash)
        sty t1
-       cpy walklen
        bcs +
        lda npath,y
        cmp #'/'
        beq +
        iny
        bne -
+       sty t2
        jsr find_part
        bcc .fail
        lda dirent+D_ATTR
        and #A_DIR
        beq .fail
        lda #H_CHDIR
        jsr hyppo
        bcc .fail
        ldy t2
        bra .next
.ok     sec
        rts
.fail   clc
        rts

; the file npath names: Hyppo's current directory becomes the one it is in,
; and its entry is in dirent (and the one Hyppo opens next). Carry clear: no
; such file.
find_file:
        ldy nplen
        beq .fail               ; the root is no file
-       dey
        lda npath,y
        cmp #'/'
        bne -
        sty walklen
        jsr goto
        bcc .fail
        ldy walklen
        iny
        sty t1
        lda nplen
        sta t2
        ; (into find_part)

; the entry of Hyppo's current directory whose name is npath from t1 up to
; t2, small and capital letters alike. Carry clear: none.
find_part:
        sec
        lda t2
        sbc t1
        sta t0
        beq .fail
        lda #H_OPENDIR
        jsr hyppo
        bcc .fail
        sta ffd
.entry  ldx ffd
        ldy #>dirent
        lda #H_READDIR
        jsr hyppo
        bcc .none
        lda dirent+D_ATTR
        and #A_VOLUME
        bne .entry
        lda dirent+D_NAMELEN
        cmp t0
        bne .entry
        ldx t1
        ldy #0
-       lda npath,x
        jsr upper
        sta t3
        lda dirent,y
        jsr upper
        cmp t3
        bne .entry
        inx
        iny
        cpy t0
        bne -
        ldx ffd
        lda #H_CLOSEDIR
        jsr hyppo
        sec
        rts
.none   ldx ffd
        lda #H_CLOSEDIR
        jsr hyppo
        clc
        rts

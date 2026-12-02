; ftpdw.asm - FTPD's writing side: a file from the client onto the card
; (STOR), and a file off it (DELE). ftpd.asm takes it in with !source.
;
; The card's FAT32 is written here, as it is read here; Hyppo is not asked.
; What makes that safe:
; - A file's data goes into clusters the FAT has as free, and only when
;   the client has sent all of it are the FAT and then the directory
;   written. An upload that breaks off has changed nothing the file
;   system knows of.
; - One routine writes a sector, sd_write, and it refuses every sector that
;   is not inside the FAT32 partition after its first one.
; - A file that is mounted as a disk image is neither replaced nor deleted.
;
; The pieces: the card's sectors (two buffers here, secbuf for a directory
; sector and fatbuf for a sector of the FAT), the FAT (fat_get, fat_set),
; free clusters for a file (alloc_start, alloc_next: a run of them, kept as
; up to 32 pieces until the FAT is written; a disk image must be one piece), a directory entry by entry
; (dir_open, dir_next), a name looked up in one (dir_find), a new entry
; (dir_add, with long name entries where the name needs them), and on top
; of them the upload (store_step, store_finish) and the two commands.

MINRUN          = 256           ; a new file starts where so many clusters are free in a row
D81_SECTORS     = 1600          ; a disk image: where it fits whole (a D65: 10,880 sectors)
D65_SECTORS     = 10880
RUN_MAX         = 31            ; sectors written in one go, at most (the file buffer has no more)
PIECES          = 32
EOC             = $0f           ; the top byte of the FAT's word for "no cluster follows"
STAMP_DATE      = ((2026 - 1980) << 9) | (12 << 5) | 2  ; (the clock is not read yet)
STAMP_TIME      = 12 << 11
STORE_WAIT      = 3600          ; frames without data from the client: the upload is given up

; --- the base page -------------------------------------------------------------------------
cl              = $40           ; 4: a cluster
nxt             = $44           ; 4: the FAT's word for it
ent             = $48           ; 2: the directory entry at hand, in secbuf
fp              = $4a           ; 2: the FAT's word at hand, in fatbuf
q0              = $4c           ; 4: for a while
q1              = $4d
q2              = $4e
q3              = $4f

; --- variables --------------------------------------------------------------------------------
!set va = wvars
        +v ~fs_part, 4          ; the partition's first sector
        +v ~fs_end, 4           ; and the one after its last
        +v ~fs_fatsz, 4         ; sectors a FAT
        +v ~fs_nfats, 1
        +v ~fs_root, 4          ; the root directory's first cluster
        +v ~fs_info, 4          ; the sector with the count of free clusters
        +v ~fs_maxcl, 4         ; the last cluster there is
        +v ~fat_have, 4         ; fatbuf has this sector of the FAT (counted from its first)
        +v ~fat_valid, 1
        +v ~fat_dirty, 1
        +v ~dc_cl, 4            ; the directory cursor: the cluster,
        +v ~dc_lba, 4           ; the sector (it is in secbuf),
        +v ~dc_left, 1          ; sectors of the cluster after it,
        +v ~dc_off, 2           ; and the entry in it
        +v ~dc_dirty, 1
        +v ~dc_err, 1           ; the card could not be read or written
        +v ~s_short, 11         ; cursors kept: of the entry dir_find found,
        +v ~s_lfn, 11           ; of the first of its long name entries (or the entry itself),
        +v ~s_free, 11          ; of the free entries dir_free found
        +v ~d_dir, 4            ; the directory at work: its first cluster
        +v ~wlen, 1             ; the name at work is in wname, so long
        +v ~lfn_n, 1            ; long name entries: the number of the last one seen, 0 none
        +v ~lfn_ck, 1
        +v ~lfn_len, 1
        +v ~slen, 1
        +v ~sname, 13           ; a short name: eleven bytes as in an entry, or as text
        +v ~lossy, 1
        +v ~lower, 1
        +v ~blen, 1
        +v ~n_lfn, 1
        +v ~n_need, 1
        +v ~n_have, 1
        +v ~at_end, 1
        +v ~f_atend, 1
        +v ~tail, 1
        +v ~fent, 32            ; the entry dir_find found
        +v ~o_exists, 1         ; the upload replaces a file
        +v ~o_cluster, 4
        +v ~a_first, 4          ; the file's first cluster
        +v ~a_cur, 4            ; and its last so far
        +v ~a_run, 4
        +v ~a_start, 4
        +v ~a_free, 4
        +v ~a_anyfree, 1
        +v ~a_nofree, 1         ; the card has no free cluster: only an empty file can be made
        +v ~committed, 1
        +v ~a_left, 4
        +v ~ext_n, 1            ; the file's pieces so far (in pieces: first cluster, how many)
        +v ~e_cluster, 4
        +v ~e_size, 4
        +v ~delta, 4            ; clusters freed minus clusters taken, for the card's count
        +v ~rx_on, 1            ; the data connection takes what the client sends
        +v ~rlen, 2             ; the file buffer: filled up to here,
        +v ~rpos, 2             ; written to the card up to here
        +v ~rwnd, 2             ; the window we told the client last
        +v ~w_busy, 1           ; a sector is being written
        +v ~w_since, 1
        +v ~w_last, 2           ; when the client's last data came
        +v ~w_sec, 4            ; the next sector to write
        +v ~w_left, 2           ; sectors from there on that are the file's already, in a row
        +v ~w_pend, 1           ; the file's next cluster is elsewhere: it starts at w_pendlba
        +v ~w_pendlba, 4
        +v ~w_run, 1            ; sectors still to go of the run being written in one go
        +v ~w_first, 1          ; its first one is still to come
        +v ~w_need, 1
        +v ~a_whole, 1          ; the file is a disk image: in one piece, or not at all
        +v ~a_need, 2           ; so many free clusters in a row are looked for
        +v ~w_n, 2
        +v ~wbuf, 2
        +v ~i0, 1
        +v ~i1, 1
        +v ~i2, 1
        +v ~cnt32, 4
!if va > wvars + $100 { !error "too many variables for writing" }

!macro mov32 .d, .s {
        ldx #3
.l      lda .s,x
        sta .d,x
        dex
        bpl .l
}
!macro inc32 .a {
        inc .a
        bne .d
        inc .a+1
        bne .d
        inc .a+2
        bne .d
        inc .a+3
.d
}
; (Z set: equal)
!macro cmp32 .a, .b {
        lda .a
        cmp .b
        bne .d
        lda .a+1
        cmp .b+1
        bne .d
        lda .a+2
        cmp .b+2
        bne .d
        lda .a+3
        cmp .b+3
.d
}
; (carry clear: .a < .b)
!macro less32 .a, .b {
        lda .a
        cmp .b
        lda .a+1
        sbc .b+1
        lda .a+2
        sbc .b+2
        lda .a+3
        sbc .b+3
}

; --- sectors ----------------------------------------------------------------------------------
!zone
; the target: the SD card's sector buffer, $FFD6E00
ddst_sd:
        lda #$80
        tsb $d689
        lda #$00
        sta dl+12
        lda #$6e
        sta dl+13
        lda #$0d
        sta dl+14
        lda #$ff
        sta dl+3
        rts

!zone
; the sector lba read into the buffer at A (low), Y (high). Carry clear: not read.
sd_read_to:
        sta wbuf
        sty wbuf+1
        jsr sd_read
        bcc +
        jsr dsrc_sd
        lda wbuf
        ldy wbuf+1
        jsr ddst_win
        lda #0
        sta cnt
        lda #2
        sta cnt+1
        jsr dma_go
        sec
+       rts

!zone
; is lba a sector we may write: inside the partition, after its first? Carry set: yes.
sd_guard:
        +less32 fs_part, lba
        bcs .no                 ; (lba <= the partition's first sector)
        +less32 lba, fs_end
        bcs .no
        lda fs_ok
        beq .no
        sec
        rts
.no     clc
        rts

!zone
; the card's sector buffer on its way to the sector lba: asked for, not waited for
sd_write_ask:
        jsr sd_guard
        bcc +
        jsr sd_idle
        ldx #3
-       lda lba,x
        sta $d681,x
        dex
        bpl -
        lda #$57                ; (the controller wants this before every write)
        sta $d680
        lda #$03
        sta $d680
        sec
+       rts

!zone
; the buffer at A (low), Y (high) written to the sector lba, and waited for.
; Carry clear: it is not written.
sd_write:
        sta wbuf
        sty wbuf+1
        jsr sd_guard
        bcc .no
        jsr sd_idle
        lda wbuf
        ldy wbuf+1
        jsr dsrc_win
        jsr ddst_sd
        lda #0
        sta cnt
        lda #2
        sta cnt+1
        jsr dma_go
        jsr sd_write_ask
        bcc .no
        jsr sd_idle
        lda $d680
        and #$63
        bne .no
        sec
        rts
.no     lda #1
        sta dc_err
        clc
        rts

!zone
; lba = the first sector of the cluster cl
cl2lba: sec
        lda cl
        sbc #2
        sta lba
        lda cl+1
        sbc #0
        sta lba+1
        lda cl+2
        sbc #0
        sta lba+2
        lda cl+3
        sbc #0
        sta lba+3
        ldx fs_shift
        beq +
-       asl lba
        rol lba+1
        rol lba+2
        rol lba+3
        dex
        bne -
+       clc
        ldx #0
        ldy #4
-       lda lba,x
        adc fs_data,x
        sta lba,x
        inx
        dey
        bne -
        rts

!zone
; is cl a cluster of the card: 2 or more, and not beyond the last? Carry set: yes.
cl_valid:
        lda cl+3
        ora cl+2
        ora cl+1
        bne +
        lda cl
        cmp #2
        bcc .no
+       +less32 fs_maxcl, cl
        bcc .no
        sec
        rts
.no     clc
        rts

; --- the FAT -----------------------------------------------------------------------------------
!zone
; fatbuf written to every copy of the FAT, if it was changed. Carry clear: not written.
fat_flush:
        lda fat_dirty
        beq .ok
        lda fs_nfats
        sta i2
        clc
        ldx #0
        ldy #4
-       lda fs_fat,x
        adc fat_have,x
        sta lba,x
        inx
        dey
        bne -
.copy   lda #<fatbuf
        ldy #>fatbuf
        jsr sd_write
        bcc .no
        clc
        ldx #0
        ldy #4
-       lda lba,x
        adc fs_fatsz,x
        sta lba,x
        inx
        dey
        bne -
        dec i2
        bne .copy
        lda #0
        sta fat_dirty
.ok     sec
        rts
.no     clc
        rts

!zone
; the FAT's sector with the word of cluster cl in fatbuf, and fp at the word.
; Carry clear: the card could not be read (or written, for what was there before).
fat_load:
        lda cl                  ; 128 words a sector
        asl
        lda cl+1
        rol
        sta q0
        lda cl+2
        rol
        sta q1
        lda cl+3
        rol
        sta q2
        lda fat_valid
        beq .read
        lda q0
        cmp fat_have
        bne .read
        lda q1
        cmp fat_have+1
        bne .read
        lda q2
        cmp fat_have+2
        beq .have
.read   lda q2
        pha
        lda q1
        pha
        lda q0
        pha
        jsr fat_flush
        pla
        sta q0
        pla
        sta q1
        pla
        sta q2
        bcc .no
        lda #0
        sta fat_valid
        sta fat_have+3
        lda q0
        sta fat_have
        lda q1
        sta fat_have+1
        lda q2
        sta fat_have+2
        clc
        ldx #0
        ldy #4
-       lda fs_fat,x
        adc fat_have,x
        sta lba,x
        inx
        dey
        bne -
        lda #<fatbuf
        ldy #>fatbuf
        jsr sd_read_to
        bcc .no
        lda #1
        sta fat_valid
.have   lda cl
        and #$7f
        sta q0
        asl
        asl
        sta fp
        lda q0
        and #$40
        beq +
        lda #1
+       clc
        adc #>fatbuf
        sta fp+1
        sec
        rts
.no     lda #1
        sta dc_err
        clc
        rts

!zone
; nxt = the FAT's word for cluster cl. Carry clear: not read.
fat_get:
        jsr fat_load
        bcc +
        ldy #3
        lda (fp),y
        and #$0f
        sta nxt+3
        dey
        lda (fp),y
        sta nxt+2
        dey
        lda (fp),y
        sta nxt+1
        dey
        lda (fp),y
        sta nxt
        sec
+       rts

!zone
; the FAT's word for cluster cl becomes nxt (fatbuf is written later: fat_flush)
fat_set:
        jsr fat_load
        bcc +
        ldy #3
        lda (fp),y              ; (its top four bits are not ours)
        and #$f0
        sta q0
        lda nxt+3
        and #$0f
        ora q0
        sta (fp),y
        dey
        lda nxt+2
        sta (fp),y
        dey
        lda nxt+1
        sta (fp),y
        dey
        lda nxt
        sta (fp),y
        lda #1
        sta fat_dirty
        sec
+       rts

!zone
; cl = the cluster after cl, around from the last to the first
cl_next:
        +inc32 cl
        +less32 fs_maxcl, cl
        bcs +
        lda #2
        sta cl
        lda #0
        sta cl+1
        sta cl+2
        sta cl+3
+       rts

!zone
; the chain of clusters that starts at cl given back: their words 0. Carry clear:
; the card could not be read or written.
free_chain:
        +mov32 cnt32, fs_maxcl  ; (no chain is longer than the card: a loop in it ends here)
.next   jsr cl_valid
        bcc .done
        jsr fat_get
        bcc .no
        +mov32 a_run, nxt
        lda #0
        sta nxt
        sta nxt+1
        sta nxt+2
        sta nxt+3
        jsr fat_set
        +inc32 delta
        +mov32 cl, a_run
        lda cnt32
        bne +
        lda cnt32+1
        bne ++
        lda cnt32+2
        bne +++
        lda cnt32+3
        beq .done
        dec cnt32+3
+++     dec cnt32+2
++      dec cnt32+1
+       dec cnt32
        bra .next
.done   jmp fat_flush
.no     clc
        rts

; --- clusters for a new file ----------------------------------------------------------------
!zone
; where a new file starts: from the cluster the card suggests on, the first
; place with MINRUN free clusters in a row; if there is none, the first free
; cluster. a_first is it. Carry clear: the card is full, or cannot be read.
alloc_start:
        lda #0
        sta ext_n
        sta a_anyfree
        sta a_run
        sta a_run+1
        sta a_run+2
        sta a_run+3
        lda fs_info             ; the suggestion: the cluster taken last
        sta lba
        lda fs_info+1
        sta lba+1
        lda fs_info+2
        sta lba+2
        lda fs_info+3
        sta lba+3
        lda #<secbuf
        ldy #>secbuf
        jsr sd_read_to
        lbcc .no
        ldx #3
-       lda secbuf+492,x
        sta cl,x
        dex
        bpl -
        jsr cl_valid
        bcs +
        lda #2
        sta cl
        lda #0
        sta cl+1
        sta cl+2
        sta cl+3
+       +mov32 a_left, fs_maxcl ; every cluster once
.look   jsr fat_get
        lbcc .no
        lda nxt
        ora nxt+1
        ora nxt+2
        ora nxt+3
        bne .used
        lda a_run
        ora a_run+1
        bne +
        +mov32 a_start, cl
        lda a_anyfree
        bne +
        inc a_anyfree
        +mov32 a_free, cl
+       inc a_run
        bne +
        inc a_run+1
+       lda a_run
        cmp a_need
        lda a_run+1
        sbc a_need+1
        bcc .on
        +mov32 a_first, a_start
        sec
        rts
.used   lda #0
        sta a_run
        sta a_run+1
.on     +inc32 cl
        +less32 fs_maxcl, cl
        bcs +
        lda #2                  ; around: a run does not go on from the last cluster to the first
        sta cl
        lda #0
        sta cl+1
        sta cl+2
        sta cl+3
        sta a_run
        sta a_run+1
+       lda a_left
        bne +
        lda a_left+1
        bne ++
        lda a_left+2
        bne +++
        lda a_left+3
        beq .end
        dec a_left+3
+++     dec a_left+2
++      dec a_left+1
+       dec a_left
        lda a_left
        ora a_left+1
        ora a_left+2
        ora a_left+3
        lbne .look
.end    lda a_whole             ; no such run: a disk image is not started in pieces
        bne .no
        lda a_anyfree
        beq .no
        +mov32 a_first, a_free
        sec
        rts
.no     clc
        rts

!zone
; cl = the file's next cluster: the one after its last if that is free, or the
; next free one on. The FAT is not written yet: the piece is noted in pieces.
; Carry clear: xerr says why (the card is full, the file is in too many pieces,
; the card cannot be read).
alloc_next:
        lda a_nofree
        lbne .full
        lda ext_n
        bne .more
        +mov32 cl, a_first
        lbra .new
.more   +mov32 cl, a_cur
.try    jsr cl_next
        +cmp32 cl, a_first
        lbeq .full               ; all the way around
        jsr fat_get
        lbcc .err
        lda nxt
        ora nxt+1
        ora nxt+2
        ora nxt+3
        bne .try
        +mov32 q0, a_cur        ; right after the last one? then the piece grows
        +inc32 q0
        +cmp32 q0, cl
        bne .apart
        lda ext_n
        asl
        asl
        asl
        tax
        inc pieces-4,x
        bne +
        inc pieces-3,x
        bne +
        inc pieces-2,x
        bne +
        inc pieces-1,x
+       bra .ok
.apart  lda a_whole             ; elsewhere: not for a disk image
        bne .whole
.new    lda ext_n
        cmp #PIECES
        bcs .many
        asl
        asl
        asl
        tay
        ldx #0
-       lda cl,x
        sta pieces,y
        lda #0
        sta pieces+4,y
        iny
        inx
        cpx #4
        bne -
        lda #1                  ; (Y is at the piece's count now: one cluster)
        sta pieces,y
        inc ext_n
.ok     +mov32 a_cur, cl
        sec
        rts
.full   lda #5
        !byte $2c
.many   lda #6
        !byte $2c
.whole  lda #7
        !byte $2c
.err    lda #4
        sta xerr
        clc
        rts

; the file's pieces into the FAT: every cluster's word names the next one,
; the last one's says that none follows. Carry clear: not written.
!zone
alloc_commit:
        lda #0
        sta i0                  ; the piece
.piece  lda i0
        cmp ext_n
        lbcs .done
        asl
        asl
        asl
        tay
        ldx #0
-       lda pieces,y
        sta cl,x
        lda pieces+4,y
        sta cnt32,x
        iny
        inx
        cpx #4
        bne -
.clus   +mov32 nxt, cl
        +inc32 nxt
        lda cnt32               ; the piece's last cluster? then the next piece's first, or none
        cmp #1
        bne .set
        lda cnt32+1
        ora cnt32+2
        ora cnt32+3
        bne .set
        ldx i0
        inx
        cpx ext_n
        bcc +
        lda #$ff
        sta nxt
        sta nxt+1
        sta nxt+2
        lda #EOC
        sta nxt+3
        bra .set
+       txa
        asl
        asl
        asl
        tay
        ldx #0
-       lda pieces,y
        sta nxt,x
        iny
        inx
        cpx #4
        bne -
.set    jsr fat_set
        bcc .no
        lda delta               ; one cluster less is free
        bne +
        lda delta+1
        bne ++
        lda delta+2
        bne +++
        dec delta+3
+++     dec delta+2
++      dec delta+1
+       dec delta
        +inc32 cl
        lda cnt32
        bne +
        lda cnt32+1
        bne ++
        lda cnt32+2
        bne +++
        dec cnt32+3
+++     dec cnt32+2
++      dec cnt32+1
+       dec cnt32
        lda cnt32
        ora cnt32+1
        ora cnt32+2
        ora cnt32+3
        lbne .clus
        inc i0
        lbra .piece
.done   jmp fat_flush
.no     clc
        rts

; the card's own count of free clusters, and its suggestion where to look for
; free ones, brought up to date
!zone
info_update:
        +mov32 lba, fs_info
        lda #<secbuf
        ldy #>secbuf
        jsr sd_read_to
        bcc .no
        lda secbuf              ; "RRaA" at its start, "rrAa" before the numbers
        cmp #'R'
        bne .no
        lda secbuf+3
        cmp #'A'
        bne .no
        lda secbuf+484
        cmp #'r'
        bne .no
        lda secbuf+487
        cmp #'a'
        bne .no
        lda secbuf+488          ; the count, unless it says "not known"
        and secbuf+489
        and secbuf+490
        and secbuf+491
        cmp #$ff
        beq +
        clc
        ldx #0
        ldy #4
-       lda secbuf+488,x
        adc delta,x
        sta secbuf+488,x
        inx
        dey
        bne -
+       lda ext_n
        beq +
        ldx #3
-       lda a_cur,x
        sta secbuf+492,x
        dex
        bpl -
+       lda #<secbuf
        ldy #>secbuf
        jsr sd_write
.no     lda #0
        sta delta
        sta delta+1
        sta delta+2
        sta delta+3
        rts

; --- a directory, entry by entry -----------------------------------------------------------
!zone
; the directory whose first cluster is cl: its first entry is at ent.
; Carry clear: the card could not be read.
dir_open:
        +mov32 dc_cl, cl
!zone
dir_cluster:
        jsr cl2lba
        +mov32 dc_lba, lba
        ldx fs_spc
        dex
        stx dc_left
        lda #0
        sta dc_off
        sta dc_off+1
!zone
dir_load:
        +mov32 lba, dc_lba
        lda #0
        sta dc_dirty
        lda #<secbuf
        ldy #>secbuf
        jsr sd_read_to
        bcs dir_ent
        lda #1
        sta dc_err
        clc
        rts
!zone
dir_ent:
        clc
        lda dc_off
        adc #<secbuf
        sta ent
        lda dc_off+1
        adc #>secbuf
        sta ent+1
        sec
        rts

!zone
; the sector in secbuf written back, if an entry in it was changed
dir_flush:
        lda dc_dirty
        beq +
        +mov32 lba, dc_lba
        lda #<secbuf
        ldy #>secbuf
        jsr sd_write
        bcc ++
        lda #0
        sta dc_dirty
+       sec
++      rts

!zone
; the next entry. Carry clear: there is none (the directory's last cluster
; is in dc_cl), or the card could not be read or written (dc_err).
dir_next:
        clc
        lda dc_off
        adc #32
        sta dc_off
        bcc dir_ent
        inc dc_off+1
        lda dc_off+1
        cmp #2
        bcc dir_ent
        jsr dir_flush
        bcc .no
        lda #0
        sta dc_off
        sta dc_off+1
        lda dc_left
        beq +
        dec dc_left
        +inc32 dc_lba
        jmp dir_load
+       +mov32 cl, dc_cl
        jsr fat_get
        bcc .no
        +mov32 cl, nxt
        jsr cl_valid
        bcc .end
        +mov32 dc_cl, cl
        jmp dir_cluster
.end    lda #2                  ; (the cursor stays after the last entry)
        sta dc_off+1
.no     clc
        rts

!zone
; the cursor kept at X (s_short, s_lfn or s_free, as an offset from s_short)
cur_save:
        ldy #0
-       lda dc_cl,y
        sta s_short,x
        inx
        iny
        cpy #11
        bne -
        rts

!zone
; and taken up again: its sector is read. Carry clear: not read.
cur_load:
        phx
        jsr dir_flush
        plx
        bcc +
        ldy #0
-       lda s_short,x
        sta dc_cl,y
        inx
        iny
        cpy #11
        bne -
        jmp dir_load
+       rts

; --- names -------------------------------------------------------------------------------------
!zone
; A as a capital letter (ftpd.asm's upper), and are the two the same letter?
; the name of the short entry at ent as text in sname, slen characters: "NAME.EXT"
short_text:
        ldy #0
        ldx #0
-       lda (ent),y
        cmp #' '
        beq +
        sta sname,x
        inx
+       iny
        cpy #8
        bne -
        lda (ent),y             ; an extension?
        cmp #' '
        beq .done
        lda #'.'
        sta sname,x
        inx
-       lda (ent),y
        cmp #' '
        beq +
        sta sname,x
        inx
+       iny
        cpy #11
        bne -
.done   stx slen
        rts

!zone
; the checksum the long name entries carry: of the eleven bytes at ent
short_sum:
        ldy #0
        lda #0
-       lsr
        bcc +
        ora #$80
+       clc
        adc (ent),y
        iny
        cpy #11
        bne -
        rts

!zone
; is wname a name a file may have? Carry set: yes.
name_ok:
        lda wlen
        beq .no
        cmp #65
        bcs .no
        tax
        dex
        lda wname,x             ; (a space or a dot at the end gets lost on other systems)
        cmp #' '
        beq .no
        cmp #'.'
        beq .no
        lda wname
        cmp #' '
        beq .no
-       lda wname,x
        cmp #' '
        bcc .no
        cmp #$7f
        bcs .no
        ldy #8
--      cmp .bad,y
        beq .no
        dey
        bpl --
        dex
        bpl -
        sec
        rts
.no     clc
        rts
.bad    !text 34, "*/:<>?", 92, "|"

; A for a short name: a capital for a small letter (lower is set), "_" for
; what a short name cannot have (lossy is set)
!zone
short_char:
        cmp #'a'
        bcc +
        cmp #'z'+1
        bcs .other
        and #$df
        inc lower
        rts
+       cmp #'A'
        bcc +
        cmp #'Z'+1
        bcc .ok
+       cmp #'0'
        bcc +
        cmp #'9'+1
        bcc .ok
+       ldy #15
-       cmp .may,y
        beq .ok
        dey
        bpl -
.other  inc lossy
        lda #'_'
.ok     rts
.may    !text "!#$%&'()-@^_`{}~"

!zone
; sname = the eleven bytes of a short name for wname, as far as it goes:
; lossy says that it is not the same name, lower that only small letters
; make the difference. blen = the characters before the extension.
short_make:
        lda #0
        sta lossy
        sta lower
        ldx #10
        lda #' '
-       sta sname,x
        dex
        bpl -
        ldx wlen                ; the last dot, if it is not the first character
-       dex
        bmi +
        beq +
        lda wname,x
        cmp #'.'
        bne -
        bra ++
+       ldx wlen
++      stx i0                  ; i0: where the extension's dot is (wlen: no extension)
        ldx #0
        stx i1
.base   cpx i0
        beq .ext
        lda wname,x
        cmp #' '
        beq .drop
        cmp #'.'
        beq .drop
        jsr short_char
        ldy i1
        cpy #8
        bcs .drop2
        sta sname,y
        inc i1
        bra +
.drop   inc lossy
        bra +
.drop2  inc lossy
+       inx
        bra .base
.ext    lda i1
        sta blen
        bne +
        inc lossy
+       lda #8
        sta i1
        ldx i0
.exts   inx
        cpx wlen
        bcs .done
        lda wname,x
        cmp #' '
        beq .drop3
        jsr short_char
        ldy i1
        cpy #11
        bcs .drop3
        sta sname,y
        inc i1
        bra .exts
.drop3  inc lossy
        bra .exts
.done   rts

; --- a name looked up in a directory -----------------------------------------------------
!zone
; the entry of the directory d_dir whose name is wname, small and capital
; letters alike, by its long name or its short one. Carry set: found, a copy
; of it in fent, its place in s_short, and in s_lfn the place of the first of
; the long name entries before it (or its own). Carry clear: none (or the
; card could not be read: dc_err).
dir_find:
        lda #0
        sta lfn_n
        +mov32 cl, d_dir
        jsr dir_open
        lbcc .none
.entry  ldy #0
        lda (ent),y
        lbeq .none              ; the directory's end
        cmp #$e5
        lbeq .reset
        ldy #11
        lda (ent),y
        and #$3f
        cmp #$0f
        lbeq .lfn
        lda (ent),y
        and #$08                ; the card's name
        lbne .reset
        lda lfn_n               ; a file or a directory: with a long name before it?
        cmp #1
        bne .short
        jsr short_sum
        cmp lfn_ck
        bne .short
        lda lfn_len
        cmp wlen
        bne .short
        ldx #0
-       lda lname,x
        jsr upper
        sta q0
        lda wname,x
        jsr upper
        cmp q0
        bne .short
        inx
        cpx wlen
        bne -
        bra .found
.short  jsr short_text
        lda slen
        cmp wlen
        bne .unlfn
        ldx #0
-       lda wname,x
        jsr upper
        cmp sname,x
        bne .unlfn
        inx
        cpx wlen
        bne -
.found  ldy #31
-       lda (ent),y
        sta fent,y
        dey
        bpl -
        ldx #s_short - s_short
        jsr cur_save
        lda lfn_n
        cmp #1
        beq +
        ldx #s_lfn - s_short
        jsr cur_save
+       sec
        rts
.unlfn
.reset  lda #0
        sta lfn_n
.next   jsr dir_next
        lbcs .entry
.none   clc
        rts
.lfn    ldy #0                  ; a long name entry: thirteen characters, the last ones first
        lda (ent),y
        sta q1
        and #$40
        beq +
        ldx #s_lfn - s_short    ; the first of them: the name starts anew
        jsr cur_save
        lda q1
        and #$1f
        sta lfn_n
        inc lfn_n               ; (as if the one before had been one higher)
        ldy #13
        lda (ent),y
        sta lfn_ck
        lda #$ff
        sta lfn_len
+       lda lfn_n
        beq .next               ; (entries without a first one)
        lda q1
        and #$1f
        beq .reset
        cmp #20
        bcs .reset
        tax
        inx
        cpx lfn_n               ; one lower than the one before?
        bne .reset
        sta lfn_n
        ldy #13
        lda (ent),y
        cmp lfn_ck
        bne .reset
        ldx lfn_n               ; its characters go to (number - 1) * 13
        dex
        stx q0
        txa
        asl
        asl
        sta q2
        asl
        clc
        adc q2
        adc q0
        tax
        lda #0
        sta i0
.char   ldy i0
        lda .where,y
        tay
        lda (ent),y
        sta q2
        iny
        lda (ent),y
        sta q3
        ora q2
        bne +
        cpx lfn_len             ; the name's end
        bcs .next
        stx lfn_len
        lbra .next
+       lda q3
        beq +
        cmp #$ff                ; (filling after the end)
        bne ++
        lda q2
        cmp #$ff
        lbeq .next
++      lda #$ff                ; not a character of ours: it matches nothing
        sta q2
+       lda q2
        sta lname,x
        inx
        inc i0
        lda i0
        cmp #13
        bne .char
        lda lfn_len             ; no end in the last entry: the name fills it
        cmp #$ff
        bne +
        stx lfn_len
+       lbra .next
.where  !byte 1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30

; is there an entry with the short name sname (eleven bytes) in d_dir?
; Carry set: yes.
!zone
dir_has_short:
        +mov32 cl, d_dir
        jsr dir_open
        bcc .none
.entry  ldy #0
        lda (ent),y
        beq .none
        cmp #$e5
        beq .next
        ldy #11
        lda (ent),y
        and #$3f
        cmp #$0f
        beq .next
        ldy #10
-       lda (ent),y
        cmp sname,y
        bne .next
        dey
        bpl -
        sec
        rts
.next   jsr dir_next
        bcs .entry
.none   clc
        rts

; npath taken apart: d_dir = the directory it names up to its last part,
; wname = that last part. Carry clear: there is no such directory (or npath
; is the root itself, or the card could not be read: dc_err).
!zone
path_walk:
        lda #0
        sta dc_err
        +mov32 d_dir, fs_root
        lda nplen
        beq .no
        ldy #0
.part   iny                     ; (past the slash)
        ldx #0
-       cpy nplen
        bcs +
        lda npath,y
        cmp #'/'
        beq +
        sta wname,x
        inx
        iny
        bne -
+       stx wlen
        cpy nplen
        bcs .last
        phy
        jsr dir_find
        ply
        bcc .no
        lda fent+11
        and #$10
        beq .no
        lda fent+26
        sta d_dir
        lda fent+27
        sta d_dir+1
        lda fent+20
        sta d_dir+2
        lda fent+21
        and #$0f
        sta d_dir+3
        ora d_dir+2
        ora d_dir+1
        ora d_dir
        bne .part
        +mov32 d_dir, fs_root   ; (a ".." entry's 0 is the root)
        bra .part
.last   sec
        rts
.no     clc
        rts

; --- a new entry -------------------------------------------------------------------------------
!zone
; n_need free entries in a row in d_dir: s_free is the first of them, and
; f_atend says that they reach the directory's end mark. The directory gets
; another cluster if it has no room. Carry clear: no room and no cluster, or
; the card could not be read or written.
dir_free:
        lda #0
        sta n_have
        sta at_end
        +mov32 cl, d_dir
        jsr dir_open
        bcc .no
.entry  lda at_end
        bne .free
        ldy #0
        lda (ent),y
        bne +
        inc at_end
        bra .free
+       cmp #$e5
        beq .free
        lda #0
        sta n_have
        bra .next
.free   lda n_have
        bne +
        ldx #s_free - s_short
        jsr cur_save
        lda #0
        sta f_atend
+       lda at_end
        ora f_atend
        sta f_atend
        inc n_have
        lda n_have
        cmp n_need
        bcc .next
        sec
        rts
.next   jsr dir_next
        bcs .entry
        lda dc_err
        bne .no
        jsr dir_grow            ; the last cluster is used up
        bcc .no
        lda #1
        sta at_end
        bra .entry
.no     clc
        rts

!zone
; another cluster for the directory whose last one is dc_cl: found, cleared,
; and hung on in the FAT. The cursor is at its first entry.
dir_grow:
        +mov32 cl, dc_cl
        +mov32 cnt32, fs_maxcl
.look   jsr cl_next
        jsr fat_get
        lbcc .no
        lda nxt
        ora nxt+1
        ora nxt+2
        ora nxt+3
        beq .got
        lda cnt32
        bne +
        lda cnt32+1
        bne ++
        lda cnt32+2
        bne +++
        lda cnt32+3
        lbeq .no
        dec cnt32+3
+++     dec cnt32+2
++      dec cnt32+1
+       dec cnt32
        bra .look
.got    +mov32 a_run, cl        ; (the new cluster, while cl is used for other things)
        ldx #0
        txa
-       sta secbuf,x
        sta secbuf+256,x
        inx
        bne -
        jsr cl2lba
        lda fs_spc
        sta i2
-       lda #<secbuf
        ldy #>secbuf
        jsr sd_write
        lbcc .no
        +inc32 lba
        dec i2
        bne -
        lda #$ff                ; its word: none follows; the old last one's word: this one
        sta nxt
        sta nxt+1
        sta nxt+2
        lda #EOC
        sta nxt+3
        jsr fat_set
        bcc .no
        +mov32 nxt, a_run
        +mov32 cl, dc_cl
        jsr fat_set
        bcc .no
        jsr fat_flush
        bcc .no
        lda delta
        bne +
        lda delta+1
        bne ++
        lda delta+2
        bne +++
        dec delta+3
+++     dec delta+2
++      dec delta+1
+       dec delta
        +mov32 cl, a_run
        +mov32 dc_cl, cl
        jsr cl2lba
        +mov32 dc_lba, lba
        ldx fs_spc
        dex
        stx dc_left
        lda #0
        sta dc_off
        sta dc_off+1
        sta dc_dirty
        jmp dir_ent             ; (secbuf is that sector: all 0)
.no     clc
        rts

; an entry for the file wname in d_dir: its first cluster e_cluster, its
; length e_size. Long name entries before it if the name is not a short one.
; Carry clear: not made.
!zone
dir_add:
        jsr short_make
        lda #0
        sta n_lfn
        lda lossy
        ora lower
        beq .place              ; a short name as it is
        ldx wlen                ; long name entries: thirteen characters each
        dex
        txa
        ldx #1
-       sec
        sbc #13
        bcc +
        inx
        bra -
+       stx n_lfn
        lda lossy
        beq .place              ; (only small letters: the short name is the same in capitals)
        lda #1                  ; a short name of its own: NAME~1.EXT, ~2, ... ~99
        sta tail
.tail   lda blen
        ldx tail
        cpx #10
        bcs +
        cmp #6
        bcc ++
        lda #6
        bra ++
+       cmp #5
        bcc ++
        lda #5
++      tax
        lda #'~'
        sta sname,x
        inx
        lda tail
        cmp #10
        bcc +
        ldy #'0'-1
        sec
-       iny
        sbc #10
        bcs -
        adc #10
        pha
        tya
        sta sname,x
        inx
        pla
+       ora #'0'
        sta sname,x
        inx
        lda #' '
-       cpx #8
        bcs +
        sta sname,x
        inx
        bra -
+       jsr dir_has_short
        bcc +
        inc tail
        lda tail
        cmp #100
        bcc .tail
        clc
        rts
+       lda dc_err
        lbne .no
.place  ldx n_lfn
        inx
        stx n_need
        jsr dir_free
        lbcc .no
        ldx #s_free - s_short
        jsr cur_load
        lbcc .no
        ldx #10                 ; the checksum of the short name, for the long name entries
        lda #0
        ldy #0
-       lsr
        bcc +
        ora #$80
+       clc
        adc sname,y
        iny
        cpy #11
        bne -
        sta lfn_ck
        lda n_lfn
        sta i1                  ; the long name entries, the last part of the name first
.lfn    lda i1
        lbeq .short
        ldy #31
        lda #0
-       sta (ent),y
        dey
        bpl -
        lda i1
        cmp n_lfn
        bne +
        ora #$40
+       ldy #0
        sta (ent),y
        ldy #11
        lda #$0f
        sta (ent),y
        ldy #13
        lda lfn_ck
        sta (ent),y
        ldx i1                  ; its characters: from (number - 1) * 13 of the name
        dex
        stx q0
        txa
        asl
        asl
        sta q2
        asl
        clc
        adc q2
        adc q0
        tax
        lda #0
        sta i0
.char   ldy i0
        lda .where,y
        tay
        cpx wlen
        bcc +
        beq ++
        lda #$ff                ; after the end: filled
        sta (ent),y
        iny
        sta (ent),y
        bra +++
++      lda #0                  ; the end
        sta (ent),y
        iny
        sta (ent),y
        bra +++
+       lda wname,x
        sta (ent),y
        iny
        lda #0
        sta (ent),y
+++     inx
        inc i0
        lda i0
        cmp #13
        bne .char
        lda #1
        sta dc_dirty
        jsr dir_next
        lbcc .no
        dec i1
        lbra .lfn
.short  ldy #31
        lda #0
-       sta (ent),y
        dey
        bpl -
        ldy #10
-       lda sname,y
        sta (ent),y
        dey
        bpl -
        ldy #11
        lda #$20                ; a file, changed since the last backup
        sta (ent),y
        jsr ent_file
        lda f_atend             ; at the directory's end: the mark goes after it
        beq +
        jsr dir_next
        bcc ++
        ldy #0
        tya
        sta (ent),y
        lda #1
        sta dc_dirty
        bra +
++      lda dc_err
        bne .no
+       jmp dir_flush
.no     clc
        rts
.where  !byte 1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30

!zone
; the entry at ent gets the file's first cluster, length and date
ent_file:
        ldy #14
        lda #<STAMP_TIME
        sta (ent),y
        iny
        lda #>STAMP_TIME
        sta (ent),y
        iny
        lda #<STAMP_DATE
        sta (ent),y
        iny
        lda #>STAMP_DATE
        sta (ent),y
        iny
        lda #<STAMP_DATE
        sta (ent),y
        iny
        lda #>STAMP_DATE
        sta (ent),y
        iny
        lda e_cluster+2
        sta (ent),y
        iny
        lda e_cluster+3
        sta (ent),y
        iny
        lda #<STAMP_TIME
        sta (ent),y
        iny
        lda #>STAMP_TIME
        sta (ent),y
        iny
        lda #<STAMP_DATE
        sta (ent),y
        iny
        lda #>STAMP_DATE
        sta (ent),y
        iny
        lda e_cluster
        sta (ent),y
        iny
        lda e_cluster+1
        sta (ent),y
        iny
        ldx #0
-       lda e_size,x
        sta (ent),y
        iny
        inx
        cpx #4
        bne -
        lda #1
        sta dc_dirty
        rts

; --- what a command finds out first -----------------------------------------------------
!zone
; the card's layout known, npath taken apart, and its last part looked up
; in its directory. A = 0: found (fent, s_short, s_lfn), 1: no such file, 2:
; no such directory, 3: no name for a file, 4: the card cannot be read.
w_lookup:
        lda fs_ok
        bne +
        jsr fs_mount
        bcc .card
+       lda #0
        sta fat_valid
        sta fat_dirty
        sta dc_dirty
        sta delta
        sta delta+1
        sta delta+2
        sta delta+3
        jsr path_walk
        bcs +
        lda dc_err
        bne .card
        lda #2
        rts
+       jsr name_ok
        bcs +
        lda #3
        rts
+       jsr dir_find
        bcs +
        lda dc_err
        bne .card
        lda #1
        rts
+       lda #0
        rts
.card   lda #4
        rts

!zone
; the file in fent: may it be replaced or deleted? Carry set: yes. No: a
; directory, a file marked read-only, a disk image that is mounted.
w_mayreplace:
        lda fent+11
        and #$19
        bne .no
        lda fent+26
        sta cl
        lda fent+27
        sta cl+1
        lda fent+20
        sta cl+2
        lda fent+21
        and #$0f
        sta cl+3
        +mov32 o_cluster, cl
        jsr cl_valid
        bcc .yes                ; (an empty file has no cluster)
        jsr cl2lba
        lda $d68b               ; drive 0 has an image: where does it start?
        and #$01
        beq +
        ldx #3
-       lda lba,x
        cmp $d68c,x
        bne +
        dex
        bpl -
        bra .no
+       lda $d68b
        and #$08
        beq .yes
        ldx #3
-       lda lba,x
        cmp $d690,x
        bne .yes
        dex
        bpl -
.no     clc
        rts
.yes    sec
        rts

; --- an upload ----------------------------------------------------------------------------------
!zone
; what the client sends on the data connection, into the file buffer: ad =
; how much of the segment's paylen bytes at payptr was taken
store_take:
        sec                     ; room after what is there?
        lda #<FBUF_SIZE
        sbc rlen
        sta q0
        lda #>FBUF_SIZE
        sbc rlen+1
        sta q1
        lda q0
        cmp paylen
        lda q1
        sbc paylen+1
        bcs .fits
        lda rpos                ; no: what is written to the card makes room
        ora rpos+1
        beq .part
        sec
        lda rlen
        sbc rpos
        sta cnt
        sta rlen
        lda rlen+1
        sbc rpos+1
        sta cnt+1
        sta rlen+1
        lda rpos
        ldy rpos+1
        jsr dsrc_far
        lda #0
        tay
        jsr ddst_far
        jsr dma_go
        lda #0
        sta rpos
        sta rpos+1
        bra store_take
.part   lda q0                  ; only a part of it fits
        sta ad
        lda q1
        sta ad+1
        bra +
.fits   lda paylen
        sta ad
        lda paylen+1
        sta ad+1
+       lda ad
        sta cnt
        lda ad+1
        sta cnt+1
        ora cnt
        beq +
        lda payptr
        ldy payptr+1
        jsr dsrc_win
        lda rlen
        ldy rlen+1
        jsr ddst_far
        jsr dma_go
        clc
        lda rlen
        adc ad
        sta rlen
        lda rlen+1
        adc ad+1
        sta rlen+1
        lda ticks
        sta w_last
        lda ticks+1
        sta w_last+1
+       rts

!zone
; A (high), Y (low) = the window for the client: the room in the file buffer
store_window:
        sec
        lda rlen
        sbc rpos
        sta q0
        lda rlen+1
        sbc rpos+1
        sta q1
        sec
        lda #<FBUF_SIZE
        sbc q0
        tay
        sta rwnd
        lda #>FBUF_SIZE
        sbc q1
        sta rwnd+1
        rts

!zone
; an upload, a step: sectors of what has come written to the card. What is
; there in whole sectors, and has its clusters in a row, goes in one run
; (the card is told the first, the next ones and the last: it writes a run
; much faster than sector by sector); the step asks for one sector of it
; and comes back when the card is done with that. When the client has
; closed the data connection and all is written, the file is made
; (store_finish) and xdone set. xerr: why it cannot go on.
store_step:
        lda w_busy
        beq .idle
        lda $d680
        and #$03
        beq +
        sec                     ; four seconds for a sector: then it is not written
        lda ticks
        sbc w_since
        cmp #240
        lbcs .werr
        rts
+       lda $d680
        and #$60
        lbne .werr
        lda #0
        sta w_busy
.idle   lda w_run               ; in a run: its next sector
        lbne .runsec
        sec                     ; a sector's worth there?
        lda rlen
        sbc rpos
        sta w_n
        lda rlen+1
        sbc rpos+1
        sta w_n+1
        cmp #2
        bcs .whole
        jsr rx_ended            ; less: the last of the file, if the client has sent all
        bcs +
        sec                     ; or we wait for more, but not for ever
        lda ticks
        sbc w_last
        tax
        lda ticks+1
        sbc w_last+1
        cmp #>STORE_WAIT
        bcc .rts
        bne .gone
        cpx #<STORE_WAIT
        bcc .rts
.gone   lda #1
        sta xerr
.rts    rts
+       lda w_n
        ora w_n+1
        bne +
        jsr store_finish        ; nothing left: the file is all on the card
        lda #1
        sta xdone
        rts
+       lda #1                  ; a last part of a sector
        sta w_need
        bra .ahead
.whole  lsr                     ; so many whole sectors
        cmp #RUN_MAX+1
        bcc +
        lda #RUN_MAX
+       sta w_need
        lda #0
        sta w_n
        lda #2
        sta w_n+1
.ahead  lda w_left+1            ; are so many sectors the file's already, in a row?
        lbne .enough
        lda w_left
        cmp w_need
        lbcs .enough
        lda w_pend              ; no. Its next cluster is known and elsewhere:
        beq +
        lda w_left              ; that ends the row, or starts the next one
        lbne .enough
        +mov32 w_sec, w_pendlba
        lda fs_spc
        sta w_left
        lda #0
        sta w_pend
        bra .ahead
+       jsr alloc_next          ; another cluster
        bcc .rts
        jsr cl2lba
        lda w_left
        bne +
        +mov32 w_sec, lba       ; the first of a row
        lda fs_spc
        sta w_left
        bra .ahead
+       clc                     ; right after the row?
        lda w_sec
        adc w_left
        sta q0
        lda w_sec+1
        adc w_left+1
        sta q1
        lda w_sec+2
        adc #0
        sta q2
        lda w_sec+3
        adc #0
        sta q3
        +cmp32 q0, lba
        bne +
        clc
        lda w_left
        adc fs_spc
        sta w_left
        lbcc .ahead
        inc w_left+1
        lbra .ahead
+       +mov32 w_pendlba, lba   ; no: for later
        lda #1
        sta w_pend
.enough lda w_left+1            ; the run: what there is, as far as the row goes
        bne +
        lda w_left
        cmp w_need
        bcs +
        sta w_need
+       lda w_need
        cmp #2
        bcs +
        jmp .single
+       sta w_run
        lda #1
        sta w_first
        clc                     ; (its last sector, for the guard)
        lda w_sec
        adc w_run
        sta lba
        lda w_sec+1
        adc #0
        sta lba+1
        lda w_sec+2
        adc #0
        sta lba+2
        lda w_sec+3
        adc #0
        sta lba+3
        lda lba
        bne +
        lda lba+1
        bne ++
        lda lba+2
        bne +++
        dec lba+3
+++     dec lba+2
++      dec lba+1
+       dec lba
        jsr sd_guard
        lbcc .werr
        +mov32 lba, w_sec
        jsr sd_guard
        lbcc .werr
.runsec jsr sd_idle             ; a sector of the run: into the card's buffer, and the card told
        lda rpos
        ldy rpos+1
        jsr dsrc_far
        jsr ddst_sd
        lda #0
        sta cnt
        sta w_n
        lda #2
        sta cnt+1
        sta w_n+1
        jsr dma_go
        lda w_first
        beq +
        ldx #3                  ; the first: where the run starts
-       lda w_sec,x
        sta $d681,x
        dex
        bpl -
        lda #0
        sta w_first
        lda #$04
        bra ++
+       lda #$05                ; a next one, or the last
        ldx w_run
        cpx #1
        bne ++
        lda #$06
++      ldx #$57
        stx $d680
        sta $d680
        dec w_run
        bra .wrote
.single lda w_n+1
        cmp #2
        bcs +
        lda #$03                ; a part of a sector: the rest of it 0
        sta dl+6
        lda #0
        sta dl+9
        sta cnt
        lda #2
        sta cnt+1
        jsr ddst_sd
        jsr dma_go
        lda #0
        sta dl+6
+       lda rpos
        ldy rpos+1
        jsr dsrc_far
        jsr ddst_sd
        lda w_n
        sta cnt
        lda w_n+1
        sta cnt+1
        jsr dma_go
        +mov32 lba, w_sec
        jsr sd_write_ask
        lbcc .werr
.wrote  lda #1
        sta w_busy
        lda ticks
        sta w_since
        +inc32 w_sec
        lda w_left
        bne +
        dec w_left+1
+       dec w_left
        clc
        lda rpos
        adc w_n
        sta rpos
        lda rpos+1
        adc w_n+1
        sta rpos+1
        clc
        lda e_size
        adc w_n
        sta e_size
        lda e_size+1
        adc w_n+1
        sta e_size+1
        bcc +
        inc e_size+2
        bne +
        inc e_size+3
+       lda rpos                ; all of the buffer written: it starts at its beginning again
        cmp rlen
        bne +
        lda rpos+1
        cmp rlen+1
        bne +
        lda #0
        sta rpos
        sta rpos+1
        sta rlen
        sta rlen+1
+       sec                     ; the client was told of less room than there is now, by 4 KB:
        lda rlen                ; it hears of it
        sbc rpos
        sta q0
        lda rlen+1
        sbc rpos+1
        sta q1
        sec
        lda #<FBUF_SIZE
        sbc q0
        sta q0
        lda #>FBUF_SIZE
        sbc q1
        sec
        sbc rwnd+1
        bcc +
        cmp #$10
        bcc +
        lda conns+CONN+c_flags
        ora #CF_ACK
        sta conns+CONN+c_flags
        lda #CONN
        sta cx
        jmp tcp_out
+       rts
.werr   lda #0
        sta w_busy
        lda #4
        sta xerr
        rts

; the upload ends here, whatever it was at: a run the card was told the
; start of gets its last sector, so that the card is at nothing. That
; sector is one of the file's own clusters, which no FAT names yet.
store_stop:
        lda w_run
        beq +
        lda w_first
        bne +
        jsr sd_idle
        lda #$57
        sta $d680
        lda #$06
        sta $d680
+       jsr sd_idle
        lda #0
        sta w_run
        sta w_busy
        rts

; the upload is all on the card: its clusters into the FAT, then its entry
; into the directory (or the old entry changed, and the old file's clusters
; given back). xerr: why it did not work.
!zone
store_finish:
        lda #0
        sta dc_err
        sta e_cluster
        sta e_cluster+1
        sta e_cluster+2
        sta e_cluster+3
        sta committed
        lda ext_n
        beq +
        +mov32 e_cluster, a_first
        jsr alloc_commit
        bcc .err
        inc committed
+       lda o_exists
        beq .new
        ldx #s_short - s_short  ; the old entry, with the new file in it
        jsr cur_load
        bcc .err
        jsr ent_file
        jsr dir_flush
        bcc .err
        +mov32 cl, o_cluster
        jsr free_chain
        bcc .err
        bra .info
.new    jsr dir_add
        bcs .info
        lda committed           ; no entry for it: then its clusters are free again
        beq .err
        lda #0
        sta dc_err
        sta dc_dirty
        +mov32 cl, a_first
        jsr free_chain
        lda #0
        sta ext_n
        jsr info_update
        bra .err
.info   jsr info_update
        rts
.err    lda #4
        sta xerr
        rts

; is wname a disk image's name (.D81, .D64, .D65, ...: a D and two digits)?
; a_whole says so, and a_need how many free clusters in a row to look for:
; what the image is long, or MINRUN for another file.
!zone
image_name:
        lda #0
        sta a_whole
        lda #<MINRUN
        sta a_need
        lda #>MINRUN
        sta a_need+1
        ldx wlen
        cpx #5
        bcc .no
        lda wname-4,x
        cmp #'.'
        bne .no
        lda wname-3,x
        jsr upper
        cmp #'D'
        bne .no
        lda wname-2,x
        cmp #'0'
        bcc .no
        cmp #'9'+1
        bcs .no
        lda wname-1,x
        cmp #'0'
        bcc .no
        cmp #'9'+1
        bcs .no
        inc a_whole
        ldy #<D81_SECTORS       ; its length in sectors,
        ldx #>D81_SECTORS
        cmp #'5'
        bne +
        ldy #<D65_SECTORS
        ldx #>D65_SECTORS
+       clc                     ; in clusters, a started one counted
        tya
        adc fs_spc
        sta a_need
        txa
        adc #0
        sta a_need+1
        lda a_need
        bne +
        dec a_need+1
+       dec a_need
        ldx fs_shift
        beq .no
-       lsr a_need+1
        ror a_need
        dex
        bne -
.no     rts

; --- storing and deleting: FTP's commands and the web side's requests use these ----------
!zone
; npath names a file to store: may it be, and is it there already? A = 0: yes
; (o_exists, and its place). 1: no name for a file, 2: no such directory,
; 3: the card cannot be read, 4: not this one.
stor_check:
        jsr cfg_guard
        bcc .may
        jsr w_lookup
        cmp #2
        beq .nodir
        cmp #3
        beq .name
        cmp #4
        beq .card
        cmp #1
        beq +
        jsr w_mayreplace        ; there is such a file
        bcc .may
        lda #0
+       eor #1
        sta o_exists
        lda #0
        rts
.name   lda #1
        rts
.nodir  lda #2
        rts
.card   lda #3
        rts
.may    lda #4
        rts

; room for it looked for. A = 0: go on. 3: the card cannot be read, 5: a disk
; image, and no room for it in one piece.
stor_alloc:
        lda #0
        sta a_nofree
        jsr image_name
        jsr alloc_start
        bcs +
        lda dc_err
        bne .card
        lda a_whole
        bne .whole
        inc a_nofree            ; (full: that is said when the first byte comes)
+       lda #0
        sta w_busy
        sta w_left
        sta w_left+1
        sta w_pend
        sta w_run
        sta w_first
        ldx #3
-       sta e_size,x
        dex
        bpl -
        lda #0
        rts
.whole  lda #5
        rts

; the file buffer empty, to take what the client sends
stor_buffer:
        lda #0
        sta rlen
        sta rlen+1
        sta rpos
        sta rpos+1
        sta rx_done
        lda #1
        sta rx_on
        rts

; the upload is under way: said on the screen
stor_go:
        lda #4
        sta xkind
        jsr xfer_start
        lda ticks
        sta w_last
        lda ticks+1
        sta w_last+1
        ldx #<t_store
        ldy #>t_store
        jsr print
        ldx #<npath
        ldy #>npath
        jsr print
        lda #13
        jmp chrout

; the file npath names deleted. A = 0: done. 2: no such file, 3: the card
; cannot be read or written, 4: not this one.
!zone
dele_do:
        jsr cfg_guard
        lbcc .nofile
        jsr w_lookup
        cmp #4
        lbeq .card
        cmp #0
        lbne .nofile
        jsr w_mayreplace
        lbcc .may
        ldx #s_lfn - s_short    ; its entries, the long name's first: marked as free
        jsr cur_load
        bcc .card
.mark   ldy #0
        lda #$e5
        sta (ent),y
        lda #1
        sta dc_dirty
        +cmp32 dc_lba, s_short+4
        bne +
        lda dc_off
        cmp s_short+9
        bne +
        lda dc_off+1
        cmp s_short+10
        beq .marked
+       jsr dir_next
        bcs .mark
        bra .card
.marked jsr dir_flush
        bcc .card
        +mov32 cl, o_cluster
        jsr free_chain
        bcc .card
        lda #0
        sta ext_n
        jsr info_update
        ldx #<t_delete
        ldy #>t_delete
        jsr print
        ldx #<npath
        ldy #>npath
        jsr print
        lda #13
        jsr chrout
        lda #0
        rts
.nofile lda #2
        rts
.card   lda #3
        rts
.may    lda #4
        rts

; --- FTP's commands -------------------------------------------------------------------------------
!zone
c_stor: lda mode
        lbeq c_readonly
        jsr resolve
        bcc .name
        jsr stor_check
        bne .not
        lda pasv
        beq .nodata
        jsr stor_alloc
        bne .not
        jsr stor_buffer
        jsr stor_go
        ldx #<r_stor
        ldy #>r_stor
        jmp reply
.name   lda #1
.not    asl
        tay
        ldx why-2,y
        lda why-1,y
        tay
        jmp reply
.nodata ldx #<r_usepasv
        ldy #>r_usepasv
        jmp reply

c_dele: lda mode
        lbeq c_readonly
        jsr resolve
        bcc +
        jsr dele_do
        bne .not
        ldx #<r_deleted
        ldy #>r_deleted
        jmp reply
+       lda #2
        bra .not

why:    !word r_badname, r_nofile, r_writeerr, r_maynot, r_onepiece

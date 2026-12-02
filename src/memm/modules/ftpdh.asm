; ftpdh.asm - FTPD's web side: the SD card's files for a browser, at
; http://the address/. ftpd.asm takes it in with !source.
;
;   GET /a/directory/       a page: its entries, each a link
;   GET /a/file             the file
;   PUT /a/file             the request's body becomes the file (FTPW only)
;   DELETE /a/file          the file is deleted (FTPW only)
;
; The page has a script that stores the files chosen or dropped on it with
; PUT, one after the other, saying how far each one is, and deletes with DELETE. With a password in
; FTPD.CFG the browser is asked for it (HTTP's "Basic" way: the name and
; password go over the network as they are, as FTP's do).
;
; How it is made:
; - No connection of its own. The data connection's place listens on port 80
;   whenever FTP has no use for it (pasv), and what arrives there is a
;   request, taken line by line (http_accept, http_line): the method and
;   the path, the body's length, the name and password. One browser
;   connection at a time; every answer ends with the connection closed.
; - The request is carried out between frames (http_exec), with what FTP's
;   commands use: a file goes out through the file buffer, with the
;   answer's first lines put there before its first sector; a page is made
;   in pieces like a listing (fill_html); a PUT is an upload that ends when
;   as many bytes have come as the request said, not when the connection
;   closes.

; --- variables --------------------------------------------------------------------------------
!set va = hvars
        +v ~h_on, 1             ; the data connection's place has a browser
        +v ~h_state, 1          ; 0 its request is coming, 1 it is all there, 2 it is being answered
        +v ~h_since, 2
        +v ~h_llen, 1           ; the line being received
        +v ~h_first, 1          ; the first line is done
        +v ~h_method, 1         ; 1 GET, 2 PUT, 3 DELETE, 0 another
        +v ~h_bad, 1            ; the request is not one we understand
        +v ~h_clen, 4           ; the body's length
        +v ~h_left, 4           ; and what of it is still to come
        +v ~h_authed, 1         ; the right name and password came with it
        +v ~h_part, 1           ; a page: 0 its top, 1 its entries, 2 its end
        +v ~h_code, 1
        +v ~rx_done, 1          ; all of the upload has come
        +v ~pasv, 1             ; FTP has asked for the data connection
        +v ~rsel, 1             ; bit 7: resolve reads the browser's path, not FTP's line
        +v ~h_t, 4
        +v ~h_n, 1
!if va > hvars + $100 { !error "too many variables for the web side" }

; --- the connection ----------------------------------------------------------------------------
!zone
; a browser has connected (tcp_listen). X is kept.
http_new:
        lda #1
        sta h_on
        lda #0
        sta h_state
        sta h_llen
        sta h_first
        sta h_method
        sta h_bad
        sta h_authed
        sta h_clen
        sta h_clen+1
        sta h_clen+2
        sta h_clen+3
        lda ticks
        sta h_since
        lda ticks+1
        sta h_since+1
        rts

; a segment for port 80 that is no connection's (tcp_in found nobody for it)
http_nobody:
        lda rflags
        and #F_SYN|F_ACK|F_RST
        cmp #F_SYN
        bne http_busy
; a browser's next connection comes while the one before is still being
; closed, or the place does not listen again yet: if the last answer is out,
; with our FIN, the new one gets the place
http_next:
        lda pasv
        bne http_busy
        lda xfer                ; (a transfer that only waits for its connection to close is over)
        beq +
        cmp #3
        bcc http_busy
        lda h_on
        beq http_busy
+       lda conns+CONN+c_state
        beq +
        cmp #3
        bne http_busy
        lda h_on
        beq http_busy
        lda conns+CONN+c_flags  ; (all of the answer is sent, and our FIN after it)
        and #CF_CLOSE|CF_FINOUT
        cmp #CF_CLOSE|CF_FINOUT
        bne http_busy
        lda #CONN
        sta cx
        jsr tcp_drop
+       jsr source_close
        lda #0
        sta xfer
        sta h_on
        sta rx_on
        ldx #CONN
        ldy #80
        jsr tcp_listen_on
        ldx #CONN
        stx cx
        jmp tcp_listen

; the place is taken, by a browser's transfer or by FTP's: a browser that
; comes meanwhile is not turned away but told to come again, with a page
; that asks again by itself. That takes no connection: every segment of
; such a browser is answered for itself. Its SYN gets ours; its request gets
; the page and our FIN in one segment; its FIN gets an acknowledgement.
!zone
http_busy:
        lda rflags
        and #F_RST
        bne .rts
        lda rflags
        and #F_SYN|F_FIN
        ora paylen
        ora paylen+1
        bne +
.rts    rts                     ; (a mere acknowledgement)
+       jsr reply_addr
        lda rxb+36
        sta txb+34
        lda rxb+37
        sta txb+35
        lda rxb+34
        sta txb+36
        lda rxb+35
        sta txb+37
        ldx #3                  ; our number: the one it acknowledges (a SYN acknowledges none);
-       lda rxb+42,x            ; what we acknowledge: its number, and what it sent
        sta txb+38,x
        lda rxb+38,x
        sta txb+42,x
        dex
        bpl -
        lda rflags
        and #F_ACK
        bne +
        sta txb+38
        sta txb+39
        sta txb+40
        sta txb+41
+       lda paylen
        sta ad
        lda paylen+1
        sta ad+1
        lda rflags
        and #F_SYN
        beq +
        inw ad
+       lda rflags
        and #F_FIN
        beq +
        inw ad
+       clc
        lda txb+45
        adc ad
        sta txb+45
        lda txb+44
        adc ad+1
        sta txb+44
        lda txb+43
        adc #0
        sta txb+43
        lda txb+42
        adc #0
        sta txb+42
        lda #$50
        sta txb+46
        lda #4
        sta txb+48
        lda #0
        sta txb+49
        sta txb+52
        sta txb+53
        sta tcplen+1
        lda #20
        sta tcplen
        lda rflags
        and #F_SYN
        beq +
        lda #F_SYN|F_ACK
        bra .send
+       lda paylen
        ora paylen+1
        bne +
        lda #F_ACK              ; (its FIN)
        bra .send
+       ldy #0                  ; its request: the page
-       lda h_wait,y
        beq +
        sta txb+54,y
        iny
        bne -
+       tya
        clc
        adc #20
        sta tcplen
        lda #F_ACK|F_PSH|F_FIN
.send   sta txb+47
        jmp tcp_finish

!zone
; between frames: the place listens for a browser when nobody needs it, and a
; browser's request is carried out
http_poll:
        lda h_on
        bne .on
        lda pasv
        ora xfer
        ora conns+CONN+c_state
        lbne .rts
        ldx #CONN
        lda #0
        ldy #80
        jmp tcp_listen_on
.rts    rts
.on     lda conns+CONN+c_state
        bne +
        lda xfer                ; the connection is gone: what was under way ends,
        lbne xfer_poll
        sta h_on                ; and then the place is free
        sta rx_on
        jmp store_stop
+       lda h_state
        bne +
        sec                     ; a connection without a request: five seconds, no more
        lda ticks
        sbc h_since
        tax
        lda ticks+1
        sbc h_since+1
        cmp #>300
        lbcc .rts
        bne .slow
        cpx #<300
        lbcc .rts
.slow   lda #CONN
        sta cx
        jmp tcp_abort
+       cmp #1
        lbeq http_exec
        lda xfer
        lbne xfer_poll
        rts

; --- the request, as it arrives ------------------------------------------------------------------
!zone
; a segment from the browser: ad = how much of it was taken
http_accept:
        lda h_state
        beq .head
        lda rx_on               ; the body of a PUT, or nothing we expect
        lbne http_take
        lda paylen
        sta ad
        lda paylen+1
        sta ad+1
        rts
.head   lda payptr
        sta src
        lda payptr+1
        sta src+1
        lda #0
        sta ad
        sta ad+1
.byte   lda ad
        cmp paylen
        bne +
        lda ad+1
        cmp paylen+1
        bne +
        rts                     ; the segment is used up, the request goes on
+       ldy #0
        lda (src),y
        inw src
        inw ad
        cmp #10
        beq .eol
        cmp #13
        beq .byte
        ldx h_llen
        cpx #255
        bcs .byte
        sta hline,x
        inc h_llen
        bra .byte
.eol    ldx h_llen
        lda #0
        sta hline,x
        txa
        beq .end                ; an empty line: that was the request
        jsr http_line
        lda #0
        sta h_llen
        bra .byte
.end    lda #1
        sta h_state
        lda h_method
        cmp #2
        beq +
        lda paylen              ; (what follows is not for us)
        sta ad
        lda paylen+1
        sta ad+1
        rts
+       jsr stor_buffer         ; a PUT: what follows is the file, from this segment on
        ldx #3
-       lda h_clen,x
        sta h_left,x
        dex
        bpl -
        lda h_clen
        ora h_clen+1
        ora h_clen+2
        ora h_clen+3
        bne +
        inc rx_done
+       lda ad
        pha
        lda ad+1
        pha
        lda paylen
        pha
        lda paylen+1
        pha
        sec
        lda paylen
        sbc ad
        sta paylen
        lda paylen+1
        sbc ad+1
        sta paylen+1
        lda src
        sta payptr
        lda src+1
        sta payptr+1
        jsr http_take
        pla
        sta paylen+1
        pla
        sta paylen
        pla
        sta t1
        pla
        clc
        adc ad
        sta ad
        lda t1
        adc ad+1
        sta ad+1
        rts

; a part of the body into the file buffer; when all of it has come, rx_done
http_take:
        jsr store_take
        sec
        lda h_left
        sbc ad
        sta h_left
        lda h_left+1
        sbc ad+1
        sta h_left+1
        lda h_left+2
        sbc #0
        sta h_left+2
        lda h_left+3
        sbc #0
        sta h_left+3
        bcc +
        ora h_left+2
        ora h_left+1
        ora h_left
        bne ++
+       lda #1
        sta rx_done
++      rts

; has the client sent all of the upload? Carry set: yes. For FTP that is when
; it closes the data connection; for a browser when the bytes it announced
; have come (if it closes before, nothing is kept: xerr).
rx_ended:
        lda h_on
        bne +
        lda conns+CONN+c_flags
        and #CF_FINGOT
        cmp #1
        rts
+       lda rx_done
        cmp #1
        bcs +
        lda conns+CONN+c_flags
        and #CF_FINGOT
        beq ++
        lda #1
        sta xerr
++      clc
+       rts

; a line of the request, in hline with a 0 after it
!zone
http_line:
        lda h_first
        lbne .header
        inc h_first
        ldx #<.get              ; the first one: what to do, and with what
        ldy #>.get
        lda #1
        jsr .starts
        beq .path
        ldx #<.put
        ldy #>.put
        lda #2
        jsr .starts
        beq .path
        ldx #<.delete
        ldy #>.delete
        lda #3
        jsr .starts
        beq .path
        lda #0
        sta h_method
        rts
.path   ldy #0                  ; the path, up to a space or a question mark: %xx is a character
        lda hline,x
        cmp #'/'
        bne .bad
.pchar  lda hline,x
        beq .pend
        cmp #' '
        beq .pend
        cmp #'?'
        beq .pend
        cmp #'%'
        bne +
        inx
        lda hline,x
        jsr .nib
        bcs .bad
        asl
        asl
        asl
        asl
        sta h_t
        inx
        lda hline,x
        jsr .nib
        bcs .bad
        ora h_t
        cmp #' '
        bcc .bad
+       cpy #240
        bcs .bad
        sta hpath,y
        iny
        inx
        bne .pchar
.pend   lda #0
        sta hpath,y
        rts
.bad    lda #1
        sta h_bad
        rts
.header ldx #<.clen             ; another one: how long the body is,
        ldy #>.clen
        lda #0
        jsr .starts
        bne .auth
-       lda hline,x
        cmp #' '
        bne .digit
        inx
        bne -
.digit  lda hline,x             ; a number: times ten, and the digit
        sec
        sbc #'0'
        cmp #10
        bcs .done
        pha
        ldy #3
-       lda h_clen,y
        sta h_t,y
        dey
        bpl -
        jsr .twice              ; (times two, times four, plus itself, times two)
        jsr .twice
        clc
        ldy #0
        php
-       plp
        lda h_clen,y
        adc h_t,y
        sta h_clen,y
        php
        iny
        cpy #4
        bne -
        plp
        jsr .twice
        pla
        clc
        adc h_clen
        sta h_clen
        bcc +
        inc h_clen+1
        bne +
        inc h_clen+2
        bne +
        inc h_clen+3
+       inx
        bne .digit
.done   rts
.twice  asl h_clen
        rol h_clen+1
        rol h_clen+2
        rol h_clen+3
        rts
.auth   ldx #<.authz            ; or who it is: "Basic", and name:password in base 64
        ldy #>.authz
        lda #0
        jsr .starts
        bne .done
-       lda hline,x
        cmp #' '
        bne +
        inx
        bne -
+       lda hline,x
        jsr upper
        cmp #'B'
        bne .done
        txa
        clc
        adc #5
        tax
-       lda hline,x
        cmp #' '
        bne +
        inx
        bne -
+       ldy #0
.four   jsr .six                ; four characters are three bytes
        bcs .who
        sta t2
        jsr .six
        bcs .who
        sta t3
        lda t2
        asl
        asl
        sta t2
        lda t3
        lsr
        lsr
        lsr
        lsr
        ora t2
        jsr .out
        jsr .six
        bcs .who
        sta t2
        lda t3
        asl
        asl
        asl
        asl
        sta t3
        lda t2
        lsr
        lsr
        ora t3
        jsr .out
        jsr .six
        bcs .who
        sta t3
        lda t2
        asl
        asl
        asl
        asl
        asl
        asl
        ora t3
        jsr .out
        bra .four
.who    sty h_n                 ; lname has name:password, h_n characters
        ldx #0
-       cpx h_n
        lbcs .done
        lda lname,x
        cmp #':'
        beq +
        inx
        bne -
+       stx t2                  ; the name's length, and where the password starts
        lda cfg_user
        beq +
        cmp t2
        lbne .done
        tay
-       lda lname-1,y
        jsr upper
        sta t3
        lda cfg_user,y
        jsr upper
        cmp t3
        lbne .done
        dey
        bne -
+       ldx t2
        inx
        ldy #0
-       cpx h_n
        bcs +
        cpy cfg_pass
        lbcs .done
        lda lname,x
        cmp cfg_pass+1,y
        lbne .done
        inx
        iny
        bne -
+       cpy cfg_pass
        lbne .done
        lda #1
        sta h_authed
        rts
; a byte of what base 64 says, into lname
.out    cpy #96
        bcs +
        sta lname,y
        iny
+       rts
; the next character of base 64 as its six bits. Carry set: there is none.
.six    lda hline,x
        inx
        cmp #'A'
        bcc +
        cmp #'Z'+1
        bcs +
        sbc #'A'-1              ; (carry is clear)
        clc
        rts
+       cmp #'a'
        bcc +
        cmp #'z'+1
        bcs +
        sbc #'a'-27
        clc
        rts
+       cmp #'0'
        bcc +
        cmp #'9'+1
        bcs +
        adc #4                  ; '0' is 52
        clc
        rts
+       cmp #'+'
        bne +
        lda #62
        clc
        rts
+       cmp #'/'
        bne +
        lda #63
        clc
        rts
+       dex
        sec
        rts
; A as a hexadecimal digit's value. Carry set: it is none.
.nib    jsr upper
        cmp #'0'
        bcc .nonib
        cmp #'9'+1
        bcs +
        and #$0f
        clc
        rts
+       cmp #'A'
        bcc .nonib
        cmp #'F'+1
        bcs .nonib
        sbc #'A'-11
        clc
        rts
.nonib  sec
        rts
; does hline start with the text at X, Y (capitals, a 0 after it)? Z set: yes,
; and X is behind it; then h_method = A, if A is not 0.
.starts stx dst
        sty dst+1
        sta t2
        ldy #0
-       lda (dst),y
        beq +
        sta t3
        lda hline,y
        jsr upper
        cmp t3
        bne ++
        iny
        bne -
+       tya
        tax
        lda t2
        beq +
        sta h_method
+       lda #0
++      rts
.get    !text "GET ", 0
.put    !text "PUT ", 0
.delete !text "DELETE ", 0
.clen   !text "CONTENT-LENGTH:", 0
.authz  !text "AUTHORIZATION:", 0

; --- the request carried out -------------------------------------------------------------------
!zone
http_exec:
        lda #2
        sta h_state
        lda #0
        sta xkind               ; (what goes out now is not a file's data yet)
        ldx #<t_web
        ldy #>t_web
        jsr print
        ldx h_method
        lda .mname,x
        jsr chrout
        lda #' '
        jsr chrout
        ldx #<hpath
        ldy #>hpath
        jsr print
        lda #13
        jsr chrout
        lda h_bad
        lbne .s400
        lda cfg_auth
        beq +
        lda h_authed
        lbeq .s401
+       lda #$80                ; npath from the browser's path
        sta rsel
        lda #0
        sta argx
        jsr resolve
        lda #0
        sta rsel
        lbcc .s400
        lda h_method
        cmp #1
        beq .get
        cmp #2
        lbeq .put
        cmp #3
        lbeq .delete
        lda #S405
        jmp http_status
.get    jsr cfg_guard
        lbcc .s404
        lda nplen
        beq .dir
        jsr find_file
        lbcc .s404
        lda dirent+D_ATTR
        and #A_DIR
        bne .dir
        ldx #3                  ; a file: the answer's first lines into the file buffer, then
-       lda dirent+D_LENGTH,x   ; the file follows them there
        sta remaining,x
        sta num,x
        lda dirent+D_CLUSTER,x
        sta f_cluster,x
        dex
        bpl -
        jsr file_open
        lbcc .s500
        jsr http_begin
        ldx #<h_file
        ldy #>h_file
        jsr put_str
        jsr put_dec
        ldx #<h_end
        ldy #>h_end
        jsr put_str
        lda #<dbuf
        ldy #>dbuf
        jsr dsrc_win
        lda #0
        tay
        jsr ddst_far
        lda outn
        sta cnt
        lda outn+1
        sta cnt+1
        jsr dma_go
        jsr http_out
        lda #3
        sta xkind
        bra .go
.dir    ldx #0
        lda nplen
        bne +
        inx
+       stx listroot
        jsr goto_all
        lbcc .s404
        lda #H_OPENDIR
        jsr hyppo
        lbcc .s404
        sta xfd
        lda #5
        sta xkind
        lda #0
        sta h_part
        sta conns+CONN+c_txlen
        sta conns+CONN+c_txlen+1
.go     lda #0
        sta xdone
        sta xerr
        sta hold
        lda #2
        sta xfer
        lda #CONN               ; (a file's first lines go at once: an empty file has no more)
        sta cx
        jmp tcp_out
.put    lda mode
        lbeq .s403
        jsr stor_check
        bne .why
        jsr stor_alloc
        bne .why
        jsr stor_go
        lda #2
        sta xfer
        rts
.delete lda mode
        lbeq .s403
        jsr dele_do
        bne .why
        lda #S200
        jmp http_status
.why    tax                     ; (what stor_check, stor_alloc and dele_do say, as HTTP says it)
        lda .codes-1,x
        jmp http_status
.s400   lda #S400
        !byte $2c
.s401   lda #S401
        !byte $2c
.s403   lda #S403
        !byte $2c
.s404   lda #S404
        !byte $2c
.s500   lda #S500
        jmp http_status
.codes  !byte S400, S404, S500, S409, S507
.mname  !text "?GPD"

; an answer of a few lines: A = which. Then the connection is closed.
!zone
S200 = 0
S201 = 1
S400 = 2
S401 = 3
S403 = 4
S404 = 5
S405 = 6
S409 = 7
S500 = 8
S507 = 9
http_status:
        sta h_code
        lda #0
        sta rx_on
        sta xkind
        jsr http_begin
        ldx #<h_http
        ldy #>h_http
        jsr put_str
        jsr .text
        ldx #<h_plain
        ldy #>h_plain
        jsr put_str
        lda h_code
        cmp #S401
        bne +
        ldx #<h_ask
        ldy #>h_ask
        jsr put_str
+       ldx #<t_crlf
        ldy #>t_crlf
        jsr put_str
        jsr .text
        ldx #<t_crlf
        ldy #>t_crlf
        jsr put_str
        jsr http_out
        lda conns+CONN+c_flags
        ora #CF_CLOSE
        sta conns+CONN+c_flags
        lda #CONN
        sta cx
        jmp tcp_out
.text   lda h_code
        asl
        tax
        ldy .texts+1,x
        lda .texts,x
        tax
        jmp put_str
.texts  !word .t200, .t201, .t400, .t401, .t403, .t404, .t405, .t409, .t500, .t507
.t200   !text "200 OK", 0
.t201   !text "201 Created", 0
.t400   !text "400 Not a request or a name this server understands", 0
.t401   !text "401 A name and a password, please", 0
.t403   !text "403 This server only reads the card (it was started with FTP, not FTPW)", 0
.t404   !text "404 Not on the card", 0
.t405   !text "405 Only GET, PUT and DELETE", 0
.t409   !text "409 Not this one: a directory, read-only, or mounted as a disk", 0
.t500   !text "500 The SD card could not be read or written", 0
.t507   !text "507 No room on the card for a disk image in one piece", 0

; what is written from here on goes into the data connection's buffer
http_begin:
        lda #<dbuf
        sta out
        lda #>dbuf
        sta out+1
        lda #0
        sta outn
        sta outn+1
        sta sink
        rts

; and that is what the data connection has to send
http_out:
        lda outn
        sta conns+CONN+c_txlen
        lda outn+1
        sta conns+CONN+c_txlen+1
        lda #0
        sta conns+CONN+c_txack
        sta conns+CONN+c_txack+1
        sta conns+CONN+c_txsent
        sta conns+CONN+c_txsent+1
        sta conns+CONN+c_txmax
        sta conns+CONN+c_txmax+1
        rts

; an upload from a browser is on the card: it is told so (xfer_poll closes then)
http_stored:
        lda h_on
        beq +
        lda #S201
        sta h_code
        jsr http_begin
        ldx #<h_http
        ldy #>h_http
        jsr put_str
        ldx #<h_made
        ldy #>h_made
        jsr put_str
        jsr http_out
+       rts

; --- a page ---------------------------------------------------------------------------------------
!zone
; the data connection's buffer filled with the next piece of a directory's page
fill_html:
        lda h_part
        bne .entries
        inc h_part
        ldx #<h_page1           ; its top: where its links start from, its title
        ldy #>h_page1
        jsr put_str
        jsr .path
        ldx #<h_page2
        ldy #>h_page2
        jsr put_str
        ldx #0
-       lda npath,x
        beq +
        jsr put_esc
        inx
        bne -
+       ldx #<h_page3
        ldy #>h_page3
        jsr put_str
        lda mode
        beq +
        ldx #<h_upload
        ldy #>h_upload
        jsr put_str
+       ldx #<h_table
        ldy #>h_table
        jsr put_str
        jmp fill_set
.entries
        cmp #2
        lbeq .bottom
.entry  lda outn+1              ; room for another row? (one can be 500 bytes)
        cmp #>(DBUF_SIZE - 768)
        lbcs fill_set
        ldx xfd
        ldy #>dirent
        lda #H_READDIR
        jsr hyppo
        bcs +
        inc h_part              ; no more: the end is the next piece
        jmp fill_set
+       lda dirent+D_ATTR
        and #A_VOLUME
        bne .entry
        lda dirent              ; not "." and ".."
        cmp #'.'
        bne +
        lda dirent+D_NAMELEN
        cmp #1
        beq .entry
        cmp #2
        bne +
        lda dirent+1
        cmp #'.'
        beq .entry
+       jsr cfg_hidden
        bcs .entry
        ldx #<h_row1
        ldy #>h_row1
        jsr put_str
        ldx #0
-       cpx dirent+D_NAMELEN
        beq +
        lda dirent,x
        jsr put_enc
        inx
        bne -
+       jsr .slash
        ldx #<h_row2
        ldy #>h_row2
        jsr put_str
        ldx #0
-       cpx dirent+D_NAMELEN
        beq +
        lda dirent,x
        jsr put_esc
        inx
        bne -
+       jsr .slash
        ldx #<h_row3
        ldy #>h_row3
        jsr put_str
        lda dirent+D_ATTR
        and #A_DIR
        bne +
        ldx #3
-       lda dirent+D_LENGTH,x
        sta num,x
        dex
        bpl -
        jsr put_dec
        lda mode
        beq +
        ldx #<h_row4
        ldy #>h_row4
        jsr put_str
+       ldx #<t_crlf
        ldy #>t_crlf
        jsr put_str
        jmp .entry
.bottom ldx #<h_bottom
        ldy #>h_bottom
        jsr put_str
        lda mode
        beq +
        ldx #<h_script
        ldy #>h_script
        jsr put_str
+       lda #1
        sta xdone
        jsr source_close
        jmp fill_set
; a slash after a directory's name
.slash  lda dirent+D_ATTR
        and #A_DIR
        beq +
        lda #'/'
        jsr put_chr
+       rts
; npath as a link: its slashes as they are, a slash at its end
.path   ldx #0
-       lda npath,x
        beq +
        cmp #'/'
        beq ++
        jsr put_enc
        inx
        bne -
++      jsr put_chr
        inx
        bne -
+       lda #'/'
        jmp put_chr

; A into a link: letters, digits and - . _ ~ as they are, everything else as %xx. X is kept.
!zone
put_enc:
        cmp #'0'
        bcc .enc
        cmp #'9'+1
        bcc .plain
        cmp #'A'
        bcc .enc
        cmp #'Z'+1
        bcc .plain
        cmp #'a'
        bcc .enc
        cmp #'z'+1
        bcc .plain
.enc    cmp #'-'
        beq .plain
        cmp #'.'
        beq .plain
        cmp #'_'
        beq .plain
        cmp #'~'
        beq .plain
        pha
        lda #'%'
        jsr put_chr
        pla
        pha
        lsr
        lsr
        lsr
        lsr
        jsr .digit
        pla
        and #$0f
.digit  cmp #10
        bcc +
        adc #6                  ; (carry is set: 'A' - '9' - 1 more)
+       adc #'0'
.plain  jmp put_chr

; A into the page's text: & and < written so that they are not taken for more. X is kept.
put_esc:
        cmp #'&'
        bne +
        phx
        ldx #<h_amp
        ldy #>h_amp
        jsr put_str
        plx
        rts
+       cmp #'<'
        bne +
        phx
        ldx #<h_lt
        ldy #>h_lt
        jsr put_str
        plx
        rts
+       jmp put_chr

; --- the texts -----------------------------------------------------------------------------------
h_http: !text "HTTP/1.0 ", 0
h_plain:
        !text 13, 10, "Connection: close", 13, 10, "Content-Type: text/plain", 13, 10, 0
h_ask:  !text "WWW-Authenticate: Basic realm=", 34, "MEGA65", 34, 13, 10, 0
h_made: !text "201 Created", 13, 10, "Connection: close", 13, 10, "Content-Length: 0", 13, 10, 13, 10, 0
h_file: !text "HTTP/1.0 200 OK", 13, 10, "Content-Type: application/octet-stream", 13, 10, "Content-Length: ", 0
h_end:  !text 13, 10, "Connection: close", 13, 10, 13, 10, 0
h_page1:
        !text "HTTP/1.0 200 OK", 13, 10, "Content-Type: text/html", 13, 10, "Cache-Control: no-store", 13, 10
        !text "Connection: close", 13, 10, 13, 10
        !text "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        !text "<title>MEGA65</title><style>body{font:16px sans-serif;margin:1.5em}a{text-decoration:none}"
        !text "td{padding:.15em 1em .15em 0}td+td{text-align:right}</style><base href='", 0
h_page2:
        !text "'><h3>MEGA65 ", 0
h_page3:
        !text "/</h3><p><a href='..'>..</a>", 13, 10, 0
h_upload:
        !text "<p><input type=file id=f multiple> or drop files on this page <b id=s></b>", 13, 10, 0
h_table:
        !text "<table>", 13, 10, 0
h_row1: !text "<tr><td><a href='", 0
h_row2: !text "'>", 0
h_row3: !text "</a><td>", 0
h_row4: !text "<td><button onclick=d(this)>delete</button>", 0
h_bottom:
        !text "</table>", 13, 10, 0
h_script:
        !text "<script>var f=document.getElementById('f'),s=document.getElementById('s'),b=0;"
        !text "function p(x,i,n){return new Promise(function(ok,no){var r=new XMLHttpRequest(),"
        !text "w=x.name+(n>1?' ('+(i+1)+' of '+n+')':'')+': ';s.textContent=w+'0%';"
        !text "r.open('PUT',encodeURIComponent(x.name));"
        !text "r.upload.onprogress=function(e){var c=Math.floor(100*e.loaded/e.total);"
        !text "s.textContent=w+(c<100?c+'%':'writing the last of it')};"
        !text "r.onload=function(){r.status<300?ok():no(r.responseText)};"
        !text "r.onerror=function(){no('the connection broke')};r.send(x)})}"
        !text "async function u(l){if(b)return;b=1;for(var i=0;i<l.length;i++){"
        !text "try{await p(l[i],i,l.length)}catch(e){alert(l[i].name+': '+e);break}}b=0;location.reload()}"
        !text "addEventListener('click',function(e){if(b&&e.target.closest('a,button')){e.preventDefault();"
        !text "e.stopPropagation();alert('One thing at a time: a file is still being stored.')}},true);"
        !text "onbeforeunload=function(){if(b)return 1};"
        !text "f.onchange=()=>u(f.files);document.ondragover=e=>e.preventDefault();"
        !text "document.ondrop=e=>{e.preventDefault();u(e.dataTransfer.files)};"
        !text "function d(b){var a=b.parentNode.parentNode.querySelector('a');"
        !text "if(confirm('Delete '+a.textContent+'?'))fetch(a.href,{method:'DELETE'})"
        !text ".then(r=>r.ok?location.reload():r.text().then(alert))}</script>", 13, 10, 0
h_wait: !text "HTTP/1.0 503 Busy", 13, 10, "Content-Type: text/html", 13, 10, "Retry-After: 2", 13, 10
        !text "Connection: close", 13, 10, 13, 10, "<meta http-equiv=refresh content=2>"
        !text "<p>The MEGA65 is busy with another transfer. This page asks again by itself.", 13, 10, 0
h_amp:  !text "&amp;", 0
h_lt:   !text "&lt;", 0

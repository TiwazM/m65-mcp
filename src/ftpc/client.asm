; client.asm - what a client needs on top of FTPD's network code: another
; machine's Ethernet address asked for (ARP), a connection opened from our
; side, and FTP from the asking side.
;
; FTP here is one command at a time: it is sent, and the program waits for
; the server's reply (ftp_wait) while pump keeps the network going. What
; the server sends is taken apart as it comes (app_accept, called by
; tcp_in): the replies on the control connection line by line into a small
; queue of their first digits, a listing on the data connection line by
; line into the right panel's list, a file into the file buffer.

!set va = cvars
        +v ~connected, 1
        +v ~lport, 2            ; the port our last connection came from
        +v ~wlimit, 2           ; waiting: so many frames,
        +v ~wfrom, 2            ; from this one
        +v ~wconn, 1
        +v ~arp_ip, 4           ; whose Ethernet address we ask for
        +v ~arp_mac, 6
        +v ~arp_wait, 1
        +v ~arp_tries, 1
        +v ~sip, 4              ; the server
        +v ~rblen, 1            ; the reply's line so far
        +v ~lblen, 1            ; the listing's
        +v ~lmode, 1            ; the data connection brings a listing
        +v ~lkind, 1            ; 1 MLSD's lines, 2 LIST's
        +v ~use_mlsd, 1
        +v ~ltry, 1
        +v ~rq_n, 1             ; replies waiting to be looked at,
        +v ~rq, 8               ; their first digits
        +v ~pasv_ok, 1
        +v ~pv, 6               ; the six numbers of the reply to PASV
        +v ~noop_at, 2
        +v ~total, 4            ; the file being copied: its length,
        +v ~pdone, 4            ; and how much of it is done
        +v ~plast, 1
        +v ~pa, 4
        +v ~pb, 4
        +v ~pq, 1
        +v ~active, 1           ; the panel with the bar: 0 the card's, PV the server's
        +v ~lfd, 1
        +v ~prow, 1
        +v ~pcol, 1
        +v ~fmask, 1
        +v ~foff, 1
        +v ~flen, 1
        +v ~pan, 32             ; the two lists (panel.asm)
        +v ~sport, 2            ; the server's port, low byte first
        +v ~lerr, 1             ; the listing did not come
        +v ~halt, 1             ; RUN/STOP was pressed
        +v ~jsrc, 1             ; a copy: the side it comes from (0 the card, PV the server),
        +v ~jmulti, 1           ; it is more than one file,
        +v ~jmarked, 1          ; of the list at work only what is marked,
        +v ~jall, 1             ; files that are there already are replaced without a question,
        +v ~jdeep, 1            ; a directory was among it,
        +v ~jstop, 1            ; it ends here,
        +v ~jres, 1             ; how the last file went: 0 copied, 1 not, 2 not and nothing more will, 3 not wanted
        +v ~jwhy, 1             ; jmsg has what was said about one that was not
        +v ~jn, 2               ; files begun,
        +v ~jok, 2              ; copied,
        +v ~jbad, 2             ; not copied,
        +v ~jleft, 2            ; not replaced
        +v ~mkdig, 1
!if va > cvars + $100 { !error "too many variables for the client" }

F_HOST          = 0             ; what was typed, in fields
F_USER          = 64
F_PASS          = 128
FIELD_MAX       = 60

; --- ARP ------------------------------------------------------------------------------------
!zone
; an ARP frame has come: a question for our address is answered, an answer
; to our own question is kept
arp_in: lda rxb+20
        bne .no
        lda rxb+21
        cmp #2
        beq .answer
        cmp #1
        bne .no
        lda myip
        ora myip+1
        ora myip+2
        ora myip+3
        beq .no
        ldx #3
-       lda rxb+38,x
        cmp myip,x
        bne .no
        dex
        bpl -
        ldx #5
-       lda rxb+22,x
        sta txb,x
        sta txb+32,x
        lda mymac,x
        sta txb+6,x
        sta txb+22,x
        dex
        bpl -
        ldx #3
-       lda rxb+28,x
        sta txb+38,x
        lda myip,x
        sta txb+28,x
        dex
        bpl -
        ldx #9
-       lda arp_head,x
        sta txb+12,x
        dex
        bpl -
        lda #2
        sta txb+21
        lda #42
        sta sendlen
        lda #0
        sta sendlen+1
        jmp eth_send
.no     rts
.answer lda arp_wait
        beq .no
        ldx #3
-       lda rxb+28,x
        cmp arp_ip,x
        bne .no
        dex
        bpl -
        ldx #5
-       lda rxb+22,x
        sta arp_mac,x
        dex
        bpl -
        lda #0
        sta arp_wait
        rts
arp_head:
        !byte $08, $06, $00, $01, $08, $00, $06, $04, $00, $01

; the Ethernet address of arp_ip asked for, into arp_mac. Carry set: it answered.
!zone
arp_resolve:
        lda #3
        sta arp_tries
.again  lda #1
        sta arp_wait
        ldx #5
-       lda #$ff
        sta txb,x
        lda mymac,x
        sta txb+6,x
        sta txb+22,x
        lda #0
        sta txb+32,x
        dex
        bpl -
        ldx #3
-       lda myip,x
        sta txb+28,x
        lda arp_ip,x
        sta txb+38,x
        dex
        bpl -
        ldx #9
-       lda arp_head,x
        sta txb+12,x
        dex
        bpl -
        lda #42
        sta sendlen
        lda #0
        sta sendlen+1
        jsr eth_send
        ldx #60
        ldy #0
        jsr wait_set
-       jsr pump
        lda arp_wait
        beq .got
        jsr wait_over
        bcc -
        dec arp_tries
        bne .again
        lda #0
        sta arp_wait
        clc
        rts
.got    sec
        rts

; --- TCP: a connection opened by us -------------------------------------------------------
!zone
; connection X to the machine and port in its c_rip, c_rmac and c_rport: our SYN
tcp_connect:
        stx cx
        inc lport               ; from a port not used before
        bne +
        inc lport+1
+       lda lport+1
        ora #$c0
        sta conns+c_lport,x
        lda lport
        sta conns+c_lport+1,x
        inc isn                 ; our own first number
        lda isn
        sta conns+c_una,x
        lda ticks
        sta conns+c_una+1,x
        lda $d012
        sta conns+c_una+2,x
        lda ticks+1
        sta conns+c_una+3,x
        lda #0
        sta conns+c_flags,x
        sta conns+c_tries,x
        sta conns+c_dup,x
        sta conns+c_rec,x
        sta conns+c_txlen,x
        sta conns+c_txlen+1,x
        sta conns+c_txack,x
        sta conns+c_txack+1,x
        sta conns+c_txsent,x
        sta conns+c_txsent+1,x
        sta conns+c_txmax,x
        sta conns+c_txmax+1,x
        sta conns+c_rcv,x
        sta conns+c_rcv+1,x
        sta conns+c_rcv+2,x
        sta conns+c_rcv+3,x
        sta conns+c_wnd,x
        sta conns+c_wnd+1,x
        lda #<536
        sta conns+c_mss,x
        lda #>536
        sta conns+c_mss+1,x
        lda #RTO0
        sta conns+c_rto,x
        lda #4                  ; (the state "our SYN is out")
        sta conns+c_state,x
        ; (into tcp_syn)

; the SYN of connection cx, with our largest segment
tcp_syn:
        ldx cx
        lda #0
        sta ad
        sta ad+1
        jsr tcp_head
        lda #$60
        sta txb+46
        lda #F_SYN
        sta txb+47
        lda #2
        sta txb+54
        lda #4
        sta txb+55
        lda #>1460
        sta txb+56
        lda #<1460
        sta txb+57
        lda #24
        sta tcplen
        lda #0
        sta tcplen+1
        jsr tcp_finish
        ldx cx
        lda conns+c_rto,x
        sta conns+c_timer,x
        rts

; a segment for connection X while its SYN is out: the other side's SYN with
; the acknowledgement of ours opens it, a reset says that nobody listens
!zone
tcp_synsent:
        lda rflags
        and #F_RST
        beq +
        jmp tcp_drop
+       lda rflags
        and #F_SYN|F_ACK
        cmp #F_SYN|F_ACK
        bne .no
        sec                     ; it acknowledges our SYN: our number plus one
        lda rxb+45
        sbc conns+c_una+3,x
        cmp #1
        bne .no
        lda rxb+38              ; we expect its number plus one
        sta conns+c_rcv,x
        lda rxb+39
        sta conns+c_rcv+1,x
        lda rxb+40
        sta conns+c_rcv+2,x
        lda rxb+41
        sta conns+c_rcv+3,x
        lda #1
        sta ad
        lda #0
        sta ad+1
        txa
        clc
        adc #c_rcv
        tay
        jsr seq_add
        lda rxb+42
        sta conns+c_una,x
        lda rxb+43
        sta conns+c_una+1,x
        lda rxb+44
        sta conns+c_una+2,x
        lda rxb+45
        sta conns+c_una+3,x
        lda rxb+48
        sta conns+c_wnd+1,x
        lda rxb+49
        sta conns+c_wnd,x
        jsr tcp_peer_mss
        lda #3
        sta conns+c_state,x
        lda #0
        sta conns+c_timer,x
        sta conns+c_tries,x
        lda #RTO0
        sta conns+c_rto,x
        lda conns+c_flags,x
        ora #CF_ACK
        sta conns+c_flags,x
        jmp tcp_out
.no     rts

; connection X is waited for, eight seconds at most. Carry set: it is open.
!zone
conn_wait:
        stx wconn
        ldx #<480
        ldy #>480
        jsr wait_set
-       ldx wconn
        lda conns+c_state,x
        cmp #3
        beq .open
        cmp #0
        beq .no
        jsr pump
        jsr stopkey
        bcs +
        jsr wait_over
        bcc -
+       ldx wconn
        stx cx
        jsr tcp_drop
.no     clc
        rts
.open   sec
        rts

; --- what comes on a connection -------------------------------------------------------------
!zone
; data of a segment in sequence: all of it is taken (ad), but for a file,
; of which the file buffer takes what it has room for
app_accept:
        lda cx
        beq +
        lda rx_on
        lbne store_take
        lda lmode
        bne +
        bra .all                ; nothing is expected there: dropped
+       lda payptr
        sta ap
        lda payptr+1
        sta ap+1
        lda paylen
        sta an
        lda paylen+1
        sta an+1
.next   lda an
        ora an+1
        beq .all
        ldy #0
        lda (ap),y
        inw ap
        dew an
        cmp #10
        beq .eol
        cmp #13
        beq .next
        ldx cx
        bne .list
        ldx rblen
        cpx #250
        bcs .next
        sta rbuf,x
        inc rblen
        bra .next
.list   ldx lblen
        cpx #250
        bcs .next
        sta lbuf,x
        inc lblen
        bra .next
.eol    lda cx
        bne +
        ldx rblen
        lda #0
        sta rbuf,x
        sta rblen
        jsr reply_line
        bra .next
+       ldx lblen
        lda #0
        sta lbuf,x
        sta lblen
        jsr list_line
        bra .next
.all    lda paylen
        sta ad
        lda paylen+1
        sta ad+1
        ldz #0
        rts

; A line of the server's reply is in rbuf. Three digits and then no hyphen:
; that is a reply (the other lines are more text of one). Its first digit
; goes into the queue, its text is kept to be shown; of the reply to PASV
; the numbers are read at once, of the reply to PWD the directory.
!zone
reply_line:
        ldx #2
-       lda rbuf,x
        cmp #'0'
        bcc .no
        cmp #'9'+1
        bcs .no
        dex
        bpl -
        lda rbuf+3
        cmp #'-'
        beq .no
        ldx rq_n
        cpx #8
        bcs +
        lda rbuf
        sta rq,x
        inc rq_n
+       ldx #0
-       lda rbuf,x
        sta rlast,x
        beq +
        inx
        cpx #70
        bne -
        lda #0
        sta rlast,x
+       lda rbuf
        cmp #'2'
        bne .no
        lda rbuf+1
        cmp #'2'
        bne +
        lda rbuf+2
        cmp #'7'
        beq .pasv
+       lda rbuf+1
        cmp #'5'
        bne .no
        lda rbuf+2
        cmp #'7'
        beq .pwd
.no     rts

; "227 Entering Passive Mode (a,b,c,d,p,q)": six numbers
.pasv   ldx #3
-       lda rbuf,x              ; from the bracket on, if there is one
        beq +
        cmp #'('
        beq ++
        inx
        bne -
+       ldx #3
++      ldy #0
.num    lda rbuf,x              ; to the next digit
        beq .no
        cmp #'0'
        bcc +
        cmp #'9'+1
        bcc ++
+       inx
        bne .num
++      lda #0
        sta u0
-       lda rbuf,x
        cmp #'0'
        bcc +
        cmp #'9'+1
        bcs +
        and #$0f
        sta u1
        lda u0                  ; times ten, plus the digit
        asl
        sta u0
        asl
        asl
        clc
        adc u0
        clc
        adc u1
        sta u0
        inx
        bne -
+       lda u0
        sta pv,y
        iny
        cpy #6
        bne .num
        lda #1
        sta pasv_ok
        rts

; '257 "/a/b" is the current directory': what is between the quotes
.pwd    ldx #3
-       lda rbuf,x
        beq .no
        inx
        cmp #'"'
        bne -
        ldy #0
-       lda rbuf,x
        beq +
        cmp #'"'
        beq +
        sta rcwd,y
        inx
        iny
        cpy #200
        bne -
+       lda #0
        sta rcwd,y
        rts

; --- FTP: a command and its reply ----------------------------------------------------------
!zone
; A command's text is begun in the control connection's buffer. The one
; before must be out of it; replies that came late are forgotten.
cmd_begin:
        ldx #<600
        ldy #>600
        jsr wait_set
-       lda conns+c_txlen
        ora conns+c_txlen+1
        beq +
        lda conns+c_state
        cmp #3
        bne +
        jsr pump
        jsr wait_over
        bcc -
+       lda #0
        sta rq_n
        lda ticks
        sta noop_at
        lda ticks+1
        sta noop_at+1
        lda #<cbuf
        sta out
        lda #>cbuf
        sta out+1
        lda #0
        sta outn
        sta outn+1
        sta sink
        rts

; and sent, with the end of its line
cmd_end:
        ldx #<t_crlf
        ldy #>t_crlf
        jsr put_str
        lda outn
        sta conns+c_txlen
        lda outn+1
        sta conns+c_txlen+1
        lda #0
        sta conns+c_txack
        sta conns+c_txack+1
        sta conns+c_txsent
        sta conns+c_txsent+1
        sta conns+c_txmax
        sta conns+c_txmax+1
        sta cx
        jmp tcp_out

; The server's next reply, waited for half a minute at most. A = its first
; digit ('1' to '5'), or 0: none came (or the connection is gone).
!zone
ftp_wait:
        ldx #<1800
        ldy #>1800
        jsr wait_set
.loop   lda rq_n
        bne .got
        lda conns+c_state
        cmp #3
        bne .none
        lda conns+c_flags
        and #CF_FINGOT
        bne .none
        jsr pump
        jsr wait_over
        bcc .loop
.none   lda #0
        rts
.got    lda rq
        pha
        ldx #0
-       lda rq+1,x
        sta rq,x
        inx
        cpx #7
        bne -
        dec rq_n
        pla
        rts

; the same, but not one that only says that more is to come ('1')
ftp_final:
        jsr ftp_wait
        cmp #'1'
        beq ftp_final
        rts

; the command at X (low), Y (high) sent, and its reply waited for: A as ftp_final
!zone
ftp0:   stx vec
        sty vec+1
        jsr cmd_begin
        ldx vec
        ldy vec+1
        jsr put_str
        jsr cmd_end
        jmp ftp_final

; the command at X (low), Y (high) with the name in line after it, sent.
; A = the first reply's digit, which may be a '1'.
ftp1:   stx vec
        sty vec+1
        jsr cmd_begin
        ldx vec
        ldy vec+1
        jsr put_str
        ldx #<line
        ldy #>line
        jsr put_str
        jsr cmd_end
        jmp ftp_wait

; Replies that may still be on their way after something was broken off
; are waited for a second, and forgotten.
!zone
settle: ldx #60
        ldy #0
        jsr wait_set
-       jsr pump
        jsr wait_over
        bcc -
        lda #0
        sta rq_n
        rts

; --- the data connection ----------------------------------------------------------------------
!zone
; the server is asked where it listens for one (PASV), and it is opened.
; Carry set: it is open.
data_open:
        lda #0
        sta pasv_ok
        ldx #<t_pasv
        ldy #>t_pasv
        jsr ftp0
        cmp #'2'
        bne .no
        lda pasv_ok
        beq .no
        ldx #9                  ; the server's address is the control connection's (not
-       lda conns+c_rip,x       ; what the reply says: behind a router that can be wrong)
        sta conns+CONN+c_rip,x
        dex
        bpl -
        lda pv+4
        sta conns+CONN+c_rport
        lda pv+5
        sta conns+CONN+c_rport+1
        ldx #CONN
        jsr tcp_connect
        ldx #CONN
        jmp conn_wait
.no     clc
        rts

; it is waited for until both sides have closed it. When the server closes,
; so do we. RUN/STOP ends the wait: the connection is broken off.
!zone
data_done:
        lda conns+CONN+c_state
        beq .closed
        lda conns+CONN+c_flags
        and #CF_FINGOT|CF_CLOSE
        cmp #CF_FINGOT
        bne +
        lda conns+CONN+c_flags
        ora #CF_CLOSE
        sta conns+CONN+c_flags
        lda #CONN
        sta cx
        jsr tcp_out
+       jsr pump
        jsr stopkey
        bcc data_done
        ; (into data_break)

; broken off here and now
data_break:
        lda #CONN
        sta cx
        jsr tcp_abort
.closed rts

; has the server sent all of a file? Carry set: yes, it has closed the data
; connection. (fatw.asm asks.)
rx_ended:
        lda conns+CONN+c_flags
        and #CF_FINGOT
        cmp #1
        rts

; --- the server: found, opened, logged in ---------------------------------------------------
!zone
; the address typed (fields + F_HOST, "a.b.c.d" or "a.b.c.d:port") into sip,
; the port into sport (21 if none is named). Carry clear: it is none.
parse_ip:
        ldx #0
        ldy #0
.oct    lda #0
        sta u0
        sta u1
.dig    lda fields+F_HOST,x
        cmp #'0'
        bcc .end
        cmp #'9'+1
        bcs .end
        and #$0f
        sta u2
        lda u0
        cmp #26
        lbcs .bad
        asl
        sta u0
        asl
        asl
        clc
        adc u0
        clc
        adc u2
        lbcs .bad
        sta u0
        inc u1
        inx
        bne .dig
.end    lda u1
        lbeq .bad
        lda u0
        sta sip,y
        iny
        cpy #4
        beq .last
        lda fields+F_HOST,x
        cmp #'.'
        lbne .bad
        inx
        bne .oct
.last   lda #21
        sta sport
        lda #0
        sta sport+1
        lda fields+F_HOST,x
        beq .good
        cmp #':'
        bne .bad
        inx
        lda #0
        sta sport
        sta u1
.pdig   lda fields+F_HOST,x
        beq .pend
        cmp #'0'
        bcc .bad
        cmp #'9'+1
        bcs .bad
        and #$0f
        sta u2
        lda sport+1             ; times ten, plus the digit: 65535 at most
        cmp #$1a
        bcs .bad
        asl sport
        rol sport+1
        lda sport
        sta u0
        lda sport+1
        sta u3
        asl sport
        rol sport+1
        asl sport
        rol sport+1
        clc
        lda sport
        adc u0
        sta sport
        lda sport+1
        adc u3
        sta sport+1
        bcs .bad
        clc
        lda sport
        adc u2
        sta sport
        bcc .pnext
        inc sport+1
        beq .bad
.pnext  inc u1
        inx
        bne .pdig
.pend   lda u1
        beq .bad
        lda sport
        ora sport+1
        beq .bad
.good   sec
        rts
.bad    clc
        rts

; the server at the address typed: the connection, and the login with the
; user and password typed. connected says how it went.
!zone
connect:
        jsr disconnect
        jsr net_up
        bcs +
        rts
+       jsr title
        jsr parse_ip
        bcs +
        ldx #<t_badip
        ldy #>t_badip
        jmp status
+       ldx #<t_looking
        ldy #>t_looking
        jsr status
        ldx #3                  ; in our network: itself. Not: the router.
-       lda sip,x
        eor myip,x
        and mymask,x
        bne .out
        dex
        bpl -
        ldx #3
-       lda sip,x
        sta arp_ip,x
        dex
        bpl -
        bra .ask
.out    lda gateway
        ora gateway+1
        ora gateway+2
        ora gateway+3
        bne +
        ldx #<t_noroute
        ldy #>t_noroute
        jmp status
+       ldx #3
-       lda gateway,x
        sta arp_ip,x
        dex
        bpl -
.ask    jsr arp_resolve
        bcs +
        ldx #<t_nobody
        ldy #>t_nobody
        jmp status
+       ldx #3
-       lda sip,x
        sta conns+c_rip,x
        dex
        bpl -
        ldx #5
-       lda arp_mac,x
        sta conns+c_rmac,x
        dex
        bpl -
        lda sport+1
        sta conns+c_rport
        lda sport
        sta conns+c_rport+1
        lda #<cbuf
        sta conns+c_buf
        sta conns+CONN+c_buf
        lda #>cbuf
        sta conns+c_buf+1
        sta conns+CONN+c_buf+1
        lda #0
        sta rblen
        sta rq_n
        sta rlast
        ldx #0
        jsr tcp_connect
        ldx #0
        jsr conn_wait
        bcs +
        ldx #<t_noftp
        ldy #>t_noftp
        jsr status
        lda sport
        sta num
        lda sport+1
        sta num+1
        lda #0
        sta num+2
        sta num+3
        jsr sdec
        lda #'.'
        jmp emit
+       jsr ftp_final           ; its greeting
        cmp #'2'
        lbne .refused
        ldx #<t_login
        ldy #>t_login
        jsr status
        ldx #F_USER
        jsr field_line
        lda line
        bne +
        ldx #<t_anon            ; nobody: anonymous
        ldy #>t_anon
        jsr text_line
+       ldx #<t_user
        ldy #>t_user
        jsr ftp1
        cmp #'2'
        beq .in
        cmp #'3'
        bne .refused
        ldx #F_PASS
        jsr field_line
        lda line
        bne +
        ldx #<t_anonpw
        ldy #>t_anonpw
        jsr text_line
+       ldx #<t_pass
        ldy #>t_pass
        jsr ftp1
        cmp #'2'
        bne .refused
.in     ldx #<t_type
        ldy #>t_type
        jsr ftp0
        lda #1
        sta connected
        sta use_mlsd
        lda #0
        sta pan+PV+P_CUR
        sta pan+PV+P_CUR+1
        sta pan+PV+P_TOP
        sta pan+PV+P_TOP+1
        jsr rem_pwd
        jsr rem_list
        ldx #<t_connected
        ldy #>t_connected
        jmp status
.refused
        lda #0
        sta cx
        jsr tcp_abort
        ldx #<t_refused
        ldy #>t_refused
        jmp status_reply

; the text typed into the field X, into line
!zone
field_line:
        ldy #0
-       lda fields,x
        sta line,y
        beq +
        inx
        iny
        bne -
+       rts

; the text at X (low), Y (high) into line
text_line:
        stx src
        sty src+1
        ldy #0
-       lda (src),y
        sta line,y
        beq +
        iny
        bne -
+       rts

; the server is left, if there is one: the right panel is empty
!zone
disconnect:
        lda connected
        beq +
        ldx #<t_quit
        ldy #>t_quit
        jsr ftp0
+       ; (into dropped)

; the connections are gone
dropped:
        lda #0
        sta connected
        sta lmode
        sta rx_on
        sta xkind
        sta cx
        jsr tcp_abort
        lda #CONN
        sta cx
        jsr tcp_abort
        lda #PV
        sta panel
        jmp list_clear

; the server's directory asked for: into rcwd
!zone
rem_pwd:
        lda #'/'
        sta rcwd
        lda #0
        sta rcwd+1
        ldx #<t_pwd
        ldy #>t_pwd
        jmp ftp0

; --- the server's directory, into the right panel's list ------------------------------------
!zone
rem_list:
        lda #PV
        sta panel
        jsr list_clear
        lda #0
        sta lerr
        lda connected
        bne +
        rts
+       lda rcwd+1              ; not its root: the way up
        beq +
        jsr add_up
+       lda #2
        sta ltry
.try    jsr data_open
        bcc .nodata
        lda #0
        sta lblen
        lda #1
        sta lmode
        ldx #<t_mlsd
        ldy #>t_mlsd
        lda #1
        sta lkind
        lda use_mlsd
        bne +
        ldx #<t_list
        ldy #>t_list
        lda #2
        sta lkind
+       stx vec
        sty vec+1
        jsr cmd_begin
        ldx vec
        ldy vec+1
        jsr put_str
        jsr cmd_end
        jsr ftp_wait
        cmp #'1'
        beq .data
        pha
        lda #0
        sta lmode
        jsr data_break
        pla
        cmp #'5'                ; MLSD it does not know: LIST then
        bne .said
        lda use_mlsd
        beq .said
        lda #0
        sta use_mlsd
        dec ltry
        bne .try
.said   ldx #<t_refused
        ldy #>t_refused
        jsr status_reply
        inc lerr
        bra .end
.data   jsr data_done
        lda #0
        sta lmode
        jsr ftp_final
.end    lda #PV
        sta panel
        jmp list_clamp
.nodata ldx #<t_nodata
        ldy #>t_nodata
        jsr status_reply
        inc lerr
        bra .end

; A line of the listing is in lbuf: an entry for the right panel's list.
; MLSD's lines are "type=dir;size=123;modify=...; the name", LIST's are
; what "ls -l" prints, or what a Windows server prints.
!zone
list_line:
        lda #0
        ldx #5
-       sta nrec,x
        dex
        bpl -
        ldx #0
        lda lkind
        cmp #1
        bne .ls
.fact   lda lbuf,x              ; MLSD: fact by fact, up to the blank before the name
        lbeq .skip
        cmp #' '
        bne +
        inx
        lbra .name
+       jsr .is_type
        bcc .nottype
        lda lbuf+5,x
        jsr upper
        cmp #'D'
        bne +
        lda #$80
        sta nrec
        bra .past
+       cmp #'C'                ; (the directory itself, and the one above it)
        lbeq .skip
        cmp #'P'
        lbeq .skip
        bra .past
.nottype
        jsr .is_size
        bcc .past
        txa
        clc
        adc #5
        tax
        jsr .number
.past   lda lbuf,x              ; behind the fact's semicolon
        lbeq .skip
        inx
        cmp #';'
        bne .past
        bra .fact

.ls     lda lbuf                ; LIST
        cmp #'0'
        bcc +
        cmp #'9'+1
        bcc .dos
+       jsr upper
        cmp #'T'                ; ("total 12")
        lbeq .skip
        cmp #'D'
        bne +
        lda #$80
        sta nrec
+       jsr .token              ; the rights, the links, the owner, the group
        jsr .token
        jsr .token
        jsr .token
        jsr .number             ; the length
        jsr .token              ; (what is left of it), the month, the day, the time or year
        jsr .token
        jsr .token
        jsr .token
        bra .name
.dos    jsr .token              ; "12-03-26  10:15AM  <DIR>  name", or a length
        jsr .token
        lda lbuf,x
        cmp #'<'
        bne +
        lda #$80
        sta nrec
        bra ++
+       jsr .number
++      jsr .token

.name   ldy #0                  ; the name: the rest of the line
-       lda lbuf,x
        beq +
        sta nrec+6,y
        inx
        iny
        cpy #121
        bne -
        rts                     ; (too long for us: left out)
+       sty nrec+5
        cpy #0
        beq .skip
        lda nrec+6              ; "." and ".." are none
        cmp #'.'
        bne +
        cpy #1
        beq .skip
        cpy #2
        bne +
        lda nrec+7
        cmp #'.'
        beq .skip
+       lda lkind               ; a link in "ls -l": "name -> where"
        cmp #2
        bne +
        lda lbuf
        cmp #'l'
        bne +
        ldy #0
-       lda nrec+6,y
        cmp #' '
        bne ++
        lda nrec+7,y
        cmp #'-'
        bne ++
        lda nrec+8,y
        cmp #'>'
        bne ++
        sty nrec+5
        bra +
++      iny
        cpy nrec+5
        bcc -
+       lda nrec+5
        beq .skip
        lda #PV
        sta panel
        jmp ent_add
.skip   rts

; X past the word at lbuf+X and the blanks after it
.token  lda lbuf,x
        beq .tokend
        cmp #' '
        beq .blanks
        inx
        bne .token
.blanks lda lbuf,x
        cmp #' '
        bne .tokend
        inx
        bne .blanks
.tokend rts

; the decimal number at lbuf+X into the entry's length; X is behind it
.number lda lbuf,x
        cmp #'0'
        bcc +
        cmp #'9'+1
        bcs +
        and #$0f
        pha
        asl nrec+1              ; times two,
        rol nrec+2
        rol nrec+3
        rol nrec+4
        ldy #3
-       lda nrec+1,y
        sta tmp,y
        dey
        bpl -
        ldy #2                  ; times four more: times eight,
-       asl nrec+1
        rol nrec+2
        rol nrec+3
        rol nrec+4
        dey
        bne -
        clc                     ; plus the times two: times ten,
        lda nrec+1
        adc tmp
        sta nrec+1
        lda nrec+2
        adc tmp+1
        sta nrec+2
        lda nrec+3
        adc tmp+2
        sta nrec+3
        lda nrec+4
        adc tmp+3
        sta nrec+4
        pla                     ; plus the digit
        clc
        adc nrec+1
        sta nrec+1
        bcc ++
        inc nrec+2
        bne ++
        inc nrec+3
        bne ++
        inc nrec+4
++      inx
        bne .number
+       rts

; is the fact at lbuf+X "type="? (carry set: yes)
.is_type
        ldy #0
-       lda lbuf,x
        jsr upper
        cmp .t_type,y
        bne .isnot
        inx
        iny
        cpy #5
        bne -
        txa
        sec
        sbc #5
        tax
        sec
        rts
.isnot  sty u0                  ; X back to where it was
        txa
        sec
        sbc u0
        tax
        clc
        rts
.is_size
        ldy #0
-       lda lbuf,x
        jsr upper
        cmp .t_size,y
        bne .isnot
        inx
        iny
        cpy #5
        bne -
        txa
        sec
        sbc #5
        tax
        sec
        rts
.t_type !text "TYPE="
.t_size !text "SIZE="

; --- the commands' texts, and what is said about the server -------------------------------
t_user:         !text "USER ", 0
t_pass:         !text "PASS ", 0
t_type:         !text "TYPE I", 0
t_pwd:          !text "PWD", 0
t_pasv:         !text "PASV", 0
t_mlsd:         !text "MLSD", 0
t_list:         !text "LIST", 0
t_cwd:          !text "CWD ", 0
t_cdup:         !text "CDUP", 0
t_retr:         !text "RETR ", 0
t_stor:         !text "STOR ", 0
t_mkd:          !text "MKD ", 0
t_noop:         !text "NOOP", 0
t_quit:         !text "QUIT", 0
t_anon:         !text "anonymous", 0
t_anonpw:       !text "mega65@", 0
t_badip:        !text "That is no address: as in 192.168.1.20, or 192.168.1.20:2121 with a port.", 0
t_looking:      !text "Looking for the server ...", 0
t_noroute:      !text "The server is in another network, and this one has named no router.", 0
t_nobody:       !text "No machine answers at that address.", 0
t_noftp:        !text "No FTP server answers there, at port ", 0
t_login:        !text "Logging in ...", 0
t_refused:      !text "The server refuses: ", 0
t_connected:    !text "Connected. F5 copies what is under the bar, or marked, to the other side.", 0
t_nodata:       !text "No connection for the listing. ", 0

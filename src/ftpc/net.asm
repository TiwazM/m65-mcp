; net.asm - Ethernet, IP, DHCP and TCP: taken from FTPD (the memm repository's
; modules/ftpd.asm), changed where a client differs.

; a frame of the display has passed: the clock, and the connections' timers
tick:   lda $d011
        and #$80
        cmp rasmsb
        beq +
        sta rasmsb
        cmp #0
        beq ++
+       rts
++      inc ticks
        bne +
        inc ticks+1
+       inc idle
        bne +
        inc idle+1
+       lda idle+1              ; a minute: 14 * 256 frames, near enough
        cmp #14
        bcc +
        lda #0
        sta idle
        sta idle+1
        inc idlemin
+       ldx #0
        jsr tcp_tick
        ldx #CONN
tcp_tick:
        lda conns+c_state,x
        cmp #2
        bcc +
        lda conns+c_timer,x
        beq +
        dec conns+c_timer,x
        bne +
        jmp tcp_timeout
+       rts

; a call of Hyppo: A = which, X Y Z as it wants them. Carry set: it worked.
; (Hyppo gives up at once if the card is still at a sector of ours.)
hyppo:  pha
        jsr sd_idle
        pla
        sta $d640
        clv
        rts

; the DMA's list: a copy, the megabytes and addresses to fill in
!zone
dma_init:
        ldx #17
-       lda .list,x
        sta dl,x
        dex
        bpl -
        lda #<dl
        ldy #>dl
        jsr dsrc_win
        ldx #2
-       lda dl+9,x
        sta dlat,x
        dex
        bpl -
        rts
.list   !byte $80, 0, $81, 0, $0b, 0    ; the megabytes of source and target, the list's format
        !byte 0                         ; copy
        !word 0                         ; so many bytes
        !byte 0, 0, 0                   ; from
        !byte 0, 0, 0                   ; to
        !byte 0, 0, 0

; --- the DMA: cnt bytes from the source to the target set before ---------------------
!zone
dma_go: lda cnt
        ora cnt+1
        beq +
        lda cnt
        sta dl+7
        lda cnt+1
        sta dl+8
        lda #0
        sta $d704
        lda dlat+2
        sta $d702
        lda dlat+1
        sta $d701
        lda dlat
        sta $d705
+       rts

; the source: the module's own memory at A (low), Y (high), as it shows in the window
dsrc_win:
        sta dl+9
        sty dl+10
        lda #0
        sta dl+11
        lda #0
        sta dl+1
        rts

; the target: the same
ddst_win:
        sta dl+12
        sty dl+13
        lda #0
        sta dl+14
        lda #0
        sta dl+3
        rts

; the source: the file buffer from its byte A (low), Y (high) on
dsrc_far:
        sta dl+9
        sty dl+10
        lda #FBUF_BANK
        sta dl+11
        lda #0
        sta dl+1
        rts

; the target: the same
ddst_far:
        sta dl+12
        sty dl+13
        lda #FBUF_BANK
        sta dl+14
        lda #0
        sta dl+3
        rts

; the source: the SD card's sector buffer, $FFD6E00 (which shows the floppy
; controller's buffer instead unless bit 7 of $D689 is set: BASIC clears it)
dsrc_sd:
        lda #$80
        tsb $d689
        lda #$00
        sta dl+9
        lda #$6e
        bra +
; the source: a received frame, after its two bytes of length, $FFDE802
dsrc_eth:
        lda #$02
        sta dl+9
        lda #$e8
+       sta dl+10
        lda #$0d
        sta dl+11
        lda #$ff
        sta dl+1
        rts

; the target: the Ethernet controller's buffer for a frame to send, $FFDE800
ddst_eth:
        lda #$00
        sta dl+12
        lda #$e8
        sta dl+13
        lda #$0d
        sta dl+14
        lda #$ff
        sta dl+3
        rts

; A to where the text goes: a buffer (out, counted in outn) or the screen. X and Y are kept.
put_chr:
        bit sink
        lbmi chrout
        phy
        ldy #0
        sta (out),y
        ply
        inw out
        inw outn
        rts

; the text at X (low), Y (high), up to its 0
put_str:
        stx src
        sty src+1
        ldy #0
-       lda (src),y
        beq +
        jsr put_chr
        iny
        bne -
        inc src+1               ; (a text of more than 256 characters)
        bra -
+       rts

; the same to the screen
print:  lda #$80
        sta sink
        jsr put_str
        lda #0
        sta sink
        rts

; num (four bytes, low first) as a decimal number; num is 0 afterwards
put_dec:
        ldx #0
.digit  lda #0
        ldy #32
-       asl num
        rol num+1
        rol num+2
        rol num+3
        rol
        cmp #10
        bcc +
        sbc #10
        inc num
+       dey
        bne -
        ora #'0'
        sta digits,x
        inx
        lda num
        ora num+1
        ora num+2
        ora num+3
        bne .digit
-       dex
        lda digits,x
        jsr put_chr
        txa
        bne -
        rts

; A as a decimal number
put_byte:
        sta num
        lda #0
        sta num+1
        sta num+2
        sta num+3
        jmp put_dec

; the four bytes at X (low), Y (high) as an address, ipsep between them
put_ip: stx dst
        sty dst+1
        ldy #0
-       phy
        lda (dst),y
        jsr put_byte
        ply
        iny
        cpy #4
        beq +
        lda ipsep
        jsr put_chr
        bra -
+       rts

print_ip:
        lda #'.'
        sta ipsep
        lda #$80
        sta sink
        jsr put_ip
        lda #0
        sta sink
        rts

; A as a capital letter, if it is a letter
upper:  cmp #'a'
        bcc +
        cmp #'z'+1
        bcs +
        and #$df
+       rts

; --- copying, and the checksum ----------------------------------------------------------
; cnt bytes from (src) to (dst)
copy:   ldy #0
        ldx cnt+1
        beq +
-       lda (src),y
        sta (dst),y
        iny
        bne -
        inc src+1
        inc dst+1
        dex
        bne -
+       ldx cnt
        beq +
-       lda (src),y
        sta (dst),y
        iny
        dex
        bne -
+       rts

; ptr = the Ethernet controller's buffer, $FFDE800: what was received to read, what to send to write
far_eth:
        lda #$00
        sta ptr
        lda #$e8
        bra +
; ptr = the SD card's sector buffer, $FFD6E00
far_sd: lda #$80
        tsb $d689
        lda #$00
        sta ptr
        lda #$6e
+       sta ptr+1
        lda #$fd
        sta ptr+2
        lda #$0f
        sta ptr+3
        rts

; The Internet checksum: cnt bytes at (src) added to ckh/ckl as 16-bit words,
; high byte first, with the carry out of the top added in at the bottom. A
; last odd byte counts as a word's high byte.
ck_add: lda cnt
        and #1
        sta ckodd
        lda cnt+1
        lsr
        sta ckn+1
        lda cnt
        ror
        sta ckn                 ; the number of words
        ldy #0
        ldx ckn                 ; X of them first (256 if it is 0), then 256 at a time
        beq +
        inc ckn+1
+       clc
        lda ckn+1
        beq .tail
.loop   lda (src),y             ; the carry of a word's low byte goes into the next high byte,
        adc ckh                 ; the carry of a high byte into the next low byte: that is the
        sta ckh                 ; carry around
        iny
        lda (src),y
        adc ckl
        sta ckl
        iny
        bne +
        inc src+1
+       dex
        bne .loop
        dec ckn+1
        bne .loop
.tail   lda ckh                 ; the carry of the last low byte
        adc #0
        sta ckh
        lda ckl
        adc #0
        sta ckl
        lda ckodd
        beq +
        lda (src),y
        adc ckh
        sta ckh
        bra ++
+       lda ckh
        adc #0
        sta ckh
++      lda ckl
        adc #0
        sta ckl
        lda ckh
        adc #0
        sta ckh
        bcc +
        inc ckl
+       rts

; --- Ethernet -----------------------------------------------------------------------------
eth_init:
        lda $d6e5               ; frames for our address and for everybody, their checksum
        and #$cc                ; checked; the clock phases as the system set them
        ora #$11
        sta $d6e5
        ldx #5
-       lda $d6e9,x
        sta mymac,x
        dex
        bpl -
        ldx #0                  ; what was received before is not for us
-       lda $d6e1
        and #$20
        beq +
        lda #$01
        sta $d6e1
        lda #$03
        sta $d6e1
        dex
        bne -
+       rts

; a received frame, if there is one, to whom it is for
eth_poll:
        lda $d6e1
        and #$20
        bne +
-       rts
+       lda #$01                ; the next one into view
        sta $d6e1
        lda #$03
        sta $d6e1
        jsr far_eth
        ldz #0
        lda [ptr],z             ; its length: two bytes, the high one with flags above
        sta rxlen
        inz
        lda [ptr],z
        ldz #0
        and #$07
        sta rxlen+1
        cmp #6                  ; rxb has room for $600
        bcc +
        lda #$05
        sta rxlen+1
        lda #$ff
        sta rxlen
+       lda rxlen+1
        bne +
        lda rxlen
        cmp #42                 ; nothing of ours is shorter
        bcc -
+       jsr dsrc_eth
        lda #<rxb
        ldy #>rxb
        jsr ddst_win
        lda rxlen
        sta cnt
        lda rxlen+1
        sta cnt+1
        jsr dma_go
        lda rxb+12
        cmp #$08
        bne +
        lda rxb+13
        lbeq ip_in              ; $0800
        cmp #$06
        lbeq arp_in             ; $0806
+       rts

; the frame in txb, sendlen bytes of it, onto the wire
eth_send:
        lda sendlen+1
        bne +
        ldx sendlen             ; at least 60 bytes
        cpx #60
        bcs +
        lda #0
-       sta txb,x
        inx
        cpx #60
        bne -
        lda #60
        sta sendlen
+       ldx #0                  ; until the one before is out
        ldy #0
-       bit $d6e0
        bmi +
        inx
        bne -
        iny
        bne -
        rts                     ; it never was: this frame is lost
+       lda #<txb
        ldy #>txb
        jsr dsrc_win
        jsr ddst_eth
        lda sendlen
        sta cnt
        lda sendlen+1
        sta cnt+1
        jsr dma_go
        lda sendlen
        sta $d6e2
        lda sendlen+1
        sta $d6e3
        lda #$01
        sta $d6e4
        rts

; the answer goes to where the frame in rxb came from
reply_addr:
        ldx #5
-       lda rxb+6,x
        sta dmac,x
        dex
        bpl -
        ldx #3
-       lda rxb+26,x
        sta dip,x
        dex
        bpl -
        rts

; --- IP -------------------------------------------------------------------------------------
!zone
ip_in:  lda rxb+14
        cmp #$45                ; version 4, no options
        lbne .no
        lda rxb+20              ; no fragments
        and #$3f
        ora rxb+21
        bne .no
        lda rxb+16
        sta iprxlen+1
        lda rxb+17
        sta iprxlen
        clc                     ; all of it in the frame?
        adc #14
        sta t0
        lda iprxlen+1
        adc #0
        sta t1
        lda rxlen
        cmp t0
        lda rxlen+1
        sbc t1
        bcc .no
        lda iprxlen+1
        bne +
        lda iprxlen
        cmp #28
        bcc .no
+       lda #0
        sta ckh
        sta ckl
        lda #<(rxb+14)
        sta src
        lda #>(rxb+14)
        sta src+1
        lda #20
        sta cnt
        lda #0
        sta cnt+1
        jsr ck_add
        lda ckh
        and ckl
        cmp #$ff
        bne .no
        lda rxb+23
        cmp #17                 ; UDP: a DHCP server's answer comes before we have an address
        lbeq udp_in
        lda myip
        ora myip+1
        ora myip+2
        ora myip+3
        beq .no
        ldx #3
-       lda rxb+30,x
        cmp myip,x
        bne .no
        dex
        bpl -
        lda rxb+23
        cmp #6
        lbeq tcp_in
        cmp #1
        lbeq icmp_in
.no     rts

; the Ethernet and IP headers of the frame in txb: A = the protocol, iplen,
; dmac and dip set
ip_fill:
        sta txb+23
        ldx #5
-       lda dmac,x
        sta txb,x
        lda mymac,x
        sta txb+6,x
        dex
        bpl -
        lda #$08
        sta txb+12
        lda #$45
        sta txb+14
        lda #0
        sta txb+13
        sta txb+15
        sta txb+21
        sta txb+24
        sta txb+25
        lda iplen+1
        sta txb+16
        lda iplen
        sta txb+17
        inc ipid
        bne +
        inc ipid+1
+       lda ipid+1
        sta txb+18
        lda ipid
        sta txb+19
        lda #$40                ; not to be fragmented
        sta txb+20
        lda #64
        sta txb+22
        ldx #3
-       lda myip,x
        sta txb+26,x
        lda dip,x
        sta txb+30,x
        dex
        bpl -
        lda #0
        sta ckh
        sta ckl
        lda #<(txb+14)
        sta src
        lda #>(txb+14)
        sta src+1
        lda #20
        sta cnt
        lda #0
        sta cnt+1
        jsr ck_add
        lda ckh
        eor #$ff
        sta txb+24
        lda ckl
        eor #$ff
        sta txb+25
        rts

ip_send:
        clc
        lda iplen
        adc #14
        sta sendlen
        lda iplen+1
        adc #0
        sta sendlen+1
        jmp eth_send

; --- ICMP: the echo -------------------------------------------------------------------------
icmp_in:
        lda rxb+34
        cmp #8
        beq +
        rts
+
        lda #<(rxb+34)
        sta src
        lda #>(rxb+34)
        sta src+1
        lda #<(txb+34)
        sta dst
        lda #>(txb+34)
        sta dst+1
        sec
        lda iprxlen
        sbc #20
        sta cnt
        sta t2
        lda iprxlen+1
        sbc #0
        sta cnt+1
        sta t3
        jsr copy
        jsr reply_addr
        lda iprxlen
        sta iplen
        lda iprxlen+1
        sta iplen+1
        lda #1
        jsr ip_fill
        lda #0
        sta txb+34              ; the answer
        sta txb+36
        sta txb+37
        sta ckh
        sta ckl
        lda #<(txb+34)
        sta src
        lda #>(txb+34)
        sta src+1
        lda t2
        sta cnt
        lda t3
        sta cnt+1
        jsr ck_add
        lda ckh
        eor #$ff
        sta txb+36
        lda ckl
        eor #$ff
        sta txb+37
        jmp ip_send

; --- DHCP: an address for us ------------------------------------------------------------------
!zone
udp_in: lda dhcp_state
        lbeq .no
        cmp #3
        lbeq .no
        lda rxb+36              ; to port 68
        lbne .no
        lda rxb+37
        cmp #68
        lbne .no
        lda rxb+42              ; an answer, and to our question
        cmp #2
        lbne .no
        ldx #3
-       lda rxb+46,x
        cmp xid,x
        lbne .no
        dex
        bpl -
        lda #0
        sta dh_type
        clc
        lda #<rxb
        adc rxlen
        sta rxend
        lda #>rxb
        adc rxlen+1
        sta rxend+1
        lda #<(rxb+282)         ; the options
        sta src
        lda #>(rxb+282)
        sta src+1
.opt    lda src
        cmp rxend
        lda src+1
        sbc rxend+1
        bcs .end
        ldy #0
        lda (src),y
        cmp #255
        beq .end
        cmp #0
        bne +
        inw src
        bra .opt
+       sta t0
        iny
        lda (src),y
        sta t1
        lda t0
        cmp #53                 ; what kind of message
        bne +
        iny
        lda (src),y
        sta dh_type
+       lda t0
        cmp #1                  ; the network's mask
        bne +
        ldy #2
-       lda (src),y
        sta mymask-2,y
        iny
        cpy #6
        bne -
+       lda t0
        cmp #3                  ; the way out of the network
        bne +
        ldy #2
-       lda (src),y
        sta gateway-2,y
        iny
        cpy #6
        bne -
+       lda t0
        cmp #54                 ; the server's address
        bne +
        ldy #2
-       lda (src),y
        sta dh_server-2,y
        iny
        cpy #6
        bne -
+       clc
        lda src
        adc t1
        sta src
        bcc +
        inc src+1
+       inw src
        inw src
        bra .opt
.no     rts
.end    lda dh_type
        cmp #2
        beq .offer
        cmp #5
        beq .ack
        cmp #6
        bne .no
        lda #1                  ; refused: from the start
        sta dhcp_state
        jmp dhcp_send
.offer  lda dhcp_state
        cmp #1
        bne .no
        ldx #3
-       lda rxb+58,x
        sta dh_ip,x
        dex
        bpl -
        lda #2
        sta dhcp_state
        jmp dhcp_send
.ack    lda dhcp_state
        cmp #2
        bne .no
        ldx #3
-       lda rxb+58,x
        sta myip,x
        dex
        bpl -
        lda #3
        sta dhcp_state
        rts

; our question: for an offer (dhcp_state 1), or for the address offered (2)
dhcp_send:
        ldx #0
        txa
-       sta txb+34,x
        sta txb+34+256,x
        inx
        bne -
        lda #$ff
        ldx #5
-       sta dmac,x
        dex
        bpl -
        ldx #3
-       sta dip,x
        dex
        bpl -
        lda #68                 ; UDP, port 68 to port 67, 308 bytes
        sta txb+35
        lda #67
        sta txb+37
        lda #>308
        sta txb+38
        lda #<308
        sta txb+39
        lda #1                  ; a request, for Ethernet, addresses of 6 bytes
        sta txb+42
        sta txb+43
        lda #6
        sta txb+44
        ldx #3
-       lda xid,x
        sta txb+46,x
        dex
        bpl -
        lda #$80                ; the answer to everybody, please
        sta txb+52
        ldx #5
-       lda mymac,x
        sta txb+70,x
        dex
        bpl -
        ldx #.optend-.opts-1
-       lda .opts,x
        sta txb+278,x
        dex
        bpl -
        lda dhcp_state
        cmp #2
        bne +
        lda #3                  ; a request: for this address, of this server
        sta txb+284
        ldx #.reqend-.req-1
-       lda .req,x
        sta txb+297,x
        dex
        bpl -
        ldx #3
-       lda dh_ip,x
        sta txb+299,x
        lda dh_server,x
        sta txb+305,x
        dex
        bpl -
+       lda #<328
        sta iplen
        lda #>328
        sta iplen+1
        lda #17
        jsr ip_fill
        jmp ip_send
.opts   !byte 99, 130, 83, 99           ; at 278: what says that options follow
        !byte 53, 1, 1                  ; 282: a discovery
        !byte 12, 6                     ; 285: our name
        !text "MEGA65"
        !byte 55, 2, 1, 3               ; 293: we would like the network's mask and its router
        !byte 255                       ; 297
.optend
.req    !byte 50, 4, 0, 0, 0, 0         ; 297: the address we want
        !byte 54, 4, 0, 0, 0, 0         ; 303: the server it is from
        !byte 255                       ; 309
.reqend

; asks until there is an address. Carry clear: none (or a key was pressed).
dhcp:   ldx #<t_dhcp
        ldy #>t_dhcp
        jsr print
        lda #255                ; (the mask, if the server says none)
        sta mymask
        sta mymask+1
        sta mymask+2
        lda #0
        sta mymask+3
        ldx #2
-       lda mymac+3,x
        sta xid,x
        dex
        bpl -
        lda $d012
        sta xid+3
        lda #5
        sta dh_tries
.again  lda #1
        sta dhcp_state
        inc xid+3
        jsr dhcp_send
        lda #'.'
        jsr chrout
        lda ticks
        sta dh_since
        lda ticks+1
        sta dh_since+1
.wait   jsr tick
        lda $d610
        beq +
        sta $d610
        lda #13
        jsr chrout
        clc
        rts
+       jsr eth_poll
        lda dhcp_state
        cmp #3
        beq .got
        sec                     ; three seconds, then again
        lda ticks
        sbc dh_since
        tax
        lda ticks+1
        sbc dh_since+1
        bne +
        cpx #180
        bcc .wait
+       dec dh_tries
        bne .again
        ldx #<t_nodhcp
        ldy #>t_nodhcp
        jsr print
        clc
        rts
.got    lda #13
        jsr chrout
        sec
        rts

; --- TCP --------------------------------------------------------------------------------------
!zone
; a segment has come
tcp_in: sec
        lda iprxlen
        sbc #20
        sta tcplen
        lda iprxlen+1
        sbc #0
        sta tcplen+1
        bne +
        lda tcplen
        cmp #20
        lbcc .no
+       lda tcplen+1            ; its checksum: the two addresses, the protocol, the length, and itself
        sta ckh
        clc
        lda tcplen
        adc #6
        sta ckl
        bcc +
        inc ckh
+       lda #<(rxb+26)
        sta src
        lda #>(rxb+26)
        sta src+1
        clc
        lda tcplen
        adc #8
        sta cnt
        lda tcplen+1
        adc #0
        sta cnt+1
        jsr ck_add
        lda ckh
        and ckl
        cmp #$ff
        bne .no
        lda rxb+46              ; the header's length, and what follows it
        lsr
        lsr
        and #$3c
        sta thl
        cmp #20
        bcc .no
        sec
        lda tcplen
        sbc thl
        sta paylen
        lda tcplen+1
        sbc #0
        sta paylen+1
        bcc .no
        clc
        lda #<(rxb+34)
        adc thl
        sta payptr
        lda #>(rxb+34)
        adc #0
        sta payptr+1
        lda rxb+47
        sta rflags
        ldx #0                  ; whose is it?
        jsr tcp_match
        bcs +
        ldx #CONN
        jsr tcp_match
        lbcc tcp_refuse
+       stx cx
        lda conns+c_state,x
        cmp #4
        lbeq tcp_synsent
        lda rflags
        and #F_RST
        beq +
        jsr seq_is_next         ; a reset, and no stray one: that was it
        bne .no
        jmp tcp_drop
.no     rts
+       lda rflags
        and #F_SYN
        beq +
        lda conns+c_flags,x     ; its SYN again: our acknowledgement was lost
        ora #CF_ACK
        sta conns+c_flags,x
        jmp tcp_out
+       lda rflags
        and #F_ACK
        beq .no
        cpx #0
        bne +
        lda #0                  ; the client is alive
        sta idle
        sta idle+1
        sta idlemin
+
        ; --- what it acknowledges: its number minus our first unacknowledged one
        sec
        lda rxb+45
        sbc conns+c_una+3,x
        sta ad
        lda rxb+44
        sbc conns+c_una+2,x
        sta ad+1
        lda rxb+43
        sbc conns+c_una+1,x
        sta t0
        lda rxb+42
        sbc conns+c_una,x
        ora t0
        lbne .acked              ; far off: an old one
        lda ad
        ora ad+1
        lbeq .dup                ; nothing new
        lda conns+c_state,x
        cmp #2
        bne .open
        lda ad+1                ; our SYN: then the connection is open
        bne .no
        lda ad
        cmp #1
        bne .no
        lda #3
        sta conns+c_state,x
        lbra .newack
.open   sec                     ; of the data: txmax - txack is what can be acknowledged,
        lda conns+c_txmax,x     ; and one more if our FIN is out
        sbc conns+c_txack,x
        sta t0
        lda conns+c_txmax+1,x
        sbc conns+c_txack+1,x
        sta t1
        lda ad+1
        cmp t1
        bne +
        lda ad
        cmp t0
+       beq .data               ; exactly the data
        bcc .data               ; or a part of it
        lda conns+c_flags,x     ; more: only the FIN can be that
        and #CF_FINEVER
        lbeq .acked
        inw t0
        lda ad
        cmp t0
        lbne .acked
        lda ad+1
        cmp t1
        lbne .acked
        dew t0
        lda t0
        sta ad
        lda t1
        sta ad+1
        lda conns+c_flags,x
        ora #CF_FINACK|CF_FINOUT
        sta conns+c_flags,x
        lda #LINGER             ; now for the other side's
        sta conns+c_timer,x
        bra +
.data   lda #0
        sta conns+c_timer,x     ; (tcp_out starts it again if something is still out)
+       clc
        lda conns+c_txack,x
        adc ad
        sta conns+c_txack,x
        lda conns+c_txack+1,x
        adc ad+1
        sta conns+c_txack+1,x
        lda conns+c_txsent,x    ; (after a timeout txsent may be behind)
        cmp conns+c_txack,x
        lda conns+c_txsent+1,x
        sbc conns+c_txack+1,x
        bcs +
        lda conns+c_txack,x
        sta conns+c_txsent,x
        lda conns+c_txack+1,x
        sta conns+c_txsent+1,x
+       lda conns+c_txack,x     ; all of the buffer: it is free again
        cmp conns+c_txlen,x
        bne .newack
        lda conns+c_txack+1,x
        cmp conns+c_txlen+1,x
        bne .newack
        lda #0
        sta conns+c_txlen,x
        sta conns+c_txlen+1,x
        sta conns+c_txack,x
        sta conns+c_txack+1,x
        sta conns+c_txsent,x
        sta conns+c_txsent+1,x
        sta conns+c_txmax,x
        sta conns+c_txmax+1,x
.newack lda rxb+42
        sta conns+c_una,x
        lda rxb+43
        sta conns+c_una+1,x
        lda rxb+44
        sta conns+c_una+2,x
        lda rxb+45
        sta conns+c_una+3,x
        lda #0
        sta conns+c_tries,x
        lda #RTO0
        sta conns+c_rto,x
        lda conns+c_flags,x
        and #CF_FINACK
        bne .acked
        lda #0
        sta conns+c_timer,x
        sta conns+c_dup,x
        lda conns+c_rec,x       ; a segment had been sent again: is that all the client missed?
        beq .acked
        lda conns+c_txmax,x
        cmp conns+c_txack,x
        bne +
        lda conns+c_txmax+1,x
        cmp conns+c_txack+1,x
        bne +
        lda #0
        sta conns+c_rec,x
        bra .acked
+       jsr tcp_resend          ; no: the next one it misses
        bra .acked
.dup    lda conns+c_state,x     ; the same acknowledgement again, with nothing else: the third
        cmp #3                  ; says that a segment is missing and later ones arrive
        bne .acked
        lda paylen
        ora paylen+1
        bne .acked
        lda rflags
        and #F_SYN|F_FIN
        bne .acked
        lda conns+c_txmax,x
        cmp conns+c_txack,x
        bne +
        lda conns+c_txmax+1,x
        cmp conns+c_txack+1,x
        beq .acked
+       inc conns+c_dup,x
        lda conns+c_dup,x
        cmp #3
        bne .acked
        jsr tcp_resend
.acked  lda conns+c_state,x
        cmp #2
        bne +
        rts
+       lda rxb+48              ; its window
        sta conns+c_wnd+1,x
        lda rxb+49
        sta conns+c_wnd,x
        ; --- what it brings, if it is the next in sequence
        jsr seq_is_next
        bne .ackit
        lda paylen
        ora paylen+1
        beq .fin
        jsr app_accept          ; ad = how much of it was taken
        ldx cx
        txa
        clc
        adc #c_rcv
        tay
        jsr seq_add
        lda conns+c_flags,x
        ora #CF_ACK
        sta conns+c_flags,x
        lda ad
        cmp paylen
        bne .out
        lda ad+1
        cmp paylen+1
        bne .out
.fin    lda rflags
        and #F_FIN
        beq .out
        lda #1
        sta ad
        lda #0
        sta ad+1
        txa
        clc
        adc #c_rcv
        tay
        jsr seq_add
        lda conns+c_flags,x
        ora #CF_FINGOT
        sta conns+c_flags,x
.ackit  lda conns+c_flags,x     ; (out of sequence too: we say where we are)
        ora #CF_ACK
        sta conns+c_flags,x
.out    jsr tcp_out
        ldx cx
        lda conns+c_flags,x     ; closed both ways: gone
        and #CF_FINACK|CF_FINGOT
        cmp #CF_FINACK|CF_FINGOT
        bne +
        lda #0
        sta conns+c_state,x
+       rts

; is the segment in rxb for connection X? Carry set: yes.
tcp_match:
        lda conns+c_state,x
        beq .not
        lda rxb+36
        cmp conns+c_lport,x
        bne .not
        lda rxb+37
        cmp conns+c_lport+1,x
        bne .not
        lda conns+c_state,x
        cmp #1
        beq +                   ; listening: anybody
        lda rxb+34
        cmp conns+c_rport,x
        bne .not
        lda rxb+35
        cmp conns+c_rport+1,x
        bne .not
        lda rxb+26
        cmp conns+c_rip,x
        bne .not
        lda rxb+27
        cmp conns+c_rip+1,x
        bne .not
        lda rxb+28
        cmp conns+c_rip+2,x
        bne .not
        lda rxb+29
        cmp conns+c_rip+3,x
        bne .not
+       sec
        rts
.not    clc
        rts

; is the segment's sequence number the one connection X expects? (Z set: yes)
seq_is_next:
        lda rxb+38
        cmp conns+c_rcv,x
        bne +
        lda rxb+39
        cmp conns+c_rcv+1,x
        bne +
        lda rxb+40
        cmp conns+c_rcv+2,x
        bne +
        lda rxb+41
        cmp conns+c_rcv+3,x
+       rts

; ad added to the four bytes at conns+Y (a sequence number, high byte first)
seq_add:
        clc
        lda conns+3,y
        adc ad
        sta conns+3,y
        lda conns+2,y
        adc ad+1
        sta conns+2,y
        lda conns+1,y
        adc #0
        sta conns+1,y
        lda conns,y
        adc #0
        sta conns,y
        rts

!zone
; a segment for a connection that is not there: a reset in return
tcp_refuse:
        lda rflags
        and #F_RST
        beq +
        rts
+       jsr reply_addr
        lda rxb+36
        sta txb+34
        lda rxb+37
        sta txb+35
        lda rxb+34
        sta txb+36
        lda rxb+35
        sta txb+37
        lda rflags
        and #F_ACK
        beq +
        ldx #3                  ; at the number it acknowledges
-       lda rxb+42,x
        sta txb+38,x
        lda #0
        sta txb+42,x
        dex
        bpl -
        lda #F_RST
        bra .send
+       ldx #3                  ; or acknowledging what it sent
-       lda #0
        sta txb+38,x
        lda rxb+38,x
        sta txb+42,x
        dex
        bpl -
        lda paylen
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
        lda #F_RST|F_ACK
.send   sta txb+47
        lda #$50
        sta txb+46
        lda #0
        sta txb+48
        sta txb+49
        sta txb+52
        sta txb+53
        lda #20
        sta tcplen
        lda #0
        sta tcplen+1
        ; (into tcp_finish)

; the segment in txb, tcplen bytes of header and data, with its checksum, on its way
tcp_finish:
        clc
        lda tcplen
        adc #20
        sta iplen
        lda tcplen+1
        adc #0
        sta iplen+1
        lda #6
        jsr ip_fill
        lda #0
        sta txb+50
        sta txb+51
        lda tcplen+1
        sta ckh
        clc
        lda tcplen
        adc #6
        sta ckl
        bcc +
        inc ckh
+       lda #<(txb+26)
        sta src
        lda #>(txb+26)
        sta src+1
        clc
        lda tcplen
        adc #8
        sta cnt
        lda tcplen+1
        adc #0
        sta cnt+1
        jsr ck_add
        lda ckh
        eor #$ff
        sta txb+50
        lda ckl
        eor #$ff
        sta txb+51
        jmp ip_send

; the other side's largest segment, from the options of its SYN in rxb. X is kept.
!zone
tcp_peer_mss:
        ; its largest segment, if it says so: the option 2
        lda #<536
        sta conns+c_mss,x
        lda #>536
        sta conns+c_mss+1,x
        ldy #20
.opt    cpy thl
        bcs .optend
        lda rxb+34,y
        beq .optend
        cmp #1
        bne +
        iny
        bra .opt
+       cmp #2
        bne +
        lda rxb+36,y
        sta conns+c_mss+1,x
        lda rxb+37,y
        sta conns+c_mss,x
+       lda rxb+35,y
        cmp #2
        bcc .optend
        sty t0
        clc
        adc t0
        tay
        bra .opt
.optend lda conns+c_mss,x       ; ours are 1460 at most: what fits a frame
        cmp #<1461
        lda conns+c_mss+1,x
        sbc #>1461
        bcc +
        lda #>1460
        sta conns+c_mss+1,x
        lda #<1460
        sta conns+c_mss,x
+       lda conns+c_mss+1,x     ; and nobody's are tiny
        bne +
        lda conns+c_mss,x
        cmp #64
        bcs +
        lda #<536
        sta conns+c_mss,x
        lda #>536
        sta conns+c_mss+1,x
+       rts

; a segment's header for connection X in txb: the sequence number is the
; first unacknowledged one plus ad. The flags are the caller's.
tcp_head:
        lda conns+c_lport,x
        sta txb+34
        lda conns+c_lport+1,x
        sta txb+35
        lda conns+c_rport,x
        sta txb+36
        lda conns+c_rport+1,x
        sta txb+37
        clc
        lda conns+c_una+3,x
        adc ad
        sta txb+41
        lda conns+c_una+2,x
        adc ad+1
        sta txb+40
        lda conns+c_una+1,x
        adc #0
        sta txb+39
        lda conns+c_una,x
        adc #0
        sta txb+38
        lda conns+c_rcv,x
        sta txb+42
        lda conns+c_rcv+1,x
        sta txb+43
        lda conns+c_rcv+2,x
        sta txb+44
        lda conns+c_rcv+3,x
        sta txb+45
        lda #$50
        sta txb+46
        lda #0
        sta txb+49
        sta txb+52
        sta txb+53
        lda #$20                ; our window: 8 KB (what comes is taken at once),
        sta txb+48
        cpx #0
        beq +
        lda rx_on               ; or, for a file: the room in the file buffer
        beq +
        jsr store_window
        sta txb+48
        sty txb+49
+
        lda conns+c_rmac,x
        sta dmac
        lda conns+c_rmac+1,x
        sta dmac+1
        lda conns+c_rmac+2,x
        sta dmac+2
        lda conns+c_rmac+3,x
        sta dmac+3
        lda conns+c_rmac+4,x
        sta dmac+4
        lda conns+c_rmac+5,x
        sta dmac+5
        lda conns+c_rip,x
        sta dip
        lda conns+c_rip+1,x
        sta dip+1
        lda conns+c_rip+2,x
        sta dip+2
        lda conns+c_rip+3,x
        sta dip+3
        rts

; ad = what connection X has sent and not yet seen acknowledged
in_flight:
        sec
        lda conns+c_txsent,x
        sbc conns+c_txack,x
        sta ad
        lda conns+c_txsent+1,x
        sbc conns+c_txack+1,x
        sta ad+1
        rts

; the timer of connection X, unless it runs
tcp_arm:
        lda conns+c_timer,x
        bne +
        lda conns+c_rto,x
        sta conns+c_timer,x
+       rts

; a segment of connection X's data in txb and on its way: sdlen bytes from
; sdoff in its send buffer, its sequence number the first unacknowledged
; one plus ad
!zone
tcp_data:
        jsr tcp_head
        lda #F_ACK|F_PSH
        sta txb+47
        lda sdlen
        sta cnt
        lda sdlen+1
        sta cnt+1
        cpx #0
        beq .near
        lda xkind
        cmp #3
        bne .near
        lda sdoff               ; a file's data: out of its buffer beyond the window
        ldy sdoff+1
        jsr dsrc_far
        lda #<(txb+54)
        ldy #>(txb+54)
        jsr ddst_win
        jsr dma_go
        bra .built
.near   clc
        lda conns+c_buf,x
        adc sdoff
        sta src
        lda conns+c_buf+1,x
        adc sdoff+1
        sta src+1
        lda #<(txb+54)
        sta dst
        lda #>(txb+54)
        sta dst+1
        jsr copy
.built  clc
        lda sdlen
        adc #20
        sta tcplen
        lda sdlen+1
        adc #0
        sta tcplen+1
        jmp tcp_finish

; the first segment of connection X that is not acknowledged, again. X is kept.
tcp_resend:
        sec
        lda conns+c_txmax,x
        sbc conns+c_txack,x
        sta sdlen
        lda conns+c_txmax+1,x
        sbc conns+c_txack+1,x
        sta sdlen+1
        ora sdlen
        beq ++
        lda #1
        sta conns+c_rec,x
        lda conns+c_mss,x
        cmp sdlen
        lda conns+c_mss+1,x
        sbc sdlen+1
        bcs +
        lda conns+c_mss,x
        sta sdlen
        lda conns+c_mss+1,x
        sta sdlen+1
+       lda conns+c_txack,x
        sta sdoff
        lda conns+c_txack+1,x
        sta sdoff+1
        lda #0
        sta ad
        sta ad+1
        jsr tcp_data
        ldx cx
        lda conns+c_rto,x
        sta conns+c_timer,x
++      rts

; whatever connection cx has to send now: data the window has room for, the
; FIN after the last of it, or just an acknowledgement
!zone
tcp_out:
        ldx cx
        lda conns+c_state,x
        cmp #3
        beq .more
        rts
.more   sec                     ; not yet sent
        lda conns+c_txlen,x
        sbc conns+c_txsent,x
        sta sdlen
        lda conns+c_txlen+1,x
        sbc conns+c_txsent+1,x
        sta sdlen+1
        ora sdlen
        lbeq .fin
        jsr in_flight
        sec                     ; the room in its window
        lda conns+c_wnd,x
        sbc ad
        sta t0
        lda conns+c_wnd+1,x
        sbc ad+1
        sta t1
        bcc +
        ora t0
        bne .room
+       jsr tcp_arm             ; none: one byte when the timer says so, if nothing is out
        lda conns+c_flags,x
        and #CF_PROBE
        lbeq .tail
        lda ad
        ora ad+1
        lbne .tail
        lda #1
        sta t0
        lda #0
        sta t1
.room   lda t0                  ; the least of: what there is, the room, its largest segment
        cmp sdlen
        lda t1
        sbc sdlen+1
        bcs +
        lda t0
        sta sdlen
        lda t1
        sta sdlen+1
+       lda conns+c_mss,x
        cmp sdlen
        lda conns+c_mss+1,x
        sbc sdlen+1
        bcs +
        lda conns+c_mss,x
        sta sdlen
        lda conns+c_mss+1,x
        sta sdlen+1
+       cpx #0                  ; of a file with more to come, only whole segments
        beq +
        lda hold
        beq +
        lda sdlen
        cmp conns+c_mss,x
        lda sdlen+1
        sbc conns+c_mss+1,x
        lbcc .tail
+       lda conns+c_txsent,x
        sta sdoff
        lda conns+c_txsent+1,x
        sta sdoff+1
        jsr tcp_data
        ldx cx
        clc
        lda conns+c_txsent,x
        adc sdlen
        sta conns+c_txsent,x
        lda conns+c_txsent+1,x
        adc sdlen+1
        sta conns+c_txsent+1,x
        lda conns+c_txmax,x
        cmp conns+c_txsent,x
        lda conns+c_txmax+1,x
        sbc conns+c_txsent+1,x
        bcs +
        lda conns+c_txsent,x
        sta conns+c_txmax,x
        lda conns+c_txsent+1,x
        sta conns+c_txmax+1,x
+       lda conns+c_flags,x
        and #!(CF_ACK|CF_PROBE)
        sta conns+c_flags,x
        jsr tcp_arm
        jmp .more
.fin    lda conns+c_flags,x     ; all sent. Our FIN, if we have closed and it is not out
        and #CF_CLOSE|CF_FINOUT
        cmp #CF_CLOSE
        bne .tail
        jsr in_flight
        jsr tcp_head
        lda #F_FIN|F_ACK
        sta txb+47
        lda #20
        sta tcplen
        lda #0
        sta tcplen+1
        jsr tcp_finish
        ldx cx
        lda conns+c_flags,x
        and #!CF_ACK
        ora #CF_FINOUT|CF_FINEVER
        sta conns+c_flags,x
        jsr tcp_arm
.tail   jsr in_flight           ; the timer, as long as something is out: data,
        lda ad
        ora ad+1
        beq +
        jsr tcp_arm
+       lda conns+c_flags,x     ; or our FIN, which may have gone out with the last of the data
        and #CF_FINOUT|CF_FINACK
        cmp #CF_FINOUT
        bne +
        jsr tcp_arm
+       lda conns+c_flags,x
        and #CF_ACK
        beq +
        lda conns+c_flags,x     ; a bare acknowledgement, at our next number: after our FIN
        and #CF_FINOUT|CF_FINACK ; that is one more, until it is acknowledged
        cmp #CF_FINOUT
        bne ++
        inw ad
++      jsr tcp_head
        lda #F_ACK
        sta txb+47
        lda #20
        sta tcplen
        lda #0
        sta tcplen+1
        jsr tcp_finish
        ldx cx
        lda conns+c_flags,x
        and #!CF_ACK
        sta conns+c_flags,x
+       rts

; the timer of connection X has run out
!zone
tcp_timeout:
        stx cx
        lda conns+c_flags,x
        and #CF_FINACK
        beq +
        lda #0                  ; its FIN never came: closed all the same
        sta conns+c_state,x
        rts
+       inc conns+c_tries,x
        lda conns+c_tries,x
        cmp #TRIES
        bcs tcp_abort
        lda conns+c_rto,x       ; twice as patient the next time
        asl
        bcs +
        cmp #RTOMAX
        bcc ++
+       lda #RTOMAX
++      sta conns+c_rto,x
        sta conns+c_timer,x
        lda conns+c_state,x
        cmp #4
        lbeq tcp_syn
        lda conns+c_txmax,x     ; data is out: its first segment again
        cmp conns+c_txack,x
        bne +
        lda conns+c_txmax+1,x
        cmp conns+c_txack+1,x
        beq ++
+       jmp tcp_resend
++      lda conns+c_txack,x     ; none: the FIN again, or a byte into a closed window
        sta conns+c_txsent,x
        lda conns+c_txack+1,x
        sta conns+c_txsent+1,x
        lda conns+c_flags,x
        and #!CF_FINOUT
        ora #CF_PROBE
        sta conns+c_flags,x
        jmp tcp_out

; connection cx ends here and now: a reset to the other side
tcp_abort:
        ldx cx
        lda conns+c_state,x
        cmp #3
        bne tcp_drop
        jsr in_flight
        jsr tcp_head
        lda #F_RST|F_ACK
        sta txb+47
        lda #20
        sta tcplen
        lda #0
        sta tcplen+1
        jsr tcp_finish
; and without one
tcp_drop:
        ldx cx
        lda #0
        sta conns+c_state,x
        sta conns+c_timer,x
        lda conns+c_flags,x
        ora #CF_ABORT
        sta conns+c_flags,x
        rts

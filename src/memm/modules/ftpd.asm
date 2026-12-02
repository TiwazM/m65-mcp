; ftpd.asm - FTPD.MEM, an FTP server as a MEMM module: the files of the SD
; card (its FAT32, where the disk images are) for an FTP client on the
; network. Read-only in this version: listing and fetching.
;
;   acme -f cbm -I .. -o ftpd.mem ftpd.asm
;
; Entry 0 returns the version, entry 1 is the server: it asks a DHCP server
; for an address, shows it, and serves one client at a time until a key is
; pressed. README.md ("FTPD") has what it can and cannot do.
;
; How it is made:
; - The MEGA65's Ethernet controller, polled (no interrupts: a module is
;   called with interrupts off). A received frame is copied from the
;   controller's buffer ($FFDE800) to rxb, a frame to send is built in txb
;   and copied there.
; - ARP only as answers: whoever talks to us has sent a frame, and its
;   source address is where the answer goes. So no ARP table, no netmask
;   and no router are needed.
; - TCP for two connections, the control connection (port 21) and one
;   data connection, both opened by the client (passive mode). A
;   connection's send buffer holds what is not yet acknowledged; it starts
;   at its beginning again when all of it is acknowledged. When the timer
;   runs out, or the client acknowledges the same byte three times, the
;   first segment not acknowledged is sent again, and after it the next
;   one the client still misses, one for every answer.
; - The directories through Hyppo's DOS calls (the trap at $D640), entry
;   by entry. A name is looked for here, not by Hyppo's own search: then
;   the entry with its length, kind and first cluster is at hand. Hyppo
;   gives long names in capitals.
; - A file's sectors are read here, not by Hyppo: its call returns only
;   when the card has answered, and the card is what a download waits for.
;   The server asks the card for a sector and goes on sending while it
;   reads; the FAT tells it where the file goes on. The sectors go into a
;   send buffer of 15 KB, so that much can be on its way to the client.
; - The module is 48 KB. Its first 16 KB show at $4000 when it is called;
;   the server then maps the next 16 KB to $8000 itself, for the rest of
;   its code, its small buffers and a base page of its own, and puts the
;   KERNAL back at $E000 only to print. The last 16 KB never show: they
;   are the file buffer, which the DMA copies into and out of, as it does
;   from and to the Ethernet controller, and at their very end the
;   interrupt vectors the processor finds while the KERNAL is away.
;   Hyppo reads the low 32K as it is mapped when it is called, so the
;   page it is given for a directory entry is one below $8000.

!cpu m65
!source "memm.inc"

CHROUT          = $ffd2

; Hyppo's DOS calls: the number to $D640
H_GETDRIVE      = $04
H_CHDIR         = $0c
H_OPENDIR       = $12
H_READDIR       = $14
H_CLOSEDIR      = $16
H_OPENFILE      = $18
H_READFILE      = $1a
H_CLOSEFILE     = $20
H_CDROOT        = $3c

; what a directory entry from Hyppo has where
D_NAME          = 0             ; the long name, up to 64 characters
D_NAMELEN       = 64
D_CLUSTER       = 78            ; four bytes, low first: where the file starts
D_LENGTH        = 82            ; four bytes, low first
D_ATTR          = 86
A_VOLUME        = $08
A_DIR           = $10

; --- the memory after the code: BSS on -----------------------------------------
BSS             = $9800
bp              = BSS           ; our base page
wvars           = BSS + $100    ; the variables of the writing side (ftpdw.asm)
line            = BSS + $200    ; the command line being received
cwd             = BSS + $300    ; the client's directory: "" the root, or "/A/B"
npath           = BSS + $400    ; a path made of cwd and a command's argument
vars            = BSS + $500
cbuf            = BSS + $600    ; the control connection's send buffer, 512 bytes
rxb             = BSS + $800    ; a received frame, up to 1536 bytes
txb             = BSS + $e00    ; a frame to send
dbuf            = BSS + $1400   ; the data connection's send buffer for a listing
DBUF_SIZE       = 2048
secbuf          = BSS + $1c00   ; a sector of a directory, or another one of the card
fatbuf          = BSS + $1e00   ; a sector of the FAT
lname           = BSS + $2000   ; a long name, as its entries give it
wname           = BSS + $2100   ; the name a command is about
pieces          = BSS + $2200   ; a new file's pieces: first cluster, number of clusters
cvars           = BSS + $2300   ; the variables of the settings (ftpdc.asm)
hvars           = BSS + $2400   ; the variables of the web side (ftpdh.asm)
hline           = BSS + $2500   ; a line of a browser's request
hpath           = BSS + $2600   ; the path it asks for
near_end        = BSS + $2700
FBUF            = MEMM_WINDOW + $8000   ; and for a file: where nothing shows, the DMA's to reach
FBUF_SIZE       = $3e00
bss_end         = MEMM_WINDOW + $c000   ; (its last six bytes show as $FFFA-$FFFF: the vectors)
!if near_end > MEMM_WINDOW + $8000 { !error "the small buffers end where the file buffer starts" }

; --- the base page -----------------------------------------------------------------
ptr             = $02           ; 4: a 32-bit address
src             = $06           ; 2
dst             = $08           ; 2
cnt             = $0a           ; 2
ckh             = $0c           ; the checksum being added up
ckl             = $0d
ckn             = $0e           ; 2
ckodd           = $10
ad              = $11           ; 2: a 16-bit number (to add to a sequence number, mostly)
t0              = $13
t1              = $14
t2              = $15
t3              = $16
cx              = $17           ; the connection at work: 0 the control one, CONN the data one
out             = $18           ; 2: where put_chr writes
outn            = $1a           ; 2: and how much it has written
sink            = $1c           ; bit 7: put_chr writes to the screen
num             = $1d           ; 4: a number to print
payptr          = $21           ; 2: a received segment's data
paylen          = $23           ; 2
sdoff           = $25           ; 2: the data to send: from where in the send buffer
sdlen           = $27           ; 2: and how much
tcplen          = $29           ; 2
iplen           = $2b           ; 2
sendlen         = $2d           ; 2
rxlen           = $2f           ; 2
iprxlen         = $31           ; 2
rxend           = $33           ; 2
thl             = $35           ; a received segment's header length
rflags          = $36           ; and its flags
ipsep           = $37
lba             = $38           ; 4: a sector of the card
want            = $3c           ; 4: the cluster that would follow without a gap

; --- a connection ---------------------------------------------------------------------
c_state         = 0             ; 0 closed, 1 listening, 2 SYN received, 3 open
c_flags         = 1
c_lport         = 2             ; 2, as on the wire (high byte first)
c_rport         = 4             ; 2
c_rip           = 6             ; 4
c_rmac          = 10            ; 6
c_una           = 16            ; 4, high byte first: the first sequence number not acknowledged
c_rcv           = 20            ; 4: the next one we expect
c_txlen         = 24            ; 2: bytes in the send buffer
c_txack         = 26            ; 2: of them acknowledged
c_txsent        = 28            ; 2: of them sent (again from txack after a timeout)
c_txmax         = 30            ; 2: of them ever sent
c_wnd           = 32            ; 2: the other side's window
c_mss           = 34            ; 2: its largest segment
c_timer         = 36            ; ticks until we send again, 0: off
c_rto           = 37            ; what the timer starts at
c_tries         = 38
c_buf           = 39            ; 2: the send buffer
c_dup           = 41            ; acknowledgements in a row that brought nothing new
c_rec           = 42            ; a segment was sent again, and not all sent before it is acknowledged
CONN            = 48

CF_CLOSE        = $01           ; we have nothing more to say: a FIN after the last data
CF_FINOUT       = $02           ; our FIN is sent (and need not be sent again yet)
CF_FINACK       = $04           ; and acknowledged
CF_FINGOT       = $08           ; the other side's FIN has come
CF_ACK          = $10           ; an acknowledgement is owed
CF_ABORT        = $20           ; it ended by a reset, or we gave up
CF_PROBE        = $40           ; one byte into a closed window
CF_FINEVER      = $80           ; our FIN was sent at some time

F_FIN           = $01
F_SYN           = $02
F_RST           = $04
F_PSH           = $08
F_ACK           = $10

; times, in frames of the display (50 or 60 a second)
RTO0            = 30            ; the first wait for an acknowledgement
RTOMAX          = 240
TRIES           = 9             ; then the connection is given up
LINGER          = 240           ; for the other side's FIN after ours
CONNECT_WAIT    = 600           ; for the client to open the data connection
IDLE_MINUTES    = 5             ; a silent client is dropped

; --- variables ------------------------------------------------------------------------
!set va = vars
!macro v ~.name, .size {
        .name = va
        !set va = va + .size
}
        +v ~conns, 2 * CONN
        +v ~disk, 1
        +v ~rasmsb, 1
        +v ~ticks, 2
        +v ~idle, 2
        +v ~idlemin, 1
        +v ~mymac, 6
        +v ~myip, 4
        +v ~dmac, 6
        +v ~dip, 4
        +v ~ipid, 2
        +v ~isn, 1
        +v ~dhcp_state, 1       ; 0 off, 1 an offer wanted, 2 the acknowledgement, 3 done
        +v ~dh_type, 1
        +v ~dh_tries, 1
        +v ~dh_since, 2
        +v ~dh_ip, 4
        +v ~dh_server, 4
        +v ~xid, 4
        +v ~greeted, 1
        +v ~line_ready, 1
        +v ~linelen, 1
        +v ~argx, 1
        +v ~verb, 4
        +v ~vec, 2
        +v ~nplen, 1
        +v ~walklen, 1
        +v ~ffd, 1
        +v ~pport, 2            ; the last passive port, low byte first
        +v ~xfer, 1             ; 0 none, 1 waiting for the data connection, 2 sending, 3 closing, 4 the last reply
        +v ~xkind, 1            ; 1 LIST, 2 NLST, 3 a file
        +v ~xnew, 1
        +v ~xfd, 1              ; Hyppo's descriptor of the file or directory, $FF none
        +v ~xdone, 1
        +v ~xerr, 1
        +v ~xfinal, 1
        +v ~xwait, 2
        +v ~remaining, 4
        +v ~digits, 10
        +v ~dl, 18              ; a job for the DMA
        +v ~dlat, 3             ; and where that list is
        +v ~hold, 1             ; more of the file is coming: only whole segments yet
        +v ~fs_ok, 1            ; the card's layout is known
        +v ~fs_shift, 1         ; a cluster is 2^this sectors
        +v ~fs_spc, 1
        +v ~fs_fat, 4           ; the FAT's first sector
        +v ~fs_data, 4          ; the sector cluster 2 starts at
        +v ~f_cluster, 4        ; the file's cluster being read
        +v ~f_run, 1            ; so many more follow it without a gap
        +v ~f_after, 4          ; and this one after them (the FAT's word)
        +v ~f_sec, 4            ; the next sector to read
        +v ~f_insec, 1          ; sectors left in the cluster
        +v ~sd_busy, 1          ; a sector has been asked for
        +v ~sd_since, 1
        +v ~sdw, 3
        +v ~fresh, 1            ; this step has put a sector into the buffer
!if va > vars + $100 { !error "too many variables" }

; =====================================================================================
* = MEMM_WINDOW
        +memm_module "FTPD    ", 1, 2, bss_end
        jmp e_version           ; 0: A = this module's version
        jmp e_run               ; 1: the server, until a key is pressed

e_version:
        lda #2
        rts

exit_sp:
        !byte 0
mode:   !byte 0                 ; what the caller asked for in A: 0 read-only, 1 writing too
bufsel: !byte 0                 ; bit 7 of $D689 as we found it
modhi:  !byte 0                 ; where the module is: $60000 + 256 * its page, the middle
modbank:                        ; and the top byte of that
        !byte 0
map_a:  !byte 0                 ; the map that shows it: A (and Y), X, Z for MAP
map_x:  !byte 0
map_z:  !byte 0

; an interrupt while the KERNAL is away (RESTORE; the others are off): nothing
int_none:
        rti

; the module's second 16 KB at $8000, and its last 8 KB at $E000 for the vectors
!zone
map_mine:
        lda map_a
        ldx map_x
        ldy map_a
        ldz map_z
        map
        eom
        ldz #0
        rts

; the upper half as it was when we were called: the KERNAL at $E000
map_home:
        lda map_a
        ldx map_x
        ldy #MEMM_HOME_Y
        ldz #MEMM_HOME_Z
        map
        eom
        ldz #0
        rts

        !align 255, 0
dirent: !fill 256, 0            ; a directory entry from Hyppo: it wants a page below $7F00

; --- the server -------------------------------------------------------------------------
e_run:  sta mode
        tsx
        stx exit_sp
        ldx #3                  ; four bytes of the system's base page lent for a 32-bit
-       lda $fb,x               ; address: MEMM's directory at $60010 has our first page
        pha
        dex
        bpl -
        lda #$10
        sta $fb
        lda #$00
        sta $fc
        sta $fe
        lda #$06
        sta $fd
        ldx #15
.entry  ldz #0
        ldy #0
-       lda [$fb],z
        cmp MEMM_WINDOW+6,y
        bne .next
        inz
        iny
        cpy #8
        bne -
        lda [$fb],z
        sta modhi
        inz
        lda [$fb],z
        sta modbank
        bra +
.next   clc
        lda $fb
        adc #16
        sta $fb
        dex
        bne .entry
+       ldz #0
        ldx #0
-       pla
        sta $fb,x
        inx
        cpx #4
        bne -
        clc                     ; $4000 is our first byte: an offset of $5C000 + 256 * the page
        lda modhi
        adc #$c0
        sta map_a
        lda modbank
        adc #$05
        and #$0f
        pha
        ora #$c0                ; ($4000-$7FFF)
        sta map_x
        pla
        ora #$b0                ; ($8000-$BFFF and $E000-$FFFF)
        sta map_z
        clc
        lda modbank
        adc #$06
        sta modbank
        jsr map_mine
        lda #<int_none
        sta $fffa
        sta $fffc
        sta $fffe
        lda #>int_none
        sta $fffb
        sta $fffd
        sta $ffff
        lda #>bp
        tab
        ldx #0
        txa
-       sta bp,x
        sta vars,x
        sta wvars,x
        sta cvars,x
        sta hvars,x
        inx
        bne -
        lda #$47                ; the MEGA65's registers
        sta $d02f
        lda #$53
        sta $d02f
        lda $d689
        and #$80
        sta bufsel
-       lda $d610               ; keys typed before
        beq +
        sta $d610
        bra -
+       lda #$ff
        sta xfd
        jsr dma_init
        ldx #<t_banner
        ldy #>t_banner
        jsr print
        ldx #<t_ro
        ldy #>t_ro
        lda mode
        beq +
        ldx #<t_rw
        ldy #>t_rw
+       jsr print
        lda #H_GETDRIVE
        jsr hyppo
        sta disk
        jsr cfg_load            ; FTPD.CFG, if the card has one
        ldx #<t_nopass
        ldy #>t_nopass
        lda cfg_auth
        beq +
        ldx #<t_pass
        ldy #>t_pass
+       jsr print
        ldx #<t_local
        ldy #>t_local
        lda cfg_remote
        beq +
        ldx #<t_remote
        ldy #>t_remote
+       jsr print
        jsr eth_init
        jsr dhcp
        bcc stop
        ldx #<t_webat
        ldy #>t_webat
        jsr print
        ldx #<myip
        ldy #>myip
        jsr print_ip
        lda #13
        jsr chrout
        ldx #<t_at
        ldy #>t_at
        jsr print
        ldx #<myip
        ldy #>myip
        jsr print_ip
        ldx #<t_at2
        ldy #>t_at2
        jsr print
        lda ticks
        sta pport
        jsr session_reset
main:   jsr tick
        lda $d610
        bne +
        jsr eth_poll
        jsr app_poll
        jmp main
+       sta $d610
        lda #CONN               ; tell the client
        sta cx
        jsr tcp_abort
        lda #0
        sta cx
        jsr tcp_abort
stop:   jsr store_stop
        jsr source_close
        ldx disk
        lda #H_CDROOT
        jsr hyppo
        ldx #<t_stopped
        ldy #>t_stopped
        jsr print
        jsr sd_idle
        lda bufsel              ; the sector buffer's address as BASIC had it
        bne +
        lda #$80
        trb $d689
+       lda #0
        tab
        jsr map_home
        ldx exit_sp
        txs
        rts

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
        tya
        sec
        sbc #>MEMM_WINDOW
        clc
        adc modhi
        sta dl+10
        lda modbank
        adc #0
        sta dl+11
        lda #0
        sta dl+1
        rts

; the target: the same
ddst_win:
        sta dl+12
        tya
        sec
        sbc #>MEMM_WINDOW
        clc
        adc modhi
        sta dl+13
        lda modbank
        adc #0
        sta dl+14
        lda #0
        sta dl+3
        rts

; the source: the file buffer from its byte A (low), Y (high) on
dsrc_far:
        sta dl+9
        tya
        clc
        adc #>(FBUF - MEMM_WINDOW)
        clc
        adc modhi
        sta dl+10
        lda modbank
        adc #0
        sta dl+11
        lda #0
        sta dl+1
        rts

; the target: the same
ddst_far:
        sta dl+12
        tya
        clc
        adc #>(FBUF - MEMM_WINDOW)
        clc
        adc modhi
        sta dl+13
        lda modbank
        adc #0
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

; --- text ---------------------------------------------------------------------------------
; a character to the screen through the KERNAL, which wants its own base page
chrout: phx
        phy
        phz
        cmp #'a'                ; small letters would be graphics there
        bcc +
        cmp #'z'+1
        bcs +
        and #$df
+       pha
        lda #0
        tab
        jsr map_home
        pla
        jsr CHROUT
        jsr map_mine
        lda #>bp
        tab
        plz
        ply
        plx
        rts

; A to where the text goes: a buffer (out, counted in outn) or the screen. X and Y are kept.
put_chr:
        bit sink
        bmi chrout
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
        beq arp_in              ; $0806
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

; --- ARP: who has our address? ------------------------------------------------------------
arp_in: lda rxb+20
        bne .no
        lda rxb+21
        cmp #1                  ; a request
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
-       lda .head,x
        sta txb+12,x
        dex
        bpl -
        lda #42
        sta sendlen
        lda #0
        sta sendlen+1
        jmp eth_send
.no     rts
.head   !byte $08, $06, $00, $01, $08, $00, $06, $04, $00, $02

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
        bne .no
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
        lbcc tcp_nobody
+       stx cx
        lda conns+c_state,x
        cmp #1
        lbeq tcp_listen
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
        lda conns+c_state,x     ; the SYN again: our answer was lost
        cmp #2
        bne .no
        jmp tcp_synack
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

; A segment for no connection of ours. If it is a client knocking at port 21
; while the last client's connection is still on its way out, that one has
; had its time: the new one is let in.
!zone
tcp_nobody:
        lda rxb+36              ; for port 80: a browser, which is told to wait, not turned away
        bne +
        lda rxb+37
        cmp #80
        lbeq http_nobody
+       lda rflags
        and #F_SYN|F_ACK|F_RST
        cmp #F_SYN
        bne tcp_refuse
        lda rxb+36
        bne tcp_refuse
        lda rxb+37
        cmp #21
        bne tcp_refuse
        lda conns+c_state
        cmp #3
        bne tcp_refuse
        lda conns+c_flags
        and #CF_CLOSE|CF_FINGOT
        beq tcp_refuse
        lda #0
        sta cx
        jsr tcp_drop
        jsr session_reset
        ldx #0
        stx cx
        jmp tcp_listen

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

; a segment for a listening connection: a SYN opens it
!zone
tcp_listen:
        lda rflags
        and #F_RST
        bne .no
        lda rflags
        and #F_ACK
        lbne tcp_refuse
        lda rflags
        and #F_SYN
        bne +
.no     rts
+       jsr cfg_local           ; from another network: not let in
        lbcc tcp_refuse
        lda rxb+34
        sta conns+c_rport,x
        lda rxb+35
        sta conns+c_rport+1,x
        lda rxb+26
        sta conns+c_rip,x
        lda rxb+27
        sta conns+c_rip+1,x
        lda rxb+28
        sta conns+c_rip+2,x
        lda rxb+29
        sta conns+c_rip+3,x
        lda rxb+6
        sta conns+c_rmac,x
        lda rxb+7
        sta conns+c_rmac+1,x
        lda rxb+8
        sta conns+c_rmac+2,x
        lda rxb+9
        sta conns+c_rmac+3,x
        lda rxb+10
        sta conns+c_rmac+4,x
        lda rxb+11
        sta conns+c_rmac+5,x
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
        lda rxb+48
        sta conns+c_wnd+1,x
        lda rxb+49
        sta conns+c_wnd,x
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
+       inc isn                 ; our own first number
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
        lda #RTO0
        sta conns+c_rto,x
        lda #2
        sta conns+c_state,x
        cpx #CONN               ; the data connection's place, on port 80: a browser
        bne .nothttp
        lda conns+CONN+c_lport
        bne .nothttp
        lda conns+CONN+c_lport+1
        cmp #80
        bne .nothttp
        jsr http_new
.nothttp
        ; (into tcp_synack)

; our SYN, with its acknowledgement of theirs
tcp_synack:
        ldx cx
        lda #0
        sta ad
        sta ad+1
        jsr tcp_head
        lda #$60                ; one option: our largest segment, 1460
        sta txb+46
        lda #F_SYN|F_ACK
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
        lda #4                  ; our window: 1024 for the data connection (nothing comes there)
        cpx #0
        bne +
        lda #1                  ; 256 for commands,
        ldy line_ready
        beq +
        lda #0                  ; and none while one waits to be done
+       sta txb+48
        cpx #0
        beq +
        lda rx_on               ; for an upload: the room in the file buffer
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
        cmp #2
        lbeq tcp_synack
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
        cmp #2
        bcc tcp_drop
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

; connection X listens on port A (high), Y (low)
tcp_listen_on:
        sta conns+c_lport,x
        tya
        sta conns+c_lport+1,x
        lda #0
        sta conns+c_flags,x
        sta conns+c_dup,x
        sta conns+c_rec,x
        sta conns+c_timer,x
        sta conns+c_txlen,x
        sta conns+c_txlen+1,x
        lda #1
        sta conns+c_state,x
        rts

; --- FTP: the session ---------------------------------------------------------------------------
!zone
; from the start: no client, the control connection listening
session_reset:
        lda h_on                ; (the data connection's place is a browser's just now: left alone)
        bne +
        lda #CONN
        sta cx
        jsr tcp_abort
        jsr source_close
        jsr store_stop
        lda #0
        sta xfer
        sta rx_on
        sta pasv
+       lda #0
        sta greeted
        sta line_ready
        sta linelen
        sta logged
        sta fails
        sta cwd
        sta idle
        sta idle+1
        sta idlemin
        lda #<cbuf
        sta conns+c_buf
        lda #>cbuf
        sta conns+c_buf+1
        lda #<dbuf
        sta conns+CONN+c_buf
        lda #>dbuf
        sta conns+CONN+c_buf+1
        ldx #0
        lda #0
        ldy #21
        jmp tcp_listen_on

; the file or directory being sent, closed
source_close:
        ldx xfd
        cpx #$ff
        beq +
        lda #H_CLOSEFILE
        jsr hyppo
        lda #$ff
        sta xfd
+       rts

; data of a segment in sequence: how much of it do we take? (ad)
app_accept:
        lda paylen              ; on the data connection, when nothing is expected: taken, and dropped
        sta ad
        lda paylen+1
        sta ad+1
        lda cx
        beq +
        lda h_on                ; a browser's request, and what comes with it
        lbne http_accept
        lda rx_on               ; an upload: into the file buffer, as much as it has room for
        lbne store_take
        rts
+       lda payptr              ; on the control connection: up to the end of a line, and
        sta src                 ; nothing while a line waits to be done
        lda payptr+1
        sta src+1
        lda #0
        sta ad
        sta ad+1
        ldy #0
.next   lda ad
        cmp paylen
        bne +
        lda ad+1
        cmp paylen+1
        beq .done
+       lda line_ready
        bne .done
        lda (src),y
        inw ad
        iny
        bne +
        inc src+1
+       cmp #10
        beq .eol
        cmp #13
        beq .next
        cmp #$f0                ; (Telnet's marks around an ABOR)
        bcs .next
        ldx linelen
        cpx #250
        bcs .next
        sta line,x
        inc linelen
        bra .next
.eol    ldx linelen
        lda #0
        sta line,x
        lda #1
        sta line_ready
.done   rts

; what the session has to do, between frames
app_poll:
        jsr http_poll           ; (and a browser's request)
        lda conns+c_state
        bne +
        lda greeted             ; the client is gone: for the next one
        beq ++
        ldx #<t_closed
        ldy #>t_closed
        jsr print
++      jmp session_reset
+       cmp #3
        beq +
-       rts
+       lda greeted
        bne +
        lda #1
        sta greeted
        ldx #<t_client
        ldy #>t_client
        jsr print
        ldx #<(conns+c_rip)
        ldy #>(conns+c_rip)
        jsr print_ip
        lda #13
        jsr chrout
        ldx #<r_hello
        ldy #>r_hello
        jmp reply
+       lda idlemin             ; a client that says nothing for long
        cmp #IDLE_MINUTES
        bcc +
        lda xfer
        bne +
        lda #0
        sta cx
        jmp tcp_abort
+       lda conns+c_flags       ; it has closed: so do we, when all is said
        and #CF_FINGOT|CF_CLOSE
        cmp #CF_FINGOT
        bne +
        lda conns+c_flags
        ora #CF_CLOSE
        sta conns+c_flags
        lda #0
        sta cx
        jsr tcp_out
+       lda h_on                ; (while a browser is served, FTP waits)
        bne .wait
        jsr xfer_poll
        lda line_ready          ; a command, when nothing is being sent and the last reply
        beq .wait               ; is acknowledged
        lda xfer
        bne .wait
        lda conns+c_txlen
        ora conns+c_txlen+1
        bne -
        lda #0
        sta line_ready
        sta linelen
        lda conns+c_flags
        and #CF_CLOSE
        bne .wait
        jmp command
.wait   rts

; the transfer on the data connection, step by step
!zone
xfer_poll:
        lda xfer
        bne +
        lda conns+CONN+c_state  ; none: a data connection the client closes, we close too
        cmp #3
        bne .rts
        lda conns+CONN+c_flags
        and #CF_FINGOT|CF_CLOSE
        cmp #CF_FINGOT
        bne .rts
        lda conns+CONN+c_flags
        ora #CF_CLOSE
        sta conns+CONN+c_flags
        lda #CONN
        sta cx
        jmp tcp_out
+       cmp #1
        bne .not1
        lda conns+CONN+c_state  ; waiting for the client to open it
        cmp #3
        beq .go
        cmp #0
        beq +
        sec
        lda ticks
        sbc xwait
        tax
        lda ticks+1
        sbc xwait+1
        cmp #>CONNECT_WAIT
        bcc .rts
        bne +
        cpx #<CONNECT_WAIT
        bcc .rts
+       lda #CONN
        sta cx
        jsr tcp_abort
        lda #2
        lbra .last
.go     lda #2
        sta xfer
.rts    rts
.not1   cmp #2
        lbne .not2
        lda conns+CONN+c_state  ; sending, or receiving
        cmp #3
        lbne .broken
        lda xkind
        cmp #4
        bne .send
        jsr store_step          ; an upload: to the card, until the client has sent all of it
        lda xerr                ; and all is written
        bne +
        lda xdone
        lbeq .rts
        jsr http_stored         ; (a browser is told so before the connection closes)
        lbra .close
+       lda #CONN               ; it cannot go on: the client hears it at once
        sta cx
        jsr tcp_abort
        lda xerr
        lbra .last
.send   lda conns+CONN+c_flags
        and #CF_FINGOT
        lbne .cut
        lda xkind
        cmp #3
        bne .list
        jsr file_step           ; a file: sector by sector, as the card gives them
        lda xdone               ; (all of it in the buffer: our FIN follows its last byte at once)
        lbeq .rts
        bra .close
.list   lda xdone
        bne .close
        lda conns+CONN+c_txlen  ; a listing: the buffer again whenever it is empty
        ora conns+CONN+c_txlen+1
        lbne .rts
        jsr fill
        lda conns+CONN+c_txlen
        ora conns+CONN+c_txlen+1
        lbeq .rts
        lda #CONN
        sta cx
        jmp tcp_out
.close  lda #0
        sta hold
        lda conns+CONN+c_flags  ; all of it: our FIN
        ora #CF_CLOSE
        sta conns+CONN+c_flags
        lda #3
        sta xfer
        lda #CONN
        sta cx
        jmp tcp_out
.cut    lda #CONN               ; the client closed it in the middle
        sta cx
        jsr tcp_abort
.broken lda #1
.last   sta xfinal
        jsr store_stop          ; (an upload that ends here: the card is not left in the middle of a run)
        lda #0
        sta rx_on
        lda #4
        sta xfer
        rts
.not2   cmp #3
        bne .not3
        lda conns+CONN+c_state  ; closing: until it is closed both ways
        lbne .rts
        lda conns+CONN+c_flags
        and #CF_ABORT
        bne .broken
        lda xerr                ; (0: all went well)
        bra .last
.not3   lda h_on                ; a browser's: that was it
        beq +
        jsr source_close
        lda #0
        sta xfer
        rts
+       lda conns+c_txlen       ; the last word, when the control connection is free for it
        ora conns+c_txlen+1
        lbne .rts
        jsr source_close
        lda #0
        sta xfer
        sta pasv
        lda xfinal
        asl
        tax
        lda .final+1,x
        tay
        lda .final,x
        tax
        jmp reply
.final  !word r_done, r_cut, r_nodata, r_readerr, r_writeerr, r_full, r_pieces, r_onepiece

; the data connection's buffer filled with the next lines of a listing
!zone
fill:   lda #<dbuf
        sta out
        lda #>dbuf
        sta out+1
        lda #0
        sta outn
        sta outn+1
        lda xkind
        cmp #5
        lbeq fill_html
        jmp fill_list
fill_set:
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

; a directory: a line an entry, as "ls -l" writes them, or the names only
fill_list:
.entry  lda outn+1              ; room for another line?
        cmp #>(DBUF_SIZE - 256)
        bcs fill_set
        ldx xfd
        ldy #>dirent
        lda #H_READDIR
        jsr hyppo
        bcs +
        lda #1
        sta xdone
        jsr source_close
        bra fill_set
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
+       jsr cfg_hidden          ; (the settings, when they are nobody's business)
        lbcs .entry
        lda xkind
        cmp #2
        beq .name
        lda dirent+D_ATTR
        and #A_DIR
        beq +
        ldx #<t_lsdir
        ldy #>t_lsdir
        jsr put_str
        bra ++
+       ldx #<t_lsfile
        ldy #>t_lsfile
        jsr put_str
        ldx #3
-       lda dirent+D_LENGTH,x
        sta num,x
        dex
        bpl -
        jsr put_dec
++      ldx #<t_lsdate
        ldy #>t_lsdate
        jsr put_str
.name   ldx #0
-       cpx dirent+D_NAMELEN
        beq +
        lda dirent,x
        jsr put_chr
        inx
        bne -
+       lda #13
        jsr put_chr
        lda #10
        jsr put_chr
        jmp .entry

; --- FTP: the commands ----------------------------------------------------------------------------
!zone
; a reply: the text at X (low), Y (high)
reply:  jsr reply_begin
        jsr put_str
; (what was written since reply_begin, on its way)
reply_end:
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

reply_begin:
        lda #<cbuf
        sta out
        lda #>cbuf
        sta out+1
        lda #0
        sta outn
        sta outn+1
        sta sink
        rts

; the line in line: its first word is the command
command:
        ldx #0
-       lda line,x
        beq +
        cmp #' '
        beq +
        cpx #4
        bcs .unknown            ; a fifth letter: none of ours
        jsr upper
        sta verb,x
        inx
        bne -
+       stx t0
        lda #' '
-       cpx #4
        bcs +
        sta verb,x
        inx
        bne -
+       ldx t0                  ; what follows it, after the spaces
-       lda line,x
        cmp #' '
        bne +
        inx
        bne -
+       stx argx
        lda #<cmdtab
        sta src
        lda #>cmdtab
        sta src+1
.look   ldy #0
        lda (src),y
        beq .unknown
-       lda (src),y
        cmp verb,y
        bne +
        iny
        cpy #4
        bne -
        lda (src),y
        sta vec
        iny
        lda (src),y
        sta vec+1
        jsr login_ok
        bcc .login
        jmp (vec)
.login  ldx #<r_login
        ldy #>r_login
        jmp reply
+       clc
        lda src
        adc #6
        sta src
        bcc .look
        inc src+1
        bra .look
.unknown
        ldx #<r_unknown
        ldy #>r_unknown
        jmp reply

cmdtab: !text "USER"
        !word c_user
        !text "PASS"
        !word c_pass
        !text "SYST"
        !word c_syst
        !text "FEAT"
        !word c_feat
        !text "PWD "
        !word c_pwd
        !text "XPWD"
        !word c_pwd
        !text "CWD "
        !word c_cwd
        !text "XCWD"
        !word c_cwd
        !text "CDUP"
        !word c_cdup
        !text "XCUP"
        !word c_cdup
        !text "TYPE"
        !word c_ok
        !text "MODE"
        !word c_ok
        !text "STRU"
        !word c_ok
        !text "OPTS"
        !word c_ok
        !text "NOOP"
        !word c_ok
        !text "PASV"
        !word c_pasv
        !text "EPSV"
        !word c_epsv
        !text "LIST"
        !word c_list
        !text "NLST"
        !word c_nlst
        !text "RETR"
        !word c_retr
        !text "SIZE"
        !word c_size
        !text "QUIT"
        !word c_quit
        !text "ABOR"
        !word c_abor
        !text "PORT"
        !word c_port
        !text "EPRT"
        !word c_port
        !text "STOR"
        !word c_stor
        !text "APPE"
        !word c_readonly
        !text "STOU"
        !word c_readonly
        !text "DELE"
        !word c_dele
        !text "MKD "
        !word c_readonly
        !text "XMKD"
        !word c_readonly
        !text "RMD "
        !word c_readonly
        !text "XRMD"
        !word c_readonly
        !text "RNFR"
        !word c_readonly
        !byte 0

c_syst: ldx #<r_syst
        ldy #>r_syst
        jmp reply
c_feat: ldx #<r_feat
        ldy #>r_feat
        jmp reply
c_ok:   ldx #<r_ok
        ldy #>r_ok
        jmp reply
c_abor: ldx #<r_abor
        ldy #>r_abor
        jmp reply
c_port: ldx #<r_port
        ldy #>r_port
        jmp reply
c_readonly:
        ldx #<r_readonly
        ldy #>r_readonly
        jmp reply
c_quit: lda conns+c_flags       ; our FIN right after the goodbye
        ora #CF_CLOSE
        sta conns+c_flags
        ldx #<r_bye
        ldy #>r_bye
        jmp reply

c_pwd:  jsr reply_begin
        ldx #<r_pwd1
        ldy #>r_pwd1
        jsr put_str
        ldx #<cwd
        ldy #>cwd
        lda cwd
        bne +
        ldx #<t_slash
        ldy #>t_slash
+       jsr put_str
        ldx #<r_pwd2
        ldy #>r_pwd2
        jsr put_str
        jmp reply_end

c_cdup: lda #'.'
        sta line
        sta line+1
        lda #0
        sta line+2
        sta argx
c_cwd:  jsr resolve
        bcc +
        jsr goto_all
        bcc +
        ldx #0
-       lda npath,x
        sta cwd,x
        beq ++
        inx
        bne -
++      ldx #<r_cwd
        ldy #>r_cwd
        jmp reply
+       ldx #<r_nodir
        ldy #>r_nodir
        jmp reply

!zone
c_pasv: jsr pasv_open
        jsr reply_begin
        ldx #<r_pasv
        ldy #>r_pasv
        jsr put_str
        lda #','
        sta ipsep
        ldx #<myip
        ldy #>myip
        jsr put_ip
        lda #','
        jsr put_chr
        lda pport+1
        jsr put_byte
        lda #','
        jsr put_chr
        lda pport
        jsr put_byte
        ldx #<r_pasv2
        ldy #>r_pasv2
        jsr put_str
        jmp reply_end

c_epsv: jsr pasv_open
        jsr reply_begin
        ldx #<r_epsv
        ldy #>r_epsv
        jsr put_str
        lda pport
        sta num
        lda pport+1
        sta num+1
        lda #0
        sta num+2
        sta num+3
        jsr put_dec
        ldx #<r_epsv2
        ldy #>r_epsv2
        jsr put_str
        jmp reply_end

; the data connection listens on the next port of $C000-$FFFF
pasv_open:
        lda #CONN
        sta cx
        jsr tcp_abort           ; (one left over: away with it)
        inc pport
        bne +
        inc pport+1
+       lda pport+1
        ora #$c0
        sta pport+1
        ldx #1
        stx pasv
        ldx #CONN
        ldy pport
        jmp tcp_listen_on

!zone
c_nlst: lda #2
        !byte $2c               ; (skips the next instruction)
c_list: lda #1
        sta xnew
        ldx argx                ; options, as in "LIST -la", are not for us
.option lda line,x
        cmp #'-'
        bne .path
-       inx
        lda line,x
        beq .path
        cmp #' '
        bne -
-       inx
        lda line,x
        cmp #' '
        beq -
        bra .option
.path   stx argx
        jsr resolve
        bcc .nodir
        ldx #0
        lda nplen
        bne +
        inx
+       stx listroot
        jsr goto_all
        bcc .nodir
        lda pasv
        beq .nodata
        lda #H_OPENDIR
        jsr hyppo
        bcc .nodir
        sta xfd
        lda xnew
        sta xkind
        jsr xfer_start
        ldx #<t_list
        ldy #>t_list
        jsr print
        ldx #<npath
        ldy #>npath
        lda npath
        bne +
        ldx #<t_slash
        ldy #>t_slash
+       jsr print
        lda #13
        jsr chrout
        ldx #<r_list
        ldy #>r_list
        jmp reply
.nodir  ldx #<r_nodir
        ldy #>r_nodir
        jmp reply
.nodata ldx #<r_usepasv
        ldy #>r_usepasv
        jmp reply

xfer_start:
        lda #0
        sta xdone
        sta xerr
        sta hold
        lda #1
        sta xfer
        lda ticks
        sta xwait
        lda ticks+1
        sta xwait+1
        rts

!zone
c_retr: jsr resolve
        bcc .nofile
        jsr cfg_guard
        bcc .nofile
        jsr find_file
        bcc .nofile
        lda dirent+D_ATTR
        and #A_DIR
        bne .nofile
        lda pasv
        beq .nodata
        ldx #3
-       lda dirent+D_LENGTH,x
        sta remaining,x
        sta num,x
        lda dirent+D_CLUSTER,x
        sta f_cluster,x
        dex
        bpl -
        jsr file_open
        bcc .noread
        lda #3
        sta xkind
        jsr xfer_start
        ldx #<t_send
        ldy #>t_send
        jsr print
        ldx #<npath
        ldy #>npath
        jsr print
        lda #13
        jsr chrout
        jsr reply_begin
        ldx #<r_retr
        ldy #>r_retr
        jsr put_str
        jsr put_dec
        ldx #<r_retr2
        ldy #>r_retr2
        jsr put_str
        jmp reply_end
.nofile ldx #<r_nofile
        ldy #>r_nofile
        jmp reply
.nodata ldx #<r_usepasv
        ldy #>r_usepasv
        jmp reply
.noread ldx #<r_readerr
        ldy #>r_readerr
        jmp reply

c_size: jsr resolve
        bcc .nofile
        jsr cfg_guard
        bcc .nofile
        jsr find_file
        bcc .nofile
        lda dirent+D_ATTR
        and #A_DIR
        bne .nofile
        ldx #3
-       lda dirent+D_LENGTH,x
        sta num,x
        dex
        bpl -
        jsr reply_begin
        ldx #<r_size
        ldy #>r_size
        jsr put_str
        jsr put_dec
        ldx #<t_crlf
        ldy #>t_crlf
        jsr put_str
        jmp reply_end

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

; the character at X of what resolve reads: FTP's command line, or a browser's path
rget:   bit rsel
        bmi +
        lda line,x
        rts
+       lda hpath,x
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

!source "modules/ftpdw.asm"
!source "modules/ftpdc.asm"
!source "modules/ftpdh.asm"

; --- the texts -------------------------------------------------------------------------------------
; for the screen (capitals)
t_banner:
        !text "FTPD 1.1 - THE SD CARD'S FILES FOR AN FTP CLIENT", 13, 0
t_ro:   !text "READING ONLY: NOTHING ON THE CARD CAN BE CHANGED", 13, 0
t_rw:   !text "READING AND WRITING: A CLIENT CAN STORE AND DELETE FILES", 13, 0
t_store:
        !text "  STORE ", 0
t_delete:
        !text "  DELETE ", 0
t_nopass:
        !text "NO PASSWORD: ANYONE WHO CAN REACH IT IS LET IN", 13, 0
t_pass: !text "A PASSWORD IS SET (FTPD.CFG)", 13, 0
t_local:
        !text "ONLY FOR CLIENTS IN THIS NETWORK", 13, 0
t_remote:
        !text "FOR CLIENTS IN ANY NETWORK (REMOTE=YES)", 13, 0
t_dhcp: !text "ASKING FOR AN ADDRESS (DHCP) ", 0
t_nodhcp:
        !text 13, "NO ANSWER: IS THE CABLE IN, AND A DHCP SERVER ON THE NETWORK?", 13, 0
t_at:   !text "FTP://", 0
t_webat:
        !text "FOR A BROWSER: HTTP://", 0
t_web:  !text "  WEB ", 0
t_at2:  !text " - ANY KEY STOPS THE SERVER", 13, 0
t_stopped:
        !text "THE FTP SERVER HAS STOPPED.", 13, 0
t_client:
        !text "CLIENT ", 0
t_closed:
        !text "CLIENT GONE", 13, 0
t_list: !text "  LIST ", 0
t_send: !text "  SEND ", 0
t_slash:
        !text "/", 0
; for the listing
t_lsdir:
        !text "drwxr-xr-x 1 mega65 mega65 0", 0
t_lsfile:
        !text "-rw-r--r-- 1 mega65 mega65 ", 0
t_lsdate:
        !text " Jan  1  1980 ", 0
t_crlf: !text 13, 10, 0
; the replies
r_hello:
        !text "220 MEGA65 FTP server (MEMM FTPD 1.1).", 13, 10, 0
r_user: !text "331 Any password will do.", 13, 10, 0
r_pass: !text "230 Logged in.", 13, 10, 0
r_needpass:
        !text "331 Password, please.", 13, 10, 0
r_wrong:
        !text "530 Not the name and password.", 13, 10, 0
r_toomany:
        !text "421 Three tries were enough.", 13, 10, 0
r_login:
        !text "530 Log in first: USER and PASS.", 13, 10, 0
r_syst: !text "215 UNIX Type: L8", 13, 10, 0
r_feat: !text "211-Features:", 13, 10, " EPSV", 13, 10, " PASV", 13, 10, " SIZE", 13, 10, "211 End", 13, 10, 0
r_ok:   !text "200 OK.", 13, 10, 0
r_abor: !text "226 Nothing to abort.", 13, 10, 0
r_port: !text "502 Passive mode only: PASV or EPSV.", 13, 10, 0
r_readonly:
        !text "550 This server is read-only.", 13, 10, 0
r_bye:  !text "221 Goodbye.", 13, 10, 0
r_unknown:
        !text "500 Unknown command.", 13, 10, 0
r_pwd1: !text "257 ", 34, 0
r_pwd2: !text 34, " is the current directory.", 13, 10, 0
r_cwd:  !text "250 Directory changed.", 13, 10, 0
r_nodir:
        !text "550 No such directory.", 13, 10, 0
r_nofile:
        !text "550 No such file.", 13, 10, 0
r_usepasv:
        !text "425 Use PASV or EPSV first.", 13, 10, 0
r_pasv: !text "227 Entering Passive Mode (", 0
r_pasv2:
        !text ").", 13, 10, 0
r_epsv: !text "229 Entering Extended Passive Mode (|||", 0
r_epsv2:
        !text "|)", 13, 10, 0
r_list: !text "150 Here comes the directory listing.", 13, 10, 0
r_retr: !text "150 Opening BINARY mode data connection (", 0
r_retr2:
        !text " bytes).", 13, 10, 0
r_size: !text "213 ", 0
r_done: !text "226 Transfer complete.", 13, 10, 0
r_cut:  !text "426 Connection closed; transfer aborted.", 13, 10, 0
r_nodata:
        !text "425 Can't open data connection.", 13, 10, 0
r_readerr:
        !text "451 Read error on the SD card.", 13, 10, 0
r_writeerr:
        !text "451 The SD card could not be read or written.", 13, 10, 0
r_full: !text "552 The SD card is full.", 13, 10, 0
r_pieces:
        !text "552 The card's free space is in too many pieces for this file.", 13, 10, 0
r_onepiece:
        !text "552 No room on the card for a disk image in one piece.", 13, 10, 0
r_stor: !text "150 Ok to send data.", 13, 10, 0
r_badname:
        !text "553 Not a name a file can have here.", 13, 10, 0
r_maynot:
        !text "550 Not this one: a directory, read-only, or mounted as a disk.", 13, 10, 0
r_deleted:
        !text "250 Deleted.", 13, 10, 0

ftpd_code_end:
!if ftpd_code_end > BSS { !error "the code has grown into its variables: move BSS up" }
!if map_home > MEMM_WINDOW + $100 { !error "what runs without the second half must be at the start" }

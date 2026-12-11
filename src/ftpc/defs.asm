; defs.asm - the base page, a connection and the variables of the parts taken from
; FTPD (the memm repository's modules/ftpd.asm).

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

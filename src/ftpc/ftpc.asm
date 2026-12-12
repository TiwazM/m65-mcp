; ftpc.asm - FTPC, an FTP client for the MEGA65 with two panels: the SD
; card's files on the left, an FTP server's on the right, and a key that
; copies what is under the bar, or marked, to the other side.
;
;   acme -f cbm -o ftpc.prg ftpc.asm        (build.sh does it)
;
; An ordinary program for BASIC 65 (RUN): it needs no extended memory and
; no coprocessor, so it runs on the MEGA65's own core as on M65-MCP's.
;
; How it is made:
; - The network and the card are FTPD's, the FTP server of the memm
;   repository: its Ethernet, DHCP and TCP (net.asm), its reading of the
;   card's FAT32 (fat.asm) and its writing of it (fatw.asm) are taken from
;   there, changed in a few places (see README.md). What a client needs on
;   top is in client.asm: asking for a machine's address (ARP), opening a
;   connection, and FTP from the asking side; and in panel.asm: the lists,
;   the keys, and copying (a file, what is marked, a directory with all
;   that is in it).
; - While it runs the program has the machine to itself: interrupts off,
;   the ROM out of the way (all of the lower 64 KB is RAM, the I/O at
;   $D000), keys read from the keyboard's own queue at $D610, the screen
;   written to directly. It puts things back when it ends.
; - Its memory: the program from $2001, its variables and small buffers at
;   $A000-$C7FF, a file's data in $40000-$43DFF (the DMA copies into and
;   out of it), the left panel's list in $44000-$4FFFF and the right
;   panel's in $50000-$5FFFF, and while folders are copied the ones still
;   to do in $E000-$F5FF.

!cpu m65

CHROUT          = $ffd2

; Hyppo's DOS calls: the number to $D640
H_GETDRIVE      = $04
H_CHDIR         = $0c
H_OPENDIR       = $12
H_READDIR       = $14
H_CLOSEDIR      = $16
H_CDROOT        = $3c

; what a directory entry from Hyppo has where
D_NAME          = 0             ; the long name, up to 64 characters
D_NAMELEN       = 64
D_CLUSTER       = 78            ; four bytes, low first: where the file starts
D_LENGTH        = 82            ; four bytes, low first
D_ATTR          = 86
A_VOLUME        = $08
A_DIR           = $10

; the map a program called from BASIC 65 runs under (as memm.inc has it)
HOME_A          = $00
HOME_X          = $e0
HOME_Y          = $00
HOME_Z          = $83

; --- the memory after the program ---------------------------------------------------
BSS             = $a000
bp              = BSS           ; our base page
wvars           = BSS + $100    ; the variables of the card's writing side (fatw.asm)
line            = BSS + $200    ; the name at work
cwd             = BSS + $300    ; the card's directory: "" the root, or "/A/B"
npath           = BSS + $400    ; a path made of cwd and a name
vars            = BSS + $500
cbuf            = BSS + $600    ; a command on its way to the server, 512 bytes
rxb             = BSS + $800    ; a received frame, up to 1536 bytes
txb             = BSS + $e00    ; a frame to send
secbuf          = BSS + $1400   ; a sector of a directory, or another one of the card
fatbuf          = BSS + $1600   ; a sector of the FAT
lname           = BSS + $1800   ; a long name, as its entries give it
wname           = BSS + $1900   ; the name a file is written under
pieces          = BSS + $1a00   ; a new file's pieces: first cluster, number of clusters
cvars           = BSS + $1b00   ; the client's variables
rbuf            = BSS + $1c00   ; a line of the server's reply
lbuf            = BSS + $1d00   ; a line of its listing
rcwd            = BSS + $1e00   ; the server's directory, as it names it
nrec            = BSS + $1f00   ; a list's entry made ready: see panel.asm
rlast           = BSS + $2000   ; the server's last reply, to show
fields          = BSS + $2100   ; what was typed: the server, the user, the password
tmp             = BSS + $2200
dvars           = BSS + $2300   ; more of the client's variables
jmsg            = BSS + $2400   ; what was said about the last file that was not copied (as on the screen)
jrel            = BSS + $2500   ; a copy: the directory at work, from where the copy started ("A/B")
lbase           = BSS + $2600   ; where it started on the card,
rbase           = BSS + $2700   ; and on the server
near_end        = BSS + $2800
STACK           = $e000         ; a copy: the directories still to do, as jrel has them
STACK_END       = $f600
FBUF_BANK       = $04           ; a file's data: $40000 on, where the DMA reaches it
FBUF_SIZE       = $3e00
!if near_end > $d000 { !error "the variables reach the I/O" }

!source "defs.asm"

; (what FTPD has elsewhere, and these parts use)
!set va = dvars
        +v ~mymask, 4           ; the network's mask, from the DHCP server
        +v ~gateway, 4          ; and the way out of it
        +v ~rx_done, 1

; --- more of the base page -----------------------------------------------------------
rp              = $50           ; 4: a list's entry
ip              = $54           ; 4: its place in the list's index
u0              = $58
u1              = $59
u2              = $5a
u3              = $5b
n16             = $5c           ; 2: which entry
m16             = $5e           ; 2
lo16            = $60           ; 2
hi16            = $62           ; 2
ap              = $64           ; 2: what has come, byte by byte
an              = $66           ; 2
rev             = $68           ; $80: what is written to the screen is reversed
lim             = $69           ; so many characters more may be written
panel           = $6a           ; the list at work: 0 the card's, PV the server's
ji              = $6b           ; 2: the entry a copy is at
stk             = $6d           ; 2: the end of the directories still to do

; =====================================================================================
* = $2001
        !word +, 10             ; 10 SYS 8205
        !byte $9e
        !text "8205"
        !byte 0
+       !word 0

start:  lda #14                 ; small letters and capitals
        jsr CHROUT
        sei
        tsx
        stx exit_sp
        lda #$47                ; the MEGA65's registers
        sta $d02f
        lda #$53
        sta $d02f
        lda $01
        sta save01
        lda $d030
        sta save30
        and #$47                ; no ROM at $8000, $A000, $C000 and $E000,
        sta $d030
        lda #$35                ; none by the 6510's port either: RAM, and the I/O,
        sta $01
        lda #0                  ; and nothing mapped
        tax
        tay
        taz
        map
        eom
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
        sta dvars,x
        sta fields,x
        sta cwd,x
        sta rcwd,x
        sta rlast,x
        inx
        bne -
        lda $d020
        sta save20
        lda $d021
        sta save21
        lda $d689
        and #$80
        sta bufsel
-       lda $d610               ; keys typed before
        beq +
        sta $d610
        bra -
+       jsr dma_init
        lda #H_GETDRIVE
        jsr hyppo
        sta disk
        lda $d012
        sta lport
        sta isn
        jsr lists_init
        jsr frame
        jsr eth_init
        jsr net_up              ; an address for us (if not now, then when a server is asked for)
        jsr title
        jsr loc_list
        jsr draw
        ldx #<t_hello
        ldy #>t_hello
        jsr status
        jmp main

; the end: everything as BASIC had it
quit:   lda connected
        beq +
        ldx #<t_quit
        ldy #>t_quit
        jsr ftp0
+       lda #0
        sta cx
        jsr tcp_abort
        lda #CONN
        sta cx
        jsr tcp_abort
        jsr store_stop
        jsr sd_idle
        ldx disk
        lda #H_CDROOT
        jsr hyppo
        lda bufsel              ; the sector buffer's address as BASIC had it
        bne +
        lda #$80
        trb $d689
+       lda save20
        sta $d020
        lda save21
        sta $d021
        lda #0
        tab
        lda save30
        sta $d030
        lda save01
        sta $01
        lda #HOME_A
        ldx #HOME_X
        ldy #HOME_Y
        ldz #HOME_Z
        map
        eom
        ldz #0
        ldx exit_sp
        txs
        cli
        lda #142                ; capitals again, and an empty screen
        jsr CHROUT
        lda #147
        jmp CHROUT

exit_sp:
        !byte 0
save01: !byte 0
save30: !byte 0
save20: !byte 0
save21: !byte 0
bufsel: !byte 0                 ; bit 7 of $D689 as we found it

; an interrupt (RESTORE; the others are off): nothing
int_none:
        rti

        !align 255, 0
dirent: !fill 256, 0            ; a directory entry from Hyppo: it wants a page below $7F00

; what has to go on all the time: the clock, and what comes from the network
pump:   jsr tick
        jmp eth_poll

; --- waiting ---------------------------------------------------------------------------
; from now, X (low), Y (high) frames at most
wait_set:
        stx wlimit
        sty wlimit+1
        lda ticks
        sta wfrom
        lda ticks+1
        sta wfrom+1
        rts

; carry set: they have passed
wait_over:
        sec
        lda ticks
        sbc wfrom
        tax
        lda ticks+1
        sbc wfrom+1
        cmp wlimit+1
        bne +
        cpx wlimit
+       rts

; a key, if one was pressed: it is taken. Carry set: RUN/STOP (halt remembers it).
stopkey:
        lda $d610
        beq +
        sta $d610
        cmp #3
        beq ++
+       clc
        rts
++      sta halt
        sec
        rts

; a key, waited for: A
waitkey:
        jsr pump
        lda $d610
        beq waitkey
        sta $d610
        rts

; --- the screen --------------------------------------------------------------------------
SCREEN          = $0800
COLS            = 80
ROWS            = 20            ; a panel's rows
ROW_TOP         = 1             ; the panels' upper edge
ROW_FIRST       = 2
ROW_END         = 22            ; their lower edge
ROW_STATUS      = 23
ROW_KEYS        = 24
C_BACK          = 6             ; blue
C_TEXT          = 3             ; cyan
C_TITLE         = 1             ; white
C_STATUS        = 7             ; yellow
C_MARK          = 7             ; a marked entry: yellow

rowlo:  !for .r, 0, 24 { !byte <(SCREEN + .r * COLS) }
rowhi:  !for .r, 0, 24 { !byte >(SCREEN + .r * COLS) }

; out = the screen at row A, column X
!zone
at:     tay
        txa
        clc
        adc rowlo,y
        sta out
        lda rowhi,y
        adc #0
        sta out+1
        rts

; A as the screen has it
!zone
to_screen:
        cmp #$20
        bcs +
        lda #$20
        rts
+       cmp #$40
        bcc .same
        bne +
        lda #0                  ; @
        rts
+       cmp #$5b
        bcc .same               ; capitals
        cmp #$5f
        bne +
        lda #$64                ; _
        rts
+       cmp #$60
        bcc .low                ; [ \ ] ^
        bne +
        lda #$27
        rts
+       cmp #$7b
        bcc .low                ; small letters
        bne +
        lda #$28                ; { as (
        rts
+       cmp #$7c
        bne +
        lda #$5d                ; |
        rts
+       cmp #$7d
        bne +
        lda #$29
        rts
+       cmp #$7e
        bne +
        lda #$2d                ; ~ as -
        rts
+       lda #$3f                ; anything else: ?
        rts
.low    and #$1f
.same   rts

; A (ASCII) to the screen at out. X and Y are kept.
emit:   jsr to_screen
; A (as the screen has it) to the screen at out
emit_raw:
        ora rev
        phy
        ldy #0
        sta (out),y
        ply
        inw out
        rts

; what put_chr calls when the text is for the screen: no line ends there
chrout: cmp #13
        beq +
        cmp #10
        beq +
        jmp emit
+       rts

; A (as the screen has it) X times
!zone
fill:   ora rev
        ldy #0
-       sta (out),y
        iny
        dex
        bne -
        tya
        clc
        adc out
        sta out
        bcc +
        inc out+1
+       rts

; the text at X (low), Y (high) to the screen, up to its 0
sprint: lda #255
        sta lim
; the same, lim characters at most (lim is what is left of them afterwards)
!zone
sprintl:
        stx src
        sty src+1
        ldy #0
-       lda (src),y
        beq +
        ldx lim
        beq +
        dec lim
        jsr emit
        iny
        bne -
+       rts

; num as a decimal number to the screen
sdec:   lda #$80
        sta sink
        jsr put_dec
        lda #0
        sta sink
        rts

; cnt bytes of the screen from out on get the colour A
!zone
colour: sta dl+9
        lda #3                  ; (the DMA fills)
        sta dl+6
        sec
        lda out
        sbc #<SCREEN
        sta dl+12
        lda out+1
        sbc #>SCREEN
        sta dl+13
        lda #$08                ; the colours are at $FF80000
        sta dl+14
        lda #$ff
        sta dl+3
        jsr dma_go
        lda #0
        sta dl+6
        rts

; the screen empty, in our colours, with the two lines that stay
!zone
frame:  lda #C_BACK
        sta $d020
        sta $d021
        lda #0
        sta rev
        ldx #0                  ; 2000 spaces
        lda #$20
-       sta SCREEN,x
        sta SCREEN+$100,x
        sta SCREEN+$200,x
        sta SCREEN+$300,x
        sta SCREEN+$400,x
        sta SCREEN+$500,x
        sta SCREEN+$600,x
        sta SCREEN+$6d0,x
        inx
        bne -
        lda #0
        tax
        jsr at
        lda #<2000
        sta cnt
        lda #>2000
        sta cnt+1
        lda #C_TEXT
        jsr colour
        lda #80
        sta cnt
        lda #0
        sta cnt+1
        lda #C_TITLE
        jsr colour
        lda #ROW_STATUS
        ldx #0
        jsr at
        lda #C_STATUS
        jsr colour
        lda #ROW_KEYS
        ldx #0
        jsr at
        lda #C_TITLE
        jsr colour
        lda #ROW_KEYS
        ldx #1
        jsr at
        ldx #<t_keys
        ldy #>t_keys
        jmp sprint

; the first line: who we are, and our address
!zone
title:  lda #0
        tax
        jsr at
        lda #$80
        sta rev
        lda #$20
        ldx #80
        jsr fill
        lda #0
        ldx #1
        jsr at
        ldx #<t_title
        ldy #>t_title
        jsr sprint
        lda dhcp_state
        cmp #3
        bne +
        lda #0
        ldx #51
        jsr at
        ldx #<t_myip
        ldy #>t_myip
        jsr sprint
        ldx #<myip
        ldy #>myip
        jsr print_ip
+       lda #0
        sta rev
        rts

; the line for what is going on: the text at X (low), Y (high). More can be
; written after it (out is behind it).
!zone
status: phx
        phy
        lda #0
        sta rev
        lda #ROW_STATUS
        ldx #0
        jsr at
        lda #$20
        ldx #80
        jsr fill
        lda #ROW_STATUS
        ldx #1
        jsr at
        ply
        plx
        lda #78
        sta lim
        jmp sprintl

; the same, and after it what the server said last
status_reply:
        jsr status
        ldx #<rlast
        ldy #>rlast
        jmp sprintl

; an address for us from the network's DHCP server. Carry set: we have one.
!zone
net_up: lda dhcp_state
        cmp #3
        beq +
        ldx #<t_blank
        ldy #>t_blank
        jsr status
        jsr dhcp
        bcs +
        ldx #<t_noaddr
        ldy #>t_noaddr
        jsr status
        clc
        rts
+       sec
        rts

!source "net.asm"
!source "fat.asm"
!source "fatw.asm"
!source "client.asm"
!source "panel.asm"
!source "copy.asm"

; --- the texts -------------------------------------------------------------------------
t_title:        !text "FTPC 0.2 - the SD card and an FTP server", 0
t_myip:         !text "this MEGA65: ", 0
t_keys:         !text "RETURN open  SPACE mark  <- -> side  F1 server  F3 reread  F5 copy  STOP end", 0
t_hello:        !text "F1 asks for the FTP server.", 0
t_blank:        !text 0
t_dhcp:         !text "Asking the network for an address ", 0
t_nodhcp:       !text 0
t_noaddr:       !text "No address from the network (no cable, or no DHCP server). F1 tries again.", 0
t_crlf:         !text 13, 10, 0

ftpc_end:
!if ftpc_end > $7f00 { !warn "the program reaches ", ftpc_end }
!if ftpc_end > BSS { !error "the program reaches its variables" }

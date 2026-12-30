; ============================================================================
; music.inc - claude-demo-by-kks demo 2 music player, adapted to ZOOMSCROLL
; 50 Hz tick from the CRTC IRQ, TVC single-channel square-wave generator.
; ============================================================================
                org     PLAYER_ORG

MUSIC           equ     $2300

; ============================================================================
; music.asm - zenelejátszó (képkockánként egyszer, az IT-ből)
; A TVC egyetlen négyszöghang-generátorát használja: akkordok arpeggióval,
; hangerő-burkoló, a dobok (lábdob: lecsúszó hang, pergő: "zaj" =
; képkockánként véletlen közepes hang) rövid időre átveszik a csatornát.
; A dal formátumát a tools/song.py állítja elő (MUSIC címre):
;   +0 order, +2 pattab, +4 instab, +6 notetab, +8 drumtab (abszolút címek),
;   +10 tempó (képkocka/sor) bit0..6, bit7 = pendánt-paraméterek:
;       +13 pendánt hossza (1..16 kocka), +14 kezdő hangerő (0..15),
;       a pendánt hangerő-listája a notetab + 0C0h-tól (a hangjegy-tábla után)
;   +11 a sorrend ismétlési pontja
; Minta-bájtok: 00 = hang ki, 01..5F = hang (sor vége), 60..7F = hangszer,
;   80..BF = üres sorok (80h + n: n további üres sor, sor vége),
;   C0..CF = dob, D0 n = basszuspendítés (az n hang a pendánt hosszáig szól,
;   alap 4 kocka, aztán a dallam folytatódik), FF = minta vége.
; ============================================================================
music_init:
            ld hl,(MUSIC+0)
            ld (m_ord),hl
            ld hl,(MUSIC+2)
            ld (m_pattab),hl
            ld hl,(MUSIC+4)
            ld (m_instab),hl
            ld hl,(MUSIC+6)
            ld (m_notetab),hl
            ld hl,(MUSIC+8)
            ld (m_drumtab),hl
            ld hl,m_endmark
            ld (m_pat),hl
            ld hl,m_silent
            ld (m_env),hl
            ld (m_envs),hl
            ld hl,m_noarp
            ld (m_arp),hl
            ld (m_arps),hl
            ld hl,0
            ld (m_drum),hl
            ld (V_ROW),hl
            xor a
            ld (m_note),a
            ld (m_wait),a
            ld (V_BEAT),a
            ld (V_SNARE),a
            ld (V_MFADE),a
            inc a
            ld (m_cnt),a
            ld a,(MUSIC+10)
            bit 7,a                 ; pendánt-paraméterek a fájlban?
            jr z,.penddef
            ld a,(MUSIC+13)         ; a pendánt hossza (1..16)
            cp 1
            jr c,.penddef
            cp 17
            jr nc,.penddef
            ld (m_pendl),a
            ld hl,(MUSIC+6)         ; notetab + 0C0h = a hangerő-lista
            ld de,0C0h
            add hl,de
            ld (m_pendptr),hl
            jr .pendok
.penddef:   ld a,4
            ld (m_pendl),a
            ld hl,m_bassv
            ld (m_pendptr),hl
.pendok:    xor a
            ld (m_pendon),a
            ld (m_pendi),a
            ret

music_tick:
            ld a,(m_cnt)
            dec a
            jr nz,.nr
            call m_row
            ld a,(MUSIC+10)
            and 7Fh                ; bit7 = pendánt-jelző, nem tempó
.nr:        ld (m_cnt),a
            ; a dallam burkolója és arpeggiója mindig halad
            ld hl,(m_env)
            ld c,(hl)
            inc hl
            ld a,(hl)
            cp 0FFh
            jr z,.keep
            ld (m_env),hl
.keep:      ld hl,(m_arp)
            ld a,(hl)
            cp 80h
            jr nz,.a1
            ld hl,(m_arps)
            ld a,(hl)
.a1:        inc hl
            ld (m_arp),hl
            ld b,a                  ; B = arpeggio-eltolás
            ; dob?
            ld hl,(m_drum)
            ld a,h
            or l
            jr z,.pend
            ld a,(hl)
            cp 0FFh
            jr z,.dend
            ld b,a                  ; hangerő
            inc hl
            ld e,(hl)
            inc hl
            ld d,(hl)
            inc hl
            ld (m_drum),hl
            ld a,d
            inc a
            jr nz,.out
            push bc
            call rand               ; zaj: véletlen közepes hang
            pop bc
            ld e,a                  ; PITCH 0E00h..0EFFh: kb. 380..760 Hz
            ld d,0Eh
            jr .out
.dend:      ld hl,0
            ld (m_drum),hl
.pend:      ld a,(m_pendon)         ; a pendánt a dob és a dallam közt szól
            or a
            jr z,.mel
            ld a,(m_pendi)
            ld e,a
            ld a,(m_pendl)
            cp e
            jr z,.pendoff
            jr c,.pendoff
            ld a,e
            inc a
            ld (m_pendi),a
            ld l,e
            ld h,0
            ld de,(m_pendptr)
            add hl,de
            ld b,(hl)               ; B = hangerő a pendánt-listából
            ld de,(m_bpitch)        ; DE = PITCH
            jp .out
.pendoff:   xor a
            ld (m_pendon),a
.mel:       ld a,(m_note)
            or a
            jr nz,.on
            ld b,a
            jr .out
.on:        add a,b
            ld l,a
            ld h,0
            add hl,hl
            ld de,(m_notetab)
            add hl,de
            ld e,(hl)
            inc hl
            ld d,(hl)
            ld b,c                  ; B = hangerő a burkolóból
.out:       ; B = hangerő (0..15), DE = PITCH
            ld a,(V_MFADE)
            ld c,a
            ld a,b
            sub c
            jr nc,.v
            xor a
.v:         ld (V_AMP),a
            add a,a
            add a,a
            ld b,a
            ld a,(V_P06)
            or b
            out (6),a
            ld a,e
            out (4),a
            ld a,d
            and 0Fh
            or 10h
            out (5),a
            ret

m_row:      ld hl,(V_ROW)
            inc hl
            ld (V_ROW),hl
            ld a,(m_wait)
            or a
            jr z,.parse
            dec a
            ld (m_wait),a
            ret
.parse:     ld hl,(m_pat)
.nx:        ld a,(hl)
            inc hl
            cp 0FFh
            jr nz,.n1
            ld de,(m_ord)           ; következő minta
            ld a,(de)
            inc de
            cp 0FFh
            jr nz,.o1
            ld a,1
            ld (V_SONGEND),a        ; the order list ended: the demo restarts
            ld de,(MUSIC+11)        ; ismétlés
            ld a,(de)
            inc de
.o1:        ld (m_ord),de
            add a,a
            ld l,a
            ld h,0
            ld de,(m_pattab)
            add hl,de
            ld a,(hl)
            inc hl
            ld h,(hl)
            ld l,a
            jp .nx
.n1:        cp 0C0h
            jr c,.n2
            cp 0D0h
            jr c,.drum
            ld a,(hl)               ; basszus: D0, hang
            inc hl
            push hl
            add a,a
            ld l,a
            ld h,0
            ld de,(m_notetab)
            add hl,de
            ld e,(hl)
            inc hl
            ld d,(hl)               ; DE = PITCH
            ld (m_bpitch),de        ; a pendánt ezen a hangon szól
            xor a
            ld (m_pendi),a
            inc a
            ld (m_pendon),a
            pop hl
            jp .nx
.drum:      push hl                 ; dob
            and 0Fh
            ld hl,V_BEAT
            jr z,.d0
            ld hl,V_SNARE
            cp 1
            jr nz,.d1
.d0:        inc (hl)
.d1:        add a,a
            ld l,a
            ld h,0
            ld de,(m_drumtab)
            add hl,de
            ld a,(hl)
            inc hl
            ld h,(hl)
            ld l,a
            ld (m_drum),hl
            pop hl
            jp .nx
.n2:        cp 80h
            jr c,.n3
            sub 80h                 ; üres sorok
            ld (m_wait),a
            ld (m_pat),hl
            ret
.n3:        cp 60h
            jr c,.n4
            push hl                 ; hangszer
            sub 60h
            add a,a
            add a,a
            ld l,a
            ld h,0
            ld de,(m_instab)
            add hl,de
            ld e,(hl)
            inc hl
            ld d,(hl)
            inc hl
            ld (m_envs),de
            ld e,(hl)
            inc hl
            ld d,(hl)
            ld (m_arps),de
            pop hl
            jp .nx
.n4:        ld (m_note),a           ; hang (0 = ki)
            ld de,(m_envs)
            ld (m_env),de
            ld de,(m_arps)
            ld (m_arp),de
            ld (m_pat),hl
            ret

m_endmark:  db 0FFh
m_bassv:    db 15,13,11,8          ; a beépített pendánt-görbe (4 kocka)
m_bpitch:   dw 0                   ; a pendánt hangja (PITCH)
m_pendon:   db 0                   ; 1: pendánt szól (elnyomja a dallamot)
m_pendi:    db 0                   ; a pendánt-lista mutatója
m_pendl:    db 4                   ; a pendánt hossza kockákban
m_pendptr:  dw m_bassv             ; a pendánt hangerő-listája
m_silent:   db 0,0FFh
m_noarp:    db 0,80h
m_cnt:      db 0
m_wait:     db 0
m_note:     db 0
m_pat:      dw 0
m_ord:      dw 0
m_env:      dw 0
m_envs:     dw 0
m_arp:      dw 0
m_arps:     dw 0

; ---- variables used by the player (demo 2 VARS equivalents) ---------------
V_P06       db 0
V_BEAT      db 0
V_SNARE     db 0
V_MFADE     db 0
V_AMP       db 0
V_ROW       dw 0
V_SONGEND   db 0                        ; 1 = the order list has just ended

; ---- xorshift16 random for the snare noise --------------------------------
rand:       ld hl,(.seed)
            ld a,h
            rra
            ld a,l
            rra
            xor h
            ld h,a
            ld a,l
            rra
            ld a,h
            rra
            xor l
            ld l,a
            xor h
            ld h,a
            ld (.seed),hl
            ret
.seed:      dw $ACE1
m_drum:     dw 0
m_pattab:   dw 0
m_instab:   dw 0
m_notetab:  dw 0
m_drumtab:  dw 0

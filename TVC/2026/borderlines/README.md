# 6845 BORDER (BORDERLINES) – TVC keret-raszter tech demo

[🇬🇧 English summary](#english-summary)

Videoton TVC **normál 64k** demó, 8 scene-nel, **100% Z80 assembly**. Az alapötlet:
a 6845 CRTC-t úgy állítjuk be, hogy **gyakorlatilag ne legyen látható kép** – az
egész képernyő keret –, mégis legyen megszakítás és frame-szinkron; a keret
színportjára (`$00`) írt, **ciklusra pontos** ciklusokkal pedig teljes szélességű
raszter-effekteket rajzolunk a borderre.

- **7 × 15 s** border-scene (0..6) + **outro** (~41 s), összesen ~2,5 perc
- Színek: 16 szín (GRAPHICS 16) a border-scene-ekben, 4 szín (GRAPHICS 4) az outro szövegén
- Zene: 50 Hz-es, 1 csatornás lejátszó (`music_tvc.inc`, a ZOOMSCROLL lejátszója) + `techno.bin`
- Frame-szinkron: a 6845 **cursor kimenete** (mint a többi TVC demóban)
- A demo a végén fekete képernyőn megáll – újraindítás csak reset után

---

## Szerkezet

```
borderlines/
├── README.md
├── build.py                 sjasmplus -> Intel HEX -> TVC CAS build (devtool-lal nem fordítható)
├── borderlines.dt80asm      a teljes demó (sjasmplus szintaxis, 103 KB)
├── techno.bin               zenei adat ($2300)
├── music_tvc.inc            az 50 Hz-es zenelejátszó ($3000)
├── font.bin                 5x7-es pixel font, 96 x 8 bájt (outro szöveg)
├── border.bin               border színminta, 256 bájt, soronként 1 szín
├── title_pic.zx7            scene 0 címkép (G16 128x240, ZX7, nyers stream)
├── lines.bin                scene 2 vonaltáblák (20 x 120 x 3 bájt)
├── lcol.bin                 scene 2 színek (20 x 256 bájt)
├── pads.bin                 fázis-pad tábla (64 bájt, $7900)
├── vbitmap.bin              scene 3 chunky border bitmap (32 sor x 8 oszlop)
├── r2wave.bin               scene 4/6 CRTC R2 hullámtábla (256 bájt)
├── borderfx.bin             scene 4 border-minta a fekete sorok nélkül
└── build/
    └── BORDERLINES.CAS      kész kazetta-image (26 273 bájt)
```

> A `.bin` / `.inc` / `.zx7` fájlok a forrás **include-jai** (`incbin` / `include`
> a `.dt80asm`-ből), ezért a forrással egy mappában vannak.

---

## A trükk

A 6845 CRTC **`R1` = horizontal displayed** regisztere adja meg, hány karakter
széles a kijelzett terület; azon kívül a TVC a `$00` portra írt keretszínt adja
ki. A border-scene-ek beállítása (`CRTC_BORD_TAB`):

| reg | érték | szerep |
|---|---|---|
| R0 | 99 | soronkénti karakterek száma (100) |
| **R1** | **1** | kijelzett karakterek: 1 (fekete) karakter |
| R2 | 75 | HSYNC pozíció (`R2_POS`; a scene 4/6 ezt írja soronként) |
| R3 | 50 | sync szélesség |
| R4 | 77 | teljes karaktersorok: 78 (312 TV-sor) |
| R5 | 2 | vertical total adjust → 314 TV-sor / frame (62 800 T) |
| R6 | 60 | kijelzett karaktersorok (240 sor) |
| R7 | 66 | VSYNC pozíció |
| R9 | 3 | 4 TV-sor / karaktersor |
| R10/R11 | 0 | a kurzor a karaktersor 1. TV-során |
| R12/R13 | 0 | kezdőcím (a videó RAM első bájtja = fekete) |
| R14/R15 | 0 | kurzor-cella = kezdőcím + 0. karaktersor |

Így a kijelzés **1 karakter széles** (a sor többi része és a blanking border), és
mivel a 6845 `R1 = 1` mellett a memóriacím-számlálót (MA) **karaktersoronként
1-gyel** lépteti, karaktersoronként 1 karakter, összesen 60 bájt látszana a videó
RAM elejéből – ezért a `CLR_WIN` az első 60 bájtot feketére állítja.

A **megszakítás forrása** a 6845 **cursor kimenete**, és ehhez kell a kijelzési
idő: a 6845 csak a kijelzés alatt tudja összehasonlítani a MA-t a kurzor-cellával
(`R14/R15 = 0`). `R1 = 1` mellett ez a 0. karaktersorban (`MA = 0`) egyezik, tehát
**frame-enként 1 cursor impulzus** jön, a frame legelején.

A megszakításkezelő (`IRQ_BORDER`) azonnal **`R1 = 0`**-ra állítja a videó-ablakot
– a látható „1 karakter" is eltűnik, a frame többi része tiszta border –, a
rajzolás végén, a vblankban a ciklus állítja vissza **`R1 = 1`**-re. Ez utóbbi
azért kell, mert különben a következő frame 0. sorában nem lenne kijelzés, nem
lenne MA–kurzor összehasonlítás, és nem jönne megszakítás.

**`R1 = 0`** (teljesen kikapcsolt videó-ablak) önmagában nem használható: nincs
kijelzési idő, a 6845 nem ad cursor impulzust → **nincs megszakítás**, nincs
frame-szinkron. (A forrásban: `R1_CHARS equ 1 ; 0 = no video window, 1 = 1 char
window / R1 = 0 has NO cursor interrupt, keep 1`.)

A border színportjára (`$00`) író ciklus ezután **soronként 1 színt** ír a teljes
sor szélességére (a kijelzésen kívüli terület is ezt a színt kapja, nincs
vízszintes törés):

- a ciklustörzs pontosan **200 T** = 1 PAL scanline,
- frame-enként **240 sort** rajzol (a látható terület), utána feketét ír a portra,
  így a zene lejátszása a vblankban nem villogtatja a keretet.

### A stabil fázis (fázis-pad)

A `HALT`-ból ébredés a Z80 saját M1-rácsának következő határán történik, ezért a
frame-en belüli időzítés csak akkor stabil, ha a **frame-loop hossza minden
frame-ben ugyanaz a maradék (2 mod 4) T**. A zenei tick hossza viszont tickenként
változik (449..1095 T), ezért a scene-ek végén egy **pad mechanizmus**
kompenzál: `PAD_TAB` (`pads.bin`, 64 bájt, `$7900`, a zenei hosszok maradékai 64
tick után ismétlődnek) + 4 stub (10/16/17/23 T) + `ph_tick` számláló. A `pads.bin`
tábla a pontos frame-hosszakra van mérve: **a `music_tvc.inc`-hez nem szabad
hozzányúlni**, minden extra utasítás jobbra-balra remegtetné a border-scene-eket.

---

## Scene-ek

| # | Effekt | Tábla |
|---|---|---|
| 0 | **kép + VU border**: teljes 240 soros G16 címkép (ZX7 → videó RAM), mögötte 3 sávos VU (dob / basszus / melódia) a border színeiben | `title_pic.zx7`, `VU_COLS` |
| 1 | **raszter csíkok**: border.bin 256 bájt, soronként 1 szín, 4 soros ditherrel 16 árnyalat, a minta `phase`-e 64 frame-es szinusz ciklusban lépdel (1,28 s) | `border.bin` |
| 2 | **forgó vonal**: vízszintesből függőlegesbe dőlő színes vonal, 400 T / test, 20 dőlésszög, 10 frame / lépés (ping-pong) | `lines.bin`, `lcol.bin` |
| 3 | **chunky border bitmap**: 8 szegmens soronként, 22 T / szegmens, frame-enként 1 sorral felfelé csúszik | `vbitmap.bin` |
| 4 | **R2 nyírás a képen**: soronként írt CRTC R2 (75 ± 3 karakter) → a kép hullámzik (R2 karakter-felbontású, ez a hardver határa) | `r2wave.bin`, `borderfx.bin` |
| 5 | **függőleges csíkok**: 8 csík, 22 T (11 karakter) egyenként, R2-vel ±2 karakteres lengés | `r2wave.bin` |
| 6 | **függőleges csíkok + R2 ripple**: 7 csík, a soronkénti R2 írás miatt a csíkok hullámzanak, a hullám frame-enként 1 sorral vándorol | `r2wave.bin` |
| 7 | **outro**: pixeles hardveres scrollozás (R5 + R12/R13), G4 256×240, 20 szövegsor, 2 oldal (fő szöveg + greetings), kézzel rajzolt 5×7-es font, a végén a zene elhalkul | `font.bin`, `TEXT_DATA`, `GREET_TAB` |

Az outro **hardveres pixelscrollja**: a 6845 kezdőcíme (R12/R13) csak egész
karaktersort (4 TV-sort) lép, az **R5** (vertical total adjust, alapból 2) viszont
1 TV-sorral mozgatja az egész képet. Egy karaktersor 4 frame: `R5 = 1`, `R5 = 0`,
`R5 = 3` (+ kezdőcím-lépés), `R5 = 2` → a szemnek pontosan 1 pixelsor / frame.
A szöveg „gyűrűben" folyik: az a karaktersor, amelyik épp kilépett a kép tetején,
kapja a következő szövegsort.

---

## Build

A forrás **sjasmplus** szintaxisú (makrók, `org`-gal fix címre tett táblák), ezért
a TVC Developer Tool-lal **nem** fordítható – a `build.py` indítja a sjasmplus-t,
az Intel HEX kimenetből kivágja a payloadot és TVC CAS-t készít (128 bájt UPM
fejléc + 16 bájt program fejléc + payload, autorun):

```
py -3.13 build.py [--keep] [--sjasm PATH]
```

- `--sjasm PATH`: a sjasmplus.exe helye. Alapból a `build.py` a projektmappában,
  majd a szomszédos 2026-os projektek `toolchain/` mappáiban keresi (ebben a
  repóban a `TVC/2026/plasmoid3d/toolchain/sjasmplus-1.24.0.win/sjasmplus.exe`
  van meg, ezzel a build byte-azonos a kiadott CAS-szal).
- `--keep`: megtartja a `build/` alatti `.hex` / `.sym` / `.lst` fájlokat.

Eredmény: payload **26 129 bájt** (`$19EF`–`$7FFF`), `build/BORDERLINES.CAS`
**26 273 bájt**.

A program a szokásos TVC formátum: `org 6639`, BASIC header a fájl elején
(ugyanaz a header, mint a ZOOMSCROLL forrásában), a CAS autorun jelzésű.

---

## Futtatás

1. Töltsd be a `build/BORDERLINES.CAS`-t az Ep128web emulátorba **normál TVC 64k**
   módban (vagy írd ki magnóra). A program autorun jelzésű, betöltés után magától indul.
2. A scene-ek 15 mp-enként váltanak (0 → 1 → … → 6 → 7).
3. Az outro (2. oldal: greetings) után a zene elhalkul, a demo fekete képernyőn
   megáll. Reset kell az újraindításhoz.

---

## Memóriatérkép (lapozás: `$90` = U0, U1, VID, U3)

| Cím | Tartalom |
|---|---|
| `$19EF`–`$22FF` | BASIC header + program (U0) |
| `$2300`–`$2703` | `techno.bin` (zenei adat, U0) |
| `$2800`–`$28FF` | `VU_LINE` – scene 0 VU soronkénti bordere (U0) |
| `$3000`–`$3AFF` | `music_tvc.inc` – zenelejátszó (U0) |
| `$3B00`–`$3DFF` | `font.bin` – 96 x 8 bájtos 5x7 font |
| `$3E00`–`$3F60` | `TEXT_DATA` (outro szöveg), `$3F61` `GREET_TAB` (greetings oldal) |
| `$4000`–`$40FF` | `border.bin` (U1) |
| `$4100`–`$410F` | `EXIT_ROM` – ROM belépő (`rst $30`: `C = 1`, VMODE 4) |
| `$4110`–`$5D2F` | `lines.bin` – scene 2 táblák (U1) |
| `$5E00`–`$67FF` | `lcol.bin` – scene 2 színek (U1) |
| `$6800`–`$7865` | `title_pic.zx7` (U1) |
| `$7900`–`$793F` | `pads.bin` – fázis-pad tábla (U1) |
| `$7D00`–`$7DFF` | `vbitmap.bin` – scene 3 bitmap (U1) |
| `$7E00`–`$7EFF` | `r2wave.bin` – scene 4/6 R2 tábla (U1) |
| `$7F00`–`$7FFF` | `borderfx.bin` – scene 4 border (U1) |
| `$8000`–`$BBFF` | videó RAM: scene 0 címkép (15 360 bájt) |
| `$C000`–`$FBFF` | `TEXTBUF` – kirajzolt outro szöveg (U3) |
| `$FC00`–`$FCFF` | `ZEROBUF` – 256 nulla bájt |
| `$FF00` | stack |

---

## Licenc

A forráskód közkincs (public domain) a repository gyökerében lévő
[The Unlicense](../../../../LICENSE) szerint – bármire szabadon felhasználható.

---

## English summary

**6845 BORDER (BORDERLINES)** is a tech demo for the standard 64K Videoton TV
Computer (100% Z80 assembly, 8 scenes) that draws full raster effects **onto the
border**: the display window is only one character wide (`R1 = 1`, `R6 = 60`
character rows, `R9 = 3` → 240 lines, syncs unchanged), the only video bytes it
could show (60, one per character row) are black, the rest of the screen is
border. The frame interrupt is the 6845 cursor output: it only fires while the
display period allows the 6845 to compare MA with the cursor cell (`R1 = 0` gives
no interrupt at all). The interrupt handler therefore sets `R1 = 0` right away
(no video window for the rest of the frame) and the frame loop restores `R1 = 1`
in the vblank, so the one-character window only lives in row 0. The border colour
port (`$00`) is written by cycle-exact loops, one colour per scanline (200 T loop
body), giving full-width raster bars.

Scenes (15 s each, then the outro):

0. title picture (GRAPHICS 16, ZX7) with a 3-band VU meter behind it in the border,
1. raster bars (`border.bin`, 4-line dither, sinusoidal phase, 1.28 s cycle),
2. rotating line (20 tilt steps, 400 T per body),
3. chunky border bitmap (8 segments per scanline),
4. per-scanline CRTC R2 shear on the picture (a "wavy" picture),
5. eight vertical colour bars with an R2 sway,
6. seven bars with the per-line R2 ripple,
7. outro: hardware pixel scroll (R5 + R12/R13) of a 256×240 GRAPHICS 4 text page
   (hand-drawn 5×7 font, two pages: main text + greetings), music fades out.

A "phase pad" table (`pads.bin`) keeps the frame loop at a constant 2 mod 4 T
remainder so the `HALT` wake-up phase never drifts (otherwise the whole raster
would jump by one character).

The source is sjasmplus syntax, so it is **not** buildable with the TVC Developer
Tool: run `py -3.13 build.py` (sjasmplus → Intel HEX → TVC CAS).
`build/BORDERLINES.CAS` (26 273 bytes) is the ready-to-run cassette image, payload
`$19EF`–`$7FFF` (26 129 bytes); it autoruns in the Ep128web emulator (TVC 64K).

Source code is public domain under The Unlicense.

Author: Fast&Force – Béla Szalontai

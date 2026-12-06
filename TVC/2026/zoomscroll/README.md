# ZOOMSCROLL – TVC függőleges zoom + szinusz scroll (POC)

[🇬🇧 English summary](#english-summary)

Videoton TVC **normál 64k** (egy videólap) demó: egy 50 soros, függőlegesen illeszkedő
minta lassú, szinuszos függőleges scrollja és finom zoomja, **50 képkocka/másodperccel**,
**TV-soronkénti (1 pixel) pontossággal**.

- Grafika: **GRAPHICS 16** (16 szín, 2 pixel/bájt, 64 bájt/sor), 128×240, a színek a
  pixeladatokban vannak (nincs paletta)
- Zoom: kb. **1,1× … 7,8×** függőleges szinusz (10,24 s periódus)
- Scroll: a zoomhoz igazított alapsebesség + ±3 sor szinusz
- **Horizontális hullám**: a CRTC **R2** (HSYNC pozíció) regiszterét a linebank ciklus
  soronként írja egy 256 bájtos szinusz-táblából (`HS`) → a kép jobbra-balra hullámzik
  („zászló” effekt)
- Zene: 50 Hz-es, egy csatornás lejátszó (arpeggio + basszus + dob), a linebank mellett
  is elfér

---

## Szerkezet

```
zoomscroll/
├── README.md
├── src/                        minden, ami a fordításhoz kell
│   ├── zoomscroll.dt80asm      a teljes demó (BASIC header + linebank motor + effekt)
│   ├── lbstage.inc             linebank szinkron késleltetések (staging)
│   ├── lbwait.inc              linebank szinkron késleltetések (wait)
│   ├── music.inc               a demo 2 zenelejátszója (50 Hz, $3000-on)
│   ├── music.bin               a zene adatai ($2100-on)
│   ├── sintab.bin              256 pontos, előjeles szinusztábla
│   ├── tex.bin                 3200 bájtos minta: 50 sor × 64 bájt (G16)
│   └── title.zx7               a címképernyő ZX7-tömörítve (15 360 bájt → 128×240 G16)
└── build/
    └── ZOOMSCROLL.CAS          kész, futtatható kazetta-image
```

> A `src/` mappa szándékosan egyben tartja a forrást és az `include` / `incbin` fájlokat,
> így a TVC Developer Tool a `.dt80asm` mellett gond nélkül feloldja őket.

---

## Build

A program **BASIC header**es, sima dt80asm forrás (`org 6639`), ezért **nem kell külön
build script és sjasmplus** – a TVC Developer Tool-lal fordítható:

1. Nyisd meg a Developer Toolban a `src/zoomscroll.dt80asm`-t.
2. `F5` (build) → `ZOOMSCROLL.CAS`.

A payload **$19EF–$5697** (15 529 bájt), a kész CAS **15 673 bájt**.

Memóriatérkép (lapozás `$90` = U0, U1, VID, U3):

| Cím | Tartalom |
|---|---|
| `$19EF–$1E38` | BASIC header + program + változók (U0) |
| `$2000–$20FF` | előjeles szinusztábla (U0) |
| `$2100–$253D` | tömörített zenei adat (U0) |
| `$3000–$3FFF` | zenelejátszó kód + változók (U0) |
| `$4000–$4C7F` | a minta (U1), a `LOAD_TEXTURE` tölti a videólapra |
| `$4C80–$4D8F` | ZX7 kicsomagoló (U1) |
| `$4D90–$5697` | tömörített címkép (U1) |

---

## Futtatás

1. A `build/ZOOMSCROLL.CAS`-t húzd be az Ep128web emulátorba **normál TVC 64k** módban,
   vagy írd ki magnóra. A kazetta-betöltés az emulátorban ~15–20 mp.
2. Betöltés után automatikusan indul:
   - a **TVC JÁTÉKFEJLESZTŐ VERSENY** címkép felülről lefelé kirajzolódik (ZX7
     kicsomagolás közvetlenül a videólapra), közben folyamatosan szól a zene,
   - **13,5 mp** zene után a kép letörlődik és bejön a **zoomscroll effekt**, ami
     végtelenségig fut.
3. **ESC** – visszatérés a BASIC-be (a mentett rendszer IM1 vektor, a BASIC verem és a
   normál 240 soros CRTC helyreállításával, `GRAPHICS 4` módban).

---

## Hogyan működik

A program a **„linebank”** technikát használja:

1. A 6845 CRTC-t `R9 = 0`, `R4 = 0` módba állítja, így egy karaktersor = egy TV-sor.
2. A látható 236 sor mindegyikéhez külön kezdőcímet (R12/R13) ír a sorvisszafutásban.
3. A soronkénti, pontosan **200 T**-states ciklus a CRTC kurzorjelére (`$59` port b4)
   szinkronizál, ezért nem csúszik el a kép.
4. A `tex.bin` 3200 bájtja 50 sor × 64 bájt; indításkor a `LOAD_TEXTURE` soronként a
   256 bájtos blokk első 64 bájtjára tölti (`$8000 + T*256`), a videólapot előbb `$03`-mal
   feltöltve (bit-interleaved G16 fekete).
5. Minden képkocka függőleges visszafutásában újraszámolja az `LT` táblát:
   `T(y) = (acc + y*step) >> 8`, **modulo 50** tartva; a `THI/TLO` táblák 0..255 bármely
   értékét `(v mod 50)*64`-re képzik, így a minta varratmentesen ismétlődik, és a 16 bites
   számláló sem fut túl.
6. A vonalankénti ciklus a következő sor kezdőcímét (R12/R13) **és** a vízszintes
   eltolást (R2) is kiírja – utóbbi adja a „zászló” hullámzást.

Miért **50 soros** a minta: `R9 = 0` mellett egy videólapban 64 különböző TV-sor
címezhető (minden 256 bájtos blokk első 64 bájtja). A linebank nagy képkockája a
`$50..$63` sorokat használja (ezek nullák → fekete keret), ezért a látható képnek csak a
0..49 sorok maradnak. Teljes képernyős, egyedi sorokkal mozgó képhez **64k+ gép (négy
videólap)** kellene – ez a változat szándékosan a normál 64k gépekhez készült.

---

## Zene

A `music.inc` a demo 2 **50 Hz-es** lejátszója (nem a Plasmoid 8491 Hz-es SID lejátszója),
ezért elfér a linebank mellett: a `music_tick` a CRTC IT-ből, a szabad ~3000 T/frame-ben
fut. Két szólam: **dob + basszus** (ritmus) és **arpeggio/dallam**. A `music.bin`
1 103 bájt.

---

## Fájlok

| Fájl | Szerep |
|---|---|
| `src/zoomscroll.dt80asm` | a teljes POC (BASIC header + linebank motor + effekt) |
| `src/lbstage.inc`, `src/lbwait.inc` | a linebank szinkron pontos késleltetései |
| `src/music.inc` | a demo 2 zenelejátszója (50 Hz, `$3000`) |
| `src/music.bin` | a zene adatai (`$2100`) |
| `src/sintab.bin` | 256 pontos előjeles szinusztábla |
| `src/tex.bin` | 50 sor × 64 bájtos G16 minta |
| `src/title.zx7` | a címkép ZX7-tömörítve |
| `build/ZOOMSCROLL.CAS` | a futtatható kazetta-image (15 673 bájt) |

---

## Licenc

A forráskód közkincs (public domain) a repository gyökerében lévő
[The Unlicense](../../../../LICENSE) szerint – bármire szabadon felhasználható.

---

## English summary

**ZOOMSCROLL** is a proof-of-concept demo for the standard 64K Videoton TV Computer that
performs a deep vertical zoom (1.1×–7.8×) plus a sinusoidal scroll on a seamless 50-line
GRAPHICS 16 tile, with **per-scanline (1 pixel) accuracy**, at 50 frames per second.

- Uses the KKS2003 "linebank" technique: the 6845 CRTC runs with `R9 = 0` / `R4 = 0`, so
  one character row equals one TV line; R12/R13 are rewritten during every horizontal
  retrace by a cycle-counted 200 T loop, and R2 is written per line for the horizontal
  wave.
- `src/` holds everything the assembler needs (source, `.inc` files, binaries), so the
  TVC Developer Tool can assemble it as-is (F5) – no build script or sjasmplus required.
- `build/ZOOMSCROLL.CAS` is the ready-to-run cassette image (15 673 bytes, payload
  `$19EF–$5697`).
- Run it in the Ep128web emulator in plain TVC 64K mode; the title picture builds up while
  the music plays, then after 13.5 s the zoomscroll effect starts and runs forever. ESC
  returns to BASIC.

Source code is public domain under The Unlicense.

Author: Fast&Force – Béla Szalontai

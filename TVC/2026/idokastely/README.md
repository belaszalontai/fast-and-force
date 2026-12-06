# Időkastély – TVC kalandjáték (forrás + build)

[🇬🇧 English summary](#english-summary)

Szöveges-grafikus, **4 színű kalandjáték** Videoton TVC-re, **100% Z80 assemblyben**
(GRAPHICS 4, 256×240, paletta: fekete, fehér, sötétvörös, szürke). 2026, Fast&Force.

A játék egy **`.CAS` fájlokból álló lemezről** fut: minden kép és minden zene külön CAS
fájl, a program menet közben tölti be őket.

---

## Szerkezet

```
idokastely/
├── README.md
├── src/                          minden, ami a fordításhoz kell
│   ├── idokastely.dt80asm         a program (~120 KB forrás)
│   ├── info.inc                   információs képernyő szövege (generált)
│   ├── intro.inc                  intro szövegek (generált)
│   ├── asset_sizes.inc            a payloadok hossza (generált)
│   ├── font.bin                   betűkészlet
│   ├── charmap.bin                karaktertérkép
│   └── logo.zx7                   intro logó (ZX7)
├── assets/                       33 előre legenerált payload
│   ├── title.bin, end.bin, gover.bin, s00.bin
│   ├── p01.bin … p16.bin         16 jelenet (kép + szöveg + válaszüzenetek)
│   └── m01.bin … m91.bin         13 zene (SID → M64, 50 Hz)
├── build/
│   └── IDOKASTELY.DSK            kész 360K FAT12 lemezkép
└── toolchain/
    ├── build.py                  dt80asm → sjasmplus → CAS → DSK
    ├── build.cmd                 build indító (py -3.13)
    └── sjasmplus-1.24.0.win/
        └── sjasmplus.exe          assembler (külső eszköz, saját licenc)
```

---

## Build

Követelmény: **Python 3.13** (`py -3.13` vagy `python` a PATH-ban) és Windows.

```
toolchain\build.cmd
```

vagy közvetlenül:

```
py -3.13 toolchain\build.py
```

A `toolchain\build.py` a dt80asm szintaxist SJASMPlus-ra alakítja (címkék, TVC
karakterkészlet, hosszú `db` sorok), lefuttatja az assemblert, majd a HEX-ből nyers
binárist, abból `.CAS`-t (144 bájtos UPM + program fejléc) készít, végül az összes CAS
fájlt egy 360K FAT12 (VT-DOS) lemezképbe teszi.

Csak a program újraépítése (lemez nélkül):

```
py -3.13 toolchain\build.py --keep --only idokastely
```

### Kimenet (`build/`)

| Fájl | Tartalom |
|------|----------|
| `IDOKAST.CAS` | a program (BASIC header, `org 6639`, indulás `USR 6659`) |
| `P01.CAS … P16.CAS` | 16 jelenet képe + szövegblokk + 4 válaszüzenet |
| `TITLE.CAS`, `END.CAS`, `GOVER.CAS` | címkép, zárókép és game over kép |
| `S00.CAS` | kezdő kép |
| `M01.CAS … M91.CAS` | 13 SID zene (m64, 50 Hz, Exomizer tömörítve) |
| `IDOKASTELY.DSK` | 360K lemezkép a teljes játékkal (ez van verziókezelve) |

> A `.CAS` fájlok és a `build/raw/` köztes kimenetek – a `.gitignore` kizárja őket.

### Az assetekről

A `assets/*.bin` payloadok **előre legenerálva** vannak (képek TVC formátumra, SID zenék
M64-re konvertálva). Az eredeti projektben ezt a `work/make_assets.py` végzi (képek +
SID→M64 konverzió, külső zenei forrásokból), ami **nem része ennek a csomagnak** – ezért a
`build.cmd` csak az assembler lépést futtatja. A `src/info.inc`, `src/intro.inc` és
`src/asset_sizes.inc` szintén generált: a payloadokhoz tartoznak, kézzel nem kell
szerkeszteni.

---

## Futtatás

1. Töltsd be a `build/IDOKASTELY.DSK`-t a TVC emulátorba (vagy írd ki floppyra / SD-re).
2. Indítsd a `IDOKAST.CAS`-t (autorun, BASIC-ból `LOAD"IDOKAST"` ill. `USR 6659`).

---

## Irányítás

| Billentyű | Funkció |
|-----------|---------|
| `1` … `4` | a kép alján látható válasz kiválasztása |
| `SPACE` | üzenet továbbítása (minden üzenet megvárja a SPACE-t) |
| bármelyik gomb | címlap indítása, játék vége után vissza a címre |

A címképernyőn bármelyik gombra előbb az **információs képernyő** jön be (játék neve,
copyright, a felhasznált SID zenék szerzői és dátuma) – a főcímzene közben tovább szól –,
újabb gombra indul a játék.

---

## A játék menete

A kastély **8 helyszíne kétszer** szerepel: egyszer a romos jelenben, egyszer a régi
múltban. A két kort az **amulett** köti össze: a „HASZNÁLOD AZ AMULETTET" válasz mindig a
másik kor ugyanazon helyére visz. A cél: megtalálni a tárgyakat, és a múltban tett
dolgokkal megnyitni a jelent. A kalandra mindőssze négy perced van!

---

## Zene

A zene a TVC M64 formátumú SID-lejátszójának módosított változata (by Geco); a zenék 20 ms-os
videó-interruptból szólalnak meg, a program `SID_POLL`-lal tölti be a következő dallamot.
A TVC256k++ kártyán a program a hardveres **vSID**-ot is felismeri és használja
(`CARD_DETECT` → `SID_CARD` / `SID_IOBASE`), kártya nélkül szoftveresen szól.

A felhasznált SID szerzemények (a játék információs képernyőjén is szerepelnek):

| Dal | Év | Szerző |
|---|---|---|
| HARDCASTLE | 1987 | N. Baldwin |
| CASTLE | 1991 | S. Hartwig |
| KNIGHTS | 1991 | H. Klink |
| HORROR MIX | 1994 | A. Rotzsch |
| HORROR | 1998 | A. Fisher |
| CASTLEFREAK | 2003 | R. Engmann |
| OLD CASTLE | 2005 | R. Kazimierski |
| DARKSTONE | 2012 | S. Diemer |
| C.MASTER V12 | 2017 | Marcello |
| VAMPIRE KILL | 2017 | Y. Gotenks |
| DARK CASTLE | 2022 | Shogoon |
| TWA INTRO | 2022 | N. Quintana |
| CASTLE | 2024 | Syndrom & Xiny |

---

## Licenc

A **forráskód** közkincs (public domain) a repository gyökerében lévő
[The Unlicense](../../../../LICENSE) szerint – bármire szabadon felhasználható.

A **zenei anyagok** (a SID zenékből konvertált `M*.CAS` payloadok, illetve az
`assets/m*.bin` fájlok) **szerzői jogai a zenék szerzőit illetik**, nem a kód szerzőjét –
a közkincs felajánlás ezekre nem terjed ki, felhasználásukhoz az eredeti zeneszerző
engedélye szükséges.

A `toolchain/sjasmplus-1.24.0.win/sjasmplus.exe` külső eszköz (SJASMPlus 1.24.0,
<https://github.com/z00m128/sjasmplus>), a saját licencével.

---

## English summary

**Időkastély** ("Time Castle") is a text-and-graphics, 4-colour adventure game for the
Videoton TV Computer, written in 100% Z80 assembly (GRAPHICS 4, 256×240, palette: black,
white, dark red, grey), released in 2026 by Fast&Force.

- The castle has 8 locations, each present twice: in the ruined present and in the old
  past. An **amulet** switches between the two eras; objects found in one era open the way
  in the other.
- The game runs from a **disk of CAS files**: every picture and every tune is a separate
  CAS file that the program loads on the fly.
- `src/` – the `.dt80asm` source plus its includes and small binaries.
- `assets/` – the 33 pre-generated payloads (16 scenes, title/end/game-over/start
  pictures, 13 SID tunes).
- `toolchain/` – `build.py` (dt80asm → sjasmplus → CAS → 360K FAT12 DSK) and SJASMPlus.
- `build/IDOKASTELY.DSK` – ready 360K VT-DOS disk image with the whole game.

Build (Windows, Python 3.13): `toolchain\build.cmd`, then boot the DSK and start
`IDOKAST.CAS` (autorun).

Controls: `1`–`4` select an answer, `SPACE` advances messages, any key starts the game
from the title screen.

The **source code** is public domain under The Unlicense. The **music** (SID tunes
converted to M64) remains the copyright of the original composers – see the credits table
above.

Author: Fast&Force – Béla Szalontai

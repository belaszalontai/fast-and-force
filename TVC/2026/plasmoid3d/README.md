# PLASMOID 3D – TVC játék (forrás + build)

[🇬🇧 English summary](#english-summary)

**PLASMOID 3D** – real-time raycast renderelésű akciójáték a **Videoton TV Computer**re
(64K / 64K+), 2026, Fast&Force. A teljes Z80 assembly forrás, a build script és a kész
lemezkép ebben a mappában található.

A játék három egymásra épülő etapból áll (űrcsata → felszíni harc → menekülés a bolygóról),
a menüből külön-külön is játszhatók, de a finálé csak egy végigjátszással érhető el.
Negyedik menüpont a JUKEBOX (4 zene).

---

## Mappaszerkezet

```
plasmoid3d/
├── README.md                      ez a fájl
├── build/
│   └── PLASMOID3D.DSK             kész 360K VT-DOS lemezkép (6 fájllal)
├── src/
│   ├── plasmoid.dt80asm           loader (BASIC header, autorun)
│   ├── plasm1.dt80asm             PLASMOID 1 – ŰRCSATA
│   ├── plasm2.dt80asm             PLASMOID 3D – HARC A BOLYGÓN
│   ├── plasm3.dt80asm             PLASMOID 3 – MENEKÜLÉS A BOLYGÓRÓL
│   ├── plasm3_finale.dt80asm      PLASMOID 3 finálé adat (win kép + bónusz zene)
│   └── jukebox.dt80asm            PLASMOID JUKEBOX
├── assets/                        minden, amit a források incbin-elnek (ZX7 tömörített)
└── toolchain/
    ├── build.cmd                  build indító (py -3.13)
    ├── build.py                   előfeldolgozó + sjasmplus + CAS + DSK
    └── sjasmplus-1.24.0.win/
        └── sjasmplus.exe          assembler (külső eszköz, saját licenc)
```

---

## Build

Követelmény: **Python 3.13** (`py -3.13` vagy `python` a PATH-ban) és Windows.

```
build.cmd
```

vagy közvetlenül:

```
py -3.13 toolchain\build.py
```

Opciók:

- `--only plasm1` (többször is megadható) – csak a megadott cél(ok)
- `--keep` – megtartja a köztes `.sj.asm` / `.hex` / `.sym` fájlokat

A build a `build/` mappába írja a `.CAS` fájlokat (a DSK-hoz szükségesek), majd a
`build/PLASMOID3D.DSK` lemezképet. A `.CAS` és a `build/raw/` köztes kimenet, nincs
verziókezelve.

### Mit épít

| Cél | Forrás | Betöltési cím | Eredmény |
|---|---|---|---|
| `plasmoid` | `plasmoid.dt80asm` | `$19EF` | `PLASMOID.CAS` (loader, BASIC header, autorun) |
| `plasm1` | `plasm1.dt80asm` | `$3700` | `PLASM1.CAS` |
| `plasm2` | `plasm2.dt80asm` | `$3700` | `PLASM2.CAS` |
| `plasm3` | `plasm3.dt80asm` | `$3700` | `PLASM3.CAS` |
| `jukebox` | `jukebox.dt80asm` | `$3700` | `JUKEBOX.CAS` |
| `finale` | `plasm3_finale.dt80asm` | `$8000` | `FINALE.CAS` (a `PLASM3.CAS` tölti be futás közben) |

A végén a script 360K FAT12 (VT-DOS) lemezképet készít a hat fájlból, majd visszaolvassa
és ellenőrzi. A loader a modulok payload-hosszát a `FILE_LEN_TAB`-ban hardcode-olja: ha a
build eltérést jelez, a `src/plasmoid.dt80asm`-ben kell frissíteni a konstanst.

### Hogyan működik a fordítás

1. **Előfeldolgozás** (`build.py`): a dt80asm sajátosságait SJASMPlus szintaxisra alakítja
   (behúzott címkék, `genbinary` kihagyása, `.label` → `@label`, hosszú `db`/`dw` sorok
   tördelése, magyar ékezetes szövegek → TVC kódlap: Á=128 … ű=152).
2. **sjasmplus** → Intel HEX → nyers bináris (min..max cím, lyukak nulla kitöltéssel).
3. **CAS**: 144 bájtos fejléc (128 bájtos UPM + 16 bájtos program fejléc) + payload.
4. **DSK**: 360K FAT12, 512 B/szektor, 2 szektor/klaszter, 80 sáv × 1 fej × 9 szektor.

---

## Futtatás

**Emulátorban:** töltsd be a `build/PLASMOID3D.DSK`-t az 1-es (vagy 2-es) meghajtóra,
majd bootolj VT-DOS-t. A játék indítása BASIC-ból:

```
LOAD"*"          (az első programot, a PLASMOID loadert tölti be)
```

vagy

```
LOAD"PLASMOID"
```

A loader autorun program, betöltés után magától elindul (ha mégis `RUN`-ra vár: `RUN`).

> **Fontos:** a többi fájlt (`PLASM1.CAS` … `JUKEBOX.CAS`, `FINALE.CAS`) **nem lehet
> közvetlenül elindítani** – azokat mindig a loader tölti be `$3700`-ra (illetve a finálét
> a `PLASM3.CAS` `$8000`-ra).

**Valódi gépen:** 3,5"-es floppyra írva, vagy SD-kártyára (NanoSD, tvc256++ stb.) másolva
is működik, mert a loader a szabványos CAS hívásokat használja.

---

## Vezérlés (röviden)

**Menü:** ↑/↓ – keret mozgatása, SPACE / FIRE – indítás. Menüpontok: 1 ŰRCSATA,
2 HARC A BOLYGÓN, 3 MENEKÜLÉS, 4 JUKEBOX.

**Űrcsata (pseudo-3D):** joystick / kurzorok – célzás, Q – közeledés, A – távolodás,
SPACE – tűz, CTRL – lőszer felvétele (ha a célkeresztben van), ESC – kilépés.

**Felszíni harc (labirintus):** ↑/↓ – előre/hátra, ←/→ – fordulás, Q/A – oldalazás,
SPACE – tűz (csak mozgás közben!), SPACE állva (liften) – lift indítása, ESC – kilépés.

**Menekülés:** ↑ – gáz, ↓ – fék/hátra, ←/→ – kormányzás, ESC – kilépés. A fekete úton kell
eljutni a bal felső végén álló mentőhajóhoz a 46 másodperces visszaszámlálás alatt.

---

## Zenei kreditek (SID átiratok)

A játék zenéi C64-es SID szerzemények átiratai – a jogok a zeneszerzőket illetik:

| Felhasználás | Eredeti | Szerző / év |
|---|---|---|
| Főcím | Plasma Intro | Michal Brzeski (MCH), 2015 – Genesis Project |
| Menü | Crack It Up | Michal Brzeski (MCH), 2017 – Genesis Project / MSL / Samar |
| Bónusz | iced aliens | Ronny Engmann (dalezy), 2003 – Creators / Scoopex |
| Game over | Outro | Thomas Mogensen (DRAX), 1993–94 – Vibrants |

---

## Licenc

A **forráskód** közkincs (public domain) a repository gyökerében lévő
[The Unlicense](../../../../LICENSE) szerint – bármire szabadon felhasználható.

A `assets/` mappában lévő **zenei anyagok** (SID-ből konvertált zenék) és a harmadik féltől
származó grafikák joga a zeneszerzőket, illetve az eredeti szerzőket illeti, a közkincs
felajánlás ezekre nem terjed ki.

A `toolchain/sjasmplus-1.24.0.win/sjasmplus.exe` külső eszköz (SJASMPlus 1.24.0,
<https://github.com/z00m128/sjasmplus>), a saját licencével.

---

## English summary

**PLASMOID 3D** is a real-time raycast action game for the Videoton TV Computer (64K/64K+),
released in 2026 by Fast&Force, written in 100% Z80 assembly.

- `src/` – six `.dt80asm` sources: the `plasmoid` loader plus the `plasm1`, `plasm2`,
  `plasm3`, `jukebox` modules and the `finale` data file.
- `assets/` – every ZX7-compressed binary the sources `incbin`.
- `toolchain/` – `build.py` (dt80asm → sjasmplus → CAS → 360K FAT12 DSK) and SJASMPlus.
- `build/PLASMOID3D.DSK` – ready 360K VT-DOS disk image with all six files.

Build (Windows, Python 3.13):

```
build.cmd
```

Run: mount the DSK in the emulator, boot VT-DOS, then `LOAD"*"` (the loader is autorun).
The module files must not be started directly – the loader re-loads them to `$3700`.

The **source code** is public domain under The Unlicense. **Music** rights stay with the
original SID composers (see the credits table above); third-party artwork is not covered by
the public domain dedication.

Author: Fast&Force – Béla Szalontai

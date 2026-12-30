#!/usr/bin/env python3
"""Build the BORDERLINES (6845 BORDER) TVC demo: borderlines.dt80asm -> sjasmplus -> Intel HEX -> TVC .CAS

Usage:
    py -3.13 build.py [--keep] [--sjasm PATH]

The source is sjasmplus syntax (macros, `org` sections for the fixed address
tables), so it cannot be assembled with the TVC Developer Tool: this script runs
sjasmplus, reads the Intel HEX output, strips it to the payload and wraps it into
a TVC CAS file (128 byte UPM header + 16 byte program header + payload, autorun).

Assets in this folder (incbin / include from borderlines.dt80asm):
    techno.bin      music data ($2300, zoomscroll player format)
    music_tvc.inc   the 50 Hz music player ($3000)
    font.bin        96 x 8 byte 8x8 font for the outro text ($3B00)
    border.bin      256 border colour bytes, one per scanline ($4000)
    title_pic.zx7   scene 0 title picture, ZX7 compressed (128x240, G16)
    lines.bin       scene 2 line tables (20 x 120 x 3 bytes, $4110)
    lcol.bin        scene 2 line colours (20 x 256 bytes, $5E00)
    pads.bin        phase pad table, 64 bytes ($7900)
    vbitmap.bin     scene 3 chunky border bitmap ($7D00)
    r2wave.bin      scene 4/6 CRTC R2 wave table ($7E00)
    borderfx.bin    scene 4 border pattern without the black rows ($7F00)

Outputs (build/):
    borderlines.bin   the raw payload ($19EF-$7FFF) - intermediate
    BORDERLINES.CAS   the ready-to-run cassette image
"""

import argparse
import glob
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)                     # .../TVC/2026
BUILD = os.path.join(HERE, 'build')
SRC = 'borderlines.dt80asm'
PROG_START = 6639                                  # $19EF
END_LIMIT = 0x8000                                 # U1 data + exit stub

ASSETS = ('techno.bin', 'music_tvc.inc', 'font.bin', 'border.bin',
          'title_pic.zx7', 'lines.bin', 'lcol.bin', 'pads.bin',
          'vbitmap.bin', 'r2wave.bin', 'borderfx.bin')


def find_sjasm(explicit):
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(os.path.join(HERE, 'sjasmplus.exe'))
    # the other 2026 projects ship the assembler in their toolchain folder
    candidates.append(os.path.join(
        PROJECT, 'plasmoid3d', 'toolchain', 'sjasmplus-1.24.0.win', 'sjasmplus.exe'))
    candidates.append(os.path.join(
        PROJECT, 'idokastely', 'toolchain', 'sjasmplus-1.24.0.win', 'sjasmplus.exe'))
    candidates += sorted(glob.glob(os.path.join(
        PROJECT, '*', 'toolchain', 'sjasmplus*', 'sjasmplus.exe')))
    candidates.append(os.path.join(PROJECT, '..', 'Plasmoid3D', 'toolchain',
                                   'sjasmplus-1.24.0.win', 'sjasmplus.exe'))
    for c in candidates:
        c = os.path.abspath(c)
        if os.path.isfile(c):
            return c
    found = shutil.which('sjasmplus')
    if found:
        return found
    raise SystemExit('sjasmplus.exe not found (use --sjasm PATH)')


def parse_ihex(path):
    """Intel HEX -> (lowest address, binary with zero filled gaps)."""
    mem = {}
    base = 0
    with open(path, 'r', encoding='ascii') as f:
        for line in f:
            line = line.strip()
            if not line.startswith(':'):
                continue
            count = int(line[1:3], 16)
            addr = int(line[3:7], 16)
            rtype = int(line[7:9], 16)
            data = bytes.fromhex(line[9:9 + 2 * count])
            if rtype == 0:
                for i, b in enumerate(data):
                    mem[base + addr + i] = b
            elif rtype == 2:
                base = int.from_bytes(data, 'big') << 4
            elif rtype == 4:
                base = int.from_bytes(data, 'big') << 16
            elif rtype == 1:
                break
    if not mem:
        raise SystemExit('no data in %s' % path)
    lo = min(mem)
    hi = max(mem)
    return lo, bytes(mem.get(a, 0) for a in range(lo, hi + 1))


def make_cas(payload, autorun):
    """TVC CAS: 128 byte UPM header + 16 byte program header + payload."""
    if len(payload) > 0xFFFF:
        raise SystemExit('payload too large for the CAS header: %d' % len(payload))
    total = 144 + len(payload)
    hdr = bytearray(128)
    hdr[0] = 0x11                     # unbuffered file
    hdr[1] = 0x00                     # not copy protected
    struct.pack_into('<H', hdr, 2, total // 128)
    hdr[4] = total % 128
    ph = bytearray(16)
    ph[0] = 0x00
    ph[1] = 0x01                      # program file
    struct.pack_into('<H', ph, 2, len(payload))
    ph[4] = autorun & 0xFF
    return bytes(hdr) + bytes(ph) + payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', action='store_true',
                    help='keep the intermediate hex/sym/lst files')
    ap.add_argument('--sjasm', help='path to sjasmplus.exe')
    args = ap.parse_args()

    src_path = os.path.join(HERE, SRC)
    if not os.path.isfile(src_path):
        raise SystemExit('%s missing' % SRC)
    stem = os.path.splitext(SRC)[0]

    for name in ASSETS:
        p = os.path.join(HERE, name)
        if not os.path.isfile(p):
            raise SystemExit('%s missing - the source needs it' % name)

    sjasm = find_sjasm(args.sjasm)
    os.makedirs(BUILD, exist_ok=True)
    hex_path = os.path.join(BUILD, stem + '.hex')
    sym_path = os.path.join(BUILD, stem + '.sym')
    lst_path = os.path.join(BUILD, stem + '.lst')

    cmd = [sjasm, '--nologo', '--msg=all',
           '--hex=' + hex_path, '--sym=' + sym_path, '--lst=' + lst_path,
           os.path.basename(src_path)]
    print('assembling: %s' % src_path)
    result = subprocess.run(cmd, cwd=HERE)
    if result.returncode != 0:
        raise SystemExit('sjasmplus failed with exit code %d' % result.returncode)

    lo, payload = parse_ihex(hex_path)
    if lo != PROG_START:
        raise SystemExit('unexpected start address $%04X (expected $%04X)'
                         % (lo, PROG_START))

    end = lo + len(payload) - 1
    if end > END_LIMIT:
        raise SystemExit('payload reaches $%04X, past the limit $%04X'
                         % (end, END_LIMIT))

    bin_path = os.path.join(BUILD, stem + '.bin')
    with open(bin_path, 'wb') as f:
        f.write(payload)
    cas = make_cas(payload, 0xFF)
    cas_path = os.path.join(BUILD, stem.upper() + '.CAS')
    with open(cas_path, 'wb') as f:
        f.write(cas)

    print('payload : %5d bytes  $%04X-$%04X' % (len(payload), lo, end))
    print('CAS     : %5d bytes  %s' % (len(cas), cas_path))
    if not args.keep:
        for p in (hex_path, sym_path, lst_path):
            try:
                os.remove(p)
            except OSError:
                pass
    print('OK')


if __name__ == '__main__':
    main()

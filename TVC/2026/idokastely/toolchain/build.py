#!/usr/bin/env python3
"""Idokastely build toolchain.

    .dt80asm (dt80asm syntax)
        -> preprocessed sjasmplus source (labels normalized, TVC charset)
        -> sjasmplus -> Intel HEX
        -> raw binary
        -> .cas (144 byte UPM + program header + payload)

    IDOKAST.CAS  the program (BASIC header, autorun)
    P01..P16.CAS scene payloads     TITLE.CAS / END.CAS
    M01..M91.CAS music payloads (raw .m64)

Finally every CAS file is placed into a 360K FAT12 (VT-DOS) floppy image.

Usage:
    py -3.13 toolchain/build.py [--keep] [--only NAME]

Requires: toolchain/sjasmplus-1.24.0.win/sjasmplus.exe
The asset payloads must exist in build/asset (work/make_assets.py).
"""

import argparse
import ctypes
import datetime
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SJASMPLUS = os.path.join(HERE, 'sjasmplus-1.24.0.win', 'sjasmplus.exe')
# Structured layout: sources in src/, pre-generated payloads in assets/
# (the assembler runs with src/ as working directory, so the include/incbin
# names resolve next to the .dt80asm file).
SRC_DIR = os.path.join(PROJECT, 'src')
ASSET_DIR = os.path.join(PROJECT, 'assets')
BUILD_DIR = os.path.join(PROJECT, 'build')
RAW_DIR = os.path.join(BUILD_DIR, 'raw')

# name, source, autorun byte, CAS file name  (assembled targets)
TARGETS = [
    ('idokastely', 'idokastely.dt80asm', 0xFF, 'IDOKAST.CAS'),
]

# raw payload targets: asset file, CAS file name
RAW_TARGETS = [
    ('title', 'TITLE.CAS'), ('end', 'END.CAS'), ('gover', 'GOVER.CAS'),
] + [('p%02d' % n, 'P%02d.CAS' % n) for n in range(1, 17)] + [
    ('m01', 'M01.CAS'), ('m06', 'M06.CAS'), ('m07', 'M07.CAS'),
    ('m09', 'M09.CAS'), ('m10', 'M10.CAS'), ('m11', 'M11.CAS'),
    ('m15', 'M15.CAS'), ('m16', 'M16.CAS'),
    ('m30', 'M30.CAS'), ('m31', 'M31.CAS'), ('m32', 'M32.CAS'),
    ('m90', 'M90.CAS'), ('m91', 'M91.CAS'),
    ('s00', 'S00.CAS'),
]

DSK_NAME = 'IDOKASTELY.DSK'

TVC_CHARS = {
    '\u00C1': 128, '\u00C9': 129, '\u00CD': 130, '\u00D3': 131,
    '\u00D6': 132, '\u0150': 133, '\u00DA': 134, '\u00DC': 135,
    '\u0170': 136,
    '\u00E1': 144, '\u00E9': 145, '\u00ED': 146, '\u00F3': 147,
    '\u00F6': 148, '\u0151': 149, '\u00FA': 150, '\u00FC': 151,
    '\u0171': 152,
}

Z80_MNEMONICS = {
    'adc', 'add', 'and', 'bit', 'call', 'ccf', 'cp', 'cpd', 'cpdr', 'cpi',
    'cpir', 'cpl', 'daa', 'dec', 'di', 'djnz', 'ei', 'ex', 'exx', 'halt',
    'im', 'in', 'inc', 'ind', 'indr', 'ini', 'inir', 'jp', 'jr', 'ld', 'ldd',
    'lddr', 'ldi', 'ldir', 'neg', 'nop', 'or', 'otdr', 'otir', 'out', 'outd',
    'outi', 'pop', 'push', 'res', 'ret', 'reti', 'retn', 'rl', 'rla', 'rlc',
    'rlca', 'rld', 'rr', 'rra', 'rrc', 'rrca', 'rrd', 'rst', 'sbc', 'scf',
    'set', 'sla', 'sll', 'sra', 'srl', 'sub', 'xor',
}

DIRECTIVES = {
    'org', 'db', 'dw', 'ds', 'defb', 'defw', 'defs', 'defm', 'defp',
    'incbin', 'include', 'equ', 'genbinary', 'if', 'ifdef', 'ifndef',
    'else', 'endif', 'end', 'module', 'endmodule', 'macro', 'endm',
}


def short_path(path):
    if all(ord(ch) < 128 for ch in path):
        return path
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 32768)
        if n:
            return buf.value
    except Exception:
        pass
    return path


def split_code_comment(line):
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            if ch == "'" and i > 0 and line[i - 1].isalnum():
                pass
            else:
                quote = ch
        elif ch == ';':
            return line[:i], line[i:]
        i += 1
    return line, ''


def encode_code(code):
    out = bytearray()
    quote = None
    i = 0
    while i < len(code):
        ch = code[i]
        if quote is not None:
            if ch == quote:
                quote = None
                out.append(ord(ch))
            elif ord(ch) < 128:
                out.append(ord(ch))
            elif ch in TVC_CHARS:
                out.append(TVC_CHARS[ch])
            else:
                raise ValueError(
                    'unsupported accented character %r (U+%04X) in string'
                    % (ch, ord(ch)))
        elif ch in ('"', "'"):
            if ch == "'" and i > 0 and code[i - 1].isalnum():
                out.append(ord(ch))
            else:
                quote = ch
                out.append(ord(ch))
        else:
            out.extend(ch.encode('utf-8'))
        i += 1
    if quote is not None:
        raise ValueError('unterminated string literal: %r' % code)
    return bytes(out)


def collect_dot_labels(text):
    names = set()
    for line in text.splitlines():
        code, _ = split_code_comment(line)
        stripped = code.strip()
        if not stripped:
            continue
        first = stripped.split(None, 1)[0].rstrip(':')
        if re.fullmatch(r'\.[A-Za-z_][A-Za-z0-9_]*', first):
            names.add(first)
    return names


def globalize_dot_labels(code, dot_labels):
    if not dot_labels:
        return code
    pattern = re.compile(
        r'(?<![A-Za-z0-9_.@])('
        + '|'.join(re.escape(n) for n in
                   sorted(dot_labels, key=len, reverse=True))
        + r')(?![A-Za-z0-9_])')

    out = []
    plain = []
    quote = None
    i = 0
    while i < len(code):
        ch = code[i]
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            if ch == "'" and i > 0 and code[i - 1].isalnum():
                plain.append(ch)
                i += 1
                continue
            if plain:
                out.append(pattern.sub(lambda m: '@' + m.group(1)[1:],
                                       ''.join(plain)))
                plain = []
            quote = ch
            out.append(ch)
            i += 1
            continue
        plain.append(ch)
        i += 1
    if plain:
        out.append(pattern.sub(lambda m: '@' + m.group(1)[1:], ''.join(plain)))
    return ''.join(out)


def split_top_level(arg):
    items = []
    cur = []
    depth = 0
    quote = None
    for ch in arg:
        if quote is not None:
            cur.append(ch)
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            quote = ch
            cur.append(ch)
        elif ch == '(':
            depth += 1
            cur.append(ch)
        elif ch == ')':
            depth -= 1
            cur.append(ch)
        elif ch == ',' and depth == 0:
            items.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    items.append(''.join(cur).strip())
    return [i for i in items if i]


def item_size(item, op):
    if op in ('db', 'defb'):
        if len(item) >= 2 and item[0] in ('"', "'") and item[-1] == item[0]:
            return max(1, len(item) - 2)
        return 1
    return 2


def split_data_line(line):
    code, comment = split_code_comment(line)
    m = re.match(
        r'^(\s*(?:[A-Za-z_@][A-Za-z0-9_.@]*\s*:\s*)?)'
        r'(db|defb|dw|defw)\s+(.*)$', code, re.IGNORECASE)
    if not m:
        return [line]
    prefix, op, arg = m.groups()
    op_l = op.lower()
    items = split_top_level(arg)
    chunks = []
    cur = []
    total = 0
    for item in items:
        size = item_size(item, op_l)
        if cur and total + size > 128:
            chunks.append(cur)
            cur = []
            total = 0
        cur.append(item)
        total += size
    if cur:
        chunks.append(cur)
    if len(chunks) <= 1:
        return [line]

    lines = []
    for idx, chunk in enumerate(chunks):
        lead = prefix if idx == 0 else '\t'
        lines.append(lead + op + '\t' + ','.join(chunk))
    if comment:
        lines[-1] += comment
    return lines


def normalize_line(line, dot_labels):
    code, comment = split_code_comment(line)
    stripped = code.strip()
    if not stripped:
        return [line]

    code = globalize_dot_labels(code, dot_labels)
    stripped = code.strip()
    first = stripped.split(None, 1)[0]
    rest = stripped[len(first):]
    low = first.lower()

    if low == 'genbinary':
        return []
    if low in Z80_MNEMONICS or low in DIRECTIVES:
        norm = code
    elif first.endswith(':'):
        norm = first + rest
    elif not rest.strip():
        norm = first + ':'
    else:
        second = rest.split(None, 1)[0].lower()
        if second == 'equ':
            norm = first + ' ' + rest.strip()
        elif not rest[0].isspace():
            norm = first + ':\t' + rest
        else:
            norm = first + ':' + rest

    if comment:
        norm = norm + comment
    return split_data_line(norm)


def preprocess(src_path, dst_path):
    with open(src_path, 'rb') as f:
        text = f.read().decode('utf-8')

    dot_labels = collect_dot_labels(text)
    out = bytearray()
    for lineno, line in enumerate(text.splitlines(), 1):
        try:
            for norm in normalize_line(line, dot_labels):
                code2, comment2 = split_code_comment(norm)
                out.extend(encode_code(code2))
                if comment2:
                    out.extend(comment2.encode('utf-8'))
                out.extend(b'\n')
        except ValueError as exc:
            raise SystemExit('%s:%d: %s' % (os.path.basename(src_path),
                                            lineno, exc))

    with open(dst_path, 'wb') as f:
        f.write(out)


def parse_ihex(path):
    mem = {}
    base = 0
    with open(path, 'r', encoding='ascii') as f:
        for line in f:
            line = line.strip()
            if not line.startswith(':'):
                continue
            count = int(line[1:3], 16)
            addr = int(line[3:7], 16)
            rectype = int(line[7:9], 16)
            data = bytes.fromhex(line[9:9 + 2 * count])
            if rectype == 0:
                for i, b in enumerate(data):
                    mem[base + addr + i] = b
            elif rectype == 2:
                base = int.from_bytes(data, 'big') << 4
            elif rectype == 4:
                base = int.from_bytes(data, 'big') << 16
            elif rectype == 1:
                break
    if not mem:
        raise SystemExit('no data in %s' % path)
    lo = min(mem)
    hi = max(mem)
    return lo, bytes(mem.get(a, 0) for a in range(lo, hi + 1))


def make_cas(payload, autorun):
    if len(payload) > 0xFFFF:
        raise SystemExit('payload too large for the CAS header: %d'
                         % len(payload))
    total = 144 + len(payload)
    hdr = bytearray(128)
    hdr[0] = 0x11
    hdr[1] = 0x00
    struct.pack_into('<H', hdr, 2, total // 128)
    hdr[4] = total % 128
    ph = bytearray(16)
    ph[0] = 0x00
    ph[1] = 0x01
    struct.pack_into('<H', ph, 2, len(payload))
    ph[4] = autorun & 0xFF
    return bytes(hdr) + bytes(ph) + payload


# --------------------------------------------------------------------------
# FAT12 360K (VT-DOS compatible) floppy image
# --------------------------------------------------------------------------
DISK_BPS = 512
DISK_SPC = 2
DISK_RESERVED = 1
DISK_NFATS = 2
DISK_ROOT_ENTRIES = 112
DISK_TOTAL_SECTORS = 720
DISK_MEDIA = 0xF8
DISK_SPF = 2
DISK_SPT = 9
DISK_HEADS = 1

DISK_FAT_START = DISK_RESERVED
DISK_ROOT_START = DISK_FAT_START + DISK_NFATS * DISK_SPF
DISK_DATA_START = DISK_ROOT_START + (DISK_ROOT_ENTRIES * 32) // DISK_BPS


def fat12_set(fat, index, value):
    off = index * 3 // 2
    if index & 1:
        fat[off] = (fat[off] & 0x0F) | ((value << 4) & 0xF0)
        fat[off + 1] = (value >> 4) & 0xFF
    else:
        fat[off] = value & 0xFF
        fat[off + 1] = (fat[off + 1] & 0xF0) | ((value >> 8) & 0x0F)


def dos_datetime(now):
    date = ((now.year - 1980) << 9) | (now.month << 5) | now.day
    time = (now.hour << 11) | (now.minute << 5) | (now.second // 2)
    return date, time


def make_dsk(path, files, volume_label='IDOKASTELY'):
    image = bytearray(DISK_TOTAL_SECTORS * DISK_BPS)

    boot = bytearray(DISK_BPS)
    boot[0:3] = b'\xEB\xFE\x90'
    boot[3:11] = b'VTDOS1.2'
    struct.pack_into('<H', boot, 0x0B, DISK_BPS)
    boot[0x0D] = DISK_SPC
    struct.pack_into('<H', boot, 0x0E, DISK_RESERVED)
    boot[0x10] = DISK_NFATS
    struct.pack_into('<H', boot, 0x11, DISK_ROOT_ENTRIES)
    struct.pack_into('<H', boot, 0x13, DISK_TOTAL_SECTORS)
    boot[0x15] = DISK_MEDIA
    struct.pack_into('<H', boot, 0x16, DISK_SPF)
    struct.pack_into('<H', boot, 0x18, DISK_SPT)
    struct.pack_into('<H', boot, 0x1A, DISK_HEADS)
    struct.pack_into('<I', boot, 0x1C, 0)
    struct.pack_into('<I', boot, 0x20, 0)
    boot[0x24] = 0x00
    boot[0x26] = 0x29
    struct.pack_into('<I', boot, 0x27, 0x20261107)
    boot[0x2B:0x36] = volume_label.upper().ljust(11)[:11].encode('ascii')
    boot[0x36:0x3E] = b'FAT12   '
    boot[0x1FE:0x200] = b'\x55\xAA'
    image[0:DISK_BPS] = boot

    fat = bytearray(DISK_SPF * DISK_BPS)
    fat12_set(fat, 0, 0xF00 | DISK_MEDIA)
    fat12_set(fat, 1, 0xFFF)

    date, time = dos_datetime(datetime.datetime.now())
    root = bytearray()
    next_cluster = 2

    for name, data in files:
        if not re.fullmatch(r'[A-Z0-9]{1,8}\.[A-Z0-9]{1,3}', name):
            raise SystemExit('invalid 8.3 file name: %s' % name)
        base, ext = name.split('.')
        nclusters = (len(data) + DISK_SPC * DISK_BPS - 1) // (DISK_SPC * DISK_BPS)
        first = next_cluster
        for k in range(nclusters):
            cluster = next_cluster + k
            nxt = cluster + 1 if k + 1 < nclusters else 0xFFF
            fat12_set(fat, cluster, nxt)
            start = (DISK_DATA_START + (cluster - 2) * DISK_SPC) * DISK_BPS
            chunk = data[k * DISK_SPC * DISK_BPS:(k + 1) * DISK_SPC * DISK_BPS]
            image[start:start + len(chunk)] = chunk
        next_cluster += nclusters

        ent = bytearray(32)
        ent[0:8] = base.ljust(8).encode('ascii')
        ent[8:11] = ext.ljust(3).encode('ascii')
        ent[11] = 0x20
        struct.pack_into('<H', ent, 14, time)
        struct.pack_into('<H', ent, 16, date)
        struct.pack_into('<H', ent, 18, date)
        struct.pack_into('<H', ent, 22, time)
        struct.pack_into('<H', ent, 24, date)
        struct.pack_into('<H', ent, 26, first)
        struct.pack_into('<I', ent, 28, len(data))
        root.extend(ent)

    if len(root) > DISK_ROOT_ENTRIES * 32:
        raise SystemExit('too many files for the root directory')

    for copy in range(DISK_NFATS):
        start = (DISK_FAT_START + copy * DISK_SPF) * DISK_BPS
        image[start:start + len(fat)] = fat
    root_start = DISK_ROOT_START * DISK_BPS
    image[root_start:root_start + len(root)] = root

    with open(path, 'wb') as f:
        f.write(image)
    used = next_cluster - 2
    total = DISK_TOTAL_SECTORS * DISK_BPS
    return used * DISK_SPC * DISK_BPS, total


def run_sjasmplus(asm_path, hex_path, sym_path):
    # The working directory is src/ so the include/incbin names resolve there.
    def rel(path):
        return os.path.relpath(path, SRC_DIR).replace('\\', '/')

    cmd = [
        short_path(SJASMPLUS),
        '--nologo',
        '--msg=war',
        '--inc=.',
        '--hex=' + rel(hex_path),
        '--sym=' + rel(sym_path),
        rel(asm_path),
    ]
    proc = subprocess.run(cmd, cwd=short_path(SRC_DIR), capture_output=True,
                          text=True, errors='replace')
    output = (proc.stdout or '') + (proc.stderr or '')
    return proc.returncode, output


def main():
    ap = argparse.ArgumentParser(description='Idokastely build')
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--only', action='append',
                    choices=[t[0] for t in TARGETS] + [r[0] for r in RAW_TARGETS])
    args = ap.parse_args()

    if not os.path.isfile(SJASMPLUS):
        raise SystemExit('sjasmplus.exe not found: %s' % SJASMPLUS)

    os.makedirs(BUILD_DIR, exist_ok=True)
    os.makedirs(RAW_DIR, exist_ok=True)
    selected = set(args.only) if args.only else None

    disk_files = []
    failed = False

    # --- assembled targets
    for name, src_name, autorun, cas_name in TARGETS:
        if selected and name not in selected:
            continue
        src_path = os.path.join(SRC_DIR, src_name)
        asm_path = os.path.join(BUILD_DIR, name + '.sj.asm')
        hex_path = os.path.join(BUILD_DIR, name + '.hex')
        sym_path = os.path.join(BUILD_DIR, name + '.sym')
        cas_path = os.path.join(BUILD_DIR, cas_name)

        if not os.path.isfile(src_path):
            print('ERROR: missing source %s' % src_path)
            failed = True
            continue

        print('--- %s (%s)' % (name, src_name))
        preprocess(src_path, asm_path)
        rc, output = run_sjasmplus(asm_path, hex_path, sym_path)
        if rc != 0 or 'error' in output.lower():
            print(output)
        if rc != 0:
            print('ERROR: sjasmplus failed for %s' % name)
            failed = True
            continue

        load_addr, binary = parse_ihex(hex_path)
        with open(os.path.join(RAW_DIR, name + '.bin'), 'wb') as f:
            f.write(binary)
        cas = make_cas(binary, autorun)
        with open(cas_path, 'wb') as f:
            f.write(cas)
        disk_files.append((cas_name, cas))
        end_addr = load_addr + len(binary) - 1
        print('    load $%04X-$%04X  payload %d B  %s %d B'
              % (load_addr, end_addr, len(binary), cas_name, len(cas)))
        # the program lives in U0 up to the ROM call area (see the memory map
        # in the source: $3FFF is used by the system calls)
        if end_addr >= 0x3FFF:
            print('    WARNING: the program runs into the ROM call area ($3FFF)!')
        elif end_addr >= 0x3C00:
            print('    note: the program is close to the ROM call area '
                  '(%d bytes left)' % (0x3FFF - end_addr))
        if not args.keep:
            for p in (asm_path, hex_path, sym_path):
                try:
                    os.remove(p)
                except OSError:
                    pass

    # --- raw payload targets
    for name, cas_name in RAW_TARGETS:
        if selected and name not in selected:
            continue
        payload_path = os.path.join(ASSET_DIR, name + '.bin')
        if not os.path.isfile(payload_path):
            raise SystemExit('missing payload %s (run work/make_assets.py)'
                             % payload_path)
        payload = open(payload_path, 'rb').read()
        cas = make_cas(payload, 0)
        with open(os.path.join(BUILD_DIR, cas_name), 'wb') as f:
            f.write(cas)
        disk_files.append((cas_name, cas))
        print('    %-10s payload %6d B  %s %6d B'
              % (name, len(payload), cas_name, len(cas)))

    if failed:
        raise SystemExit(1)

    if selected:
        print('partial build - the disk image was not regenerated')
        return

    dsk_path = os.path.join(BUILD_DIR, DSK_NAME)
    used, total = make_dsk(dsk_path, disk_files)
    print('--- %s: %d files, %d / %d bytes used'
          % (DSK_NAME, len(disk_files), used, total))


if __name__ == '__main__':
    main()

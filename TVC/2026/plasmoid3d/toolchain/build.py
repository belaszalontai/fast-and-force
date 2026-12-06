#!/usr/bin/env python3
"""TVC toolchain - build PLASMOID (loader) and the four loadable modules.

Pipeline per source:
    .dt80asm (dt80asm syntax)
        -> preprocessed sjasmplus source (labels normalized, TVC charset)
        -> sjasmplus -> Intel HEX
        -> raw binary (min..max address, gaps zero-filled)
        -> .cas (144 byte UPM + program header + payload)

The loader is PLASMOID.CAS (BASIC header, runnable on its own) and the four
modules are PLASM1.CAS / PLASM2.CAS / PLASM3.CAS / JUKEBOX.CAS.  They must
keep the .CAS extension: VT-DOS uses it to recognise a CAS block structured
file, and the CAS_OPEN / CAS_CHIN / CAS_BKIN system calls only work on those
(a .BIN file is not opened/read as a CAS file).

Finally all five files are placed into a standard 360K FAT12 (VT-DOS)
floppy image.

Usage:
    py -3.13 toolchain/build.py [--keep] [--only NAME]

Requires: toolchain/sjasmplus-1.24.0.win/sjasmplus.exe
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
# Structured layout: sources in src/, assets in assets/ (incbin names are
# resolved relative to assets/, which is also the assembler's working dir).
SRC_DIR = os.path.join(PROJECT, 'src')
ASSET_DIR = os.path.join(PROJECT, 'assets')
BUILD_DIR = os.path.join(PROJECT, 'build')
# Raw payload dumps live in build/raw so build/ only holds the shipped
# images (and never a payload without the 144 byte CAS header).
RAW_DIR = os.path.join(BUILD_DIR, 'raw')


def short_path(path):
    """sjasmplus 1.24 uses std::filesystem and crashes on non-ASCII paths.
    Return the Windows 8.3 form (ASCII) for anything that has to be handed
    to the assembler."""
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

# name, source, autorun byte, file name inside the DSK
#   PLASMOID.CAS - loader (BASIC header, runnable on its own)
#   *.CAS        - modules re-loaded by the loader to $3700 (the extension
#                  must stay .CAS, see the module header note above)
TARGETS = [
    ('plasmoid', 'plasmoid.dt80asm', 0xFF, 'PLASMOID.CAS'),
    ('plasm1',   'plasm1.dt80asm',   0x00, 'PLASM1.CAS'),
    ('plasm2',   'plasm2.dt80asm',   0x00, 'PLASM2.CAS'),
    ('plasm3',   'plasm3.dt80asm',   0x00, 'PLASM3.CAS'),
    ('jukebox',  'jukebox.dt80asm',  0x00, 'JUKEBOX.CAS'),
    # FINALE.CAS - data file loaded at run time by PLASM3.CAS (win picture +
    # bonus music); it is not a menu module, it is only put on the DSK.
    ('finale',   'plasm3_finale.dt80asm', 0x00, 'FINALE.CAS'),
]

DSK_NAME = 'PLASMOID3D.DSK'

# --------------------------------------------------------------------------
# TVC character set: dt80asm converts the UTF-8 accented Hungarian letters
# in the sources to the TVC code page.  The loader's WRITE_TEXT proves the
# layout: upper accents start at 128 (A',E',I',O',O",O"',U',U",U"'), lower
# accents start at 144 (same order).
# --------------------------------------------------------------------------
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


def split_code_comment(line):
    """Split a source line into (code, comment) at the first ';' outside
    string literals.  'ex af,af'' apostrophes (preceded by a letter/digit)
    do not open a string."""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ('"', "'"):
            if ch == "'" and i > 0 and line[i - 1].isalnum():
                pass  # ex af,af'
            else:
                quote = ch
        elif ch == ';':
            return line[:i], line[i:]
        i += 1
    return line, ''


def encode_code(code):
    """Encode code text to bytes: ASCII/UTF-8 outside strings, TVC code page
    inside quoted strings."""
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
    """Bare '.name' labels are GLOBAL in dt80asm but LOCAL in sjasmplus.
    Collect them so they can be rewritten to sjasmplus '@name' labels."""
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
    """Replace bare '.name' tokens with '@name' (global) outside strings."""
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
    """Split a DB/DW argument list at top-level commas."""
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
    """sjasmplus allows at most 128 bytes in one DB/DW line; split longer
    lists into several lines."""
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
    """Convert a dt80asm source line to sjasmplus syntax (list of lines)."""
    code, comment = split_code_comment(line)
    stripped = code.strip()
    if not stripped:
        return [line]

    code = globalize_dot_labels(code, dot_labels)
    # re-extract after rewriting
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
    """Parse an Intel HEX file -> (lowest address, binary with zero fill)."""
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
    """Build a .CAS (128 byte UPM header + 16 byte program header + data)."""
    if len(payload) > 0xFFFF:
        raise SystemExit('payload too large for the CAS header: %d' % len(payload))
    total = 144 + len(payload)
    hdr = bytearray(128)
    hdr[0] = 0x11              # unbuffered file
    hdr[1] = 0x00              # not copy protected
    struct.pack_into('<H', hdr, 2, total // 128)
    hdr[4] = total % 128
    ph = bytearray(16)
    ph[0] = 0x00
    ph[1] = 0x01               # program file
    struct.pack_into('<H', ph, 2, len(payload))
    ph[4] = autorun & 0xFF
    return bytes(hdr) + bytes(ph) + payload


# --------------------------------------------------------------------------
# FAT12 360K (VT-DOS compatible) floppy image
# --------------------------------------------------------------------------
DISK_BPS = 512
DISK_SPC = 2               # 1024 byte clusters
DISK_RESERVED = 1
DISK_NFATS = 2
DISK_ROOT_ENTRIES = 112
DISK_TOTAL_SECTORS = 720   # 360K
DISK_MEDIA = 0xF8
DISK_SPF = 2
DISK_SPT = 9
DISK_HEADS = 1             # VT-DOS standard: 80 tracks x 1 head x 9 sectors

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


def fat12_get(fat, index):
    off = index * 3 // 2
    if index & 1:
        return ((fat[off] >> 4) | (fat[off + 1] << 4)) & 0x0FFF
    return (fat[off] | ((fat[off + 1] & 0x0F) << 8)) & 0x0FFF


def dos_datetime(now):
    date = ((now.year - 1980) << 9) | (now.month << 5) | now.day
    time = (now.hour << 11) | (now.minute << 5) | (now.second // 2)
    return date, time


def make_dsk(path, files, volume_label='PLASMOID3D'):
    """files: list of (8.3 uppercase name, bytes)."""
    image = bytearray(DISK_TOTAL_SECTORS * DISK_BPS)

    # --- boot sector / BPB ---
    boot = bytearray(DISK_BPS)
    boot[0:3] = b'\xEB\xFE\x90'          # jmp $ (not bootable)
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
    struct.pack_into('<I', boot, 0x27, 0x20261017)   # volume serial
    boot[0x2B:0x36] = volume_label.upper().ljust(11)[:11].encode('ascii')
    boot[0x36:0x3E] = b'FAT12   '
    boot[0x1FE:0x200] = b'\x55\xAA'
    image[0:DISK_BPS] = boot

    # --- FAT ---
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
        ent[11] = 0x20                    # archive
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
    return image


def read_dsk(path):
    """Minimal FAT12 reader used to verify the generated image."""
    image = open(path, 'rb').read()
    spc = image[0x0D]
    reserved = struct.unpack_from('<H', image, 0x0E)[0]
    nfats = image[0x10]
    nroot = struct.unpack_from('<H', image, 0x11)[0]
    spf = struct.unpack_from('<H', image, 0x16)[0]
    fat_start = reserved * DISK_BPS
    root_start = (reserved + nfats * spf) * DISK_BPS
    data_start = root_start + nroot * 32

    fat = image[fat_start:fat_start + spf * DISK_BPS]
    result = {}
    for i in range(nroot):
        ent = image[root_start + i * 32:root_start + (i + 1) * 32]
        if len(ent) < 32 or ent[0] in (0x00, 0xE5):
            continue
        if ent[11] & 0x08:
            continue
        name = ent[0:8].decode('ascii').rstrip()
        ext = ent[8:11].decode('ascii').rstrip()
        size = struct.unpack_from('<I', ent, 28)[0]
        cluster = struct.unpack_from('<H', ent, 26)[0]
        data = bytearray()
        while 2 <= cluster < 0xFF0:
            start = data_start + (cluster - 2) * spc * DISK_BPS
            data.extend(image[start:start + spc * DISK_BPS])
            cluster = fat12_get(fat, cluster)
        result['%s.%s' % (name, ext)] = bytes(data[:size])
    return result


def run_sjasmplus(asm_path, hex_path, sym_path):
    # Relative paths keep sjasmplus 1.24 away from the non-ASCII absolute
    # path of the workspace (std::filesystem throws on it).  The working
    # directory is assets/ so the incbin names resolve there.
    def rel(path):
        return os.path.relpath(path, ASSET_DIR).replace('\\', '/')

    cmd = [
        short_path(SJASMPLUS),
        '--nologo',
        '--msg=war',
        '--inc=.',
        '--hex=' + rel(hex_path),
        '--sym=' + rel(sym_path),
        rel(asm_path),
    ]
    proc = subprocess.run(cmd, cwd=short_path(ASSET_DIR), capture_output=True,
                          text=True, errors='replace')
    output = (proc.stdout or '') + (proc.stderr or '')
    return proc.returncode, output


def check_loader_constants(payload_sizes):
    """The loader hardcodes the payload length of the module files in
    FILE_LEN_TAB (plasm1, plasm2, plasm3, jukebox order). Report a mismatch
    instead of silently producing an unusable disk."""
    path = os.path.join(SRC_DIR, 'plasmoid.dt80asm')
    if not os.path.isfile(path):
        return
    text = open(path, 'rb').read().decode('utf-8', errors='replace')
    m = re.search(r'FILE_LEN_TAB:\s*dw\s*([^\n;]+)', text, re.IGNORECASE)
    if not m:
        # older loader layout: two separate ld bc,<size>-144 lines
        found = False
        for size, game in re.findall(
                r'ld\s+bc\s*,\s*(\d+)\s*-\s*144\b[^\n;]*;([^\n]*)',
                text, re.IGNORECASE):
            g = re.search(r'plasm([123])\.ca[sS]', game, re.IGNORECASE)
            if not g:
                continue
            target = 'plasm' + g.group(1)
            if target not in payload_sizes:
                continue
            found = True
            expect = int(size)
            actual = payload_sizes[target]
            if expect - 144 != actual:
                print('WARNING: loader constant for %s is %d-144 = %d, but '
                      'the built payload is %d.' % (target, expect,
                                                    expect - 144, actual))
                print('         Update plasmoid.dt80asm and rebuild the '
                      'loader!')
            else:
                print('loader constant %s OK (%d-144 = %d)'
                      % (target, expect, actual))
        if not found:
            print('NOTE: no loader length constants found in '
                  'plasmoid.dt80asm')
        return

    entries = [x.strip() for x in m.group(1).split(',')]
    for idx, target in enumerate(('plasm1', 'plasm2', 'plasm3', 'jukebox')):
        if idx >= len(entries) or target not in payload_sizes:
            continue
        expr = entries[idx].replace(' ', '')
        val = 0
        for term in expr.replace('-', '+-').split('+'):
            if term:
                val += int(term)
        actual = payload_sizes[target]
        if val != actual:
            print('WARNING: loader FILE_LEN_TAB[%d] (%s) is %d, but the '
                  'built payload is %d.' % (idx, target, val, actual))
            print('         Update plasmoid.dt80asm and rebuild the loader!')
        else:
            print('loader constant %s OK (%d)' % (target, val))


def main():
    ap = argparse.ArgumentParser(description='TVC toolchain build')
    ap.add_argument('--keep', action='store_true',
                    help='keep the preprocessed .asm/.hex/.sym files')
    ap.add_argument('--only', action='append', choices=[t[0] for t in TARGETS],
                    help='build only the given target(s)')
    args = ap.parse_args()

    if not os.path.isfile(SJASMPLUS):
        raise SystemExit('sjasmplus.exe not found: %s' % SJASMPLUS)

    os.makedirs(BUILD_DIR, exist_ok=True)
    os.makedirs(RAW_DIR, exist_ok=True)
    selected = set(args.only) if args.only else {t[0] for t in TARGETS}

    disk_files = []
    rows = []
    failed = False

    for name, src_name, autorun, cas_name in TARGETS:
        if name not in selected:
            continue
        src_path = os.path.join(SRC_DIR, src_name)
        asm_path = os.path.join(BUILD_DIR, name + '.sj.asm')
        hex_path = os.path.join(BUILD_DIR, name + '.hex')
        sym_path = os.path.join(BUILD_DIR, name + '.sym')
        bin_path = os.path.join(RAW_DIR, name + '.bin')
        cas_path = os.path.join(BUILD_DIR, cas_name)

        if not os.path.isfile(src_path):
            print('ERROR: missing source %s' % src_path)
            failed = True
            continue

        print('--- %s (%s)' % (name, src_name))
        preprocess(src_path, asm_path)
        rc, output = run_sjasmplus(asm_path, hex_path, sym_path)
        if rc != 0:
            print(output)
            print('ERROR: sjasmplus failed for %s' % name)
            failed = True
            continue
        if 'error' in output.lower():
            print(output)

        load_addr, binary = parse_ihex(hex_path)
        with open(bin_path, 'wb') as f:
            f.write(binary)
        cas = make_cas(binary, autorun)
        with open(cas_path, 'wb') as f:
            f.write(cas)
        disk_files.append((cas_name, cas))

        end_addr = load_addr + len(binary) - 1
        rows.append((name, cas_name, len(binary), load_addr, end_addr, len(cas)))
        print('    load $%04X-$%04X  payload %d B  %s %d B'
              % (load_addr, end_addr, len(binary), cas_name, len(cas)))

        if not args.keep:
            for p in (asm_path, hex_path, sym_path):
                try:
                    os.remove(p)
                except OSError:
                    pass

    if failed:
        raise SystemExit(1)

    if len(disk_files) == len(TARGETS):
        dsk_path = os.path.join(BUILD_DIR, DSK_NAME)
        make_dsk(dsk_path, disk_files)
        # verify the image
        content = read_dsk(dsk_path)
        ok = True
        for cas_name, cas in disk_files:
            if content.get(cas_name) != cas:
                print('ERROR: DSK verification failed for %s' % cas_name)
                ok = False

        if os.path.getsize(dsk_path) != DISK_TOTAL_SECTORS * DISK_BPS:
            print('ERROR: bad DSK size')
            ok = False
        if not ok:
            raise SystemExit(1)
        print('--- %s  (%d B, %d files read back OK)'
              % (DSK_NAME, os.path.getsize(dsk_path), len(disk_files)))
    elif selected != {t[0] for t in TARGETS}:
        print('--- partial build: DSK not generated (build all targets)')

    print()
    print('%-8s %-12s %10s %7s %7s %9s' %
          ('target', 'file', 'payload', 'load', 'end', 'file size'))
    for name, cas_name, plen, lo, hi, clen in rows:
        print('%-8s %-12s %10d $%04X $%04X %9d' %
              (name, cas_name, plen, lo, hi, clen))

    check_loader_constants({row[0]: row[2] for row in rows})


if __name__ == '__main__':
    main()

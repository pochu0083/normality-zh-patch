#!/usr/bin/env python3
"""LANG.DAT extract / rebuild for Normality.

Format (verified against NORM.EXE FUN_0001b6af string lookup):
  - Header: array of n uint32 LE offsets; n = offsets[0] // 4 (table ends where
    the first string begins).
  - Lookup(id): v = table[id]; return NULL if v == -1 (0xffffffff) else base+v.
  - Offsets are relative to the buffer base (start of file). Slot value 0 and
    0xffffffff are sentinels (unused / empty) and are preserved verbatim.
"""
import struct, sys, json

def parse(path):
    data = open(path, 'rb').read()
    first = struct.unpack('<I', data[:4])[0]
    n = first // 4
    offs = list(struct.unpack('<%dI' % n, data[:n*4]))
    strings = {}            # id -> bytes (without NUL)
    for i, o in enumerate(offs):
        if o == 0 or o == 0xffffffff or o >= len(data):
            continue
        e = data.index(b'\x00', o)
        strings[i] = data[o:e]
    return {'n': n, 'offs': offs, 'strings': strings, 'size': len(data)}

def rebuild(parsed, edits):
    """edits: dict id->bytes (new string, no NUL). Returns new file bytes.
    Ids >= parsed['n'] GROW the offset table (new entries; any gap becomes an unused
    0xffffffff slot). The engine's lookup is `base + offsets[id]` with no bounds check, so
    appended ids work as long as every reference to them ships in the same rebuilt file."""
    n = parsed['n']
    if edits:
        n = max(n, max(edits) + 1)
    base = n * 4
    table = [0] * n
    blob = bytearray()
    for i in range(n):
        if i < parsed['n']:
            o = parsed['offs'][i]
            if o == 0:
                table[i] = 0
                continue
            if o == 0xffffffff:
                table[i] = 0xffffffff
                continue
            s = edits.get(i, parsed['strings'][i])
        elif i in edits:
            s = edits[i]
        else:
            table[i] = 0xffffffff
            continue
        table[i] = base + len(blob)
        blob += s + b'\x00'
    return struct.pack('<%dI' % n, *table) + bytes(blob)

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'info'
    LANG = r'D:\MyWorks\Practice\Normality\Normality\LANG.DAT'
    p = parse(LANG)
    if cmd == 'info':
        print('slots=%d  strings=%d  size=%d' % (p['n'], len(p['strings']), p['size']))
        # roundtrip check: rebuild with no edits must reproduce all strings identically
        rb = rebuild(p, {})
        p2 = parse_bytes(rb) if False else None
        import io
        open(LANG+'.roundtrip', 'wb').write(rb)
        q = parse(LANG+'.roundtrip')
        same = all(p['strings'][i] == q['strings'].get(i) for i in p['strings'])
        print('roundtrip strings identical:', same, ' new size:', len(rb))
        import os; os.remove(LANG+'.roundtrip')
    elif cmd == 'show':
        for i in map(int, sys.argv[2:]):
            print(i, repr(p['strings'].get(i)))

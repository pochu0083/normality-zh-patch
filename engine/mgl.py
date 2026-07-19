#!/usr/bin/env python3
"""Reimplementation of Normality's MGL decompressor (NORM.EXE FUN_0001da55)
and a font renderer to validate the font model. Pure-data; no Ghidra needed."""
import sys, struct

def s8(x):
    x &= 0xff
    return x - 256 if x > 127 else x
def s16(lo, hi):
    v = (lo & 0xff) | ((hi & 0xff) << 8)
    return v - 0x10000 if v > 0x7fff else v

def decompress_mgl(data):
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        b = data[i]; i += 1
        if b == 0:
            break
        if (b & 0x80) == 0:
            if (b & 0x40) == 0:
                # literal copy of (b & 0x3f) bytes
                cnt = b & 0x3f
                out += data[i:i+cnt]; i += cnt
            elif (b & 0x20) == 0:
                if (b & 0x10) == 0:
                    # byte linear extrapolation, count=(b&0xf)+3
                    cnt = (b & 0xf) + 3
                    cur = s8(out[-1])
                    d = s8(s8(out[-1]) - s8(out[-2]))
                    for _ in range(cnt):
                        cur = s8(cur + d)
                        out.append(cur & 0xff)
                else:
                    # word linear extrapolation, count=(b&0xf)+2
                    cnt = (b & 0xf) + 2
                    cur = s16(out[-2], out[-1])
                    d = cur - s16(out[-4], out[-3])
                    for _ in range(cnt):
                        cur = (cur + d) & 0xffff
                        out.append(cur & 0xff); out.append((cur >> 8) & 0xff)
            elif (b & 0x10) == 0:
                # byte RLE, count=(b&0xf)+3, repeat last byte
                cnt = (b & 0xf) + 3
                c = out[-1]
                out += bytes([c]) * cnt
            else:
                # word RLE, count=(b&0xf)+2, repeat last word
                cnt = (b & 0xf) + 2
                lo, hi = out[-2], out[-1]
                out += bytes([lo, hi]) * cnt
        elif (b & 0x40) == 0:
            # 3-byte backref, distance 3+(b&0x3f)
            dist = 3 + (b & 0x3f)
            for _ in range(3):
                out.append(out[-dist])
        elif (b & 0x20) == 0:
            # medium backref: +1 byte
            nb = data[i]; i += 1
            cnt = ((b >> 2) & 7) + 4
            dist = (b & 3) * 0x100 + nb + 3
            for _ in range(cnt):
                out.append(out[-dist])
        else:
            # long backref: +2 bytes
            b2 = data[i]; i += 1
            b3 = data[i]; i += 1
            cnt = b3 + 5
            dist = (b & 0x1f) * 0x100 + b2 + 3
            for _ in range(cnt):
                out.append(out[-dist])
    return bytes(out)

def compress_store(data):
    """Minimal MGL 'store' encoder: literal-run opcodes (0x01-0x3f) + 0x00 end.
    Decompresses back to `data` exactly via decompress_mgl()."""
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        c = min(63, n - i)
        out.append(c)
        out += data[i:i+c]
        i += c
    out.append(0)
    return bytes(out)

def render_glyph(buf, idx, w, h):
    base = idx * w * h
    rows = []
    for r in range(h):
        line = ''.join(('#' if buf[base + r*w + c] == 1 else
                        ('+' if buf[base + r*w + c] else '.')) for c in range(w))
        rows.append(line)
    return rows

if __name__ == '__main__':
    import os
    GFX1 = r'D:\MyWorks\Practice\Normality\Normality\GFX1'
    fonts = [('font.mgl', 9, 13), ('font1.mgl', None, None),
             ('font2.mgl', None, None), ('font3.mgl', None, None)]
    for name, w, h in fonts:
        data = open(os.path.join(GFX1, name), 'rb').read()
        out = decompress_mgl(data)
        print(f"{name}: compressed={len(data)} -> decompressed={len(out)}")
        if w:
            ng = len(out)//(w*h)
            print(f"   {w}x{h} cell -> {ng} glyphs (exact={len(out)%(w*h)==0})")
    # render a few ASCII glyphs from font.mgl to verify (char-0x21 index)
    data = open(os.path.join(GFX1, 'font.mgl'), 'rb').read()
    buf = decompress_mgl(data)
    w, h = 9, 13
    for ch in ['A', 'a', 'N', '!', '?']:
        idx = ord(ch) - 0x21
        print(f"\n--- glyph '{ch}' (idx {idx}) ---")
        for line in render_glyph(buf, idx, w, h):
            print('   ' + line)

#!/usr/bin/env python3
"""Extract the patch data blobs from the DEV repo into normality-zh-patch/data/.

Run from the dev machine whenever the translation/build changes:
    py tools/make_patch_data.py        (dev tree layout assumed: ../.. = repo root)

Everything written to data/ is OUR content only: translated Big5 strings, our rendered CJK
bitmap font, our subtitle text + glyph masks, and our injected code as a sparse diff. Nothing
shipped contains recoverable original game content -- unchanged strings, video frames, fonts
and code all come from the END USER's own files at patch time, verified by SHA-256.
"""
import sys, os, json, base64, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
DEV  = os.path.dirname(PROJ)                    # dev repo root
GH   = os.path.join(DEV, 'ghidra_headless')
GAME = os.path.join(DEV, 'Normality')
CDGDV= os.path.join(DEV, 'CD', 'GDV')
DATA = os.path.join(PROJ, 'data')
sys.path.insert(0, os.path.join(PROJ, 'engine'))
sys.path.insert(0, GH)
import langdat, mgl

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
def b64(b): return base64.b64encode(bytes(b)).decode()

def sparse_diff(a, b, merge_gap=8):
    """[(offset, newbytes)] runs where b differs from a (equal length); nearby runs merged."""
    assert len(a) == len(b)
    runs, i, n = [], 0, len(a)
    while i < n:
        if a[i] != b[i]:
            j = i + 1
            while j < n and (a[j] != b[j]
                             or any(a[k] != b[k] for k in range(j, min(j + merge_gap, n)))):
                j += 1
            runs.append((i, b[i:j])); i = j
        else:
            i += 1
    return runs

def main():
    os.makedirs(DATA, exist_ok=True)
    hashes = {'input': {}, 'output': {}}

    # ---- 1. NORM.EXE: sparse diff (ships only our injected code/hook bytes) -------------------
    orig = open(os.path.join(GAME, 'NORM.EXE.orig'), 'rb').read()
    cn   = open(os.path.join(GAME, 'NORM.EXE'), 'rb').read()
    assert b'KENT' not in cn, 'NORM.EXE is the DUMP build -- run `py mkbuild.py plain` first'
    runs = sparse_diff(orig, cn)
    json.dump([[o, b64(bs)] for o, bs in runs], open(os.path.join(DATA, 'exe_patch.json'), 'w'))
    hashes['input']['Normality/NORM.EXE'] = hashlib.sha256(orig).hexdigest()
    hashes['output']['Normality/NORM.EXE'] = hashlib.sha256(cn).hexdigest()
    print('exe_patch.json : %d runs, %d payload bytes' % (len(runs), sum(len(b) for _, b in runs)))

    # ---- 2. LANGTC.DAT = rebuild(user LANG.DAT, changed ids) + our font blob -------------------
    lang = langdat.parse(os.path.join(GAME, 'LANG.DAT.orig'))
    tc   = langdat.parse(os.path.join(GAME, 'LANGTC.DAT'))
    changed = {i: tc['strings'][i] for i in tc['strings']
               if lang['strings'].get(i) != tc['strings'][i]}
    table = langdat.rebuild(lang, changed)
    raw = open(os.path.join(GAME, 'LANGTC.DAT'), 'rb').read()
    assert raw[:len(table)] == table, 'LANGTC != rebuild(LANG.DAT, changed)+font: layout drifted'
    font = raw[len(table):]
    json.dump({str(i): b64(bs) for i, bs in changed.items()},
              open(os.path.join(DATA, 'strings_zh.json'), 'w'))
    open(os.path.join(DATA, 'cjkfont.bin'), 'wb').write(font)
    hashes['input']['Normality/LANG.DAT'] = sha(os.path.join(GAME, 'LANG.DAT.orig'))
    hashes['output']['Normality/LANGTC.DAT'] = hashlib.sha256(raw).hexdigest()
    print('strings_zh.json: %d changed ids | cjkfont.bin: %d bytes' % (len(changed), len(font)))

    # ---- 3. menu fonts: changed byte ranges of the DECOMPRESSED glyph data ---------------------
    fonts = {}
    for rel in ('GFX1/FONT.MGL', 'GFX1/FONT1.MGL', 'GFX1/FONT2.MGL'):
        p = os.path.join(GAME, rel)
        bo = mgl.decompress_mgl(open(p + '.orig', 'rb').read())
        bp = mgl.decompress_mgl(open(p, 'rb').read())
        assert len(bo) == len(bp)
        fonts[rel] = [[o, b64(bs)] for o, bs in sparse_diff(bo, bp, merge_gap=32)]
        hashes['input']['Normality/' + rel] = sha(p + '.orig')
        hashes['output']['Normality/' + rel] = sha(p)
        print('%-18s: %d changed ranges (%d bytes)' % (rel, len(fonts[rel]),
              sum(len(base64.b64decode(v)) for _, v in fonts[rel])))
    json.dump(fonts, open(os.path.join(DATA, 'menu_fonts.json'), 'w'))

    # ---- 4. subtitles: caption timings + text --------------------------------------------------
    import subtitle_build as sb
    import numpy as np
    vids = {}
    for name in ('INTRO1', 'INTRO2', 'INTRO3', 'ONEDAY', 'CREDITS'):
        vids[name] = [{'s': s, 'e': e, 'lines': lines} for s, e, lines in sb.get_subs(name)]
        hashes['input']['CD/GDV/INTRO/%s.GDV' % name] = sha(os.path.join(GH, 'gdv_orig', name + '.GDV'))
        hashes['output']['CD/GDV/INTRO/%s.GDV' % name] = sha(os.path.join(CDGDV, 'INTRO', name + '.GDV'))
        print('%-7s: %d captions' % (name, len(vids[name])))
    json.dump(vids, open(os.path.join(DATA, 'subtitles.json'), 'w'), ensure_ascii=False, indent=1)

    # ---- 5. glyph masks used by the captions (palette-independent, so no fonts/PIL at patch time)
    chars = sorted({ch for caps in vids.values() for c in caps for ln in c['lines'] for ch in ln})
    glyphs = {}
    for ch in chars:
        g, adv = sb._glyph(ch)                             # bool 16xW + advance
        glyphs[ch] = {'adv': int(adv), 'w': int(g.shape[1]), 'h': int(g.shape[0]),
                      'bits': b64(np.packbits(g, axis=1).tobytes())}
    json.dump(glyphs, open(os.path.join(DATA, 'sub_glyphs.json'), 'w'), ensure_ascii=False)
    print('sub_glyphs.json: %d glyphs' % len(glyphs))

    # ---- 6. render params (must mirror subtitle_build constants) -------------------------------
    json.dump({'SUB_XS': sb.SUB_XS, 'SUB_YS': sb.SUB_YS, 'SUB_LINEGAP': sb.SUB_LINEGAP,
               'SUB_OUTLINE': sb.SUB_OUTLINE, 'BOTTOM_MARGIN': sb.BOTTOM_MARGIN},
              open(os.path.join(DATA, 'render_params.json'), 'w'))

    json.dump(hashes, open(os.path.join(DATA, 'hashes.json'), 'w'), indent=1)
    print('hashes.json written')

if __name__ == '__main__':
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normality（1996）繁體中文化補丁 / Traditional-Chinese patcher for Normality (GOG release).

用法 Usage:
    python patch_normality.py <遊戲根目錄>      # the folder that contains Normality\\NORM.EXE
    python patch_normality.py                  # 或直接在遊戲根目錄下執行

需求 Requirements: Python 3.9+, numpy, imageio-ffmpeg   (pip install numpy imageio-ffmpeg)
（打包版 EXE 已內含全部依賴，直接執行即可。）

原則：不散布任何原始遊戲內容。字串表、字型檔、影片全部以「玩家自己的檔案 + 我們的翻譯資料」
在本機重建，事前以 SHA-256 驗證輸入、事後驗證輸出，並保留 .zhbak 備份可隨時還原。
"""
import sys, os, json, base64, hashlib, shutil, struct

# When frozen by PyInstaller (onefile), our bundled data/engine live in the temp extraction dir
# (sys._MEIPASS), while the game to patch is wherever the .exe was dropped (dirname of the exe).
FROZEN = getattr(sys, 'frozen', False)
BUNDLE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
APPDIR = os.path.dirname(sys.executable) if FROZEN else BUNDLE   # where to look for the game
DATA = os.path.join(BUNDLE, 'data')
sys.path.insert(0, os.path.join(BUNDLE, 'engine'))
import langdat, mgl, iso9660 as iso
import gdvcodec as gc, gdvgame8 as gg, gdvlz8 as lz

def load(name):
    return json.load(open(os.path.join(DATA, name), encoding='utf-8'))

def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha(p): return sha_bytes(open(p, 'rb').read())
def d64(s): return base64.b64decode(s)

def die(msg):
    print('\n[中止] %s' % msg)
    sys.exit(1)

def backup(p):
    bak = p + '.zhbak'
    if not os.path.exists(bak) and os.path.exists(p):
        shutil.copy2(p, bak)

# --------------------------------------------------------------------------- game dir discovery
def find_root(arg):
    cands = [arg] if arg else [os.getcwd(), APPDIR]
    for c in cands:
        for root in (c, os.path.join(c, '..')):
            root = os.path.abspath(root)
            if os.path.exists(os.path.join(root, 'Normality', 'NORM.EXE')):
                return root
            if os.path.exists(os.path.join(root, 'NORM.EXE')):
                return os.path.dirname(root) if os.path.basename(root) == 'Normality' \
                       else root
    die('找不到遊戲目錄（需含 Normality\\NORM.EXE 與 CD\\GDV）。請以遊戲根目錄為參數執行。')

# --------------------------------------------------------------------------- subtitle rendering
import numpy as np

def unpack_glyph(g):
    bits = np.unpackbits(np.frombuffer(d64(g['bits']), np.uint8).reshape(g['h'], -1), axis=1)
    return bits[:, :g['w']].astype(bool)

GLYPHS = {ch: (unpack_glyph(g), g['adv']) for ch, g in load('sub_glyphs.json').items()}
RP = load('render_params.json')

def line_bitmap(line):
    cells = [GLYPHS[ch] for ch in line]
    width = sum(adv for _, adv in cells) or 1
    grid = np.zeros((16, width), bool); x = 0
    for g, adv in cells:
        gw = min(16, width - x)
        grid[:, x:x+gw] |= g[:, :gw]
        x += adv
    return grid

def nearest(pal, rgb):
    pa = np.array(pal, np.int32)
    return int(((pa - np.array(rgb)) ** 2).sum(1).argmin())

def render_text(lines, w, hh, pal):
    IW = nearest(pal, (255, 255, 255)); IB = nearest(pal, (0, 0, 0))
    lbmp = [line_bitmap(ln) for ln in lines]
    blockw = max(b.shape[1] for b in lbmp)
    rows = []
    for i, b in enumerate(lbmp):
        pad = np.zeros((16, blockw), bool); off = (blockw - b.shape[1]) // 2
        pad[:, off:off+b.shape[1]] = b; rows.append(pad)
        if i < len(lbmp) - 1: rows.append(np.zeros((RP['SUB_LINEGAP'], blockw), bool))
    fill = np.vstack(rows)
    fill = np.repeat(np.repeat(fill, RP['SUB_YS'], 0), RP['SUB_XS'], 1)
    canvas = np.zeros((hh, w), bool)
    fh, fw = fill.shape
    px = max(0, (w - fw) // 2); py = max(0, hh - fh - RP['BOTTOM_MARGIN'])
    canvas[py:py+fh, px:px+fw] = fill[:hh-py, :w-px]
    m = canvas
    out = np.zeros_like(m)
    for dy in range(-RP['SUB_OUTLINE'], RP['SUB_OUTLINE'] + 1):
        for dx in range(-RP['SUB_OUTLINE'], RP['SUB_OUTLINE'] + 1):
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return m, (out & ~m), IW, IB

def rgb_to_native(frame_rgb, palette):
    pa = np.array(palette, np.int32)
    cols, inv = np.unique(frame_rgb.reshape(-1, 3), axis=0, return_inverse=True)
    d = ((cols[:, None, :].astype(np.int32) - pa[None, :, :]) ** 2).sum(2)
    return d.argmin(1).astype(np.uint8)[inv]

def decode_all(src):
    import subprocess, imageio_ffmpeg
    h, hdr, pkts, asz = gc.parse_packets(src); w, hh = h['width'], h['height']; fs = w * hh
    pal = list(h['pal']); pals = []
    for kind, data in pkts:
        if kind != 'v': continue
        flags = struct.unpack_from('<I', data, 0)[0]; comp = flags & 0xF; gb = gc.G(data); gb.le32()
        if comp in (0, 1):
            for i in range(256):
                r = gb.u8(); g = gb.u8(); b = gb.u8(); pal[i] = (r << 2, g << 2, b << 2)
        pals.append(list(pal))
    FF = imageio_ffmpeg.get_ffmpeg_exe()
    raw = subprocess.run([FF, '-v', 'error', '-i', src, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         stdout=subprocess.PIPE).stdout
    rgb = np.frombuffer(raw, np.uint8); nf = len(rgb) // (fs * 3)
    rgb = rgb[:nf * fs * 3].reshape(nf, hh * w, 3)
    n = min(nf, len(pals)); imgs = []
    for k in range(n):
        imgs.append(rgb_to_native(rgb[k], pals[k]).reshape(hh, w))
    while len(imgs) < len(pals): imgs.append(imgs[-1].copy())
    return h, hdr, pkts, imgs, pals, fs

def burn(src, subs):
    """Re-encode src GDV with the captions burned in. Mirrors the dev pipeline exactly."""
    h, hdr, pkts, imgs, pals, fs = decode_all(src); w, hh = h['width'], h['height']
    hdr10 = struct.unpack_from('<H', hdr, 0x10)[0]
    comps = [struct.unpack_from('<I', d, 0)[0] & 0xF for k, d in pkts if k == 'v']
    def is_verbatim(k): return 0 <= k < len(comps) and comps[k] in (0, 1)
    def active(idx):
        for c in subs:
            if c['s'] <= idx < c['e']: return c['lines']
        return None
    targets = []
    for k, im in enumerate(imgs):
        lines = active(k)
        if lines is None or is_verbatim(k):
            targets.append(im)
        else:
            m, outl, IW, IB = render_text(lines, w, hh, pals[k])
            t = im.copy(); t[outl] = IB; t[m] = IW; targets.append(t)
    first = min((c['s'] for c in subs), default=0)
    out_b = bytearray(hdr); vidx = 0; maxsz = 0; over = []
    for kind, data in pkts:
        if kind == 'a': out_b += data; continue
        comp = struct.unpack_from('<I', data, 0)[0] & 0xF
        if comp in (0, 1):
            out_b += struct.pack('<HH', 0x1305, len(data) - 4) + data; vidx += 1; continue
        if vidx >= first:
            tgt = targets[vidx].reshape(-1).tobytes()
            prevb = (targets[vidx-1] if vidx > 0 else np.zeros_like(imgs[0])).reshape(-1).tobytes()
            fd = lz.encode_delta_lz(tgt, prevb)
            dec, esi = gg.game_decode_8(fd, fs, prevb)
            assert dec == tgt and esi <= len(fd), 'frame %d validation failed' % vidx
            maxsz = max(maxsz, len(fd))
            if len(fd) > hdr10: over.append(vidx)
            out_b += struct.pack('<HH', 0x1305, len(fd)) + struct.pack('<I', 0x08) + fd
        else:
            out_b += struct.pack('<HH', 0x1305, len(data) - 4) + data
        vidx += 1
    if over:                                        # bump the frame-slot size (dev builds do too)
        struct.pack_into('<H', out_b, 0x10, maxsz)
    return bytes(out_b)

# --------------------------------------------------------------------------- steps
def main():
    root = find_root(sys.argv[1] if len(sys.argv) > 1 else None)
    game = os.path.join(root, 'Normality')
    hashes = load('hashes.json')
    print('遊戲目錄：%s' % root)

    # Videos: a full GOG install keeps them inside Normality\NORMAL.GOG (an ISO the game mounts as
    # the CD). The dev layout instead has them loose under CD\GDV\INTRO\. Detect which we're on.
    VID_RELS = [r for r in hashes['input'] if r.startswith('CD/GDV/INTRO/')]
    VID_NAMES = [os.path.basename(r)[:-4] for r in VID_RELS]
    ISO_PATH  = os.path.join(game, 'NORMAL.GOG')
    UNDO_PATH = ISO_PATH + '.zhundo'
    loose1 = os.path.join(root, 'CD', 'GDV', 'INTRO', VID_NAMES[0] + '.GDV')
    iso_mode = (not os.path.exists(loose1)) and os.path.exists(ISO_PATH)
    if not iso_mode and not os.path.exists(loose1):
        die('找不到影片：需要 Normality\\NORMAL.GOG（GOG 完整版）或 CD\\GDV\\INTRO\\ 資料夾。')
    # Re-running on an already-patched image: revert the ISO to pristine first, so verification and
    # re-burning start clean (the undo sidecar makes this a tiny, exact revert -- no 430MB backup).
    if iso_mode and os.path.exists(UNDO_PATH):
        print('偵測到先前的影片修補，先還原 NORMAL.GOG 為原始狀態 ...')
        iso.restore(ISO_PATH, UNDO_PATH)
    if iso_mode:
        iso_recs = iso.find_files(ISO_PATH, [n + '.GDV' for n in VID_NAMES])

    # ---- 0. verify every input --------------------------------------------------------------
    print('\n[1/6] 驗證原版檔案（SHA-256）...')
    for rel, want in hashes['input'].items():
        if rel in VID_RELS and iso_mode:                        # video: hash its extent in the ISO
            r = iso_recs.get(os.path.basename(rel).upper())
            if not r:
                die('NORMAL.GOG 內找不到 %s' % os.path.basename(rel))
            got = sha_bytes(iso.read_extent(ISO_PATH, r['lba'], r['size']))
            if got != want:
                die('NORMAL.GOG 內的 %s 與 GOG 原版不符（版本不同？）' % os.path.basename(rel))
            print('   OK  %s（NORMAL.GOG 內）' % rel); continue
        p = os.path.join(root, rel.replace('/', os.sep))
        if not os.path.exists(p):
            die('缺少檔案：%s' % rel)
        got = sha(p)
        if got != want:
            bak = p + '.zhbak'
            if os.path.exists(bak) and sha(bak) == want:
                print('   %s 已是中文版（發現 .zhbak 備份），改用備份為來源' % rel)
                shutil.copy2(bak, p)
            else:
                die('%s 與 GOG 原版不符（可能已被修改或版本不同）\n  期望 %s\n  實際 %s'
                    % (rel, want, got))
        print('   OK  %s' % rel)

    # ---- 1. NORM.EXE ------------------------------------------------------------------------
    print('\n[2/6] 修補 NORM.EXE ...')
    p = os.path.join(game, 'NORM.EXE')
    backup(p)
    d = bytearray(open(p, 'rb').read())
    for off, b in load('exe_patch.json'):
        d[off:off+len(d64(b))] = d64(b)
    open(p, 'wb').write(d)

    # ---- 2. LANGTC.DAT ----------------------------------------------------------------------
    print('[3/6] 產生 LANGTC.DAT（中文字串表 + 字型）...')
    lang = langdat.parse(os.path.join(game, 'LANG.DAT'))
    edits = {int(i): d64(b) for i, b in load('strings_zh.json').items()}
    table = langdat.rebuild(lang, edits)
    font = open(os.path.join(DATA, 'cjkfont.bin'), 'rb').read()
    open(os.path.join(game, 'LANGTC.DAT'), 'wb').write(table + font)

    # ---- 3. menu fonts ----------------------------------------------------------------------
    print('[4/6] 修補選單字型（GFX1/FONT*.MGL）...')
    for rel, runs in load('menu_fonts.json').items():
        p = os.path.join(game, rel.replace('/', os.sep))
        if not runs: continue
        backup(p)
        buf = bytearray(mgl.decompress_mgl(open(p, 'rb').read()))
        for off, b in runs:
            buf[off:off+len(d64(b))] = d64(b)
        open(p, 'wb').write(mgl.compress_store(bytes(buf)))

    # ---- 4. videos --------------------------------------------------------------------------
    print('[5/6] 重新編碼開場影片（燒錄字幕，約需數分鐘）...')
    subs = load('subtitles.json')
    burned = {}
    for name, caps in subs.items():
        print('   %s ...' % name, end='', flush=True)
        if iso_mode:                                  # source = the pristine extent inside the ISO
            r = iso_recs[name.upper() + '.GDV']
            tmp = os.path.join(game, '_zhtmp.gdv')
            open(tmp, 'wb').write(iso.read_extent(ISO_PATH, r['lba'], r['size']))
            out = burn(tmp, caps); os.remove(tmp)
        else:                                         # loose CD folder: back up, burn from backup
            p = os.path.join(root, 'CD', 'GDV', 'INTRO', name + '.GDV')
            backup(p)
            out = burn(p + '.zhbak', caps)
            open(p, 'wb').write(out)
        burned[name] = out
        print(' 完成（%d bytes）' % len(out))
    if iso_mode:                                      # splice all 5 subtitled videos into NORMAL.GOG
        print('   寫回 NORMAL.GOG（就地替換，可用 .zhundo 還原）...', end='', flush=True)
        iso.patch(ISO_PATH, {n + '.GDV': b for n, b in burned.items()}, UNDO_PATH)
        print(' 完成')

    # ---- 5. CONFIG.INI + verify -------------------------------------------------------------
    print('[6/6] 設定 Language=Chinese 並驗證輸出 ...')
    cfg = os.path.join(game, 'CONFIG.INI')
    if os.path.exists(cfg):
        backup(cfg)
        txt = open(cfg, 'r', encoding='ascii', errors='replace').read()
        if 'Language=Chinese' not in txt:
            import re
            txt2, n = re.subn(r'(?mi)^Language=.*$', 'Language=Chinese', txt)
            if not n: txt2 = txt.rstrip() + '\r\nLanguage=Chinese\r\n'
            open(cfg, 'w', encoding='ascii', errors='replace', newline='').write(txt2)
    ok = True
    iso_out = iso.find_files(ISO_PATH, [n + '.GDV' for n in VID_NAMES]) if iso_mode else {}
    for rel, want in hashes['output'].items():
        if rel in VID_RELS and iso_mode:              # verify by reading the spliced extent back
            r = iso_out[os.path.basename(rel).upper()]
            got = sha_bytes(iso.read_extent(ISO_PATH, r['lba'], r['size']))
            label = rel + '（NORMAL.GOG 內）'
        else:
            got = sha(os.path.join(root, rel.replace('/', os.sep)))
            label = rel
        st = 'OK ' if got == want else '!!MISMATCH'
        if got != want: ok = False
        print('   %s %s' % (st, label))
    if not ok:
        die('輸出驗證失敗 -- 請回報問題。可用 .zhbak / .zhundo 還原原版。')
    print('\n完成！所有輸出與開發版位元組完全一致。用 GOG 內建 DOSBox 直接啟動即可。')
    if iso_mode:
        print('（還原原版：把各個 .zhbak 檔改回原檔名；影片還原見 NORMAL.GOG.zhundo — '
              '重新執行本程式會自動先還原，或用 GOG 內建「驗證/修復」重下 NORMAL.GOG。）')
    else:
        print('（還原原版：把各個 .zhbak 檔改回原檔名即可。）')

if __name__ == '__main__':
    try:
        main()
    finally:
        # Packaged (double-clicked) EXE: keep the console open so the result is readable.
        if FROZEN:
            try: input('\n按 Enter 鍵結束。')
            except EOFError: pass

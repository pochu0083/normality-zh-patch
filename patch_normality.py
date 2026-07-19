#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normality（1996）繁體中文化補丁 / Traditional-Chinese patcher for Normality (GOG release).

用法 Usage:
    python patch_normality.py <遊戲根目錄>      # the folder that contains Normality\\NORM.EXE
    python patch_normality.py                  # 或直接在遊戲根目錄下執行

需求 Requirements: Python 3.9+（純標準函式庫，不需安裝任何套件）
（打包版 EXE 直接執行即可。）

原則：不散布任何原始遊戲內容。字串表與字型以「玩家自己的檔案 + 我們的翻譯資料」在本機重建，
事前以 SHA-256 驗證輸入、事後驗證輸出，並保留 .zhbak 備份可隨時還原。

影片完全不修改：開場旁白字幕（INTRO1/2/3）由遊戲引擎的原生字幕系統即時繪製（我們在
NORM.EXE 裡把它啟用），文字來自 LANGTC.DAT，因此不需要重新編碼影片、也不需要動 NORMAL.GOG。
"""
import sys, os, json, base64, hashlib, shutil

# When frozen by PyInstaller (onefile), our bundled data/engine live in the temp extraction dir
# (sys._MEIPASS), while the game to patch is wherever the .exe was dropped (dirname of the exe).
FROZEN = getattr(sys, 'frozen', False)
BUNDLE = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
APPDIR = os.path.dirname(sys.executable) if FROZEN else BUNDLE   # where to look for the game
DATA = os.path.join(BUNDLE, 'data')
sys.path.insert(0, os.path.join(BUNDLE, 'engine'))
import langdat, mgl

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
    die('找不到遊戲目錄（需含 Normality\\NORM.EXE）。請以遊戲根目錄為參數執行。')

# --------------------------------------------------------------------------- steps
def main():
    root = find_root(sys.argv[1] if len(sys.argv) > 1 else None)
    game = os.path.join(root, 'Normality')
    hashes = load('hashes.json')
    print('遊戲目錄：%s' % root)

    # ---- 0. verify every input --------------------------------------------------------------
    print('\n[1/5] 驗證原版檔案（SHA-256）...')
    for rel, want in hashes['input'].items():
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
    print('\n[2/5] 修補 NORM.EXE ...')
    p = os.path.join(game, 'NORM.EXE')
    backup(p)
    d = bytearray(open(p, 'rb').read())
    for off, b in load('exe_patch.json'):
        d[off:off+len(d64(b))] = d64(b)
    open(p, 'wb').write(d)

    # ---- 2. LANGTC.DAT ----------------------------------------------------------------------
    print('[3/5] 產生 LANGTC.DAT（中文字串表 + 字型）...')
    lang = langdat.parse(os.path.join(game, 'LANG.DAT'))
    edits = {int(i): d64(b) for i, b in load('strings_zh.json').items()}
    table = langdat.rebuild(lang, edits)
    font = open(os.path.join(DATA, 'cjkfont.bin'), 'rb').read()
    open(os.path.join(game, 'LANGTC.DAT'), 'wb').write(table + font)

    # ---- 3. menu fonts ----------------------------------------------------------------------
    print('[4/5] 修補選單字型（GFX1/FONT*.MGL）...')
    for rel, runs in load('menu_fonts.json').items():
        p = os.path.join(game, rel.replace('/', os.sep))
        if not runs: continue
        backup(p)
        buf = bytearray(mgl.decompress_mgl(open(p, 'rb').read()))
        for off, b in runs:
            buf[off:off+len(d64(b))] = d64(b)
        open(p, 'wb').write(mgl.compress_store(bytes(buf)))

    # ---- 4. CONFIG.INI + verify -------------------------------------------------------------
    print('[5/5] 設定 Language=Chinese 並驗證輸出 ...')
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
    for rel, want in hashes['output'].items():
        got = sha(os.path.join(root, rel.replace('/', os.sep)))
        st = 'OK ' if got == want else '!!MISMATCH'
        if got != want: ok = False
        print('   %s %s' % (st, rel))
    if not ok:
        die('輸出驗證失敗 -- 請回報問題。可用 .zhbak 檔案還原原版。')
    print('\n完成！所有輸出與開發版位元組完全一致。用 GOG 內建 DOSBox 直接啟動即可。')
    print('（還原原版：把各個 .zhbak 檔改回原檔名即可。影片未被修改。）')

if __name__ == '__main__':
    try:
        main()
    finally:
        # Packaged (double-clicked) EXE: keep the console open so the result is readable.
        if FROZEN:
            try: input('\n按 Enter 鍵結束。')
            except EOFError: pass

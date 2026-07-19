#!/usr/bin/env python3
"""Is the shipped patch data (../data/) in sync with the current dev build?

    py tools/check_patch_data.py

Compares each built game file (NORM.EXE, LANGTC.DAT, the menu fonts, the subtitled videos)
against the output hash that make_patch_data recorded in data/hashes.json when it last ran. Any
mismatch means that file's patch blob was extracted from a different build -> the data is STALE
and must be regenerated before publishing:

    (from ghidra_headless/)  py mkbuild.py plain
    (from here)              py tools/make_patch_data.py

Exit code 0 = fresh (safe to publish), 1 = stale, 2 = can't check (e.g. dump build installed).
Fast: only SHA-256s the current files; no re-encoding.
"""
import sys, os, json, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)
DEV  = os.path.dirname(PROJ)                    # dev repo root
DATA = os.path.join(PROJ, 'data')

# where each hashes.json key lives in the dev tree (CD videos sit under CD/GDV/INTRO/)
def resolve(rel):
    return os.path.join(DEV, rel.replace('/', os.sep))

def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()

def main():
    hp = os.path.join(DATA, 'hashes.json')
    if not os.path.exists(hp):
        print('no data/hashes.json -- run make_patch_data.py first'); return 2
    out = json.load(open(hp))['output']

    # dump-build guard: NORM.EXE's recorded hash is the PLAIN build; a dump build would false-alarm
    norm = resolve('Normality/NORM.EXE')
    if os.path.exists(norm) and b'KENT' in open(norm, 'rb').read():
        print('NORM.EXE is the DUMP build -- switch to plain (py mkbuild.py plain) to check.')
        return 2

    stale, missing = [], []
    for rel, want in sorted(out.items()):
        p = resolve(rel)
        if not os.path.exists(p):
            missing.append(rel); continue
        got = sha(p)
        mark = 'OK  ' if got == want else 'STALE'
        if got != want:
            stale.append(rel)
        print('  %-5s %s' % (mark, rel))

    if missing:
        print('\nmissing (can\'t compare): ' + ', '.join(missing))
    if stale:
        print('\n%d file(s) STALE -- the shipped patch would NOT produce the current build.' % len(stale))
        print('Regenerate:  py mkbuild.py plain   (from ghidra_headless/)')
        print('             py tools/make_patch_data.py   (from here)')
        return 1
    print('\nPatch data is in sync with the current build. Safe to publish.')
    return 0

if __name__ == '__main__':
    sys.exit(main())

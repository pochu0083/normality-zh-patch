"""Round-trip test for engine/iso9660: patch a copy of NORMAL.GOG with the burned videos, verify
each record reads back correctly, then restore and confirm byte-identical to pristine.
    py tools/test_iso.py <path-to-NORMAL.GOG-copy> <dir-with-*_sub.GDV>"""
import sys, os, hashlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'engine'))
import iso9660 as iso

ISO, GDVDIR = sys.argv[1], sys.argv[2]
sha = lambda b: hashlib.sha256(b).hexdigest()
orig = open(ISO, 'rb').read(); orig_sha = sha(orig); orig_size = len(orig); del orig

repl = {n + '.GDV': open(os.path.join(GDVDIR, n + '_sub.GDV'), 'rb').read()
        for n in ('INTRO1', 'INTRO2', 'INTRO3', 'ONEDAY', 'CREDITS')}
undo = ISO + '.zhundo'
iso.patch(ISO, repl, undo)
print('patched: new size %d (+%d bytes)' % (os.path.getsize(ISO), os.path.getsize(ISO) - orig_size))

files = iso.find_files(ISO, repl.keys()); allok = True
for n, data in repl.items():
    r = files[n]
    got = iso.read_extent(ISO, r['lba'], r['size'])
    ok = r['size'] == len(data) and sha(got) == sha(data)
    allok &= ok
    print('  %-12s lba=%-7d size=%d  reads-back-correct=%s' % (n, r['lba'], r['size'], ok))
print('ALL REPOINTED CORRECTLY:', allok)

# idempotency: patch again (sidecar exists -> should restore-then-repatch cleanly)
iso.patch(ISO, repl, undo)
files2 = iso.find_files(ISO, repl.keys())
print('IDEMPOTENT (re-patch reads back correct):',
      all(sha(iso.read_extent(ISO, files2[n]['lba'], files2[n]['size'])) == sha(repl[n]) for n in repl))

iso.restore(ISO, undo)
print('RESTORE byte-identical to pristine:', sha(open(ISO, 'rb').read()) == orig_sha,
      '| sidecar removed:', not os.path.exists(undo))

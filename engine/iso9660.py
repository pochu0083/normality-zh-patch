"""Minimal, surgical ISO-9660 editor for swapping a few files inside NORMAL.GOG in place.

The GOG release ships its videos inside NORMAL.GOG (an ISO-9660 image DOSBox mounts as the CD).
To burn subtitles we must replace 5 files inside it. A full ISO rebuild is unnecessary and risky;
instead we do the least-invasive edit that a standard ISO reader (DOSBox) honours:

  * APPEND each replacement file's bytes at the end of the image, sector-aligned, to a new extent.
  * REPOINT that file's directory record (extent LBA + data length) to the new extent.
  * Bump the Primary Volume Descriptor's volume-space size.

Directory records carry the file location, so the reader follows the repoint; the old extents
become dead space. Only file records move -- path tables (which address *directory* extents) are
untouched. Restore needs no 430 MB backup: a tiny sidecar records the original record bytes +
volume size + original length, and restore rewrites those and truncates the appended tail.
"""
import struct, os

SEC = 2048

def _lu32(b, off): return struct.unpack_from('<I', b, off)[0]

def _both_u32(v):
    """ISO-9660 'both byte order' u32: little then big."""
    return struct.pack('<I', v) + struct.pack('>I', v)

def _read(f, lba, nbytes):
    f.seek(lba * SEC)
    return f.read(nbytes)

def find_files(path, targets):
    """Walk the directory tree; return {BASENAME.EXT: {'rec_off','lba','size'}} for names in
    `targets` (upper-case, no version suffix). Reads only the directory sectors it needs."""
    targets = {t.upper() for t in targets}
    out = {}
    with open(path, 'rb') as f:
        pvd = _read(f, 16, SEC)
        if pvd[1:6] != b'CD001':
            raise ValueError('not an ISO-9660 image (no CD001 at sector 16)')
        root = pvd[156:156 + 34]
        root_lba, root_size = _lu32(root, 2), _lu32(root, 10)
        seen = set()
        stack = [(root_lba, root_size)]
        while stack:
            lba, size = stack.pop()
            if lba in seen:
                continue
            seen.add(lba)
            nsec = (size + SEC - 1) // SEC
            data = _read(f, lba, nsec * SEC)
            p = 0
            while p < len(data):
                rlen = data[p]
                if rlen == 0:                      # records never span a sector
                    p = ((p // SEC) + 1) * SEC
                    continue
                rec = data[p:p + rlen]
                ext_lba, dlen = _lu32(rec, 2), _lu32(rec, 10)
                flags, nlen = rec[25], rec[32]
                name = rec[33:33 + nlen]
                rec_off = lba * SEC + p
                if nlen == 1 and name in (b'\x00', b'\x01'):
                    pass                            # '.' / '..'
                elif flags & 0x02:                  # subdirectory
                    stack.append((ext_lba, dlen))
                else:
                    base = name.split(b';')[0].decode('latin1').upper()
                    if base in targets:
                        out[base] = {'rec_off': rec_off, 'lba': ext_lba, 'size': dlen}
                p += rlen
    return out

def read_extent(path, lba, size):
    with open(path, 'rb') as f:
        return _read(f, lba, size)

def _pvd_volspace_off():
    return 16 * SEC + 80                            # PVD @ sector 16, volume space size @ +80

def patch(path, replacements, undo_path):
    """replacements: {BASENAME.EXT: new_bytes}. Appends each, repoints its record, updates the PVD.
    Writes `undo_path` (small) so restore() can revert without a full backup. Idempotent: if an
    undo sidecar already exists it is applied first, so we always start from the pristine image."""
    if os.path.exists(undo_path):
        restore(path, undo_path)
    files = find_files(path, replacements.keys())
    missing = set(replacements) - set(files)
    if missing:
        raise KeyError('files not found in image: %s' % ', '.join(sorted(missing)))
    with open(path, 'r+b') as f:
        f.seek(0, os.SEEK_END)
        orig_len = f.tell()
        if orig_len % SEC:                          # start appends on a sector boundary
            f.write(b'\x00' * (SEC - orig_len % SEC))
        undo = {'orig_len': orig_len, 'recs': {}}
        f.seek(_pvd_volspace_off())
        undo['volspace'] = f.read(8).hex()         # original both-endian volume space
        for name, data in replacements.items():
            rec = files[name]
            # save originals for restore
            f.seek(rec['rec_off'] + 2)
            undo['recs'][name] = {'rec_off': rec['rec_off'], 'bytes': f.read(16).hex()}
            # append the new extent, sector-aligned
            f.seek(0, os.SEEK_END)
            new_lba = f.tell() // SEC
            f.write(data)
            if len(data) % SEC:
                f.write(b'\x00' * (SEC - len(data) % SEC))
            # repoint the directory record: extent LBA (+2) and data length (+10), both-endian
            f.seek(rec['rec_off'] + 2);  f.write(_both_u32(new_lba))
            f.seek(rec['rec_off'] + 10); f.write(_both_u32(len(data)))
        # bump PVD volume space to the new total sector count
        f.seek(0, os.SEEK_END)
        total_sec = f.tell() // SEC
        f.seek(_pvd_volspace_off()); f.write(_both_u32(total_sec))
    import json
    json.dump(undo, open(undo_path, 'w'))

def restore(path, undo_path):
    """Revert a patch() using the sidecar: rewrite original record bytes + volume space, truncate."""
    import json
    undo = json.load(open(undo_path))
    with open(path, 'r+b') as f:
        for name, r in undo['recs'].items():
            f.seek(r['rec_off'] + 2); f.write(bytes.fromhex(r['bytes']))
        f.seek(_pvd_volspace_off()); f.write(bytes.fromhex(undo['volspace']))
        f.truncate(undo['orig_len'])
    os.remove(undo_path)

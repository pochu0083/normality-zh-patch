# Greedy comp-8 LZ encoder (DELTA over prev frame) for Normality GDV.
# Uses ONLY byte-aligned opcodes to avoid fragile bitstream interleaving:
#   tag1 skip            -> unchanged run (target==prev), leaves buffer
#   tag0-bit0 literal    -> single changed byte
#   tag3 form-1 copy     -> back-ref copy, length 6..13, dist 1..4096
#       decoder (NORM.EXE 0x401b7, b&0x80==0): length=(b>>4)+6; o1=b&0xF;
#       off=(o1<<8)|nextbyte; src=edi+off-0x1000  => dist=4096-off, b=(length-6)<<4|o1
# Validated against gdvgame8.game_decode_8 by the caller.
import gdvcodec as gc
WIN=4096; MAXC=77; MINC=6   # form-1 copies len 6..13 (byte-aligned); form-2 len 14..77 (4 bitstream bits)
BYTE_ALIGNED_ONLY=False     # diagnostic toggle; keep False (full opcode set)

def _skip(ops, run):
    while run>=2:
        if run<=17: ops.append(('bits',1,2)); ops.append(('bits',0,1)); ops.append(('bits',run-2,4)); run=0
        elif run<=145: ops.append(('bits',1,2)); ops.append(('bits',1,1)); ops.append(('lit',run-18)); run=0
        else:
            take=min(run,0x7fff+146); bb=0x80|(((take-146)>>8)&0x7f); nb=(take-146)&0xff
            ops.append(('bits',1,2)); ops.append(('bits',1,1)); ops.append(('lit',bb)); ops.append(('lit',nb)); run-=take
    return run   # 0 or 1 leftover

def _lit(ops, b):
    ops.append(('bits',0,2)); ops.append(('bits',0,1)); ops.append(('lit',b))

def _copy(ops, dist, length):
    # Choose the cheapest comp-8 copy opcode for (dist,length). Returns the length actually emitted.
    off=WIN-dist                      # 0..4095
    if length>=14 and not BYTE_ALIGNED_ONLY:   # tag3 form-2: len 14..77
        length=min(length,77)
        ops.append(('bits',3,2)); ops.append(('lit',(length+0x72)&0xFF))
        ops.append(('bits',(off>>8)&0xF,4)); ops.append(('lit',off&0xFF)); return length
    if length>=6:                     # tag3 form-1: len 6..13 (byte-aligned)
        length=min(length,13)
        ops.append(('bits',3,2)); ops.append(('lit',((length-6)&0xF)<<4 | ((off>>8)&0xF))); ops.append(('lit',off&0xFF))
        return length
    if BYTE_ALIGNED_ONLY:
        return 0                      # no short (bit-interleaved) copies -> caller emits literal
    # short copies: tag2. sub0(len3) needs off<=0xf80 (dist>=128); sub1/2(len4/5) any dist.
    if length>=4:                     # tag2 sub=length-3  (len 4,5)
        length=min(length,5); sub=length-3
        ops.append(('bits',2,2)); ops.append(('bits',sub,2)); ops.append(('bits',(off>>8)&0xF,4)); ops.append(('lit',off&0xFF))
        return length
    if length==3 and dist>=128:       # tag2 sub0 len3, off<=0xf80
        ops.append(('bits',2,2)); ops.append(('bits',0,2)); ops.append(('bits',(off>>8)&0xF,4)); ops.append(('lit',off&0xFF))
        return 3
    if length>=2 and dist<=128:       # tag2 sub3 near copy: len 2..3, dist 1..128
        length=min(length,3)
        ops.append(('bits',2,2)); ops.append(('bits',3,2)); ops.append(('lit',((length-2)<<7)|((dist-1)&0x7F)))
        return length
    return 0                          # not encodable as a copy -> caller emits literal

def encode_delta_lz(target, prev):
    n=len(target); ops=[]; i=0
    H={}; CHAIN=[-1]*n
    def add(p):
        if p+3<=n:
            k=target[p]|(target[p+1]<<8)|(target[p+2]<<16)
            CHAIN[p]=H.get(k,-1); H[k]=p
    def find_match(pos):
        if pos+3>n: return (0,0)
        k=target[pos]|(target[pos+1]<<8)|(target[pos+2]<<16)
        p=H.get(k,-1); bl=0; bd=0; tries=0; maxl=min(MAXC,n-pos)
        while p>=0 and tries<256:
            dist=pos-p
            if dist>WIN: break
            l=0
            while l<maxl and target[p+l]==target[pos+l]: l+=1
            if l>bl or (l==bl and dist<bd): bl=l; bd=dist
            if l>=maxl: break
            p=CHAIN[p]; tries+=1
        return (bl,bd)
    while i<n:
        if target[i]==prev[i]:
            j=i+1
            while j<n and target[j]==prev[j]: j+=1
            run=j-i
            if run>=2:
                leftover=_skip(ops, run)
                end=j-leftover
                while i<end: add(i); i+=1
                if leftover:    # single unchanged byte -> literal (skip can't do len1)
                    _lit(ops, target[i]); add(i); i+=1
                continue
        best_len,best_dist=find_match(i)
        if best_len>=3:
            got=_copy(ops, best_dist, best_len)
            if got>=2:
                for _ in range(got): add(i); i+=1
                continue
        _lit(ops, target[i]); add(i); i+=1
    ops+=[('bits',1,2),('bits',0,1),('bits',0,4)]   # terminal overshoot skip
    return gc._t8_encode(ops)

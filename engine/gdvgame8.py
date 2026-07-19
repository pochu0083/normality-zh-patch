# Byte-faithful re-implementation of the GAME's comp-8 decoder (NORM.EXE VA 0x40150).
# Purpose: validate that a comp-8 frame's data is consumed EXACTLY (esi lands on the next
# packet) under the game's `while edi<=end` loop, so the streaming player stays in sync.
MASK32 = 0xFFFFFFFF
def _ror32(v,c): c&=31; return ((v>>c)|(v<<(32-c)))&MASK32
def _rol32(v,c): c&=31; return ((v<<c)|(v>>(32-c)))&MASK32

class R8:
    __slots__=('d','esi','edx','bl')
    def __init__(s,d):
        s.d=d; s.edx=d[0]|(d[1]<<8)|(d[2]<<16)|(d[3]<<24); s.esi=4; s.bl=16
    def bits(s,n):
        val=s.edx&((1<<n)-1); s.edx=(s.edx>>n)&MASK32; s.bl-=n
        if s.bl<=0:
            s.bl+=16; cl=s.bl
            s.edx=_ror32(s.edx,cl)
            w=s.d[s.esi]|(s.d[s.esi+1]<<8); s.esi+=2
            s.edx=(s.edx&0xFFFF0000)|w
            s.edx=_rol32(s.edx,cl)
        return val
    def byte(s):
        b=s.d[s.esi]; s.esi+=1; return b

def game_decode_8(data, framesize, prev=None, skip=0):
    # Mirrors the asm exactly. Output buffer has a 4096 history preamble; pixels at [0x1000..].
    # `prev` (bytes len framesize) primes the persistent buffer so DELTA frames (skip=leave) decode
    # correctly; pass None for a full frame over a zeroed buffer. `skip` = flags>>8 (start offset).
    # Returns (image_bytes_len_framesize, esi_consumed).
    PRE=0x1000
    out=bytearray(PRE+framesize+64)   # +64 slack for legal overshoot
    if prev is not None:
        out[PRE:PRE+framesize]=prev
    r=R8(data); edi=PRE+skip; end=PRE+framesize
    while edi<=end:
        tag=r.bits(2)
        if tag==0:
            if r.bits(1)==0:
                out[edi]=r.byte(); edi+=1                      # single literal
            else:
                length=2; cl=1; mask=1
                while True:
                    v=r.bits(cl)
                    length+=v
                    if v!=mask: break
                    cl+=1; mask=mask*2+1
                for _ in range(length): out[edi]=r.byte(); edi+=1
        elif tag==1:
            if r.bits(1)==0:
                edi+=r.bits(4)+2                                # skip 2..17
            else:
                b=r.byte()
                if b<0x80: edi+=b+0x12                          # skip 18..145
                else:
                    hi=((b<<1)&0xff)<<7; edi+=(hi|r.byte())+0x92 # skip 146..
        elif tag==2:
            sub=r.bits(2)
            if sub==3:                                          # 0x403c2 near-copy / prev-RLE
                b=r.byte(); carry=(b>>7)&1; length=2+carry; off7=b&0x7f
                if off7==0:
                    c=out[edi-1]
                    for _ in range(length): out[edi]=c; edi+=1
                else:
                    src=edi-1-off7
                    for _ in range(length): out[edi]=out[src]; edi+=1; src+=1
            else:
                off=(r.bits(4)<<8)|r.byte()
                if sub==0 and off>0xF80:                        # 0x403eb word-RLE / exit
                    if (off&0xff)==0xff: break                  # 0x403ed exit (clc)
                    v=off&0x7f; length=(v&0xf)+2; ro=(v>>4)+1   # words; word at edi-ro
                    w0=out[edi-ro]; w1=out[edi-ro+1]
                    for _ in range(length): out[edi]=w0; out[edi+1]=w1; edi+=2
                elif off==0xFFF:                                # 0x403ae prev-byte RLE
                    length=sub+3; c=out[edi-1]
                    for _ in range(length): out[edi]=c; edi+=1
                else:                                           # 0x40396 normal LZ copy
                    length=sub+3; src=edi+off-0x1000
                    for _ in range(length): out[edi]=out[src]; edi+=1; src+=1
        else:  # tag3 use8 LZ
            b=r.byte()
            if (b&0xC0)==0xC0:
                length=(b&0x3F)+8; off=(r.bits(4)<<8)+r.byte()+1; src=edi-off
            else:
                if (b&0x80)==0: length=(b>>4)+6; o1=b&0xF
                else: length=(b&0x3F)+14; o1=r.bits(4)
                off=(o1<<8)+r.byte()-0x1000; src=edi+off
            for _ in range(length): out[edi]=out[src]; edi+=1; src+=1
    return bytes(out[PRE:PRE+framesize]), r.esi

# Gremlin GDV codec (decode), ported from ffmpeg libavcodec/gdv.c + libavformat/gdv.c
import struct
PREAMBLE = 4096

class G:  # byte stream cursor over a bytes object
    def __init__(s,b,pos=0): s.b=b; s.p=pos
    def u8(s):
        v=s.b[s.p]; s.p+=1; return v
    def le16(s):
        v=s.b[s.p]|(s.b[s.p+1]<<8); s.p+=2; return v
    def le32(s):
        v=struct.unpack_from('<I',s.b,s.p)[0]; s.p+=4; return v
    def left(s): return len(s.b)-s.p

class PB:  # put-byte into a mutable bytearray (the frame buffer), with seek/tell
    def __init__(s,buf): s.buf=buf; s.p=0
    def skip(s,n): s.p+=n
    def put(s,v): s.buf[s.p]=v&0xff; s.p+=1
    def left(s): return len(s.buf)-s.p

def lz_copy(pb, buf, offset, length):
    if offset==-1:
        c=buf[pb.p-1]
        for _ in range(length): pb.put(c)
    elif offset<0:
        st=pb.p-(-offset)
        for i in range(length): pb.put(buf[st+i])
    else:
        st=pb.p+offset
        for i in range(length): pb.put(buf[st+i])

class Bits8:
    __slots__=('q','f')
    def __init__(s): s.q=0; s.f=0
def read_bits2(bb,gb):
    if bb.f==0: bb.q|=gb.u8(); bb.f=8
    res=bb.q>>6; bb.q=(bb.q<<2)&0xff; bb.f-=2; return res

class Bits32:
    __slots__=('q','f')
def fill32(gb):
    b=Bits32(); b.q=gb.le32(); b.f=32; return b
def read_bits32(bb,gb,n):
    res=bb.q&((1<<n)-1); bb.q>>=n; bb.f-=n
    if bb.f<=16: bb.q|=gb.le16()<<bb.f; bb.f+=16
    return res

def decompress_2(gb, frame):
    buf=frame; pb=PB(buf); bb=Bits8()
    pb.skip(PREAMBLE)
    for c in range(256):
        for i in range(16): buf[c*16+i]=c
    while pb.left()>0 and gb.left()>0:
        tag=read_bits2(bb,gb)
        if tag==0: pb.put(gb.u8())
        elif tag==1:
            b=gb.u8(); length=(b&0xF)+3; top=(b>>4)&0xF; off=(gb.u8()<<4)+top-4096
            lz_copy(pb,buf,off,length)
        elif tag==2:
            length=gb.u8()+2; pb.skip(length)
        else: break

def decompress_5(gb, frame, skip):
    buf=frame; pb=PB(buf); bb=Bits8()
    pb.skip(skip+PREAMBLE)
    while pb.left()>0 and gb.left()>0:
        tag=read_bits2(bb,gb)
        if gb.left()<1: return
        if tag==0: pb.put(gb.u8())
        elif tag==1:
            b=gb.u8(); length=(b&0xF)+3; top=b>>4; off=(gb.u8()<<4)+top-4096
            lz_copy(pb,buf,off,length)
        elif tag==2:
            b=gb.u8()
            if b==0: return
            length=b if b!=0xFF else gb.le16(); pb.skip(length+1)
        else:
            b=gb.u8(); length=(b&3)+2; off=-(b>>2)-1; lz_copy(pb,buf,off,length)

def decompress_68(gb, frame, skip, use8):
    buf=frame; pb=PB(buf); pb.skip(skip+PREAMBLE); bb=fill32(gb)
    while pb.left()>0 and gb.left()>0:
        tag=read_bits32(bb,gb,2)
        if tag==0:
            if read_bits32(bb,gb,1)==0: pb.put(gb.u8())
            else:
                length=2; lbits=0
                while True:
                    lbits+=1; val=read_bits32(bb,gb,lbits); length+=val
                    if val!=((1<<lbits)-1): break
                for _ in range(length): pb.put(gb.u8())
        elif tag==1:
            if read_bits32(bb,gb,1)==0: length=read_bits32(bb,gb,4)+2
            else:
                bb2=gb.u8()
                length=(bb2+18) if (bb2&0x80)==0 else (((bb2&0x7F)<<8)+gb.u8()+146)
            pb.skip(length)
        elif tag==2:
            sub=read_bits32(bb,gb,2)
            if sub!=3:
                top=read_bits32(bb,gb,4)<<8; offs=top+gb.u8()
                if sub!=0 or offs<=0xF80:
                    lz_copy(pb,buf,offs-4096,sub+3)
                else:
                    if offs==0xFFF: return
                    ro=((offs>>4)&7)+1; length=((offs&0xF)+2)*2
                    c1=buf[pb.p-ro]; c2=buf[pb.p-ro+1]
                    for _ in range(length//2): pb.put(c1); pb.put(c2)
            else:
                b=gb.u8(); off=(b&0x7F)+1; length=2 if (b&0x80)==0 else 3; lz_copy(pb,buf,-off,length)
        else:
            if use8:
                b=gb.u8()
                if (b&0xC0)==0xC0:
                    length=(b&0x3F)+8; q=read_bits32(bb,gb,4); off=(q<<8)+gb.u8()+1
                else:
                    if (b&0x80)==0: length=(b>>4)+6; o1=b&0xF
                    else: length=(b&0x3F)+14; o1=read_bits32(bb,gb,4)
                    off=(o1<<8)+gb.u8()-4096
            else:
                b=gb.u8()
                length=(gb.u8()+21) if (b>>4)==0xF else (b>>4)+6
                o1=b&0xF; off=(o1<<8)+gb.u8()-4096
            lz_copy(pb,buf,off,length)

def parse_header(d):
    assert struct.unpack_from('<I',d,0)[0]==0x29111994, 'bad magic'
    size_id=struct.unpack_from('<H',d,4)[0]; nframes=struct.unpack_from('<H',d,6)[0]
    fps=struct.unpack_from('<H',d,8)[0]; snd=struct.unpack_from('<H',d,10)[0]
    p=12; sr=0
    if snd&1: sr=struct.unpack_from('<H',d,12)[0]; p=14  # audio rate; but skip semantics differ
    else: p=14
    vid_depth=struct.unpack_from('<H',d,14)[0]
    width=struct.unpack_from('<H',d,20)[0]; height=struct.unpack_from('<H',d,22)[0]
    o=24; pal=[]
    if vid_depth&1:
        for i in range(256):
            r,g,b=d[o],d[o+1],d[o+2]; o+=3; pal.append((r<<2,g<<2,b<<2))
    return dict(size_id=size_id,nframes=nframes,fps=fps,snd=snd,vid_depth=vid_depth,
                width=width,height=height,pal=pal,data_off=o)

def decode(path, dump_first=None):
    d=open(path,'rb').read(); h=parse_header(d)
    w,hh=h['width'],h['height']; fs=w*hh+PREAMBLE
    frame=bytearray(fs); pal=list(h['pal']); pos=h['data_off']; frames=[]
    while pos+4<=len(d):
        if d[pos]|(d[pos+1]<<8)!=0x1305: break
        size=d[pos+2]|(d[pos+3]<<8); pkt=d[pos+4:pos+4+4+size]; pos+=4+4+size
        gb=G(pkt); flags=gb.le32(); comp=flags&0xF
        if flags&0x40:
            for i in range(PREAMBLE,fs): frame[i]=0
        if comp in (0,1):
            if comp==1:
                for i in range(PREAMBLE,fs): frame[i]=0
            for i in range(256):
                r=gb.u8();g=gb.u8();b=gb.u8(); pal[i]=(r<<2,g<<2,b<<2)
        elif comp==2: decompress_2(gb,frame)
        elif comp==3: pass
        elif comp==5: decompress_5(gb,frame,flags>>8)
        elif comp==6: decompress_68(gb,frame,flags>>8,0)
        elif comp==8: decompress_68(gb,frame,flags>>8,1)
        # extract image (ignore scale flags for now)
        img=bytes(frame[PREAMBLE:PREAMBLE+w*hh])
        frames.append((img,list(pal),comp))
    if dump_first is not None and frames:
        img,p,_=frames[0]
        import numpy as np, cv2
        a=np.frombuffer(img,dtype=np.uint8).reshape(hh,w)
        palarr=np.array(p,dtype=np.uint8)  # (256,3) RGB
        rgb=palarr[a]  # (h,w,3)
        cv2.imwrite(dump_first, rgb[:,:,::-1])  # RGB->BGR
    return h,frames

# ---- ENCODER (type 5, RLE via lz_copy off=-1) ----
def encode_frame_5(image):
    # produce decompress_5 payload (after the le32 flags) that reconstructs `image` (full frame,
    # no reliance on prior buffer state). ops: tag0=literal(c); tag1=run of prev byte (len 3..18);
    # tag3=short run (len 2..5). off=-1 repeats the previous output byte.
    ops=[]; n=len(image); i=0
    while i<n:
        c=image[i]; j=i+1
        while j<n and image[j]==c: j+=1
        runlen=j-i
        ops.append((0, bytes([c]))); i=j; runlen-=1
        while runlen>0:
            if runlen>=3:
                l=min(18,runlen); ops.append((1, bytes([0xF0|(l-3),0xFF]))); runlen-=l
            elif runlen>=2:
                l=min(5,runlen); b=(l-2)&3; ops.append((3, bytes([b]))); runlen-=l
            else:
                ops.append((0, bytes([c]))); runlen-=1
    out=bytearray()
    for k in range(0,len(ops),4):
        grp=ops[k:k+4]; tb=0
        for gi,(tag,_) in enumerate(grp): tb|=tag<<(6-2*gi)
        out.append(tb)
        for _,operand in grp: out+=operand
    return bytes(out)

def build_gdv(hdr_bytes_24_plus_pal, frames_payload):
    # frames_payload: list of (flags:int, data:bytes). Container: marker 0x1305 + u16 size + flags(le32)+data
    out=bytearray(hdr_bytes_24_plus_pal)
    for flags,data in frames_payload:
        size=len(data)
        assert size<65536, 'frame too big for u16 size: %d'%size
        out+=struct.pack('<HH', 0x1305, size)
        out+=struct.pack('<I', flags)
        out+=data
    return bytes(out)

def reencode(path, frame_overrides=None):
    # decode, then re-encode: frame0 -> type5 RLE of (overridden) image; 'no-change' frames -> type3.
    d=open(path,'rb').read(); h,frames=decode(path)
    hdr=d[:h['data_off']]  # 24-byte header + palette, verbatim
    payload=[]
    for idx,(img,pal,comp) in enumerate(frames):
        im=img
        if frame_overrides and idx in frame_overrides: im=frame_overrides[idx]
        if idx==0 or (frame_overrides and idx in frame_overrides):
            data=encode_frame_5(im); payload.append((0x05, data))
        else:
            payload.append((0x03, b''))   # no change
    return build_gdv(hdr, payload), h

# ---- ENCODER type 8 (decompress_68 use8=1): clear buffer (flag 0x40) then skip-black + literal-nonblack ----
def _t8_ops_for_image(image):
    ops=[]  # ('bits',value,n) or ('lit',byte)
    n=len(image); i=0
    while i<n:
        c=image[i]
        if c==0:
            j=i+1
            while j<n and image[j]==0: j+=1
            run=j-i
            while run>=2:
                if run<=17:
                    ops.append(('bits',1,2)); ops.append(('bits',0,1)); ops.append(('bits',run-2,4)); run=0
                elif run<=145:
                    ops.append(('bits',1,2)); ops.append(('bits',1,1)); ops.append(('lit',run-18)); run=0
                else:
                    take=min(run, 0x7fff+146)
                    bb=0x80|(((take-146)>>8)&0x7f); nb=(take-146)&0xff
                    ops.append(('bits',1,2)); ops.append(('bits',1,1)); ops.append(('lit',bb)); ops.append(('lit',nb)); run-=take
            if run==1:  # leftover single black -> literal 0
                ops.append(('bits',0,2)); ops.append(('bits',0,1)); ops.append(('lit',0))
            i=j
        else:
            ops.append(('bits',0,2)); ops.append(('bits',0,1)); ops.append(('lit',c)); i+=1
    return ops

def _t8_encode(ops):
    bitstream=[]; seq=[]
    for op in ops:
        if op[0]=='bits':
            _,v,nb=op
            for k in range(nb): bitstream.append((v>>k)&1)
            seq.append(('r',nb))
        else: seq.append(('l',op[1]))
    out=bytearray(); pos=[0]
    def chunk(nbytes):
        for _ in range(nbytes):
            byte=0
            for b in range(8):
                if pos[0]<len(bitstream): byte|=bitstream[pos[0]]<<b
                pos[0]+=1
            out.append(byte)
    chunk(4); fill=32
    for s in seq:
        if s[0]=='r':
            fill-=s[1]
            if fill<=16: chunk(2); fill+=16
        else: out.append(s[1])
    # pad so any trailing reads have data (decoder stops at pb full, but ensure bits flushed)
    while pos[0]<len(bitstream): chunk(2)
    return bytes(out)

def encode_frame_8(image, terminate=True):
    ops=_t8_ops_for_image(image)
    if terminate:
        # terminal tag1-bit0 skip(2): pushes edi past `end` so the game's `while edi<=end`
        # loop exits cleanly without reading slot leftover as a phantom op.
        ops+=[('bits',1,2),('bits',0,1),('bits',0,4)]
    return _t8_encode(ops)   # use with flags = 0x08

def reencode8(path, frame_overrides=None):
    d=open(path,'rb').read(); h,frames=decode(path); hdr=d[:h['data_off']]; payload=[]
    for idx,(img,pal,comp) in enumerate(frames):
        im=img
        if frame_overrides and idx in frame_overrides: im=frame_overrides[idx]
        if idx==0 or (frame_overrides and idx in frame_overrides):
            payload.append((0x08, encode_frame_8(im)))   # comp8, no clear (rely on pre-zeroed buf)
        else:
            payload.append((0x03, b''))
    return build_gdv(hdr, payload), h

# ---- ENCODER type 2 (decompress_2: read_bits2 MSB-first, tag0=lit tag1=LZ tag2=skip tag3=end) ----
def encode_frame_2(image):
    # skip-black (tag2) + literal-nonblack (tag0). relies on the image region being pre-zeroed (=black),
    # exactly like the originals. tags packed 4/control-byte MSB-first; each op has a 1-byte operand.
    ops=[]; n=len(image); i=0
    while i<n:
        c=image[i]
        if c==0:
            j=i+1
            while j<n and image[j]==0: j+=1
            run=j-i
            while run>=2:
                ln=min(257,run); ops.append((2, ln-2)); run-=ln
            if run==1: ops.append((0,0))   # single black -> literal 0
            i=j
        else:
            ops.append((0,c)); i+=1
    out=bytearray()
    for k in range(0,len(ops),4):
        grp=ops[k:k+4]; tb=0
        for gi,(tag,_) in enumerate(grp): tb|=tag<<(6-2*gi)
        out.append(tb)
        for _,operand in grp: out.append(operand&0xff)
    return bytes(out)

def parse_packets(path):
    d=open(path,'rb').read(); h=parse_header(d)
    snd=h['snd']; aud_sz=0
    if snd&1:
        import struct as _s
        sr=_s.unpack_from('<H',d,12)[0]; ch=1+(1 if snd&2 else 0)
        aud_sz=(sr//h['fps'])*ch*(1+(1 if snd&4 else 0))//(1+(1 if snd&8 else 0))
    pos=h['data_off']; pkts=[]; is_audio=(snd&1)!=0
    while pos+4<=len(d):
        if is_audio and aud_sz:
            pkts.append(('a', d[pos:pos+aud_sz])); pos+=aud_sz; is_audio=False
        else:
            if d[pos]|(d[pos+1]<<8)!=0x1305: break
            size=d[pos+2]|(d[pos+3]<<8); fd=d[pos+4:pos+4+4+size]; pos+=4+4+size
            pkts.append(('v', fd)); is_audio=(snd&1)!=0
    return h, d[:h['data_off']], pkts, aud_sz

def reencode2_passthrough(path, frame_overrides=None, clear_override=False):
    # Re-emit audio and NON-overridden video frames VERBATIM (preserves the real animation +
    # delta chain). Only frames in frame_overrides are re-encoded as type-2 from the given image.
    # clear_override: set flag 0x40 on overridden frames so the game zeroes the buffer first
    # (use when the override image is a full frame rather than a delta on the prior buffer).
    import struct as _s
    h,hdr,pkts,aud_sz = parse_packets(path)
    out=bytearray(hdr); vidx=0
    for kind,data in pkts:
        if kind=='a':
            out+=data
        else:
            if frame_overrides and vidx in frame_overrides:
                fdata=encode_frame_2(frame_overrides[vidx])
                flg=0x42 if clear_override else 0x02
                out+=_s.pack('<HH',0x1305,len(fdata))+_s.pack('<I',flg)+fdata
            else:
                out+=_s.pack('<HH',0x1305,len(data)-4)+data   # verbatim packet
            vidx+=1
    return bytes(out), h

def reencode8_passthrough(path, frame_overrides=None):
    # Like reencode2_passthrough but encodes overridden frames as comp-8 (the format the game's
    # GDV files actually use). flags=0x08 (no clear); relies on the buffer being zeroed at video start.
    import struct as _s
    h,hdr,pkts,aud_sz = parse_packets(path)
    out=bytearray(hdr); vidx=0
    for kind,data in pkts:
        if kind=='a':
            out+=data
        else:
            if frame_overrides and vidx in frame_overrides:
                fdata=encode_frame_8(frame_overrides[vidx])
                out+=_s.pack('<HH',0x1305,len(fdata))+_s.pack('<I',0x08)+fdata
            else:
                out+=_s.pack('<HH',0x1305,len(data)-4)+data   # verbatim packet
            vidx+=1
    return bytes(out), h

def reencode2_audio(path, frame_overrides=None):
    import struct as _s
    h,hdr,pkts,aud_sz = parse_packets(path)
    w,hh=h['width'],h['height']; fs=w*hh+PREAMBLE
    out=bytearray(hdr); vidx=0; frame=bytearray(fs); pal=list(h['pal'])
    for kind,data in pkts:
        if kind=='a':
            out+=data
        else:
            # decode this frame into the running buffer to get its image (for override / passthrough)
            gb=G(data); flags=gb.le32(); comp=flags&0xF
            if flags&0x40:
                for i in range(PREAMBLE,fs): frame[i]=0
            if comp in (0,1):
                if comp==1:
                    for i in range(PREAMBLE,fs): frame[i]=0
                for i in range(256): r=gb.u8();g=gb.u8();b=gb.u8(); pal[i]=(r<<2,g<<2,b<<2)
            elif comp==2: decompress_2(gb,frame)
            elif comp==3: pass
            elif comp==5: decompress_5(gb,frame,flags>>8)
            elif comp==6: decompress_68(gb,frame,flags>>8,0)
            elif comp==8: decompress_68(gb,frame,flags>>8,1)
            img=bytes(frame[PREAMBLE:PREAMBLE+w*hh])
            if frame_overrides and vidx in frame_overrides:
                img=frame_overrides[vidx]
            if vidx==0 or (frame_overrides and vidx in frame_overrides):
                fdata=encode_frame_2(img); flg=0x02
                out+=_s.pack('<HH',0x1305,len(fdata)); out+=_s.pack('<I',flg); out+=fdata
                # keep running buffer consistent with what we wrote
                frame[PREAMBLE:PREAMBLE+w*hh]=img
            else:
                out+=_s.pack('<HH',0x1305,0); out+=_s.pack('<I',0x03)  # no-change
            vidx+=1
    return bytes(out), h

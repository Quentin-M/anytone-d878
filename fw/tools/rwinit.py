"""Expand the armlink-compressed RW data of the image.  usage: rwinit.py image out.bin  -> prints region table, writes RAM image"""
import sys,struct
d=open(sys.argv[1],'rb').read(); B=0x08004000
base=0x08004164; a,b=struct.unpack_from('<II',d,base-B)
t0,t1=base+a,base+b
ram=None
for t in range(t0,t1,16):
    src,dst,ln,fn=struct.unpack_from('<IIII',d,t-B)
    print('region src',hex(src),'dst',hex(dst),'len',hex(ln),'fn',hex(fn),'->',hex((t0-1-fn)&0xffffffff if fn&1 else fn))
    if B<=src<B+len(d) and (ram is None):
        r=src-B; out=bytearray()
        while len(out)<ln:
            c=d[r]; r+=1
            n=c&7
            if n==0: n=d[r]; r+=1
            m=c>>4
            if m==0: m=d[r]; r+=1
            n-=1
            out+=d[r:r+n]; r+=n
            if c&8:
                off=d[r]; r+=1
                m+=2
                for _ in range(m): out.append(out[-off])
            else:
                out+=bytes(m)
        print('  consumed up to',hex(B+r),'produced',hex(len(out)))
        ram=(dst,bytes(out[:ln]))
open(sys.argv[2],'wb').write(ram[1])

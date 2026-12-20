# Usage: python3 -I fstr.py <bin> <functions.txt> <func_hex>... -> text behind each literal-pool word of the function
import sys,struct,bisect
d=open(sys.argv[1],'rb').read(); B=0x08004000; END=B+len(d)
funcs=sorted((int(l.split('\t')[0],16),int(l.split('\t')[2])) for l in open(sys.argv[2]))
starts=[f[0] for f in funcs]
def u32(a): return struct.unpack_from('<I',d,a-B)[0]
def txt(p):
    o=p-B; e=d.find(b'\0',o,o+64)
    if e<=o: return None
    t=d[o:e]
    try: s=t.decode('ascii')
    except: s=t.decode('gb2312','replace')
    return s if all(32<=ord(c)<0x10000 for c in s) else None
def desc(v):
    if not (B<=v<END): return None
    if 0x080a13c0<=v<0x080aa9f0:
        # record: 4 string ptrs, or a descriptor pointing to one
        w=[u32(v+4*i) for i in range(4)]
        parts=[txt(x) if B<=x<END else None for x in w]
        if parts[0] or parts[1]: return 'REC[' + ' | '.join(p or '' for p in parts[:2]) + ']'
        for x in w:
            if 0x080a13c0<=x<0x080aa9f0:
                inner=[txt(u32(x+4*i)) if B<=u32(x+4*i)<END else None for i in range(2)]
                if inner[0] or inner[1]: return 'DESC->[' + ' | '.join(p or '' for p in inner) + ']'
        return None
    t=txt(v)
    return repr(t) if t and len(t)>=3 else None
for fh in sys.argv[3:]:
    f=int(fh,16); i=bisect.bisect_left(starts,f); size=funcs[i][1]
    hi=funcs[i+1][0] if i+1<len(funcs) else f+size
    print(f'== {fh} [{f:#x}..{hi:#x})')
    seen=set()
    for a in range(f&~3, hi, 4):
        v=u32(a); s=desc(v)
        if s and v not in seen:
            seen.add(v); print(f'  {a:#x}: {v:#x} {s}')

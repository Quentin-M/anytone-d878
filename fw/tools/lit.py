# Usage: python3 -I lit.py <bin> <functions.txt> lo hi  -> literal words in [lo,hi) and the function holding each
import sys,struct,bisect
d=open(sys.argv[1],'rb').read(); B=0x08004000
funcs=[]
for line in open(sys.argv[2]):
    a,name,size,_=line.rstrip('\n').split('\t'); funcs.append((int(a,16),name,int(size)))
funcs.sort(); starts=[f[0] for f in funcs]
def owner(addr):
    i=bisect.bisect_right(starts,addr)-1
    if i<0: return '-'
    a,n,s=funcs[i]
    return f'{n}' + ('' if addr < a+s+0x400 else '?')
lo,hi=int(sys.argv[3],16),int(sys.argv[4],16)
for o in range(0,len(d)-3,4):
    v=struct.unpack_from('<I',d,o)[0]
    if lo<=v<hi and not (0x080a13c0<=B+o<0x080aa9f0):
        print(hex(B+o), hex(v), owner(B+o))

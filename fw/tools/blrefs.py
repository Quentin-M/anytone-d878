"""Find every BL / B.W whose target is one of the given addresses.  usage: blrefs.py firmware/fw400.bin ADDR..."""
import os,sys,struct,re
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=open(sys.argv[1],'rb').read(); B=0x08004000
T={int(a,16)&~1 for a in sys.argv[2:]}
import bisect
funcs=[]
for l in open(ROOT+'/work/decomp.c',errors='replace'):
    if l.startswith('// ==== FUNC '):
        a=l.split()[3]
        funcs.append((int(a,16),l.split()[4]))
funcs.sort(); keys=[f[0] for f in funcs]
def owner(a):
    i=bisect.bisect_right(keys,a)-1
    return f'{funcs[i][1]}+{a-funcs[i][0]:#x}' if i>=0 else '?'
res={t:[] for t in T}
for o in range(0,len(d)-3,2):
    h1,h2=struct.unpack_from('<HH',d,o)
    if h1&0xF800!=0xF000: continue
    if h2&0xD000 in (0xD000,0x9000):
        S=(h1>>10)&1; J1=(h2>>13)&1; J2=(h2>>11)&1
        I1=1-(J1^S); I2=1-(J2^S)
        imm=(S<<24)|(I1<<23)|(I2<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)
        if S: imm-=1<<25
        t=B+o+4+imm
        if t in T: res[t].append((B+o,'BL' if h2&0x4000 else 'B.W'))
for t in sorted(T):
    print(hex(t),owner(t))
    for a,k in res[t]: print('   ',hex(a),k,owner(a))

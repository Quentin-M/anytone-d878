"""Find ADR / ADR.W / MOVW+MOVT / literal references to code addresses.  usage: ptrrefs.py image addr..."""
import os,sys,struct,bisect
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=open(sys.argv[1],'rb').read(); B=0x08004000
T={int(a,16)&~1 for a in sys.argv[2:]}
funcs=[]
for l in open(ROOT+'/work/decomp.c',errors='replace'):
    if l.startswith('// ==== FUNC '):
        p=l.split(); funcs.append((int(p[3],16),p[4]))
funcs.sort(); keys=[f[0] for f in funcs]
def owner(a):
    i=bisect.bisect_right(keys,a)-1
    return f'{funcs[i][1]}+{a-funcs[i][0]:#x}' if i>=0 else '?'
def hit(a,kind,t):
    if (t&~1) in T: print(hex(t),kind,hex(a),owner(a))
mw={}
for o in range(0,len(d)-3,2):
    h1,h2=struct.unpack_from('<HH',d,o); a=B+o
    if h1&0xF800==0xA000: hit(a,'ADR',((a+4)&~3)+(h1&0xff)*4)
    if h1 in (0xF2AF,0xF6AF,0xF20F,0xF60F) and not h2&0x8000:
        imm=((h1>>10)&1)<<11|((h2>>12)&7)<<8|(h2&0xff)
        t=((a+4)&~3)+(-imm if h1&0xF0==0xA0 else imm); hit(a,'ADR.W',t)
    if h1&0xFBF0==0xF240 and not h2&0x8000:
        mw[(h2>>8)&15]=(a,((h1&15)<<12)|((h1>>10)&1)<<11|((h2>>12)&7)<<8|(h2&0xff))
    if h1&0xFBF0==0xF2C0 and not h2&0x8000:
        r=(h2>>8)&15; v=((h1&15)<<12)|((h1>>10)&1)<<11|((h2>>12)&7)<<8|(h2&0xff)
        if r in mw and a-mw[r][0]<64: hit(a,'MOVW/T',v<<16|mw[r][1])
for o in range(0,len(d)-3,4):
    v=struct.unpack_from('<I',d,o)[0]; hit(B+o,'LIT',v)

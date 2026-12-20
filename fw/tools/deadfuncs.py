"""List functions nothing refers to: no BL, B.W, Bcc.W, short B, ADR, literal, MOVW/T, TBB fallthrough.  usage: deadfuncs.py image minsize"""
import os,sys,struct,re
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=open(sys.argv[1],'rb').read(); B=0x08004000; E=B+len(d); MIN=int(sys.argv[2])
funcs=[]
t=open(ROOT+'/work/decomp.c',errors='replace').read()
for m in re.finditer(r'(?m)^// ==== FUNC ([0-9a-f]+) (\S+)',t): funcs.append((int(m.group(1),16),m.group(2)))
funcs.sort(); A={a for a,_ in funcs}
ref={}
def add(t,a,k):
    t&=~1
    if t in A: ref.setdefault(t,[]).append((a,k))
mw={}
for o in range(0,len(d)-3,2):
    h1,h2=struct.unpack_from('<HH',d,o); a=B+o
    if h1&0xF800==0xF000 and h2&0x8000:
        S=(h1>>10)&1; J1=(h2>>13)&1; J2=(h2>>11)&1
        if h2&0x5000 in (0x1000,0x5000):
            I1=1-(J1^S); I2=1-(J2^S)
            imm=(S<<24)|(I1<<23)|(I2<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)
            if S: imm-=1<<25
            add(a+4+imm,a,'BL' if h2&0x4000 else 'B.W')
        elif h2&0x5000==0:
            imm=(S<<20)|(J2<<19)|(J1<<18)|((h1&0x3f)<<12)|((h2&0x7ff)<<1)
            if S: imm-=1<<21
            add(a+4+imm,a,'Bcc.W')
    if h1&0xF800==0xE000:
        imm=(h1&0x7ff)<<1
        if imm&0x800: imm-=0x1000
        add(a+4+imm,a,'B')
    if h1&0xF000==0xD000 and (h1>>8)&15<14:
        imm=(h1&0xff)<<1
        if imm&0x100: imm-=0x200
        add(a+4+imm,a,'Bcc')
    if h1&0xF500==0xB100:
        add(a+4+(((h1>>9)&1)<<6|((h1>>3)&31)<<1),a,'CBZ')
    if h1&0xF800==0xA000: add(((a+4)&~3)+(h1&0xff)*4,a,'ADR')
    if h1 in (0xF2AF,0xF6AF,0xF20F,0xF60F) and not h2&0x8000:
        imm=((h1>>10)&1)<<11|((h2>>12)&7)<<8|(h2&0xff)
        add(((a+4)&~3)+(-imm if h1&0xF0==0xA0 else imm),a,'ADR.W')
for o in range(0,len(d)-3):
    v=struct.unpack_from('<I',d,o)[0]
    if B<=v<E: add(v,B+o,'LIT')
out=[]
for i,(a,n) in enumerate(funcs):
    nxt=funcs[i+1][0] if i+1<len(funcs) else E
    r=[x for x in ref.get(a,[]) if not (a<=x[0]<nxt)]
    if not r and nxt-a>=MIN: out.append((nxt-a,a,n))
for s,a,n in sorted(out,reverse=True): print(hex(a),n,s)
print(len(out))

"""Every reference from outside [lo,hi) into it: branches, literal loads, ADR, table/bulk pointers, expanded RW data.  usage: rangerefs.py image ram_init.bin lo hi"""
import sys,struct
d=open(sys.argv[1],'rb').read(); r=open(sys.argv[2],'rb').read(); B=0x08004000
lo,hi=int(sys.argv[3],16),int(sys.argv[4],16); n=0
def hit(a,t,k):
    global n
    if lo<=(t&~1)<hi and not lo<=a<hi: n+=1; print(k,hex(a),'->',hex(t))
for o in range(0,len(d)-3,2):
    h1,h2=struct.unpack_from('<HH',d,o); a=B+o
    if h1&0xF800==0xF000 and h2&0x8000:
        S=(h1>>10)&1; J1=(h2>>13)&1; J2=(h2>>11)&1
        if h2&0x5000 in (0x1000,0x5000):
            I1=1-(J1^S); I2=1-(J2^S)
            imm=(S<<24)|(I1<<23)|(I2<<22)|((h1&0x3ff)<<12)|((h2&0x7ff)<<1)
            if S: imm-=1<<25
            hit(a,a+4+imm,'BL' if h2&0x4000 else 'B.W')
        elif h2&0x5000==0:
            imm=(S<<20)|(J2<<19)|(J1<<18)|((h1&0x3f)<<12)|((h2&0x7ff)<<1)
            if S: imm-=1<<21
            hit(a,a+4+imm,'Bcc.W')
    if h1&0xF800==0xE000:
        imm=(h1&0x7ff)<<1
        if imm&0x800: imm-=0x1000
        hit(a,a+4+imm,'B')
    if h1&0xF000==0xD000 and (h1>>8)&15<14:
        imm=(h1&0xff)<<1
        if imm&0x100: imm-=0x200
        hit(a,a+4+imm,'Bcc')
    if h1&0xF500==0xB100: hit(a,a+4+(((h1>>9)&1)<<6|((h1>>3)&31)<<1),'CBZ')
    if h1&0xF800==0x4800: hit(a,((a+4)&~3)+(h1&0xff)*4,'LDR lit')
    if h1&0xF800==0xA000: hit(a,((a+4)&~3)+(h1&0xff)*4,'ADR')
    if h1 in (0xF8DF,0xF85F,0xF89F,0xF81F,0xF8BF,0xF83F,0xF99F,0xF91F,0xF9BF,0xF93F,0xED9F,0xED1F): 
        imm=h2&0xfff; hit(a,((a+4)&~3)+(imm if h1&0x80 else -imm),'LDR.W lit')
    if h1 in (0xF2AF,0xF6AF,0xF20F,0xF60F) and not h2&0x8000:
        imm=((h1>>10)&1)<<11|((h2>>12)&7)<<8|(h2&0xff)
        hit(a,((a+4)&~3)+(-imm if h1&0xF0==0xA0 else imm),'ADR.W')
for o in range(0,len(d)-3): hit(B+o,struct.unpack_from('<I',d,o)[0],'PTR' if o%4==0 else 'ptr?')
for o in range(0,len(r)-3): hit(0x20000000+o,struct.unpack_from('<I',r,o)[0],'RAM PTR')
print('total',n)

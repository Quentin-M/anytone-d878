"""Print the decompiled C of functions.  usage: fn.py ADDR_OR_NAME...   (reads work/decomp.c)"""
import os,re,sys
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
t=open(ROOT+'/work/decomp.c',errors='replace').read()
idx={m.group(1).lower():m.start() for m in re.finditer(r'^// ==== FUNC ([0-9a-f]+) ',t,re.M)}
starts=sorted(idx.values())+[len(t)]
import bisect
for a in sys.argv[1:]:
    k=a.lower().replace('fun_','').replace('0x','')
    if k not in idx: print('// not found',a); continue
    s=idx[k]; e=starts[bisect.bisect_right(starts,s)]
    print(t[s:e].rstrip()); print()

#!/usr/bin/env python3
"""compare_log.py STOCK.log PATCHED.log   the LOG lines of scenario `regress` must be the same on both images (times included)."""
import itertools, sys

def load(path):
    out = {}
    for line in open(path):
        if line.startswith("LOG "):
            _, case, text = line.rstrip("\n").split(" ", 2)
            out.setdefault(case, []).append(text)
    return out

a, b = load(sys.argv[1]), load(sys.argv[2])
bad = 0
for case in sorted(set(a) | set(b)):
    x, y = a.get(case, []), b.get(case, [])
    if x == y and x:
        print(f"same  {case}  {len(x)} log lines"); continue
    bad += 1
    print(f"DIFF  {case}  {len(x)} / {len(y)} lines")
    for i, (p, q) in enumerate(itertools.zip_longest(x, y, fillvalue="-")):
        if p != q:
            print("   first difference, line", i); print("     stock  ", x[max(0, i - 1):i + 4]); print("     patched", y[max(0, i - 1):i + 4]); break
print("cases:", len(set(a) | set(b)), "different:", bad)
sys.exit(bad > 0 or not a)

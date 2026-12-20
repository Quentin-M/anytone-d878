#!/usr/bin/env python3
"""compare_regs.py stock.log patched.log   compares the RF chip register writes recorded by the bench scenario `regs` (or `real_regs`)."""
import sys
def load(p):
    d = {}
    for l in open(p):
        if l.startswith("REG "):
            _, t, what, who, rest = l.rstrip("\n").split(" ", 4); d.setdefault((t, what, who), []).append(rest)
    return d
def blocks(x):
    out = []
    for l in x:
        if l.startswith("#"): out.append([l, []])
        elif out: out[-1][1].append(l)
    return out
s, p = load(sys.argv[1]), load(sys.argv[2]); kind = {"1": "D-Digital", "2": "A+D TX A"}
def show(name, a, b):
    A, B = blocks(a), blocks(b); same = [x[1] for x in A] == [x[1] for x in B]
    print(("same " if same else "DIFF ") + name, f"({len(A)} / {len(B)} RF commands, {sum(len(x[1]) for x in A)} / {sum(len(x[1]) for x in B)} writes)")
    if not same:
        for i in range(max(len(A), len(B))):
            x = A[i] if i < len(A) else ["-", []]; y = B[i] if i < len(B) else ["-", []]
            if x[1] != y[1]:
                da = [w for w in x[1] if w not in y[1]]; db = [w for w in y[1] if w not in x[1]]
                print(f"   #{i} {x[0]} | {y[0]}   only first: {da[:14]} only second: {db[:14]}")
for k in sorted(s):
    if k in p and not (k[1] in ("sms", "tip") and k[0] == "2") and not (k[0] == "1" and k[1] == "sms"): show(f"stock vs patched, {kind[k[0]]}, {k[1]}, {k[2]}", s[k], p[k])
for what in ("sms", "tip", "gps"):
    for who in ("sender", "receiver"): show(f"patched image, D-Digital vs A+D TX A, {what}, {who}", p.get(("1", what, who), []), p.get(("2", what, who), []))

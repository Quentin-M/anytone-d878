#!/usr/bin/env python3
"""After each redirected BL the stock caller must not read r1-r3, r12 or the flags before writing them: the new functions may clobber them
like any AAPCS callee, but the stock callee might have left a known value there. usage: check_regs.py STOCK.bin TABLE.json"""
import json, re, struct, subprocess, sys, tempfile, os
img = open(sys.argv[1], "rb").read(); t = json.load(open(sys.argv[2])); base = int(t["base"], 16)
bad = 0
for c in t["changes"]:
    if c["what"].startswith("patch code"): continue
    at = int(c["at"], 16) + 4; code = img[at - base:at - base + 48]
    with tempfile.TemporaryDirectory() as d:
        s = os.path.join(d, "a.s"); open(s, "w").write(".syntax unified\n.thumb\n.text\n" + "\n".join(".byte " + ",".join(map(str, code[i:i + 16])) for i in range(0, 48, 16)) + "\n")
        subprocess.run(["/usr/bin/clang", "-target", "thumbv7em-none-eabi", "-c", s, "-o", s + ".o"], check=True)
        dis = subprocess.run(["/usr/bin/objdump", "-d", "--triple=thumbv7em-none-eabi", "--no-show-raw-insn", s + ".o"], capture_output=True, text=True).stdout
    live = {"r1", "r2", "r3", "r12"}; note = ""
    for l in dis.splitlines():
        m = re.match(r"\s*[0-9a-f]+:\s+(\S+)\s*(.*)", l)
        if not m: continue
        op, args = m[1], re.sub(r"@.*", "", m[2]); regs = re.findall(r"\b(r\d+|ip)\b", args)
        store = op.startswith(("str", "cmp", "tst", "push", "cb")) ; dst = [] if store else regs[:1]; src = regs if store else regs[1:]
        if op.startswith(("add", "sub", "orr", "and", "bic", "lsl", "lsr", "eor")) and len(regs) == 1 and len(args.split(",")) == 2: src = regs
        hit = [r for r in src if r in live]
        if hit: note = f"reads {hit} at: {l.strip()}"; break
        live -= set(dst)
        if op.startswith(("bl", "b.w", "b", "cb", "bx", "pop")) and not op.startswith("bic"):
            if op.startswith("bl"): break            # the next call sets its own arguments
            if op in ("b", "b.w", "bx") or "pc" in args: break
        if not live: break
    if note: bad += 1
    print(c["at"], c["what"][:44].ljust(46), note or "ok")
print("suspicious:", bad)

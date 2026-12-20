#!/usr/bin/env python3
"""stack.py STOCK.bin PATCHED.bin TABLE.json   deepest stack use of every function that contains a redirected call, stock against patched.

Static: frame = push + sub sp on the way in, plus the deepest callee. Indirect calls are skipped on both sides.
"""
import functools, json, pathlib, re, subprocess, sys, tempfile

BASE = 0x08004000
CODE_END = 0x080A1000
OBJDUMP = "/usr/bin/objdump"


def listing(path):
    img = open(path, "rb").read()[:CODE_END - BASE]
    with tempfile.TemporaryDirectory() as d:
        s = pathlib.Path(d) / "a.s"
        s.write_text(".syntax unified\n.thumb\n.text\n" + "\n".join(".byte " + ",".join(map(str, img[i:i + 32])) for i in range(0, len(img), 32)) + "\n")
        subprocess.run(["/usr/bin/clang", "-target", "thumbv7em-none-eabi", "-c", s, "-o", str(s) + ".o"], check=True)
        out = subprocess.run([OBJDUMP, "-d", "--triple=thumbv7em-none-eabi", "--no-show-raw-insn", str(s) + ".o"], capture_output=True, text=True).stdout
    code = {}
    for l in out.splitlines():
        m = re.match(r"\s*([0-9a-f]+):\s+(\S+)\s*(.*)", l)
        if m:
            code[BASE + int(m[1], 16)] = (m[2], m[3])
    return code


def regs(text):
    n = 0
    for part in re.search(r"\{(.*?)\}", text)[1].split(","):
        a, _, b = part.strip().partition("-")
        num = lambda r: {"lr": 14, "pc": 15, "sp": 13, "r12": 12}.get(r, int(re.sub(r"\D", "", r) or 0))
        n += num(b) - num(a) + 1 if b else 1
    return n


def model(path, starts):
    code, order = listing(path), sorted(starts)
    end = dict(zip(order, order[1:] + [CODE_END]))

    @functools.lru_cache(None)
    def scan(f):
        frame, calls = 0, set()
        for a in range(f, end[f], 2):
            op, arg = code.get(a, ("", ""))
            if op.startswith("push"): frame += 4 * regs(arg)
            elif op.startswith("sub") and arg.startswith("sp") and "#" in arg: frame += int(re.search(r"#(0x[0-9a-f]+|\d+)", arg)[1], 0)
            elif op.startswith("str") and "[sp, #-" in arg and "]!" in arg: frame += int(re.search(r"#-(0x[0-9a-f]+|\d+)", arg)[1], 0)
            elif op in ("bl", "b.w", "b"):
                m = re.search(r"0x([0-9a-f]+)", arg)
                to = BASE + int(m[1], 16) if m else 0          # the listing starts at 0
                if to in end and to != f: calls.add(to)
        return frame, frozenset(calls)

    memo = {}
    def depth(f, seen=()):
        if f in memo: return memo[f]
        if f in seen: return 0
        frame, calls = scan(f)
        d = frame + max((depth(c, seen + (f,)) for c in calls), default=0)
        memo[f] = d
        return d
    return depth


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    table = json.load(open(sys.argv[3]))
    functions = {int(l.split()[3], 16) for l in open("work/decomp.c") if l.startswith("// ==== FUNC")}
    hooks = {int(a, 16) for a in table["functions"].values()}
    stock, patched = model(sys.argv[1], functions), model(sys.argv[2], functions | hooks)
    order = sorted(functions)
    worst = 0
    for c in table["changes"]:
        if c["what"].startswith("patch code"): continue
        at = int(c["at"], 16)
        owner = max(f for f in order if f <= at)
        a, b = stock(owner), patched(owner)
        worst = max(worst, b - a)
        print(f"0x{at:08X} in FUN_{owner:08x}  {c['what'].split()[0]:18} deepest stack {a:5} -> {b:5} bytes")
    print("largest increase:", worst, "bytes")

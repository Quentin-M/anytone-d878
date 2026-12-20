#!/usr/bin/env python3
"""doc_table.py   writes the sizes, hashes, hook addresses and the change table of patch/table.json into docs/PATCH_DESIGN.md. Run after every build."""
import json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
t = json.load(open(ROOT / "patch/table.json"))
doc = ROOT / "docs/PATCH_DESIGN.md"
s = doc.read_text()


def put(pattern, new):
    global s
    s, n = re.subn(pattern, lambda m: new, s, flags=re.S | re.M)
    if n != 1:
        sys.exit(f"{pattern!r} matched {n} times")


put(r"`\d+ changes`, patched sha256 `[0-9a-f]{64}`", f"`{len(t['changes'])} changes`, patched sha256 `{t['patched_sha256']}`")
for name, at in t["functions"].items():
    put(rf"^\| `{name}` \| `0x[0-9A-F]{{8}}` \| ", f"| `{name}` | `{at}` | ")
code = [c for c in t["changes"] if c["what"].startswith("patch code")]
rows = [f"| `{c['at']}` | `{c['what'].split()[0]}` | `{c['what'].split('was ')[1].rstrip(')')}` | `{c['old']}` | `{c['new']}` |" for c in t["changes"] if not c["what"].startswith("patch code")]
blocks = ", ".join(f"`{c['at']}` ({len(c['new']) // 2} bytes)" for c in code)
put(r"^Code blocks?: .*?(?=^## Proof)",
    f"Code blocks: {len(code)} changes: {blocks}. Redirected calls, {len(rows)} of them, from `patch/table.json`:\n\n"
    "| At | New target | Was | Old bytes | New bytes |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n\n")
doc.write_text(s)
print("docs/PATCH_DESIGN.md matches patch/table.json,", len(rows) + len(code), "changes")

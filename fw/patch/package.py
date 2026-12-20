#!/usr/bin/env python3
"""package.py   builds the two update folders the vendor's CPS can load: work/package/patched and work/package/stock (for going back).

The vendor's .CDI (load address, length) and .spi (length, model) hold no checksum and stay as they are; only the .CDD is replaced.
"""
import hashlib, json, pathlib, sys, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAME = "D878UVII_V4.00_20250725"
SHA256 = {".CDD": "8f840cfcfc1bb9acab65429ced211481eeb80079725ec46cf225afce071afeeb",
          ".CDI": "1c3656463d24ed165e0617d77c97479f462b443b2ff30e28b41df3a1f4679abe",
          ".spi": "0f815683ad6594f2ebc1b7c655ee9a94cafe1c2ac07c92bf5af5e6687e79aaac"}

table = json.load(open(ROOT / "patch/table.json"))
patched = (ROOT / "work/fw400_patched.bin").read_bytes()
digest = lambda b: hashlib.sha256(b).hexdigest()
if digest(patched) != table["patched_sha256"]:
    sys.exit("work/fw400_patched.bin does not match patch/table.json: run patch/build.sh")

files = {}
with zipfile.ZipFile(ROOT / "firmware/fw400.zip") as z:
    for ext, want in SHA256.items():
        files[ext] = z.read(f"D878UVII_V4.00 FW/{NAME}{ext}")
        if digest(files[ext]) != want:
            sys.exit(f"{NAME}{ext} in firmware/fw400.zip is not the one this patch was made for")

# only the bytes listed in the table may differ
base, stock = int(table["base"], 16), files[".CDD"]
allowed = bytearray(len(stock))
for c in table["changes"]:
    at = int(c["at"], 16) - base
    allowed[at:at + len(c["new"]) // 2] = b"\1" * (len(c["new"]) // 2)
stray = [i for i in range(len(stock)) if stock[i] != patched[i] and not allowed[i]]
if len(patched) != len(stock) or stray:
    sys.exit("the patched image differs from stock outside the table")

for folder, cdd in (("patched", patched), ("stock", stock)):
    out = ROOT / "work/package" / folder
    out.mkdir(parents=True, exist_ok=True)
    for ext, data in files.items():
        (out / (NAME + ext)).write_bytes(cdd if ext == ".CDD" else data)
    print(f"{out}/{NAME}.spi   .CDD sha256 {digest(cdd)}")
print(sum(a != b for a, b in zip(stock, patched)), "bytes differ, all of them listed in patch/table.json")

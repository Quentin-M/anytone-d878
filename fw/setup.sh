#!/bin/sh
# setup.sh [vendor.zip]   turns the vendor's FW 4.00 package into everything the patch and the bench need (about 5 min).
# Package: BridgeCom "D878UVII PLUS V4.00 official release 250815.zip". Nothing it creates is tracked by git.
set -e
cd "$(dirname "$0")"; . ./tools/env.sh
mkdir -p firmware work/logs
[ -n "$1" ] && cp "$1" firmware/fw400.zip
[ -f firmware/fw400.bin ] || unzip -p firmware/fw400.zip '*D878UVII_V4.00_20250725.CDD' > firmware/fw400.bin
echo "8f840cfcfc1bb9acab65429ced211481eeb80079725ec46cf225afce071afeeb  firmware/fw400.bin" | shasum -a 256 -c -
python3 -I tools/rwinit.py firmware/fw400.bin work/ram_init.bin
if [ ! -f work/ghidra/fw400.gpr ]; then
  mkdir -p work/ghidra
  "$GHIDRA_HEADLESS" "$PWD/work/ghidra" fw400 -import "$PWD/firmware/fw400.bin" -processor ARM:LE:32:Cortex -loader BinaryLoader \
    -loader-baseAddr 0x08004000 -scriptPath "$PWD/tools" -preScript Prep.java -postScript Carve.java 08053e92 08059918 "$PWD/work/carve_sms.c" > work/logs/import.log 2>&1
  "$GHIDRA_HEADLESS" "$PWD/work/ghidra" fw400 -process fw400.bin -noanalysis -scriptPath "$PWD/tools" \
    -postScript CarveGaps.java 08004138 080a1000 "$PWD/work/carved.txt" -postScript Decompile.java "$PWD/work/decomp.c" > work/logs/decompile.log 2>&1
fi
grep -c '^// ==== FUNC' work/decomp.c | sed 's/$/ functions in work\/decomp.c/'
sh patch/build.sh
echo "ready: bench/run.sh work/fw400_patched.bin sms"

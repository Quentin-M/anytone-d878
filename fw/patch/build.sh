#!/bin/sh
# Assemble the patch, link it into a copy of the stock image and check every redirected call.
set -e
cd "$(dirname "$0")/.."
mkdir -p work
/usr/bin/clang -target thumbv7em-none-eabi -c patch/patch.s -o work/patch.o
python3 -I patch/link_patch.py firmware/fw400.bin work/patch.o work/fw400_patched.bin patch/table.json
python3 -I patch/check_regs.py firmware/fw400.bin patch/table.json | tail -1

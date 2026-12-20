#!/bin/sh
# dis.sh START END   disassemble the image between two flash addresses as Thumb-2 (IMG=other.bin for another image)
ROOT=$(cd "$(dirname "$0")/.." && pwd); IMG=${IMG:-$ROOT/firmware/fw400.bin}
S=$(($1)); E=$(($2)); B=$((0x08004000)); T=$(mktemp -d)
dd if="$IMG" of="$T/x.bin" bs=1 skip=$((S-B)) count=$((E-S)) 2>/dev/null
{ echo '.syntax unified'; echo '.thumb'; echo '.text'; echo ".incbin \"$T/x.bin\""; } > "$T/x.s"
/usr/bin/clang -target thumbv7em-none-eabi -c "$T/x.s" -o "$T/x.o" &&
/usr/bin/objdump -d --triple=thumbv7em-none-eabi --adjust-vma=$S "$T/x.o" | sed 1,6d
rm -rf "$T"

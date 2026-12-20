#!/usr/bin/env python3
"""extract_settings.py IMAGE CHANNEL_NAME   cuts the settings blocks and one channel record out of an `anytone-cli dryrun --dump` image.

Writes work/settings.bin: the three blocks FW 4.00 copies to RAM at start (0x2500000 -> 0x20008134, 0x2501400 -> 0x20008224,
0x2501000 -> 0x2000a5ac), then the 0x40-byte channel record.
"""
import os, sys

BLOCKS = [(0x2500000, 0xF0), (0x2501400, 0x70), (0x2501000, 0x106)]
CHANNELS, CHANNEL_END, RECORD, NAME = 0x0800000, 0x1000000, 0x40, 0x23

image = open(sys.argv[1], "rb").read()
name = sys.argv[2].encode("ascii").ljust(16, b"\0")[:16]
at = image.find(name, CHANNELS, CHANNEL_END)
if at < 0:
    sys.exit(f"no channel named {sys.argv[2]!r} in this image")
record = image[at - NAME:at - NAME + RECORD]
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "work/settings.bin")
open(out, "wb").write(b"".join(image[a:a + n] for a, n in BLOCKS) + record)
print(out, "channel type", ["A-Analog", "D-Digital", "A+D TX A", "D+A TX D"][record[8] & 3])

#!/usr/bin/env python3
"""Fetch BrandMeister + radioid.net and write personal/repeaters.json.

Usage: python3 codeplug/fetch_all.py [--refresh]
RepeaterBook is read at build time (fetch_repeaterbook.py).
"""
import argparse, os, subprocess, sys
from repeater_model import CACHE, CENTER, HERE, RADIUS_MI


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args]).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refresh", action="store_true", help="ignore caches of the network fetchers")
    a = ap.parse_args()
    pos = ["--lat", str(CENTER[0]), "--lon", str(CENTER[1]), "--miles", str(RADIUS_MI)]
    refresh = ["--refresh"] if a.refresh else []

    bm_out = os.path.join(CACHE, "brandmeister_repeaters.json")
    if run("fetch_brandmeister.py", *pos, "--out", bm_out, *refresh):
        sys.exit("error: BrandMeister fetch failed")
    if run("fetch_radioid.py", *pos, *refresh):
        sys.exit("error: radioid fetch failed")

    sys.exit(run("merge_repeaters.py", "--miles", str(RADIUS_MI)))


if __name__ == "__main__":
    main()

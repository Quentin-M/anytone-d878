#!/usr/bin/env python3
"""Fetch BrandMeister + radioid.net (+ RepeaterBook when configured) and write personal/repeaters.json.

Usage: python3 codeplug/fetch_all.py [--refresh]
RepeaterBook is skipped with one warning unless REPEATERBOOK_TOKEN and a REPEATERBOOK_USER_AGENT
containing a contact email are set (environment or repo-root .env).
"""
import argparse, os, subprocess, sys
from repeater_model import CACHE, CENTER, HERE, RADIUS_MI, setting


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

    merge_args = []
    if "@" not in setting("REPEATERBOOK_USER_AGENT") or not setting("REPEATERBOOK_TOKEN"):
        print("warning: RepeaterBook skipped (set REPEATERBOOK_TOKEN and a REPEATERBOOK_USER_AGENT with a contact email)", file=sys.stderr)
    else:
        rb_out = os.path.join(CACHE, "repeaterbook.json")
        if run("fetch_repeaterbook.py", *pos, "--out", rb_out):
            print("warning: RepeaterBook fetch failed, continuing without it", file=sys.stderr)
        else:
            merge_args = ["--repeaterbook", rb_out]
    sys.exit(run("merge_repeaters.py", "--miles", str(RADIUS_MI), *merge_args))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""kitchen_names.py map ANNOTATIONS_DIR FUNCTIONS_TXT      name table on stdout (docs/names-uvii.tsv), summary on stderr
   kitchen_names.py check ANNOTATIONS_DIR FUNCTIONS_TXT    the map must agree with the functions we identified on our own
   kitchen_names.py rename NAMES_TSV < decomp.c            FUN_xxxxxxxx becomes name_xxxxxxxx

ANNOTATIONS_DIR is `annotations/` of github.com/madcamel/anytone878_kitchen (MIT): Ghidra names for the D878UV V4.00 image.
FUNCTIONS_TXT is work/functions.txt, written by tools/Decompile.java for our D878UVII image.

The two images share most of their code. A function sits at the same address in both up to 0x080432CC, then the UVII
sits a little higher, by a shift that only grows (0x0C, 0x0E, ... 0x38). A kitchen function and one of ours are the same
function when their bodies have the same size and the shift fits a chain that never shrinks. The longest such chain is
taken, and runs shorter than MIN_RUN functions are dropped as chance matches. Names carry no other evidence."""
import bisect, collections, re, sys

MAX_SHIFT, MIN_RUN = 0x40, 5

# Functions we identified on our own (docs/FIRMWARE_FACTS.md) and the name the map must give them.
ANCHORS = {
    0x08010F0A: "ui_key_handler", 0x0802AA84: "ptt_press", 0x08028C32: "ptt_release",
    0x08012B66: "key_pf_sub_ptt", 0x08012DEA: "key_pf_sub_ptt_release", 0x0805A38E: "dualwatch_enabled",
    0x0805C7FA: "task_p11_event_handler", 0x08061A66: "dualwatch_signal_check", 0x0806177E: "rf_cmd_post",
    0x080629A0: "ui_activity_wake", 0x08066B48: "dmr_bb_cmd_enqueue", 0x08067204: "dmr_rx_event_sm",
    0x0807C618: "iwdg_arm_reset", 0x0807CD1C: "backlight_on", 0x080828B4: "chan_is_digital",
    0x08084C96: "sct_lock", 0x08084CB6: "sct_unlock", 0x08087902: "sct_msg_transact",
    0x080969EA: "OSSemCreate", 0x08096AF6: "OSSemPend", 0x08096C54: "OSSemPost",
}


def read_table(path, columns):
    for line in open(path):
        if line.strip() and not line.startswith("#"):
            yield line.split()[:columns] if columns else line.split("\t")


def kitchen_functions(directory):
    sizes = {}
    for entry, ranges in read_table(directory + "/functions.txt", 2):
        sizes[int(entry, 16)] = sum(int(b, 16) - int(a, 16) + 1 for a, b in (r.split("-") for r in ranges.split(",")))
    names = {int(a, 16): n for a, n in read_table(directory + "/names.txt", 2)}
    return sizes, names


def our_functions(path):
    return {int(p[0], 16): int(p[2]) for p in read_table(path, 0)}


def chain(kitchen, ours):
    """Longest chain of (kitchen address, our address) pairs with equal sizes and a shift that never shrinks."""
    by_size = collections.defaultdict(list)
    for address in ours:
        by_size[ours[address]].append(address)
    candidates = []                                    # in kitchen order; within one kitchen function, largest shift first
    for k in sorted(kitchen):
        pairs = [(k, o) for o in by_size[kitchen[k]] if 0 <= o - k <= MAX_SHIFT and (o - k) % 2 == 0]
        candidates += sorted(pairs, key=lambda p: p[0] - p[1])
    tails, tail_at, previous = [], [], [-1] * len(candidates)
    for n, (k, o) in enumerate(candidates):
        position = bisect.bisect_right(tails, o - k)
        if position == len(tails):
            tails.append(o - k)
            tail_at.append(n)
        else:
            tails[position], tail_at[position] = o - k, n
        previous[n] = tail_at[position - 1] if position else -1
    result, n = [], tail_at[-1]
    while n != -1:
        result.append(candidates[n])
        n = previous[n]
    result.reverse()
    runs, kept = [], []
    for pair in result:
        if runs and runs[-1][0][1] - runs[-1][0][0] == pair[1] - pair[0]:
            runs[-1].append(pair)
        else:
            runs.append([pair])
    for run in runs:
        if len(run) >= MIN_RUN:
            kept += run
    return kept, runs


def build(directory, functions):
    sizes, names = kitchen_functions(directory)
    kept, runs = chain(sizes, our_functions(functions))
    return {o: (names[k], k) for k, o in kept if k in names}, kept, runs, sizes, names


def main(argv):
    if len(argv) == 2 and argv[0] == "rename":
        table = {int(p[0], 16): p[1] for p in read_table(argv[1], 0)}
        sys.stdout.write(re.sub(r"FUN_([0-9a-f]{8})", lambda m: "%s_%s" % (table[int(m[1], 16)], m[1]) if int(m[1], 16) in table else m[0], sys.stdin.read()))
        return 0
    if len(argv) != 3 or argv[0] not in ("map", "check"):
        sys.exit(__doc__)
    named, kept, runs, sizes, names = build(argv[1], argv[2])
    if argv[0] == "check":
        wrong = {a: (n, named.get(a, ("-",))[0]) for a, n in ANCHORS.items() if named.get(a, ("-",))[0] != n}
        for a, (want, got) in sorted(wrong.items()):
            print("%08x  expected %s, map says %s" % (a, want, got))
        print("%d of %d anchors agree, %d names mapped" % (len(ANCHORS) - len(wrong), len(ANCHORS), len(named)))
        return 1 if wrong or len(named) < 500 else 0
    print("# Names of github.com/madcamel/anytone878_kitchen for the D878UV V4.00 image, placed on this D878UVII image")
    print("# by tools/kitchen_names.py. Columns: our address, name, kitchen address. The kitchen's license:")
    print("#")
    for line in open(argv[1] + "/../LICENSE").read().strip().splitlines():
        print(("# " + line).rstrip())
    print("#")
    for o in sorted(named):
        print("%08x\t%s\t%08x" % (o, named[o][0], named[o][1]))
    shifts = ", ".join("%#x from %08x (%d)" % (r[0][1] - r[0][0], r[0][0], len(r)) for r in runs if len(r) >= MIN_RUN)
    print("kitchen functions %d, named %d, chained %d, names placed %d; shifts: %s" % (len(sizes), len(names), len(kept), len(named), shifts), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

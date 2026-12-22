#!/usr/bin/env python3
"""Link patch.o into the FW 4.00 image and redirect the stock calls. Every stock byte that is replaced is checked first.

usage: link_patch.py STOCK.bin patch.o OUT.bin TABLE.json
"""
import hashlib, json, re, struct, sys

BASE = 0x08004000
IMAGE_LEN = 931392
IMAGE_SHA256 = "8f840cfcfc1bb9acab65429ced211481eeb80079725ec46cf225afce071afeeb"

# Free flash blocks, in packing order. Each is dead stock code (or a group of dead functions) with no reference from
# live code, no literal-pointer entry and no RAM pointer entry (see tools/rangerefs.py).
# The first block is the unused uC/OS-II queue code at the original patch site.
ALLOC_REGIONS = [
    (0x080963D8, 0x0809696E),   # uC/OS-II OSQ* queue functions (unused)
    (0x08042C56, 0x08042F06),   # unused LCD drawing helpers (FUN_08042c56 .. FUN_08042eae)
    (0x08096304, 0x080963C8),   # uC/OS-II OSMboxPostOpt / OSMboxQuery (unused); literal pool 0x080963C8 stays
    (0x08094ABA, 0x08094C26),   # uC/OS-II OSTmr name/remain/state getters (unused)
    (0x08096D4C, 0x08096E80),   # uC/OS-II OSTaskChangePrio (unused)
    (0x08097574, 0x0809768A),   # uC/OS-II OSTimeDlyHMSM / OSTimeDlyResume (unused)
    (0x08095800, 0x080958FC),   # uC/OS-II OSFlagAccept (unused)
    (0x08097418, 0x080974E4),   # uC/OS-II OSTaskQuery (unused)
    (0x08096A2E, 0x08096AF6),   # uC/OS-II unused service
    (0x08096234, 0x080962B4),   # uC/OS-II unused service
    (0x08096BD4, 0x08096C54),   # uC/OS-II unused service
    (0x0809718E, 0x08097200),   # uC/OS-II unused service
    (0x0809AA5C, 0x0809AAD4),   # unused code
    (0x0809BAB6, 0x0809BB0E),   # unused code
    (0x08015716, 0x08015844),   # unused function (FUN_08015716)
    (0x08006B76, 0x08006C60),   # unused function (FUN_08006b76)
    (0x0805AC42, 0x0805AC88),   # unused function body (FUN_0805ac42); its literal pool from 0x0805AC88 stays
    (0x0809AAD4, 0x0809ABC4),   # unused function body (FUN_0809aad4); its literal pool from 0x0809ABC4 stays
]

REDIRECT = {                                        # new function: (stock function, call sites)
    "digi_send_allowed": (0x0808521A, [0x0804D15C, 0x0805455C, 0x08054C92, 0x08054D20, 0x08054EBA, 0x08057010, 0x08057098,
                                       0x08058030, 0x080580BC, 0x08058840, 0x080588C8, 0x080589C4, 0x08058B7E, 0x08058C06,
                                       0x08058D06, 0x08058D8E, 0x08059614, 0x0805969C, 0x0805E580]),   # menus; last one: hot key
    "hotkey_ready": (0x080828B4, [0x0805E5E8]),
    "tx_start": (0x0808944A, [0x0808C8D2, 0x0808A982]),   # command dequeue, delayed SMS ack
    "retry_due": (0x08084D30, [0x08029D30]),
    "msg_is_digi": (0x080828B4, [0x080675A6, 0x080681F8]),
    "burst_is_digi": (0x080828B4, [0x08084788]),
    "rx_route": (0x0808F02A, [0x080908A6]),
    "ptt_first": (0x08062958, [0x0802AAFA]),
    "ptt_voice": (0x080828B4, [0x0802A366, 0x0802A564]),
    "ana_carrier": (0x080828B4, [0x080848E0]),
    "rx_live": (0x0808B0D4, None),                  # both calls inside FUN_0808b290
    "r16_tick": (0x08064984, [0x08065D4C]),         # stock Cdt Scan step of state 3
    "r16_start": (0x08064042, [0x08012EE0, 0x080499A2]),   # PF key and Scan menu
    "r16_gate": (0x08017286, [0x08012EBE]),         # the PF key refuses a channel without a decode tone
    "r19_lower_area": (0x0803D28C, [0x080409F6]),   # single-VFO lower area of the standby screen
    "r17_ui_key": (0x08010F0A, [0x080124E2]),       # the UI task
    "r18_roam_filter": (0x08010D3C, [0x08010F5C]),  # chains to r13_key_filter, which chains to menu_jump_filter
    "r13_scan": (0x0802975E, [0x08029CB6]),         # the keypad task
    "r13_key_post": (0x08028F50, ("range", 0x0802975E, 0x08029C3C)),   # every key post inside the scanner
    "paint_menu_jump": (0x0803A3D0, [0x0804251A]),
    "pf_long_release": (0x08062958, [0x08010F54]),
    "r13_build_options": (0x0804C17C, [0x0804E6E0, 0x0804E81E, 0x0804E84E, 0x0804E8E0]),
    "r13_commit": (0x08050898, [0x0805250E, 0x08052600, 0x0805270C, 0x08052A0C, 0x080559E6, 0x08055A78]),
    "debug_step": (0x08081162, [0x0808140C]),       # the USB task: peek, poke, call over the programming cable
}
RX_HANDLER = (0x0808B290, 0x0808B980)

# Verified stock data replaced in place: (address, expected stock bytes, new parts, what). A part is a symbol name
# (4-byte pointer, Thumb bit kept for functions), an int (u32), bytes or ("bl", symbol): a call in stock code. Rows are named "patch code ..." so the
# table jobs tolerate lengths other than 4.
DATA_OVERRIDE = [
    (0x080A5E70, bytes.fromhex("445e0a080b010000"), ["r13_labels_en", 0x115], "key settings page: 21 rows (EN)"),
    (0x080A5E78, bytes.fromhex("185e0a080b010000"), ["r13_labels_cn", 0x115], "key settings page: 21 rows (CN)"),
    (0x080AEB40, bytes.fromhex("d30e0508"), ["r13_menu_show"], "menu node 35 handler"),
    (0x080A2BA0, bytes.fromhex("f4340e08d8340e08c8340e08bc340e08"), [0x080E34C8, 0x080E34F4, 0x080E34D8, 0x080E34BC],
     "contact options: Select first (EN)"),
    (0x080A2BB0, bytes.fromhex("804a0e08684a0e089c4a0e08a84a0e08"), [0x080E4A9C, 0x080E4A80, 0x080E4A68, 0x080E4AA8],
     "contact options: Select first (CN)"),
    (0x080A2BD0, bytes.fromhex("f4340e08d8340e08c8340e08"), [0x080E34C8, 0x080E34F4, 0x080E34D8],
     "contact options without Del: Select first (EN)"),
    (0x080A2BDC, bytes.fromhex("804a0e08684a0e089c4a0e08"), [0x080E4A9C, 0x080E4A80, 0x080E4A68],
     "contact options without Del: Select first (CN)"),
    (0x0804CB00, bytes.fromhex("007b5f49"), [("bl", "r22_contact_row")], "contact options: the stock row number"),
]


def bl(at, to, link=True):
    """Thumb-2 BL (link) or B.W encoding."""
    off = to - (at + 4)
    assert -(1 << 24) <= off < (1 << 24) and off % 2 == 0, (hex(at), hex(to))
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (~(i1 ^ s)) & 1, (~(i2 ^ s)) & 1
    return struct.pack("<HH", 0xF000 | s << 10 | (off >> 12) & 0x3FF,
                       (0xD000 if link else 0x9000) | j1 << 13 | j2 << 11 | (off >> 1) & 0x7FF)


def bl_target(at, b):
    h1, h2 = struct.unpack("<HH", b)
    if h1 & 0xF800 != 0xF000 or h2 & 0xD000 != 0xD000:
        return None
    s = h1 >> 10 & 1
    i1, i2 = (~((h2 >> 13 & 1) ^ s)) & 1, (~((h2 >> 11 & 1) ^ s)) & 1
    off = s << 24 | i1 << 23 | i2 << 22 | (h1 & 0x3FF) << 12 | (h2 & 0x7FF) << 1
    return at + 4 + (off - (1 << 25) if s else off)


def read_elf(path):
    d = open(path, "rb").read()
    assert d[:4] == b"\x7fELF" and d[4] == 1
    shoff, = struct.unpack_from("<I", d, 0x20)
    shentsize, shnum, shstr = struct.unpack_from("<HHH", d, 0x2E)
    sh = [struct.unpack_from("<10I", d, shoff + i * shentsize) for i in range(shnum)]
    def cstr(tab, o):
        s = sh[tab][4] + o
        return d[s:d.index(b"\0", s)].decode()
    names = [cstr(shstr, s[0]) for s in sh]
    body = lambda i: d[sh[i][4]:sh[i][4] + sh[i][5]]
    symtab = next(i for i, s in enumerate(sh) if s[1] == 2)       # SHT_SYMTAB
    strtab = sh[symtab][6]
    syms = []
    for o in range(0, sh[symtab][5], 16):
        n, v, _, info, _, shndx = struct.unpack_from("<IIIBBH", body(symtab), o)
        syms.append((cstr(strtab, n), v, info, shndx))
    secs = []
    for i, s in enumerate(sh):
        if s[1] == 1 and (s[2] & 0x2) and s[5] > 0:        # PROGBITS | SHF_ALLOC: code and data
            rel = []
            for r in sh:
                if r[1] == 9 and r[7] == i:                 # SHT_REL, sh_info == target
                    for o in range(0, r[5], 8):
                        off, info = struct.unpack_from("<II", d, r[4] + o)
                        rel.append((off, info))
            secs.append({"idx": i, "name": names[i], "data": bytearray(body(i)), "rel": rel,
                         "align": max(4 if not s[2] & 0x4 else 2, s[8])})
    return secs, syms


def main(stock, obj, out, table):
    img = bytearray(open(stock, "rb").read())
    if len(img) != IMAGE_LEN or hashlib.sha256(img).hexdigest() != IMAGE_SHA256:
        sys.exit("not the stock FW 4.00 image: refusing to patch")
    secs, syms = read_elf(obj)

    # pack executable sections into the free flash blocks (first fit, in region order)
    cursors = [lo for lo, hi in ALLOC_REGIONS]
    base_by_idx = {}
    for sec in sorted(secs, key=lambda x: -len(x["data"])):     # best fit decreasing
        al = sec["align"]
        size = len(sec["data"])
        fits = []
        for ri, (lo, hi) in enumerate(ALLOC_REGIONS):
            start = (cursors[ri] + al - 1) & ~(al - 1)
            if start + size <= hi:
                fits.append((hi - start - size, ri, start))
        if not fits:
            raise AssertionError(f"patch code does not fit ({sec['name']} {size} bytes)")
        _, ri, start = min(fits)
        sec["at"] = start
        cursors[ri] = start + size
        base_by_idx[sec["idx"]] = sec["at"]

    # resolve symbols defined in our sections and stock FUN_xxxxxxxx names
    def sym_addr(idx):
        name, val, info, shndx = syms[idx]
        if shndx in base_by_idx:
            return base_by_idx[shndx] + (val & ~1)
        m = re.fullmatch(r"FUN_([0-9a-f]{8})", name)
        assert m, (name, shndx, info)
        return int(m[1], 16)

    def sym_ptr(idx):
        """Value of a pointer to the symbol: Thumb bit set for functions."""
        name, val, info, shndx = syms[idx]
        thumb = (val & 1) if shndx in base_by_idx else int(info & 0xf != 1)   # stock FUN_ symbols are Thumb code
        return sym_addr(idx) | thumb

    for sec in secs:
        for off, info in sec["rel"]:
            symi, rtype = info >> 8, info & 0xff
            if rtype == 2:                                  # R_ARM_ABS32: addend sits in the data
                add, = struct.unpack_from("<I", sec["data"], off)
                sec["data"][off:off + 4] = struct.pack("<I", (sym_ptr(symi) + add) & 0xFFFFFFFF)
                continue
            assert rtype in (10, 30), (sec["name"], hex(off), rtype, syms[symi][0])
            sec["data"][off:off + 4] = bl(sec["at"] + off, sym_addr(symi), rtype == 10)

    called = REDIRECT.keys() | {p[1] for _, _, parts, _ in DATA_OVERRIDE for p in parts if isinstance(p, tuple)}
    here = {}
    for name, val, info, shndx in syms:
        if shndx in base_by_idx and name in called:
            here[name] = base_by_idx[shndx] + (val & ~1)

    rows = []
    def put(at, new, what):
        o = at - BASE
        old = bytes(img[o:o + len(new)])
        row = {"at": f"0x{at:08X}", "what": what, "new": bytes(new).hex()}
        row |= {"old": old.hex()} if len(old) == 4 else {"length": len(old), "old_sha256": hashlib.sha256(old).hexdigest()}
        rows.append(row)
        img[o:o + len(new)] = new

    for i, sec in enumerate(secs):
        put(sec["at"], sec["data"], "patch code" if i == 0 else f"patch code {sec['name']}")
    by_name = {n: i for i, (n, v, inf, sh) in enumerate(syms) if sh in base_by_idx}
    for at, old, parts, what in DATA_OVERRIDE:
        new = b""
        for p in parts:
            new += (struct.pack("<I", sym_ptr(by_name[p])) if isinstance(p, str) else struct.pack("<I", p) if isinstance(p, int) else
                    bl(at + len(new), here[p[1]]) if isinstance(p, tuple) else p)
        assert bytes(img[at - BASE:at - BASE + len(old)]) == old, f"{at:#x}: stock bytes differ"
        assert len(new) == len(old), (hex(at), what)
        put(at, new, f"patch code override {what}")
    for fn, (stock_fn, sites) in REDIRECT.items():
        assert fn in here, fn
        if isinstance(sites, tuple):
            lo, hi = sites[1:]
            sites = [a for a in range(lo, hi, 2) if bl_target(a, img[a - BASE:a - BASE + 4]) == stock_fn]
            assert sites, fn
        elif sites is None:
            lo, hi = RX_HANDLER
            sites = [a for a in range(lo, hi, 2) if bl_target(a, img[a - BASE:a - BASE + 4]) == stock_fn]
            assert len(sites) == 2, [hex(s) for s in sites]
        for at in sites:
            got = bl_target(at, img[at - BASE:at - BASE + 4])
            assert got == stock_fn, f"{at:#x} calls {got and hex(got)}, expected {stock_fn:#x}"
            put(at, bl(at, here[fn]), f"{fn} (was FUN_{stock_fn:08x})")
    assert len(img) == IMAGE_LEN
    open(out, "wb").write(img)
    json.dump({"stock_sha256": IMAGE_SHA256, "patched_sha256": hashlib.sha256(img).hexdigest(), "length": IMAGE_LEN, "base": f"0x{BASE:08X}",
               "functions": {n: f"0x{a:08X}" for n, a in sorted(here.items(), key=lambda x: x[1])}, "changes": rows}, open(table, "w"), indent=1)
    print(f"{len(rows)} changes, code {sum(len(s['data']) for s in secs)} bytes, sha256 {hashlib.sha256(img).hexdigest()}")
    print("  " + ", ".join(f"{s['name']} @ 0x{s['at']:08X} ({len(s['data'])})" for s in secs))


if __name__ == "__main__":
    main(*sys.argv[1:])

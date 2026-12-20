#!/usr/bin/env python3
"""Read a RepeaterBook website CSV export into repeater records (stopgap until the API is approved).

Header: Output Freq,Input Freq,Offset,Uplink Tone,Downlink Tone,Call,Location,County,State,Modes,Digital Access
Output Freq is what the radio receives, Input Freq what it transmits. The file is untrusted data: size,
row count and field lengths are bounded, every value is validated, nothing is evaluated.
Locations are geocoded with Nominatim (1 req/s, cached in personal/cache/geocode.json).
Records use the fetch_repeaterbook.py shape so merge_repeaters.py and make_codeplugs.py accept both.
"""
import csv, json, os, re
from collections import Counter
from repeater_model import CENTER, in_band, miles
import dedupe
import fetch_radioid as geo

HEADER = ["Output Freq", "Input Freq", "Offset", "Uplink Tone", "Downlink Tone", "Call", "Location", "County",
          "State", "Modes", "Digital Access"]
SOURCE = "repeaterbook-csv"
ATTRIBUTION = "Data courtesy of RepeaterBook.com. https://www.repeaterbook.com"
MAX_BYTES, MAX_ROWS, MAX_FIELD = 4 * 1024 * 1024, 20000, 200
CTCSS = {"62.5", "67.0", "69.3", "71.9", "74.4", "77.0", "79.7", "82.5", "85.4", "88.5", "91.5", "94.8", "97.4", "100.0",
         "103.5", "107.2", "110.9", "114.8", "118.8", "123.0", "127.3", "131.8", "136.5", "141.3", "146.2", "151.4",
         "156.7", "159.8", "162.2", "165.5", "167.9", "171.3", "173.8", "177.3", "179.9", "183.5", "186.2", "189.9",
         "192.8", "196.6", "199.5", "203.5", "206.5", "210.7", "218.1", "225.7", "229.1", "233.6", "241.8", "250.3", "254.1"}
ABBR = {"New Jersey": "NJ", "New York": "NY", "Connecticut": "CT", "Pennsylvania": "PA"}
CALL_RE = re.compile(r"^[A-Z0-9/\-]{3,12}$")


def freq(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 5) if in_band(f) else None


def raw_freq(v):
    """Any plausible RF frequency; the plan stage decides whether a transmit frequency is in the ham band."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 5) if 30.0 <= f <= 1000.0 else None


def tone(v):
    """CTCSS 'xxx.x' from the list, DCS 'Dnnn' -> 'DnnnN', anything else (blank, CSQ, junk) -> None."""
    s = (v or "").strip().upper()
    try:
        c = "%.1f" % float(s)
        return c if c in CTCSS else None
    except ValueError:
        pass
    m = re.fullmatch(r"D([0-7]{3})[NI]?", s)
    return "D%s%s" % (m.group(1), s[-1] if s[-1] in "NI" else "N") if m else None


def parse_row(raw):
    """-> (record sans position, None) or (None, drop reason)."""
    g = lambda k: (raw.get(k) or "").strip()[:MAX_FIELD]
    rx, tx, off = freq(g("Output Freq")), raw_freq(g("Input Freq")), g("Offset").lower()
    if rx is None:
        return None, "out_of_band"
    toks = g("Modes").upper().split()
    fm, dmr = "FM" in toks, "DMR" in toks
    if not (fm or dmr):
        return None, "no_fm_or_dmr"
    if off == "s":
        tx = rx
    elif tx is None or off not in ("+", "-", "x") or abs(tx - rx) > 10:
        return None, "bad_input_freq"
    call = g("Call").upper()
    call = call if CALL_RE.match(call) else ""
    loc = g("Location")
    city, _, landmark = loc.partition(" - ")
    cc = g("Digital Access")
    cc = int(cc) if dmr and cc.isdigit() and int(cc) <= 15 else None
    other = [t for t in toks if t not in ("FM", "DMR")]
    return {
        "source": SOURCE, "rb_simplex": off == "s", "callsign": call, "rx_mhz": rx, "tx_mhz": tx,
        "ctcss_tx": tone(g("Uplink Tone")), "ctcss_rx": tone(g("Downlink Tone")),
        "modes": (["fm"] if fm else []) + (["dmr"] if dmr else []), "gmrs": False,
        "dmr": {"cc": cc, "network_hint": []} if dmr else None,
        "city": city.strip(), "landmark": landmark.strip(), "county": g("County"), "state": g("State"),
        "notes": ("multimode: " + " ".join(other)) if other else "", "multimode": bool(other),
    }, None


def read(path):
    """-> (records, dropped Counter). Records still lack lat/lon."""
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("%s: larger than %d bytes" % (path, MAX_BYTES))
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rd = csv.DictReader(f)
        if rd.fieldnames != HEADER:
            raise ValueError("%s: unexpected header %r" % (path, rd.fieldnames))
        out, drops, seen = [], Counter(), set()
        for i, raw in enumerate(rd):
            if i >= MAX_ROWS:
                raise ValueError("%s: more than %d rows" % (path, MAX_ROWS))
            if None in raw or None in raw.values():
                drops["malformed_row"] += 1
                continue
            rec, why = parse_row(raw)
            if rec is None:
                drops[why] += 1
                continue
            key = (rec["callsign"] or rec["city"], round(rec["rx_mhz"], 4))
            if key in seen:
                drops["duplicate"] += 1
                continue
            seen.add(key)
            out.append(rec)
    return out, drops


def place_queries(r):
    """Geocode queries from specific to broad, with the cache key of each."""
    st, county = r["state"], re.sub(r"\s+County$", "", r["county"])
    qs = []
    if r["city"]:
        qs.append("%s, %s County, %s" % (r["city"], county, st) if county else "%s, %s" % (r["city"], st))
    if county:
        qs.append("%s County, %s" % (county, st))
    return qs


def save(cache, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(cache, f)


def geocode(records, nominatim=geo.nominatim, cache_file=None):
    """Set lat/lon/coord_source/distance_mi; records whose place cannot be found are returned as misses."""
    cache_file = cache_file or geo.GEOCODE_FILE
    cache = {}
    if os.path.exists(cache_file):
        with open(cache_file) as f:
            cache = json.load(f)
    dirty = 0

    def look(q):
        nonlocal dirty
        k = "RB|" + q
        if k not in cache:
            pos = nominatim({"q": q})
            cache[k] = list(pos) if pos else None
            dirty += 1
            if dirty % 25 == 0:
                save(cache, cache_file)
        return cache[k]

    ok, misses = [], []
    for r in records:
        qs = place_queries(r)
        pos, src = None, None
        for n, q in enumerate(qs):
            pos = look(q)
            if pos:
                src = "city" if n == 0 and r["city"] else "county-centroid"
                break
        if not pos:
            misses.append(r)
            continue
        r["lat"], r["lon"], r["coord_source"] = pos[0], pos[1], src
        r["distance_mi"] = round(miles(CENTER[0], CENTER[1], pos[0], pos[1]), 1)
        ok.append(r)
    if dirty:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        save(cache, cache_file)
    return ok, misses


def load(path, **kw):
    recs, drops = read(path)
    recs, misses = geocode(recs, **kw)
    return recs, drops, misses


def to_record(b):
    """RB row -> repeaters.json record. DMR rows carry the color code only (no talkgroup info in the CSV)."""
    d = None
    if b["dmr"]:
        d = {"cc": b["dmr"]["cc"], "networks": ["other"], "network_labels": [], "talkgroups": []}
    return {"callsign": b["callsign"], "rx_mhz": b["rx_mhz"], "tx_mhz": b["tx_mhz"], "modes": list(b["modes"]),
            "fm": {"ctcss_tx": b["ctcss_tx"], "ctcss_rx": b["ctcss_rx"]} if "fm" in b["modes"] else None,
            "dmr": d, "gmrs": False, "city": b["city"], "label": (b["landmark"] or b["city"]).upper(),
            "state": ABBR.get(b["state"], b["state"]), "lat": b["lat"], "lon": b["lon"], "distance_mi": b["distance_mi"],
            "sources": [SOURCE], "rb_simplex": b.get("rb_simplex", False), "notes": b["notes"], "coord_source": b["coord_source"]}


def overlay(repeaters, rb):
    """Collapse RB records into repeaters.json records: never overrides other sources, fills gaps.
    -> (records, stats, merge pairs)."""
    stats = Counter()
    out, pairs = dedupe.collapse(list(repeaters) + [to_record(b) for b in rb], stats)
    stats["rb_merged_into_existing"] = sum(1 for p in pairs if SOURCE in p[5])
    return out, stats, pairs

"""Collapse repeater records that describe one physical repeater into one record.

Match: base callsign + rx within 2.5 kHz. Without a callsign on either side: rx and tx within 2.5 kHz, compatible
color code, under 5 mi apart. Field precedence: config sources.precedence (default BrandMeister API > dmr_plans > radioid > RepeaterBook > LLM).
"""
import settings
from repeater_model import FREQ_TOL_MHZ, base_call, miles, same_station

NO_CALL_MILES = 5.0


def rank(r):
    return min((settings.precedence_rank(s) for s in r["sources"]), default=len(settings.get()["sources"]["precedence"]))


def same_repeater(a, b):
    if base_call(a["callsign"]) and base_call(b["callsign"]):
        return same_station(a["callsign"], a["rx_mhz"], b["callsign"], b["rx_mhz"])
    if abs(a["rx_mhz"] - b["rx_mhz"]) > FREQ_TOL_MHZ + 1e-9:
        return False
    if a.get("tx_mhz") is None or b.get("tx_mhz") is None or abs(a["tx_mhz"] - b["tx_mhz"]) > FREQ_TOL_MHZ + 1e-9:
        return False
    ca, cb = (a.get("dmr") or {}).get("cc"), (b.get("dmr") or {}).get("cc")
    if ca is not None and cb is not None and ca != cb:
        return False
    if None in (a.get("lat"), b.get("lat")):
        return False
    return miles(a["lat"], a["lon"], b["lat"], b["lon"]) < NO_CALL_MILES


def absorb(keep, other, stats):
    """Fill what `keep` lacks from `other`; `keep` outranks `other`."""
    for k in ("tx_mhz", "city", "state", "label", "lat", "lon", "distance_mi", "coord_source", "rb_url"):
        if keep.get(k) in (None, "") and other.get(k) not in (None, ""):
            keep[k] = other[k]
    if not keep["callsign"] and other["callsign"]:
        keep["callsign"] = other["callsign"]
    keep["gmrs"] = keep.get("gmrs") or other.get("gmrs", False)
    keep["rb_simplex"] = keep.get("rb_simplex") or other.get("rb_simplex", False)
    keep["sources"] = keep["sources"] + [s for s in other["sources"] if s not in keep["sources"]]
    keep["modes"] = sorted(set(keep["modes"]) | set(other["modes"]))
    lines = [n for n in (keep.get("notes") or "").split("\n") if n.strip()]
    lines += [n for n in (other.get("notes") or "").split("\n") if n.strip() and n not in lines]
    keep["notes"] = "\n".join(lines)
    if not keep.get("fm") and other.get("fm"):
        keep["fm"] = other["fm"]
    od = other.get("dmr")
    if od:
        kd = keep.get("dmr")
        if kd is None:
            keep["dmr"] = dict(od)
        else:
            kd = keep["dmr"] = dict(kd)
            if kd.get("cc") is None and od.get("cc") is not None:
                kd["cc"] = od["cc"]
                stats["cc_filled"] += 1
            if not kd.get("talkgroups") and od.get("talkgroups"):
                kd["talkgroups"] = list(od["talkgroups"])
            if kd.get("networks") in (None, [], ["other"]) and od.get("networks") not in (None, [], ["other"]):
                kd["networks"] = list(od["networks"])
            kd["network_labels"] = sorted(set(kd.get("network_labels", [])) | set(od.get("network_labels", [])))


def collapse(records, stats=None):
    """-> (records, pairs). pairs = [(kept call, kept rx, merged call, merged rx, kept sources, merged sources)]."""
    from collections import Counter
    stats = stats if stats is not None else Counter()
    kept, pairs = [], []
    for r in sorted((dict(x) for x in records), key=lambda r: (rank(r), r["rx_mhz"])):
        r["sources"] = list(r["sources"])
        hit = next((k for k in kept if same_repeater(k, r)), None)
        if hit is None:
            kept.append(r)
            continue
        pairs.append((hit["callsign"] or "-", hit["rx_mhz"], r["callsign"] or "-", r["rx_mhz"], list(hit["sources"]), list(r["sources"])))
        absorb(hit, r, stats)
    kept.sort(key=lambda r: (r.get("distance_mi") if r.get("distance_mi") is not None else 999, r["callsign"], r["rx_mhz"]))
    return kept, pairs


def ambiguous_pairs(records):
    """Different non-empty callsigns on the same rx+tx (within tolerance) less than 5 mi apart: maybe one repeater
    listed under two calls (trustee change, club vs. owner call). Returns [(a, b)] with a outranking b."""
    out = []
    rs = sorted(records, key=lambda r: (rank(r), r["rx_mhz"]))
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            if (base_call(a["callsign"]) and base_call(b["callsign"]) and base_call(a["callsign"]) != base_call(b["callsign"])
                    and a.get("tx_mhz") and b.get("tx_mhz") and a.get("lat") is not None and b.get("lat") is not None
                    and abs(a["rx_mhz"] - b["rx_mhz"]) <= FREQ_TOL_MHZ + 1e-9 and abs(a["tx_mhz"] - b["tx_mhz"]) <= FREQ_TOL_MHZ + 1e-9
                    and miles(a["lat"], a["lon"], b["lat"], b["lon"]) < NO_CALL_MILES):
                out.append((a, b))
    return out


def merge_pair(records, a, b, stats=None):
    """Collapse b into a inside `records` (by identity); returns the pair log row."""
    from collections import Counter
    pair = (a["callsign"] or "-", a["rx_mhz"], b["callsign"] or "-", b["rx_mhz"], list(a["sources"]), list(b["sources"]))
    absorb(a, b, stats if stats is not None else Counter())
    records[:] = [r for r in records if r is not b]
    return pair

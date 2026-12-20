#!/usr/bin/env python3
"""Merge BrandMeister, radioid.net and (optional) RepeaterBook repeaters into personal/repeaters.json.

Records match on callsign + output frequency within 2.5 kHz. BrandMeister is authoritative for
frequencies, color code and static talkgroups of BM repeaters. Other DMR repeaters take talkgroups from
radioid's structured list, else from an LLM reading the free-text notes (parse_notes.py).
Frequencies are radio side: rx_mhz is what the radio receives (repeater output).
"""
import argparse, json, os, sys
from collections import Counter
from repeater_model import CACHE, CENTER, RADIUS_MI, ROOT, miles, normalize_network, same_station
import parse_notes

ABBR = {"New Jersey": "NJ", "New York": "NY", "Connecticut": "CT", "Pennsylvania": "PA"}


def load(path):
    if not path or not os.path.exists(path):
        return []
    with open(path) as f:
        return json.load(f)


def find(entries, call, mhz):
    for e in entries:
        if same_station(e["callsign"], e["rx_mhz"], call, mhz):
            return e
    return None


def new_entry(call, rx, tx):
    return {"callsign": call, "rx_mhz": rx, "tx_mhz": tx, "modes": [], "fm": None, "dmr": None, "gmrs": False,
            "city": "", "state": "", "lat": None, "lon": None, "distance_mi": None, "sources": [], "notes": [],
            "_pos": 9, "_nets": [], "_netraw": set()}


def add_net(e, net):
    if net and net not in e["_nets"]:
        e["_nets"].append(net)


def set_pos(e, lat, lon, rank):
    if lat is not None and rank < e["_pos"]:
        e["lat"], e["lon"], e["_pos"] = lat, lon, rank


def touch(e, source, mode, city, state, notes):
    if source not in e["sources"]:
        e["sources"].append(source)
    if mode and mode not in e["modes"]:
        e["modes"].append(mode)
    e["city"] = e["city"] or city or ""
    e["state"] = e["state"] or ABBR.get(state, state) or ""
    for n in (notes or "").split("\n"):
        n = n.strip()
        if n and n not in e["notes"]:
            e["notes"].append(n)


def dmr_of(e):
    if e["dmr"] is None:
        e["dmr"] = {"cc": None, "networks": [], "talkgroups": []}
    return e["dmr"]


def merge(bm, rid, rb):
    entries = []
    for b in bm:
        e = new_entry(b["callsign"], b["rx_mhz"], b["tx_mhz"])
        touch(e, "brandmeister", "dmr", b.get("city"), "", b.get("notes"))
        set_pos(e, b["lat"], b["lon"], 0)
        d = dmr_of(e)
        d["cc"] = b.get("cc")
        d["bm_linked_slots"] = b.get("linked_slots")
        add_net(e, "brandmeister")
        for t in b.get("talkgroups", []):
            d["talkgroups"].append({"tg": t["tg"], "name": t.get("name", ""), "slot": t["slot"], "network": "brandmeister",
                                    "source": "brandmeister", "kind": t.get("kind", "static")})
        entries.append(e)
    bm_count = len(entries)

    pending = []  # (entry, source, network label, text) needing LLM
    for r in rid:
        e = find(entries, r["callsign"], r["rx_mhz"])
        if e is None:
            e = new_entry(r["callsign"], r["rx_mhz"], r["tx_mhz"])
            entries.append(e)
        elif e["tx_mhz"] is None:
            e["tx_mhz"] = r["tx_mhz"]
        touch(e, "radioid", "dmr", r["city"], r["state"], r["details"])
        set_pos(e, r["lat"], r["lon"], 2)
        d = dmr_of(e)
        if d["cc"] is None:
            d["cc"] = r["cc"]
        add_net(e, r["network"])
        if r["network_raw"]:
            e["_netraw"].add(r["network_raw"])
        if r["network"] != "brandmeister" and "brandmeister" not in e["sources"]:
            if r["talkgroups"]:
                d["talkgroups"] += [{**t, "network": r["network"] or "other", "source": "radioid"} for t in r["talkgroups"]]
            elif r["details"]:
                pending.append((e, "radioid-llm", r["network"], f"network label: {r['network_raw']}\ntimeslots: {r['ts_linked']}\nnotes: {r['details']}"))

    for r in rb:
        e = find(entries, r["callsign"], r["rx_mhz"])
        if e is None:
            e = new_entry(r["callsign"], r["rx_mhz"], r["tx_mhz"])
            entries.append(e)
        elif e["tx_mhz"] is None:
            e["tx_mhz"] = r["tx_mhz"]
        for m in r["modes"]:
            touch(e, r["source"], m if m in ("fm", "dmr") else None, r["city"], r["state"], r["notes"])
        set_pos(e, r["lat"], r["lon"], 1)
        e["gmrs"] = e["gmrs"] or r["gmrs"]
        if "fm" in r["modes"]:
            e["fm"] = e["fm"] or {"ctcss_tx": r["ctcss_tx"], "ctcss_rx": r["ctcss_rx"]}
        if r["dmr"]:
            d = dmr_of(e)
            if d["cc"] is None:
                d["cc"] = r["dmr"]["cc"]
            hints = [normalize_network(h) for h in r["dmr"]["network_hint"]]
            for h in hints:
                add_net(e, h)
            if "brandmeister" not in e["sources"] and not any(t["source"] == "radioid" for t in d["talkgroups"]) and r["notes"]:
                pending.append((e, "repeaterbook-llm", hints[0] if hints else None, f"notes: {r['notes']}"))

    if pending:
        parsed = parse_notes.parse_texts([p[3] for p in pending])
        for e, source, net, text in pending:
            res = parsed.get(text)
            if not res:
                continue
            d = dmr_of(e)
            if d["cc"] is None:
                d["cc"] = res["color_code"]
            n = res["network"] if res["network"] not in (None, "other") else (net or res["network"])
            add_net(e, n)
            tgnet = n or (e["_nets"][0] if e["_nets"] else "other")
            have = {(t["tg"], t["slot"]) for t in d["talkgroups"]}
            for t in res["talkgroups"]:
                if (t["tg"], t["slot"]) not in have:
                    d["talkgroups"].append({**t, "network": tgnet, "source": source, "confidence": res["confidence"]})

    out = []
    for e in entries:
        if "dmr" in e["modes"] or e["dmr"]:
            d = dmr_of(e)
            if "dmr" not in e["modes"]:
                e["modes"].append("dmr")
            d["networks"] = e["_nets"] or ["other"]
            d["network_labels"] = sorted(e["_netraw"])
            d["talkgroups"].sort(key=lambda t: (t["network"], t["slot"], t["tg"]))
        if e["lat"] is None:
            continue
        e["distance_mi"] = round(miles(CENTER[0], CENTER[1], e["lat"], e["lon"]), 1)
        e["notes"] = "\n".join(e["notes"])
        e["modes"].sort()
        for k in ("_pos", "_nets", "_netraw"):
            del e[k]
        out.append(e)
    return out, bm_count


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--brandmeister", default=os.path.join(CACHE, "brandmeister_repeaters.json"))
    ap.add_argument("--radioid", default=os.path.join(CACHE, "radioid_repeaters.json"))
    ap.add_argument("--repeaterbook", default=None, help="repeaterbook.json from fetch_repeaterbook.py (optional)")
    ap.add_argument("--miles", type=float, default=RADIUS_MI)
    ap.add_argument("--out", default=os.path.join(ROOT, "personal", "repeaters.json"))
    a = ap.parse_args()
    rb = load(a.repeaterbook)
    out, bm_count = merge(load(a.brandmeister), load(a.radioid), rb)
    out = [e for e in out if e["distance_mi"] <= a.miles]
    out.sort(key=lambda e: (e["distance_mi"], e["callsign"]))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    nets = Counter(n for e in out if e["dmr"] for n in e["dmr"]["networks"])
    print(f"merged {len(out)} repeaters: fm={sum('fm' in e['modes'] for e in out)} dmr={sum('dmr' in e['modes'] for e in out)} "
          f"gmrs={sum(e['gmrs'] for e in out)}; dmr networks {dict(nets)}; "
          f"dmr with talkgroups {sum(bool(e['dmr'] and e['dmr']['talkgroups']) for e in out)}; llm {parse_notes.STATS} -> {a.out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()

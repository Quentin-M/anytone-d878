#!/usr/bin/env python3
"""Fetch the radioid.net public repeater list and keep DMR repeaters within a radius.

Source: https://radioid.net/static/rptrs.json (no coordinates). City centroids come from
Nominatim (1 request/s, cached forever in personal/cache/geocode.json).
`frequency` is the repeater output, which is what the radio receives.
"""
import argparse, html, json, os, re, sys, time, urllib.parse, urllib.request
from collections import Counter
from repeater_model import CACHE, CENTER, RADIUS_MI, in_band, miles, normalize_network

URL = "https://radioid.net/static/rptrs.json"
UA = "anytone-codeplug/0.1"
STATES = ("New Jersey", "New York", "Connecticut", "Pennsylvania")
GEOCODE_FILE = os.path.join(CACHE, "geocode.json")


def fetch_list(max_age_h, refresh):
    f = os.path.join(CACHE, "radioid_rptrs.json")
    if not refresh and os.path.exists(f) and time.time() - os.path.getmtime(f) < max_age_h * 3600:
        with open(f) as fh:
            return json.load(fh)["rptrs"]
    os.makedirs(CACHE, exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        body = r.read(64 * 1024 * 1024)
    data = json.loads(body)
    with open(f, "wb") as fh:
        fh.write(body)
    return data["rptrs"]


def nominatim(params):
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({**params, "format": "json", "limit": 1, "countrycodes": "us"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                res = json.loads(r.read())
            time.sleep(1.1)
            return (float(res[0]["lat"]), float(res[0]["lon"])) if res else None
        except Exception as e:
            last = e
            time.sleep(3 * (attempt + 1))
    print(f"geocode failed {params}: {last}", file=sys.stderr)
    return None


def geocode(cities):
    cache = {}
    if os.path.exists(GEOCODE_FILE):
        with open(GEOCODE_FILE) as f:
            cache = json.load(f)
    todo = [c for c in cities if f"{c[0]}|{c[1]}" not in cache]
    if todo:
        print(f"geocoding {len(todo)} cities (~{len(todo) * 1.2 / 60:.0f} min)", file=sys.stderr)
    for i, (city, state) in enumerate(todo):
        clean = re.sub(r"\s*\(.*?\)", "", city).strip()
        pos = nominatim({"city": clean, "state": state}) or nominatim({"q": f"{clean}, {state}"})
        cache[f"{city}|{state}"] = list(pos) if pos else None
        if i % 25 == 24:
            with open(GEOCODE_FILE, "w") as f:
                json.dump(cache, f)
    with open(GEOCODE_FILE, "w") as f:
        json.dump(cache, f)
    return cache


def text_of(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s or "", flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")
    return "\n".join(l.strip() for l in s.splitlines() if l.strip())


def num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def normalize(r):
    rx = num(r.get("frequency"))
    off = num(r.get("offset"))
    if rx is None or not in_band(rx):
        return None
    tx = round(rx + off, 6) if off is not None and abs(off) < 50 else None
    tgs = []
    for t in r.get("talkgroups") or []:
        try:
            tg, slot = int(t["talkgroup"]), int(t["timeslot"])
        except (KeyError, TypeError, ValueError):
            continue
        if slot in (1, 2):
            tgs.append({"tg": tg, "name": (t.get("description") or "").strip(), "slot": slot})
    cc = r.get("color_code")
    return {
        "source": "radioid", "radioid_id": r.get("id"), "callsign": (r.get("callsign") or "").strip().upper(),
        "rx_mhz": rx, "tx_mhz": tx, "cc": cc if isinstance(cc, int) and 0 <= cc <= 15 else None,
        "city": (r.get("city") or "").strip(), "state": r.get("state"),
        "network_raw": (r.get("ipsc_network") or "").strip(), "network": normalize_network(r.get("ipsc_network")),
        "ts_linked": r.get("ts_linked"), "details": text_of(r.get("map_info")), "talkgroups": tgs,
    }


def fetch(lat, lon, radius, max_age_h=24, refresh=False, states=STATES):
    rows = fetch_list(max_age_h, refresh)
    cand = [e for r in rows if r.get("country") == "United States" and r.get("state") in states and (e := normalize(r))]
    geo = geocode(sorted({(e["city"], e["state"]) for e in cand}))
    out, nogeo = [], 0
    for e in cand:
        pos = geo.get(f"{e['city']}|{e['state']}")
        if not pos:
            nogeo += 1
            continue
        d = miles(lat, lon, pos[0], pos[1])
        if d <= radius:
            out.append({**e, "lat": pos[0], "lon": pos[1], "distance_mi": round(d, 1), "coord_source": "city-centroid"})
    out.sort(key=lambda e: e["distance_mi"])
    return out, {"list_total": len(rows), "candidates": len(cand), "ungeocoded": nogeo}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lat", type=float, default=CENTER[0])
    ap.add_argument("--lon", type=float, default=CENTER[1])
    ap.add_argument("--miles", type=float, default=RADIUS_MI)
    ap.add_argument("--out", default=os.path.join(CACHE, "radioid_repeaters.json"))
    ap.add_argument("--max-age-hours", type=float, default=24)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    out, st = fetch(a.lat, a.lon, a.miles, a.max_age_hours, a.refresh)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    nets = Counter(e["network"] or "none" for e in out)
    print(f"radioid: {len(out)} DMR repeaters within {a.miles:g} mi ({st['candidates']} in band in CT/NJ/NY/PA, "
          f"{st['ungeocoded']} ungeocoded) {dict(nets)} -> {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()

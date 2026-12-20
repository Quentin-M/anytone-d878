#!/usr/bin/env python3
"""Download BrandMeister DMR repeaters near a point, with static and timed talkgroups.

Public read endpoints, no API key:
  GET /v2/device?repeater=1      all devices seen in the last day
  GET /v2/device/{id}            description, website, details
  GET /v2/device/{id}/profile    staticSubscriptions + timedSubscriptions
  GET /v2/talkgroup              id -> name

Frequencies in the output are radio side: rx_mhz is what the radio receives
(repeater output), tx_mhz is what the radio transmits (repeater input).
BrandMeister lists them from the repeater's side, so they are swapped here.
"""
import argparse, json, math, os, sys, time, urllib.request

API = "https://api.brandmeister.network/v2"
UA = "anytone-codeplug/0.1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CACHE = os.path.normpath(os.path.join(HERE, "..", "personal", "cache", "brandmeister"))
BANDS = ((144.0, 148.0), (420.0, 450.0))
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")



def linked_slots(status):
    """BrandMeister device status: 1 TS1 linked, 2 TS2 linked, 3 both; anything else is not linked."""
    return {1: [1], 2: [2], 3: [1, 2]}.get(status, [])

def miles(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


class Client:
    def __init__(self, cache_dir, delay, refresh):
        self.dir, self.delay, self.refresh = cache_dir, delay, refresh
        os.makedirs(cache_dir, exist_ok=True)

    def get(self, path, ttl):
        f = os.path.join(self.dir, path.strip("/").replace("/", "_").replace("?", "_").replace("=", "_") + ".json")
        if not self.refresh and os.path.exists(f) and time.time() - os.path.getmtime(f) < ttl:
            with open(f) as fh:
                return json.load(fh)
        last = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(API + path, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=60) as r:
                    body = r.read()
                data = json.loads(body)
                with open(f, "wb") as fh:
                    fh.write(body)
                time.sleep(self.delay)
                return data
            except Exception as e:
                last = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"GET {path} failed: {last}")


def is_hotspot(d):
    hw = (d.get("hardware") or "").upper()
    tx, rx = float(d["tx"]), float(d["rx"])
    if tx == rx:
        return "simplex"
    if any(k in hw for k in ("_HS", "HOTSPOT", "ZUMSPOT", "DVMEGA", "PI-STAR", "OPENSPOT", "SHARK")):
        return "hotspot hardware"
    if "MMDVM" in hw and (d.get("pep") or 0) <= 5 and not d.get("agl"):
        return "low power MMDVM, no antenna height"
    return None


def timed_entry(s, names):
    t = s["data"]
    now = time.time()
    if t.get("endDate") and t["endDate"] < now:
        return None
    return {
        "tg": int(s["talkgroup"]), "name": names.get(str(s["talkgroup"]), ""), "slot": int(s["slot"]), "kind": "timed",
        "days_utc": [d for d in DAYS if t.get(d)], "start_utc_sec": t.get("start"), "stop_utc_sec": t.get("stop"),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--miles", type=float, default=50)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-age-days", type=float, default=30)
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between network calls")
    ap.add_argument("--refresh", action="store_true", help="ignore cache")
    a = ap.parse_args()

    c = Client(a.cache, a.delay, a.refresh)
    names = c.get("/talkgroup", 86400)
    devices = c.get("/device?repeater=1", 3600)
    cutoff = time.time() - a.max_age_days * 86400
    out, skipped = [], {}
    for d in devices:
        if d.get("lat") is None or d.get("lng") is None:
            continue
        dist = miles(a.lat, a.lon, d["lat"], d["lng"])
        if dist > a.miles:
            continue
        try:
            tx, rx = float(d["tx"]), float(d["rx"])
            seen = time.mktime(time.strptime(d["last_seen"], "%Y-%m-%d %H:%M:%S")) - time.timezone  # API time is UTC
        except (TypeError, ValueError, KeyError):
            skipped["bad record"] = skipped.get("bad record", 0) + 1
            continue
        why = None
        if not any(lo <= tx <= hi for lo, hi in BANDS) or not any(lo <= rx <= hi for lo, hi in BANDS):
            why = "not 2m/70cm"
        elif seen < cutoff:
            why = "not seen recently"
        else:
            why = is_hotspot(d)
        if why:
            skipped[why] = skipped.get(why, 0) + 1
            print(f"skip {d['id']} {d.get('callsign')}: {why}", file=sys.stderr)
            continue
        prof = c.get(f"/device/{d['id']}/profile", 6 * 3600)
        info = c.get(f"/device/{d['id']}", 6 * 3600)
        tgs = [{"tg": int(s["talkgroup"]), "name": names.get(str(s["talkgroup"]), ""), "slot": int(s["slot"]), "kind": "static"}
               for s in prof.get("staticSubscriptions", [])]
        tgs += [e for s in prof.get("timedSubscriptions", []) if (e := timed_entry(s, names))]
        tgs.sort(key=lambda t: (t["slot"], t["kind"], t["tg"]))
        out.append({
            "source": "brandmeister", "bm_id": d["id"], "callsign": d["callsign"],
            "rx_mhz": tx, "tx_mhz": rx, "cc": d["colorcode"], "city": d.get("city"),
            "lat": d["lat"], "lon": d["lng"], "distance_mi": round(dist, 1),
            "last_seen": d["last_seen"] + "Z", "online": bool(linked_slots(d.get("status"))), "linked_slots": linked_slots(d.get("status")),
            "linkname": d.get("linkname"), "hardware": d.get("hardware"), "pep_w": d.get("pep"), "agl_m": d.get("agl"),
            "website": info.get("website"), "notes": info.get("description"),
            "talkgroups": tgs,
        })
    out.sort(key=lambda r: r["distance_mi"])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    withtg = sum(1 for r in out if r["talkgroups"])
    print(f"{len(out)} repeaters ({withtg} with talkgroups) -> {a.out}; skipped {skipped}", file=sys.stderr)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Fetch RepeaterBook repeaters (2m/70cm FM + DMR, on-air) near a point via the official API.

Rules: https://www.repeaterbook.com/wiki/doku.php?id=api
  - Token auth (X-RB-App-Token). Scripts/desktop tools use a PERSONAL `rbuapp_` token
    generated at https://www.repeaterbook.com/user/api_apps.php (shown once).
    Access request page: https://www.repeaterbook.com/api/token_request.php
  - A unique User-Agent with an app identifier and a working contact email is required.
  - Personal use only; keep responses only as long as the workflow needs.

Env (process env first, then the repo-root .env; values are never printed):
  REPEATERBOOK_TOKEN       personal token
  REPEATERBOOK_USER_AGENT  full UA with a working contact email; without '@' RepeaterBook is skipped
Amateur repeaters come from export.php; GMRS repeaters from the same endpoint with stype=gmrs.
Field names are unverified: lookups are case/punctuation-insensitive and unknown or missing keys are logged.
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from repeater_model import CACHE, CENTER, RADIUS_MI, in_band, miles, setting

API = "https://www.repeaterbook.com/api/export.php"
# FIPS state ids: CT, NJ, NY, PA
DEFAULT_STATES = {"09": "CT", "34": "NJ", "36": "NY", "42": "PA"}
GMRS_BAND = (460.0, 470.0)
NETWORKS = ("BrandMeister", "TGIF", "DMR-MARC", "MARC", "Motorola", "Cleveland", "NXDN", "ADN", "Phoenix",
            "Northeast DMR", "NEDMR", "DMR+", "FreeDMR", "Hytera")

TOKEN_HELP = """\
REPEATERBOOK_TOKEN is not set (env or .env). RepeaterBook API access is token-only.
  1. Sign in at https://www.repeaterbook.com and open https://www.repeaterbook.com/user/api_apps.php
     to generate a personal `rbuapp_` token (shown once). If self-service is not enabled yet,
     request access at https://www.repeaterbook.com/api/token_request.php (pick the
     "distributed app / script" path; non-commercial use may be free, approval is discretionary).
  2. export REPEATERBOOK_TOKEN=rbuapp_...
  3. export REPEATERBOOK_USER_AGENT='anytone-codeplug/0.1 (+contact: <your working email>)'
     The API requires a unique User-Agent with an app id and a working contact email."""


class RepeaterBookUnavailable(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # token must never follow a redirect


def fetch_state(state_id, token, ua, cache_dir, use_cache, gmrs=False):
    cache = os.path.join(cache_dir, f"repeaterbook_{'gmrs_' if gmrs else ''}state{state_id}.json")
    if use_cache and os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 86400:
        with open(cache) as f:
            return json.load(f)
    q = {"state_id": state_id, "country": "United States"}
    if gmrs:
        q["stype"] = "gmrs"
    url = API + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"X-RB-App-Token": token, "User-Agent": ua, "Accept": "application/json"})
    opener = urllib.request.build_opener(NoRedirect)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=60) as r:
                body = r.read(64 * 1024 * 1024)
            break
        except urllib.error.HTTPError as e:
            detail = e.read(2000).decode("utf-8", "replace")
            if e.code == 429 and attempt < 2:
                time.sleep(min(int(e.headers.get("Retry-After", "30") or 30), 120))
                continue
            raise RepeaterBookUnavailable(f"state {state_id}: HTTP {e.code} {detail.strip()[:300]} (auth/scope/UA errors are not retried)")
        except urllib.error.URLError as e:
            raise RepeaterBookUnavailable(f"state {state_id}: {e}")
    data = json.loads(body)
    if isinstance(data, dict) and "results" not in data:
        raise RepeaterBookUnavailable(f"state {state_id}: unexpected response {str(data)[:300]}")
    os.makedirs(cache_dir, exist_ok=True)
    with open(cache, "w") as f:
        json.dump(data, f)
    time.sleep(1)
    return data


def slug(k):
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


# canonical name -> accepted slugged spellings
FIELDS = {
    "freq": ("frequency", "outputfreq", "outputfrequency", "output", "freq"),
    "input": ("inputfreq", "inputfrequency", "input"),
    "pl": ("pl", "ctcss", "pltone", "tone"),
    "tsq": ("tsq", "tonesquelch"),
    "city": ("nearestcity", "city"),
    "state": ("state",),
    "lat": ("lat", "latitude"),
    "lon": ("long", "lon", "lng", "longitude"),
    "call": ("callsign", "call"),
    "status": ("operationalstatus", "status"),
    "fm": ("fmanalog", "fm", "analog"),
    "dmr": ("dmr",),
    "cc": ("dmrcolorcode", "colorcode"),
    "dmr_id": ("dmrid",),
    "notes": ("notes",), "comments": ("comments",), "landmark": ("landmark",), "use": ("use",),
    "updated": ("lastupdate", "updated"),
    "p25": ("apcop25", "p25"), "nxdn": ("nxdn",), "dstar": ("dstar",), "fusion": ("systemfusion", "fusion"),
    "m17": ("m17",), "tetra": ("tetra",),
}
KNOWN_SLUGS = {a for v in FIELDS.values() for a in v} | {
    slug(k) for k in ("State ID", "Rptr ID", "County", "Country", "Precise", "AllStar Node", "EchoLink Node", "IRLP Node",
                       "Wires Node", "FM Bandwidth", "P-25 NAC", "M17 CAN", "Tetra MCC", "Tetra MNC", "Tetra Color Code",
                       "NXDN RAN", "Service", "Mode", "Sponsor", "Emergency", "Notes", "Source")}
REQUIRED = ("freq", "call", "lat", "lon")


class Row:
    """Case/punctuation-insensitive view of one RepeaterBook record."""
    def __init__(self, r):
        self.raw = r
        self.by = {slug(k): v for k, v in r.items()}

    def get(self, name):
        for alias in FIELDS[name]:
            if alias in self.by:
                return self.by[alias]
        return None


def yes(v):
    return str(v or "").strip().lower() in ("yes", "y", "true", "1")


def num(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def tone(v):
    v = str(v or "").strip()
    return v if v and v.lower() not in ("none", "0", "-") else ""


def normalize(raw, lat0, lon0, gmrs=False):
    """Return (entry, None) or (None, drop_reason)."""
    r = Row(raw)
    out_mhz, in_mhz = num(r.get("freq")), num(r.get("input"))
    if out_mhz is None:
        return None, "no_frequency"
    if gmrs:
        if not GMRS_BAND[0] <= out_mhz <= GMRS_BAND[1]:
            return None, "out_of_band"
    elif not in_band(out_mhz):
        return None, "out_of_band"
    status = str(r.get("status") or "").strip()
    if status and status.lower().replace("-", "").replace(" ", "") != "onair":
        return None, "not_on_air"
    lat, lon = num(r.get("lat")), num(r.get("lon"))
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None, "no_coordinates"
    dist = miles(lat0, lon0, lat, lon)
    modes = []
    if gmrs or yes(r.get("fm")):
        modes.append("fm")
    if yes(r.get("dmr")):
        modes.append("dmr")
    for key, name in (("p25", "p25"), ("nxdn", "nxdn"), ("dstar", "dstar"), ("fusion", "fusion"), ("m17", "m17"), ("tetra", "tetra")):
        if yes(r.get(key)):
            modes.append(name)
    if "fm" not in modes and "dmr" not in modes:
        return None, "no_fm_or_dmr"
    pl, tsq = tone(r.get("pl")), tone(r.get("tsq"))
    notes = "\n".join(str(r.get(k)).strip() for k in ("notes", "comments", "landmark", "use") if r.get(k) and str(r.get(k)).strip())
    cc = str(r.get("cc") or "").strip()
    hint = [n for n in NETWORKS if re.search(re.escape(n), notes, re.I)]
    return {
        "source": "repeaterbook-gmrs" if gmrs else "repeaterbook",
        "callsign": str(r.get("call") or "").strip().upper(),
        "rx_mhz": out_mhz,
        "tx_mhz": in_mhz,
        "ctcss_tx": pl or None,   # tone the repeater expects from the radio (uplink PL)
        "ctcss_rx": tsq or None,  # tone-squelch (TSQ)
        "modes": modes,
        "gmrs": gmrs,
        "dmr": {"cc": int(cc) if cc.isdigit() and int(cc) <= 15 else None, "id": str(r.get("dmr_id") or "").strip() or None,
                "network_hint": hint} if "dmr" in modes else None,
        "city": str(r.get("city") or "").strip(),
        "state": str(r.get("state") or "").strip(),
        "lat": lat, "lon": lon,
        "distance_mi": round(dist, 2),
        "last_update": str(r.get("updated") or "").strip(),
        "notes": notes,
    }, None


def fetch(lat, lon, radius, states=tuple(DEFAULT_STATES), use_cache=True, gmrs=True):
    """Return (entries, report). Raises RepeaterBookUnavailable on missing config or API refusal."""
    # Required by the RepeaterBook API terms on every use.
    print("Data courtesy of RepeaterBook.com. https://www.repeaterbook.com", file=sys.stderr)
    token = setting("REPEATERBOOK_TOKEN")
    if not token:
        raise RepeaterBookUnavailable(TOKEN_HELP)
    ua = setting("REPEATERBOOK_USER_AGENT")
    if "@" not in ua:
        raise RepeaterBookUnavailable("REPEATERBOOK_USER_AGENT is unset or lacks a contact email (RepeaterBook API rule)")
    drops, kept, total = Counter(), [], 0
    unknown, missing = Counter(), Counter()
    for is_gmrs in ((False, True) if gmrs else (False,)):
        for sid in states:
            data = fetch_state(sid, token, ua, CACHE, use_cache, is_gmrs)
            for raw in data.get("results", []):
                total += 1
                row = Row(raw)
                for k in row.by:
                    if k not in KNOWN_SLUGS:
                        unknown[k] += 1
                for name in REQUIRED:
                    if row.get(name) in (None, ""):
                        missing[name] += 1
                e, why = normalize(raw, lat, lon, is_gmrs)
                if e is None:
                    drops[why] += 1
                elif e["distance_mi"] > radius:
                    drops["outside_radius"] += 1
                else:
                    kept.append(e)
    if unknown:
        print(f"repeaterbook: unknown keys (ignored): {dict(unknown)}", file=sys.stderr)
    if missing:
        print(f"repeaterbook: records missing required keys: {dict(missing)}", file=sys.stderr)
    kept.sort(key=lambda e: e["distance_mi"])
    return kept, {"total": total, "dropped": dict(drops)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lat", type=float, default=CENTER[0])
    ap.add_argument("--lon", type=float, default=CENTER[1])
    ap.add_argument("--miles", type=float, default=RADIUS_MI)
    ap.add_argument("--out", default=os.path.join(CACHE, "repeaterbook.json"))
    ap.add_argument("--states", default=",".join(DEFAULT_STATES), help="comma list of FIPS state ids")
    ap.add_argument("--no-gmrs", action="store_true")
    ap.add_argument("--no-cache", action="store_true", help="always refetch; do not reuse cached responses")
    a = ap.parse_args()
    try:
        kept, rep = fetch(a.lat, a.lon, a.miles, [s.strip() for s in a.states.split(",") if s.strip()], not a.no_cache, not a.no_gmrs)
    except RepeaterBookUnavailable as e:
        sys.exit("error: " + str(e))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w") as f:
        json.dump(kept, f, indent=1)
    print(f"total={rep['total']} kept={len(kept)} fm={sum('fm' in e['modes'] for e in kept)} "
          f"dmr={sum('dmr' in e['modes'] for e in kept)} gmrs={sum(e['gmrs'] for e in kept)} dropped={rep['dropped']} -> {a.out}")


if __name__ == "__main__":
    main()

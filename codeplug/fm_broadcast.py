"""FM broadcast station list for the radio's broadcast receiver (87.5-108 MHz, 100 stored channels).

Source: FCC FM Query (https://transition.fcc.gov/fcc-bin/fmq), pipe-delimited output, licensed full-power FM
stations of the configured states, cached in personal/cache/fm_broadcast.json. Selection: licensed (LIC) stations within
fm_broadcast.radius_km (config) of home, one row per frequency (the strongest), sorted by frequency. If more than fm_broadcast.max_stations qualify, that many
with the best ERP / distance^2 score stay. The FCC data has no station format; the name is the callsign.
Output: personal/out/fm_broadcast.csv, header "Name,Frequency" (anytone-cli --fm-broadcast).
"""
import csv, json, math, os, subprocess, time
import settings
from repeater_model import CACHE, miles

URL = ("https://transition.fcc.gov/fcc-bin/fmq?call=&arn=&state=%s&city=&freq=87.5&fre2=108.0&serv=FM&vac=&facid=&asrn="
       "&class=&list=4&NextTab=Results+to+Next+Page%%2FTab&size=9&status=&sort=freq")
CACHE_FILE = os.path.join(CACHE, "fm_broadcast.json")


def parse_line(line):
    """One FMQ row -> dict, or None for anything that is not a well-formed station row."""
    f = [x.strip() for x in line.split("|")]
    if len(f) < 28 or f[0] != "" or not f[2].endswith("MHz"):
        return None
    try:
        mhz = float(f[2].split()[0])
        erp = max(float(f[14].split()[0]), float(f[15].split()[0]))
        lat = (int(f[20]) + int(f[21]) / 60 + float(f[22]) / 3600) * (1 if f[19] == "N" else -1)
        lon = (int(f[24]) + int(f[25]) / 60 + float(f[26]) / 3600) * (1 if f[23] == "E" else -1)
    except (ValueError, IndexError):
        return None
    return {"call": f[1], "mhz": mhz, "class": f[7], "status": f[9], "city": f[10], "state": f[11], "erp_kw": erp,
            "lat": lat, "lon": lon}


def fetch():
    rows = []
    for st in settings.get()["fm_broadcast"]["states"]:
        # the FCC host answers 403/503 intermittently and refuses Python's TLS stack: curl, retried with backoff
        for attempt in range(5):
            r = subprocess.run(["curl", "-sf", "-m", "120", "--max-filesize", str(32 << 20), "-A", "anytone-codeplug/0.1", URL % st],
                               capture_output=True)
            if r.returncode == 0:
                break
            time.sleep(3 * (attempt + 1))
        else:
            raise ValueError("FCC FM query for %s failed (curl exit %d)" % (st, r.returncode))
        text = r.stdout.decode("utf-8", "replace")
        rows += [x for x in map(parse_line, text.splitlines()) if x]
    if not rows:
        raise ValueError("FCC FM query returned no rows")
    return rows


def load(refresh=False):
    if refresh or not os.path.exists(CACHE_FILE):  # a run without --fetch always reads the cached list
        try:
            rows = fetch()
            os.makedirs(CACHE, exist_ok=True)
            with open(CACHE_FILE + ".tmp", "w") as f:
                json.dump(rows, f)
            os.replace(CACHE_FILE + ".tmp", CACHE_FILE)
        except (OSError, ValueError):
            if not os.path.exists(CACHE_FILE):
                raise
    with open(CACHE_FILE) as f:
        return json.load(f)


def select(rows, lat, lon, radius_km=None, limit=None):
    """-> stations sorted by frequency: dict(name, mhz, call, city, dist_km, erp_kw). Radius and limit default to config fm_broadcast."""
    radius_km = radius_km or settings.get()["fm_broadcast"]["radius_km"]
    limit = limit or settings.get()["fm_broadcast"]["max_stations"]
    best = {}
    for r in rows:
        if r["status"] != "LIC" or not 87.5 <= r["mhz"] <= 108.0:
            continue
        d = miles(lat, lon, r["lat"], r["lon"]) * 1.609344
        if d > radius_km:
            continue
        score = math.log10(max(r["erp_kw"], 1e-3)) * 10 - 20 * math.log10(max(d, 1.0))
        key = round(r["mhz"], 1)
        if key not in best or score > best[key][0]:
            best[key] = (score, r, d)
    top = sorted(best.values(), key=lambda t: -t[0])[:limit]
    out = [{"name": r["call"].removesuffix("-FM")[:16], "mhz": r["mhz"], "call": r["call"], "city": r["city"],
            "dist_km": round(d, 1), "erp_kw": r["erp_kw"]} for _, r, d in top]
    return sorted(out, key=lambda s: s["mhz"])


def build(out_dir, lat, lon, refresh=False):
    """Writes out_dir/fm_broadcast.csv -> (path, stations)."""
    stations = select(load(refresh), lat, lon)
    path = os.path.join(out_dir, "fm_broadcast.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Name", "Frequency"])
        w.writerows([s["name"], "%.1f" % s["mhz"]] for s in stations)
    return path, stations

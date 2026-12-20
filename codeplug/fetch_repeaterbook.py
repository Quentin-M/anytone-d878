"""RepeaterBook repeaters (2m/70cm FM and DMR, on air) near home, through the official API.

Rules: https://www.repeaterbook.com/wiki/doku.php?id=api, and the approval of this app (id 173):
  - Every user sends their own `rbuapp_` token (https://www.repeaterbook.com/user/api_apps.php) and accepts the
    export agreement in their account first.
  - The User-Agent is `anytone-codeplug/<version>` plus the project URL and the user's contact email.
  - Only NJ, NY, CT and PA, for programming one's own radios by hand.
  - Raw responses live in personal/cache/repeaterbook/ for at most 24 hours. `purge` deletes the expired ones at the
    start of every make_codeplugs.py run. Records go straight into the build and never into repeaters.json.

Settings (environment, then the repo-root .env; the token is never printed): REPEATERBOOK_TOKEN, REPEATERBOOK_EMAIL.
The response is untrusted: size, record count and field lengths are bounded and every value is validated.
"""
import http.client, json, os, re, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
import dedupe
from repeater_model import CACHE, in_band, miles, setting

API = "https://www.repeaterbook.com/api/export.php"
DETAILS = "https://www.repeaterbook.com/repeaters/details.php?state_id=%s&ID=%s"
ATTRIBUTION = "Data courtesy of RepeaterBook.com. https://www.repeaterbook.com"
APP = "anytone-codeplug/0.2 (+https://github.com/Quentin-M/anytone-d878; %s)"
STATES = {"09": "CT", "34": "NJ", "36": "NY", "42": "PA"}   # FIPS ids the approval covers
SOURCE = "repeaterbook"
CACHE_DIR = os.path.join(CACHE, "repeaterbook")
MAX_AGE_S = 24 * 3600
MAX_BYTES, MAX_RECORDS, MAX_FIELD = 32 * 1024 * 1024, 20000, 200
MAX_SPLIT_MHZ = 10
ATTEMPTS, MAX_RETRY_AFTER_S, PAUSE_S, TIMEOUT_S = 3, 120, 1, 60
CTCSS = {"62.5", "67.0", "69.3", "71.9", "74.4", "77.0", "79.7", "82.5", "85.4", "88.5", "91.5", "94.8", "97.4", "100.0",
         "103.5", "107.2", "110.9", "114.8", "118.8", "123.0", "127.3", "131.8", "136.5", "141.3", "146.2", "151.4",
         "156.7", "159.8", "162.2", "165.5", "167.9", "171.3", "173.8", "177.3", "179.9", "183.5", "186.2", "189.9",
         "192.8", "196.6", "199.5", "203.5", "206.5", "210.7", "218.1", "225.7", "229.1", "233.6", "241.8", "250.3", "254.1"}
ABBR = {"New Jersey": "NJ", "New York": "NY", "Connecticut": "CT", "Pennsylvania": "PA"}
CALL_RE = re.compile(r"[A-Z0-9/\-]{3,12}")
EMAIL_RE = re.compile(r"[^\s@()<>;]+@[^\s@()<>;]+\.[^\s@()<>;]+")

# The API page names its fields in prose only, so keys are matched without case or punctuation.
FIELDS = {
    "rx": ("frequency",), "tx": ("inputfreq", "inputfrequency"), "pl": ("pl", "plctcssuplink"),
    "tsq": ("tsq", "plctcsstsqdownlink"), "call": ("callsign",), "city": ("nearestcity", "locationnearestcity"),
    "landmark": ("landmark",), "state": ("state",), "lat": ("lat", "latitude"), "lon": ("long", "lon", "longitude"),
    "status": ("operationalstatus",), "fm": ("fmanalog", "analogcapable"), "dmr": ("dmr", "dmrcapable"),
    "cc": ("dmrcolorcode",), "state_id": ("stateid",), "id": ("rptrid", "repeaterid"),
}

SETUP = """%s
  1. Accept the export agreement and generate your `rbuapp_` token: https://www.repeaterbook.com/user/api_apps.php
  2. Put both lines in .env at the repository root:
       REPEATERBOOK_TOKEN=rbuapp_...
       REPEATERBOOK_EMAIL=<your working email>
Build without RepeaterBook data: --no-repeaterbook"""


class RepeaterBookUnavailable(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None   # a redirect would carry the token to another URL; urllib raises HTTPError instead


def credentials():
    """-> (token, User-Agent), or RepeaterBookUnavailable with the setup steps."""
    token, email = setting("REPEATERBOOK_TOKEN"), setting("REPEATERBOOK_EMAIL")
    if not re.fullmatch(r"rbuapp_[\x21-\x7e]+", token):
        raise RepeaterBookUnavailable(SETUP % ("REPEATERBOOK_TOKEN is not an `rbuapp_` token." if token else "REPEATERBOOK_TOKEN is not set."))
    if not EMAIL_RE.fullmatch(email):
        raise RepeaterBookUnavailable(SETUP % "REPEATERBOOK_EMAIL is not set to an email address.")
    return token, APP % email


def fresh(path):
    return 0 <= time.time() - os.path.getmtime(path) < MAX_AGE_S


def purge():
    """Delete raw responses older than 24 hours. -> number deleted."""
    if not os.path.isdir(CACHE_DIR):
        return 0
    old = [f for f in (os.path.join(CACHE_DIR, n) for n in os.listdir(CACHE_DIR)) if not fresh(f)]
    for f in old:
        os.unlink(f)
    return len(old)


def parse(body, what):
    """Response bytes -> list of raw records."""
    if len(body) > MAX_BYTES:
        raise RepeaterBookUnavailable("%s: response larger than %d bytes" % (what, MAX_BYTES))
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as e:
        raise RepeaterBookUnavailable("%s: response is not JSON (%s)" % (what, e))
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list) or not all(isinstance(r, dict) for r in results):
        raise RepeaterBookUnavailable("%s: unexpected response %.300s" % (what, data))
    if not 0 < len(results) <= MAX_RECORDS:
        raise RepeaterBookUnavailable("%s: %d records, expected 1 to %d" % (what, len(results), MAX_RECORDS))
    return results


def request(state_id, token, agent):
    """One GET. Only a 429 is retried, after the wait the server asks for."""
    what = "RepeaterBook %s" % STATES[state_id]
    url = API + "?" + urllib.parse.urlencode({"state_id": state_id, "country": "United States"})
    req = urllib.request.Request(url, headers={"X-RB-App-Token": token, "User-Agent": agent, "Accept": "application/json"})
    opener = urllib.request.build_opener(NoRedirect)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with opener.open(req, timeout=TIMEOUT_S) as r:
                return r.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as e:
            with e:
                detail = e.read(300).decode("utf-8", "replace").strip()
            after = (e.headers.get("Retry-After") or "30").strip()
            if e.code == 429 and attempt < ATTEMPTS and after.isdigit() and int(after) <= MAX_RETRY_AFTER_S:
                time.sleep(int(after))
                continue
            wait = ", Retry-After %s" % after if e.code == 429 else ""
            raise RepeaterBookUnavailable("%s: HTTP %d%s %s" % (what, e.code, wait, detail))
        except (OSError, http.client.HTTPException) as e:
            raise RepeaterBookUnavailable("%s: %s: %s" % (what, type(e).__name__, e))


def state_records(state_id, creds):
    """Raw records of one state, from the 24 h cache or the API. `creds` is called only when a request is needed."""
    path = os.path.join(CACHE_DIR, "state-%s.json" % state_id)
    if os.path.exists(path) and fresh(path):
        with open(path, "rb") as f:
            return parse(f.read(MAX_BYTES + 1), path)
    body = request(state_id, *creds())
    records = parse(body, "RepeaterBook %s" % STATES[state_id])
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(body)
    os.replace(path + ".part", path)
    time.sleep(PAUSE_S)
    return records


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def tone(v):
    """CTCSS 'xxx.x' from the list, DCS 'Dnnn' -> 'DnnnN', anything else (blank, CSQ, junk) -> None."""
    s = v.upper()
    n = number(s)
    if n is not None:
        c = "%.1f" % n
        return c if c in CTCSS else None
    m = re.fullmatch(r"D([0-7]{3})([NI]?)", s)
    return "D%s%s" % (m.group(1), m.group(2) or "N") if m else None


def record(raw, home):
    """One API record -> (repeater record, None) or (None, drop reason)."""
    by = {re.sub(r"[^a-z0-9]", "", str(k).lower()): v for k, v in raw.items()}

    def get(name):
        v = next((by[a] for a in FIELDS[name] if by.get(a) is not None), "")
        return re.sub(r"[\x00-\x1f\x7f]+", " ", str(v)).strip()[:MAX_FIELD]

    rx, tx = number(get("rx")), number(get("tx"))
    if not in_band(rx):
        return None, "out_of_band"
    if re.sub(r"[^a-z]", "", get("status").lower()) not in ("", "onair"):
        return None, "not_on_air"
    modes = [m for m in ("fm", "dmr") if get(m).lower() in ("yes", "true", "1")]
    if not modes:
        return None, "no_fm_or_dmr"
    if tx is None or not abs(tx - rx) <= MAX_SPLIT_MHZ:
        return None, "bad_input_freq"
    lat, lon = number(get("lat")), number(get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or lat == lon == 0:
        return None, "no_coordinates"
    call, city, cc = get("call").upper(), get("city"), get("cc")
    ids = get("state_id"), get("id")
    rx, tx = round(rx, 5), round(tx, 5)
    return {
        "callsign": call if CALL_RE.fullmatch(call) else "", "rx_mhz": rx, "tx_mhz": tx, "modes": modes,
        "fm": {"ctcss_tx": tone(get("pl")), "ctcss_rx": tone(get("tsq"))} if "fm" in modes else None,
        "dmr": {"cc": int(cc) if re.fullmatch(r"\d|1[0-5]", cc, re.ASCII) else None, "networks": ["other"], "network_labels": [],
                "talkgroups": []} if "dmr" in modes else None,
        "gmrs": False, "city": city, "label": (get("landmark") or city).upper(), "state": ABBR.get(get("state"), get("state")),
        "lat": lat, "lon": lon, "distance_mi": round(miles(*home, lat, lon), 1), "sources": [SOURCE],
        "rb_simplex": rx == tx, "rb_url": DETAILS % ids if all(re.fullmatch(r"[0-9]{1,9}", i) for i in ids) else None, "notes": "",
    }, None


def load(home):
    """-> (records of every approved state, nearest first, Counter of drop reasons)."""
    creds = None

    def creds_once():
        nonlocal creds
        creds = creds or credentials()
        return creds

    out, drops = [], Counter()
    for state_id in STATES:
        for raw in state_records(state_id, creds_once):
            r, why = record(raw, home)
            if r is None:
                drops[why] += 1
                continue
            out.append(r)
    if not out:
        raise RepeaterBookUnavailable("RepeaterBook: no usable record, dropped %s" % dict(drops))
    out.sort(key=lambda r: r["distance_mi"])   # one call on one frequency at two sites: the merge keeps the first
    return out, drops


def overlay(repeaters, rb, radius_mi):
    """Collapse RepeaterBook records into `repeaters`: fills gaps, never overrides a source that outranks it.
    The radius applies after the merge: a listing placed outside it still completes a repeater another source places inside.
    -> (records within radius_mi, stats, merge pairs)."""
    stats = Counter()
    out, pairs = dedupe.collapse(list(repeaters) + rb, stats)
    near = [r for r in out if r["distance_mi"] <= radius_mi]
    stats["outside_radius"] = len(out) - len(near)
    return near, stats, pairs

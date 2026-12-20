"""Shared constants and small pure functions for the repeater fetch/merge pipeline."""
import math, os, re
import settings

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
CACHE = os.path.join(ROOT, "personal", "cache")
_cfg = settings.get()
CENTER = (_cfg["home"]["lat"], _cfg["home"]["lon"])   # config home / radius_mi
RADIUS_MI = float(_cfg["radius_mi"])
BANDS = ((144.0, 148.0), (420.0, 450.0))
FREQ_TOL_MHZ = 0.0025
NETWORK_IDS = ("brandmeister", "nj-trbo", "bronx-trbo", "ny-dmr", "dmr-marc", "tgif", "other")


def in_band(mhz):
    return mhz is not None and any(lo <= mhz <= hi for lo, hi in BANDS)


def miles(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(a))


def load_dotenv(path=None):
    """Parse KEY=VALUE lines of the repo .env into a dict. Values are never printed by callers."""
    path = path or os.path.join(ROOT, ".env")
    out = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().removeprefix("export ").strip()
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                out[k] = v
    except FileNotFoundError:
        pass
    return out


def setting(name):
    """Environment first, then repo .env."""
    return (os.environ.get(name) or load_dotenv().get(name) or "").strip()


def normalize_network(raw):
    """Map a free-text network label to one of NETWORK_IDS."""
    s = re.sub(r"[^a-z0-9]+", "", (raw or "").lower())
    if not s:
        return None
    if "brandmeister" in s or s == "bm" or s.startswith("bm") and len(s) <= 4:
        return "brandmeister"
    if "bronx" in s:
        return "bronx-trbo"
    if "njtrbo" in s or "tristate" in s:
        return "nj-trbo"
    if "nydmr" in s:
        return "ny-dmr"
    if "marc" in s:
        return "dmr-marc"
    if "tgif" in s:
        return "tgif"
    return "other"


def base_call(callsign):
    """'W2RCR-BAYONNENJ', 'w2rcr/r', 'W2RCR B' -> 'W2RCR'."""
    return re.split(r"[\s/-]+", (callsign or "").strip().upper())[0]


def same_station(a_call, a_mhz, b_call, b_mhz):
    return bool(base_call(a_call)) and base_call(a_call) == base_call(b_call) and abs(a_mhz - b_mhz) <= FREQ_TOL_MHZ + 1e-9

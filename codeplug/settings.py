"""The one config of the codeplug pipeline.

codeplug.example.json is the committed template and holds every default. personal/codeplug.json holds the real
values (identity, location, and any decision you changed); keys it leaves out fall back to the template.
`use(cfg)` makes a config the active one for the modules that read decisions (names, tg_names, dedupe, llm_fill ...).
"""
import copy, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
EXAMPLE = os.path.join(HERE, "codeplug.example.json")
PERSONAL = os.path.join(ROOT, "personal", "codeplug.json")

REQUIRED = ("callsign", "ham_dmr_id", "home", "radius_mi", "bm_aprs_repeater", "radios")


def merge(base, over):
    """Deep merge: dicts merge key by key, every other value in `over` replaces the one in `base`.
    A null in `over` deletes the key (how a personal config drops a template zone it renamed)."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
            continue
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def defaults():
    with open(EXAMPLE) as f:
        return json.load(f)


HOTKEY_SLOTS = ["Hot Key %d" % i for i in range(1, 7)] + ["Func Key+%s" % c for c in "0123456789*#"]
HOTKEY_CALLS = ("Group Call", "Private Call", "All Call", "Call Tip")
SMS_MAX_COUNT, SMS_MAX_CHARS = 100, 99


def check_hotkeys(hk):
    for slot, d in hk.items():
        if slot == "_doc":
            continue
        if slot not in HOTKEY_SLOTS:
            raise ValueError("hotkeys: unknown slot %r (slots: %s)" % (slot, ", ".join(HOTKEY_SLOTS)))
        if d.get("call") not in HOTKEY_CALLS:
            raise ValueError("hotkeys.%s: call must be one of %s, got %r" % (slot, ", ".join(HOTKEY_CALLS), d.get("call")))
        kind, _, arg = str(d.get("contact", "")).partition(":")
        if (kind, arg) != ("private", "other_home") and not (kind == "tg" and arg.isdigit()):
            raise ValueError("hotkeys.%s: contact must be 'private:other_home' or 'tg:<id>', got %r" % (slot, d.get("contact")))


def check_sms(texts):
    if len(texts) > SMS_MAX_COUNT:
        raise ValueError("sms_presets: %d messages, the radio holds %d" % (len(texts), SMS_MAX_COUNT))
    for t in texts:
        if not t or len(t) > SMS_MAX_CHARS or not all(32 <= ord(c) < 127 for c in t):
            raise ValueError("sms_presets: %r must be 1-%d printable ASCII characters" % (t, SMS_MAX_CHARS))


def with_defaults(over):
    cfg = merge(defaults(), over)
    missing = [k for k in REQUIRED if k not in cfg]
    if missing:
        raise ValueError("config lacks %s" % ", ".join(missing))
    zones = cfg["zones"]
    unknown = [z for z in cfg["static_channels"] if z != "_doc" and z not in zones["order"]]
    if unknown:
        raise ValueError("static_channels for zones not in zones.order: %s" % unknown)
    for role, name in zones["roles"].items():
        if name not in zones["order"]:
            raise ValueError("zones.roles.%s = %r is not in zones.order" % (role, name))
    import keys
    keys.settings_for(cfg["keys"])   # unknown slots and function names fail here
    check_hotkeys(cfg["hotkeys"])
    check_sms(cfg["sms_presets"])
    return cfg


def load(path=None):
    """Template + personal file -> effective config. A missing personal file leaves the template (placeholder identity)."""
    path = path or PERSONAL
    over = {}
    if os.path.exists(path):
        with open(path) as f:
            over = json.load(f)
    return with_defaults(over)


_active = None


def use(cfg):
    global _active
    _active = cfg
    return cfg


def get():
    """The active config; template + personal file until `use` is called."""
    global _active
    if _active is None:
        _active = load()
    return _active


def precedence_rank(source):
    """Rank of a record source tag in sources.precedence (0 wins). RepeaterBook tags (repeaterbook-csv ...) share one rank."""
    order = get()["sources"]["precedence"]
    tag = "repeaterbook" if source.startswith("repeaterbook") else source
    return order.index(tag) if tag in order else len(order)


def outranks(a, b):
    return precedence_rank(a) < precedence_rank(b)

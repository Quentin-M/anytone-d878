#!/usr/bin/env python3
"""Build two complete D878UVII codeplugs (radio A, radio B) from personal/repeaters.json and personal/codeplug.json.

  python3 codeplug/make_codeplugs.py [--fetch] [--no-repeaterbook] [--no-llm] [--audit] [--no-contacts] [--out DIR]
                                           [--write A|B [--port PATH] [--with-contacts [--verify-contacts]]]

Writes personal/out/{A,B}/ (CSVs, settings.json, codeplug.atd, summary.txt) and personal/out/contacts.csv.
Both radios are identical except the per-radio identity fields in plan() (see RADIO_DIFF in the tests).
--fetch runs fetch_all.py first (fetch + merge into repeaters.json) and refreshes the radioid.net user database.
Then: dedupe, optional claude clarification of gaps (cached, --no-llm skips), build A and B, dryrun, audit.
RepeaterBook (fetch_repeaterbook.py: API, raw responses kept in memory under 24 h) fills the FM zone and missing DMR color codes; a failed
fetch stops the run. --no-repeaterbook builds without it.
--write programs one radio after a good build (radio_write.py: backup, write, restart wait, read back, compare).
"""
from collections import Counter
import argparse, csv, json, os, re, subprocess, sys, time, urllib.request
from repeater_model import CACHE, HERE, ROOT, base_call, in_band, miles
import bandplan, dedupe, dmr_plans, keys, names, settings, tg_names

CLI = os.path.join(ROOT, "build", "cli", "anytone-cli")
BASELINE = os.path.join(ROOT, "personal", "backup-2026-12-12.atd")
OUT = os.path.join(ROOT, "personal", "out")
CONFIG = settings.PERSONAL
USER_CSV = os.path.join(CACHE, "radioid_user.csv")
USER_URL = "https://radioid.net/static/user.csv"

CTCSS = {"62.5", "67.0", "69.3", "71.9", "74.4", "77.0", "79.7", "82.5", "85.4", "88.5", "91.5", "94.8", "97.4", "100.0",
         "103.5", "107.2", "110.9", "114.8", "118.8", "123.0", "127.3", "131.8", "136.5", "141.3", "146.2", "151.4",
         "156.7", "159.8", "162.2", "165.5", "167.9", "171.3", "173.8", "177.3", "179.9", "183.5", "186.2", "189.9",
         "192.8", "196.6", "199.5", "203.5", "206.5", "210.7", "218.1", "225.7", "229.1", "233.6", "241.8", "250.3", "254.1"}

NO_LOCAL_TG_PLAN = "no talkgroup/slot info"

CHANNEL_HEADER = ["No.", "Channel Name", "Receive Frequency", "Transmit Frequency", "Channel Type", "Transmit Power",
                  "Band Width", "CTCSS/DCS Decode", "CTCSS/DCS Encode", "Contact TG/DMR ID", "Radio ID",
                  "Busy Lock/TX Permit", "Squelch Mode", "PTT ID", "Color Code", "Slot", "Scan List",
                  "Receive Group List", "PTT Prohibit", "Talk Around(Simplex)", "APRS Report Type",
                  "Digital APRS Report Channel", "Exclude Roaming", "DMR Mode", "Contact", "APRS RX", "SMS Confirmation"]


def fq(v):
    return "%.5f" % float(v)


FIT_COLLISIONS = []   # (wanted name, name given) for every channel/contact name that was already taken
MERGE_LOG = {}        # dedupe pairs, llm log and RepeaterBook stats of the last run, for AUDIT.md
PLANS = {}


def zcfg():
    return settings.get()["zones"]


def role(r):
    return zcfg()["roles"][r]


def fit(base, suffix, taken):
    """<=16 byte unique name: base shortened to leave room for suffix (and a counter when taken)."""
    s = base[:16 - len(suffix)].rstrip() + suffix
    n = 2
    first = s
    while s in taken:
        tag = str(n)
        s = base[:16 - len(suffix) - len(tag)].rstrip() + tag + suffix
        n += 1
    if s != first:
        FIT_COLLISIONS.append((first, s))
    taken.add(s)
    return s


def resolve_offset(r):
    """-> (record or None, event). Records are programmed exactly as the source lists them; the only skip is a tx the
    radio must not or cannot send on (outside the 144-148 / 420-450 MHz ham bands).
    event = (kind, reason), kind in ok, simplex (rx == tx, name gets ' S'), samefreq (rx == tx, plain name),
    nonstandard (kept), skipped."""
    rx, tx = r["rx_mhz"], r["tx_mhz"]
    if not in_band(rx):
        return None, ("skipped", "rx %.4f out of band" % rx)
    if not in_band(tx):
        return None, ("skipped", "tx %.4f outside the ham bands / radio TX range" % tx)
    r = dict(r)
    if abs(rx - tx) < 1e-6:
        r["same_freq"] = True
        if r.get("rb_simplex"):
            r["simplex"] = True
            return r, ("simplex", "listed as simplex on RepeaterBook")
        seg = bandplan.simplex_segment(rx)
        if seg:
            r["simplex"] = True
            return r, ("simplex", seg)
        return r, ("samefreq", "rx == tx, not a band-plan simplex frequency; programmed as listed")
    if "brandmeister" not in r["sources"] and not bandplan.standard_split(rx, tx):
        return r, ("nonstandard", "nonstandard split %+.3f MHz, kept" % (tx - rx))
    return r, ("ok", "")


def static_simplex_freqs():
    """(rx MHz, digital) of every static channel of the simplex zone and the analog channels of the APRS zone."""
    sc = settings.get()["static_channels"]
    return {(round(c["rx"], 4), bool(c.get("dmr"))) for z in (role("simplex"), role("aprs")) for c in sc.get(z, []) if not c.get("dmr")} \
        | {(round(c["rx"], 4), True) for c in sc.get(role("simplex"), []) if c.get("dmr")}


def drop_redundant_simplex(recs, offset_log, skipped):
    """Drop a record with rx == tx whose rx is (a) the output of a programmed repeater (a simplex node would key
    into it) or (b) a frequency the SIMPLEX zone already has in the same mode. -> remaining records."""
    outputs = {}
    for r in recs:
        if not r.get("same_freq"):
            outputs.setdefault(round(r["rx_mhz"], 4), r)
    static = static_simplex_freqs()
    keep = []
    for r in recs:
        why = None
        if r.get("same_freq"):
            rx = round(r["rx_mhz"], 4)
            if rx in outputs:
                o = outputs[rx]
                why = "rx is the output of repeater %s %.4f -> %.4f" % (o["callsign"] or "-", o["rx_mhz"], o["tx_mhz"])
            elif any((rx, dig) in static for dig in ((("dmr" in r["modes"]),) if "fm" not in r["modes"] else (False,))):
                why = "duplicates a channel of the SIMPLEX zone"
        if why:
            who = r["callsign"] or r.get("label", "-")
            offset_log[r["_log"]] = ("dropped", who, r["rx_mhz"], r["tx_mhz"], why)
            skipped.append((who, r["rx_mhz"], "simplex node dropped: " + why))
        else:
            keep.append(r)
    return keep


def station_name(r, suffix, taken):
    """Unique display name: 'CALL City' + suffix, sized to names.width(). A collision gets a counter in the city part."""
    call = base_call(r["callsign"])
    city = r.get("city") or r.get("label") or ""
    for k in range(1, 100):
        tag = "" if k == 1 else str(k)
        cand = names.station_name(call, city if call else names.clean_city(city) or "RPT", tag + suffix)
        if cand not in taken:
            if k > 1:
                FIT_COLLISIONS.append((names.station_name(call, city, suffix), cand))
            taken.add(cand)
            return cand
    raise ValueError("no free name for %s" % r["callsign"])


def full_name(r):
    return "%s %s" % (r["callsign"] or "-", (r.get("city") or r.get("label") or "").strip())


def tone(v):
    if v in (None, "", 0):
        return "Off"
    s = str(v)
    if s.startswith("D"):
        return s
    s = "%.1f" % float(s)
    return s if s in CTCSS else "Off"


class Talkgroups:
    """id -> contact entry. Group and private calls with the same id are distinct entries. Group names come from
    tg_names: BrandMeister 'BM x', repeater names for repeater-specific talkgroups, '<NET> x <id>' for other networks."""

    def __init__(self, data_names, bm_usage=None, local_net=None, usage=None):
        self.entries = {}   # (id, call_type) -> name
        self.usage = usage or {}         # id -> programmed repeaters (any network) where it is static, nearest first
        self.list_order, self.other_id, self.aprs_id, self.favourites = [], None, None, []
        self.names = set()
        self.data_names = data_names     # id -> name as the sources give it
        self.bm_usage = bm_usage or {}   # id -> programmed BrandMeister repeaters where it is static
        self.local_net = local_net if local_net is not None else {}   # id -> network id of a programmed local repeater

    def name_for(self, tg):
        if tg in tg_names.overrides():
            return tg_names.overrides()[tg]
        if tg in tg_names.fixed():
            return tg_names.fixed()[tg]
        api = self.data_names.get(tg)
        if tg in tg_names.bm_known():
            return tg_names.bm_name(tg, api, [])
        if tg in tg_names.local_short():   # generic network talkgroups (1, 2, 3, 13, 444, 3172 ...) are never named after one repeater
            return tg_names.local_name(tg, api, self.local_net[tg]) if tg in self.local_net else tg_names.bm_prefix() + tg_names.local_short()[tg]
        if not api and self.usage.get(tg):   # no name anywhere: the repeaters that carry it name it
            return tg_names.repeaters_name(self.usage[tg])
        if tg in self.bm_usage or tg not in self.local_net:
            return tg_names.bm_name(tg, api, self.bm_usage.get(tg, []))
        return tg_names.local_name(tg, api, self.local_net[tg])

    def group(self, tg):
        key = (tg, "Group Call")
        if key not in self.entries:
            n = self.name_for(tg)[:names.width()]
            prefixes = (tg_names.bm_prefix(),) + tuple(tg_names.tgcfg()["network_prefix"].values())
            if n in self.names and not n.startswith(prefixes):   # same repeater carries two unnamed talkgroups: tell them apart by the id tail
                n = ("%s %s" % (n[:names.width() - 5].rstrip(), str(tg)[-4:]))[:names.width()]
            self.entries[key] = fit(n, "", self.names)
        return self.entries[key]

    def private(self, name, dmr_id):
        key = (dmr_id, "Private Call")
        if key not in self.entries:
            self.entries[key] = fit(name, "", self.names)
        return self.entries[key]

    def listing(self):
        """[(id, call type, name)] in radio order: config talkgroups.list_order, then whatever is left sorted by name."""
        placed, seen = [], set()

        def put(key):
            if key in self.entries and key not in seen:
                seen.add(key)
                placed.append(key)

        for rule in self.list_order:
            kind, _, arg = rule.partition(":")
            if rule == "other_home":
                put((self.other_id, "Private Call"))
            elif rule == "favourites":
                for t in self.favourites:
                    put((t, "Group Call"))
            elif rule == "aprs_contact":
                put((self.aprs_id, "Private Call"))
            elif rule == "rest":
                for key in sorted((k for k in self.entries if k not in seen), key=lambda k: (self.entries[k], k)):
                    put(key)
            elif kind in ("group", "private") and arg.isdigit():
                put((int(arg), "Group Call" if kind == "group" else "Private Call"))
            else:
                raise ValueError("talkgroups.list_order: unknown rule %r" % rule)
        for key in sorted((k for k in self.entries if k not in seen), key=lambda k: (self.entries[k], k)):
            put(key)
        return [(tg, ct, self.entries[(tg, ct)]) for tg, ct in placed]


def static_by_slot(rep):
    out = {1: [], 2: []}
    for t in rep["dmr"]["talkgroups"]:
        if t.get("kind", "static") == "static" and t["slot"] in out and t["tg"] not in out[t["slot"]]:
            out[t["slot"]].append(t["tg"])
    return out


def pick_bm_slot(rep, slot_by_call):
    """The one slot of a DMR BM channel: a config override by base callsign, else the slot BrandMeister links, TS1 when
    both (or neither is known) are linked."""
    if base_call(rep["callsign"]) in slot_by_call:
        return int(slot_by_call[base_call(rep["callsign"])])
    linked = rep["dmr"].get("bm_linked_slots") or [1, 2]
    return 1 if 1 in linked else 2


def local_network(rep):
    nets = [n for n in rep["dmr"]["networks"] if n != "brandmeister"]
    for n in settings.get()["networks"]["order"]:
        if n in nets:
            return n
    return None


def main_tg(tgs):
    net = settings.get()["networks"]
    for p in net["main_pref"]:
        if p in tgs:
            return p
    rest = [t for t in tgs if t not in net["worldwide_tgs"]] or tgs  # worldwide groups make poor defaults
    return rest[0] if rest else None


class Plan:
    """Everything one radio needs, as plain tables."""

    def __init__(self):
        self.roam_name = settings.get()["roaming"]["zone_name"]
        self.channels = []       # dicts, see chan()
        self.zones = {}          # name -> [channel dict], in order
        self.rxgroups = {}       # name -> [tg ids]
        self.roaming = []        # (name, rx, tx, cc, slot, bm)
        self.skipped = []        # (callsign, rx, reason)
        self.dup_channels = []   # channels refused because an identical one exists in the zone
        self.seen_keys = set()
        self.notes = []
        self.startup = {}
        self.offset_log = []     # (kind, callsign, rx, tx, reason) for every record resolve_offset touched
        self.blocks = []         # (zone, first No., last No., channels, block size)
        self.hotkeys = []        # (slot, call, contact name)
        self.sms = []            # prefab SMS texts

    def add(self, zone, **kw):
        power = settings.get()["power"]
        ch = {"zone": zone, "power": power["by_zone"].get(zone, power["default"]), "bw": "25K", "dec": "Off", "enc": "Off", "dmr": False, "excl": "On",
              "prohibit": "Off", "aprs": "Off", "aprs_report_channel": 1, "aprs_rx": False, "sms_confirmation": False,
              "contact": "", "radio_id": "", "cc": "", "slot": "", "rxgroup": "None", "dmr_mode": "Repeater", "talkaround": "Off"}
        ch.update(kw)
        if ch.get("rep") is not None and "full" not in ch:
            ch["full"] = full_name(ch["rep"])
        identity = lambda c: (round(c["rx"], 5), round(c["tx"], 5), c["dmr"], c["cc"], c["slot"], c["contact"], c.get("ctype"), c["enc"], c["dec"])
        key = (zone, *identity(ch))
        if key in self.seen_keys:
            self.dup_channels.append((zone, ch["name"], ch["rx"]))
            return next(c for c in self.zones[zone] if identity(c) == key[1:])
        self.seen_keys.add(key)
        self.channels.append(ch)
        self.zones.setdefault(zone, []).append(ch)
        return ch


def load_json(path):
    with open(path) as f:
        return json.load(f)


DIGITAL_REPORT_TYPES = (None, "D-Digital", "D+A TX D")   # the radio refuses any other type as the report channel (F79)


def home_report_settings(report, channels, other_home_id):
    """Digital report slot 2: the beacon goes to the other radio as a private call on the named static channel."""
    if set(report) != {"channel", "slot"}:
        raise ValueError("aprs.home_report needs exactly channel and slot, got %s" % sorted(report))
    ch = next((c for c in channels if c["name"] == report["channel"]), None)
    if ch is None:
        raise ValueError("aprs.home_report.channel %r: no static channel with that name" % report["channel"])
    if not ch["dmr"] or ch.get("ctype") not in DIGITAL_REPORT_TYPES:
        raise ValueError("aprs.home_report.channel %r must be a D-Digital or D+A TX D channel, it is %s"
                         % (report["channel"], ch.get("ctype") or "analog"))
    if report["slot"] not in (0, 1, 2):
        raise ValueError("aprs.home_report.slot must be 0 (channel slot), 1 or 2, got %r" % report["slot"])
    return {"aprs.digital_report_channel_2": report["channel"], "aprs.digital_report_call_type_2": "Private Call",
            "aprs.digital_report_tg_2": other_home_id, "aprs.digital_report_slot_2": report["slot"]}


def plan(cfg, repeaters, radio):
    """Pure: config + repeater records + radio key ('A'/'B') -> Plan, tgs, settings, friends, radio ids."""
    cfg = settings.use(settings.with_defaults(cfg))
    other = "B" if radio == "A" else "A"
    del FIT_COLLISIONS[:]
    me, you = cfg["radios"][radio], cfg["radios"][other]
    call, ham_id = cfg["callsign"], cfg["ham_dmr_id"]
    zc, tc, nc = cfg["zones"], cfg["talkgroups"], cfg["networks"]
    max_zone, max_scan = zc["max_channels"], zc["scan_list_cap"]
    home_prefix = cfg["names"]["home_contact_prefix"]
    home_name, other_name = home_prefix + radio, home_prefix + other
    Z_HOME, Z_APRS, Z_BM, Z_LOCAL, Z_FM, Z_GMRS = (role(k) for k in ("home", "aprs", "bm", "local", "fm", "gmrs"))
    aprs_cfg = cfg["aprs"]
    tokens = {"home": home_name, "other_home": other_name, "call": call}
    hlat, hlon = cfg["home"]["lat"], cfg["home"]["lon"]
    radius = cfg["radius_mi"]

    recs = []
    p0_skipped, offset_log = [], []
    for r in repeaters:
        if r.get("lat") is None or r.get("tx_mhz") is None:
            continue
        dist = miles(hlat, hlon, r["lat"], r["lon"])
        if dist > radius:
            continue
        who = r["callsign"] or r.get("label", "-")
        orig = r
        r, (kind, why) = resolve_offset(orig)
        offset_log.append((kind, who, orig["rx_mhz"], r["tx_mhz"] if r else orig["tx_mhz"], why))
        if r is None:
            p0_skipped.append((who, orig["rx_mhz"], why))
            continue
        r["dist"] = dist
        r["_log"] = len(offset_log) - 1
        recs.append(r)
    recs = drop_redundant_simplex(recs, offset_log, p0_skipped)
    recs.sort(key=lambda r: (round(r["dist"], 3), r["rx_mhz"], r["callsign"]))

    data_names = {}
    for r in recs:
        for t in (r["dmr"] or {}).get("talkgroups", []):
            if t.get("name") and t["tg"] not in data_names:
                data_names[t["tg"]] = t["name"]
    is_bm = lambda r: "brandmeister" in r["sources"] or r.get("bm_plan")
    bm = [r for r in recs if is_bm(r) and r["dmr"] and r["dmr"]["cc"] is not None and not r.get("same_freq")]
    bm_usage = {}
    for r in bm:
        for t in r["dmr"]["talkgroups"]:
            if t.get("kind", "static") == "static" and r not in bm_usage.setdefault(t["tg"], []):
                bm_usage[t["tg"]].append(r)
    usage = {}
    for r in recs:
        for t in (r["dmr"] or {}).get("talkgroups", []):
            if t.get("kind", "static") == "static" and not any(base_call(x["callsign"]) == base_call(r["callsign"]) for x in usage.setdefault(t["tg"], [])):
                usage[t["tg"]].append(r)
    tgs = Talkgroups(data_names, bm_usage, usage=usage)
    p = Plan()
    p.skipped += p0_skipped
    p.offset_log = offset_log
    taken = set()

    # fixed talkgroup contacts
    favourites = tc["favourites"]
    for t in favourites + tc["extra_contacts"] + sorted(tc["regional"]):
        tgs.group(t)
    for c in tc["private_contacts"]:
        tgs.private(c["name"], c["id"])
    tgs.private(aprs_cfg["contact_name"], aprs_cfg["contact_id"])
    tgs.private(other_name, you["home_id"])   # a radio lists only the other radio; its own id is in the radio id list
    tgs.list_order, tgs.other_id, tgs.favourites = tc["list_order"], you["home_id"], favourites
    tgs.aprs_id = aprs_cfg["contact_id"]

    def rxgroup(name, tg_list):
        seen, out = set(), []
        for t in tg_list + favourites:
            if t not in seen:
                seen.add(t)
                out.append(t)
                tgs.group(t)
        p.rxgroups[name] = out[:64]

    def add_static(zone):
        """The configured static channels of a zone (config static_channels)."""
        for d in cfg["static_channels"].get(zone, []):
            d = dict(cfg["static_dmr_defaults"] if d.get("dmr") else {}, **d)
            kw = {k: d[k] for k in ("bw", "dec", "enc", "squelch", "power", "prohibit", "excl", "talkaround", "aprs", "aprs_rx",
                                    "aprs_report_channel", "sms_confirmation") if k in d}
            if "type" in d:
                kw["ctype"] = d["type"]
            tx = d["tx"] if "tx" in d else round(d["rx"] + d.get("tx_offset_mhz", 0), 5)
            if d.get("dmr"):
                kw.update(dmr=True, cc=d["cc"], slot=d["slot"], dmr_mode=d["dmr_mode"], radio_id=d["radio_id"].format(**tokens))
                kind, _, arg = d["contact"].partition(":")
                kw["contact"] = tgs.private(other_name, you["home_id"]) if (kind, arg) == ("private", "other_home") else tgs.group(int(arg))
            p.add(zone, name=fit(d["name"], "", taken), rx=d["rx"], tx=tx, dist=0, **kw)

    # ---------------- home zone
    add_static(Z_HOME)

    # ---------------- DMR BM
    aprs_call = cfg["bm_aprs_repeater"].upper()   # empty: no dedicated BM APRS channel, every BM channel beacons
    bm_tg = tgs.group(tc["bm_default_tg"])
    aprs_rep = next((r for r in bm if base_call(r["callsign"]) == aprs_call), None) if aprs_call else None
    if aprs_rep is None and aprs_call:
        p.notes.append("APRS repeater %s not in BrandMeister data" % aprs_call)
    slot_by_call = {k.upper(): v for k, v in cfg.get("bm_slot_by_call", {}).items() if not k.startswith("_")}
    for r in bm:
        slot = pick_bm_slot(r, slot_by_call)
        name = station_name(r, "", taken)
        rxgroup(name, static_by_slot(r)[slot])
        p.add(Z_BM, name=name, rx=r["rx_mhz"], tx=r["tx_mhz"], dmr=True, cc=r["dmr"]["cc"], slot=slot,
                   bw="12.5K", contact=bm_tg, radio_id=call, rxgroup=name, aprs="Digital", excl="Off",
                   dist=r["dist"], rep=r)
    if aprs_rep is not None:
        aprs_slot = pick_bm_slot(aprs_rep, slot_by_call)
        rxgroup(aprs_cfg["channel_name"], static_by_slot(aprs_rep)[aprs_slot])
        p.add(Z_APRS, name=aprs_cfg["channel_name"], rx=aprs_rep["rx_mhz"], tx=aprs_rep["tx_mhz"], dmr=True, cc=aprs_rep["dmr"]["cc"],
              slot=aprs_slot, bw="12.5K", contact=tgs.private(aprs_cfg["contact_name"], aprs_cfg["contact_id"]),
              radio_id=call, rxgroup=aprs_cfg["channel_name"], aprs="Digital", dist=0, rep=aprs_rep)
        taken.add(aprs_cfg["channel_name"])
    add_static(Z_APRS)

    # ---------------- DMR LOCAL: static channels, then the non-BrandMeister repeaters
    add_static(Z_LOCAL)
    net_tgs = {}
    local = []
    for r in recs:
        d = r["dmr"]
        if not d:
            continue
        net = local_network(r)
        if net is None:
            if is_bm(r):
                continue
            if "brandmeister" in d["networks"] and "brandmeister" not in r["sources"]:
                p.skipped.append((r["callsign"], r["rx_mhz"], "radioid says BrandMeister but not in BM API (stale)"))
            continue
        if d["cc"] is None:
            p.skipped.append((r["callsign"], r["rx_mhz"], "%s: no color code" % nc["labels"][net]))
            continue
        by_slot = {1: [], 2: []}
        for t in d["talkgroups"]:
            if t["slot"] in by_slot and t["tg"] not in by_slot[t["slot"]]:
                by_slot[t["slot"]].append(t["tg"])
        mains = {s: main_tg(by_slot[s]) for s in (1, 2) if by_slot[s]}
        if not mains:
            mains = {int(k): v for k, v in nc["plan_main"].get(net, {}).items()}
        if not mains:
            p.skipped.append((r["callsign"], r["rx_mhz"], "%s: %s" % (nc["labels"][net], NO_LOCAL_TG_PLAN)))
            continue
        local.append((r, net, mains))
    NET_RANK = nc["rank"]
    for r, net, mains in local:
        labels_l = " ".join(r["dmr"].get("network_labels") or []).lower()
        nid = "interstate" if "interstate" in labels_l else net
        for t in {x["tg"] for x in r["dmr"]["talkgroups"]} | set(nc["plan_tgs"].get(net, [])) | set(mains.values()):
            if nid not in NET_RANK or t not in tgs.local_net or NET_RANK.index(nid) < NET_RANK.index(tgs.local_net[t]):
                tgs.local_net[t] = nid
    for r, net, mains in local:
        for slot, tg in sorted(mains.items())[:1 if r.get("same_freq") else 2]:
            if len(p.zones.get(Z_LOCAL, [])) >= max_zone:
                p.skipped.append((r["callsign"], r["rx_mhz"], "%s zone full (%d)" % (Z_LOCAL, max_zone)))
                break
            net_tgs.setdefault(net, [])
            for t in nc["plan_tgs"].get(net, []) + [tg]:
                if t not in net_tgs[net]:
                    net_tgs[net].append(t)
            simplex = r.get("simplex")
            name = station_name(r, " S" if simplex else " %d" % slot, taken)
            p.add(Z_LOCAL, name=name, rx=r["rx_mhz"], tx=r["tx_mhz"], dmr=True, cc=r["dmr"]["cc"], slot=slot,
                  bw="12.5K", contact=tgs.group(tg), radio_id=call, rxgroup=nc["labels"][net], excl="Off",
                  dist=r["dist"], rep=r, dmr_mode="Simplex" if r.get("same_freq") else "Repeater")
    for net, lst in net_tgs.items():
        rxgroup(nc["labels"][net], lst)

    # ---------------- FM / GMRS repeaters
    fm_names, gmrs_rpts = [], []
    for r in recs:
        if not r.get("fm") and "fm" not in r["modes"]:
            continue
        f = r.get("fm") or {}
        row = (r, tone(f.get("ctcss_tx")), tone(f.get("ctcss_rx")))
        if r.get("gmrs"):
            gmrs_rpts.append(row)
        elif in_band(r["rx_mhz"]):
            fm_names.append(row)
    for r, tx_tone, rx_tone in fm_names:
        if len(p.zones.get(Z_FM, [])) >= max_zone:
            p.skipped.append((r["callsign"] or r["label"], r["rx_mhz"], "%s zone full (%d)" % (Z_FM, max_zone)))
            continue
        label = station_name(r, " S" if r.get("simplex") else "", taken)
        p.add(Z_FM, name=label, rx=r["rx_mhz"], tx=r["tx_mhz"], enc=tx_tone, dec=rx_tone,
              squelch="CTCSS/DCS" if rx_tone != "Off" else "Carrier", dist=r["dist"], rep=r)

    # ---------------- GMRS: static channels, then the repeaters
    add_static(Z_GMRS)
    for r, tx_tone, rx_tone in gmrs_rpts:
        p.add(Z_GMRS, name=station_name(r, "", taken), rx=r["rx_mhz"], tx=r["tx_mhz"], enc=tx_tone, dec=rx_tone,
              squelch="CTCSS/DCS" if rx_tone != "Off" else "Carrier", dist=r["dist"], rep=r)

    # ---------------- every other configured zone is static (MURS, SIMPLEX, NOAA ...)
    for z in zc["order"]:
        if z not in (Z_HOME, Z_APRS, Z_BM, Z_LOCAL, Z_FM, Z_GMRS):
            add_static(z)

    # scan lists, channel scan list names, roaming exclusion for non-roaming zones
    for z, chans in p.zones.items():
        for ch in chans:
            ch["scanlist"] = z
    for ch in p.channels:
        if ch["zone"] in zc["exclude_roaming"]:
            ch["excl"] = "On"

    # roaming: BM first then local, one entry per repeater, nearest 64
    seen = set()
    roam = []
    for zone in cfg["roaming"]["from_zones"]:
        for ch in p.zones.get(zone, []):
            key = (round(ch["rx"], 4), round(ch["tx"], 4))
            if key in seen:
                continue
            seen.add(key)
            roam.append((ch["name"], ch["rx"], ch["tx"], ch["cc"], ch["slot"]))
    p.roaming = roam
    p.roam_zone = roam[:cfg["roaming"]["max_members"]]

    # TGs used by the radio-specific / group lists
    for name, members in list(p.rxgroups.items()):
        for t in members:
            tgs.group(t)

    for z, chans in p.zones.items():
        if z in zc["sorted_by_distance"]:
            chans.sort(key=lambda c: (round(c["dist"], 3), c["rx"]))   # stable: both slots of one repeater stay adjacent
    zones_in_use = [z for z in zc["order"] if p.zones.get(z)]
    st = zc["startup"]
    sa, sb = st["a"], (st["b"] if aprs_rep is not None else st["b_without_aprs"])
    p.startup = {"zone_a": sa["zone"], "channel_a": sa["channel"], "zone_b": sb["zone"], "channel_b": sb["channel"]}
    p.zone_order = zones_in_use
    p.zone_ab = {}
    for z in zones_in_use:
        m = p.zones[z]
        a = m[0]   # A == B in every zone; the first channel unless config zones.default_channel names one
        want = zc["default_channel"].get(z)
        if want:
            def wanted(c):
                if "name" in want:
                    return c["name"] == want["name"]
                return (c.get("rep") and base_call(c["rep"]["callsign"]) == want["callsign"]
                        and abs(c["rx"] - want["rx_mhz"]) < 1e-4 and c.get("slot") == want.get("slot", c.get("slot")))
            a = next((c for c in m if wanted(c)), None)
            if a is None:
                p.notes.append("zones.default_channel %s: no channel matches %s, using %s" % (z, want, m[0]["name"]))
                a = m[0]
        p.zone_ab[z] = (a, a)

    # channel "No." blocks: one contiguous block per zone, starting at a multiple of the minimum size, room to grow
    bk = zc["block"]
    start = bk["first_no"]
    for z in zones_in_use:
        n = len(p.zones[z])
        size = max(bk["min_size"], -(-int(n * bk["growth"] + 0.999) // bk["min_size"]) * bk["min_size"])
        for i, ch in enumerate(p.zones[z]):
            ch["no"] = start + i
        p.blocks.append((z, start, start + size - 1, n, size))
        start += size
    if start - 1 > bk["max_no"]:
        raise ValueError("channel blocks need numbers up to %d, the radio has %d" % (start - 1, bk["max_no"]))

    settings_out = dict(cfg["radio_settings"])
    settings_out.update({
        "optional.roaming_zone": cfg["roaming"]["zone_name"],
        "aprs.digital_report_slot_1": 0,   # the channel's own slot: BrandMeister is on TS2 only at some repeaters
        "aprs.digital_report_tg_1": aprs_cfg["contact_id"],
        "aprs.auto_tx_interval": aprs_cfg["interval_index"],   # index in 30 s steps, 0 = off
        "aprs.your_call": call[:6],
        "aprs.your_call_ssid": me["aprs_ssid"],
    })
    if aprs_cfg.get("home_report"):
        settings_out.update(home_report_settings(aprs_cfg["home_report"], p.channels, you["home_id"]))
    settings_out.update(keys.settings_for(cfg["keys"]))
    # Radio ID list order is the same on both radios: ham id, HOME-A, HOME-B
    radio_ids = [(call, ham_id)] + [(home_prefix + r, cfg["radios"][r]["home_id"]) for r in ("A", "B")]
    friends = [(other_name, you["home_id"])]
    p.hotkeys = []
    for slot, d in cfg["hotkeys"].items():
        if slot == "_doc":
            continue
        kind, _, arg = d["contact"].partition(":")
        contact = tgs.private(other_name, you["home_id"]) if kind == "private" else tgs.group(int(arg))
        p.hotkeys.append((slot, d["call"], contact))
    p.sms = list(cfg["sms_presets"])
    return p, tgs, settings_out, radio_ids, friends


# ---------------------------------------------------------------- writers

def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_all(p, tgs, radio_settings, radio_ids, friends, d):
    os.makedirs(d, exist_ok=True)
    rows = []
    for ch in sorted(p.channels, key=lambda c: c["no"]):
        dmr = ch["dmr"]
        rows.append([ch["no"], ch["name"], fq(ch["rx"]), fq(ch["tx"]), ch.get("ctype") or ("D-Digital" if dmr else "A-Analog"), ch["power"], ch["bw"],
                     ch["dec"], ch["enc"], 0 if dmr else "", ch["radio_id"] if dmr else "", "Off",
                     ch.get("squelch", "Carrier"), "Off", ch["cc"], ch["slot"], ch["scanlist"], ch["rxgroup"],
                     ch["prohibit"], ch["talkaround"], ch["aprs"], ch["aprs_report_channel"] if ch["aprs"] == "Digital" else "",
                     ch["excl"], ch["dmr_mode"], ch["contact"] if dmr else "", "On" if ch["aprs_rx"] else "",
                     "On" if ch["sms_confirmation"] else ""])
    write_csv(os.path.join(d, "channels.csv"), CHANNEL_HEADER, rows)

    write_csv(os.path.join(d, "order.csv"), ["Zone", "Position", "Channel Name", "Distance mi", "Receive Frequency"],
              [[z, i, c["name"], "%.3f" % c["dist"], fq(c["rx"])] for z in p.zone_order if z in zcfg()["sorted_by_distance"]
               for i, c in enumerate(p.zones[z], 1)])
    key = lambda c: (c["name"], fq(c["rx"]), fq(c["tx"]))
    zrows = []
    for i, z in enumerate(p.zone_order, 1):
        m = [key(c) for c in p.zones[z]]
        a, b = (key(c) for c in p.zone_ab[z])
        zrows.append([i, z, 0, "|".join(k[0] for k in m), "|".join(k[1] for k in m), "|".join(k[2] for k in m),
                      a[0], a[1], a[2], b[0], b[1], b[2]])
    write_csv(os.path.join(d, "zones.csv"),
              ["No.", "Zone Name", "Zone Hide", "Zone Channel Member", "Zone Channel Member RX Frequency",
               "Zone Channel Member TX Frequency", "A Channel", "A Channel RX Frequency", "A Channel TX Frequency",
               "B Channel", "B Channel RX Frequency", "B Channel TX Frequency"], zrows)

    srows = []
    for z in p.zone_order:
        m = [key(c) for c in p.zones[z][:zcfg()["scan_list_cap"]]]
        srows.append([z, "|".join(k[0] for k in m), "|".join(k[1] for k in m), "|".join(k[2] for k in m),
                      zcfg()["scan_revert_channel"]])
    write_csv(os.path.join(d, "scanlists.csv"),
              ["Scan List Name", "Member", "Member RX Frequency", "Member TX Frequency", "Revert Channel"], srows)

    trows = [[i, tg, name, ct, "None"] for i, (tg, ct, name) in enumerate(tgs.listing(), 1)]
    write_csv(os.path.join(d, "talkgroups.csv"), ["No.", "Radio ID", "Name", "Call Type", "Call Alert"], trows)
    write_csv(os.path.join(d, "radio_ids.csv"), ["No.", "Radio ID", "Name"],
              [[i, rid, n] for i, (n, rid) in enumerate(radio_ids, 1)])
    write_csv(os.path.join(d, "rxgroups.csv"), ["No.", "Group Name", "Members"],
              [[i, n, "|".join(str(t) for t in m)] for i, (n, m) in enumerate(p.rxgroups.items(), 1)])
    write_csv(os.path.join(d, "roaming_channels.csv"),
              ["Name", "Receive Frequency", "Transmit Frequency", "Color Code", "Slot"],
              [[n, fq(rx), fq(tx), cc, slot] for n, rx, tx, cc, slot in p.roaming])
    write_csv(os.path.join(d, "roaming_zones.csv"), ["Zone Name", "Members"],
              [[p.roam_name, "|".join(c[0] for c in p.roam_zone)]])
    write_csv(os.path.join(d, "friends.csv"), ["Name", "DMR ID"], friends)
    write_csv(os.path.join(d, "hotkeys.csv"), ["Key", "Call", "Contact"], p.hotkeys)
    with open(os.path.join(d, "sms.txt"), "w") as f:
        f.write("".join(t + "\n" for t in p.sms))
    with open(os.path.join(d, "settings.json"), "w") as f:
        json.dump(radio_settings, f, indent=2, sort_keys=True)
        f.write("\n")


def download_users(url, dest):
    """Fetch the radioid user database next to `dest`; replace `dest` only when the file looks right.
    A failed or malformed download leaves the current file alone. -> None, or the reason it failed."""
    tmp = dest + ".tmp"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "anytone-codeplug/0.1"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
        with open(tmp, newline="", encoding="utf-8", errors="replace") as f:
            head = f.readline()
        if "RADIO_ID" not in head:
            raise ValueError("unexpected header %r" % head[:60])
        os.replace(tmp, dest)
        return None
    except (OSError, ValueError) as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        return "%s: %s" % (type(e).__name__, e)


def ensure_contacts(refresh):
    """Write OUT/contacts.csv from the radioid user database. --fetch (refresh) always downloads it again."""
    os.makedirs(CACHE, exist_ok=True)
    if refresh or not os.path.exists(USER_CSV):
        why = download_users(USER_URL, USER_CSV)
        if why and not os.path.exists(USER_CSV):
            sys.exit("cannot download %s and there is no cached copy: %s" % (USER_URL, why))
        if why:
            print("radioid download failed, keeping the current %s: %s" % (USER_CSV, why))
    out = os.path.join(OUT, "contacts.csv")
    max_contacts = settings.get()["contacts"]["max_entries"]
    clean = lambda s: re.sub(r"[,\"\r\n]+", " ", s or "").strip()
    n = 0
    with open(USER_CSV, newline="", encoding="utf-8", errors="replace") as fi, open(out, "w", newline="") as fo:
        rd = csv.DictReader(fi)
        w = csv.writer(fo)
        w.writerow(["No.", "Radio ID", "Callsign", "Name", "City", "State", "Country", "Remarks", "Call Type", "Call Alert"])
        for row in rd:
            try:
                rid = int(row["RADIO_ID"])
            except (ValueError, KeyError, TypeError):
                continue
            n += 1
            if n > max_contacts:
                sys.exit("radioid user database has more than %d contacts, more than the radio holds; "
                         "filter %s before building" % (max_contacts, USER_CSV))
            name = clean("%s %s" % (row.get("FIRST_NAME", ""), row.get("LAST_NAME", "")))
            w.writerow([n, rid, clean(row.get("CALLSIGN")), name, clean(row.get("CITY")), clean(row.get("STATE")),
                        clean(row.get("COUNTRY")), "", "Private Call", "None"])
    return out, n


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(out_dir, cfg, config_path, repeaters_path, rb, flags):
    """MANIFEST.json: what a run read, so the same inputs rebuild the same CSVs. Paths are names, never absolute."""
    import hashlib, parse_notes
    inputs = {"repeaters.json": repeaters_path, "dmr_plans.json": dmr_plans.PLANS_FILE, "radioid_user.csv": USER_CSV,
              "fm_broadcast.json": os.path.join(CACHE, "fm_broadcast.json"), "config": config_path}
    hashes = {k: sha256_file(v) if os.path.exists(v) else None for k, v in inputs.items()}
    if rb is not None:
        hashes["repeaterbook"] = hashlib.sha256(json.dumps(rb, sort_keys=True).encode()).hexdigest()
    src = hashlib.sha256()
    for name in sorted(os.listdir(HERE)):
        if name.endswith((".py", ".json")) and not name.startswith("test_"):
            src.update(name.encode())
            with open(os.path.join(HERE, name), "rb") as f:
                src.update(f.read())
    git = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True).stdout.strip()
    manifest = {
        "generator": {"git_commit": git("rev-parse", "HEAD"),
                      "uncommitted_changes": bool(git("status", "--porcelain", "--", "codeplug", "cps/cli", "cps/anytone-lib")),
                      "sources_sha256": src.hexdigest()},
        "inputs_sha256": hashes,
        "effective_config_sha256": hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest(),
        "flags": flags,
        "llm_cache_keys": sorted(parse_notes.USED_KEYS),
    }
    with open(os.path.join(out_dir, "MANIFEST.json"), "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    return manifest


def write_radio(a, out_dir):
    """--write: program the chosen radio from the build in out_dir. -> True when the read back equals the build."""
    import radio_write
    env = radio_write.real_env()
    ssids = {}
    for r in sorted(os.listdir(out_dir)):
        f = os.path.join(out_dir, r, "codeplug.atd")
        if os.path.isfile(f):
            m = radio_write.SSID.search(open(f, encoding="utf-8", errors="replace").read())
            if m:
                ssids[r] = int(m.group(1))
    identity = radio_write.identity_by_ssid(ssids) if len(set(ssids.values())) == len(ssids) else None
    tools = (CLI, os.path.join(ROOT, "build", "tests", "contacts-tool"), os.path.join(ROOT, "personal"))
    opts = dict(port=a.port, with_contacts=a.with_contacts, verify_contacts=a.verify_contacts)
    try:
        if a.write == "both":
            if not identity:
                print("--write both needs a distinct APRS SSID per radio to tell them apart")
                return False
            done = radio_write.program_each(env, {r: os.path.join(out_dir, r, "codeplug.atd") for r in ssids}, *tools,
                                            identity, **opts)
            for r, (_, report) in sorted(done.items()):
                print("radio %s: %s" % (r, report))
            print(">> all radios written. Unplug the last one.")
            return all(ok for ok, _ in done.values())
        ok, report = radio_write.program(env, a.write, os.path.join(out_dir, a.write, "codeplug.atd"), *tools,
                                         identity=identity, **opts)
    except radio_write.RadioError as e:
        print("radio %s: %s" % (a.write, e))
        return False
    print(report)
    return ok


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr)


def build_radio(radio, cfg, repeaters, contacts, out_dir, attribution=None, fm_csv=None, contacts_why=""):
    p, tgs, radio_settings, radio_ids, friends = plan(cfg, repeaters, radio)
    PLANS[radio] = (p, list(FIT_COLLISIONS))
    d = os.path.join(out_dir, radio)
    write_all(p, tgs, radio_settings, radio_ids, friends, d)
    atd = os.path.join(d, "codeplug.atd")
    j = lambda n: os.path.join(d, n)
    cmd = [CLI, "build", BASELINE, atd, "--clear-channels", "--channels", j("channels.csv"), "--zones", j("zones.csv"),
           "--scanlists", j("scanlists.csv"), "--talkgroups", j("talkgroups.csv"), "--radio-ids", j("radio_ids.csv"),
           "--rxgroups", j("rxgroups.csv"), "--roaming-channels", j("roaming_channels.csv"),
           "--roaming-zones", j("roaming_zones.csv"), "--settings", j("settings.json"),
           "--startup-zone-a", p.startup["zone_a"], "--startup-channel-a", p.startup["channel_a"],
           "--startup-zone-b", p.startup["zone_b"], "--startup-channel-b", p.startup["channel_b"]]
    cmd += ["--hotkeys", j("hotkeys.csv"), "--sms", j("sms.txt")]
    if fm_csv:
        cmd += ["--fm-broadcast", fm_csv]
    if contacts:
        cmd += ["--contacts", contacts, "--friends", j("friends.csv")]
    n_contacts = sum(1 for _ in open(contacts)) - 1 if contacts else 0
    n_fm = sum(1 for _ in open(fm_csv)) - 1 if fm_csv else 0
    rc, build_out = run(cmd)
    with open(j("build.log"), "w") as f:
        f.write(build_out)
    if rc:
        sys.exit("build failed for radio %s (%s):\n%s" % (radio, j("build.log"), build_out[-2000:]))
    rc, dry = run([CLI, "dryrun", atd])
    with open(j("dryrun.log"), "w") as f:
        f.write(dry)
    ok = rc == 0 and any(l.startswith("OK") for l in dry.splitlines())
    rc, fields = run([CLI, "dryrun", atd, "--fields"])
    with open(j("fields.txt"), "w") as f:
        f.write("\n".join(l for l in fields.splitlines() if l.startswith("field ")) + "\n")

    lines = ["radio %s  (home id %s -> contact %s)" % (radio, cfg["radios"][radio]["home_id"], cfg["names"]["home_contact_prefix"] + ("B" if radio == "A" else "A")),
             "dryrun: %s" % ("OK" if ok else "FAILED"), ""]
    for z in p.zone_order:
        a, b = p.zone_ab[z]
        lines.append("zone %-10s %3d channels  scan list %2d  A=%s  B=%s" % (z, len(p.zones[z]), min(len(p.zones[z]), cfg["zones"]["scan_list_cap"]), a["name"], b["name"]))
    lines += ["", "transmit power per zone (config power)"]
    for z in p.zone_order:
        pw = Counter(c["power"] for c in p.zones[z] if c["prohibit"] != "On")
        lines.append("  %-10s %s" % (z, ", ".join("%s x%d" % kv for kv in sorted(pw.items())) if pw else "receive only"))
    lines += ["", "channel number blocks (No. in channels.csv, block rule in config zones.block)",
              "  %-10s %5s %5s %6s %6s" % ("zone", "first", "last", "count", "size")]
    lines += ["  %-10s %5d %5d %6d %6d" % b for b in p.blocks] + [""]
    lines += ["total channels %d, talkgroups %d, rx groups %d, roaming channels %d, roaming zone members %d" %
              (len(p.channels), len(tgs.entries), len(p.rxgroups), len(p.roaming), len(p.roam_zone)),
              "startup A: %(zone_a)s / %(channel_a)s   B: %(zone_b)s / %(channel_b)s" % p.startup,
              "contacts: %s" % (("included, %d entries, friends applied" % n_contacts) if contacts else "skipped (%s)" % contacts_why),
              "fm broadcast: %s" % ("%d stations" % n_fm if fm_csv else "skipped"), "", "skipped repeaters (%d):" % len(p.skipped)]
    lines += ["  %-14s %9.4f  %s" % s for s in p.skipped]
    if attribution:
        lines += ["", attribution]
        lines += ["  %-16s %s" % (c["name"], c["rep"]["rb_url"]) for c in p.channels if (c.get("rep") or {}).get("rb_url")]
    lines += ["", "notes:"] + ["  " + n for n in p.notes] + ["", "dryrun output:", dry.strip()]
    with open(j("summary.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    return ok, "\n".join(lines[:12])


def main(argv=None):
    global OUT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true", help="refresh the sources (BrandMeister, radioid) and re-merge first")
    ap.add_argument("--no-repeaterbook", action="store_true", help="build without RepeaterBook data (no FM repeaters)")
    ap.add_argument("--no-llm", action="store_true", help="deterministic only: records needing clarification stay skipped")
    ap.add_argument("--audit", action="store_true", help="after the build, ask claude for a review of the output (AUDIT-llm.md)")
    ap.add_argument("--no-fm-broadcast", action="store_true", help="skip the FCC FM broadcast station list")
    ap.add_argument("--no-contacts", action="store_true", help="skip the radioid.net user database (faster)")
    ap.add_argument("--write", choices=("A", "B", "both"), help="after a good build, program this radio (both: each in turn, swap when told) over USB (backup, write, restart wait, read back)")
    ap.add_argument("--port", help="serial port for --write (default: the only /dev/cu.usbmodem*)")
    ap.add_argument("--with-contacts", action="store_true", help="with --write: also send the DMR contact database (slow)")
    ap.add_argument("--verify-contacts", action="store_true", help="with --with-contacts: read the contacts back and compare (slow)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--repeaters", default=os.path.join(ROOT, "personal", "repeaters.json"))
    a = ap.parse_args(argv)
    if a.with_contacts and not a.write:
        ap.error("--with-contacts needs --write")
    if a.verify_contacts and not a.with_contacts:
        ap.error("--verify-contacts needs --with-contacts")
    if a.write and a.with_contacts and a.no_contacts:
        ap.error("--with-contacts conflicts with --no-contacts")
    OUT = a.out
    import fetch_repeaterbook
    fetch_repeaterbook.purge()
    if a.fetch:
        rc = subprocess.run([sys.executable, os.path.join(HERE, "fetch_all.py")]).returncode
        if rc:
            sys.exit("fetch_all.py failed (%d)" % rc)
    if not os.path.exists(CLI):
        sys.exit("missing %s: cmake --build build --target anytone-cli" % CLI)
    cfg, repeaters = settings.use(settings.load(a.config)), load_json(a.repeaters)
    summary = {"input": len(repeaters), "by_source": Counter("+".join(sorted(r["sources"])) for r in repeaters)}

    attribution = rb_info = rb = None
    if a.no_repeaterbook:
        repeaters, pairs = dedupe.collapse(repeaters)
    else:
        attribution = fetch_repeaterbook.ATTRIBUTION
        print(attribution)
        try:
            rb, drops = fetch_repeaterbook.load((cfg["home"]["lat"], cfg["home"]["lon"]))
        except fetch_repeaterbook.RepeaterBookUnavailable as e:
            sys.exit("error: %s" % e)
        repeaters, st, pairs = fetch_repeaterbook.overlay(repeaters, rb, cfg["radius_mi"])
        rb_info = {"kept": len(rb) - st["outside_radius"], "dropped": {**drops, "outside_radius": st["outside_radius"]}}
        summary["rb_cc_filled"] = st["cc_filled"]
    plan_log = []
    plans = dmr_plans.load()
    if plans:
        repeaters, plan_log = dmr_plans.apply(repeaters, plans)
    llm_log, asked = [], 0
    import parse_notes
    if not a.no_llm:
        import llm_fill
        repeaters, more, asked = llm_fill.resolve_pairs(repeaters)
        pairs += more
        repeaters, llm_log = llm_fill.fill(repeaters)
    MERGE_LOG.update(pairs=pairs, llm=llm_log, rb=rb_info, plans=plan_log)
    summary.update(records=len(repeaters), pairs=len(pairs), pair_questions=asked)

    os.makedirs(OUT, exist_ok=True)
    contacts, contacts_why = None, "--no-contacts"
    if not a.no_contacts:
        contacts, n = ensure_contacts(a.fetch)
        print("contacts: %d users -> %s" % (n, contacts))
        min_contacts = cfg["contacts"]["min_entries"]
        if n < min_contacts:
            print("contacts-tool needs >= %d entries; skipping contacts" % min_contacts)
            contacts, contacts_why = None, "only %d users, contacts-tool needs %d" % (n, min_contacts)
    fm_csv = None
    if not a.no_fm_broadcast:
        import fm_broadcast
        try:
            fm_csv, fm_stations = fm_broadcast.build(OUT, cfg["home"]["lat"], cfg["home"]["lon"], refresh=a.fetch)
            MERGE_LOG["fm_broadcast"] = fm_stations
        except (OSError, ValueError) as e:
            print("fm broadcast list skipped: %s" % e)
    dry = {}
    for radio in ("A", "B"):
        dry[radio], _ = build_radio(radio, cfg, repeaters, contacts, OUT, attribution, fm_csv, contacts_why)

    write_manifest(OUT, cfg, a.config, a.repeaters, rb,
                   {"fetch": a.fetch, "no_repeaterbook": a.no_repeaterbook, "no_llm": a.no_llm, "no_contacts": a.no_contacts, "no_fm_broadcast": a.no_fm_broadcast})
    import audit
    violations = audit.write(os.path.join(OUT, "AUDIT.md"), OUT, PLANS["A"], MERGE_LOG)
    findings = None
    if a.audit:
        findings = audit.llm_review(OUT)
    print_summary(summary, dry, violations, llm_log, parse_notes.STATS, rb_info, attribution, findings)
    good = all(dry.values()) and not violations
    if a.write:
        if not good:
            sys.exit("not programming radio %s: the build has failures" % a.write)
        sys.exit(0 if write_radio(a, OUT) else 1)
    sys.exit(0 if good else 1)


def print_summary(sm, dry, violations, llm_log, stats, rb_info, attribution, findings):
    p = PLANS["A"][0]
    print("\n== summary ==")
    print("sources   %d records %s" % (sm["input"], dict(sm["by_source"])))
    if rb_info:
        print("          repeaterbook kept %d, dropped %s, cc filled %d" %
              (rb_info["kept"], rb_info["dropped"], sm.get("rb_cc_filled", 0)))
    print("merged    %d pairs collapsed (%d asked the model) -> %d records" % (sm["pairs"], sm["pair_questions"], sm["records"]))
    new = stats["items"] - stats["cache_hits"]
    print("llm       %d items: %d cached, %d new, %d calls (%d failed); gap fill accepted %d of %d" %
          (stats["items"], stats["cache_hits"], new, stats["calls"], stats["calls_failed"],
           sum(r["accepted"] for r in llm_log), len(llm_log)))
    print("skipped   %d repeaters (see AUDIT.md)" % len(p.skipped))
    print("zones     " + "  ".join("%s %d" % (z, len(p.zones[z])) for z in p.zone_order))
    print("dryrun    A %s  B %s   audit %s" % tuple(["OK" if dry["A"] else "FAILED", "OK" if dry["B"] else "FAILED",
                                                    "clean" if not violations else "%d violations" % len(violations)]))
    for v in violations[:10]:
        print("  violation:", v)
    if attribution:
        print(attribution)
    if findings is not None:
        print("llm review: %d findings -> %s" % (len(findings), os.path.join(OUT, "AUDIT-llm.md")))
        for f in findings:
            print("  [%s] %s: %s" % (f["severity"], f["where"], f["problem"]))


if __name__ == "__main__":
    main()

"""Verified DMR talkgroup plans (dmr_plans.json) as a record source.

Precedence of sources: config sources.precedence (default BrandMeister API > dmr_plans > radioid > RepeaterBook > LLM).
A repeater plan (scope "repeater") matches one record by base callsign + rx; a network plan (callsign "*")
fills repeaters of that network that have a color code and no talkgroups yet.
Entry: {callsign, rx_mhz, tx_mhz?, network, cc, talkgroups:[{tg,name,slot}], scope, source_urls, confidence, note}.
"""
import json, os, re
import settings
from repeater_model import HERE, base_call, same_station

PLANS_FILE = os.path.join(HERE, "dmr_plans.json")
MAX_PLANS = 500


def net_ids(label):
    """Plan network label -> internal network ids it covers."""
    s = re.sub(r"[^a-z0-9]+", "", (label or "").lower())
    out = []
    if "brandmeister" in s:
        out.append("brandmeister")
    if "nydmr" in s:
        out.append("ny-dmr")
    if "bronx" in s:
        out.append("bronx-trbo")
    if "njtrbo" in s:
        out.append("nj-trbo")
    if "marc" in s:
        out.append("dmr-marc")
    return out or ["other"]


def load(path=PLANS_FILE):
    """-> list of validated entries; a missing, empty or unparsable file means no plans."""
    try:
        with open(path) as f:
            raw = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw[:MAX_PLANS]:
        if not isinstance(e, dict) or not isinstance(e.get("callsign"), str) or e.get("scope") not in ("repeater", "network"):
            continue
        tgs = [{"tg": int(t["tg"]), "name": str(t.get("name") or ""), "slot": int(t["slot"])}
               for t in e.get("talkgroups") or [] if isinstance(t, dict) and str(t.get("tg", "")).isdigit() and t.get("slot") in (1, 2)]
        cc = e.get("cc")
        out.append({"callsign": e["callsign"].upper(), "rx": e.get("rx_mhz"), "tx": e.get("tx_mhz"),
                    "network": str(e.get("network") or ""), "cc": cc if isinstance(cc, int) and 0 <= cc <= 15 else None,
                    "tgs": tgs, "scope": e["scope"], "conf": e.get("confidence") or "unknown", "urls": list(e.get("source_urls") or [])})
    return out


def _apply_to(r, e, tgs, cc, nets):
    d = dict(r["dmr"] or {"cc": None, "networks": [], "network_labels": [], "talkgroups": []})
    if cc is not None:
        d["cc"] = cc
    d["networks"] = list(nets)
    d["network_labels"] = [e["network"]]
    d["talkgroups"] = [{"tg": t["tg"], "name": t["name"], "slot": t["slot"], "kind": "static", "network": nets[0], "source": "dmr-plan"} for t in tgs]
    r["dmr"] = d
    if "dmr" not in r["modes"]:
        r["modes"] = sorted(set(r["modes"]) | {"dmr"})
    r["sources"] = list(r["sources"]) + (["dmr-plan"] if "dmr-plan" not in r["sources"] else [])
    r["plan"] = {"conf": e["conf"], "scope": e["scope"], "network": e["network"], "urls": e["urls"]}
    r["bm_plan"] = nets == ["brandmeister"]


def outranked(r):
    """The record comes from a source that config sources.precedence ranks above dmr_plans."""
    return any(settings.outranks(s, "dmr_plans") for s in r["sources"])


def apply(records, plans):
    """-> (records, log rows (callsign, rx, scope, confidence, what)). Records are copied, inputs untouched."""
    recs = [dict(r) for r in records]
    log = []
    for e in (p for p in plans if p["scope"] == "repeater"):
        hits = [r for r in recs if e["rx"] is not None and same_station(r["callsign"], r["rx_mhz"], e["callsign"], e["rx"])]
        if not hits:
            log.append((e["callsign"], e["rx"], "repeater", e["conf"], "no matching record in range, ignored"))
            continue
        for r in hits:
            if outranked(r):
                log.append((e["callsign"], e["rx"], "repeater", e["conf"], "a higher-precedence source wins this record, plan ignored"))
                continue
            what = ["talkgroups " + (",".join("%d/TS%d" % (t["tg"], t["slot"]) for t in e["tgs"]) or "none")]
            if e["tx"] is not None and abs(e["tx"] - (r.get("tx_mhz") or 0)) > 1e-6:
                what.append("tx %s -> %.5f" % (r.get("tx_mhz"), e["tx"]))
                r["tx_mhz"] = e["tx"]
            _apply_to(r, e, e["tgs"], e["cc"], net_ids(e["network"]))
            log.append((e["callsign"], e["rx"], "repeater", e["conf"], "; ".join(what)))
    for e in (p for p in plans if p["scope"] == "network"):
        want = set(net_ids(e["network"]))
        label = re.sub(r"[^a-z0-9]+", "", e["network"].lower())
        n = 0
        for r in recs:
            d = r["dmr"]
            if not d or d.get("cc") is None or d.get("talkgroups") or r.get("plan") or outranked(r):
                continue
            have = set(d.get("networks") or [])
            labels = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in d.get("network_labels") or []}
            if want == {"other"}:
                hit = any(l and l in label or (l and label.startswith(l)) for l in labels) and have == {"other"}
            else:
                hit = bool(have & want)
            if not hit:
                continue
            _apply_to(r, e, e["tgs"], None, [next(iter(have & want), "other")] if want != {"other"} else ["other"])
            n += 1
        log.append(("*", None, "network", e["conf"], "%s: %d repeaters with a color code and no talkgroups" % (e["network"], n)))
    return recs, log

"""Deterministic talkgroup (contact) names. 16 characters are stored, the first 12 carry the meaning.

  BrandMeister TG          bm_prefix + short name      BM TriState, BM NJ, BM Local 9
  one programmed repeater  '<CALL> <city>'             WK2M JC          (TG static on exactly one repeater,
                                                                         or BM names it after a club, or no BM name)
  2+ repeaters, no name    'BM <id>'                   BM 358358
  other network            '<NET> <name> <id>'         NYD Metro 444, NJT TriState 2
Pure functions; Talkgroups in make_codeplugs.py holds the per-build state.
"""
import re
import names
import settings
from repeater_model import base_call

LIMIT = 16   # bytes the radio stores per contact name (hardware)


def tgcfg():
    return settings.get()["talkgroups"]


def bm_known():
    return {int(k): v for k, v in tgcfg()["bm_names"].items()}


def fixed():
    return {int(k): v for k, v in tgcfg()["fixed_names"].items()}


def local_short():
    return {int(k): v for k, v in tgcfg()["network_short_names"].items()}


def overrides():
    """Curated full names (config talkgroups.names): they win over every other rule."""
    return {int(k): v for k, v in tgcfg()["names"].items()}


def repeaters_name(repeaters):
    """Name of a talkgroup that has no name anywhere, from the repeaters that carry it statically (nearest first):
    one callsign -> '<CALL> <city>', n callsigns -> '<nearest CALL>+<n-1>'."""
    calls = list(dict.fromkeys(base_call(r["callsign"]) for r in repeaters if base_call(r["callsign"])))
    if len(calls) <= 1:
        return repeater_label(repeaters[0])
    return "%s+%d" % (calls[0], len(calls) - 1)


def bm_prefix():
    return tgcfg()["bm_prefix"]


def bm_short():
    """Characters left for the short name after the prefix."""
    return names.width() - len(bm_prefix())


CALL_RE = re.compile(r"\b[A-Z]{1,2}[0-9][A-Z]{1,4}\b")
CLUB_WORDS = re.compile(r"\b(club|arc|ars|ara|races|repeater|assoc\w*|society|group)\b", re.I)
JUNK = re.compile(r"\*|\([^)]*\)|\bPTT\b|\bTG\b|\bFT\b", re.I)


def club_like(api_name):
    """The BrandMeister name is a callsign or a club, not a topic."""
    n = (api_name or "").strip()
    return bool(CALL_RE.search(n.upper())) or bool(CLUB_WORDS.search(n))


def short_phrase(text, n):
    """A free-text talkgroup name in at most n characters: whole, then vowels after the first letter dropped, then cut."""
    s = re.sub(r"\s+", " ", JUNK.sub(" ", text or "")).strip(" -_.")
    s = re.sub(r"\s*-\s*", " ", s).strip()
    if len(s) <= n:
        return s
    words = s.split()
    out = ""
    for w in words:
        cand = (out + " " + w).strip()
        if len(cand) > n:
            break
        out = cand
    return out or names.drop_vowels(words[0], n)[:n]


def repeater_label(rec):
    return names.station_name(base_call(rec["callsign"]), rec.get("city") or rec.get("label") or "", "", names.width())


def owner(repeaters):
    """The repeater that names a talkgroup: the only one, or the nearest of the callsign that holds more than half of
    them (a club with two sites). `repeaters` is in distance order. None when no callsign dominates."""
    if len(repeaters) == 1:
        return repeaters[0]
    count = {}
    for r in repeaters:
        count[base_call(r["callsign"])] = count.get(base_call(r["callsign"]), 0) + 1
    call, n = max(count.items(), key=lambda kv: (kv[1], kv[0]))
    return next(r for r in repeaters if base_call(r["callsign"]) == call) if call and n * 2 > len(repeaters) else None


def bm_name(tg, api_name, repeaters):
    """Group-call name of a BrandMeister talkgroup. `repeaters` = programmed repeaters where it is static."""
    if tg in bm_known():
        return bm_prefix() + bm_known()[tg]
    own = owner(repeaters) if repeaters else None
    if own is not None:
        return repeater_label(own)
    api = JUNK.sub(" ", api_name or "").strip()
    if not api:
        return "%s%d" % (bm_prefix(), tg)
    if club_like(api):
        if repeaters:
            call = CALL_RE.search(api.upper())
            return bm_prefix() + (call.group(0) if call else short_phrase(api, bm_short()))
        return repeater_label_from_name(api, tg)
    return bm_prefix() + short_phrase(api, bm_short())


def repeater_label_from_name(api, tg):
    """Club-named talkgroup that is on no programmed repeater: keep the club token, else the id."""
    call = CALL_RE.search(api.upper())
    return bm_prefix() + call.group(0) if call else "%s%d" % (bm_prefix(), tg)


def local_name(tg, plan_name, net):
    """'<NET> <name> <id>' for a talkgroup of a non-BrandMeister network, at most 16 characters."""
    pfx = tgcfg()["network_prefix"].get(net, tgcfg()["network_prefix"].get("other", "DMR"))
    tail = " %d" % tg
    short = local_short().get(tg) or re.sub(r"\s*%d$" % tg, "", short_phrase(plan_name or "", LIMIT))
    limit = names.width()
    room = limit - len(pfx) - 1 - len(tail)
    short = short[:max(room, 0)].rstrip()
    return (pfx + (" " + short if short else "") + tail)[:limit]

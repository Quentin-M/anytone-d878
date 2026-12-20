"""Short, deterministic channel names: 'CALL City' sized to the visible display width.

Pure functions, no I/O. The display facts behind the width are in REFERENCE.md section 8.
"""
import re
import settings

STORAGE = 16      # bytes the radio stores per channel name (hardware)


def width():
    """Visible characters of a name; measured on the radio, set in config names.width (REFERENCE.md section 8)."""
    return min(settings.get()["names"]["width"], STORAGE)


def known():
    """Whole-city short forms from config names.city_abbreviations, matched on the whole cleaned city or its first words."""
    return {k.upper(): v for k, v in settings.get()["names"]["city_abbreviations"].items()}


STATE_TAIL = re.compile(r"[\s,]+(NJ|NY|CT|PA|NEW JERSEY|NEW YORK|USA)(\s+USA)?$", re.I)
TOWN_TAIL = re.compile(r"\s+(TWP|TOWNSHIP|TWNSHP|BORO|BOROUGH|VILLAGE|CITY OF)\.?$", re.I)
VOWELS = "aeiouAEIOU"


def clean_city(raw):
    """'ELIZABETH NJ' / 'Mt Olive Twp, NJ' / 'Manhattan NYC' -> display-cased city without state or township tail."""
    s = re.sub(r"[-_/]+", " ", (raw or "").strip())
    s = s.split(",")[0].strip() if "," in s and not STATE_TAIL.search(s.split(",")[0]) else s
    for _ in range(2):
        s = STATE_TAIL.sub("", s)
        s = TOWN_TAIL.sub("", s)
    s = re.sub(r"[^A-Za-z0-9 ]+", "", s).strip()
    return " ".join(w[:1].upper() + w[1:].lower() if not w.isupper() or len(w) > 3 else w for w in s.split())


def known_short(city):
    up = city.upper()
    known_forms = known()
    if up in known_forms:
        return known_forms[up]
    words = up.split()
    for k in range(len(words) - 1, 0, -1):          # 'Manhattan West Side' -> Manhattan
        if " ".join(words[:k]) in known_forms:
            return known_forms[" ".join(words[:k])]
    return None


def drop_vowels(word, keep):
    """Remove vowels after the first letter, last vowel first, until the word is at most `keep` long."""
    w = list(word)
    for i in range(len(w) - 1, 0, -1):
        if len(w) <= keep:
            break
        if w[i] in VOWELS:
            del w[i]
    return "".join(w)


def short_city(city, n):
    """City fitted into n characters: whole, known short form, vowels dropped, initials of leading words, cut."""
    c = clean_city(city)
    if n <= 0 or not c:
        return ""
    if len(c) <= n:
        return c
    k = known_short(c)
    if k and len(k) <= n:
        return k
    words = c.split()
    squeezed = " ".join(drop_vowels(w, 1) if i < len(words) - 1 else w for i, w in enumerate(words))
    out = drop_vowels(squeezed.replace(" ", ""), n) if len(words) == 1 else None
    if out is None:
        lead = "".join(w[0] for w in words[:-1])
        out = lead + drop_vowels(words[-1], max(n - len(lead), 1))
    return out[:n]


def station_name(call, city, suffix="", width=None):
    """'CALL City' + suffix in at most `width` characters. The callsign is never cut."""
    width = width or globals()["width"]()
    call = (call or "").strip()
    room = width - len(call) - len(suffix) - (1 if call else 0)
    c = short_city(city, room) if room >= settings.get()["names"]["min_city"] or not call else ""
    if call and c:
        return "%s %s%s" % (call, c, suffix)
    return ((call or c) + suffix)[:width] if not call else call + suffix

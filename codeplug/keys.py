"""Programmable keys: function names -> radio indices.

The names are the AT-D878UVII list KEY_FUNCTION_D878UVII of cps/anytone-lib/src/constants.cpp (read from that file, so the
generator and the library cannot drift). Config `keys` maps a key slot to a function name; unknown names and slots fail.
"""
import os, re
import settings

CONSTANTS = os.path.join(settings.ROOT, "cps", "anytone-lib", "src", "constants.cpp")
SLOTS = ("pf1_short", "pf2_short", "pf3_short", "p1_short", "p2_short",
         "pf1_long", "pf2_long", "pf3_long", "p1_long", "p2_long",
         "digit0_long", "digit1_long", "digit2_long", "digit3_long", "digit4_long",
         "digit5_long", "digit6_long", "digit7_long", "digit8_long", "digit9_long")
FIELD = "optional.%s_key_D878UVII"   # settings.json key of a slot


def function_names(path=CONSTANTS):
    """The key function names in index order."""
    with open(path) as f:
        src = f.read()
    m = re.search(r"KEY_FUNCTION_D878UVII\s*=\s*\{(.*?)\};", src, re.S)
    if not m:
        raise ValueError("KEY_FUNCTION_D878UVII not found in %s" % path)
    return re.findall(r'"([^"]*)"', m.group(1))


def settings_for(keys, names=None):
    """{slot: function name} -> {settings.json key: index}. Raises ValueError for an unknown slot or function name."""
    names = names or function_names()
    unknown = [s for s in keys if s not in SLOTS]
    if unknown:
        raise ValueError("unknown key slot %s; valid: %s" % (", ".join(unknown), ", ".join(SLOTS)))
    out = {}
    for slot, fn in keys.items():
        if fn not in names:
            raise ValueError("key %s: unknown function %r; valid: %s" % (slot, fn, ", ".join(names)))
        out[FIELD % slot] = names.index(fn)
    return out

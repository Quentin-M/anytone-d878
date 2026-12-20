#!/usr/bin/env python3
"""Unit tests for dedupe.py and the model gap fill (the model is stubbed, nothing is called)."""
import os, sys, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dedupe, llm_fill


def rec(call, rx, tx, src, cc=None, nets=None, tgs=(), lat=40.7, lon=-74.0, **kw):
    return {"callsign": call, "rx_mhz": rx, "tx_mhz": tx, "modes": ["dmr"], "fm": None, "gmrs": False, "city": "X", "state": "NJ",
            "lat": lat, "lon": lon, "distance_mi": 1.0, "sources": [src], "notes": "",
            "dmr": {"cc": cc, "networks": nets or ["other"], "talkgroups": list(tgs), "network_labels": []}, **kw}


class Dedupe(unittest.TestCase):
    def test_suffix_and_tolerance_collapse_with_precedence(self):
        bm = rec("W2RCR", 448.725, 443.725, "brandmeister", cc=1, nets=["brandmeister"], tgs=[{"tg": 3134, "slot": 1}])
        rid = rec("W2RCR-BAYONNENJ", 448.7261, 443.725, "radioid", cc=2, nets=["nj-trbo"])
        out, pairs = dedupe.collapse([rid, bm])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(out[0]["callsign"], "W2RCR")
        self.assertEqual(out[0]["dmr"]["cc"], 1)
        self.assertEqual(out[0]["dmr"]["networks"], ["brandmeister"])
        self.assertEqual(out[0]["sources"], ["brandmeister", "radioid"])

    def test_different_freq_or_call_stay_apart(self):
        a = rec("W2RCR", 448.725, 443.725, "radioid")
        b = rec("W2RCR", 449.625, 444.625, "radioid")
        c = rec("K2ZZ", 448.725, 443.725, "radioid")
        out, pairs = dedupe.collapse([a, b, c])
        self.assertEqual((len(out), len(pairs)), (3, 0))

    def test_no_call_matches_on_freqs_cc_and_distance(self):
        a = rec("K2ZZ", 448.275, 443.275, "radioid", cc=3)
        near = rec("", 448.275, 443.275, "repeaterbook-csv", cc=3, lat=40.71)
        far = rec("", 448.275, 443.275, "repeaterbook-csv", cc=3, lat=41.9)
        other_cc = rec("", 448.275, 443.275, "repeaterbook-csv", cc=5)
        out, pairs = dedupe.collapse([a, near, far, other_cc])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(len(out), 3)

    def test_mixed_mode_becomes_one_record(self):
        dmr = rec("KC2GOW", 440.55, 445.55, "brandmeister", cc=7, nets=["brandmeister"])
        fm = {**rec("KC2GOW", 440.55, 445.55, "repeaterbook-csv"), "modes": ["fm"], "dmr": None, "fm": {"ctcss_tx": "141.3", "ctcss_rx": None}}
        out, _ = dedupe.collapse([fm, dmr])
        self.assertEqual((out[0]["modes"], out[0]["fm"]["ctcss_tx"], out[0]["dmr"]["cc"]), (["dmr", "fm"], "141.3", 7))

    def test_ambiguous_pairs_found(self):
        a = rec("W2AAA", 440.1, 445.1, "radioid")
        b = rec("K2BBB", 440.1, 445.1, "radioid")
        self.assertEqual(len(dedupe.ambiguous_pairs([a, b])), 1)
        self.assertEqual(dedupe.ambiguous_pairs([a, rec("W2AAA", 440.1, 445.1, "radioid")]), [])


class SplitRules(unittest.TestCase):
    def test_rules(self):
        import make_codeplugs as mc
        r = lambda rx, tx, src="radioid": {"rx_mhz": rx, "tx_mhz": tx, "sources": [src]}
        kind = lambda *a, **k: mc.resolve_offset(r(*a, **k))[1][0]
        self.assertEqual(kind(146.595, 146.595), "samefreq")
        self.assertEqual(kind(146.52, 146.52), "simplex")
        self.assertEqual(mc.resolve_offset({**r(443.5, 443.5, "brandmeister"), "rb_simplex": True})[1][0], "simplex")
        for rx, tx in ((147.0, 146.4), (146.445, 147.445), (440.0, 445.0), (444.675, 449.675)):
            self.assertEqual(kind(rx, tx), "ok", (rx, tx))
        self.assertEqual(kind(447.925, 447.425), "nonstandard")
        self.assertEqual(kind(441.8, 442.4), "nonstandard")
        self.assertEqual(kind(441.8, 442.4, "brandmeister"), "ok")
        self.assertEqual(mc.resolve_offset(r(449.675, 454.675)), (None, ("skipped", "tx 454.6750 outside the ham bands / radio TX range")))


class GapFill(unittest.TestCase):
    def answer(self, **o):
        base = {"network": None, "color_code": None, "talkgroups": [], "confidence": 0.9}
        return lambda texts, *a, **k: {t: {**base, **o} for t in texts}

    def run_fill(self, r, **o):
        with mock.patch.object(llm_fill.parse_notes, "parse_texts", self.answer(**o)), mock.patch.object(llm_fill, "radioid_index", lambda: {}):
            return llm_fill.fill([r])

    def test_accepts_network_cc_and_slots(self):
        out, log = self.run_fill(rec("N2AA", 444.0, 449.0, "radioid"), network="nj-trbo", color_code=1,
                                 talkgroups=[{"tg": 2, "name": "x", "slot": 2}])
        d = out[0]["dmr"]
        self.assertEqual((d["networks"], d["cc"], d["talkgroups"][0]["tg"], log[0]["accepted"]), (["nj-trbo"], 1, 2, True))

    def test_low_confidence_rejected(self):
        out, log = self.run_fill(rec("N2AA", 444.0, 449.0, "radioid"), network="nj-trbo", confidence=0.5)
        self.assertEqual((out[0]["dmr"]["networks"], log[0]["accepted"]), (["other"], False))

    def test_never_overrides_existing(self):
        r = rec("N2AA", 444.0, 449.0, "radioid", cc=4, nets=["ny-dmr"], tgs=[{"tg": 9, "slot": 1}])
        out, log = self.run_fill(r, network="nj-trbo", color_code=1, talkgroups=[{"tg": 2, "name": "", "slot": 2}])
        d = out[0]["dmr"]
        self.assertEqual((d["networks"], d["cc"], [t["tg"] for t in d["talkgroups"]]), (["ny-dmr"], 4, [9]))
        self.assertEqual(log, [])

    def test_brandmeister_api_records_not_asked(self):
        self.assertFalse(llm_fill.needs_fill(rec("W2X", 440.1, 445.1, "brandmeister", cc=1, nets=["brandmeister"])))

    def test_pair_merge_needs_confidence(self):
        a, b = rec("W2AAA", 440.1, 445.1, "radioid"), rec("K2BBB", 440.1, 445.1, "radioid")
        for conf, merged in ((0.9, 1), (0.4, 0)):
            ans = lambda texts, *x, **k: {t: {"same": True, "confidence": conf} for t in texts}
            with mock.patch.object(llm_fill.parse_notes, "parse_texts", ans):
                out, pairs, asked = llm_fill.resolve_pairs([a, b])
            self.assertEqual((len(pairs), len(out), asked), (merged, 2 - merged, 1))


if __name__ == "__main__":
    unittest.main()

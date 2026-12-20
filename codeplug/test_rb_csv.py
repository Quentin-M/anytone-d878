#!/usr/bin/env python3
"""Unit tests for rb_csv.py (RepeaterBook website CSV parser, overlay, geocode fallback)."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rb_csv

HEAD = 'Output Freq,Input Freq,Offset,Uplink Tone,Downlink Tone,Call,"Location",County,State,Modes,Digital Access\n'
FIXTURE = HEAD + "\n".join([
    '440.550000,445.55000,+,141.3,141.3,KC2GOW,"Manhattan",New York,New York,FM DMR P-25 ,293',  # FM+DMR, junk CC
    '448.275000,443.27500,-,91.5,,K2ZZ,"Elizabeth",Union,New Jersey,DMR ,3',                      # DMR with CC
    '146.520000,146.52000,s,,,,"Newark",Essex,New Jersey,FM ,',                                  # simplex, no call
    '442.050000,447.05000,+,,,,"Manhattan - Midtown",New York,New York,FM ,',                    # empty call, landmark
    '146.940000,146.34000,-,D516,D516,W2DCS,"Paterson",Passaic,New Jersey,FM ,',                 # DCS
    '147.000000,147.60000,+,CSQ,,W2CSQ,"Hoboken",Hudson,New Jersey,FM ,',                        # CSQ -> no tone
    '145.110000,144.51000,-,123.0,,W2P25,"Newark",Essex,New Jersey,P-25 ,',                      # dropped: no FM/DMR
    '927.000000,902.00000,-,123.0,,W2OUT,"Newark",Essex,New Jersey,FM ,',                        # dropped: out of band
    '146.940000,146.34000,-,D516,D516,W2DCS,"Paterson",Passaic,New Jersey,FM ,',                 # dropped: duplicate
    '147.300000,147.90000,x,100.0,,W2XXX,"Newark",Essex,New Jersey,FM ,',                        # x with valid tx: kept
    '147.390000,147.99000,x,100.0,,W2YYY,"Newark",Essex,New Jersey,FM IRLP ,',                   # multimode
]) + "\n"


def parse(text):
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
        f.write(text)
    try:
        return rb_csv.read(f.name)
    finally:
        os.unlink(f.name)


class RbCsv(unittest.TestCase):
    def setUp(self):
        self.recs, self.drops = parse(FIXTURE)
        self.by = {(r["callsign"] or r["city"], r["rx_mhz"]): r for r in self.recs}

    def test_parses_something(self):
        self.assertEqual(len(self.recs), 8)
        self.assertEqual(dict(self.drops), {"no_fm_or_dmr": 1, "out_of_band": 1, "duplicate": 1})

    def test_fm_dmr_with_junk_cc(self):
        r = self.by[("KC2GOW", 440.55)]
        self.assertEqual((r["rx_mhz"], r["tx_mhz"], r["ctcss_tx"], r["ctcss_rx"]), (440.55, 445.55, "141.3", "141.3"))
        self.assertEqual(r["modes"], ["fm", "dmr"])
        self.assertIsNone(r["dmr"]["cc"])
        self.assertTrue(r["multimode"])

    def test_dmr_cc(self):
        r = self.by[("K2ZZ", 448.275)]
        self.assertEqual((r["modes"], r["dmr"]["cc"], r["tx_mhz"]), (["dmr"], 3, 443.275))

    def test_simplex_empty_call(self):
        r = self.by[("Newark", 146.52)]
        self.assertEqual((r["callsign"], r["tx_mhz"], r["ctcss_tx"]), ("", 146.52, None))

    def test_landmark_split(self):
        r = self.by[("Manhattan", 442.05)]
        self.assertEqual((r["city"], r["landmark"], r["callsign"]), ("Manhattan", "Midtown", ""))

    def test_dcs_and_csq(self):
        self.assertEqual(self.by[("W2DCS", 146.94)]["ctcss_tx"], "D516N")
        self.assertIsNone(self.by[("W2CSQ", 147.0)]["ctcss_tx"])
        self.assertIsNone(rb_csv.tone("99.9"))
        self.assertIsNone(rb_csv.tone("D999"))

    def test_offset_x_kept_with_valid_tx(self):
        self.assertEqual(self.by[("W2XXX", 147.3)]["tx_mhz"], 147.9)

    def test_bad_header_rejected(self):
        with self.assertRaises(ValueError):
            parse("a,b,c\n1,2,3\n")

    def test_overlay_fills_cc_never_overrides(self):
        base = [{"callsign": "K2ZZ-BAYONNE", "rx_mhz": 448.275, "tx_mhz": 443.275, "modes": ["dmr"], "fm": None, "sources": ["radioid"],
                 "dmr": {"cc": None, "networks": ["nj-trbo"], "talkgroups": []}, "notes": "", "gmrs": False},
                {"callsign": "KC2GOW", "rx_mhz": 440.55, "tx_mhz": 445.55, "modes": ["dmr"], "fm": None, "sources": ["brandmeister"],
                 "dmr": {"cc": 7, "networks": ["brandmeister"], "talkgroups": []}, "notes": "", "gmrs": False}]
        for r in self.recs:
            r.update(lat=40.7, lon=-74.0, coord_source="city", distance_mi=1.0)
        out, st, pairs = rb_csv.overlay(base, self.recs)
        by = {r["callsign"]: r for r in out}
        self.assertEqual(by["K2ZZ-BAYONNE"]["dmr"]["cc"], 3)
        self.assertEqual(by["K2ZZ-BAYONNE"]["dmr"]["networks"], ["nj-trbo"])
        self.assertEqual(by["KC2GOW"]["dmr"]["cc"], 7)
        self.assertEqual(by["KC2GOW"]["fm"]["ctcss_tx"], "141.3")
        self.assertEqual(st["cc_filled"], 1)
        self.assertEqual(len(pairs), 2)
        self.assertEqual(len(out), 8)
        self.assertEqual(base[0]["dmr"]["cc"], None)

    def test_geocode_falls_back_to_county(self):
        asked = []

        def fake(params):
            asked.append(params["q"])
            return None if params["q"].startswith("Manhattan") else (40.0, -74.0)
        with tempfile.TemporaryDirectory() as d:
            ok, miss = rb_csv.geocode([dict(self.by[("KC2GOW", 440.55)])], nominatim=fake, cache_file=os.path.join(d, "g.json"))
        self.assertEqual(len(ok), 1)
        self.assertEqual(ok[0]["coord_source"], "county-centroid")
        self.assertEqual(asked, ["Manhattan, New York County, New York", "New York County, New York"])
        self.assertEqual(miss, [])


if __name__ == "__main__":
    unittest.main()

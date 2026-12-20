#!/usr/bin/env python3
"""Pure tests of plan(): simplex/offset branches, zones, channel number blocks, sort order, DMR plans, FM broadcast
selection. Fixtures only, no radio, no CLI, no network.

  python3 codeplug/test_plan_rules.py
"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bandplan, dmr_plans, fm_broadcast
import make_codeplugs as mc

CFG = {"callsign": "K1TEST", "ham_dmr_id": 3100001, "home": {"lat": 40.71, "lon": -74.01}, "radius_mi": 50,
       "bm_aprs_repeater": "W2APR", "radios": {"A": {"home_id": 9001001, "aprs_ssid": 7}, "B": {"home_id": 9001002, "aprs_ssid": 9}}}


def rec(call, rx, tx, dlat=0.1, modes=("fm",), dmr=None, sources=("radioid",), **kw):
    r = {"callsign": call, "rx_mhz": rx, "tx_mhz": tx, "modes": list(modes), "fm": {"ctcss_tx": "100.0", "ctcss_rx": None},
         "dmr": dmr, "gmrs": False, "city": "Testville", "label": "TESTVILLE", "state": "NJ", "lat": 40.71 + dlat, "lon": -74.01,
         "sources": list(sources), "notes": ""}
    r.update(kw)
    return r


def dmr(cc=1, net="nj-trbo", tgs=((3134, 1),)):
    return {"cc": cc, "networks": [net], "network_labels": [net],
            "talkgroups": [{"tg": t, "slot": s, "kind": "static", "name": ""} for t, s in tgs]}


def build(records):
    return mc.plan(CFG, records, "A")[0]


def names(p, zone):
    return [c["name"] for c in p.zones.get(zone, [])]


def channel(p, zone, name):
    return next(c for c in p.zones[zone] if c["name"] == name)


class BrandMeisterSlots(unittest.TestCase):
    """One DMR BM channel per repeater: the slot BrandMeister links, TS1 when both are linked, a config override first."""

    def bm(self, call, linked=None, tgs=((31360, 1), (3100, 2))):
        d = dmr(1, "brandmeister", tgs)
        if linked is not None:
            d["bm_linked_slots"] = linked
        return rec(call, 447.5, 442.5, modes=("dmr",), sources=("brandmeister",), dmr=d)

    def slots(self, r, cfg=CFG):
        p = mc.plan(cfg, [r], "A")[0]
        return [(c["name"], c["slot"]) for c in p.zones["DMR BM"]]

    def test_both_slots_linked_gives_one_ts1_channel(self):
        self.assertEqual([s for _, s in self.slots(self.bm("W2TWO", [1, 2]))], [1])

    def test_only_ts2_linked_gives_one_ts2_channel(self):
        self.assertEqual([s for _, s in self.slots(self.bm("W2TS2", [2]))], [2])

    def test_config_override_wins_over_linked_slots(self):
        cfg = dict(CFG, bm_slot_by_call={"W2RCR": 2})
        self.assertEqual([s for _, s in self.slots(self.bm("W2RCR-SIBAYST", [1, 2]), cfg)], [2])

    def test_unknown_link_state_falls_back_to_ts1(self):
        self.assertEqual([s for _, s in self.slots(self.bm("W2UNK"))], [1])


class SimplexAndOffsets(unittest.TestCase):
    def test_repeaterbook_offset_s_is_simplex_node_in_fm_zone(self):
        p = build([rec("N2AAA", 146.595, 146.595, rb_simplex=True)])
        c = p.zones["FM"][0]
        self.assertTrue(c["name"].startswith("N2AAA") and c["name"].endswith(" S") and len(c["name"]) <= 16, c["name"])
        self.assertEqual((c["rx"], c["tx"]), (146.595, 146.595))
        self.assertIn("simplex", [k for k, *_ in p.offset_log])

    def test_rx_on_bandplan_simplex_frequency_is_simplex_node(self):
        for rx in (147.48, 146.415, 145.75, 145.085, 446.1):
            p = build([rec("N2BBB", rx, rx)])
            self.assertEqual(len(p.zones["FM"]), 1, rx)
            self.assertTrue(p.zones["FM"][0]["name"].endswith(" S"), rx)
            self.assertEqual(p.zones["FM"][0]["tx"], rx)

    def test_repeaters_sharing_frequencies_get_a_channel_per_tone(self):
        pair = lambda call, tone, dlat: rec(call, 146.775, 146.175, dlat=dlat, fm={"ctcss_tx": tone, "ctcss_rx": tone})
        p = build([pair("N1LLL", "100.0", 0.1), pair("W2NJR", "141.3", 0.2), pair("W2SAME", "100.0", 0.3)])
        self.assertEqual([(c["rep"]["callsign"], c["enc"], c["dec"]) for c in p.zones["FM"]], [("N1LLL", "100.0", "100.0"), ("W2NJR", "141.3", "141.3")])
        self.assertEqual([n.split()[0] for _, n, _ in p.dup_channels], ["W2SAME"])

    def test_simplex_node_on_a_programmed_repeater_output_is_dropped(self):
        p = build([rec("W2QW", 146.625, 146.025, dlat=0.05), rec("KC2OUR", 146.625, 146.625, dlat=0.02, rb_simplex=True),
                   rec("N2PLN", 146.625, 146.625, dlat=0.03)])
        self.assertEqual([c["rep"]["callsign"] for c in p.zones["FM"]], ["W2QW"])
        self.assertEqual(sorted(s[0] for s in p.skipped), ["KC2OUR", "N2PLN"])
        self.assertTrue(all("output of repeater W2QW" in s[2] for s in p.skipped))
        self.assertEqual([k for k, *_ in p.offset_log], ["ok", "dropped", "dropped"])

    def test_simplex_node_that_duplicates_a_simplex_zone_frequency_is_dropped(self):
        p = build([rec("THROGS", 146.52, 146.52, rb_simplex=True), rec("N2DMR", 446.5, 446.5, modes=("dmr",), dmr=dmr(), rb_simplex=True),
                   rec("N2KEEP", 146.4, 146.4, rb_simplex=True)])
        self.assertEqual([c["rep"]["callsign"] for c in p.zones["FM"]], ["N2KEEP"])
        self.assertNotIn("DMR LOC", p.zones)
        self.assertEqual(sorted(s[0] for s in p.skipped), ["N2DMR", "THROGS"])
        self.assertTrue(all("SIMPLEX zone" in s[2] for s in p.skipped))
        # an analog node does not duplicate a DMR simplex channel and the reverse
        q = build([rec("N2ANA", 446.5, 446.5, rb_simplex=True)])
        self.assertEqual(len(q.zones["FM"]), 1)

    def test_rx_equals_tx_elsewhere_is_programmed_as_listed_without_suffix(self):
        for rx in (146.625, 443.5, 146.595, 446.5):
            p = build([rec("N2CCC", rx, rx)])
            ch = p.zones["FM"][0]
            self.assertEqual((ch["rx"], ch["tx"]), (rx, rx), rx)
            self.assertFalse(ch["name"].endswith(" S"), rx)
            self.assertEqual([k for k, *_ in p.offset_log], ["samefreq"])
            self.assertEqual(p.skipped, [])

    def test_nonstandard_split_is_kept_and_logged(self):
        p = build([rec("N2EEE", 441.8, 442.4), rec("N2FFF", 447.925, 447.425)])
        self.assertEqual(len(p.zones["FM"]), 2)
        self.assertEqual([k for k, *_ in p.offset_log], ["nonstandard", "nonstandard"])
        self.assertEqual({(c["rx"], c["tx"]) for c in p.zones["FM"]}, {(441.8, 442.4), (447.925, 447.425)})
        self.assertEqual(p.skipped, [])

    def test_tx_out_of_band_is_skipped_never_flipped(self):
        p = build([rec("N2WH", 449.675, 454.675), rec("N2GGG", 147.9, 151.9)])
        self.assertEqual(p.zones.get("FM", []), [])
        self.assertEqual(len(p.skipped), 2)
        self.assertTrue(all("outside the ham bands" in s[2] for s in p.skipped))
        self.assertEqual([k for k, *_ in p.offset_log], ["skipped", "skipped"])

    def test_dmr_simplex_node_goes_to_dmr_loc_with_s_suffix(self):
        p = build([rec("N2III", 446.0, 446.0, modes=("dmr",), dmr=dmr(), rb_simplex=True)])
        c = p.zones["DMR LOC"][0]
        self.assertTrue(c["name"].endswith(" S"), c["name"])
        self.assertEqual((c["dmr_mode"], len(p.zones["DMR LOC"])), ("Simplex", 1))
        q = build([rec("N2JJJ", 443.5, 443.5, modes=("dmr",), dmr=dmr())])
        self.assertFalse(q.zones["DMR LOC"][0]["name"].endswith(" S"))
        self.assertEqual(q.zones["DMR LOC"][0]["dmr_mode"], "Simplex")

    def test_bandplan_segments_are_ordered_and_disjoint(self):
        segs = sorted((lo, hi) for lo, hi, _ in bandplan.SIMPLEX)
        for (a0, a1), (b0, b1) in zip(segs, segs[1:]):
            self.assertLess(a1, b0)


class Zones(unittest.TestCase):
    def setUp(self):
        aprs = rec("W2APR", 449.0, 444.0, modes=("dmr",), sources=("brandmeister",), dmr=dmr(8, "brandmeister"))
        self.recs = [aprs] + [rec("K%dFM" % i, 146.61 + 0.015 * i, 146.01 + 0.015 * i, dlat=0.01 * ((i * 7) % 23 + 1)) for i in range(12)] + [
            rec("W%dBM" % i, 447.0 + 0.1 * i, 442.0 + 0.1 * i, dlat=0.02 * ((i * 5) % 11 + 1), modes=("dmr",), sources=("brandmeister",),
                dmr=dmr(1, "brandmeister", ((31360, 1),))) for i in range(6)] + [
            rec("N%dLC" % i, 442.0 + 0.1 * i, 447.0 + 0.1 * i, dlat=0.03 * ((i * 3) % 13 + 1), modes=("dmr",), dmr=dmr()) for i in range(6)]
        self.p = build(self.recs)

    def test_zone_order_and_names(self):
        self.assertEqual(self.p.zone_order, ["Q&A", "APRS", "DMR BM", "DMR LOC", "FM", "GMRS", "MURS", "SIMPLEX", "NOAA"])
        self.assertEqual(set(self.p.scan_names) if hasattr(self.p, "scan_names") else set(), set())

    def test_mixed_mode_channel_is_not_merged_with_the_digital_one(self):
        digi, mix = (next(c for c in self.p.zones["Q&A"] if c["name"] == n) for n in ("Q&A Digi", "Q&A Mix"))
        self.assertEqual((digi.get("ctype"), mix["ctype"]), (None, "A+D TX A"))
        self.assertEqual((mix["dmr"], mix["dec"], mix["enc"], mix["squelch"], mix["cc"], mix["slot"], mix["power"]), (True, "D411N", "D411N", "CTCSS/DCS", 1, 1, "High"))
        self.assertEqual(mix["contact"], digi["contact"])
        self.assertEqual(self.p.dup_channels, [])

    def test_hot_keys_and_sms_come_from_the_config(self):
        self.assertEqual(self.p.hotkeys, [("Hot Key 1", "Private Call", "Q&A-B"), ("Func Key+0", "Group Call", "BM Disconnect")])
        self.assertEqual(len(self.p.sms), 11)
        self.assertIn("need help, come now", self.p.sms)

    def test_home_and_aprs_zones(self):
        self.assertEqual(names(self.p, "Q&A"), ["Q&A", "Q&A Digi", "Q&A Mix"])
        self.assertEqual([(z, a["name"] == b["name"]) for z, (a, b) in self.p.zone_ab.items() if a is not b], [])
        self.assertEqual(names(self.p, "APRS"), ["BM APRS", "APRS 144.390"])
        bm, an = self.p.zones["APRS"]
        self.assertEqual((bm["dmr"], bm["contact"], bm["aprs"]), (True, "BM APRS", "Digital"))
        self.assertEqual((an["dmr"], an["rx"], an["tx"]), (False, 144.39, 144.39))
        self.assertNotIn("APRS 144.390", names(self.p, "SIMPLEX"))
        self.assertEqual((self.p.startup["zone_b"], self.p.startup["channel_b"]), ("APRS", "BM APRS"))
        self.assertEqual((self.p.startup["zone_a"], self.p.startup["channel_a"]), ("Q&A", "Q&A"))

    def test_murs_zone(self):
        murs = self.p.zones["MURS"]
        self.assertEqual([(c["name"], c["rx"], c["tx"], c["bw"], c["power"], c["enc"], c["dec"], c["excl"], c["dmr"]) for c in murs],
                         [("MURS %d" % i, f, f, bw, "Low", "Off", "Off", "On", False)
                          for i, (f, bw) in enumerate([(151.82, "12.5K"), (151.88, "12.5K"), (151.94, "12.5K"), (154.57, "25K"), (154.6, "25K")], 1)])
        self.assertEqual({c["scanlist"] for c in murs}, {"MURS"})
        self.assertEqual(self.p.zone_order.index("MURS"), self.p.zone_order.index("GMRS") + 1)
        blk = {z: (lo, hi) for z, lo, hi, n, size in self.p.blocks}
        self.assertEqual(blk["MURS"][0] % 100, 0)
        ranges = sorted(blk.values())
        self.assertTrue(all(x[1] < y[0] for x, y in zip(ranges, ranges[1:])))

    def test_transmit_power_follows_the_service_caps(self):
        low = {"MURS"} | {"GMRS %d" % n for n in range(8, 15)}
        for z, cs in self.p.zones.items():
            for c in cs:
                if z == "NOAA":
                    self.assertEqual(c["prohibit"], "On", c["name"])
                else:
                    want = "Low" if z == "MURS" or c["name"] in low else "High"
                    self.assertEqual((c["power"], c["prohibit"]), (want, "Off"), (z, c["name"]))

    def test_simplex_zone_has_only_documented_frequencies(self):
        fm = [c["rx"] for c in self.p.zones["SIMPLEX"] if not c["dmr"]]
        self.assertNotIn(446.025, fm)
        self.assertNotIn(446.05, fm)
        self.assertIn(446.0, fm)
        self.assertEqual(len(self.p.zones["SIMPLEX"]), 17)

    def test_default_channel_is_the_same_on_a_and_b_in_every_zone(self):
        for z, (a, b) in self.p.zone_ab.items():
            self.assertIs(a, b, z)
            if z != "FM":
                self.assertIs(a, self.p.zones[z][0], z)
        self.assertEqual(self.p.zone_ab["NOAA"][0]["name"], "WX KWO35")

    def test_fm_zone_default_is_kc2gow_manhattan(self):
        recs = self.recs + [rec("KC2GOW", 440.55, 445.55, dlat=0.3, city="Manhattan")]
        p = build(recs)
        a, b = p.zone_ab["FM"]
        self.assertIs(a, b)
        self.assertEqual((a["rep"]["callsign"], a["rx"]), ("KC2GOW", 440.55))
        self.assertNotEqual(p.zones["FM"][0]["rep"]["callsign"], "KC2GOW", "the default is not just the first channel")
        self.assertEqual(a["name"], "KC2GOW Manh")

    def test_repeater_names_fit_the_visible_width(self):
        import names as nm
        for c in self.p.channels:
            self.assertLessEqual(len(c["name"]), nm.STORAGE, c["name"])
            if c["zone"] in ("DMR BM", "DMR LOC", "FM"):
                self.assertLessEqual(len(c["name"]), nm.width(), c["name"])
        dm = [c["name"] for c in self.p.zones["DMR BM"]]
        self.assertEqual(len(dm), len({c["rep"]["callsign"] for c in self.p.zones["DMR BM"]}), dm)   # one channel per repeater
        self.assertFalse([n for n in dm if n.endswith((" 1", " 2"))], dm)
        self.assertFalse([n for n in names(self.p, "FM") if n.endswith((" 1", " 2"))])

    def test_noaa_first_entry_is_kwo35(self):
        first = self.p.zones["NOAA"][0]
        self.assertEqual((first["name"], first["rx"]), ("WX KWO35", 162.55))

    def test_repeater_zones_sorted_nearest_first(self):
        for z in ("DMR BM", "DMR LOC", "FM"):
            d = [c["dist"] for c in self.p.zones[z]]
            self.assertGreater(len(d), 3, z)
            self.assertEqual(d, sorted(d), z)
        self.assertGreater(len({c["dist"] for c in self.p.zones["FM"]}), 5)

    def test_equal_distance_ties_go_to_frequency(self):
        p = build([rec("K2HI", 146.97, 146.37, dlat=0.1), rec("K2LO", 146.64, 146.04, dlat=0.1), rec("K2MID", 146.76, 146.16, dlat=0.1),
                   rec("K2NEAR", 146.82, 146.22, dlat=0.05)])
        self.assertEqual([c["rep"]["callsign"] for c in p.zones["FM"]], ["K2NEAR", "K2LO", "K2MID", "K2HI"])

    def test_blocks_are_contiguous_multiples_of_100_sized_for_growth(self):
        end = None
        for z, first, last, count, size in self.p.blocks:
            self.assertEqual(first % 100, 0, z)
            self.assertEqual(size, max(100, -(-int(count * 1.5 + 0.999) // 100) * 100), z)
            self.assertEqual(last, first + size - 1)
            if end is not None:
                self.assertEqual(first, end + 1, z)
            end = last
            nos = [c["no"] for c in self.p.zones[z]]
            self.assertEqual(nos, list(range(first, first + count)), z)
        self.assertEqual([b[0] for b in self.p.blocks], self.p.zone_order)

    def test_block_grows_with_count(self):
        many = [rec("K%03dX" % i, 146.61 + 0.0001 * i, 146.01 + 0.0001 * i, dlat=0.001 * i) for i in range(70)]
        p = build(many)
        fm = next(b for b in p.blocks if b[0] == "FM")
        self.assertEqual((fm[3], fm[4]), (70, 200))
        self.assertEqual(max(b[2] for b in p.blocks), p.blocks[-1][2])


class Plans(unittest.TestCase):
    def test_repeater_plan_fills_talkgroups_tx_and_marks_confidence(self):
        r = rec("K2HR", 446.4375, 451.4375, modes=("dmr",), dmr=dmr(7, "ny-dmr", ()))   # radioid tx is out of band
        plans = [{"callsign": "K2HR", "rx": 446.4375, "tx": 441.4375, "network": "NY-DMR", "cc": 7,
                  "tgs": [{"tg": 444, "name": "NY Metro", "slot": 1}], "scope": "repeater", "conf": "likely", "urls": ["u"]}]
        out, log = dmr_plans.apply([r], plans)
        self.assertEqual(out[0]["tx_mhz"], 441.4375)
        self.assertEqual([(t["tg"], t["slot"]) for t in out[0]["dmr"]["talkgroups"]], [(444, 1)])
        self.assertEqual(out[0]["plan"]["conf"], "likely")
        self.assertEqual(r["tx_mhz"], 451.4375, "input record untouched")
        p = build(out)
        self.assertEqual(len(p.zones["DMR LOC"]), 1)
        self.assertEqual(p.zones["DMR LOC"][0]["contact"], "NYD Metro 444")

    def test_brandmeister_api_wins_over_plan(self):
        r = rec("W2XYZ", 447.0, 442.0, modes=("dmr",), sources=("brandmeister",), dmr=dmr(1, "brandmeister", ((31360, 1),)))
        plans = [{"callsign": "W2XYZ", "rx": 447.0, "tx": 442.0, "network": "NY-DMR", "cc": 5, "tgs": [{"tg": 444, "name": "", "slot": 1}],
                  "scope": "repeater", "conf": "verified", "urls": []}]
        out, log = dmr_plans.apply([r], plans)
        self.assertEqual(out[0]["dmr"]["cc"], 1)
        self.assertIn("wins", log[0][4])

    def test_plan_for_brandmeister_network_places_repeater_in_dmr_bm(self):
        r = rec("N2FUR", 443.09, 448.09, modes=("dmr",), dmr=dmr(1, "brandmeister", ()))
        plans = [{"callsign": "N2FUR", "rx": 443.09, "tx": None, "network": "BrandMeister", "cc": 1,
                  "tgs": [{"tg": 31226, "name": "", "slot": 1}], "scope": "repeater", "conf": "likely", "urls": []}]
        out, _ = dmr_plans.apply([r], plans)
        self.assertEqual(len(build(out).zones["DMR BM"]), 1)

    def test_network_plan_applies_only_to_repeaters_with_cc_of_that_network(self):
        a = rec("N2AAA", 442.1, 447.1, modes=("dmr",), dmr=dmr(2, "nj-trbo", ()))
        b = rec("N2BBB", 442.2, 447.2, modes=("dmr",), dmr=dmr(None, "nj-trbo", ()))
        c = rec("N2CCC", 442.3, 447.3, modes=("dmr",), dmr=dmr(3, "ny-dmr", ()))
        plans = [{"callsign": "*", "rx": None, "tx": None, "network": "NJ-TRBO", "cc": 1,
                  "tgs": [{"tg": 3134, "name": "", "slot": 1}], "scope": "network", "conf": "verified", "urls": []}]
        out, log = dmr_plans.apply([a, b, c], plans)
        self.assertEqual([bool(r["dmr"]["talkgroups"]) for r in out], [True, False, False])
        self.assertEqual(out[0]["dmr"]["cc"], 2, "network plan never overrides a repeater's own color code")

    def test_absent_or_empty_file_gives_no_plans(self):
        self.assertEqual(dmr_plans.load("/nonexistent/dmr_plans.json"), [])
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            f.write("[]")
            f.flush()
            self.assertEqual(dmr_plans.load(f.name), [])

    def test_shipped_plans_file_parses(self):
        plans = dmr_plans.load()
        if os.path.exists(dmr_plans.PLANS_FILE):
            self.assertGreater(len(plans), 0)


class FmBroadcast(unittest.TestCase):
    def row(self, call, mhz, dlat, erp=10.0, status="LIC"):
        return {"call": call, "mhz": mhz, "class": "B", "status": status, "city": "X", "state": "NY", "erp_kw": erp,
                "lat": 40.71 + dlat, "lon": -74.01}

    def test_selection_filters_sorts_and_caps(self):
        rows = [self.row("WBBB-FM", 101.9, 0.05), self.row("WAAA", 88.1, 0.1), self.row("WFAR", 93.1, 1.0),
                self.row("WCP", 95.5, 0.1, status="APP"), self.row("WLOW", 87.1, 0.1), self.row("WCO", 101.9, 0.3, erp=0.1)]
        s = fm_broadcast.select(rows, 40.71, -74.01)
        self.assertEqual([(x["name"], x["mhz"]) for x in s], [("WAAA", 88.1), ("WBBB", 101.9)])
        many = [self.row("W%03d" % i, 88.0 + 0.1 * i, 0.01 * (i % 30)) for i in range(150)]
        s = fm_broadcast.select(many, 40.71, -74.01, radius_km=500)
        self.assertEqual(len(s), 100)
        self.assertEqual([x["mhz"] for x in s], sorted(x["mhz"] for x in s))

    def test_parse_line_reads_fcc_row(self):
        line = ("|WNYC-FM     |93.9  MHz |FM |230 |ND  |                    |B  |-  |LIC    |NEW YORK                 |NY |US |BLH-20110815ADD     "
                "|5.2    kW |5.2    kW |415.0   |415.0   |73355      |N |40 |44 |54.4  |W |73 |59 |9.0   |LICENSEE |  8 km |")
        r = fm_broadcast.parse_line(line)
        self.assertEqual((r["call"], r["mhz"], r["status"], r["erp_kw"]), ("WNYC-FM", 93.9, "LIC", 5.2))
        self.assertAlmostEqual(r["lat"], 40.7484, 3)
        self.assertLess(r["lon"], -73.9)
        self.assertIsNone(fm_broadcast.parse_line("garbage"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

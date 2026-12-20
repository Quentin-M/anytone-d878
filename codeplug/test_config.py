#!/usr/bin/env python3
"""The config drives the build: every decision comes from codeplug.example.json / personal/codeplug.json.
python3 codeplug/test_config.py"""
import copy, json, os, re, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_codeplugs as mc
import settings
from test_plan_rules import CFG, rec, dmr


def plan_with(over, records=()):
    cfg = settings.merge(CFG, over)
    try:
        return mc.plan(cfg, list(records), "A")
    finally:
        settings.use(settings.with_defaults(CFG))


class Loading(unittest.TestCase):
    def test_template_is_complete_and_personal_keys_override(self):
        base = settings.defaults()
        for k in ("zones", "static_channels", "power", "names", "aprs", "talkgroups", "networks", "roaming", "radio_settings",
                  "sources", "llm", "fm_broadcast", "contacts", "static_dmr_defaults"):
            self.assertIn(k, base)
        merged = settings.with_defaults({"callsign": "K1ABC", "ham_dmr_id": 1, "home": {"lat": 1, "lon": 2}, "radius_mi": 9,
                                         "bm_aprs_repeater": "X", "radios": {}, "names": {"width": 12}})
        self.assertEqual((merged["callsign"], merged["names"]["width"]), ("K1ABC", 12))
        self.assertEqual(merged["names"]["min_city"], base["names"]["min_city"])

    def test_missing_identity_and_bad_zone_refs_are_rejected(self):
        with self.assertRaises(ValueError) as cm:
            settings.with_defaults(settings.merge(CFG, {"static_channels": {"NOPE": []}}))
        self.assertIn("NOPE", str(cm.exception))
        with self.assertRaises(ValueError):
            settings.with_defaults(settings.merge(CFG, {"zones": {"roles": {"fm": "Nowhere"}}}))

    def test_documented_defaults(self):
        c = settings.defaults()
        self.assertEqual(c["zones"]["order"], ["Q&A", "APRS", "DMR BM", "DMR LOC", "FM", "GMRS", "MURS", "SIMPLEX", "NOAA"])
        self.assertEqual((c["names"]["width"], c["power"]["default"], c["llm"]["min_confidence"], c["zones"]["scan_list_cap"]),
                         (15, "High", 0.7, 50))
        self.assertEqual(c["zones"]["default_channel"], {"FM": {"callsign": "KC2GOW", "rx_mhz": 440.55}})
        self.assertEqual((c["aprs"]["contact_id"], c["aprs"]["interval_index"]), (310999, 4))
        self.assertEqual(c["sources"]["precedence"], ["brandmeister", "dmr_plans", "radioid", "repeaterbook", "llm"])


class ChangesTakeEffect(unittest.TestCase):
    def test_power_default_and_per_zone(self):
        p = plan_with({"power": {"default": "Mid", "by_zone": {"MURS": "Low", "GMRS": "High"}}})[0]
        pw = {z: {c["power"] for c in cs} for z, cs in p.zones.items()}
        gmrs = {c["name"]: c["power"] for c in p.zones["GMRS"]}
        self.assertEqual((pw["MURS"], pw["SIMPLEX"]), ({"Low"}, {"Mid"}))
        self.assertEqual((gmrs["GMRS 1"], gmrs["GMRS 8"]), ("High", "Low"))

    def test_add_a_channel_to_a_zone(self):
        extra = {"name": "MURS 6", "rx": 151.955}
        murs = settings.defaults()["static_channels"]["MURS"] + [extra]
        p = plan_with({"static_channels": {"MURS": murs}})[0]
        self.assertEqual([c["name"] for c in p.zones["MURS"]][-1], "MURS 6")

    def test_add_a_zone(self):
        order = settings.defaults()["zones"]["order"] + ["RAIL"]
        p = plan_with({"zones": {"order": order}, "static_channels": {"RAIL": [{"name": "AAR 1", "rx": 160.215}]}})[0]
        self.assertEqual(p.zone_order[-1], "RAIL")
        self.assertEqual(p.zones["RAIL"][0]["scanlist"], "RAIL")
        self.assertEqual(p.blocks[-1][0], "RAIL")

    def test_rename_a_zone_through_roles_and_order(self):
        order = ["Home" if z == "Q&A" else z for z in settings.defaults()["zones"]["order"]]
        cfg = {"zones": {"order": order, "roles": {"home": "Home"}, "startup": {"a": {"zone": "Home", "channel": "GMRS15 HOME"},
               "b_without_aprs": {"zone": "Home", "channel": "GMRS15 DMR"}}, "exclude_roaming": ["Home", "APRS", "FM", "GMRS", "MURS", "SIMPLEX", "NOAA"]},
               "static_channels": {"Home": settings.defaults()["static_channels"]["Q&A"], "Q&A": None}}
        p = plan_with(cfg)[0]
        self.assertEqual(p.zone_order[0], "Home")
        self.assertEqual(p.startup["zone_a"], "Home")

    def test_default_channel_and_startup(self):
        p = plan_with({"zones": {"startup": {"a": {"zone": "MURS", "channel": "MURS 1"}}, "default_channel": {"MURS": {"callsign": "x", "rx_mhz": 1}}}})[0]
        self.assertEqual((p.startup["zone_a"], p.startup["channel_a"]), ("MURS", "MURS 1"))
        r = rec("K1TEST", 442.0, 447.0, dlat=0.02)
        r2 = rec("K2TWO", 443.0, 448.0, dlat=0.01)
        p = plan_with({"zones": {"default_channel": {"FM": {"callsign": "K1TEST", "rx_mhz": 442.0}}}}, [r, r2])[0]
        self.assertEqual(p.zone_ab["FM"][0]["name"].split()[0], "K1TEST")
        self.assertEqual(p.zones["FM"][0]["name"].split()[0], "K2TWO")

    def test_block_rule_and_scan_cap(self):
        p = plan_with({"zones": {"block": {"first_no": 200, "min_size": 50, "growth": 1.0}, "scan_list_cap": 3}})[0]
        self.assertEqual(p.blocks[0][1], 200)
        self.assertTrue(all((b[2] - b[1] + 1) % 50 == 0 for b in p.blocks))
        self.assertEqual(p.blocks[0][4], 50)

    def test_names_width(self):
        r = rec("KM4WUD", 442.0, 447.0, city="Paramus")
        p = plan_with({"names": {"width": 12}}, [r])[0]
        self.assertEqual(p.zones["FM"][0]["name"], "KM4WUD Parms")

    def test_talkgroup_names_and_prefixes(self):
        p, tgs = plan_with({"talkgroups": {"bm_prefix": "B:", "bm_names": {"31360": "TS"}}})[:2]
        self.assertEqual(tgs.entries[(31360, "Group Call")], "B:TS")

    def test_network_prefix(self):
        d = dmr(1, "nj-trbo", ((9000, 1),))
        d["talkgroups"][0]["name"] = "Some Chat"
        r = rec("N2AAA", 442.0, 447.0, modes=("dmr",), dmr=d, dlat=0.03)
        tgs = plan_with({"talkgroups": {"network_prefix": {"nj-trbo": "TRB"}}}, [r])[1]
        self.assertTrue(tgs.entries[(9000, "Group Call")].startswith("TRB "), tgs.entries[(9000, "Group Call")])

    def test_hotkeys_and_sms_presets(self):
        c = settings.defaults()
        self.assertEqual(sorted(k for k in c["hotkeys"] if k != "_doc"), ["Func Key+0", "Hot Key 1"])
        self.assertEqual(len(c["sms_presets"]), 11)
        for over, msg in (({"hotkeys": {"Hot Key 9": {"call": "Group Call", "contact": "tg:1"}}}, "unknown slot"),
                          ({"hotkeys": {"Hot Key 2": {"call": "Hot Text", "contact": "tg:1"}}}, "call must be"),
                          ({"hotkeys": {"Hot Key 2": {"call": "Group Call", "contact": "nobody"}}}, "contact must be"),
                          ({"sms_presets": ["x" * 100]}, "printable ASCII"),
                          ({"sms_presets": ["caf\u00e9"]}, "printable ASCII"),
                          ({"sms_presets": ["a"] * 101}, "radio holds 100")):
            with self.assertRaisesRegex(ValueError, msg):
                settings.with_defaults(over)
        self.assertEqual(settings.with_defaults({"hotkeys": {"Func Key+0": None}})["hotkeys"].keys() - {"_doc"}, {"Hot Key 1"})

    def test_roaming_settings(self):
        p, _, st, _, _ = plan_with({"roaming": {"zone_name": "ROAM2", "max_members": 1}})
        self.assertEqual(st["optional.roaming_zone"], "ROAM2")
        self.assertLessEqual(len(p.roam_zone), 1)

    def test_aprs_settings(self):
        st = plan_with({"aprs": {"contact_id": 123, "interval_index": 2}})[2]
        self.assertEqual((st["aprs.digital_report_tg_1"], st["aprs.auto_tx_interval"]), (123, 2))

    def test_empty_bm_aprs_repeater_builds_no_bm_aprs_channel(self):
        ts2 = rec("W2APR", 449.0, 444.0, modes=("dmr",), sources=("brandmeister",), dmr=dmr(8, "brandmeister"), dlat=0.02)
        p, _, st, _, _ = plan_with({"bm_aprs_repeater": ""}, [ts2])
        self.assertEqual([c["name"] for c in p.zones.get("APRS", []) if c["dmr"]], [])
        self.assertEqual(len([c for c in p.zones["DMR BM"] if c["dmr"]]), 1)
        self.assertFalse([n for n in p.notes if "APRS repeater" in n])

    def test_bm_beacon_keeps_the_slot_of_the_channel(self):
        ts2 = rec("W2APR", 449.0, 444.0, modes=("dmr",), sources=("brandmeister",), dmr=dmr(8, "brandmeister"), dlat=0.02)
        p, _, st, _, _ = plan_with({"bm_aprs_repeater": "W2APR", "bm_slot_by_call": {"W2APR": 2}}, [ts2])
        self.assertEqual(st["aprs.digital_report_slot_1"], 0)   # 0 = the channel's own slot (F35)
        self.assertEqual([c["slot"] for z in ("DMR BM", "APRS") for c in p.zones[z] if c["dmr"]], [2, 2])

    def test_static_channel_flags_reach_the_channel_csv(self):
        import csv, tempfile
        static = {"Q&A": [{"name": "Flags", "rx": 151.94, "dmr": True, "type": "A+D TX A", "aprs": "Digital", "aprs_rx": True,
                           "aprs_report_channel": 2, "sms_confirmation": True, "contact": "private:other_home", "radio_id": "{home}"},
                          {"name": "Plain", "rx": 151.88, "dmr": True, "contact": "private:other_home", "radio_id": "{home}"}]}
        p, tgs, st, ids, friends = plan_with({"static_channels": static})
        with tempfile.TemporaryDirectory() as d:
            mc.write_all(p, tgs, st, ids, friends, d)
            rows = {r["Channel Name"]: r for r in csv.DictReader(open(os.path.join(d, "channels.csv")))}
        flags, plain = rows["Flags"], rows["Plain"]
        self.assertEqual([flags[k] for k in ("APRS Report Type", "Digital APRS Report Channel", "APRS RX", "SMS Confirmation")],
                         ["Digital", "2", "On", "On"])
        self.assertEqual([plain[k] for k in ("APRS Report Type", "Digital APRS Report Channel", "APRS RX", "SMS Confirmation")],
                         ["Off", "", "", ""])

    def test_home_report_names_the_other_radio_as_digital_report_target(self):
        static = {"Q&A": [{"name": "Beacon", "rx": 151.94, "dmr": True, "contact": "private:other_home", "radio_id": "{home}"},
                          {"name": "Voice", "rx": 151.88, "dmr": True, "type": "A+D TX A", "contact": "private:other_home",
                           "radio_id": "{home}"}]}
        over = {"static_channels": static, "aprs": {"home_report": {"channel": "Beacon", "slot": 1}}}
        for radio, other in (("A", "B"), ("B", "A")):
            cfg = settings.merge(CFG, over)
            try:
                st = mc.plan(cfg, [], radio)[2]
            finally:
                settings.use(settings.with_defaults(CFG))
            self.assertEqual((st["aprs.digital_report_channel_2"], st["aprs.digital_report_call_type_2"], st["aprs.digital_report_slot_2"]),
                             ("Beacon", "Private Call", 1))
            self.assertEqual(st["aprs.digital_report_tg_2"], cfg["radios"][other]["home_id"])
        self.assertNotIn("aprs.digital_report_channel_2", plan_with({"static_channels": static})[2])
        for bad, msg in (({"channel": "Voice", "slot": 1}, "must be a D-Digital or D\\+A TX D"),
                         ({"channel": "Nope", "slot": 1}, "no static channel"),
                         ({"channel": "Beacon", "slot": 3}, "slot")):
            with self.assertRaisesRegex(ValueError, msg):
                plan_with({"static_channels": static, "aprs": {"home_report": bad}})

    def test_source_precedence_reorders_dedupe_rank(self):
        saved = settings.get()
        try:
            settings.use(settings.merge(saved, {"sources": {"precedence": ["radioid", "brandmeister", "repeaterbook", "dmr_plans", "llm"]}}))
            self.assertTrue(settings.outranks("radioid", "brandmeister"))
            import dedupe
            self.assertLess(dedupe.rank({"sources": ["radioid"]}), dedupe.rank({"sources": ["brandmeister"]}))
        finally:
            settings.use(saved)

    def test_llm_threshold(self):
        import llm_fill
        saved = settings.get()
        try:
            settings.use(settings.merge(saved, {"llm": {"min_confidence": 0.9}}))
            self.assertEqual(llm_fill.min_confidence(), 0.9)
        finally:
            settings.use(saved)


class NoDecisionsInCode(unittest.TestCase):
    """The generator modules hold mechanics only: the decisions of the template are not repeated in them."""

    def test_no_user_decisions_hardcoded(self):
        here = os.path.dirname(os.path.abspath(__file__))
        gen = ["make_codeplugs.py", "names.py", "tg_names.py", "dedupe.py", "llm_fill.py", "dmr_plans.py", "fm_broadcast.py", "audit.py"]
        banned = ["\"Q&A\"", "\"DMR BM\"", "\"DMR LOC\"", "KC2GOW", "KWO35", "D411N", "310999", "claude-haiku", "\"HOME-\"",
                  "Q&A Digi", "151.820", "462.5625", "162.550", "146.520"]
        for f in gen:
            src = open(os.path.join(here, f)).read()
            code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
            for b in banned:
                self.assertNotIn(b, re.sub(r'""".*?"""', "", code, flags=re.S), "%s repeats %s" % (f, b))


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Programmable keys: names map to indices of anytone-lib KEY_FUNCTION_D878UVII, unknown names are rejected,
both radios get the same keys.   python3 codeplug/test_keys.py"""
import os, re, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import keys
import make_codeplugs as mc
import settings
from test_plan_rules import CFG


class Mapping(unittest.TestCase):
    def test_names_come_from_the_library_in_index_order(self):
        names = keys.function_names()
        self.assertEqual(len(names), 57)
        self.assertEqual((names[0], names[3], names[18], names[41], names[51], names[56]),
                         ("Off", "Talk Around", "Monitor", "Zone Select", "APRS Send", "ANA SQL"))

    def test_name_to_index(self):
        got = keys.settings_for({"pf1_long": "Zone Select", "pf2_short": "Talk Around", "pf1_short": "Monitor"})
        self.assertEqual(got, {"optional.pf1_long_key_D878UVII": 41, "optional.pf2_short_key_D878UVII": 3,
                               "optional.pf1_short_key_D878UVII": 18})

    def test_every_slot_and_function_maps_and_roundtrips(self):
        names = keys.function_names()
        for slot in keys.SLOTS:
            for i, fn in enumerate(names):
                self.assertEqual(keys.settings_for({slot: fn}), {keys.FIELD % slot: i})

    def test_unknown_function_and_slot_are_rejected(self):
        with self.assertRaises(ValueError) as cm:
            keys.settings_for({"pf1_long": "Zone Selct"})
        self.assertIn("unknown function 'Zone Selct'", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            keys.settings_for({"pf9_short": "Monitor"})
        self.assertIn("unknown key slot", str(cm.exception))
        with self.assertRaises(ValueError):
            settings.with_defaults(settings.merge(CFG, {"keys": {"pf1_short": "Nope"}}))

    def test_library_names_are_what_the_radio_fields_use(self):
        src = open(keys.CONSTANTS).read()
        self.assertEqual(len(re.findall(r"KEY_FUNCTION_D878UVII\s*=", src)), 1)


class InPlan(unittest.TestCase):
    def test_template_keeps_the_radios_current_assignments(self):
        got = keys.settings_for(settings.defaults()["keys"])
        self.assertEqual([got[keys.FIELD % s] for s in keys.SLOTS], [18, 51, 28, 19, 8, 51, 48, 2, 10, 34] + [0] * 10)

    def test_personal_config_changes_flow_into_settings_for_both_radios(self):
        cfg = settings.merge(CFG, {"keys": {"pf1_long": "Zone Select", "pf2_short": "Talk Around"}})
        a = mc.plan(cfg, [], "A")[2]
        b = mc.plan(cfg, [], "B")[2]
        for s in (a, b):
            self.assertEqual((s["optional.pf1_long_key_D878UVII"], s["optional.pf2_short_key_D878UVII"]), (41, 3))
            self.assertEqual(s["optional.pf1_short_key_D878UVII"], 18)
        key_fields = {k for k in a if "_key_D878UVII" in k}
        self.assertEqual(len(key_fields), 20)
        self.assertEqual({k: a[k] for k in key_fields}, {k: b[k] for k in key_fields}, "A and B carry the same keys")

    def test_personal_file_sets_the_requested_keys(self):
        personal = settings.load()
        got = keys.settings_for(personal["keys"])
        want = {"pf1_short": 29, "pf1_long": 9, "pf2_short": 20, "pf2_long": 18}   # Sub CH Switch, Sub PTT, Hot Key 1, Monitor
        self.assertEqual({k: got[keys.FIELD % k] for k in want}, want)


if __name__ == "__main__":
    unittest.main(verbosity=2)

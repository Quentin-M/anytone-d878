#!/usr/bin/env python3
"""Talkgroup / contact naming: every branch of tg_names + the Talkgroups table in plan().   python3 codeplug/test_tg_names.py"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_codeplugs as mc
import tg_names as tn
from test_plan_rules import CFG, rec, dmr


def bm_rec(call, rx, city, tgs, cc=1, dlat=0.05, api=None):
    d = {"cc": cc, "networks": ["brandmeister"], "network_labels": ["BM"],
         "talkgroups": [{"tg": t, "slot": s, "kind": "static", "name": (api or {}).get(t, "")} for t, s in tgs]}
    return rec(call, rx, rx - 5, dlat=dlat, modes=("dmr",), sources=("brandmeister",), dmr=d, city=city)


def local_rec(call, rx, city, net, label, tgs, dlat=0.05, cc=1):
    d = {"cc": cc, "networks": [net], "network_labels": [label],
         "talkgroups": [{"tg": t, "slot": s, "kind": "static", "name": n} for t, s, n in tgs]}
    return rec(call, rx, rx + 5 if rx < 445 else rx - 5, dlat=dlat, modes=("dmr",), dmr=d, city=city)


def contacts(records):
    tgs = mc.plan(CFG, records, "A")[1]
    return {k: v for k, v in tgs.entries.items()}


def group(records, tg):
    return contacts(records)[(tg, "Group Call")]


class BrandMeister(unittest.TestCase):
    def test_curated_names(self):
        c = contacts([])
        want = {31360: "BM TriState", 3134: "BM NJ", 3136: "BM NY", 93: "BM N.America", 3100: "BM USA", 460: "BM China",
                46010: "BM Beijing", 46021: "BM Shanghai", 454: "BM HongKong", 208: "BM France", 98003: "BM Reddit",
                4000: "BM Disconnect"}
        for tg, name in want.items():
            self.assertEqual(c[(tg, "Group Call")], name)
        self.assertEqual(c[(9990, "Private Call")], "BM Parrot")

    def test_private_contacts_keep_their_names(self):
        c = contacts([])
        self.assertEqual({v for (i, t), v in c.items() if t == "Private Call"},
                         {"BM Parrot", "BM APRS", "BM SMSC", "BM GPS/WX", "Q&A-B"})

    def test_unnamed_talkgroup_static_on_one_repeater_gets_the_repeater_name(self):
        wk2m = bm_rec("WK2M", 447.225, "Jersey City", [(313439, 1)])
        self.assertEqual(group([wk2m], 313439), "WK2M JC")

    def test_named_talkgroup_static_on_one_repeater_gets_the_repeater_name(self):
        r = bm_rec("N2YGI", 438.46, "Huntington", [(202, 1)], api={202: "Hellas"})
        self.assertEqual(group([r], 202), "N2YGI Huntingtn")

    def test_unnamed_talkgroup_on_three_repeaters_of_two_callsigns_counts_callsigns(self):
        recs = [bm_rec("WK2M", 447.225, "Jersey City", [(313439, 1)], dlat=0.02), bm_rec("k2zz", 449.925, "Elizabeth NJ", [(313439, 1)], dlat=0.04),
                bm_rec("WK2M", 446.525, "Montvale", [(313439, 1)], dlat=0.06)]
        self.assertEqual(group(recs, 313439), "WK2M+1")

    def test_generic_network_talkgroups_are_never_named_after_a_repeater(self):
        r = bm_rec("K2ERC Repeater", 443.2325, "Plainview NY", [(444, 1), (3, 1), (3172, 1)])
        c = contacts([r])
        self.assertEqual(c[(444, "Group Call")], "BM Metro")
        self.assertEqual(c[(3, "Group Call")], "BM NAmerica")
        self.assertEqual(c[(3172, "Group Call")], "BM NEast")

    def test_callsign_with_a_description_uses_the_base_callsign(self):
        r = bm_rec("K2ERC Repeater", 443.2325, "Plainview NY", [(31662, 1)])
        self.assertEqual(group([r], 31662), "K2ERC Plainview")

    def test_unnamed_talkgroup_on_several_repeaters_is_nearest_call_plus_others(self):
        a = bm_rec("W2AAA", 447.1, "Newark", [(358358, 1)])
        b = bm_rec("W2BBB", 447.2, "Paramus", [(358358, 1)], dlat=0.07)
        self.assertEqual(group([a, b], 358358), "W2AAA+1")
        recs = [bm_rec("W2NJR", 447.1, "Brick", [(313333, 1)], dlat=0.02), bm_rec("W2NJR", 449.1, "Brick", [(313333, 1)], dlat=0.03),
                bm_rec("W2SOM", 447.2, "Bridgewater", [(313333, 1)], dlat=0.05), bm_rec("KB2RF", 447.3, "Bergenfield", [(313333, 2)], dlat=0.07)]
        self.assertEqual(group(recs, 313333), "W2NJR+2", "distinct callsigns, nearest first")
        self.assertEqual(group(list(reversed(recs)), 313333), "W2NJR+2", "input order does not matter")

    def test_unnamed_talkgroup_on_one_repeater_of_any_network_gets_the_repeater_name(self):
        r = local_rec("W2YMM", 442.5, "Paramus", "other", "Other", [(314990, 1, "")])
        self.assertEqual(group([r], 314990), "W2YMM Paramus")
        r = local_rec("N2AAA", 442.1, "Newark", "nj-trbo", "NJ-TRBO", [(9000, 1, "")])
        self.assertEqual(group([r], 9000), "N2AAA Newark")

    def test_named_local_talkgroup_keeps_the_network_prefix(self):
        r = local_rec("N2AAA", 442.1, "Newark", "nj-trbo", "NJ-TRBO", [(9000, 1, "Tri State Chat")])
        self.assertTrue(group([r], 9000).startswith("NJT "), group([r], 9000))

    def test_config_overrides_expand_cryptic_names(self):
        civil = bm_rec("W2BBB", 447.2, "Paramus", [(3160, 1)], api={3160: "CAP - Civil Air Patrol"}, dlat=0.07)
        c = contacts([civil])
        self.assertEqual(c[(31363, "Group Call")], "BM Adirondack")
        self.assertEqual(c[(3160, "Group Call")], "BM CivilAirPtrl")
        self.assertTrue(len("BM CivilAirPtrl") <= 15)
        r = bm_rec("W2AAA", 447.1, "Newark", [(31363, 1)], api={31363: "ADK"})
        self.assertEqual(group([r], 31363), "BM Adirondack", "an override beats the repeater rule")

    def test_club_named_talkgroup_on_two_repeaters_keeps_the_club(self):
        a = bm_rec("W2AAA", 447.1, "Newark", [(31365, 1)], api={31365: "K2MAK"})
        b = bm_rec("W2BBB", 447.2, "Paramus", [(31365, 1)], dlat=0.07, api={31365: "K2MAK"})
        self.assertEqual(group([a, b], 31365), "BM K2MAK")

    def test_descriptive_name_on_two_repeaters_is_abbreviated(self):
        a = bm_rec("W2AAA", 447.1, "Newark", [(3740, 1)], api={3740: "REACT"})
        b = bm_rec("W2BBB", 447.2, "Paramus", [(3740, 1)], dlat=0.07, api={3740: "REACT"})
        self.assertEqual(group([a, b], 3740), "BM REACT")
        long = {31425: "Pennsylvania Cross-mode"}
        a = bm_rec("W2AAA", 447.1, "Newark", [(31425, 1)], api=long)
        b = bm_rec("W2BBB", 447.2, "Paramus", [(31425, 1)], dlat=0.07, api=long)
        self.assertEqual(group([a, b], 31425), "BM Pennsylvania")

    def test_two_unnamed_talkgroups_on_one_repeater_stay_distinct(self):
        r = bm_rec("WK2M", 447.225, "Jersey City", [(313439, 1), (313440, 1)])
        c = contacts([r])
        a, b = c[(313439, "Group Call")], c[(313440, "Group Call")]
        self.assertNotEqual(a, b)
        self.assertEqual(a, "WK2M JC")
        self.assertTrue(b.startswith("WK2M JC"), b)


class OtherNetworks(unittest.TestCase):
    def test_network_prefixes(self):
        recs = [local_rec("K2HR", 446.4375, "Bronx", "ny-dmr", "NY-DMR", [(444, 1, "NY Metro System Wide")]),
                local_rec("N2AAA", 442.1, "Newark", "nj-trbo", "NJ-TRBO", [(2, 2, "")], dlat=0.06),
                local_rec("N2BBB", 442.2, "Yonkers", "bronx-trbo", "Bronx-TRBO", [(8750, 1, "Bronx Info")], dlat=0.07),
                local_rec("WR3IR", 442.3, "Camden", "other", "Interstate", [(8801, 1, "Interstate Net")], dlat=0.08),
                local_rec("W0MRC", 442.4, "Albany", "dmr-marc", "DMR-MARC", [(13, 1, "")], dlat=0.09)]
        c = contacts(recs)
        self.assertEqual(c[(444, "Group Call")], "NYD Metro 444")
        self.assertEqual(c[(2, "Group Call")], "NJT TriState 2")
        self.assertTrue(c[(8750, "Group Call")].startswith("BXT Bronx"), c[(8750, "Group Call")])
        self.assertTrue(c[(8801, "Group Call")].startswith("IST Inters"), c[(8801, "Group Call")])
        self.assertEqual(c[(13, "Group Call")], "MARC English 13")

    def test_talkgroup_that_is_also_brandmeister_keeps_the_bm_name(self):
        r = local_rec("N2AAA", 442.1, "Newark", "nj-trbo", "NJ-TRBO", [(3134, 1, "NJ")])
        self.assertEqual(group([r], 3134), "BM NJ")

    def test_simplex_talkgroup_name(self):
        self.assertEqual(group([], 99), "DMR Simplex")


class ListOrder(unittest.TestCase):
    def listing(self, radio="A", records=()):
        return mc.plan(CFG, list(records), radio)[1].listing()

    def test_order_follows_config_rules(self):
        names = [n for _, _, n in self.listing()]
        head = ["Q&A-B", "BM Disconnect", "BM Parrot", "BM TriState", "BM NJ", "BM NY", "BM N.America", "BM USA", "BM Reddit",
                "BM China", "BM Beijing", "BM Shanghai", "BM HongKong", "BM France", "BM APRS", "BM SMSC", "BM GPS/WX"]
        self.assertEqual(names[:len(head)], head)
        rest = names[len(head):]
        self.assertEqual(rest, sorted(rest), "everything else is sorted by name")
        self.assertTrue(rest)

    def test_numbers_follow_the_order_and_ids_match(self):
        tg = mc.plan(CFG, [], "A")[1].listing()
        self.assertEqual([x[:2] for x in tg[:4]], [(9001002, "Private Call"), (4000, "Group Call"), (9990, "Private Call"), (31360, "Group Call")])
        self.assertEqual(len({(i, c) for i, c, _ in tg}), len(tg))

    def test_each_radio_lists_only_the_other_radio_once(self):
        for radio, own, other in (("A", 9001001, 9001002), ("B", 9001002, 9001001)):
            tg = self.listing(radio)
            self.assertEqual([n for i, c, n in tg if i == other and c == "Private Call"], ["Q&A-" + ("B" if radio == "A" else "A")])
            self.assertEqual([n for i, c, n in tg if i == own], [], "own id is not in the talkgroup list")
            self.assertEqual(len([n for _, _, n in tg if n.startswith("Q&A-")]), 1)

    def test_rules_are_validated_and_leftovers_are_kept(self):
        tgs = mc.plan(CFG, [], "A")[1]
        tgs.list_order = ["group:208", "rest"]
        self.assertEqual(tgs.listing()[0][:2], (208, "Group Call"))
        tgs.list_order = ["group:208"]
        self.assertEqual(len(tgs.listing()), len(tgs.entries), "unlisted entries follow, sorted by name")
        tgs.list_order = ["bogus"]
        with self.assertRaises(ValueError):
            tgs.listing()


class Invariants(unittest.TestCase):
    def test_all_names_are_unique_and_fit_storage(self):
        recs = [bm_rec("W%dBM" % i, 447.0 + 0.1 * i, "City%d" % i, [(313000 + i, 1), (358358, 1), (3740, 2)], dlat=0.01 * (i + 1),
                       api={3740: "REACT"}) for i in range(5)]
        recs += [local_rec("N%dLC" % i, 442.0 + 0.1 * i, "Town%d" % i, "nj-trbo", "NJ-TRBO", [(2, 2, ""), (9000 + i, 1, "Local Thing Number %d" % i)],
                           dlat=0.02 * (i + 1)) for i in range(4)]
        c = contacts(recs)
        names = list(c.values())
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(0 < len(n) <= 16 for n in names), [n for n in names if len(n) > 16])
        self.assertEqual(contacts(recs), c, "deterministic")

    def test_short_phrase(self):
        self.assertEqual(tn.short_phrase("NY Metro System Wide (full time)", 9), "NY Metro")
        self.assertEqual(tn.short_phrase("CAP - Civil Air Patrol", 9), "CAP Civil")
        self.assertEqual(tn.short_phrase("Tri-State (PTT)", 9), "Tri State")
        self.assertEqual(tn.short_phrase("Hellas", 9), "Hellas")
        for n in range(1, 12):
            self.assertLessEqual(len(tn.short_phrase("Extraordinarily Long Talkgroup", n)), n)

    def test_club_like(self):
        self.assertTrue(tn.club_like("K2MAK"))
        self.assertTrue(tn.club_like("Long Island Amateur Radio Club"))
        self.assertFalse(tn.club_like("Hellas"))
        self.assertFalse(tn.club_like("REACT"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

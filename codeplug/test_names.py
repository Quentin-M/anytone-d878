#!/usr/bin/env python3
"""Channel name abbreviation: deterministic, width-bounded, readable.   python3 codeplug/test_names.py"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import names as n
import settings


class ShortCity(unittest.TestCase):
    def test_whole_city_when_it_fits(self):
        self.assertEqual(n.short_city("Paramus", 7), "Paramus")
        self.assertEqual(n.short_city("BAYONNE NJ", 7), "Bayonne")

    def test_vowels_after_the_first_letter_go_from_the_end(self):
        self.assertEqual([n.short_city("Paramus", k) for k in (6, 5, 4)], ["Params", "Parms", "Prms"])

    def test_known_short_forms(self):
        self.assertEqual(n.short_city("New York", 3), "NYC")
        self.assertEqual(n.short_city("Jersey City", 5), "JC")
        self.assertEqual(n.short_city("Brooklyn", 5), "Bkln")
        self.assertEqual(n.short_city("Manhattan", 5), "Manh")
        self.assertEqual(n.short_city("Manhattan NYC", 5), "Manh")
        self.assertEqual(n.short_city("Manhattan West Side", 5), "Manh")
        self.assertEqual(n.short_city("Staten Island", 4), "SI")

    def test_state_and_township_tails_are_dropped(self):
        self.assertEqual(n.clean_city("ELIZABETH NJ"), "Elizabeth")
        self.assertEqual(n.clean_city("Elizabeth, New Jersey USA"), "Elizabeth")
        self.assertEqual(n.clean_city("Mt Olive Twp, NJ"), "Mt Olive")
        self.assertEqual(n.clean_city("Bronx, NY"), "Bronx")

    def test_multiword_cities_use_initials(self):
        self.assertEqual(n.short_city("Glen Gardner", 5), "GGrdn")
        self.assertEqual(n.short_city("Mount Freedom", 4), "MFrd")

    def test_never_longer_than_asked_and_deterministic(self):
        for city in ["Paramus", "Huntington Station", "Briarcliff Manor", "Long Island-NYC", "X", "", "Fresh Meadows", "Mt. Beacon"]:
            for k in range(0, 14):
                a = n.short_city(city, k)
                self.assertLessEqual(len(a), k, (city, k))
                self.assertEqual(a, n.short_city(city, k))


class StationName(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(n.station_name("KM4WUD", "Paramus"), "KM4WUD Paramus")
        self.assertEqual(n.station_name("KM4WUD", "Paramus", " 1"), "KM4WUD Params 1")
        self.assertEqual(n.station_name("KC2GOW", "Manhattan"), "KC2GOW Manh")
        self.assertEqual(n.station_name("W2RCR", "Bayonne NJ", " 2"), "W2RCR Bayonne 2")
        self.assertEqual(n.station_name("K2NYR", "Jersey City", " S"), "K2NYR JC S")

    def test_width_comes_from_the_config(self):
        saved = settings.get()
        try:
            settings.use(settings.merge(saved, {"names": {"width": 12}}))
            self.assertEqual(n.width(), 12)
            self.assertEqual(n.station_name("KM4WUD", "Paramus"), "KM4WUD Parms")
            self.assertEqual(n.station_name("KM4WUD", "Paramus", " 1"), "KM4WUD Prm 1")
            settings.use(settings.merge(saved, {"names": {"width": 40}}))
            self.assertEqual(n.width(), 16, "storage caps the width")
        finally:
            settings.use(saved)

    def test_width_is_a_hard_limit_and_the_callsign_is_never_cut(self):
        for call in ("W2RCR", "KM4WUD", "WA2BAT/R", "K2"):
            for sfx in ("", " 1", " S", "2 1"):
                for city in ("Paramus", "Huntington Station", "", "Manhattan"):
                    name = n.station_name(call, city, sfx)
                    self.assertLessEqual(len(name), max(n.width(), len(call + sfx)), name)
                    self.assertTrue(name.startswith(call), name)
                    self.assertTrue(name.endswith(sfx), name)

    def test_slot_suffix_is_two_characters(self):
        self.assertTrue(all(len(n.station_name("KM4WUD", "Paramus", " %d" % s)) <= n.width() for s in (1, 2)))


if __name__ == "__main__":
    unittest.main(verbosity=2)

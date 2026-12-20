#!/usr/bin/env python3
"""radioid user database handling: --fetch always downloads, failures keep the current file, 500000 row limit.
python3 codeplug/test_contacts.py"""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_codeplugs as mc

import settings
MAX = settings.get()["contacts"]["max_entries"]
HEAD = "RADIO_ID,CALLSIGN,FIRST_NAME,LAST_NAME,CITY,STATE,COUNTRY\n"


def users(n, start=1000000):
    return HEAD + "".join("%d,K%dAB,First,Last,Town,NJ,United States\n" % (start + i, i) for i in range(n))


class Contacts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self._saved = (mc.USER_CSV, mc.CACHE, mc.OUT, mc.USER_URL)
        mc.USER_CSV, mc.CACHE, mc.OUT = os.path.join(t, "user.csv"), t, os.path.join(t, "out")
        os.makedirs(mc.OUT)
        self.src = os.path.join(t, "remote.csv")
        mc.USER_URL = "file://" + self.src

    def tearDown(self):
        mc.USER_CSV, mc.CACHE, mc.OUT, mc.USER_URL = self._saved
        self.tmp.cleanup()

    def write(self, path, text):
        with open(path, "w") as f:
            f.write(text)

    def test_fetch_downloads_even_when_the_cached_file_is_fresh(self):
        self.write(mc.USER_CSV, users(5))
        self.write(self.src, users(8))
        self.assertEqual(mc.ensure_contacts(True)[1], 8)

    def test_without_fetch_the_cached_file_is_used(self):
        self.write(mc.USER_CSV, users(5))
        self.write(self.src, users(8))
        self.assertEqual(mc.ensure_contacts(False)[1], 5)

    def test_missing_cache_is_downloaded(self):
        self.write(self.src, users(3))
        out, n = mc.ensure_contacts(False)
        self.assertEqual(n, 3)
        self.assertEqual(len(open(out).read().splitlines()), 4)

    def test_failed_download_keeps_the_current_file(self):
        self.write(mc.USER_CSV, users(5))
        mc.USER_URL = "file://" + os.path.join(self.tmp.name, "nope.csv")
        self.assertEqual(mc.ensure_contacts(True)[1], 5)
        self.assertEqual(open(mc.USER_CSV).read(), users(5))
        self.assertFalse(os.path.exists(mc.USER_CSV + ".tmp"))

    def test_malformed_download_keeps_the_current_file(self):
        self.write(mc.USER_CSV, users(5))
        self.write(self.src, "<html>rate limited</html>\n")
        self.assertEqual(mc.ensure_contacts(True)[1], 5)
        self.assertEqual(open(mc.USER_CSV).read(), users(5))

    def test_failed_download_without_a_cached_copy_stops_the_build(self):
        mc.USER_URL = "file://" + os.path.join(self.tmp.name, "nope.csv")
        with self.assertRaises(SystemExit) as cm:
            mc.ensure_contacts(True)
        self.assertIn("no cached copy", str(cm.exception))

    def test_more_than_500000_rows_fails_with_a_clear_error(self):
        self.write(mc.USER_CSV, users(MAX + 1))
        with self.assertRaises(SystemExit) as cm:
            mc.ensure_contacts(False)
        self.assertIn("more than 500000 contacts", str(cm.exception))

    def test_exactly_500000_rows_pass(self):
        self.write(mc.USER_CSV, users(MAX))
        self.assertEqual(mc.ensure_contacts(False)[1], 500000)


if __name__ == "__main__":
    unittest.main(verbosity=2)

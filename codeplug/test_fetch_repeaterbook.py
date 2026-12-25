#!/usr/bin/env python3
"""Tests for fetch_repeaterbook.py against a local HTTP server: requests, in-memory cache, expiry, refusals, record parsing, overlay."""
import http.server, json, os, stat, subprocess, sys, tempfile, threading, unittest, urllib.parse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_repeaterbook as rb
import rb_keeper
import repeater_model

TOKEN = "rbuapp_test"
HOME = (40.7128, -74.006)


def raw(call, rx, tx, city="Newark", lat=40.73, lon=-74.17, **over):
    r = {"State ID": "34", "Rptr ID": "7", "Frequency": "%.5f" % rx, "Input Freq": "%.5f" % tx, "PL": "", "TSQ": "", "Nearest City": city,
         "Landmark": "", "County": "Essex", "State": "New Jersey", "Country": "United States", "Lat": str(lat), "Long": str(lon), "Precise": 0,
         "Callsign": call, "Use": "OPEN", "Operational Status": "On-air", "FM Analog": "Yes", "DMR": "No", "DMR Color Code": "",
         "DMR ID": "", "Notes": "", "Last Update": "2026-01-01"}
    return {**r, **over}


NY = {"State ID": "36", "State": "New York"}
NEARBY = {   # state id -> records near New York City, for whole-generator runs
    "36": [raw("KC2GOW", 440.55, 445.55, "Manhattan", 40.78, -73.97, PL="141.3", TSQ="141.3", **{**NY, "Rptr ID": "1"}),
           raw("", 146.52, 146.52, "New York City", 40.80, -73.79, Landmark="Throgs Neck Bridge", **NY),
           raw("KC2OUR", 146.625, 146.625, "West Point", 41.2, -74.0, **NY)],
    "34": [raw("W2QW", 146.625, 146.025, "Warren", 40.63, -74.5, PL="141.3"),
           raw("N2SIMP", 146.595, 146.595, "Hoboken", 40.745, -74.03),
           raw("N2TONE", 440.55, 445.55, "Trenton", 40.45, -74.3, PL="100.0", TSQ="100.0"),   # KC2GOW's pair, another tone
           raw("N2SPLIT", 442.05, 446.85, "Paterson", 40.91, -74.17)],
    "09": [raw("W1FAR", 147.0, 147.6, "Hartford", 41.76, -72.68)],
    "42": [raw("W3FAR", 147.0, 147.6, "Pittsburgh", 40.44, -79.99)],
}


class Api:
    """A stand-in for export.php. `replies` overrides the next answers: (status, headers, body)."""
    def __init__(self, states):
        self.requests, self.replies = [], []
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
                api.requests.append((q, dict(self.headers)))
                results = states.get(q.get("state_id"), [])
                status, headers, body = api.replies.pop(0) if api.replies else (200, {}, json.dumps({"count": len(results), "results": results}).encode())
                self.send_response(status)
                for k, v in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/api/export.php" % self.server.server_port
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")   # a Unix socket path must stay short
        self.keepers = os.path.join(self.tmp.name, "keepers")
        self.disk_cache = os.path.join(self.tmp.name, "repeaterbook")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def make_codeplugs(self, *args, token=TOKEN):
        """Run the whole generator in its own process against this server."""
        code = ("import sys; sys.path.insert(0, %r); import fetch_repeaterbook as rb, rb_keeper; rb.API, rb.DISK_CACHE, rb.PAUSE_S = %r, %r, 0; "
                "rb_keeper.DIR, rb_keeper.POLL_S = %r, 0.1; import make_codeplugs; make_codeplugs.main(sys.argv[1:])"
                % (HERE, self.url, self.disk_cache, self.keepers))
        env = {**os.environ, "REPEATERBOOK_TOKEN": token, "REPEATERBOOK_EMAIL": "op@example.org"}
        return subprocess.run([sys.executable, "-c", code, *args], capture_output=True, text=True, env=env)


class WithApi(unittest.TestCase):
    def setUp(self):
        self.api = Api(NEARBY)
        self.addCleanup(self.api.close)
        self.env = {"REPEATERBOOK_TOKEN": TOKEN, "REPEATERBOOK_EMAIL": "op@example.org"}
        self.slept = []
        for p in (mock.patch.multiple(rb, API=self.api.url, DISK_CACHE=self.api.disk_cache, PAUSE_S=0),
                  mock.patch.multiple(rb_keeper, DIR=self.api.keepers, POLL_S=0.1),
                  mock.patch.object(rb.time, "sleep", self.slept.append),
                  mock.patch.dict(os.environ, self.env), mock.patch.object(repeater_model, "load_dotenv", lambda: {})):
            p.start()
            self.addCleanup(p.stop)

    def refused(self, *replies):
        self.api.replies = list(replies)
        with self.assertRaises(rb.RepeaterBookUnavailable) as e:
            rb.load(HOME)
        self.assertNotIn(TOKEN, str(e.exception))
        return str(e.exception)


class Requests(WithApi):
    def test_asks_each_approved_state_once_with_token_and_agent(self):
        recs, drops = rb.load(HOME)
        self.assertEqual([q for q, _ in self.api.requests], [{"state_id": s, "country": "United States"} for s in ("09", "34", "36", "42")])
        for _, h in self.api.requests:
            self.assertEqual(h["X-Rb-App-Token"], TOKEN)
            self.assertRegex(h["User-Agent"], r"^anytone-codeplug/\d+\.\d+ \(\+https://github\.com/\S+; op@example\.org\)$")
        self.assertEqual({r["callsign"] for r in recs}, {"KC2GOW", "", "KC2OUR", "W2QW", "N2SIMP", "N2SPLIT", "N2TONE", "W1FAR", "W3FAR"})
        self.assertEqual(dict(drops), {})

    def held(self):
        return sorted(os.listdir(self.api.keepers)) if os.path.isdir(self.api.keepers) else []

    def wait_until_nothing_is_held(self):
        for _ in range(100):
            if not self.held():
                return
            threading.Event().wait(0.1)   # time.sleep is patched out
        self.fail("still held: %s" % self.held())

    def test_cache_serves_a_second_load_without_credentials(self):
        first, _ = rb.load(HOME)
        with mock.patch.dict(os.environ, {"REPEATERBOOK_TOKEN": ""}):
            self.assertEqual(rb.load(HOME)[0], first)
        self.assertEqual(len(self.api.requests), 4)

    def test_cache_outlives_the_process_that_fetched_and_holds_no_file(self):
        code = ("import sys; sys.path.insert(0, %r); import fetch_repeaterbook as rb, rb_keeper; rb.API, rb.DISK_CACHE, rb.PAUSE_S = %r, %r, 0; "
                "rb_keeper.DIR, rb_keeper.POLL_S = %r, 0.1; rb.load(%r)" % (HERE, self.api.url, self.api.disk_cache, self.api.keepers, HOME))
        subprocess.run([sys.executable, "-c", code], check=True, timeout=30)
        self.assertEqual(len(rb.load(HOME)[0]), 9)
        self.assertEqual(len(self.api.requests), 4)
        self.assertEqual(self.held(), ["state-09", "state-34", "state-36", "state-42"])
        self.assertTrue(all(stat.S_ISSOCK(os.stat(os.path.join(self.api.keepers, n)).st_mode) for n in self.held()))
        self.assertFalse(os.path.exists(self.api.disk_cache))

    def test_responses_expire_while_the_tool_is_idle(self):
        with mock.patch.object(rb_keeper, "TTL_S", 1):
            rb.load(HOME)
            self.wait_until_nothing_is_held()
            rb.load(HOME)
        self.assertEqual(len(self.api.requests), 8)

    def test_removing_the_socket_ends_its_keeper(self):
        rb.load(HOME)
        keeper = rb_keeper.KEEPERS[-1]
        self.assertIsNone(keeper.poll())
        os.unlink(os.path.join(self.api.keepers, "state-42"))
        self.assertEqual(keeper.wait(timeout=5), 0)
        rb.load(HOME)
        self.assertEqual(len(self.api.requests), 5)

    def test_nothing_is_cached_in_a_directory_others_can_open(self):
        os.mkdir(self.api.keepers)
        os.chmod(self.api.keepers, 0o777)
        rb.load(HOME)
        self.assertEqual(len(rb.load(HOME)[0]), 9)
        self.assertEqual((len(self.api.requests), self.held()), (8, []))

    def test_responses_left_on_disk_are_deleted(self):
        os.makedirs(self.api.disk_cache)
        open(os.path.join(self.api.disk_cache, "state-34.json"), "w").close()
        rb.purge()
        self.assertFalse(os.path.exists(self.api.disk_cache))

    def test_one_call_on_one_frequency_at_two_sites_keeps_the_nearest(self):
        sites = [raw("N2ACF", 446.125, 441.125, "Glen Spey", 41.479, -74.813, PL="114.8"), raw("N2ACF", 446.125, 441.125, "Putnam Valley", 41.342, -73.849, PL="118.8")]
        self.api.replies = [(200, {}, json.dumps({"results": sites}).encode())]
        out, _, _ = rb.overlay([], rb.load(HOME)[0], 50)
        self.assertEqual([(r["city"], r["fm"]["ctcss_tx"]) for r in out if r["callsign"] == "N2ACF"], [("Putnam Valley", "118.8")])

    def test_missing_or_wrong_credentials_stop_before_any_request(self):
        for over in ({"REPEATERBOOK_TOKEN": ""}, {"REPEATERBOOK_TOKEN": "app_shared"}, {"REPEATERBOOK_TOKEN": "rbuapp_a\r\nX: y"},
                     {"REPEATERBOOK_EMAIL": ""}, {"REPEATERBOOK_EMAIL": "nobody"}):
            with self.subTest(over), mock.patch.dict(os.environ, over), self.assertRaises(rb.RepeaterBookUnavailable) as e:
                rb.load(HOME)
            self.assertIn("api_apps.php", str(e.exception))
        self.assertEqual(self.api.requests, [])

    def test_429_waits_as_told_then_succeeds(self):
        self.api.replies = [(429, {"Retry-After": "7"}, b"{}")]
        self.assertEqual(len(rb.load(HOME)[0]), 9)
        self.assertIn(7, self.slept)
        self.assertEqual(len(self.api.requests), 5)

    def test_429_stops_when_the_wait_is_long_or_never_ends(self):
        self.assertIn("Retry-After 3600", self.refused((429, {"Retry-After": "3600"}, b"{}")))
        self.assertEqual(len(self.api.requests), 1)
        self.refused(*[(429, {"Retry-After": "1"}, b"{}")] * 3)
        self.assertEqual(len(self.api.requests), 4)

    def test_refusals_are_not_retried_followed_or_cached(self):
        for status, headers, body, want in (
                (403, {}, b'{"code": "ua_mismatch"}', "ua_mismatch"), (401, {}, b'{"code": "auth_invalid"}', "auth_invalid"),
                (302, {"Location": self.api.url + "?elsewhere=1"}, b"", "HTTP 302"), (500, {}, b"", "HTTP 500"),
                (200, {}, b"<html>", "not JSON"), (200, {}, b'{"status": "error"}', "unexpected response"),
                (200, {}, b'{"results": ["x"]}', "unexpected response"), (200, {}, b'{"results": []}', "0 records"),
                (200, {"Content-Length": "500"}, b'{"results"', "not JSON")):
            with self.subTest(want):
                before = len(self.api.requests)
                self.assertIn(want, self.refused((status, headers, body)))
                self.assertEqual(len(self.api.requests), before + 1)
                self.assertEqual(self.held(), [])

    def test_oversized_response_is_refused(self):
        with mock.patch.object(rb, "MAX_BYTES", 10):
            self.assertIn("larger than", self.refused())

    def test_server_down(self):
        with mock.patch.object(rb, "API", "http://127.0.0.1:1/"):
            self.assertIn("URLError", self.refused())

    def test_the_generator_stops_on_a_refusal(self):
        self.api.replies = [(403, {}, b'{"code": "auth_revoked"}')]
        with tempfile.TemporaryDirectory() as out:
            r = self.api.make_codeplugs("--out", out, "--no-llm", "--no-contacts", "--no-fm-broadcast")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("auth_revoked", r.stderr)
            self.assertEqual(os.listdir(out), [])


class Records(unittest.TestCase):
    def rec(self, *a, **k):
        r, why = rb.record(raw(*a, **k), HOME)
        self.assertIsNone(why)
        return r

    def why(self, *a, **k):
        r, why = rb.record(raw(*a, **k), HOME)
        self.assertIsNone(r)
        return why

    def test_fm_and_dmr(self):
        r = self.rec("k2zz", 448.275, 443.275, PL="91.5", DMR="Yes", **{"DMR Color Code": "3"})
        self.assertEqual((r["callsign"], r["rx_mhz"], r["tx_mhz"], r["modes"], r["state"]), ("K2ZZ", 448.275, 443.275, ["fm", "dmr"], "NJ"))
        self.assertEqual((r["fm"], r["dmr"]["cc"], r["rb_simplex"]), ({"ctcss_tx": "91.5", "ctcss_rx": None}, 3, False))
        self.assertEqual(r["rb_url"], "https://www.repeaterbook.com/repeaters/details.php?state_id=34&ID=7")
        self.assertAlmostEqual(r["distance_mi"], 8.7, delta=0.2)

    def test_dmr_only_with_junk_color_code(self):
        for cc in ("293", "16", "", "x", "²"):
            r = self.rec("K2ZZ", 448.275, 443.275, DMR="Yes", **{"FM Analog": "No", "DMR Color Code": cc})
            self.assertEqual((r["modes"], r["fm"], r["dmr"]["cc"]), (["dmr"], None, None), cc)

    def test_simplex_without_callsign_takes_the_landmark_as_label(self):
        r = self.rec("", 146.52, 146.52, Landmark="Throgs Neck Bridge")
        self.assertEqual((r["callsign"], r["label"], r["rb_simplex"]), ("", "THROGS NECK BRIDGE", True))

    def test_one_mhz_split_is_a_repeater(self):
        r = self.rec("N2ACF", 146.46, 147.46)
        self.assertEqual((r["tx_mhz"], r["rb_simplex"]), (147.46, False))

    def test_tones(self):
        for v, want in (("141.3", "141.3"), ("100", "100.0"), ("D516", "D516N"), ("d023i", "D023I"), ("CSQ", None), ("", None),
                        ("99.9", None), ("D999", None), ("nan", None)):
            self.assertEqual(rb.tone(v), want, v)

    def test_dropped(self):
        self.assertEqual(self.why("W2OUT", 927.0, 902.0), "out_of_band")
        self.assertEqual(self.why("W2NAN", float("nan"), 146.0), "out_of_band")
        self.assertEqual(self.why("W2OFF", 147.0, 147.6, **{"Operational Status": "Off-air"}), "not_on_air")
        self.assertEqual(self.why("W2P25", 147.0, 147.6, **{"FM Analog": "No"}), "no_fm_or_dmr")
        self.assertEqual(self.why("W2BAD", 147.0, 0), "bad_input_freq")
        self.assertEqual(self.why("W2NAN", 147.0, float("nan")), "bad_input_freq")
        self.assertEqual(self.why("W2POS", 147.0, 147.6, lat="", lon=""), "no_coordinates")
        self.assertEqual(self.why("W2POS", 147.0, 147.6, lat=0, lon=0), "no_coordinates")

    def test_hostile_text_is_bounded_and_single_line(self):
        r = self.rec('=cmd|"x"', 147.0, 147.6, city="New\nark" + "x" * 5000, **{"Rptr ID": "1&x=2"})
        self.assertEqual((r["callsign"], r["rb_url"], len(r["city"])), ("", None, 200))
        self.assertNotIn("\n", r["city"])

    def test_overlay_fills_gaps_and_never_overrides(self):
        base = [{"callsign": "K2ZZ-BAYONNE", "rx_mhz": 448.275, "tx_mhz": 443.275, "modes": ["dmr"], "fm": None, "sources": ["radioid"],
                 "dmr": {"cc": None, "networks": ["nj-trbo"], "talkgroups": []}, "notes": "", "gmrs": False, "distance_mi": 5.0},
                {"callsign": "KC2GOW", "rx_mhz": 440.55, "tx_mhz": 445.55, "modes": ["dmr"], "fm": None, "sources": ["brandmeister"],
                 "dmr": {"cc": 7, "networks": ["brandmeister"], "talkgroups": []}, "notes": "", "gmrs": False, "distance_mi": 5.0}]
        new = [self.rec("K2ZZ", 448.275, 443.275, DMR="Yes", **{"DMR Color Code": "3"}),
               self.rec("KC2GOW", 440.55, 445.55, PL="141.3", DMR="Yes", **{"DMR Color Code": "1"}), self.rec("W2NEW", 147.0, 147.6)]
        out, st, pairs = rb.overlay(base, new, 50)
        by = {r["callsign"]: r for r in out}
        self.assertEqual((by["K2ZZ-BAYONNE"]["dmr"]["cc"], by["K2ZZ-BAYONNE"]["dmr"]["networks"]), (3, ["nj-trbo"]))
        self.assertEqual((by["KC2GOW"]["dmr"]["cc"], by["KC2GOW"]["fm"]["ctcss_tx"]), (7, "141.3"))
        self.assertTrue(by["KC2GOW"]["rb_url"])
        self.assertEqual((st["cc_filled"], len(pairs), len(out)), (1, 2, 3))
        self.assertIsNone(base[0]["dmr"]["cc"])

    def test_radius_applies_after_the_merge(self):
        base = [{"callsign": "KD2UQK", "rx_mhz": 444.575, "tx_mhz": 449.575, "modes": ["dmr"], "fm": None, "sources": ["radioid"],
                 "dmr": {"cc": 1, "networks": ["other"], "talkgroups": []}, "notes": "", "gmrs": False, "distance_mi": 30.0}]
        far = [self.rec("KD2UQK", 444.575, 449.575, "Selden", 40.87, -73.03, PL="146.2"), self.rec("W1FAR", 147.0, 147.6, "Hartford", 41.76, -72.68)]
        out, st, _ = rb.overlay(base, far, 50)
        self.assertEqual([(r["callsign"], r["distance_mi"], r["fm"]["ctcss_tx"]) for r in out], [("KD2UQK", 30.0, "146.2")])
        self.assertEqual(st["outside_radius"], 1)


if __name__ == "__main__":
    unittest.main()

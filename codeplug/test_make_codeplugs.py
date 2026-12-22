#!/usr/bin/env python3
"""End-to-end checks for make_codeplugs.py on the real personal data.

  python3 codeplug/test_make_codeplugs.py
  INJECT_DIFF=1 python3 codeplug/test_make_codeplugs.py   # corrupts radio B on purpose: must go red

Runs the generator once into a temp dir (build + dryrun through build/cli/anytone-cli), then asserts the
output files. Skipped when the CLI, personal/codeplug.json or personal/repeaters.json is missing.
"""
import csv, json, os, re, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_codeplugs as mc
import test_fetch_repeaterbook as fake

NEEDED = [mc.CLI, mc.CONFIG, os.path.join(mc.ROOT, "personal", "repeaters.json"), mc.BASELINE]
ALLOWED_CHANNEL_DIFF = {"Radio ID", "Contact"}   # on the per-radio static channels only (Q&A Digi and Q&A Mix)
PER_RADIO_CHANNELS = ("Q&A Digi", "Q&A Mix")
ALLOWED_SETTINGS_DIFF = {"aprs.your_call_ssid", "aprs.digital_report_tg_2"}   # SSID, and the other radio as the Digi GPS target


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


@unittest.skipUnless(all(os.path.exists(p) for p in NEEDED), "needs CLI, personal/codeplug.json, repeaters.json, baseline")
class MakeCodeplugs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = cls.tmp.name
        cls.cfg = json.load(open(mc.CONFIG))
        cls.api = fake.Api(fake.NEARBY)
        cls.addClassCleanup(cls.api.close)
        r = cls.api.make_codeplugs("--out", cls.out, "--no-llm")
        cls.run_out = r.stdout + r.stderr
        if r.returncode:
            raise AssertionError("generator failed:\n" + cls.run_out[-3000:])
        if os.environ.get("INJECT_DIFF"):
            # a difference no radio should have: B alone gets a different power on GMRS 1
            p = os.path.join(cls.out, "B", "channels.csv")
            s = open(p).read().replace("GMRS 1,462.56250,462.56250,A-Analog,High", "GMRS 1,462.56250,462.56250,A-Analog,Low")
            open(p, "w").write(s)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def d(self, radio, name):
        return os.path.join(self.out, radio, name)

    def test_dryrun_ok_both(self):
        for radio in "AB":
            r = subprocess.run([mc.CLI, "dryrun", self.d(radio, "codeplug.atd")], capture_output=True, text=True)
            lines = (r.stdout + r.stderr).splitlines()
            self.assertEqual(r.returncode, 0, radio)
            self.assertTrue(any(l.startswith("OK") for l in lines), "%s: no OK line in %s" % (radio, lines[-5:]))
            self.assertFalse([l for l in lines if l.startswith(("DROPPED", "CHANGED"))], radio)

    def test_structure_and_limits(self):
        for radio in "AB":
            ch = rows(self.d(radio, "channels.csv"))
            names = [c["Channel Name"] for c in ch]
            self.assertGreater(len(ch), 100)
            self.assertLessEqual(len(ch), 4000)
            self.assertEqual(len(names), len(set(names)), "duplicate channel names")
            self.assertTrue(all(0 < len(n.encode()) <= 16 for n in names))
            key = {(c["Channel Name"], c["Receive Frequency"], c["Transmit Frequency"]) for c in ch}
            zones = rows(self.d(radio, "zones.csv"))
            self.assertEqual([z["Zone Name"] for z in zones],
                             [z for z in mc.settings.get()["zones"]["order"] if z in {x["Zone Name"] for x in zones}])
            self.assertEqual([z["Zone Name"] for z in zones][:4], ["Q&A", "APRS", "DMR BM", "DMR LOC"])
            self.assertEqual({"FM", "MURS"} - {z["Zone Name"] for z in zones}, set())
            self.assertEqual({"GMRS", "SIMPLEX", "NOAA"} - {z["Zone Name"] for z in zones}, set())
            by_zone = {}
            for z in zones:
                m = list(zip(z["Zone Channel Member"].split("|"), z["Zone Channel Member RX Frequency"].split("|"),
                             z["Zone Channel Member TX Frequency"].split("|")))
                self.assertTrue(0 < len(m) <= 250, z["Zone Name"])
                self.assertTrue(set(m) <= key, "zone %s has unknown members" % z["Zone Name"])
                for side in "AB":
                    sel = (z[side + " Channel"], z[side + " Channel RX Frequency"], z[side + " Channel TX Frequency"])
                    self.assertIn(sel, m, "%s %s channel not a member" % (z["Zone Name"], side))
                by_zone[z["Zone Name"]] = m
            for c in ch:
                self.assertIn(c["Scan List"], by_zone, "channel %s has no scan list" % c["Channel Name"])
                self.assertIn((c["Channel Name"], c["Receive Frequency"], c["Transmit Frequency"]), by_zone[c["Scan List"]])
            for s in rows(self.d(radio, "scanlists.csv")):
                m = list(zip(s["Member"].split("|"), s["Member RX Frequency"].split("|"), s["Member TX Frequency"].split("|")))
                self.assertLessEqual(len(m), 50, s["Scan List Name"])
                self.assertTrue(set(m) <= key)
                self.assertEqual(m, by_zone[s["Scan List Name"]][:50], "scan list is not the nearest-first prefix of its zone")
            # contacts, radio ids and receive groups resolve
            tg = rows(self.d(radio, "talkgroups.csv"))
            tg_names = {t["Name"] for t in tg}
            group_ids = {int(t["Radio ID"]) for t in tg if t["Call Type"] == "Group Call"}
            ids = {r["Name"] for r in rows(self.d(radio, "radio_ids.csv"))}
            self.assertEqual(len(tg_names), len(tg))
            groups = {g["Group Name"]: g["Members"].split("|") for g in rows(self.d(radio, "rxgroups.csv"))}
            for g, members in groups.items():
                self.assertTrue(1 <= len(members) <= 64, g)
                self.assertTrue({int(m) for m in members} <= group_ids, g)
            for c in ch:
                if c["Channel Type"] == "D-Digital":
                    self.assertIn(c["Contact"], tg_names, c["Channel Name"])
                    self.assertIn(c["Radio ID"], ids, c["Channel Name"])
                    self.assertIn(c["Receive Group List"], list(groups) + ["None"], c["Channel Name"])

    def test_required_content(self):
        for radio in "AB":
            ch = {c["Channel Name"]: c for c in rows(self.d(radio, "channels.csv"))}
            g = ch["Q&A"]
            self.assertEqual((g["Receive Frequency"], g["Transmit Frequency"], g["CTCSS/DCS Decode"], g["CTCSS/DCS Encode"]),
                             ("151.94000", "151.94000", "D411N", "D411N"))
            if self.cfg.get("bm_aprs_repeater"):
                self.assertEqual(ch["BM APRS"]["Contact"], "BM APRS")
                self.assertEqual(ch["BM APRS"]["Radio ID"], self.cfg["callsign"])
            else:
                self.assertNotIn("BM APRS", ch)
            self.assertTrue(all(c["Radio ID"] == self.cfg["callsign"] for c in ch.values()
                                if c["Channel Type"] == "D-Digital" and c["Channel Name"] not in PER_RADIO_CHANNELS))
            me = self.cfg["radios"][radio]["home_id"]
            ids = {r["Name"]: int(r["Radio ID"]) for r in rows(self.d(radio, "radio_ids.csv"))}
            self.assertEqual(ids, {self.cfg["callsign"]: self.cfg["ham_dmr_id"], "Q&A-A": self.cfg["radios"]["A"]["home_id"],
                                   "Q&A-B": self.cfg["radios"]["B"]["home_id"]})
            self.assertEqual(ch["Q&A Digi"]["Radio ID"], "Q&A-" + radio)
            self.assertEqual(ch["Q&A Digi"]["Contact"], "Q&A-" + ("B" if radio == "A" else "A"))
            mix = ch["Q&A Mix"]
            self.assertEqual((mix["Channel Type"], mix["Receive Frequency"], mix["Transmit Frequency"], mix["CTCSS/DCS Decode"], mix["CTCSS/DCS Encode"],
                              mix["Color Code"], mix["Slot"], mix["Radio ID"], mix["Contact"], mix["Transmit Power"], mix["Squelch Mode"]),
                             ("A+D TX A", "151.94000", "151.94000", "D411N", "D411N", "1", "1", "Q&A-" + radio,
                              "Q&A-" + ("B" if radio == "A" else "A"), self.cfg["power"]["default"], "CTCSS/DCS"))
            self.assertEqual((ch["Q&A Digi"]["Channel Type"], ch["Q&A"]["Channel Type"]), ("D-Digital", "A-Analog"))
            # one A+D TX A channel does everything: Digi GPS in and out, Digi SMS acknowledged, no Digi voice channel beside it
            self.assertEqual([mix[k] for k in ("APRS Report Type", "Digital APRS Report Channel", "APRS RX", "SMS Confirmation")],
                             ["Digital", "2", "On", "On"])
            self.assertEqual(ch["Q&A Digi"]["SMS Confirmation"], "On")
            self.assertNotIn("Q&A MixD", ch)
            self.assertEqual(rows(self.d(radio, "friends.csv"))[0]["DMR ID"],
                             str(self.cfg["radios"]["B" if radio == "A" else "A"]["home_id"]))
            self.assertIn(str(me), open(self.d(radio, "radio_ids.csv")).read())
            st = json.load(open(self.d(radio, "settings.json")))
            self.assertEqual(st["aprs.your_call_ssid"], self.cfg["radios"][radio]["aprs_ssid"])
            self.assertEqual(st["optional.roaming_zone"], "DMR ROAM")
            other = "B" if radio == "A" else "A"
            self.assertEqual((st["aprs.fixed_location_beacon"], st["optional.sub_channel_mode"]), (0, 0))
            self.assertEqual([st[k] for k in ("aprs.digital_report_channel_2", "aprs.digital_report_call_type_2",
                                              "aprs.digital_report_slot_2", "aprs.digital_report_tg_2")],
                             ["Q&A Digi", "Private Call", 1, self.cfg["radios"][other]["home_id"]])
            self.assertEqual([st[k] for k in ("aprs.digital_report_channel_1", "aprs.digital_report_call_type_1",
                                              "aprs.digital_report_slot_1", "aprs.digital_report_tg_1", "aprs.auto_tx_interval")],
                             ["Current Channel", "Private Call", 0, 310999, 4])
            zones = {z["Zone Name"]: z for z in rows(self.d(radio, "zones.csv"))}
            # every DMR BM channel beacons through report channel 1, as the ham ID
            for name in zones["DMR BM"]["Zone Channel Member"].split("|"):
                self.assertEqual([ch[name][k] for k in ("Channel Type", "APRS Report Type", "Digital APRS Report Channel", "Radio ID")],
                                 ["D-Digital", "Digital", "1", self.cfg["callsign"]], name)
            self.assertEqual([ch["W2RCR SI Octn"][k] for k in ("APRS Report Type", "Digital APRS Report Channel", "Slot", "Radio ID")],
                             ["Digital", "1", "2", self.cfg["callsign"]])
            self.assertEqual((zones["Q&A"]["A Channel"], zones["Q&A"]["B Channel"]), ("Q&A Mix", "Q&A Mix"))
            self.assertEqual(zones["Q&A"]["Zone Channel Member"], "Q&A|Q&A Digi|Q&A Mix")
            if self.cfg.get("bm_aprs_repeater"):
                self.assertEqual(zones["APRS"]["Zone Channel Member"], "BM APRS|APRS 144.390")
                self.assertEqual((zones["APRS"]["A Channel"], zones["APRS"]["B Channel"]), ("BM APRS", "BM APRS"))
                self.assertEqual(ch["BM APRS"]["Scan List"], "APRS")
            else:
                self.assertEqual(zones["APRS"]["Zone Channel Member"], "APRS 144.390")
            for z in zones.values():
                for col in ("Channel", "Channel RX Frequency", "Channel TX Frequency"):
                    self.assertEqual(z["A " + col], z["B " + col], z["Zone Name"])
                first = z["Zone Channel Member"].split("|")[0]
                if z["Zone Name"] not in ("FM", "DMR BM", "Q&A"):
                    self.assertEqual(z["A Channel"], first, z["Zone Name"])
            self.assertEqual((zones["DMR BM"]["A Channel"], zones["DMR BM"]["A Channel RX Frequency"]), ("W2RCR SI2", "446.62500"))
            self.assertEqual((zones["DMR LOC"]["A Channel"], zones["DMR LOC"]["A Channel RX Frequency"]), ("W2RCR SI Octn", "446.62500"))
            self.assertEqual((zones["FM"]["A Channel"], zones["FM"]["A Channel RX Frequency"]), ("KC2GOW Manh", "440.55000"))
            sx = zones["SIMPLEX"]["Zone Channel Member"].split("|")
            self.assertFalse({"70CM 446.025", "70CM 446.050", "APRS RX 144.390", "APRS 144.390"} & set(sx))
            self.assertEqual(ch["APRS 144.390"]["Channel Type"], "A-Analog")
            self.assertEqual(zones["NOAA"]["Zone Channel Member"].split("|")[0], "WX KWO35")
            fields = open(self.d(radio, "fields.txt")).read()
            self.assertIn("field setting optional.startup_zone_b=1 (APRS)", fields)
            # as the radio will hold it: the decoded codeplug, not the inputs
            for line in ("field setting optional.startup_zone_a=0 (Q&A)", "field setting optional.startup_channel_a=2 (Q&A Mix)",
                         "field setting aprs.fixed_location_beacon=0", "field setting optional.sub_channel_mode=0",
                         "field setting aprs.digital_report_channel_2=#100 (Q&A Digi)",
                         "field setting aprs.digital_report_call_type_2=0 (Private Call)",
                         "field setting aprs.digital_report_slot_2=1 (Slot 1)",
                         "field setting aprs.digital_report_tg_2=%d" % self.cfg["radios"][other]["home_id"],
                         "field channelbits Q&A Mix@151.94000/151.94000 = slot 1 cc 1/1 aprs-rx 1 sms-confirmation 1 sms-forbid 0 data-ack-disable 0 ranging 0",
                         "field channelbits Q&A Digi@151.94000/151.94000 = slot 1 cc 1/1 aprs-rx 0 sms-confirmation 1 sms-forbid 0 data-ack-disable 0 ranging 0"):
                self.assertIn(line + "\n", fields)
            self.assertIn(" aprs Digital aprs-ch 2 ", [l for l in fields.splitlines() if l.startswith("field channel Q&A Mix@")][0])
            self.assertNotIn(" ranging 1", fields)
            self.assertEqual(zones["NOAA"]["A Channel RX Frequency"], "162.55000")
            tgs = {int(t["Radio ID"]) for t in rows(self.d(radio, "talkgroups.csv"))}
            self.assertTrue({99, 4000, 9990, 310999, 262995, 460, 46010, 46021, 454, 46081, 208, 31360, 3134, 3136}.issubset(tgs))
            roam = rows(self.d(radio, "roaming_zones.csv"))[0]["Members"].split("|")
            self.assertEqual(len(roam), 64)
            self.assertTrue(set(roam) <= {r["Name"] for r in rows(self.d(radio, "roaming_channels.csv"))})

    def test_channel_numbers_are_zone_blocks_and_survive_the_round_trip(self):
        for radio in "AB":
            ch = rows(self.d(radio, "channels.csv"))
            by_zone = {}
            for c in ch:
                by_zone.setdefault(c["Scan List"], []).append(int(c["No."]))
            starts = []
            for z, ns in by_zone.items():
                ns.sort()
                self.assertEqual(ns[0] % 100, 0, z)
                self.assertEqual(ns, list(range(ns[0], ns[0] + len(ns))), z)
                starts.append((ns[0], z, len(ns)))
            starts.sort()
            self.assertEqual([z for _, z, _ in starts], [z for z in mc.settings.get()["zones"]["order"] if z in by_zone])
            for (lo, z, n), (nxt, _, _) in zip(starts, starts[1:]):
                self.assertGreaterEqual(nxt - lo, max(100, -(-int(n * 1.5 + 0.999) // 100) * 100), z)
            self.assertLessEqual(max(int(c["No."]) for c in ch), 4000)
            decoded = {}
            for l in open(self.d(radio, "fields.txt")).read().splitlines():
                m = re.match(r"field slot (\d+) = (.*)$", l)
                if m:
                    decoded[int(m.group(1))] = m.group(2)
            want = {int(c["No."]): "%s@%s/%s" % (c["Channel Name"], c["Receive Frequency"], c["Transmit Frequency"]) for c in ch}
            self.assertEqual(decoded, want, "channel slots changed in the dryrun round trip")
            summary = open(self.d(radio, "summary.txt")).read()
            self.assertIn("channel number blocks", summary)
            for z in by_zone:
                self.assertRegex(summary, r"\n  %s\s+%d\s+" % (re.escape(z), min(by_zone[z])))

    def test_names_fit_and_zones_are_ordered_by_distance(self):
        import names as nm
        for radio in "AB":
            for c in rows(self.d(radio, "channels.csv")):
                if c["Scan List"] in ("FM", "DMR BM", "DMR LOC"):
                    self.assertLessEqual(len(c["Channel Name"]), nm.width(), c["Channel Name"])
            order = {}
            for o in rows(self.d(radio, "order.csv")):
                order.setdefault(o["Zone"], []).append(o)
            self.assertEqual(set(order), {"DMR BM", "DMR LOC", "FM"})
            zones = {z["Zone Name"]: z for z in rows(self.d(radio, "zones.csv"))}
            scans = {s["Scan List Name"]: s for s in rows(self.d(radio, "scanlists.csv"))}
            for z, lst in order.items():
                key = [(round(float(o["Distance mi"]), 3), float(o["Receive Frequency"])) for o in lst]
                self.assertEqual(key, sorted(key), "%s not nearest first" % z)
                self.assertEqual([o["Channel Name"] for o in lst], zones[z]["Zone Channel Member"].split("|"))
                self.assertEqual(scans[z]["Member"].split("|"), [o["Channel Name"] for o in lst][:50])
                self.assertGreater(len(set(k[0] for k in key)), 3, z)

    def test_audit_catches_out_of_order_zone_and_scan_list(self):
        import audit, shutil
        with tempfile.TemporaryDirectory() as bad:
            shutil.copytree(self.out, bad, dirs_exist_ok=True, ignore=shutil.ignore_patterns("contacts.csv", "*.atd"))
            p = os.path.join(bad, "A", "order.csv")
            lines = open(p).read().splitlines()
            i = next(k for k, l in enumerate(lines) if l.startswith("DMR LOC,1,"))
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
            open(p, "w").write("\n".join(lines) + "\n")
            self.assertTrue(any("not ordered nearest first" in v for v in audit.violations(bad)), audit.violations(bad))
        with tempfile.TemporaryDirectory() as bad:
            shutil.copytree(self.out, bad, dirs_exist_ok=True, ignore=shutil.ignore_patterns("contacts.csv", "*.atd"))
            p = os.path.join(bad, "A", "scanlists.csv")
            rws = rows(p)
            fm = next(r for r in rws if r["Scan List Name"] == "DMR LOC")
            for k in ("Member", "Member RX Frequency", "Member TX Frequency"):
                m = fm[k].split("|")
                m[0], m[1] = m[1], m[0]
                fm[k] = "|".join(m)
            with open(p, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rws[0]))
                w.writeheader()
                w.writerows(rws)
            self.assertTrue(any("scan list DMR LOC" in v for v in audit.violations(bad)), audit.violations(bad))

    def test_repeaterbook_channels_carry_tones_attribution_and_links(self):
        import fetch_repeaterbook
        for radio in "AB":
            ch = {c["Channel Name"]: c for c in rows(self.d(radio, "channels.csv"))}["KC2GOW Manh"]
            self.assertEqual((ch["Transmit Frequency"], ch["CTCSS/DCS Encode"], ch["CTCSS/DCS Decode"]), ("445.55000", "141.3", "141.3"))
            summary = open(self.d(radio, "summary.txt")).read()
            self.assertIn(fetch_repeaterbook.ATTRIBUTION, summary)
            self.assertRegex(summary, r"\n  KC2GOW Manh +https://www\.repeaterbook\.com/repeaters/details\.php\?state_id=36&ID=1\n")

    def test_audit_accepts_a_shared_frequency_with_another_tone_only(self):
        import audit, shutil
        pair = [c for c in rows(self.d("A", "channels.csv")) if c["Scan List"] == "FM" and c["Receive Frequency"] == "440.55000"]
        self.assertEqual({c["CTCSS/DCS Encode"] for c in pair}, {"141.3", "100.0"})
        with tempfile.TemporaryDirectory() as bad:
            shutil.copytree(self.out, bad, dirs_exist_ok=True, ignore=shutil.ignore_patterns("contacts.csv", "*.atd"))
            p = os.path.join(bad, "A", "channels.csv")
            s = open(p).read()
            line = next(l for l in s.splitlines() if "N2TONE" in l)
            open(p, "w").write(s.replace(line, line.replace("100.0", "141.3")))
            self.assertTrue(any("duplicate channel in zone FM" in v for v in audit.violations(bad)), audit.violations(bad))

    def test_dropped_simplex_nodes_and_audit_names(self):
        audit_md = open(os.path.join(self.out, "AUDIT.md")).read()
        self.assertIn("| zone | channel | full name |", audit_md)
        names = {c["Channel Name"] for c in rows(self.d("A", "channels.csv"))}
        self.assertFalse({n for n in names if n.startswith(("KC2OUR", "THROGS"))})
        self.assertRegex(audit_md, r"simplex node dropped: rx is the output of repeater W2QW")
        self.assertRegex(audit_md, r"THROGS NECK BRIDGE .*duplicates a channel of the SIMPLEX zone")

    def test_simplex_and_offset_decisions_are_audited(self):
        audit_md = open(os.path.join(self.out, "AUDIT.md")).read()
        self.assertIn("## Simplex and offset decisions", audit_md)
        self.assertIn("## Channel number blocks", audit_md)
        ch = rows(self.d("A", "channels.csv"))
        simplex = [c for c in ch if c["Scan List"] == "FM" and c["Channel Name"].endswith(" S")]
        self.assertRegex(audit_md, r"N2SPLIT .*nonstandard split .*kept")
        self.assertTrue(simplex)
        for c in simplex:
            self.assertEqual(c["Receive Frequency"], c["Transmit Frequency"])

    def test_contacts_generated_and_in_codeplug(self):
        contacts = os.path.join(self.out, "contacts.csv")
        n = sum(1 for _ in open(contacts, encoding="utf-8", errors="replace")) - 1
        self.assertGreater(n, 100000)
        for radio in "AB":
            self.assertIn("contacts: included", open(self.d(radio, "summary.txt")).read())
            self.assertRegex(open(self.d(radio, "build.log")).read(), r"contacts: \d{6}")
            dry = open(self.d(radio, "dryrun.log")).read()
            self.assertIn("friends after round trip: 1 (expected 1)", dry)

    def test_fm_broadcast_round_trip(self):
        csv_path = os.path.join(self.out, "fm_broadcast.csv")
        if not os.path.exists(csv_path):
            self.skipTest("FCC data unavailable and not cached")
        stations = rows(csv_path)
        self.assertTrue(10 <= len(stations) <= 100)
        freqs = [float(s["Frequency"]) for s in stations]
        self.assertEqual(freqs, sorted(freqs))
        self.assertTrue(all(87.5 <= f <= 108.0 for f in freqs))
        for radio in "AB":
            got = [float(m.group(1)) for l in open(self.d(radio, "fields.txt")) for m in [re.match(r"field fmbroadcast \d+ = ([\d.]+) MHz", l)] if m]
            self.assertEqual(got, freqs)

    def test_audit_clean(self):
        mc.settings.use(mc.settings.load())   # other test modules leave their own config active
        import audit
        self.assertEqual(audit.violations(self.out), [])
        self.assertTrue(os.path.exists(os.path.join(self.out, "AUDIT.md")))

    def test_audit_catches_injected_faults(self):
        import audit, shutil
        with tempfile.TemporaryDirectory() as bad:
            shutil.copytree(self.out, bad, dirs_exist_ok=True)
            p = os.path.join(bad, "A", "channels.csv")
            lines = open(p).read().splitlines()
            lines.append(lines[2])   # duplicate row
            open(p, "w").write("\n".join(lines) + "\n")
            v = audit.violations(bad)
            self.assertTrue(any("duplicate" in x for x in v), v)

    def test_noaa_cannot_transmit(self):
        for radio in "AB":
            noaa = [c for c in rows(self.d(radio, "channels.csv")) if c["Scan List"] == "NOAA"]
            self.assertEqual(len(noaa), 7)
            self.assertTrue(all(c["PTT Prohibit"] == "On" for c in noaa))
            atd = open(self.d(radio, "codeplug.atd")).read()
            for c in noaa:
                m = re.search(r'<Channel [^>]*name="%s"[^>]*>' % re.escape(c["Channel Name"]), atd)
                self.assertIsNotNone(m, c["Channel Name"])
                self.assertIn('ptt_prohibit="1"', m.group(0), c["Channel Name"])

    def test_ab_differ_only_in_identity_fields(self):
        for f in ["zones", "scanlists", "radio_ids", "rxgroups", "roaming_channels", "roaming_zones"]:
            self.assertEqual(open(self.d("A", f + ".csv")).read(), open(self.d("B", f + ".csv")).read(), f)
        a, b = rows(self.d("A", "channels.csv")), rows(self.d("B", "channels.csv"))
        self.assertEqual(len(a), len(b))
        diffs = [(x["Channel Name"], k) for x, y in zip(a, b) for k in x if x[k] != y[k]]
        self.assertEqual(sorted(diffs), sorted((n, k) for n in PER_RADIO_CHANNELS for k in ALLOWED_CHANNEL_DIFF), diffs)
        sa, sb = (json.load(open(self.d(r, "settings.json"))) for r in "AB")
        self.assertEqual({k for k in sa if sa[k] != sb[k]}, ALLOWED_SETTINGS_DIFF)
        self.assertNotEqual(open(self.d("A", "friends.csv")).read(), open(self.d("B", "friends.csv")).read())
        # decoded codeplug: only the Q&A Digi channel and the APRS SSID differ
        fa, fb = (open(self.d(r, "fields.txt")).read().splitlines() for r in "AB")
        self.assertEqual(len(fa), len(fb))
        changed = [l for l, m in zip(fa, fb) if l != m]
        self.assertEqual(len(changed), 5, changed)   # Q&A Digi, Q&A Mix, Hot Key 1, SSID, Digi GPS target
        self.assertTrue(all("Q&A Digi" in l or "Q&A Mix" in l or "hotkey Hot Key 1" in l or "aprs.your_call_ssid" in l
                            or "aprs.digital_report_tg_2" in l for l in changed), changed)
        # the .atd differs in exactly the APRS settings (SSID, Digi GPS target), the Q&A Digi and Q&A Mix channels, the talkgroup-list contact and the friend contact
        r = subprocess.run(["diff", self.d("A", "codeplug.atd"), self.d("B", "codeplug.atd")], capture_output=True, text=True)
        lines = [l for l in r.stdout.splitlines() if l[:1] in "<>"]
        self.assertEqual(len(lines), 10, "\n".join(l[:200] for l in lines))   # five elements, one line on each side
        for l in lines:
            self.assertTrue('your_call_ssid=' in l or 'name="Q&amp;A Digi"' in l or 'name="Q&amp;A Mix' in l or 'Q&amp;A-' in l, l[:200])

    def test_hot_keys_and_prefab_sms_reach_the_decoded_codeplug(self):
        sms = ["halo", "what's up", "are you good?", "where are you?", "call me", "on my way", "all good here", "need help, come now",
               "be home in 10", "running late", "battery low"]
        for radio, other in (("A", "B"), ("B", "A")):
            hk = {r["Key"]: r for r in rows(self.d(radio, "hotkeys.csv"))}
            self.assertEqual(hk["Hot Key 1"]["Call"], "Call Tip")
            self.assertEqual(hk["Hot Key 1"]["Contact"], "Q&A-" + other)
            self.assertEqual((hk["Func Key+0"]["Call"], hk["Func Key+0"]["Contact"]), ("Group Call", "BM Disconnect"))
            self.assertEqual(sorted(hk), ["Func Key+0", "Hot Key 1"], "all other slots stay as read from the radio")
            self.assertEqual(open(self.d(radio, "sms.txt")).read().splitlines(), sms)
            fields = open(self.d(radio, "fields.txt")).read().splitlines()
            tg = {t["Name"]: t for t in rows(self.d(radio, "talkgroups.csv"))}
            self.assertIn("field hotkey Hot Key 1 = mode 0 menu 0 call 1 digi 4 obj 0 content 255 -> Q&A-%s(%s,Private Call)" % (
                other, self.cfg["radios"][other]["home_id"]), fields)
            self.assertTrue(any(l.startswith("field hotkey Func Key+0 = mode 0 menu 0 call 1 digi 0 obj %d content 255 -> BM Disconnect(4000,Group Call)" % (int(tg["BM Disconnect"]["No."]) - 1)) for l in fields))
            self.assertEqual([l for l in fields if l.startswith("field sms ")], ["field sms %d = %s" % (i, t) for i, t in enumerate(sms, 1)])
            self.assertTrue(any(l.startswith("field channel Q&A Mix@151.94000/151.94000 = type 2 ") and "contact Q&A-%s(" % other in l for l in fields))

    def test_scan_stop_stays_on_the_active_channel(self):
        for radio in ("A", "B"):
            scans = rows(self.d(radio, "scanlists.csv"))
            self.assertTrue(scans)
            self.assertEqual({s["Revert Channel"] for s in scans}, {"Last Called"})
            fields = [l for l in open(self.d(radio, "fields.txt")).read().splitlines() if l.startswith("field scanlist ")]
            self.assertEqual(len(fields), len(scans))
            self.assertTrue(all(", revert Last Called," in l for l in fields), fields[:2])

    def test_talkgroup_lists_hold_the_other_radio_once_and_follow_the_order(self):
        for radio, own, other in (("A", "A", "B"), ("B", "B", "A")):
            tg = rows(self.d(radio, "talkgroups.csv"))
            self.assertEqual([t["Name"] for t in tg[:5]], ["Q&A-" + other, "BM Disconnect", "BM Parrot", "BM TriState", "BM NJ"])
            self.assertEqual([t["No."] for t in tg], [str(i) for i in range(1, len(tg) + 1)])
            names = [t["Name"] for t in tg]
            self.assertEqual(len(names), len(set(names)), "no duplicate contact names")
            self.assertNotIn("Q&A-" + own, names)
            self.assertEqual(len([t for t in tg if t["Radio ID"] == str(self.cfg["radios"][other]["home_id"])]), 1)
            self.assertEqual([t["Name"] for t in tg if t["Name"].startswith("Q&A-")], ["Q&A-" + other])
            # the friend flag lives in the digital contact database under the same name, a different list
            fr = rows(self.d(radio, "friends.csv"))
            self.assertEqual([(f["Name"], f["DMR ID"]) for f in fr], [("Q&A-" + other, str(self.cfg["radios"][other]["home_id"]))])

    def test_programmable_keys_are_in_settings_and_the_decoded_codeplug(self):
        import keys
        want = keys.settings_for(mc.settings.load()["keys"])
        for radio in "AB":
            st = json.load(open(self.d(radio, "settings.json")))
            self.assertEqual({k: st[k] for k in want}, want)
            fields = open(self.d(radio, "fields.txt")).read()
            for k, v in want.items():
                self.assertIn("field setting %s=%d\n" % (k, v), fields)

    def test_manifest_records_inputs(self):
        m = json.load(open(os.path.join(self.out, "MANIFEST.json")))
        self.assertEqual(set(m), {"effective_config_sha256", "flags", "generator", "inputs_sha256", "llm_cache_keys"})
        self.assertEqual(m["inputs_sha256"]["repeaters.json"], mc.sha256_file(os.path.join(mc.ROOT, "personal", "repeaters.json")))
        self.assertEqual(m["inputs_sha256"]["dmr_plans.json"], mc.sha256_file(mc.dmr_plans.PLANS_FILE))
        self.assertEqual(m["inputs_sha256"]["config"], mc.sha256_file(mc.CONFIG))
        self.assertEqual(m["inputs_sha256"]["radioid_user.csv"], mc.sha256_file(mc.USER_CSV))
        self.assertEqual(len(m["inputs_sha256"]["repeaterbook"]), 64)
        self.assertEqual(m["flags"]["no_repeaterbook"], False)
        self.assertEqual(len(m["generator"]["git_commit"]), 40)
        self.assertEqual(len(m["generator"]["sources_sha256"]), 64)
        self.assertEqual(m["flags"]["no_llm"], True)

    def test_second_run_on_the_same_inputs_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as again:
            before = len(self.api.requests)
            r = self.api.make_codeplugs("--out", again, "--no-llm")
            self.assertEqual(len(self.api.requests), before, "a second run within 24 h must not call the API")
            self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-2000:])
            names = sorted(os.path.relpath(os.path.join(dp, f), self.out) for dp, _, fs in os.walk(self.out) for f in fs)
            self.assertIn(os.path.join("A", "channels.csv"), names)
            self.assertIn("contacts.csv", names)
            self.assertEqual(names, sorted(os.path.relpath(os.path.join(dp, f), again) for dp, _, fs in os.walk(again) for f in fs))
            differ = [n for n in names if not n.endswith(".atd") and open(os.path.join(self.out, n), "rb").read() != open(os.path.join(again, n), "rb").read()]
            self.assertEqual(differ, [])
            for radio in "AB":   # the binary codeplug too, decoded
                fa = open(os.path.join(self.out, radio, "fields.txt")).read()
                self.assertEqual(fa, open(os.path.join(again, radio, "fields.txt")).read())


if __name__ == "__main__":
    unittest.main(verbosity=2)

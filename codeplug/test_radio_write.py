#!/usr/bin/env python3
"""Sequencing and waiting logic of radio_write with a fake port watcher, clock and command runner.
Never touches a radio.   python3 codeplug/test_radio_write.py"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radio_write as rw

CLI, CT = "anytone-cli", "contacts-tool"
FIELDS = ["field a = 1", "field b = 2"]


class World:
    """A fake clock, a port list that depends on the time, and a command runner that logs and can move time."""

    def __init__(self, ports_at, readback=None, rc=None, contacts_out="verify finished: blocks 9 mismatching 0",
                 contacts_write_out="written blocks: 9 / 9\nwrite finished"):
        self.t, self.log, self.said, self.slept = 0.0, [], [], []
        self.ports_at = ports_at          # f(t, world) -> list
        self.readback = FIELDS if readback is None else readback
        self.rc = rc or {}                 # command word -> returncode
        self.contacts_out = contacts_out
        self.contacts_write_out = contacts_write_out
        self.writes_done = 0               # radio sessions that restarted the radio
        self.restart_at = []               # times a session ended

    def env(self):
        return rw.Env(ports=lambda: list(self.ports_at(self.t, self)), run=self.run, sleep=self.sleep, now=lambda: self.t,
                      say=self.said.append, today=lambda: "2026-12-13")

    def sleep(self, s):
        self.slept.append(s)
        self.t += s

    def run(self, cmd):
        tool, word = os.path.basename(cmd[0]), cmd[1]
        self.log.append((self.t, tool, word, list(cmd[2:])))
        if word == "dryrun":
            return 0, "\n".join(FIELDS if "built" in cmd[2] else self.readback) + "\nOK\n"
        if tool == CT and word == "verify":
            self.restart_at.append(self.t)
            return self.rc.get("verify", 0), self.contacts_out
        if word in ("write", "read"):
            self.restart_at.append(self.t)
        if tool == CT and word == "write":
            return self.rc.get(tool + word, 0), self.contacts_write_out
        return self.rc.get(tool + word, 0), ""

    def cmds(self):
        return [(tool, word) for _, tool, word, _ in self.log]


def restarting(gone_for, up_from=0.0, name="/dev/cu.usbmodem1"):
    """Port up from `up_from`; each write session drops it `gone_for` seconds starting 3 s after the session."""
    def at(t, w):
        if t < up_from:
            return []
        for s in w.restart_at:
            if s + 3 <= t < s + 3 + gone_for:
                return []
        return [name]
    return at


def program(w, **kw):
    kw.setdefault("with_contacts", False)
    return rw.program(w.env(), "A", "/o/built.atd", CLI, CT, "/b", **kw)


class PortChoice(unittest.TestCase):
    def test_single_port_is_used(self):
        w = World(lambda t, w: ["/dev/cu.usbmodem14201"])
        self.assertEqual(rw.pick_port(w.env()), "/dev/cu.usbmodem14201")

    def test_zero_or_many_ports_are_an_error(self):
        for found in ([], ["/dev/cu.usbmodem1", "/dev/cu.usbmodem2"]):
            w = World(lambda t, w, f=found: f)
            with self.assertRaises(rw.RadioError) as cm:
                rw.pick_port(w.env())
            self.assertIn("found %d" % len(found), str(cm.exception))

    def test_explicit_port_wins(self):
        w = World(lambda t, w: [])
        self.assertEqual(rw.pick_port(w.env(), "/dev/cu.x"), "/dev/cu.x")


class Waiting(unittest.TestCase):
    def test_boot_wait_succeeds_when_the_port_appears_late(self):
        w = World(restarting(0, up_from=90))
        self.assertEqual(rw.wait_for_port(w.env(), "/dev/cu.usbmodem1", False), "/dev/cu.usbmodem1")
        self.assertTrue(89 <= w.t <= 91)

    def test_boot_wait_times_out_after_120_s(self):
        w = World(lambda t, w: [])
        with self.assertRaises(rw.RadioError):
            rw.wait_for_port(w.env(), "/dev/cu.usbmodem1", False)
        self.assertTrue(120 <= w.t <= 121)

    def test_restart_waits_for_disappear_then_reappear_then_settles_10_s(self):
        w = World(restarting(30))
        w.restart_at.append(0.0)
        rw.wait_restart(w.env(), "/dev/cu.usbmodem1", False, "A")
        self.assertGreaterEqual(w.t, 33 + 10)
        self.assertLess(w.t, 33 + 10 + 2)
        self.assertEqual(w.slept[-1], rw.SETTLE_S)
        self.assertEqual([m for m in w.said if "power-cycle" in m], [])

    def test_late_reappear_asks_for_a_power_cycle_and_keeps_waiting(self):
        w = World(restarting(200))
        w.restart_at.append(0.0)
        rw.wait_restart(w.env(), "/dev/cu.usbmodem1", False, "A")
        self.assertEqual([m for m in w.said if "power-cycle" in m], ["power-cycle radio A"])
        self.assertGreaterEqual(w.t, 203 + 10)

    def test_never_reappearing_fails_after_the_extra_5_minutes(self):
        w = World(restarting(10 ** 6))
        w.restart_at.append(0.0)
        with self.assertRaises(rw.RadioError) as cm:
            rw.wait_restart(w.env(), "/dev/cu.usbmodem1", False, "B")
        self.assertIn("power-cycle radio B", w.said)
        self.assertIn("did not come back", str(cm.exception))
        self.assertGreaterEqual(w.t, 3 + 120 + 300 - 1)
        self.assertLess(w.t, 3 + 120 + 300 + 5)

    def test_port_that_never_drops_continues_with_a_note(self):
        w = World(lambda t, w: ["/dev/cu.usbmodem1"])
        rw.wait_restart(w.env(), "/dev/cu.usbmodem1", False, "A")
        self.assertTrue(any("did not drop" in m for m in w.said))
        self.assertEqual(w.slept[-1], rw.SETTLE_S)

    def test_changed_port_name_after_restart_is_followed_when_none_was_named(self):
        def at(t, w):
            return [] if 3 <= t < 20 else (["/dev/cu.usbmodem1"] if t < 3 else ["/dev/cu.usbmodem2"])
        w = World(at)
        self.assertEqual(rw.wait_restart(w.env(), "/dev/cu.usbmodem1", False, "A"), "/dev/cu.usbmodem2")

    def test_explicit_port_name_is_not_replaced(self):
        def at(t, w):
            return [] if 3 <= t < 20 else ["/dev/cu.usbmodem9", "/dev/cu.other"]
        w = World(at)
        self.assertEqual(rw.wait_restart(w.env(), "/dev/cu.usbmodem9", True, "A"), "/dev/cu.usbmodem9")


class Sequence(unittest.TestCase):
    def test_happy_path_order_and_arguments(self):
        w = World(restarting(30))
        ok, report = program(w)
        self.assertTrue(ok)
        self.assertTrue(report.startswith("OK"), report)
        self.assertEqual(w.cmds(), [(CLI, "read"), (CLI, "write"), (CLI, "read"), (CLI, "dryrun"), (CLI, "dryrun")])
        self.assertEqual(w.log[0][3], ["/dev/cu.usbmodem1", "/b/backup-2026-12-13-A.atd"])
        self.assertEqual(w.log[1][3], ["/dev/cu.usbmodem1", "/o/built.atd", "--yes"])
        self.assertTrue(w.log[2][3][1].endswith("readback-A.atd"))
        self.assertGreater(w.log[2][0], w.log[1][0] + 30 + 10 - 1, "read back only after the restart and the settle time")
        self.assertFalse(any(tool == CT for _, tool, _, _ in w.log), "contacts are opt-in")

    def test_no_port_stops_before_any_command(self):
        w = World(lambda t, w: [])
        with self.assertRaises(rw.RadioError):
            program(w, port="/dev/cu.usbmodem1")
        self.assertEqual(w.log, [])

    def test_backup_failure_stops_before_the_write(self):
        w = World(restarting(0), rc={CLI + "read": 1})
        with self.assertRaises(rw.RadioError) as cm:
            program(w)
        self.assertIn("backup", str(cm.exception))
        self.assertNotIn((CLI, "write"), w.cmds())

    def test_write_failure_names_the_backup_and_stops(self):
        w = World(restarting(0), rc={CLI + "write": 1})
        with self.assertRaises(rw.RadioError) as cm:
            program(w, with_contacts=True)
        self.assertIn("backup-2026-12-13-A.atd", str(cm.exception))
        self.assertEqual(w.cmds(), [(CLI, "read"), (CLI, "write")])

    def test_contacts_without_verify_skips_the_verify(self):
        w = World(restarting(20))
        ok, _ = program(w, with_contacts=True)
        self.assertTrue(ok)
        self.assertEqual(w.cmds(), [(CLI, "read"), (CLI, "write"), (CT, "write"), (CLI, "read"), (CLI, "dryrun"), (CLI, "dryrun")])

    def test_contacts_write_that_cannot_connect_is_an_error(self):
        # contacts-tool exits 0 on "cannot connect"; only the output tells.
        w = World(restarting(5), contacts_write_out="ERR: No response to PROGRAM command\ncannot connect")
        with self.assertRaises(rw.RadioError) as cm:
            program(w, with_contacts=True)
        self.assertIn("contacts write failed", str(cm.exception))
        self.assertNotIn((CLI, "dryrun"), w.cmds())

    def test_every_session_is_followed_by_a_restart_wait(self):
        # Seen on hardware: the radio drops off USB after a read too, so the write right after the backup failed.
        w = World(restarting(20))
        ok, _ = program(w, with_contacts=True, verify_contacts=True)
        self.assertTrue(ok)
        self.assertEqual(w.cmds(), [(CLI, "read"), (CLI, "write"), (CT, "write"), (CT, "verify"), (CLI, "read"), (CLI, "dryrun"), (CLI, "dryrun")])
        self.assertEqual(len(w.restart_at), 5)
        self.assertEqual(w.slept.count(rw.SETTLE_S), 4, "backup read, write, contacts write and verify each end a session")
        sessions = [e for e in w.log if e[2] in ("read", "write", "verify")]
        for prev, nxt in zip(sessions, sessions[1:]):
            self.assertGreater(nxt[0], prev[0] + 3 + 20, (prev[1:3], nxt[1:3]))

    def test_contacts_verify_mismatch_is_an_error(self):
        w = World(restarting(5), contacts_out="verify finished: blocks 9 mismatching 3")
        with self.assertRaises(rw.RadioError) as cm:
            program(w, with_contacts=True, verify_contacts=True)
        self.assertIn("contacts verify failed", str(cm.exception))
        self.assertNotIn((CLI, "dryrun"), w.cmds())

    def test_late_restart_asks_for_a_power_cycle_in_a_full_run(self):
        w = World(restarting(150))
        ok, _ = program(w)
        self.assertTrue(ok)
        self.assertIn("power-cycle radio A", w.said)

    def test_readback_difference_is_reported_field_by_field(self):
        w = World(restarting(5), readback=["field a = 1", "field b = 3"])
        ok, report = program(w)
        self.assertFalse(ok)
        self.assertIn("DIFFERENT: 2 fields differ", report)
        self.assertIn("< field b = 2", report)
        self.assertIn("> field b = 3", report)

    def test_empty_readback_is_not_ok(self):
        w = World(restarting(5), readback=[])
        ok, report = program(w)
        self.assertFalse(ok)

    def test_explicit_port_is_used_in_commands(self):
        w = World(restarting(5, name="/dev/cu.usbmodem77"))
        program(w, port="/dev/cu.usbmodem77")
        self.assertTrue(all(c[3][0] == "/dev/cu.usbmodem77" for c in w.log if c[2] in ("read", "write")))


class Pieces(unittest.TestCase):
    def test_backup_path_avoids_overwriting(self):
        taken = {"/b/backup-2026-12-13-A.atd", "/b/backup-2026-12-13-A-2.atd"}
        self.assertEqual(rw.backup_path("/b", "A", "2026-12-13", exists=taken.__contains__), "/b/backup-2026-12-13-A-3.atd")
        self.assertEqual(rw.backup_path("/b", "B", "2026-12-13", exists=taken.__contains__), "/b/backup-2026-12-13-B.atd")

    def test_compare_equal_and_different(self):
        self.assertEqual(rw.compare(["x"], ["x"])[0], [])
        diff, rep = rw.compare(["x", "y"], ["x"])
        self.assertEqual(diff, ["< y"])


class Flags(unittest.TestCase):
    def test_with_contacts_needs_write_and_contacts(self):
        import make_codeplugs as mc
        for argv in (["--with-contacts"], ["--write", "A", "--with-contacts", "--no-contacts"]):
            with self.assertRaises(SystemExit) as cm:
                mc.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)


class Swap(World):
    """Radios plugged in turn: `order` lists (radio it holds, seconds after the swap prompt it appears)."""

    def __init__(self, order, **kw):
        super().__init__(self.ports, **kw)
        self.order, self.cur, self.up_at, self.unplug_at = list(order), None, 0.0, None

    def env(self):
        e = super().env()
        e.say = self.say
        return e

    def say(self, m):
        self.said.append(m)
        if "Unplug it" in m or "already written" in m:
            self.unplug_at = self.t + 20

    def ports(self, t, w):
        if self.unplug_at is not None and t >= self.unplug_at:
            self.cur, self.unplug_at = None, None
        if self.cur is None and self.order:
            held, delay = self.order.pop(0)
            self.cur, self.up_at = held, t + delay
        if self.cur is None or t < self.up_at:
            return []
        return restarting(5)(t, w)

    def held(self, backup):
        return None if self.cur == "?" else self.cur


def each(w, **kw):
    return rw.program_each(w.env(), {"A": "/o/built-A.atd", "B": "/o/built-B.atd"}, CLI, CT, "/b", w.held, **kw)


class ProgramEach(unittest.TestCase):
    def test_writes_both_in_plug_order_with_one_swap(self):
        w = Swap([("B", 0), ("A", 40)])
        done = each(w)
        self.assertEqual(set(done), {"A", "B"})
        self.assertTrue(all(ok for ok, _ in done.values()))
        writes = [a for _, tool, word, a in w.log if word == "write"]
        self.assertEqual([a[1] for a in writes], ["/o/built-B.atd", "/o/built-A.atd"])
        self.assertTrue(any("Unplug it, then plug in radio A" in m for m in w.said), w.said)
        self.assertTrue(any("waiting for radio A" in m for m in w.said), "the wait is visible")

    def test_same_radio_again_is_not_rewritten(self):
        w = Swap([("A", 0), ("A", 10), ("B", 10)])
        done = each(w)
        self.assertEqual(set(done), {"A", "B"})
        writes = [a[1] for _, tool, word, a in w.log if word == "write"]
        self.assertEqual(writes, ["/o/built-A.atd", "/o/built-B.atd"])
        self.assertTrue(any("radio A again" in m for m in w.said))

    def test_unknown_identity_takes_the_first_pending(self):
        w = Swap([("?", 0), ("?", 10)])
        done = each(w)
        self.assertEqual(list(done), ["A", "B"])

    def test_readback_mismatch_stops_before_the_second_radio(self):
        w = Swap([("A", 0), ("B", 10)], readback=["field a = 9"])
        with self.assertRaises(rw.RadioError):
            each(w)
        self.assertEqual(len([1 for _, _, word, _ in w.log if word == "write"]), 1)

    def test_no_radio_within_the_swap_wait_is_an_error(self):
        w = Swap([("A", 0)])
        with self.assertRaises(rw.RadioError) as cm:
            each(w, swap_wait_s=60)
        self.assertIn("done: A", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class CompareVolatile(unittest.TestCase):
    def test_radio_side_selection_changes_are_not_differences(self):
        # Seen on hardware after a correct write: the radio booted into its startup channels and rewrote these.
        built = ["field zone Q&A = 2 members, A Q&A@462.55000/462.55000, B Q&A@462.55000/462.55000",
                 "field setting optional.mem_zone_b=0 (Q&A)", "field setting optional.startup_zone_b=1"]
        back = ["field zone Q&A = 2 members, A Q&A Digi@462.55000/462.55000, B Q&A@462.55000/462.55000",
                "field setting optional.mem_zone_b=1 (APRS)", "field setting optional.startup_zone_b=1"]
        diff, report = rw.compare(built, back)
        self.assertEqual(diff, [], report)

    def test_real_differences_still_fail(self):
        diff, _ = rw.compare(["field zone Q&A = 2 members, A x", "field setting optional.startup_zone_b=1"],
                             ["field zone Q&A = 3 members, A x", "field setting optional.startup_zone_b=0"])
        self.assertEqual(len(diff), 4)


class Identity(unittest.TestCase):
    def test_writing_a_onto_radio_b_is_refused_before_the_write(self):
        w = World(restarting(5))
        with self.assertRaises(rw.RadioError) as cm:
            program(w, identity=lambda backup: "B")
        self.assertIn("holds radio B", str(cm.exception))
        self.assertNotIn((CLI, "write"), w.cmds())

    def test_unknown_or_same_identity_proceeds(self):
        for held in (None, "A"):
            w = World(restarting(5))
            ok, _ = program(w, identity=lambda backup, h=held: h)
            self.assertTrue(ok)

    def test_identity_by_ssid_reads_the_backup(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".atd", delete=False) as f:
            f.write('<Aprs your_call_ssid="9"/>')
        self.assertEqual(rw.identity_by_ssid({"A": 7, "B": 9})(f.name), "B")
        self.assertIsNone(rw.identity_by_ssid({"A": 7, "B": 9})("/nonexistent"))
        os.unlink(f.name)

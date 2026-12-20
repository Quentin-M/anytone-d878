#!/usr/bin/env python3
"""Tests dbg.py against a fake radio on a pseudo terminal. The fake follows the wire format of patch P4 and is written apart from the client."""
import os, pty, select, struct, sys, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbg

RAM, RAM_TOP = 0x20000000, 0x20018000


class FakeRadio(threading.Thread):
    def __init__(self, master):
        super().__init__(daemon=True)
        self.master, self.stop, self.ram, self.calls, self.mute, self.bad_sum = master, False, bytearray(os.urandom(RAM_TOP - RAM)), [], False, False
        self.seen = []

    def read(self, n):
        buf = b""
        while len(buf) < n and not self.stop:
            if select.select([self.master], [], [], 0.05)[0]:
                buf += os.read(self.master, n - len(buf))
        return buf

    def run(self):
        while not self.stop:
            head = self.read(8)
            if len(head) < 8:
                return
            cmd, n, addr = head[0], head[2], struct.unpack_from("<I", head, 4)[0]
            if cmd == 0xD1:
                head += self.read(n)
            elif cmd == 0xD2:
                head += self.read(16)
            self.seen.append(head)
            if self.mute:
                continue
            ok = n >= 1 and RAM <= addr and addr + n <= RAM_TOP
            if cmd == 0xD0:
                if not ok:
                    out = bytes([0xD0, 0, 0, 0])
                else:
                    out = bytes([0xD0, n, 0, 0]) + bytes(self.ram[addr - RAM:addr - RAM + n])
                    out += bytes([(sum(out) + (1 if self.bad_sum else 0)) & 0xFF])
            elif cmd == 0xD1:
                out = bytes([0xD1, 6]) if ok else bytes([0xD1, 0x15])
                if ok:
                    self.ram[addr - RAM:addr - RAM + n] = head[8:8 + n]
            else:
                args = struct.unpack_from("<4I", head, 8)
                self.calls.append((addr, args))
                out = bytes([0xD2, 6, 0, 0]) + struct.pack("<II", (addr + sum(args)) & 0xFFFFFFFF, 0x1234) if 0x08004000 <= addr < 0x080E7640 else bytes([0xD2, 0x15, 0, 0])
            os.write(self.master, out)


class DbgTest(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.radio = FakeRadio(self.master)
        self.radio.start()
        os.environ["RADIO_PORT"] = os.ttyname(self.slave)
        self.link = dbg.Link()

    def tearDown(self):
        self.link.close()
        self.radio.stop = True
        self.radio.join(2)
        os.close(self.slave)
        os.close(self.master)

    def test_peek_small_and_chunked(self):
        self.assertEqual(self.link.peek(RAM + 0x100, 4), bytes(self.radio.ram[0x100:0x104]))
        self.assertEqual(self.link.peek(RAM + 0x200, 600), bytes(self.radio.ram[0x200:0x200 + 600]))
        self.assertEqual([h[2] for h in self.radio.seen[1:]], [240, 240, 120])

    def test_peek_refused(self):
        with self.assertRaises(dbg.Refused):
            self.link.peek(0x40010800, 4)

    def test_peek_bad_checksum_is_an_error(self):
        self.radio.bad_sum = True
        with self.assertRaises(dbg.LinkError):
            self.link.peek(RAM, 8)

    def test_no_answer_is_an_error(self):
        self.radio.mute = True
        with self.assertRaises(dbg.LinkError) as e:
            self.link.xfer(bytes([0xD0, 0x64, 4, 0]) + struct.pack("<I", RAM), timeout=0.2)
        self.assertIn("no answer", str(e.exception))

    def test_poke_and_chunking(self):
        data = bytes(range(100))
        self.link.poke(RAM + 0x300, data)
        self.assertEqual(bytes(self.radio.ram[0x300:0x364]), data)
        self.assertEqual([h[2] for h in self.radio.seen], [56, 44])
        with self.assertRaises(dbg.Refused):
            self.link.poke(0x08004000, b"\0\0\0\0")

    def test_call(self):
        self.assertEqual(self.link.call(0x08004100, 1, 2, 3), ((0x08004100 + 6) & 0xFFFFFFFF, 0x1234))
        self.assertEqual(self.radio.calls, [(0x08004100, (1, 2, 3, 0))])
        with self.assertRaises(dbg.Refused):
            self.link.call(0x20000000)

    def test_key_posts_the_code_then_waits_on_the_ui(self):
        self.link.key(0x0D)
        self.assertEqual(self.radio.ram[0x901], 0x0D)
        self.assertEqual(self.radio.calls, [(dbg.KEY_POST_WAIT, (0, 0, 0, 0))])

    def test_cli_refuses_keys_without_on_air(self):
        self.link.close()
        self.assertEqual(dbg.main(["dbg.py", "key", "0x18"]), 1)
        self.assertEqual(self.radio.seen, [])
        self.link = dbg.Link()

    def test_watch_plan_merges_near_items_and_splits_far_ones(self):
        plan = dbg.plan_reads([("a", 0x20000951, 1), ("b", 0x200001B1, 1), ("c", 0x20000902, 1), ("d", 0x20012778, 1), ("e", 0x2001277A, 2)])
        self.assertEqual([(g[0], g[1], [m[0] for m in g[2]]) for g in plan],
                         [(0x200001B1, 0x200001B2, ["b"]), (0x20000902, 0x20000952, ["c", "a"]), (0x20012778, 0x2001277C, ["d", "e"])])

    def test_cli_dump_writes_the_bytes(self):
        import tempfile
        self.link.close()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.bin")
            self.assertEqual(dbg.main(["dbg.py", "dump", hex(RAM + 0x40), "1000", path]), 0)
            self.assertEqual(open(path, "rb").read(), bytes(self.radio.ram[0x40:0x40 + 1000]))
        self.link = dbg.Link()

    def test_reply_length_is_known_from_the_first_bytes(self):
        self.assertIsNone(dbg.reply_length(0xD0, b"\xd0"))
        self.assertEqual(dbg.reply_length(0xD0, b"\xd0\x00"), 4)
        self.assertEqual(dbg.reply_length(0xD0, b"\xd0\x10"), 21)
        self.assertEqual(dbg.reply_length(0xD1, b""), 2)
        self.assertEqual(dbg.reply_length(0xD2, b"\xd2\x06"), 12)
        self.assertEqual(dbg.reply_length(0xD2, b"\xd2\x15"), 4)


if __name__ == "__main__":
    unittest.main()

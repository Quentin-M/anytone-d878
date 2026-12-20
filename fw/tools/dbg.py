#!/usr/bin/env python3
"""dbg.py   the debug link of the patched firmware (patch P4) over the programming cable: read and write RAM, call functions, press keys.

  dbg.py info
  dbg.py peek ADDR N                 hex dump; ADDR is a number or a name from NAMES
  dbg.py poke ADDR HEXBYTES
  dbg.py dump ADDR N FILE            writes N bytes to FILE (the whole image is 931392 bytes at 0x08004000, about 40 s)
  dbg.py call FN [A0 [A1 [A2 [A3]]]]
  dbg.py key --on-air CODE...        a key can transmit (PTT, PF2 Digi Call Tip, a send screen): only with the antenna on and the owner's go
  dbg.py watch NAME|ADDR:N ...       samples at about 30 Hz and prints every change with the time

The port is $RADIO_PORT, else the one USB serial device (/dev/cu.usb* on macOS, /dev/ttyACM* on Linux). Only the standard library is used."""
import fcntl, glob, os, select, struct, sys, termios, time, tty

KEY_POST_CODE, KEY_POST_WAIT = 0x20000901, 0x08028F50          # F102: write the code, then FUN_08028F50 hands it to the UI task and waits
NAMES = {"screen": (0x20000951, 1), "rf_on": (0x200001B1, 1), "ptt": (0x20000902, 1), "live": (0x20001220, 1), "hold": (0x20001144, 2), "stack": (0x20012778, 1),
         "chip_mode": (0x2001277A, 1), "phase": (0x2001277B, 1), "call_type": (0x2001277C, 1), "data_mode": (0x2000FE50, 1), "digi_sending": (0x20000B89, 1),
         "retries": (0x20000B43, 1), "queue": (0x20000D00, 1), "work_mode": (0x2000FB48, 1), "requested": (0x2000FB49, 1), "main_side": (0x20008160, 1),
         "active_side": (0x20000CB8, 1), "sms_format": (0x200081F7, 1),
         "tone_report": (0x2000F77A, 2), "chip_events": (0x200011C0, 4), "tone_stage": (0x20008232, 4)}


class LinkError(Exception):
    pass


class Refused(LinkError):
    """The radio answered, and the request broke one of its rules (outside flash and RAM, the packet buffer, a poke into flash, a call outside the image)."""


def reply_length(cmd, head):
    """Bytes the reply to this command has, from the bytes received so far; None while that is not known yet."""
    if cmd == 0xD1:
        return 2
    if len(head) < 2:
        return None
    if cmd == 0xD0:
        return 4 if head[1] == 0 else head[1] + 5
    return 12 if head[1] == 6 else 4


class Link:
    def __init__(self, port=None):
        port = port or os.environ.get("RADIO_PORT")
        if not port:
            found = glob.glob("/dev/cu.usb*") + glob.glob("/dev/ttyACM*")
            if len(found) != 1:
                raise LinkError(f"{len(found)} USB serial devices found: set RADIO_PORT")
            port = found[0]
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)      # one program at a time
            tty.setraw(self.fd)
        except OSError as e:
            os.close(self.fd)
            raise LinkError(f"{port}: {e}") from e

    def close(self):
        os.close(self.fd)

    def xfer(self, request, timeout=0.5):
        cmd = request[0]
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, request)
        got, end = b"", time.monotonic() + timeout
        while True:
            need = reply_length(cmd, got)
            if need is not None and len(got) >= need:
                break
            left = end - time.monotonic()
            if left <= 0:
                raise LinkError(f"no answer to {request[:8].hex()} within {timeout} s (got {got.hex() or 'nothing'}): the radio is busy, or the firmware has no debug link")
            if select.select([self.fd], [], [], left)[0]:
                got += os.read(self.fd, 512)
        got = got[:need]
        if got[0] != cmd:
            raise LinkError(f"answer {got.hex()} does not belong to {request[:8].hex()}")
        return got

    def peek(self, addr, n):
        out = b""
        while n:
            k = min(n, 240)
            r = self.xfer(bytes([0xD0, 0x64, k, 0]) + struct.pack("<I", addr))
            if r[1] == 0:
                raise Refused(f"peek {addr:#010x} +{k}")
            if r[1] != k or r[2:4] != b"\0\0" or sum(r[:-1]) & 0xFF != r[-1]:
                raise LinkError(f"bad peek answer {r.hex()}")
            out += r[4:-1]
            addr, n = addr + k, n - k
        return out

    def poke(self, addr, data, timeout=0.5):
        for at in range(0, len(data), 56):
            part = data[at:at + 56]
            r = self.xfer(bytes([0xD1, 0x64, len(part), 0]) + struct.pack("<I", addr + at) + part, timeout)
            if r[1] == 0x15:
                raise Refused(f"poke {addr + at:#010x} +{len(part)}")
            if r[1] != 6:
                raise LinkError(f"bad poke answer {r.hex()}")

    def call(self, fn, *args, timeout=0.5):
        a = list(args) + [0] * (4 - len(args))
        r = self.xfer(bytes([0xD2, 0x64, 0, 0]) + struct.pack("<5I", fn, *a), timeout)
        if r[1] == 0x15:
            raise Refused(f"call {fn:#010x}")
        if r[1] != 6 or r[2:4] != b"\0\0":
            raise LinkError(f"bad call answer {r.hex()}")
        return struct.unpack_from("<II", r, 4)

    def key(self, code):
        """The UI task handles the key before this returns, so the wait is as long as the UI is busy."""
        self.poke(KEY_POST_CODE, bytes([code]))
        self.call(KEY_POST_WAIT, timeout=5.0)


def number(text):
    return NAMES[text][0] if text in NAMES else int(text, 0)


def hexdump(addr, data):
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        print(f"{addr + i:08x}  {row.hex(' '):<47}  {''.join(chr(c) if 32 <= c < 127 else '.' for c in row)}")


def plan_reads(items):
    """Groups (name, addr, size) items into as few peeks as possible: [start, end, [items]], each group at most 240 bytes."""
    groups = []
    for it in sorted(items, key=lambda i: i[1]):
        if groups and it[1] + it[2] - groups[-1][0] <= 240:
            groups[-1][1] = max(groups[-1][1], it[1] + it[2])
            groups[-1][2].append(it)
        else:
            groups.append([it[1], it[1] + it[2], [it]])
    return groups


def watch(link, specs):
    items = []
    for s in specs:
        addr, size = NAMES[s] if s in NAMES else (int(s.split(":")[0], 0), int(s.split(":")[1], 0))
        items.append((s, addr, size))
    groups, last, t0 = plan_reads(items), None, time.monotonic()
    while True:
        now = {}
        for start, end, members in groups:
            blob = link.peek(start, end - start)
            for name, addr, size in members:
                now[name] = int.from_bytes(blob[addr - start:addr - start + size], "little")
        if now != last:
            print(f"{time.monotonic() - t0:8.3f}  " + "  ".join(f"{name}={now[name]:#x}" for name, _, _ in items), flush=True)
            last = now


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    cmd, args = argv[1], argv[2:]
    link = Link()
    try:
        if cmd == "info":
            hook = link.peek(0x08096680, 4)
            print("debug link answers; hook at 0x08096680 starts", hook.hex())
            print({n: link.peek(a, s).hex() for n, (a, s) in NAMES.items() if n in ("screen", "rf_on", "ptt", "live")})
        elif cmd == "peek":
            addr = number(args[0])
            hexdump(addr, link.peek(addr, int(args[1], 0)))
        elif cmd == "dump":
            addr, total, done = number(args[0]), int(args[1], 0), 0
            with open(args[2], "wb") as out:
                while done < total:
                    chunk = link.peek(addr + done, min(240, total - done))
                    out.write(chunk)
                    done += len(chunk)
            print(f"{done} bytes from {addr:#010x} written")
        elif cmd == "poke":
            link.poke(number(args[0]), bytes.fromhex(args[1]))
        elif cmd == "call":
            r0, r1 = link.call(number(args[0]), *[int(a, 0) for a in args[1:]], timeout=5.0)
            print(f"r0={r0:#010x} r1={r1:#010x}")
        elif cmd == "key":
            if args[:1] != ["--on-air"]:
                raise LinkError("a key can transmit: add --on-air once the antenna is on and the owner has said go")
            for code in args[1:]:
                link.key(int(code, 0))
        elif cmd == "watch":
            watch(link, args)
        else:
            print(__doc__)
            return 2
    except (LinkError, IndexError, ValueError, KeyError) as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

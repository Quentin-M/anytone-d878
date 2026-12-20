"""Program one radio from a built codeplug: wait, back up, write, wait out the restart, optional contacts, read back, compare.

Only this module talks to hardware, and only through the injected `Env`: tests pass a fake port watcher and a fake
command runner. `main()` of make_codeplugs.py builds the real Env (`real_env`) and calls `program()` after a good build.

  wait port -> read backup -> write --yes -> restart wait -> [contacts-tool write -> restart wait -> [verify]]
            -> read back -> compare decoded fields with the built file
"""
import glob, os, re, subprocess, sys, tempfile, time
from dataclasses import dataclass
from typing import Callable

PORT_GLOB = "/dev/cu.usbmodem*"
BOOT_WAIT_S = 120        # the radio takes a while to boot after it is switched on
VANISH_WAIT_S = 60       # after a write session the port should drop within this
REAPPEAR_WAIT_S = 120    # then it should be back within this, else the user is asked to power-cycle
POWER_CYCLE_WAIT_S = 300
SETTLE_S = 10
POLL_S = 0.5


class RadioError(Exception):
    pass


@dataclass
class Env:
    ports: Callable[[], list]            # -> serial port paths present now
    run: Callable[[list], tuple]         # argv -> (returncode, output)
    sleep: Callable[[float], None]
    now: Callable[[], float]             # monotonic seconds
    say: Callable[[str], None]
    today: Callable[[], str]             # YYYY-MM-DD, for the backup file name


def real_env():
    def run(cmd):
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    return Env(ports=lambda: sorted(glob.glob(PORT_GLOB)), run=run, sleep=time.sleep, now=time.monotonic,
               say=lambda m: print(m, flush=True), today=lambda: time.strftime("%Y-%m-%d"))


def pick_port(env, explicit=None):
    """The --port value, else the only usbmodem port. Zero or several ports is an error."""
    if explicit:
        return explicit
    found = env.ports()
    if len(found) != 1:
        raise RadioError("expected exactly one %s, found %d%s" % (PORT_GLOB, len(found), ": " + ", ".join(found) if found else ""))
    return found[0]


def _wait(env, until, timeout):
    """Poll `until()` every POLL_S; -> its truthy value, or None after `timeout` seconds."""
    end = env.now() + timeout
    while True:
        v = until()
        if v:
            return v
        if env.now() >= end:
            return None
        env.sleep(POLL_S)


def _present(env, port, explicit):
    """The port path once the radio is attached: the same path, or the only usbmodem port when none was named."""
    found = env.ports()
    if explicit:
        return port if port in found else None
    return found[0] if len(found) == 1 else None


def wait_for_port(env, port, explicit, timeout=BOOT_WAIT_S):
    got = _wait(env, lambda: _present(env, port, explicit), timeout)
    if not got:
        raise RadioError("radio did not show up on %s within %d s" % (port if explicit else PORT_GLOB, timeout))
    return got


def wait_restart(env, port, explicit, radio):
    """The radio restarts after a write session: wait until the port is gone, then back, then settle. -> the port path."""
    gone = _wait(env, lambda: _present(env, port, explicit) is None, VANISH_WAIT_S)
    if not gone:
        env.say("radio %s did not drop off USB within %d s, continuing" % (radio, VANISH_WAIT_S))
    back = _wait(env, lambda: _present(env, port, explicit), REAPPEAR_WAIT_S)
    if not back:
        env.say("power-cycle radio %s" % radio)
        back = _wait(env, lambda: _present(env, port, explicit), POWER_CYCLE_WAIT_S)
        if not back:
            raise RadioError("radio %s did not come back within %d s" % (radio, REAPPEAR_WAIT_S + POWER_CYCLE_WAIT_S))
    env.sleep(SETTLE_S)
    return back


def fields(env, cli, atd):
    """Decoded `field ...` lines of a codeplug (anytone-cli dryrun --fields)."""
    rc, out = env.run([cli, "dryrun", atd, "--fields"])
    if rc not in (0, 1):   # 1 = mismatch after the round trip, the fields are still printed
        raise RadioError("dryrun of %s failed (%d): %s" % (atd, rc, out[-300:]))
    return [l for l in out.splitlines() if l.startswith("field ")]


# The radio rewrites these itself while in use (current zone per VFO, last channel picked in each zone), so a read
# back after the radio booted and applied its startup channels differs there without anything being wrong.
VOLATILE_SETTING = re.compile(r"^field setting optional\.mem_(zone|channel)_[ab]=")
ZONE_SELECTION = re.compile(r", A .*$")


def stable(line):
    if VOLATILE_SETTING.match(line):
        return None
    return ZONE_SELECTION.sub("", line) if line.startswith("field zone ") else line


def compare(built, readback, limit=40):
    """-> ([], 'OK ...') or (differing lines, report). Lines only in one side are printed with < (built) or > (radio).
    Fields the radio changes on its own (see VOLATILE_SETTING, ZONE_SELECTION) are compared without that part."""
    sa = [x for x in map(stable, built) if x is not None]
    sb = [x for x in map(stable, readback) if x is not None]
    a, b = set(sa), set(sb)
    diff = ["< " + l for l in sa if l not in b] + ["> " + l for l in sb if l not in a]
    if not diff:
        return [], "OK: the radio holds the built codeplug (%d decoded fields equal)" % len(sa)
    shown = diff[:limit] + (["... %d more" % (len(diff) - limit)] if len(diff) > limit else [])
    return diff, "DIFFERENT: %d fields differ\n%s" % (len(diff), "\n".join(shown))


SSID = re.compile(r'your_call_ssid="(\d+)"')


def identity_by_ssid(ssids):
    """ssids: {radio: analog APRS SSID of its build}. -> f(atd path) naming the radio whose SSID the file holds, or None."""
    def held(path):
        try:
            m = SSID.search(open(path, encoding="utf-8", errors="replace").read())
        except OSError:
            return None
        found = [r for r, s in ssids.items() if m and int(m.group(1)) == s]
        return found[0] if len(found) == 1 else None
    return held


def backup_path(out_dir, radio, today, exists=os.path.exists):
    base = os.path.join(out_dir, "backup-%s-%s" % (today, radio))
    path, n = base + ".atd", 2
    while exists(path):
        path, n = "%s-%d.atd" % (base, n), n + 1
    return path


class WrongRadio(RadioError):
    """The connected radio holds the codeplug of a radio that is not a target."""
    def __init__(self, held, msg):
        super().__init__(msg)
        self.held = held


def program(env, radio, atd, cli, contacts_tool, backup_dir, port=None, with_contacts=False, verify_contacts=False, tmp_dir=None,
            identity=None):
    """Sequence described in the module docstring. -> (ok, report). Raises RadioError when a step fails."""
    _, ok, report = _program(env, {radio: atd}, cli, contacts_tool, backup_dir, port, with_contacts, verify_contacts, tmp_dir,
                             identity)
    return ok, report


def _program(env, targets, cli, contacts_tool, backup_dir, port, with_contacts, verify_contacts, tmp_dir, identity):
    """targets: {radio: atd}. The backup's identity picks the target; an unknown identity takes the first.
    -> (radio, ok, report)."""
    explicit = port
    port = pick_port(env, explicit)
    env.say("1/6 waiting for the radio on %s" % port)
    port = wait_for_port(env, port, explicit)
    backup = backup_path(backup_dir, "".join(targets), env.today())
    env.say("2/6 backing up the radio to %s" % backup)
    rc, out = env.run([cli, "read", port, backup])
    if rc:
        raise RadioError("backup read failed (%d): %s" % (rc, out[-300:]))
    held = identity(backup) if identity else None
    radio = held if held in targets else next(iter(targets))
    if held and held != radio:
        # Both radios look alike; refuse to give a radio the other one's identity.
        raise WrongRadio(held, "the connected radio holds radio %s's codeplug, not %s; plug in radio %s or pass "
                         "--write %s (backup: %s)" % (held, radio, radio, held, backup))
    atd = targets[radio]
    env.say("   this is radio %s" % radio)
    # Every PC session, a read included, ends with the radio restarting off USB.
    port = wait_restart(env, port, explicit, radio)
    env.say("3/6 writing %s" % atd)
    rc, out = env.run([cli, "write", port, atd, "--yes"])
    if rc:
        raise RadioError("write failed (%d), the backup is %s: %s" % (rc, backup, out[-300:]))
    env.say("4/6 radio restarts")
    port = wait_restart(env, port, explicit, radio)
    if with_contacts:
        env.say("5/6 writing contacts")
        rc, out = env.run([contacts_tool, "write", port, atd])
        # contacts-tool exits 0 even when it cannot connect, so the output decides.
        if rc or "write finished" not in out:
            raise RadioError("contacts write failed (%d): %s" % (rc, out[-300:]))
        port = wait_restart(env, port, explicit, radio)
        if verify_contacts:
            rc, out = env.run([contacts_tool, "verify", port, atd])
            if rc or "mismatching 0" not in out:
                raise RadioError("contacts verify failed (%d): %s" % (rc, out[-300:]))
            env.say("contacts verified")
            port = wait_restart(env, port, explicit, radio)
    else:
        env.say("5/6 contacts skipped (no --with-contacts)")
    env.say("6/6 reading back")
    with tempfile.TemporaryDirectory(dir=tmp_dir) as tmp:
        back = os.path.join(tmp, "readback-%s.atd" % radio)
        rc, out = env.run([cli, "read", port, back])
        if rc:
            raise RadioError("read back failed (%d): %s" % (rc, out[-300:]))
        diff, report = compare(fields(env, cli, atd), fields(env, cli, back))
    return radio, not diff, report


def _wait_shown(env, until, what, timeout, every=15):
    """_wait that prints `what` with the elapsed time every `every` seconds. -> until's value or None."""
    start = env.now()
    shown = [start]
    def check():
        v = until()
        if not v and env.now() - shown[0] >= every:
            shown[0] = env.now()
            env.say("   %s ... %d s" % (what, env.now() - start))
        return v
    return _wait(env, check, timeout)


def program_each(env, targets, cli, contacts_tool, backup_dir, identity, port=None, with_contacts=False,
                 verify_contacts=False, tmp_dir=None, swap_wait_s=1800):
    """Program every radio of targets ({radio: atd}) on one USB cable, in the order they are plugged in.
    -> {radio: (ok, report)}. A radio that is already done is refused and the swap prompt repeats."""
    pending, done = dict(targets), {}
    explicit = port
    present = lambda: _present(env, port, explicit)
    while pending:
        names = " or ".join(pending)
        if not present():
            env.say(">> plug in radio %s and switch it on" % names)
            if not _wait_shown(env, present, "waiting for radio %s" % names, swap_wait_s):
                raise RadioError("no radio showed up within %d s; done: %s" % (swap_wait_s, ", ".join(done) or "none"))
        try:
            radio, ok, report = _program(env, pending, cli, contacts_tool, backup_dir, port, with_contacts,
                                         verify_contacts, tmp_dir, identity)
        except WrongRadio as e:
            if e.held not in done:
                raise
            env.say(">> that is radio %s again, already written" % e.held)
            radio = e.held
        else:
            done[radio] = (ok, report)
            del pending[radio]
            env.say("radio %s: %s" % (radio, report.splitlines()[0] if report else "no report"))
            if not ok:
                raise RadioError("radio %s read back differs from its build:\n%s" % (radio, report))
        # The last session restarts the radio; let it drop and come back before asking for the swap.
        _wait(env, lambda: present() is None, VANISH_WAIT_S)
        _wait(env, present, REAPPEAR_WAIT_S)
        if pending:
            env.say(">> radio %s done. Unplug it, then plug in radio %s" % (radio, " or ".join(pending)))
            if not _wait_shown(env, lambda: present() is None, "waiting for radio %s to be unplugged" % radio, swap_wait_s):
                raise RadioError("radio %s was not unplugged within %d s" % (radio, swap_wait_s))
    return done

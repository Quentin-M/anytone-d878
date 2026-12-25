"""Holds one raw RepeaterBook response in memory, and deletes it by exiting.

This exists to satisfy both halves of RepeaterBook's approval of this app (id 173): "Cache raw responses locally for
up to 24 hours, then delete them." A later build finds the response here and makes no request. A file would stay on
disk until something removed it, which a tool that may never run again cannot promise. This process takes its data
with it when it ends: at the deadline, at reboot, or when killed.

Run as a script it is the keeper, a detached process that serves one Unix socket until the deadline.
"""
import os, socket, stat, subprocess, sys, time

DIR = "/tmp/anytone-repeaterbook-%d" % os.getuid()   # fixed: TMPDIR differs between shells, socket paths must be short
TTL_S = 24 * 3600 - 120   # under the limit by more than one poll
POLL_S, TIMEOUT_S = 60, 10
KEEPERS = []   # the Popen of each keeper this process started; they outlive it


def private():
    """Is DIR a directory that only this user can open?"""
    try:
        os.makedirs(DIR, 0o700, exist_ok=True)
        s = os.lstat(DIR)
    except OSError:
        return False
    return stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077


def get(name, limit):
    """-> the held bytes (at most `limit`), or None."""
    if not private():
        return None
    body = bytearray()
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(TIMEOUT_S)
            s.connect(os.path.join(DIR, name))
            while len(body) < limit and (chunk := s.recv(65536)):
                body += chunk
    except OSError:
        return None
    return bytes(body[:limit]) or None


def identity(path):
    s = os.stat(path)
    return "%d:%d" % (s.st_ino, s.st_ctime_ns)


def hold(name, body):
    """Start the keeper of `body`. -> False when it cannot be kept."""
    if not private():
        return False
    path = os.path.join(DIR, name)
    try:
        if os.path.lexists(path):
            os.unlink(path)
        with socket.socket(socket.AF_UNIX) as s:
            s.bind(path)
            s.listen()
            args = [str(s.fileno()), path, identity(path), str(time.time()), str(TTL_S), str(POLL_S)]
            keeper = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__), *args], stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, pass_fds=[s.fileno()],
                                      start_new_session=True, env={}, cwd="/")   # env: the token stays out of the keeper
        KEEPERS.append(keeper)
        keeper.stdin.write(body)
        keeper.stdin.close()
    except OSError:
        return False
    return True


def serve(fd, path, mine, born, ttl, poll):
    body = sys.stdin.buffer.read()

    def current():
        try:
            return identity(path) == mine
        except OSError:
            return False

    def live():   # wall clock, so time spent asleep counts
        return born <= time.time() < born + ttl and current()

    with socket.socket(fileno=fd) as s:
        s.settimeout(poll)
        while live():
            try:
                client, _ = s.accept()
                with client:
                    if live():
                        client.settimeout(TIMEOUT_S)
                        client.sendall(body)
            except OSError:
                continue
    if current():
        os.unlink(path)


if __name__ == "__main__":
    fd, path, mine, born, ttl, poll = sys.argv[1:]
    serve(int(fd), path, mine, float(born), float(ttl), float(poll))

#!/usr/bin/env python3
"""par.py stock|IMAGE SCENARIO|SUITE...   runs the scenarios in parallel (4 workers, one Ghidra project copy each) and prints the logs in order.

Suites: all (neutral settings, must be green on the patched image), real (a real codeplug's settings, needs work/settings.bin, must be green),
slow (the baseband chip takes 100 ms to change its mode, must be green; JAVA_TOOL_OPTIONS=-Dlag=30 makes it 300 ms),
red (must be red on the stock image: what the patch adds), same (where stock has a bug of its own, the patched image must show the same behaviour:
the Sub PTT flag left set by a release under a message, the Digi Call Tip result dropped while the backlight is off), sameref (the same two
behaviours on a stock channel type, run on the stock image: they must pass there too).Exit code 1 as soon as one check failed."""
import concurrent.futures as cf, os, queue, shutil, signal, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKERS = int(os.environ.get("WORKERS", 4))
SUITES = {
    "all": """sms calltip pf2 gps mix mixdigital formats noconfirm long stranger ptt pttsend voice strict_voice harsh_voice beaconvoice harsh_beaconvoice
              sweep race delivery retry busy cross monitor digimon silent hop dualsend0 dualsend1 dualsend2 dualsend3 dualrecv0 dualrecv1 dualrecv2 dualrecv3
              cutsms cutgps cuttip cutvoice beaconwait chip deaf msgsub dark soak1 soak2 soak3 soak4 wild1 wild2 wild3 wild4
              usbpeek usbrefuse usbpoke usbcall usbtx usbpass usbfuzz r13 r13keys r14 r15 r16 r17 r18 r19 r22""".split(),
    "real": """real_sms real_calltip real_pf2 real_gps real_mix real_mixdigital real_formats real_noconfirm real_long real_stranger real_ptt real_pttsend real_voice
               real_strict_voice real_harsh_voice real_beaconvoice real_harsh_beaconvoice real_sweep real_race real_delivery real_retry real_busy real_cross real_monitor
               real_digimon real_notone real_keys real_subptt real_mainswitch real_dualsend0 real_dualsend1 real_dualsend2 real_dualsend3 real_beaconwait real_soak1 real_soak3 real_wild1 real_wild2""".split(),
    "slow": """slow_sms slow_calltip slow_pf2 slow_gps slow_mix slow_mixdigital slow_ptt slow_pttsend slow_voice slow_race slow_delivery slow_cross slow_dualsend1 slow_dualrecv1
               slow_soak1 slow_soak3 slow_wild1 real_slow_mix real_slow_voice real_slow_pttsend real_slow_soak1""".split(),
    "red": "sms calltip pf2 mix busy pttsend usbpeek usbrefuse usbpoke usbcall usbtx usbfuzz r13 r13keys r14 r15 r16 r17 r18 r19 r22".split(),
    "same": "msgsub dark usbpass".split(),
    "sameref": "msgsubref darkref usbpass".split(),
}
scenarios = [s for a in sys.argv[2:] for s in SUITES.get(a, [a])]
free = queue.Queue()
for i in range(1, WORKERS + 1):
    copy = f"work/ghidra-{i}"
    if not os.path.isdir(f"{ROOT}/{copy}"):
        shutil.copytree(f"{ROOT}/work/ghidra", f"{ROOT}/{copy}", ignore=shutil.ignore_patterns("*.lock*"))
    free.put(copy)


TIMEOUT = int(os.environ.get("TIMEOUT", 3600))   # seconds of wall clock per scenario; a scenario that spins without sleeping is killed


def run(scenario):
    project = free.get()
    try:
        p = subprocess.Popen([ROOT + "/bench/run.sh", sys.argv[1], scenario], env={**os.environ, "GHIDRA_PROJECT": project},
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        try:
            return scenario, p.communicate(timeout=TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            return scenario, p.communicate()[0] + f"\nTIMEOUT: {scenario} ran {TIMEOUT} s without a result"
    finally:
        free.put(project)


ok = bad = 0
with cf.ThreadPoolExecutor(WORKERS) as ex:
    for s, out in ex.map(run, scenarios):
        res = [l for l in out.splitlines() if l.startswith("RESULT")]
        if res:
            print("\n".join(l for l in out.splitlines() if not l.startswith("RESULT")), flush=True)
            ok += int(res[-1].split("pass=")[1].split()[0]); bad += int(res[-1].split("fail=")[1].split()[0])
        else:
            print(f"NO RESULT {s}\n{out[-1500:]}", flush=True); bad += 1
print(f"TOTAL {sys.argv[1]}: pass={ok} fail={bad}")
sys.exit(bad > 0)

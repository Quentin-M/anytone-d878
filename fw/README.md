# AT-D878UVII PLUS FW 4.00: one A+D channel for Ana voice and every Digi message

A 680-byte patch for the stock V4.00 firmware. With it, one A+D TX A channel on one VFO sends and
receives Ana voice, Digi SMS, Digi GPS and Digi Call Tip. The repository also holds the simulator that
tests the patch and the facts it rests on.

**Status: passes in the simulator; flashed on one radio (2026-12-16), where the Digi SMS, PTT and Digi Call Tip checks
pass. The checks that need two radios wait for the second one.** The simulator runs the real firmware code of two
radios against each other. The baseband chip, the RF chip and the air are models. The patched image went into the radio
with `anytone-cli firmware` (`cps/`) in about 50 s, every block acknowledged, the codeplug untouched. Then
the Digi SMS menu sent instead of showing "Form Error!", PTT during the send went out as Ana voice, and PF2 sent a Digi
Call Tip. The list of checks and their results is in `docs/PATCH_DESIGN.md`.

## What it solves

Stock 4.00 cannot do everything on one channel. On an A+D TX A channel with APRS RX on, every Digi frame
goes to the GPS parser, so a Digi SMS never reaches the inbox. Digi SMS and Digi Call Tip cannot be sent
from it at all. A radio that does all of it needs two channels on two VFOs and hops between them, and
while it listens on one it misses the other: about 1 Digi GPS beacon in 4 is caught.

    stock                                        patched
    ─────────────────────────────────────        ─────────────────────────────────────
    VFO A  A+D TX A: Ana voice, Digi GPS         VFO A  A+D TX A: Ana voice, Digi GPS,
    VFO B  D-Digital: Digi SMS, Digi Call Tip           Digi SMS, Digi Call Tip
           hop A ◀─▶ B, beacons are missed       VFO B  free, and still works when on

| On one A+D TX A channel | Stock 4.00 | Patched |
|---|---|---|
| Ana voice, send and receive | ✓ | ✓ |
| Digi GPS, send (on its report channel) | ✓ | ✓ |
| Digi GPS, receive | ✓ with APRS RX on | ✓ |
| Digi SMS, send | ✗ "Form Error!" | ✓ |
| Digi SMS, receive | ✗ never shown while APRS RX is on | ✓ |
| Digi Call Tip, send and receive | ✗ | ✓ |
| All of it without changing channel | ✗ | ✓ |

## What the patch does

Eleven hooks in one unused block of flash. Each one acts on A+D TX A only and falls through to the stock
code on every other channel type, except the receive router, which also fixes Digi SMS on D-Digital
channels with APRS RX on.

1. **Receive:** the data header tells Digi GPS, Digi SMS and Digi Call Tip apart, so each goes to its own
   handler: GPS parser, inbox with acknowledgement, ring.
2. **Send:** Digi SMS and Digi Call Tip go out as Digi bursts from the A+D TX A channel, the way the
   radio already sends a Digi GPS beacon from it, then the radio is back to Ana.
3. **PTT:** always Ana voice, and it wins. A Digi burst on air finishes first (at most 3 s), then the radio
   confirms Ana mode with the baseband chip before the RF opens.
4. **Listening:** Ana voice heard during a Digi hold opens the speaker at once.

The channel needs a codeplug that points its Digi GPS report at a D-Digital channel on the same
frequency. `docs/PATCH_DESIGN.md` lists every setting, every hook with its address, and the plan for
flashing and checking one radio, then two.

## Proof

- The suites `all` (276 checks), `real` (229, the settings of a real codeplug) and `slow` (148, a baseband chip that needs
  100 ms per mode change) pass on the patched image. The six `red` scenarios fail on stock: that is what the patch adds.
- Random use with both VFOs on, key presses through the real key handler and lost carrier mid-burst.
- The 28 regression cases on the other channel types match stock, except the four that now work.
- The baseband chip and the RF chip get the same parameters on A+D TX A as on a channel where stock sends Digi data.
- Stack depth at every hooked function does not grow.
- On a radio: the Digi SMS menu, PTT during a send and the PF2 Digi Call Tip behave as the simulator says. Stock shows
  "Form Error!" for the first, so the patched code is what runs.

The random runs found four behaviours that belong to stock. Each has a control on the stock image, and the patched image
shows it the same way (`bench/par.py work/fw400_patched.bin same`, `real_dualhop`, `real_beaconwait`); none is caused
by the patch. Two matter for daily use:

- A Digi SMS or Digi Call Tip whose result arrives while the backlight is off never ends. On stock, PTT stays dead
  until Exit is pressed; on an A+D TX A channel the patched PTT ends the send itself. It needs the backlight to go
  out while the send waits for its ack (up to 5 tries, 7.5 s apart).
- A Sub PTT key released while a received Digi SMS is on screen leaves the transmitter on after PTT is released.

Results per build and the other two are in the Proof section of `docs/PATCH_DESIGN.md`.

## Limits

- With VFO B on, the radio listens half the time on each side: about 1 beacon in 4 is caught, as on stock.
- PTT waits for a Digi burst on air: up to 0.7 s for a received SMS, up to 1 s for an own send.
- The Hot Text key still refuses on A+D TX A, as on stock. Send from the SMS menu with Quick Text.
- If the baseband chip stops answering for good, PTT is dead until power-off. Stock does the same.
- Power Save is not modelled. Keep it Off.

## Use

    ./setup.sh ~/Downloads/"D878UVII PLUS V4.00 official release 250815.zip"
    sh patch/build.sh                                        # work/fw400_patched.bin
    bench/run.sh stock sms                                   # red
    bench/run.sh work/fw400_patched.bin sms                  # green
    bench/run.sh work/fw400_patched.bin sms v                # with the full trace
    bench/par.py work/fw400_patched.bin sms gps calltip mix  # several at once
    bench/par.py work/fw400_patched.bin all                  # the whole suite
    python3 tools/kitchen_names.py rename docs/names-uvii.tsv < work/decomp.c > work/decomp-named.c   # names in the decompile

Needs macOS or Linux with clang, Python 3.10+ and Ghidra 12.2 (`GHIDRA_HEADLESS=...` if it is not on
the PATH). `setup.sh` takes about 5 minutes. Flashing uses `anytone-cli firmware` from `cps/`, a serial flasher that does not need Windows.

A scenario named `real_<scenario>` runs with the settings of a real codeplug instead of neutral ones.
Make `work/settings.bin` first (it stays out of git):

    anytone-cli dryrun my.atd --dump work/radio.img          # anytone-cli from cps/
    python3 bench/extract_settings.py work/radio.img "Channel name"

## Layout

    docs/PATCH_DESIGN.md      what to build, where each hook goes, how to prove it, how to flash
    docs/FIRMWARE_FACTS.md    what the firmware does, with addresses
    patch/                    the patch (Thumb-2), its linker and checks, the byte table
    bench/                    the simulator: two radios, real firmware code, 69 scenarios
    tools/                    analysis and Ghidra scripts: decompile, find callers, disassemble
    docs/names-uvii.tsv       844 function names of the anytone878_kitchen project (MIT) on our image;
                              tools/kitchen_names.py makes it and renames a decompile with it
    firmware/  work/          not in git: the vendor's image and everything derived from it

## Words

**Ana** is FM voice, **Digi** is DMR. **A+D TX A** is the channel type that listens to both and transmits
Ana. **Digi Call Tip** rings the other radio. **Digi GPS** is AnyTone's Digi APRS position. **Monitor**
and **Digital Monitor** are the radio's own PF key functions.

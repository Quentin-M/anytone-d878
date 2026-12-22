# One A+D TX A channel for everything: patch design

AT-D878UVII PLUS, firmware 4.00. Written for an agent that has only this repository.

## Verdict

Both limits are firmware choices, and the hardware supports the fix. One A+D TX A channel on a single
VFO can send and receive Ana voice, Digi SMS, Digi GPS and Digi Call Tip. The patch is written and runs
in the simulator. **It is flashed on one radio, where the one-radio checks pass; the two-radio checks are open.**

| Question | Answer | Mark |
|---|---|---|
| Can the radio tell Digi SMS from Digi GPS early enough? | Yes. The data header comes first and its SAP field names the kind (F55). | seen, emulated |
| Can it switch to Digi for one SMS or Digi Call Tip, as it does for Digi GPS? | Yes. The RF chip gets the same register writes as on a D-Digital channel (F67). | emulated |
| Is allowing the send enough (patching only `FUN_0808521a`)? | No. The burst would go out as Ana, and received texts would still be lost (F45, F62). | seen, emulated |
| Does it survive VFO B being on? | Yes. Hopping is unchanged: about 1 in 4 Digi GPS beacons is caught, as on stock. | emulated |

**Seen** = read in the image. **Emulated** = the real code ran in `bench/`. **Inferred**, **unknown** = as
they say. F numbers refer to `FIRMWARE_FACTS.md`.

## Work plan for the implementing agent

Do the steps in order. Stop and report when a check fails; never adjust a test to make it pass.

| Step | Do | Check |
|---|---|---|
| 1 | `./setup.sh <vendor zip>`, 5 minutes | `firmware/fw400.bin: OK`, about 3130 functions |
| 2 | `sh patch/build.sh` | `96 changes`, patched sha256 `0503fc8df687e4601cf47afe7afc7d468dbbf2d5e6e9817b5c0b3e920cde49dd`, `suspicious: 0` |
| 3 | `bench/par.py stock red`, then `bench/par.py stock sameref` | `red` fails: this is what the patch adds. `sameref` passes: this is what stock does by itself |
| 4 | `bench/par.py work/fw400_patched.bin all`, then the same with `slow` (the baseband chip needs 100 ms per mode change) and `same` | `fail=0` |
| 5 | `bench/par.py work/fw400_patched.bin real` (needs `work/settings.bin`) | `fail=0` |
| 6 | `bench/run.sh <image> regress` on both images, then `bench/compare_log.py` | only the `g` cases of types 1 and 3 differ: Digi SMS now works with APRS RX on |
| 7 | `python3 patch/package.py` | every changed byte is in `patch/table.json` |
| 8 | Codeplug changes (below) | **owner's go needed** |
| 9 | Flash one radio with `anytone-cli firmware`, then the one-radio checks | flashed on radio A on 2026-12-16; the one-radio checks are open |
| 10 | Flash the second radio, then the two-radio checks | **owner's go needed** |

## Why stock fails

```
 Digi SMS arrives on an A+D TX A channel with APRS RX on

 ╭────────────────╮
 │ data header    │   SAP 4 = SMS, SAP 3 = GPS
 ╰───────┬────────╯
         ▼
 ╭────────────────╮
 │ frame parser   │ ✗ ¹
 ╰───────┬────────╯
         ▼
 ╭────────────────╮
 │ ack is sent    │ ✗ ²
 ╰───────┬────────╯
         ▼
 ╭────────────────╮
 │ app layer      │ ✗ ³
 ╰────────────────╯
```

1. One data mode per channel. APRS RX selects mode 3, so every data frame is unpacked as GPS (F20 to F24).
2. Loading the ack clears the live state, so the radio closes the burst with an Ana tail (F62, F66).
3. The app layer then asks "is the radio live Digi?", hears no, and drops the text (F45, F62).

Sending fails earlier: `FUN_0808521a` refuses any main channel that is not D-Digital or D+A TX D (F27).

## The hooks

All code sits in one unused block, `0x080963D8` to at most `0x0809696E` (F85). Stock calls are redirected by
rewriting single `BL` instructions. No RAM is added. `patch/patch.s` is the source. Every hook tests the
channel type first and jumps to the stock function for any type other than A+D TX A, except `rx_route` and `debug_step`.

| Hook | At | Rule |
|---|---|---|
| `digi_send_allowed` | `0x08042C58` | Allow a Digi send, unless Ana voice is being heard on the main side. |
| `hotkey_ready` | `0x08042C8E` | The Digi Call Tip hot key asks "live Digi?" before sending. Answer yes. |
| `tx_start` | `0x08042CA4` | Before a transmission of type 4, 0x23, 0x15, 0x16, 0x19 or 0x1A set live = 2 (`FUN_080888ae`), so the RF opens as Digi. Type 7, the second SMS ack, is skipped while PTT is down or the RF is on. |
| `retry_due` | `0x08042CE4` | While Ana voice is heard, use up a retry without transmitting. The last try stays with stock. |
| `burst_is_digi` | `0x08042D20` | Close a Digi burst without an Ana tail. After type 7 or 0x17 listen for Ana again after 0.2 s, not 3 s. |
| `msg_is_digi` | `0x08042D3C` | A message of type 4 or higher, except 0x13, is Digi, whatever the live state says. |
| `rx_route` | `0x08042D5E` | Pick the data mode from each header: SMS gets the mode of the SMS Format, GPS gets mode 3 if APRS RX is on. Leave it alone while an own send is pending or the report channel is active. |
| `ptt_first` | `0x08042DC4` | PTT wins over an own pending Digi send: let the burst finish (3 s at most), then cancel as the Exit key does. |
| `ptt_voice` | `0x08042E18` | PTT is always Ana. Let a Digi data burst on air finish (3 s at most), then have the baseband chip confirm mixed mode (`0x2001277a` = 0x10) before the RF opens; the stock wait gives up after 10 s. The live state alone is not enough: cancelling a send leaves it at 0 with the chip still in Digi. |
| `ana_carrier` | `0x08042E76` | 0.36 s of carrier without Digi sync is Ana voice: open the speaker now, also during a Digi hold. |
| `rx_live` | `0x08042E92` | A burst that begins while PTT is down must not turn the transmission to Digi. |
| `paint_menu_jump` | `0x08096768` | R14: the stock menu paint, then the typed item number at the top left. |
| `pf_long_release` | `0x08097190` | R15: the release after a PF long press ends Monitor or Sub PTT, then the stock step runs. |
| `r13_build_options` | `0x08094ADC` | R13: option list of a digit row on the key settings page. |
| `r13_commit` | `0x08094B24` | R13: stores the chosen function of a digit row. |
| `r16_gate` | `0x0809BAB8` | R16: the Cdt Scan key asks for the channel's decode tone mode; the answer is always "set", so any analog channel can be decoded. |
| `r16_start` | `0x0809AB6C` | R16: starts the tone decoder (scan state 3) on an analog channel, from the Cdt Scan key and from Scan > Cdt Scan. |
| `r16_tick` | `0x08097418` | R16: the state-3 step: arms the chip's blind CTCSS or DCS detector, stores the reported tone in the channel, and walks a repeater from its output to its input. |
| `r19_lower_area` | `0x08015734` | R19: the two lower lines of single-VFO standby: when the stock code would only clear them, they show the channel frequency (RX and TX for a repeater) and its tone. |
| `r17_ui_key` | `0x08096304` | R17: the UI task's key handler call; answers the zone and group list / talk group steps of New Chan with Select and tunes the saved channel. |
| `r18_roam_filter` | `0x0809AA5C` | R18, R21: Exit, a knob turn or a held Up/Down stops a running roam through the stock cancel path; Exit or a knob turn cancels a Digi call or message that is going out; every other key goes to the R13 filter. |
| `r13_scan` | `0x08095840` | R13: the keypad task; posts a held-back digit at the release. |
| `r13_key_post` | `0x08095800` | R13: holds a digit back at the press when it has a long function. |
| `r22_contact_row` | `0x08006C48` | R22: the contact options read Select, View, Edit, Del, so OK OK on a contact puts it on the channel; the row chosen is stored as the stock row (0 → 2, 1 → 0, 2 → 1) for the stock handlers. The option lists themselves are reordered in place. |
| `debug_step` | `0x080967E8` | The USB task's call to the PC link step. A packet with `D0`, `D1` or `D2` first and `'d'` second is a debug request (below); every other packet goes to the stock step. |

`rx_route` also acts on D-Digital and D+A TX D, so those channels receive Digi SMS with APRS RX on too.

Rules for any change: hooks follow the ARM calling convention and may clobber only r0 to r3; they run
inside stock locks, so they take none; only `ptt_first` and `ptt_voice` may sleep. `debug_step` runs in the USB task outside any lock, and a call through it may block that task. Rebuild, run
`python3 patch/doc_table.py`, then repeat steps 2 to 7.

## The debug link

The stock firmware has no way to look into a running radio. Patch P4 adds one on the programming cable, always on, so a
computer can run the radio checks: read memory, write RAM, call a firmware function, press keys. The idea and the packet
format come from the anytone878_kitchen project (MIT), which built it for the D878UV; the code is ours.

    USB packet in the buffer 0x2000D6E4
             │
             ▼
    ╭──────────────────╮
    │ debug_step       │ ─ D0, D1, D2 + 'd' ─▶ reply
    ╰────────┬─────────╯
             ▼   any other packet
    ╭──────────────────╮
    │ stock USB step   │   does nothing while the radio transmits
    ╰──────────────────╯

| Request | Packet, little-endian | Reply | Rules |
|---|---|---|---|
| peek | `D0 'd' n 00 addr32` | `D0 n 00 00 data[n] sum8` | n 1-255. Flash or RAM, never the packet buffer. `sum8` is the low byte of the reply bytes before it. |
| poke | `D1 'd' n 00 addr32 data[n]` | `D1 06` | n 1-56, the packet is exactly 8 + n bytes. RAM only, never the packet buffer. 4 bytes at a 4-aligned address go in one store, 2 bytes at a 2-aligned address too. |
| call | `D2 'd' 00 00 fn32 a0 a1 a2 a3` | `D2 06 00 00 r0 r1` | The packet is 24 bytes and fn lies inside the image. The callee runs in the USB task. |

A request that breaks a rule gets `D0 00 00 00`, `D1 15` or `D2 15 00 00` and changes nothing. A key press is a poke of
the key code to `0x20000901` and a call of `FUN_08028F50` (F102); the call returns once the UI task has handled the key
and has no timeout. Every key can transmit (PTT, PF2, a send screen), so `tools/dbg.py` asks for `--on-air` first.

- It answers during TX. The stock step does nothing then, and `debug_step` runs before it (F106, F112).
- Every other packet reaches the stock step unchanged, so the CPS and the updater work as before.
- Idle cost: one halfword read each time the USB task runs.
- A cable on the radio is not neutral: every USB interrupt resets the timer of the dual-watch signal check (F111), so
  dual-watch and VFO B timing seen with the cable on may differ from the radio alone.
- A bug in `debug_step` would show on the first USB packet of any kind. Update mode is separate (PTT + PF3), so the way
  back is to flash `work/package/stock`.
- Proof: the scenarios `usbpeek usbrefuse usbpoke usbcall usbtx usbpass usbfuzz` check every case and 4000 random packets
  against a spec written apart from the patch. All pass on the patched image; on stock all but `usbpass` fail.
  `tools/test_dbg.py` tests the client against a fake radio.
- Use: `python3 tools/dbg.py info`, `peek ADDR N`, `poke ADDR HEX`, `call FN [A0..A3]`, `key --on-air CODE...`, `watch NAME...`.

## Change table

Code blocks: 29 changes: `0x08042C58` (680 bytes), `0x080965F4` (500 bytes), `0x08097190` (100 bytes), `0x080963D8` (538 bytes), `0x08094ABC` (324 bytes), `0x08095800` (252 bytes), `0x0809AA5C` (116 bytes), `0x08096304` (168 bytes), `0x08006B78` (208 bytes), `0x08096BD4` (66 bytes), `0x0809AAD4` (152 bytes), `0x08097574` (276 bytes), `0x08015718` (296 bytes), `0x0809BAB8` (84 bytes), `0x08096A30` (156 bytes), `0x08096234` (76 bytes), `0x0805AC44` (68 bytes), `0x08097418` (200 bytes), `0x0809AB6C` (84 bytes), `0x080967E8` (368 bytes), `0x08006C48` (24 bytes), `0x080A5E70` (8 bytes), `0x080A5E78` (8 bytes), `0x080AEB40` (4 bytes), `0x080A2BA0` (16 bytes), `0x080A2BB0` (16 bytes), `0x080A2BD0` (12 bytes), `0x080A2BDC` (12 bytes), `0x0804CB00` (4 bytes). Redirected calls, 67 of them, from `patch/table.json`:

| At | New target | Was | Old bytes | New bytes |
|---|---|---|---|---|
| `0x0804D15C` | `digi_send_allowed` | `FUN_0808521a` | `38f05df8` | `f5f77cfd` |
| `0x0805455C` | `digi_send_allowed` | `FUN_0808521a` | `30f05dfe` | `eef77cfb` |
| `0x08054C92` | `digi_send_allowed` | `FUN_0808521a` | `30f0c2fa` | `edf7e1ff` |
| `0x08054D20` | `digi_send_allowed` | `FUN_0808521a` | `30f07bfa` | `edf79aff` |
| `0x08054EBA` | `digi_send_allowed` | `FUN_0808521a` | `30f0aef9` | `edf7cdfe` |
| `0x08057010` | `digi_send_allowed` | `FUN_0808521a` | `2ef003f9` | `ebf722fe` |
| `0x08057098` | `digi_send_allowed` | `FUN_0808521a` | `2ef0bff8` | `ebf7defd` |
| `0x08058030` | `digi_send_allowed` | `FUN_0808521a` | `2df0f3f8` | `eaf712fe` |
| `0x080580BC` | `digi_send_allowed` | `FUN_0808521a` | `2df0adf8` | `eaf7ccfd` |
| `0x08058840` | `digi_send_allowed` | `FUN_0808521a` | `2cf0ebfc` | `eaf70afa` |
| `0x080588C8` | `digi_send_allowed` | `FUN_0808521a` | `2cf0a7fc` | `eaf7c6f9` |
| `0x080589C4` | `digi_send_allowed` | `FUN_0808521a` | `2cf029fc` | `eaf748f9` |
| `0x08058B7E` | `digi_send_allowed` | `FUN_0808521a` | `2cf04cfb` | `eaf76bf8` |
| `0x08058C06` | `digi_send_allowed` | `FUN_0808521a` | `2cf008fb` | `eaf727f8` |
| `0x08058D06` | `digi_send_allowed` | `FUN_0808521a` | `2cf088fa` | `e9f7a7ff` |
| `0x08058D8E` | `digi_send_allowed` | `FUN_0808521a` | `2cf044fa` | `e9f763ff` |
| `0x08059614` | `digi_send_allowed` | `FUN_0808521a` | `2bf001fe` | `e9f720fb` |
| `0x0805969C` | `digi_send_allowed` | `FUN_0808521a` | `2bf0bdfd` | `e9f7dcfa` |
| `0x0805E580` | `digi_send_allowed` | `FUN_0808521a` | `26f04bfe` | `e4f76afb` |
| `0x0805E5E8` | `hotkey_ready` | `FUN_080828b4` | `24f064f9` | `e4f751fb` |
| `0x0808C8D2` | `tx_start` | `FUN_0808944a` | `fcf7bafd` | `b6f7e7f9` |
| `0x0808A982` | `tx_start` | `FUN_0808944a` | `fef762fd` | `b8f78ff9` |
| `0x08029D30` | `retry_due` | `FUN_08084d30` | `5af0feff` | `18f0d8ff` |
| `0x080675A6` | `msg_is_digi` | `FUN_080828b4` | `1bf085f9` | `dbf7c9fb` |
| `0x080681F8` | `msg_is_digi` | `FUN_080828b4` | `1af05cfb` | `daf7a0fd` |
| `0x08084788` | `burst_is_digi` | `FUN_080828b4` | `fef794f8` | `bef7cafa` |
| `0x080908A6` | `rx_route` | `FUN_0808f02a` | `fef7c0fb` | `b2f75afa` |
| `0x0802AAFA` | `ptt_first` | `FUN_08062958` | `37f02dff` | `18f063f9` |
| `0x0802A366` | `ptt_voice` | `FUN_080828b4` | `58f0a5fa` | `18f057fd` |
| `0x0802A564` | `ptt_voice` | `FUN_080828b4` | `58f0a6f9` | `18f058fc` |
| `0x080848E0` | `ana_carrier` | `FUN_080828b4` | `fdf7e8ff` | `bef7c9fa` |
| `0x0808B64E` | `rx_live` | `FUN_0808b0d4` | `fff741fd` | `b7f720fc` |
| `0x0808B702` | `rx_live` | `FUN_0808b0d4` | `fff7e7fc` | `b7f7c6fb` |
| `0x08065D4C` | `r16_tick` | `FUN_08064984` | `fef71afe` | `31f064fb` |
| `0x08012EE0` | `r16_start` | `FUN_08064042` | `51f0aff8` | `87f044fe` |
| `0x080499A2` | `r16_start` | `FUN_08064042` | `1af04efb` | `51f0e3f8` |
| `0x08012EBE` | `r16_gate` | `FUN_08017286` | `04f0e2f9` | `88f0fbfd` |
| `0x080409F6` | `r19_lower_area` | `FUN_0803d28c` | `fcf749fc` | `d4f79dfe` |
| `0x080124E2` | `r17_ui_key` | `FUN_08010f0a` | `fef712fd` | `83f00fff` |
| `0x08010F5C` | `r18_roam_filter` | `FUN_08010d3c` | `fff7eefe` | `89f07efd` |
| `0x08029CB6` | `r13_scan` | `FUN_0802975e` | `fff752fd` | `6bf0c3fd` |
| `0x08029838` | `r13_key_post` | `FUN_08028f50` | `fff78afb` | `6bf0e2ff` |
| `0x0802988A` | `r13_key_post` | `FUN_08028f50` | `fff761fb` | `6bf0b9ff` |
| `0x080298E2` | `r13_key_post` | `FUN_08028f50` | `fff735fb` | `6bf08dff` |
| `0x0802993A` | `r13_key_post` | `FUN_08028f50` | `fff709fb` | `6bf061ff` |
| `0x08029996` | `r13_key_post` | `FUN_08028f50` | `fff7dbfa` | `6bf033ff` |
| `0x080299E0` | `r13_key_post` | `FUN_08028f50` | `fff7b6fa` | `6bf00eff` |
| `0x08029A10` | `r13_key_post` | `FUN_08028f50` | `fff79efa` | `6bf0f6fe` |
| `0x08029AEC` | `r13_key_post` | `FUN_08028f50` | `fff730fa` | `6bf088fe` |
| `0x08029B2C` | `r13_key_post` | `FUN_08028f50` | `fff710fa` | `6bf068fe` |
| `0x08029B50` | `r13_key_post` | `FUN_08028f50` | `fff7fef9` | `6bf056fe` |
| `0x08029B7C` | `r13_key_post` | `FUN_08028f50` | `fff7e8f9` | `6bf040fe` |
| `0x08029C12` | `r13_key_post` | `FUN_08028f50` | `fff79df9` | `6bf0f5fd` |
| `0x08029C36` | `r13_key_post` | `FUN_08028f50` | `fff78bf9` | `6bf0e3fd` |
| `0x0804251A` | `paint_menu_jump` | `FUN_0803a3d0` | `f7f759ff` | `54f025f9` |
| `0x08010F54` | `pf_long_release` | `FUN_08062958` | `51f000fd` | `86f01cf9` |
| `0x0804E6E0` | `r13_build_options` | `FUN_0804c17c` | `fdf74cfd` | `46f0fcf9` |
| `0x0804E81E` | `r13_build_options` | `FUN_0804c17c` | `fdf7adfc` | `46f05df9` |
| `0x0804E84E` | `r13_build_options` | `FUN_0804c17c` | `fdf795fc` | `46f045f9` |
| `0x0804E8E0` | `r13_build_options` | `FUN_0804c17c` | `fdf74cfc` | `46f0fcf8` |
| `0x0805250E` | `r13_commit` | `FUN_08050898` | `fef7c3f9` | `42f009fb` |
| `0x08052600` | `r13_commit` | `FUN_08050898` | `fef74af9` | `42f090fa` |
| `0x0805270C` | `r13_commit` | `FUN_08050898` | `fef7c4f8` | `42f00afa` |
| `0x08052A0C` | `r13_commit` | `FUN_08050898` | `fdf744ff` | `42f08af8` |
| `0x080559E6` | `r13_commit` | `FUN_08050898` | `faf757ff` | `3ff09df8` |
| `0x08055A78` | `r13_commit` | `FUN_08050898` | `faf70eff` | `3ff054f8` |
| `0x0808140C` | `debug_step` | `FUN_08081162` | `fff7a9fe` | `15f0ecf9` |

## Proof

The simulator runs two radios with the real firmware code. Modelled, not real: the baseband chip, the RF
chip, the air, the keys' electrical side, the display and the external flash. The carrier report delay is set
to 50 ms, the value at which the stock image behaves consistently (F75). The chip reports its events
(frame received, next frame wanted, burst over, carrier) as independent status flags: an event is delivered
once the firmware has cleared the previous event of the same flag, and no flag waits for another.

The RTOS is modelled as far as its locks go (F95). The timer, stack and event tasks run inline while the main
context sleeps. The stack task does not run while the main context holds the chip command lock, as the RTOS
would block it; a holder that needs the blocked task shows as a hang, not as a pass. The four event semaphores
are not counted. The menu helpers press a key first, so the display is lit as it is for a user (F94).

Results of the final run on this build (`patch/build.sh` sha256 `4abbd30c…`):

| Check | Image | Result |
|---|---|---|
| `all`, 52 scenarios, neutral settings | this build | pass 276, fail 0 |
| `real`, 38 scenarios, the real codeplug's settings | this build | pass 229, fail 0 |
| `slow`, 21 scenarios, the baseband chip needs 100 ms per mode change | this build | pass 148, fail 0 |
| `same`, the stock behaviours below, on A+D TX A | this build | pass 6, fail 0 |
| `sameref`, the same behaviours on a stock channel type | stock | pass 4, fail 0 |
| `red`, what the patch adds | stock | all 6 scenarios fail |
| `cutref`, signal lost at every point of a Digi tip and a Digi SMS on D-Digital | stock | pass 2, fail 0 |
| `regress`, 28 cases on the other channel types | stock and this build | 24 identical, 4 differ as intended |
| `real_regs`, RF chip writes | this build | same as on D-Digital, except F67 |
| `tools/stack.py`, stack depth at every hooked function | this build | no increase (static estimate, indirect calls skipped) |
| `patch/build.sh` run twice, `patch/package.py`, `anytone-cli firmware check` | this build | same sha256 both times; 771 bytes differ from stock, all in `patch/table.json`; the patched package holds the tested image |

The 4 cases that differ in `regress` are `11g0`, `13g0`, `31g0` and `33g0`: a Digi SMS now works with APRS RX on.

The random runs (`soak`, `wild`) found four behaviours of the stock firmware. Each has a control on the stock
image, and the patched image behaves the same; none is caused by the patch.

| Behaviour | Cause | Control |
|---|---|---|
| A Digi SMS or Digi Call Tip whose result arrives with the backlight off never ends. On stock PTT is dead until Exit; on A+D TX A the PTT hook ends the send | the result key only wakes the display (F94) | `darkref` on stock, `dark` |
| The transmitter stays on after PTT is released | a Sub PTT release under a received message leaves flag `0x20000903` set (F93) | `msgsubref` on stock, `msgsub` |
| With VFO B on and the real settings the radio stays on the main side for over 90 s after an Ana call | not examined (F96) | `real_dualhop` on both images |
| A beacon due 0.5 s into an Ana call goes out on top of it | the carrier is not noticed yet (F97) | `real_beaconwait` on stock |

`real_wild2` uses the seeds 11, 12, 14 and 15: seed 13 with the real settings runs into the second behaviour.

**Open:** the radio checks below. Every number above is a simulation of the firmware. On the radio only the flash and the boot were seen (Flash and go back).

## Codeplug for the single channel

Field names are those of `anytone-cli` (`cps/` in this repository); in the vendor's CPS the labels are the same as the
setting names.

| Setting | Value | Field | Why |
|---|---|---|---|
| Channel type | A+D TX A | channel `channel_type` 2 | Ana voice and Digi data on one channel |
| APRS RX | On | channel `aprs_rx` | Digi GPS is shown |
| SMS Forbid, DataAck Forbid | Off | channel `sms_forbid`, `data_ack_disable` | Digi SMS is received and acknowledged |
| SMS Confirmation | On | channel `sms_confirmation` (check F41) | the sender learns the result |
| APRS Report Type | Digital, report channel 1 | channel `aprs_report_type` 2, `digital_aprs_report_channel` 0 | timed Digi GPS |
| Digi report channel 1 | a D-Digital channel on the same frequency, color code and slot | `aprs.digital_report_channel_1` | "Current Channel" is refused on A+D TX A (F79) |
| Digi report target | the other radio's DMR ID, Private Call | `aprs.digital_report_tg_1`, `aprs.digital_report_call_type_1` | the beacon reaches the other radio |
| Beacon period | 4 = every 2 min | `aprs.auto_tx_interval` | F47 |
| Fixed Location Beacon | **Off** | `aprs.fixed_location_beacon` 0 | otherwise the radio sends a stored factory point, not its position (F78) |
| Sub Channel (VFO B) | Off for daily use | `optional.sub_channel_mode` 0 | no hopping: every beacon is caught |
| Power Save | Off | `optional.power_save` 0 | the simulator does not cover it |
| PF1, PF2, PF3 | Monitor, Hot Key with Digi Call Tip, Digi Monitor | key settings | unchanged by the patch |

## Flash and go back

Needs the owner's explicit go. One radio at a time, full battery, codeplug backup first. The updater is
`anytone-cli firmware` (`cps/`). It uses Qt's serial port like the rest of `anytone-cli` and has been built only
on macOS. It reads the vendor's `.spi` package; the `.CDD` next to it holds the image.

1. `anytone-cli read <port> backup.atd` saves the codeplug.
2. Hold **PTT + PF3** while switching on. The red LED blinks. The USB id and the port name stay those of normal mode.
3. `anytone-cli firmware probe <port>` asks the radio who it is and writes nothing: `D878UV2`, `V100`.
4. `anytone-cli firmware flash <port> work/package/patched/D878UVII_V4.00_20250725.spi --yes` writes the image.
5. Switch the radio off and on again without keys. The reset with **PTT + PF1** that the vendor asks for is not needed here:
   the patched image has the data layout of stock (seen on radio A: the codeplug read back unchanged), and the reset would
   wipe the codeplug.
6. `anytone-cli read` again, or write the codeplug with the pipeline, to see that the radio answers.

Radio A, 2026-12-16: steps 1 to 6 went through. The patched image went in first, without a stock flash before it: all
29106 blocks and the end of the transfer were acknowledged in about 50 s, the radio came back on its own port, and its
codeplug read back byte for byte as before. A write of the codeplug followed and read back equal (1746 decoded fields).
The radio checks below then showed that the patched code is what runs: stock answers "Form Error!" to a Digi SMS from
this channel type, the patched image sends it.

To go back, flash `work/package/stock` the same way. Nothing in the application can rewrite the program, so update
mode should survive a bad image (F81, inferred). Whether the bootloader checks the image is unknown (F83).

## Radio checks

| One radio (A), 2026-12-16, observed at the radio | Result |
|---|---|
| Starts on the patched image, codeplug written and read back | ✓ |
| Menu > Device Info reads 4.00 | not checked |
| Menu > SMS > Quick Text lists the 11 presets | ✓ |
| Digi SMS from the menu shows `Sending` instead of "Form Error!" (it ends in `Failed` while the second radio is off) | ✓ |
| PTT during `Sending` goes out as Ana voice | ✓ |
| PF2 Digi Call Tip shows `Sending` | ✓ |
| PF1 and PF3 do their jobs; VFO B switches on and off | not checked |

| Two radios, both on the A+D TX A channel | Expect |
|---|---|
| Ana voice both ways, also right after a beacon | heard within about 1 s |
| Digi SMS both ways, 5 each | shown once, sender sees success |
| Digi Call Tip with PF2 both ways | rings, sender sees success |
| 10 minutes of 2 min beacons, VFO B off | every beacon updates the position |
| PTT straight after sending a Digi SMS | voice goes out, at most about 1 s late |
| Digi Call Tip to a radio that is off, then PTT | voice goes out |
| The same with VFO B on | all works, beacons are caught less often |

## Limits that stay

- With VFO B on the radio listens half the time on each side. The patch cannot change that.
- Two radios that send within 0.3 s of each other collide, as on stock.
- PTT waits for a Digi burst on air: up to 0.7 s for a received SMS, up to 1 s for an own send.
- If the baseband chip stops answering for good, PTT is dead until power-off. Stock does the same (F89).
- The Hot Text key still refuses on A+D TX A, as on stock. Use the SMS menu with Quick Text.
- PTT during an own Digi SMS cancels its retries. An SMS sent from the menu stays as a draft.
- If the last ack of a Digi SMS or the reply to a Digi Call Tip is lost, the sender tries again, and the other radio
  shows the text or rings twice.

# AT-D878UVII PLUS FW V4.00: firmware facts

Each fact is marked **seen** (read in the image or a vendor document, with the place cited),
**inferred** (follows from seen facts) or **unknown**. *Emulated* means seen while the real code ran in the simulator
(`bench/`), not on a radio. Addresses are MCU addresses; names like `FUN_0808521a` are Ghidra's.

## Image

| # | Fact | Mark |
|---|---|---|
| F1 | Package: BridgeCom `D878UVII PLUS V4.00 official release 250815.zip`, sha256 `5ba14d88cebef105365e8977529a5817d1d163a9e9eccc5156ccd9575be500e6`. Firmware: `D878UVII_V4.00 FW/D878UVII_V4.00_20250725.CDD`, 931392 bytes. | seen |
| F2 | `.CDI` (278 bytes): name `D878UV_1G.bin`; at 0x100 the load address `0x08004000` and length `0x000E3640`. | seen |
| F3 | `.spi` (51 bytes): length `0x000E3640` and model strings `D878UV2 V100`. | seen |
| F4 | `.CDD` is plain Thumb-2 code with no encryption: Cortex-M vector table at offset 0, reset handler `0x08004C91`. The first word, `0x20015858`, is the initial stack pointer; its low half happens to read `XX`. | seen |
| F5 | The image spans `0x08004000-0x080E7640`. The space below `0x08004000` holds the bootloader. | inferred |
| F6 | The MCU is a GD32F303-class Cortex-M4 (1 MB flash). | seen in the "Hints & tips" document for 878 hardware, inferred for the UVII |
| F7 | UI strings are inside the image, English plus GB2312 Chinese. Code reaches them through records of pointers in `0x080A13C0-0x080AA9F0`, never directly. | seen |
| F8 | An AnyTone `.CDD` patched in place loads through the official updater with `.CDI` and `.spi` unchanged (DualTachyon/AnyTi3r, D168UV, Apache-2.0). A patched D878 image is therefore feasible. | seen for the D168UV, inferred for the D878 |

## Vendor change log (V4.00 package)

| # | Fact | Mark |
|---|---|---|
| F9 | V4.00 is V3.08N with the Satellite function removed, plus an APRS CPS download fix. | seen |
| F10 | V3.03: "Modify the SMS to support the Text Capture on BM". V4.00 includes it. | seen |
| F11 | Analog APRS RX exists on the D878UVII PLUS only. Ana APRS mute is a per-channel option. Ana APRS SMS goes radio to radio, and the receiving channel needs a matching frequency and tone plus APRS RX on. | seen |

## User manual A12 (V4.00 package)

| # | Fact | Mark |
|---|---|---|
| F12 | Key function "Sub PTT": "press to start the call on sub channel", on PF1, PF2 and PF3 only. | seen, p.10 |
| F13 | Key function "Call" sends the DTMF/5Tone/2Tone encode and "is only valid for analog channel". | seen, p.10 |
| F14 | Call Alert: the target radio beeps or vibrates and returns success or failure to the sender. | seen, p.17 |
| F15 | Channel options: APRS Receive, SMS Forbid ("prohibit the radio receive SMS"), DataAck Forbid ("will not reply to repeater when it receives the call confirmation/SMS confirmation request"). | seen, p.31 |
| F16 | Global APRS upload type: None, Sel A Aprs or Sel D Aprs. Digi APRS uses 8 report channels set in the CPS. | seen, p.36-37 |

## Channel record (0x40 bytes, CPS layout from anytone-lib)

| Byte | Bits | Field |
|---|---|---|
| 0x08 | 0-1 | channel type: 0 A-Analog, 1 D-Digital, 2 A+D TX A, 3 D+A TX D |
| 0x09 | 5, 6 | PTT prohibit, call confirmation |
| 0x12 | all | 2Tone decode |
| 0x1A | 4-5 | optional signal: Off, DTMF, 2Tone, 5Tone |
| 0x21 | 5 | APRS RX |
| 0x21 | 2-3, 1, 0 | DMR mode, time slot, SMS confirmation |
| 0x34 | 3, 0 | DataAck forbid, CH Ranging |
| 0x35 | all | APRS report type: Off, Analog, Digital |
| 0x37, 0x38 | all | Digi APRS PTT mode, Digi APRS report channel (1-8) |
| 0x3B | 3, 2 | Ana APRS mute, SMS forbid |

## Method

`setup.sh` unpacks the vendor package, imports it into Ghidra 12.2 (`ARM:LE:32:Cortex`, base
`0x08004000`), adds the functions Ghidra skips (`Carve.java`, `CarveGaps.java`) and decompiles about 3130
functions into `work/decomp.c`. Read one with `python3 -I tools/fn.py ADDR`, find callers with
`python3 -I tools/blrefs.py firmware/fw400.bin ADDR`, disassemble with `tools/dis.sh 0xFROM 0xTO`.

## RAM map

| Address | Meaning | Mark |
|---|---|---|
| `0x20008134` | Optional settings block (CPS `0x2500000`): `+0x05` language, `+0x10..0x14` PF1, PF2, PF3, P1, P2 short keys, `+0x2C` Main Channel Set, `+0x2D` Sub Channel, `+0xC3` SMS Format | seen |
| `0x2000a5ac` | APRS block (CPS `0x2501000`): `+0x40` the 8 Digi report channels, 2 bytes each | seen |
| `0x200049b8`, `0x20004a38` | The two VFO channel records (0x40 bytes, CPS layout) | seen |
| `0x200003dc` | Pointer to the **main** channel | seen |
| `0x200003e0` | Pointer to the **sub** channel | seen |
| `0x200003e4` | Pointer to the **active** channel: main, or sub while dual watch listens there (`FUN_08062f10`) | seen |
| `0x20000cb8` | Active side, compared against Main Channel Set | seen |
| `0x2000FE50` | Data mode: 1 M-SMS, 2 H-SMS, 3 APRS, 4 DMR Standard or Customer DMR | seen |
| `0x2000f648` | Received-frame event; `+4` is the frame type (4 = data) | seen |

## Data path (Q1)

| # | Fact | Mark |
|---|---|---|
| F20 | `FUN_080841c0` runs on every channel apply. It sets the SMS Forbid flag from the active channel (`0x3B` bit 2). If the active channel has APRS RX (`0x21` bit 5), it sets data mode 3. Otherwise `FUN_0808407a` derives the mode from SMS Format: M-SMS 1, H-SMS 2, DMR Standard 4, Customer DMR 4. | seen |
| F21 | The mode is one RAM byte: `FUN_0808c170(2,0x21,…)` → `FUN_0808bbb8` stores it at `0x2000FE50`. Only one mode is active at a time. | seen |
| F22 | Receive dispatcher `FUN_08067204`: in mode 3 a data frame (type 4) goes only to `FUN_08070734`, the GPS record, and raises event `0x6a`. In any other mode a data frame goes to `FUN_0805a5cc` and `FUN_0805b56c`, the SMS parser, which raises event `0x1d` and others. | seen |
| F23 | UI task `FUN_0805c7fa`: event `0x1d` stores the SMS in the inbox (`FUN_0805af90`/`FUN_0805af2c`), alerts and opens the SMS view. Event `0x6a` stores a Digi APRS Info entry (`FUN_08070a4a`) and updates the display (`FUN_08076ca8`). | seen |
| F24 | So on a channel with APRS RX, every incoming Digi data frame is parsed as GPS and none reaches the SMS inbox. This is a firmware choice of one data mode per active channel, so a patched firmware could fix it. | seen; "patchable" inferred |

## Main, sub and dual watch (Q4)

| # | Fact | Mark |
|---|---|---|
| F25 | Dual watch (`FUN_080632c0`) runs only when Sub Channel (`settings+0x2D`) is on (`FUN_0805a38e`). On each hop it flips the active side (`FUN_0806324c`) and re-applies the whole channel (`FUN_08016112`), data mode included. | seen |
| F26 | Data mode therefore follows the side being listened to: VFO B with APRS RX on is in mode 3 while the radio listens on B, and VFO A with APRS RX off is in SMS mode while it listens on A. | seen |

## Transmit gates (Q2, Q3)

| # | Fact | Mark |
|---|---|---|
| F27 | `FUN_0808521a` allows Digi data TX only when the **main** channel is type 1 (D-Digital) or 3 (D+A TX D). A-Analog and A+D TX A fail. | seen |
| F28 | Contact-menu actions (`FUN_0804c8bc`: Call Alert, Get GPS Info, Radio Check, Remote Monitor, Kill, Wake, Get Distance) go through F27 and show "Form Error!" when it fails. | seen |
| F29 | Hot keys (`FUN_0805de58`, 12-byte records at `0x20008604`: byte 2 Ana/Digi, byte 3 Digi call type, byte 4 call index, byte 8 text index): Hot Text (3), Status Message (5) and Call Tip (4) go through F27. Group, Private and All Call need a main channel type other than 0. The Ana quick call needs main type 0. A failed key aborts silently (`FUN_0805dd08`). | seen |
| F30 | The side key "Call" (code 6, Ana 2Tone/5Tone/DTMF) works only when the main channel is type 0 (`FUN_08010c3a`). | seen |
| F43 | The SMS menu send (`FUN_08054356`, `FUN_08056fb0`, carved from the undecompiled region `0x08053e92..0x08059918`) calls F27. Pass shows "Sending / Message ..." and sends (`FUN_080850d8`). Fail shows "Form Error!" and sends nothing. | seen |
| F44 | F27 has one bypass: when runtime flag `0x20012778+0x11` bit 0 is set and the active side is the main side, it returns `FUN_080828b4()` for the active channel. Mixed channels then pass while their live state (`0x20001220`) is 1 or 2. `FUN_080888f6` sets the flag when a DMR call of type 2 or `0x13` arrives and clears it when the call ends. An idle A+D TX A main still fails. | seen; "call in progress" meaning inferred |
| F45 | Receive: `FUN_08067204` drops every DMR event when the active channel is A-Analog (`type & 3 == 0`). For types 1, 2 and 3 the events pass, but on an A+D TX A channel it then asks `FUN_080828b4` ("is the radio live Digi?"), which already answers no once an ack was loaded or received (F62). Stock therefore acknowledges a Digi SMS on A+D TX A and never shows it. | seen, emulated |
| F46 | Digi Call Tip receive on A+D TX A: stock never finishes it for the same reason. | emulated |

## Digi APRS beacon (Q4)

| # | Fact | Mark |
|---|---|---|
| F31 | Timed beacon `FUN_080704b2`: it fires only while the active side is the main side and the radio is idle (`FUN_0805b738`). Its type comes from the **main** channel's byte `0x35`: 1 Analog sends `FUN_08070284`; 2 Digital runs `FUN_0806f158` then `FUN_0806f794`. | seen |
| F32 | `FUN_0806f158` loads the report channel into the buffer at `0x20004938`, from report slot `main[0x38]` at `0x2000a5ac+0x40`. Value 4002 copies the main channel ("Current Channel"); 4000 and 4001 load VFO A and VFO B (`FUN_08022a56(0/1)`); other values below 4003 load that channel number (`FUN_080227ce`). 4003 and above clear the type to Analog, so the beacon is refused. | seen; the VFO A/B meaning of 4000/4001 inferred |
| F33 | `FUN_0806f794` refuses unless the report channel is type 1 or 3. It swaps the active side's channel pointer to the report buffer (`FUN_0806f3ce`) and sets data mode 3. It sends an NMEA `$GPRMC` text payload, or a binary format when `FUN_08085704` returns non-zero. Then it restores the channel and the data mode. | seen |
| F34 | The PTT-release beacon (`FUN_08070336`) reads the **active** side's bytes `0x35`, `0x36` and `0x37`. | seen |
| F47 | Period: after each timed beacon `FUN_08070454` reloads the countdown `0x20000e76` with `auto_tx_interval` (APRS `0x0B`) × 30 + 1. The RTC interrupt handler (vector 19, IRQ 3 on GD32F30x) decrements it once per second while the radio is idle, and the beacon fires at 1. So the period is `auto_tx_interval` × 30 s: 2 min is value 4. | seen; 1 s tick inferred from the vector |
| F48 | The countdown re-arms only if the main channel's `0x35` is not Off, `auto_tx_interval` is not 0, and there is a GPS fix (`0x2000081f`) or Fixed Location Beacon (APRS `0x0D`) is on. Otherwise it is zeroed and no timed beacon is sent. | seen; GPS-fix meaning of `0x2000081f` inferred |
| F49 | The manual interval (APRS `0x0A`) loads a separate lockout `0x20000e78` after a PTT-release beacon. | seen |
| F35 | The beacon writes the Digi report slot (APRS `0x79+n`, the lib's `digital_report_slot_n`; 0 keeps the channel's slot, 1 TS1, 2 TS2) into bit 0 of channel byte `0x21` (`FUN_0806f3ce`). | seen |

## Channel byte 0x21, bits 0 and 1

| # | Fact | Mark |
|---|---|---|
| F39 | Bit 0 is the **time slot** (0 TS1, 1 TS2). The radio's channel menu, case `0x1d` of `FUN_08018ab6`, writes bit 0 and then calls `FUN_08083738`, which programs call parameter `0x14` as bit0+1. The Digi report slot is also written into bit 0 (F35). | seen |
| F40 | Bit 1 is **SMS confirmation**. `FUN_080838e6` copies it into data parameter 9 (confirmed data). Channel byte `0x09` bit 6 (call confirmation) feeds the same parameter through `FUN_0808395c`. | seen |
| F41 | anytone-lib has the two swapped: `channel.cpp` decodes and encodes time slot as bit 1 and SMS confirmation as bit 0. A channel marked TS2 in the lib lands on the radio as TS1 with SMS confirmation on. | seen |

## Side keys (Q5)

| # | Fact | Mark |
|---|---|---|
| F36 | Key-function codes, from the menu table at `0x080a65c8`: Off 0, Volt 1, Tx Power 2, TalkAround 3, Reverse 4, Digi Encrypt 5, Call 6, VOX 7, VFO/MR 8, Sub PTT 9, Scan 10, SMS 15, GPS Info 17, Monitor 18, Main CH Switch 19, Hot Key 1-6 20-25, Digi Monitor 28, Sub Ch Hide 29, Switch ChType 34, Ranging 35, Roaming 36, CH Ranging 37, Aprs Send 51. | seen |
| F37 | Sub PTT is recognized only as a PF1, PF2 or PF3 **short** press (`FUN_08010cfc` reads `settings+0x10..0x12`). | seen |
| F38 | `FUN_080630e0` → `FUN_08062f56` makes the sub channel the transmit channel and re-applies it. `FUN_0802a176` wraps it and waits for the radio to settle. | seen |
| F50 | `FUN_08012b66` is the Sub PTT action: with Sub Channel off it shows "Sub Chan / Off!" and stops; otherwise it calls `FUN_0802a176` and transmits on the sub channel in that channel's own mode. | seen; the binding to key code 9 inferred (no direct caller) |
| F51 | `FUN_08013eb8` (likely LastCall Reply) refuses with "Not Work / In Ana!" when the target side is A-Analog, and switches transmit to the sub when the target side is the sub. | seen; the key binding inferred |

## CH Ranging (Q6)

| # | Fact | Mark |
|---|---|---|
| F52 | `FUN_0805b850` arms ranging on the main channel, or on the sub when Sub Channel is on, if that channel has `0x34` bit 0 and is type 1 or 3. The timer is `settings[0xB5]` × 10. | seen |
| F53 | `FUN_0805b9e4` fires it: for the sub it calls `FUN_0802a176` (transmit on the sub), sends the request (`FUN_0805da0a`) and shows "Get Distance:". Each run is an unattended Digi data transmission. | seen |

## DMR data layer

| # | Fact | Mark |
|---|---|---|
| F54 | The whole DMR data-link layer runs in this MCU code. The baseband chip only modulates and demodulates, and raises flags that `FUN_08085b3e` polls. | seen |
| F55 | Data header: DPF is the low nibble of byte 0 (1 response, 2 unconfirmed, 3 confirmed, 13 short data); SAP is the high nibble of byte 1. SAP 3 is AnyTone Digi GPS, 4 is IP data (Digi SMS in M-SMS and DMR Standard format), 10 is Digi H-SMS, 12 is SMS Format 3. The header arrives before any data block, so the kind of message is known in time to pick a parser. | seen, emulated |
| F56 | `FUN_08090220` handles every received frame and calls the header parser `FUN_0808f02a` at `0x080908A6`, its only caller. The parser reads the data mode (`0x2000FE50`) to decide how to unpack the blocks. `FUN_080882b2(0x21)` derives the parse flags and the payload offset from a new mode. | seen |
| F57 | Commands to the stack go through a queue: `FUN_08066b48(cmd, p2, p3, p4)` adds one, `FUN_08066c96` takes one and runs `FUN_0808c80a`. (0, state, type) changes the state, 5 ends a call, 7 switches Digital Monitor, 0x13 ends a transmission. `FUN_08066bd4()` queues (0, 0, 0). | seen |
| F58 | A command that fails stays in the queue. After 10 failures in a row the firmware restarts the radio through the watchdog (`FUN_08066c96` → `FUN_0807c618`). The watchdog runs only for such restarts. | seen |
| F59 | `FUN_0808944a(state, type)` starts a state: state 2 is transmit. Types: 2 and 0x13 Digi voice, 4 Digi SMS or Digi GPS, 5 and 7 the two acks of a Digi SMS, 6 a negative answer, 0x23 Digi Call Tip, 0x17 its reply. | seen, emulated |
| F60 | `FUN_0808c170(group, index, 0, ptr, len)` writes parameters. Group 1: 4 target ID, 5 own ID, 0x13 private (0xff) or group (0xfe), 0x14 time slot, 3 color code. Group 2: 0x21 data mode, 9 SMS confirmation. Group 6: payload. | seen |

## Ana or Digi on a mixed channel

| # | Fact | Mark |
|---|---|---|
| F61 | `FUN_080828b4()` answers "is the radio live Digi?": always yes on D-Digital, always no on A-Analog. On mixed channels it depends on the live state `0x20001220`: 1 Digi and 2 Digi hold say yes, 0 idle and 3 Ana say no; on D+A TX D idle says yes. | seen |
| F62 | `FUN_0808df84` sets live to 0 as soon as an SMS ack (type 5 or 7) is loaded for sending, and the same happens when one is received. The app layer (`FUN_08067204`) and the RF switch-off (`FUN_080846f0`) ask F61 afterwards and take the Ana branch. This is why stock loses a Digi SMS on A+D TX A. | seen, emulated |
| F63 | After a Digi burst the channel stays Digi for a hold time: `FUN_080888ae` sets live 2 and 300 × 10 ms at `0x20001144`. `FUN_0808499e` counts down and returns to mixed through `FUN_0808cd78`. During the hold an Ana carrier is not opened. | seen, emulated |
| F64 | A carrier without Digi sync for 360 ms (`0x2000115e`) is taken as Ana by `FUN_08084878`, which opens the speaker path. If the channel is still live Digi at that moment it closes the receiver once more and waits for the next carrier report, so a voice that started within 3 s of the radio's own beacon is heard late or never. | seen, emulated |
| F65 | The speaker on an A+D channel opens when Ana audio is requested and either the squelch mode is carrier or the tone matched: 5 matching polls to open, 90 misses to close (`FUN_08009112`, `FUN_080081a8`). The channel's tone squelch is honoured. | seen, emulated |
| F66 | RF is switched by `FUN_0806177e(code)` (through the RF task) or directly by the stack through `FUN_080846f0`. Switch-off code 9 sends the Ana squelch tail for 250 ms, code 5 stops at once. | seen |
| F67 | The RF chip gets the same register and pin writes for a Digi SMS, a Digi Call Tip or a Digi GPS burst on an A+D TX A channel as on a D-Digital channel, with live set to 2 before the burst. One difference, at the receiver of a Digi SMS while the ack waits: RF command 5 is issued with digi=false (D-Digital: digi=true) and clears two more pins, bit 7 of `0x40010800` and bit 0 of `0x40011800` (228 writes against 226). What those two pins do is unknown. | emulated |

## Pending sends, keys and PTT

| # | Fact | Mark |
|---|---|---|
| F68 | `0x20000b89` is not 0 from the start of an own Digi send until its result. While it is set the radio ignores PTT and every key except Exit, and does not announce incoming texts. A send gets 5 tries, 7.5 s apart (`FUN_08084d30`), so it lasts up to 37.5 s when nobody answers. | seen, emulated |
| F69 | The result is delivered as an internal key event 0x1C. The key handler `FUN_08010f0a` drops any event while PTT is down. If the answer comes while PTT is held, the event is lost, `0x20000b89` stays set and PTT stays dead until Exit is pressed. Stock does this on D-Digital too. | seen, emulated |
| F70 | The main loop (`0x08029cb0`) scans the keys and runs the timed beacon one after the other. A PTT press during a beacon is noticed when the beacon is over; it is late, not lost. | seen |
| F71 | Key functions are dispatched through two tables, normal at `0x200001b4` and release at `0x20000298`, indexed by the function code (F36). Monitor (18) is held: the press opens it (`FUN_080132d6`), the release closes it (`FUN_08013344`). | seen, emulated |
| F72 | Digital Monitor (code 28, `FUN_0801357a`) steps `0x2000817d` through 0 off, 1 single slot, 2 double slot. | seen, emulated; slot names from the menu |
| F93 | A Sub PTT press (function 9, `FUN_08012b66`) sets `0x20000903`; its release (`FUN_08012dea`) clears it. A release that arrives while the screen is 8 (a received Digi SMS is shown, set by UI event 0x1D in `FUN_0805c7fa`) does not reach that handler and the flag stays 1. With the flag set, `FUN_08028c32` ignores the release of the main PTT while RF is on: the transmitter stays on, still on 7 s after the release (stock image, A-Analog channel, `msgsubref`). The hardware scanner `FUN_0800d142` also clears the flag when it reads the PTT lines as released; the simulator does not drive that path and whether it covers a PF key is unknown. | seen on stock in the simulator; on a radio unknown |
| F94 | With the backlight off (`0x20001086` = 0; `FUN_0807cd00` switches it off when its delay runs out, `FUN_0807cd1c` on) the key handler `FUN_08010f0a` spends the next key on waking the display (`FUN_080629a0`) and does not act on it. The internal result key 0x1C of a Digi SMS or Digi Call Tip (F69) is such a key: a result that arrives with the backlight off, for example the ack of a retry 7.5 s after the first try, is lost, `0x20000b89` stays set and the radio ignores PTT (F68) until Exit. On stock, D-Digital channel, first burst lost: with the backlight on the result is shown and PTT works; with it off the send never ends, PTT is dead and works again after Exit (`darkref`). A+D TX A on the patched image loses the result the same way, but PTT works at once: hook P3d (`ptt_first`) presses Exit itself and the sending byte is 0 afterwards (`dark`). The delay comes from `0x2000816b`, an index into the table at `0x080AE978` (50, 100, 150 … 500 timer ticks); the real codeplug holds index 2. | seen in the code and in the simulator; on a radio not observed |

## Two VFOs

| # | Fact | Mark |
|---|---|---|
| F73 | With Sub Channel on, the radio changes side about every 120 ms: 77 to 83 changes in 10 s, half the time on each side, for all 16 combinations of channel types. | emulated |
| F74 | During the first 80 ms on a side (`FUN_08061a66`) two polls of the signal strength and of register 0x1c bit 0 decide whether it stays; a signal extends the stay to 2.2 s. | seen, emulated |
| F75 | The simulator agrees with that behaviour only when the RF chip reports a carrier 50 to 60 ms after it appears. With that delay a radio that hops catches 8 of 8 Ana calls and 2 to 3 of 8 to 13 Digi GPS bursts; without hopping it catches all of them. | emulated |
| F86 | Key function 29 (`FUN_080138d0`) switches VFO B on and off: it flips `0x20008161`, shows the new state for 0.1 s and applies the channel again. | seen, emulated |

## Baseband chip

| # | Fact | Mark |
|---|---|---|
| F87 | The chip takes numbered parameters: `FUN_08085b88(number, kind, data)`, or a batch with `FUN_08087750(number, data)` and `FUN_08087902(kind, wait)`. `FUN_080873d6` builds the packet; the sizes are in the table at `0x080de4c7`. | seen |
| F88 | The mode is parameter 0x10: value 0x10 is mixed, 0xC is Digi on D-Digital and on both mixed types. `FUN_0809114e` asks for it (`FUN_0808ca5c`) and then polls for the answer (`FUN_08089e80`, 50 us) on each pass of the DMR task, without a limit. `0x2001277a` changes when the answer is in. `FUN_0805a424(mode)` waits for that, 10 s at most. | seen |
| F89 | On PTT, `FUN_0802a1dc` waits at `0x0802a254` without a limit until the command queue is empty, the chip has taken every parameter (`0x200011f8` = 0) and an A+D TX A channel is no longer live Digi. If the chip never answers a mode change, PTT is dead until power-off, on stock too. | seen, emulated |
| F90 | At the start of every Digi burst the chip holds the same parameters on A+D TX A as on D-Digital, except number 0x3C (an Ana setting, written when the chip enters mixed mode) and, at the first ack, number 0x26. Both have the value they have on D+A TX D, where stock sends Digi SMS. | emulated |
| F91 | Stock bug on D+A TX D: when an unanswered Digi SMS is repeated while Ana voice is heard, the repeat is lost and the DMR state stays in transmit with the RF off for more than 0.5 s. It recovers by itself. | emulated |
| F95 | The RTOS is µC/OS-II: `FUN_080969ea` creates a semaphore, `FUN_08096af6` pends (timeout 0 waits for ever), `FUN_08096c54` posts. Of the 26 created, four start at 0 and signal an event (`0x2000093c` UI events, `0x20000eec`, `0x20001078`, `0x20001338`); the other 22 start at 1 and lock. The chip command lock is the one in `0x2000116c`: `FUN_08084c96` takes it and `FUN_08084cb6` gives it, only while `0x2000130a` is 1. | seen |
| F96 | With the real codeplug's settings and VFO B on, the radio stays on the main side for more than 90 s after an Ana call from the main channel, whatever the type of VFO B (A-Analog, D-Digital, A+D TX A, D+A TX D; `real_dualhop`). Without those settings it changes sides again within 2.5 s. The setting behind it is not examined. | seen on stock in the simulator |
| F97 | A timed Digi GPS beacon that comes due 0.5 s after an Ana call starts is sent on top of the call, and the speaker of the listening radio opens 2.6 s late. From 0.7 s on the beacon waits for the end of the call (F76). | seen on stock in the simulator (`real_beaconwait`) |

## Beacon, continued

| # | Fact | Mark |
|---|---|---|
| F76 | The timed beacon waits while the speaker is open, while a send is pending and while PTT is down (`FUN_0805b738`). | seen |
| F77 | One Digi GPS burst is a header and 8 blocks, about 0.54 s. It is sent once. | emulated |
| F78 | Fixed Location Beacon (APRS `0x0D`, `0x2000a5b9`) not 0: `FUN_0806f794` sends stored location N instead of the GPS fix (`FUN_0806e308`). The factory content is a point in China, 34.2 N 108.8 E. | seen |
| F79 | Report channel value 4002 (Current Channel) is refused silently on an A+D TX A channel (F32, F33). The report slot must name a D-Digital channel. | seen, emulated |

## Update mode and flash

| # | Fact | Mark |
|---|---|---|
| F80 | Vendor procedure: turn GPS and APRS off in the menu; hold PTT + PF3 while switching on, the red LED blinks; CPS > Tool > Firmware and Icon Update, open the `.spi`, Write; then hold PTT + PF1 while switching on and confirm the MCU reset; set the date, reload the codeplug. | seen in the vendor's PDF |
| F81 | The only code in the image that writes MCU flash is `FUN_0807cebe`, and it writes `0x080F5800` to `0x080FFFFF` (pictures and voice data). Nothing in the application can rewrite the program, so update mode is in the bootloader below `0x08004000` and does not depend on the application. | seen; the conclusion inferred |
| F82 | The image holds no CRC unit address, no CRC32 polynomial and no image length; the only reference to its end address is the linker's region table. `.CDI` and `.spi` hold no checksum. | seen |
| F83 | Whether the bootloader checks the image beyond address and length. | unknown |
| F84 | "This is Boot Mode for Sct!!!" (`FUN_08041f58`) is the baseband chip's update mode, entered with # + the orange key. It has nothing to do with this firmware. | seen |
| F85 | `0x08096304` to `0x0809696E` holds µC/OS-II message-queue functions that nothing calls or points to. The literal pool at `0x080963C8` to `0x080963D7` is shared with code that is used. | seen |
| F92 | The update protocol is known from the open-source `reald/anytone-flash-tools` (tested there on the D878UV, 1.20p and 1.21): the host sends `UPDATE` and gets `0x06`, sends `0x02` and gets the identification, then one frame per 32 bytes (`0x01`, address in 4 bytes little endian, 32 data bytes, a 16-bit little endian sum of address and data, `0x06`) each answered `0x06`, then `0x18`. The V4.00 package for this radio: `.spi` 51 bytes with model `D878UV2`, hardware `V100`, size 931392; `.CDI` 278 bytes; `.CDD` the image from `0x08004000`, 29106 blocks. `anytone-cli firmware` implements this (anytone-cps PR #22). Radio A, 2026-12-16, `firmware probe`, nothing written: in update mode (PTT + PF3 at power on) the USB id `28e9:018a` and the port name are those of normal mode; `UPDATE` is answered with `0x06` at once; `0x02` is answered with `49 44 38 37 38 55 56 32 00 56 31 30 30 00 00 06`: `I`, model `D878UV2` padded with NUL to 8 bytes, hardware `V100`, two NUL, `0x06`. Model and hardware equal the package's. In normal mode the same probe gets no answer within 2 s. `firmware flash` of the patched image on radio A the same day: 29106 blocks and the end of the transfer acknowledged in about 50 s; the radio then started on its own port and answered the programming protocol; the codeplug read back byte for byte as before. | package seen; protocol inferred; update mode and a full flash seen on the radio |

## Third-party notes: anytone878_kitchen

| # | Fact | Mark |
|---|---|---|
| F98 | `github.com/madcamel/anytone878_kitchen` (MIT, commit `0cca1a1`) is a reverse-engineering harness for the AT-D878UV and UVII V4.00 firmware. It was read through the GitHub API on 2026-12-16, nothing cloned or run; it ships no firmware. Its Ghidra annotations (3125 function bodies, 1025 names, 231 RAM globals) describe the D878UV image. Ours is the UVII image, 64 bytes longer (`0xE3640` against `0xE3600`), with most of its code shared. Every fact below that rests on it says so. | seen |
| F99 | `docs/names-uvii.tsv` puts 844 of its 1025 names on our addresses (`tools/kitchen_names.py map`). A function there and one of ours are the same when their bodies have the same size and the address shift never shrinks along the chain: 0 up to `0x080432CC`, `0x08`-`0x0E` up to `0x0806DDC6`, `0x38` from `0x0807B130` on; 2680 of 3125 functions chain. Between `0x0806DDC6` and `0x0807B130` no run of equal sizes exists: the Digi GPS record, the fixed location and the timed beacon (`FUN_08070734`, `FUN_0806F794`, `FUN_0806E308`; F22, F78) lie there and get no names. The 21 functions whose role we found without the kitchen, listed below, all carry a name that says the same (`tools/kitchen_names.py check`). | inferred |
| F100 | `FUN_0808578e` (kitchen: `sct_rx_field_dispatch`) turns each report field of the baseband chip into a bit of `0x200011C0`: bit 0 ACK_MESSAGE (field `0x17`, not in a TYPE `0x40` packet; the code lands in `0x2000F76D`), 1 NEW_EVENT (`0x1B`; code in `0x2000F76E`: 4 data sync, 5 voice sync, 8 sync lost, 12 carrier found, 13 carrier lost, 14 unsupported, 15 wrong vocoder), 2 BER (`0x1E`), 3 and 6 DMR_CC (`0x77`; bit 6 carries the received frame, copied to `0x2000F793` while `0x200011C7` is 2), 4 CTCSS/DCS (`0x26`), 5 low power (`0x15`), 7 called ID (`0x50`, `0x7D`), 8 own ID (`0x51`, `0x7E`), 9 call match (`0x27`), 10 data frame accepted (`0x43` in a TYPE `0x20` packet: the chip's ack of a frame we sent), 11 `0x4B`, 12 slot type (`0x7B`), 13 EMB (`0x7C`), 14 FLC (`0x76`), 15 slot found (`0x7F`; byte in `0x2000F792`), 16 and 17 CHAN_D (`0x01`). Bits and fields are read in the image; the names and codes come from the kitchen's chip notes. | seen |
| F101 | The mode parameter of F88 is the chip's field `0x10`, VOCODER_SEL: 16 is the analog vocoder (our "mixed"), 4 is AMBE+2. Our firmware sends `0xC` for Digi; the chip notes do not describe bit 3. The notes give the chip's answer times, measured on vendor traffic of other boards: a write is echoed within 40 ms, CHAN_D and the first DIGC_DATA_FRAME take 80 ms, the report after the last frame of a transmission about 400 ms, and **VOCODER_SEL 1 to 3 s** because the chip loads the vocoder from its own flash. The time on this radio is unknown; the simulator answers a mode change after 0 ms, 100 ms (`slow`) or the `-Dlag` value. With 1 s per mode change (`JAVA_TOOL_OPTIONS=-Dlag=100`) the `slow` suite passes 146 of 148 checks on the patched image: the two that fail (`pttsend` and `real_slow_pttsend`, a Digi Call Tip with the other radio out of range, PTT pressed during a retry) still talk 14 of 14 times, but the first press starts up to 2.0 s late, past the bound of 1.6 s that was set for 0.1 s. Nothing locks up and no second press is lost. With 3 s (`-Dlag=300`) it passes 133 of 148. On stock, the four scenarios that apply (`ptt`, `race`, `delivery`, `mixdigital`) fail the same `ptt` (PTT in standby starts 1.5 s and 1.1 s late), `race` and `delivery` checks with the same numbers, and lose more messages in `mixdigital` (6 and 0 of 13, against 10 and 10 on the patched image). The other failures at 3 s (`sms`, `pf2`, `gps`, `pttsend`, `mix`) have no stock control and are not analysed | seen (field, values), third-party (times), emulated (suite) |
| F102 | Key codes as `ui_key_handler` uses them: `0x0D` Menu, `0x0E` Exit, `0x0F`/`0x10` Up/Down, `0x11`/`0x12` knob (clockwise/counter-clockwise), `0x13`/`0x14` P1/P2, `0x15`-`0x17` PF1-PF3, `0x18`/`0x19` PTT press/release, `0x1B`-`0x1D` long-press variants. `0x200001B0` holds the code the handler works on; `FUN_08028F50` (kitchen: `key_post_wait`) posts the code in `0x20000901` to the UI mailbox `0x20000944` and waits on `0x2000093C`, except while the screen is `0x1B`, `0x21` or `0x26`. | seen (post path), third-party (codes not used by the bench) |
| F103 | `ui_key_handler` calls PF key functions through a table of 112 pointers in RAM at `0x200001B4`, indexed by the function ID of the key: PF1, PF2, PF3, P1 and P2 keep their IDs at `0x20008144`-`0x20008148` (short press) and `0x20008175`-`0x20008179` (long press), 15 call sites. `FUN_080103A6` (kitchen: `pf_function_is_momentary`) is true for 9 Sub PTT, 12 Alarm, 18 Monitor and 46 TBST Send; their release handlers are called from `0x20000298`, which is index 57 + ID of the same table. Other IDs (kitchen): 15 SMS, 20-25 Hot Key 1-6, 28 Digi Monitor, 29 Sub Ch Hide (F86), 33 LastCall Reply, 55 "Predicting". ID 55 does nothing in V4.00 and the menu never offers it, but a codeplug may store it: a free slot for a new key function. The table is filled from the `.data` image at start-up, so a patch sets its pointer at start-up or in that image. | seen (table, call sites, momentary IDs, F86), third-party (other IDs, ID 55) |
| F104 | Screen IDs (`0x20000951`): 0 standby, 1 and 2 keypad entry, 3 sending DTMF, 4-6 2-tone/5-tone/DTMF decode, 7 and 8 call alerts, 9 DMR call in progress, `0x0D` menu, `0x0E` and `0x0F` quick pickers, `0x10` booting, `0x20`-`0x26` PC modes. A screen ID above `0x22` makes `radio_quiesce_for_pc` put the radio in PC-programming mode, which looks like a dead radio until power-off; a patch must reuse existing IDs. | third-party; 0, 8, 9 and `0x0D` agree with the bench and F93 |
| F105 | Flash: the bootloader owns `0x08000000`-`0x08003FFF`; update mode takes any address from `0x08004000` to `0x080FFFFF` and rewrites each 2 KB page. The application owns `0x080F5800` and up (F81; the kitchen's `FUN_0807CE86` is our `FUN_0807CEBE`). After our image end `0x080E7640` to `0x080F57FF` lie 57792 bytes the application does not use; the kitchen puts its mods there on the UV, and its flasher requires the `.CDI` length field (F2) to equal the length of the `.CDD`. Its blocks are 40 bytes, our frame `0x01`, address, 32 data bytes, sum, `0x06`. It flashes same-version patches without the PTT + PF1 reset, as we did (F92). Whether the UVII bootloader and updater accept a longer image, and what the area holds: unknown. | third-party; F81, F92 agree |
| F106 | The kitchen's debug channel patch lets the programming cable read RAM (`D0`), write RAM (`D1`) and call a function (`D2`) while the radio runs. Its hook replaces the `bl` to the PC command dispatcher in `usb_pc_link_step` (`FUN_08081162`). Our image has that `bl` at `0x080811BE`, calling `0x0807FC66` (kitchen `0x08081186` and `0x0807FC2E`, 0x38 lower). The step does nothing while `0x200001B1` (RF transmitting) or `0x20000D11` is set, unless a PC session of kind 2 runs (`0x20001096`), and it calls the dispatcher only when `0x20001354` holds a packet length, which it first copies to `0x20001090`. A hook at that `bl` is therefore deaf during TX; ours sits one level up (F112). In normal mode the dispatcher accepts only the first bytes `P`, `F`, `r`, `k`, `U`. The kitchen puts its hook code at `0x080065C8` in unused library code; ours lives in the patch block. | seen (hook site, gating, buffer), third-party (the kitchen's code area) |
| F107 | Tasks by µC/OS priority, as the kitchen names them: p3 USB PC link, p7 RF commands, p8 DMR baseband (40-entry command queue, F57), p10 keys and UI (`FUN_08012494`), p11 events (our UI task, F23), p12 display, p14 housekeeping (knob, Ana APRS frames). The USB and TIM6 interrupts run above the level µC/OS masks and must not call OS functions. | third-party; p11 agrees with F23 |
| F108 | Spare bytes of the settings that survive power-off (`settings_save_nand()`): `0x3D`, `0x40`, `0x6A`-`0x6D`; `0x58`-`0xAD` look free and are not. A patch that needs a setting of its own can take one of them. | third-party, not checked here |
| F109 | The kitchen's RAM addresses hold up to `0x200065E4` (141 of 142 below `0x20002000`; `nand_page_buf`, `chan_rec_a` and `freq_entry_digits` further up) and are `0x13C` lower than ours from a point between `0x200065E4` and `0x20007DF0` on: 52 of the 54 globals above `0x20008000` occur at +`0x13C` here, among them `radio_settings` (`0x20007FF8` there, `0x20008134` here), the PC receive buffer (`0x2000D5A8` there, `0x2000D6E4` here) and the chip context (`0x2000F8F8` there, `0x2000FA34` here). The two that do not (`arc4_keytab`, `aes_keytab`) are key tables. Code and RAM both shift, so a kitchen address is ours only after this rule and a look at our decompile. | seen |
| F110 | The kitchen documents the menu engine (`docs/ui.md` sections 3 to 5, 8: nodes, descriptors with item count and EN/CN string arrays, how an option is added) and the chip protocol (`docs/ref/SCT3258/`: framing, every field, vendor traffic). Read them when a patch adds a menu entry or touches the chip. Their addresses are the UV's. | seen (documents) |
| F111 | The USB path in our image. The OUT interrupt callback `FUN_080983D6` (kitchen `usb_cdc_out_done_cb`) leaves the packet in `0x2000D6E4` and sets `0x20001089` = 1 and `0x20001354` = its length (the receive is armed for 0x40 bytes). The USB task `FUN_080813F4` (priority 3) waits on OS flag `0x10` with no timeout, runs `usb_pc_link_step` (called at `0x0808140C`) and then `radio_quiesce_for_pc`; the kitchen says a timer posts the flag every 10 ms. The step re-arms the receive side with `FUN_0809843C(0x2000DAE4)` when `0x20001089` is 1, then hands the packet to the dispatcher. A reply is built in `0x2000D6E4` (1 KB, up to `0x2000DAE3`) and sent by `FUN_0807CFEA(length)`, which sets `0x2000109A` = 0x32 and calls `usb_cdc_tx`; `FUN_0808144C` counts that timer down and at 0 sets `0x20001089` = 1 again. Every USB interrupt (`vec_36`, kitchen `USB_LP_CAN1_RX0_IRQHandler`) sets `0x20000CB6` to 500 (to 0 if `0x20000CB5` is set), and `dualwatch_signal_check` counts that variable down: USB traffic postpones the dual-watch signal check, so a radio on the cable may behave differently from one off it (effect and unit unknown). | seen |
| F112 | Patch P4, `debug_step` at `0x08096680` (368 bytes with its range check), replaces the `bl` to the USB step at `0x0808140C`. A packet of 2 bytes or more with `'d'` second and `D0`, `D1` or `D2` first is a request and is answered, also while the radio transmits: peek (flash `0x08000000`-`0x080FFFFF` or RAM `0x20000000`-`0x20017FFF`, 1-255 bytes), poke (RAM, 1-56 bytes; 4 bytes at a 4-aligned address are one store), call (an address inside the image, r0-r3 in, r0 and r1 out). A request that breaks a rule gets `D0 00 00 00`, `D1 15` or `D2 15 00 00`; no request touches the packet buffer, a peripheral or the flash. Every other packet goes to the stock step. Simulator: `usbpeek`, `usbrefuse`, `usbpoke`, `usbcall`, `usbtx`, `usbpass` and `usbfuzz` (4000 random packets) against a spec written apart from the patch; the first six and the fuzz fail on stock, `usbpass` passes on both. On the radio: not yet. | emulated |
| F113 | `FUN_0804c17c` level 2 sets the item count, label array and, when `0x20000af4` is 1, the cursor `0x20000ad4`, but never the scroll top `0x20000b04`. A caller that sets the cursor itself must call `FUN_08044b48`; a stale top puts the cursor outside the 4-row window and the Up/Down partial-redraw masks (`0x20 << (cursor-top)`) paint stray blue bars. | seen on the radio and in the simulator |
| F114 | Key function IDs 0..56 all have a handler in the table at `0x200001B4`; only 55 (Satellite Predicting) is a no-op and ID 56 (ANA SQL) is the last. The table has no entries for the D890 extras (Sq Level, NOAA, CH Settings, RX NR, TX NR, Repeater). Read from the simulator after boot. | seen, emulated |
| F115 | Power-on test modes, polled in the boot path with the PTT line (GPIOA bit `0x400`) held low and one keypad code. `FUN_0806AB94`: Menu (code `0xD`) shows "D878UVII / TEST STANDARD" (`0x20000DAC`=1), Exit (`0xE`) shows "TEST MODE" (`0x20000DAC`=2). `FUN_0806AC80`: code 2 shows "TEST MODE" when `0x2000A47A` or bit 0 of `0x2000A47E` is set. `FUN_0806AAFC`: code 5 shows "TEST BHT" when `0x2000A47A` is set and `0x20000EDC` = 1. Each calls `FUN_0806AA06`, which resets the UI state and steps a factory channel index (`0x200003A4`, 0 to `0x45`). No call sites in normal use; not tried on a radio. | seen |
| F116 | `ui_render` (`FUN_08041F58`) draws screens that no menu opens: 0x12 "WARNING / This is Boot Mode / for Sct!!!", 0x19 "TEST GPS", 0x1A "GPS RSSI / Sate Num:" with satellite bars, 0x20 "Record USB Mode", 0x21 "PC RECORD", 0x13 and 0x14 with "INPUT PASSWORD:" and "Calibrate Date", "UPDATE MODE For LinkBoard". Screens 0x19 and 0x1A are opened from `0x08022502`/`0x08022520` region code. | seen |
| F117 | The PC link accepts the ASCII commands `P E A B C Y Q R S T U V W X q Z h r` and one `0x82` form; several check that a session of kind 2 (`0x20001096`) runs and a fixed length before they act. Only `P F r k U` are reachable in normal mode (F106). | seen |
| F118 | Strings the image keeps and nothing refers to by address: Bluetooth module AT lines (`SCAN=2`, `WIDE=1`, `UARTE=115200`, `AUTOCONN=1`, `ADATA=01,10`, "Unknown Deivce"), the "TalkerAlias" field format, "DIGI D-M2", "DIGI None", "Master Id", a one-time greeting set ("Welcome!", "Good bye!", "Hello!", "Thank you!", "Happy every day!"), and an APRS-IS style path ("TCPIP,SA3KUD-10"). | seen |

What we found on our own, and the name the kitchen gives it:

| Ours | Role (fact) | Kitchen name |
|---|---|---|
| `FUN_08010F0A` | key handler (F94) | `ui_key_handler` |
| `FUN_0802AA84`, `FUN_08028C32` | PTT down, up (F89) | `ptt_press`, `ptt_release` |
| `FUN_08012B66`, `FUN_08012DEA` | Sub PTT action, release (F50, F93) | `key_pf_sub_ptt`, `key_pf_sub_ptt_release` |
| `FUN_080138D0` | VFO B on and off, key function 29 (F86) | `key_sub_ch_toggle` |
| `FUN_0805A38E`, `FUN_08061A66` | Sub Channel on?, first 80 ms on a side (F25, F74) | `dualwatch_enabled`, `dualwatch_signal_check` |
| `FUN_0805C7FA` | UI task (F23) | `task_p11_event_handler` |
| `FUN_0806177E` | RF switch command (F66) | `rf_cmd_post` |
| `FUN_080629A0`, `FUN_0807CD1C` | wake the display, backlight on (F94) | `ui_activity_wake`, `backlight_on` |
| `FUN_0807C618` | restart through the watchdog (F57) | `iwdg_arm_reset` |
| `FUN_08066B48`, `FUN_08067204` | command queue of the stack, receive dispatcher (F57, F22) | `dmr_bb_cmd_enqueue`, `dmr_rx_event_sm` |
| `FUN_080828B4` | "is the radio live Digi?" (F61) | `chan_is_digital` |
| `FUN_08084C96`, `FUN_08084CB6` | chip command lock, take and give (F95) | `sct_lock`, `sct_unlock` |
| `FUN_08087902` | chip write, hooked by the bench | `sct_msg_transact` |
| `FUN_080969EA`, `FUN_08096AF6`, `FUN_08096C54` | semaphore create, pend, post (F95) | `OSSemCreate`, `OSSemPend`, `OSSemPost` |

## More RAM

| Address | Meaning |
|---|---|
| `0x20008160`, `0x20008161` | main side (0 A, 1 B), Sub Channel on |
| `0x20004938` | report channel record, active during a timed beacon |
| `0x2000fb48` | work mode: 1 A-Analog, 4 D-Digital or D+A TX D, 3 A+D TX A |
| `0x2001277a` | chip mode confirmed: 0x10 mixed, 4 Digi |
| `0x20001220`, `0x20001144` | live state, hold countdown (10 ms) |
| `0x20012778`, `0x2001277b`, `0x2001277c` | stack state (0 idle, 1 receive, 2 transmit), phase, type |
| `0x2000f648`, `+3`, `+4` | the app layer's copy of state, phase and type |
| `0x200081f7` | SMS Format: 0 M-SMS, 1 H-SMS, 2 DMR Standard, 3 Customer |
| `0x200082f8`, `0x2000ab4a` | last received text, last received position |
| `0x20000b42`, `0x20000b43`, `0x20000b40` | send result, tries left, retry timer (0.1 s) |
| `0x20000bc4` | after a burst starts, Exit is ignored for 1 s (10 ms steps) |
| `0x200001b1`, `0x20000902`, `0x20000903` | RF transmitting, PTT down, Sub PTT down |
| `0x20000d00`, `0x20000d96` | commands queued, failures in a row |
| `0x2000003a`, `0x2000003e`, `0x20000038` | Ana audio requested, speaker on, tone matched |
| `0x20000951`, `0x20000b00` | screen (0 main, 13 menu), menu page |
| `0x200011c0` | baseband chip report bits (F100) |
| `0x200001b0`, `0x20000901` | key code in work, key code to post (F102) |
| `0x200001b4` | PF key function table, 112 pointers (F103) |
| `0x20000944`, `0x2000093c` | UI key mailbox, key handled semaphore |
| `0x2000a5ec`, `0x2000a5fc`, `0x2000a61c` | Digi report: 8 channels, 8 target IDs, 8 call types |

## Questions

| # | Question | Answer | Mark |
|---|---|---|---|
| Q1 | Why does Digi APRS RX on a channel stop Digi SMS RX? | One data mode per active channel. APRS RX selects mode 3, and in mode 3 every Digi data frame is parsed as GPS (F20-F24). | seen |
| Q2 | Can an A+D TX A channel send Digi SMS, Hot Text and Call Alert? | No: Call Alert, Hot Text, Status and the contact-menu actions all need the main channel to be D-Digital or D+A TX D (F27-F29). | seen |
| Q2b | Can an A+D TX A channel receive Digi SMS and Call Alert? | Not on stock: the SMS is acknowledged but not shown, the Call Alert does not ring (F45, F46, F62). The patch fixes both. | emulated |
| Q3 | Does the Ana quick call (2Tone) work on an A+D channel? | No: the hot key and the side key both need the main channel to be A-Analog (F29, F30). | seen |
| Q4 | Do the Digi APRS beacon and Digi APRS RX work on VFO B as sub? Which channel do hot keys send on? | APRS RX: yes, while dual watch listens on B (F25, F26). Timed beacon: set on the **main** channel, sent on its report channel, which can be any channel or VFO B (F31-F33). Hot keys: the main channel (F27, F29). | seen |
| Q5 | What does Sub PTT do? | PF1, PF2 or PF3 short press only (F37). Needs Sub Channel on, then transmits on the sub channel in that channel's mode (F50). | seen |
| Q6 | Does CH Ranging run on VFO B as sub, and does it touch SMS? | Yes, it runs on the sub and transmits a Digi request there on a timer (F52, F53). It adds airtime; keep it off. | seen |

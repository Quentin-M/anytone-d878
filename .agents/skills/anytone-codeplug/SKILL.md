---
name: anytone-codeplug
description: Build and upload an AnyTone D878UVII (FW 4.00) codeplug headlessly with anytone-cli - channels, zones, scan lists, radio IDs, receive groups, roaming, APRS/GPS/startup settings - from a JSON spec and CSV/JSON files (e.g. the generator in codeplug and its config). Use when asked to generate, change, rebuild or write a D878 codeplug without the GUI.
---

# Programmatic D878UVII codeplug

Two layers: the generator `codeplug/make_codeplugs.py` (repeater data + one config -> codeplugs for radios A and B)
and the CLI `cps/cli/anytone_cli.cpp` (binary `build/cli/anytone-cli`) that it drives. Only the **AT-D878UVII, firmware
4.00** (`ID878UV2`/`V101`) is supported; the CLI refuses anything else. Full generator docs: `codeplug/README.md`.

## Build the CLI (once)
```
cmake -S cps -B build -DANYTONE_BUILD_CLI=ON -DANYTONE_BUILD_TESTS=ON && cmake --build build --target anytone-cli contacts-tool
```
Needs Qt 6. Run with `QT_QPA_PLATFORM=offscreen` on a headless box. Serial port: `/dev/ttyACM0` on Linux.

## The one command
```
python3 codeplug/make_codeplugs.py --audit
```
Output in `personal/out/{A,B}/` plus `contacts.csv`, `fm_broadcast.csv`, `AUDIT.md`, `MANIFEST.json`. Flags: `--fetch`
(refresh BrandMeister, radioid and FCC), `--no-repeaterbook`, `--no-llm`, `--audit`, `--no-contacts`, `--no-fm-broadcast`, `--out`, `--config`,
`--repeaters`, `--write A|B`, `--port`, `--with-contacts`, `--verify-contacts`. A rerun without `--fetch` on the same inputs is byte-identical; `MANIFEST.json` records the input hashes.

RepeaterBook comes from its API: `.env` at the repository root needs `REPEATERBOOK_TOKEN` (the user's own `rbuapp_` token) and
`REPEATERBOOK_EMAIL`. Never read that file. Raw responses are held in memory under 24 h (`rb_keeper.py`), never on disk; a refusal stops the build.

## Config
Every decision is in `personal/codeplug.json` (template and key reference: `codeplug/codeplug.example.json`,
`codeplug/README.md`). To add a channel append it to `static_channels.<zone>`; to change a default edit
`zones.default_channel` or `zones.startup`; to change power edit `power`; to change a programmable key edit `keys` (function names of `KEY_FUNCTION_D878UVII`); to add a zone add it to `zones.order` and
`static_channels`. Never edit the generated CSVs.

## Write a radio (the agent runs this itself once the user asked for the write)
```
python3 codeplug/make_codeplugs.py --write A [--port PATH] [--with-contacts [--verify-contacts]]
```
Builds first, then programs radio `A` or `B` (one radio connected; default port is the only `/dev/cu.usbmodem*`):
wait for the port (120 s), back up to `personal/backup-<date>-<radio>.atd`, `anytone-cli write --yes`, wait out the
restart (port gone, back, 10 s settle; `power-cycle radio X` after 120 s, 5 more minutes of waiting), with
`--with-contacts` also `contacts-tool write` and restart wait, plus `contacts-tool verify` with `--verify-contacts` (both slow, off by default), then read the
radio back and compare decoded fields with the built file (prints `OK` or the differing fields). Run it yourself in the
background and report the result; never hand the command to the user. Only test code must not touch the radio. Contacts
are slow: send them only on a first write or when the user asks.
Never interrupt a write; the radio shows PC WRITE until the session ends. If it hangs, power-cycle and re-run.

## CLI used directly
`anytone-cli build <baseline.atd> <out.atd> --clear-channels --channels c.csv --zones z.csv --scanlists s.csv ...` builds a
codeplug from CSV files (the generator calls exactly this). `--clear-channels` wipes channels and zones first; scan lists
are always replaced when `--scanlists` is given. Other flags: `--startup-zone-a/-b`, `--startup-channel-a/-b`,
`--mem-zone-a/-b`, `--priority-zone-a/-b`, `--talkgroups`, `--radio-ids`, `--rxgroups`, `--roaming-channels`,
`--roaming-zones`, `--settings f.json`, `--contacts`, `--friends`, `--fm-broadcast`. Every list flag replaces that whole list.
`anytone-cli dryrun new.atd [--dump image.bin] [--fields]` encodes into an in-memory radio image, decodes it back and
compares every field by name; it must print `OK`, and `DROPPED`/`CHANGED` lines name a value the image lost. Test:
`bash cps/tests/cli_roundtrip/run.sh build/cli/anytone-cli`.

## Input files
Values are matched by name. Optional columns may be left out; a non-empty value that does not parse fails the build.

| Flag | Header (CSV) | Notes |
|---|---|---|
| `--radio-ids` | `No.,Radio ID,Name` | Replaces all radio IDs. Channel `Radio ID` column and unchanged channels link by Name; a vanished name is an error. |
| `--talkgroups` | `No.,Radio ID,Name,Call Type,Call Alert` | `Call Type`: `Group Call`, `Private Call`, `All Call`. Private-call contacts live here. |
| `--rxgroups` | `No.,Group Name,Members` | Members `TG name\|DMR id`, max 64. Channel `Receive Group List` links by group name. |
| `--roaming-channels` | `Name,Receive Frequency,Transmit Frequency,Color Code,Slot` | Color Code 0..14, Slot 1 or 2. |
| `--roaming-zones` | `Zone Name,Members` | Members are roaming channel names joined by `\|`, max 64. |
| `--channels` | existing columns plus optional below | `No.` is the radio channel slot (1-4000); gaps are kept and survive the dryrun round trip (the generator uses blocks of 100 per zone). |
| `--zones` | `Zone Name,Zone Hide,Zone Channel Member(+ RX/TX Frequency),A Channel(+ RX/TX Frequency),B Channel(+ RX/TX Frequency)` | A/B are the zone's selected channels and must be members. |
| `--scanlists` | `Scan List Name,Member,Member RX Frequency,Member TX Frequency` plus optional below | |
| `--contacts` | `No.,Radio ID,Callsign,Name,City,State,Country,Remarks,Call Type,Call Alert` | DMR user database into the `.atd` only (see below). |
| `--fm-broadcast` | `Name,Frequency` | The radio's broadcast FM receiver list (D878UVII: 100 stations, 87.5-108.0 MHz, no duplicates). The radio stores frequencies only; `Name` stays in the `.atd`. AM broadcast and airband are not supported on this model (AM air lists exist for the D890UV only). |

Optional channel columns: `Talk Around(Simplex)` (`Off`/`On`), `APRS Report Type` (`Off`/`Analog`/`Digital`),
`Digital APRS Report Channel` (1..8, the entry of the APRS digital report table), `Exclude Roaming` (`Off`/`On`),
`Contact` (name of a talkgroup or private-call entry; wins over `Contact TG/DMR ID`).
Optional scan list columns: `Priority Channel 1`, `Priority Channel 2` (member name, `Selected` or empty = off; the priority
mode is derived from them), `Revert Channel` (`Selected`, `Selected + TalkBack`, `Last Called`, `Last Used`), `Dwell Time`,
`Dropout Delay` (0.1..4.9 s), `Look Back Time A`, `Look Back Time B` (0.5..4.9 s). Priority values are stored as the 1-based
position in the member list (0 = Selected), as the desktop app does; confirm on a radio before relying on it.

`--settings f.json` is a flat object `{"group.field": value}` patching the models by their field names, printed as
`key: old -> new`. Unknown keys fail and list the valid keys of the group. Groups: `optional`, `aprs`, and `gps` (alias of the
GPS fields of `optional`: `power`, `positioning`, `interval` in seconds, `mode`, `roaming`, `time_zone`, `distance_unit`).
Values are numbers (the radio's stored value), booleans, or names where noted:
- `optional.auto_roaming` 0/1, `optional.roaming_zone` (roaming zone name; the one global roaming zone), `optional.auto_roaming_start_condition`
  (`Fixed Time`/`Out Of Range`), `optional.repeater_check_interval`, `optional.repeater_check_reconnections`,
  `optional.repeater_out_of_range_notify` (`Off`/`Bell`/`Voice`), `optional.out_of_range_notify`.
- `aprs.digital_report_channel_1..8` (channel name, `Current Channel`, or number), `_slot_N` (1 or 2), `_tg_N` (DMR id),
  `_call_type_N` (`Group Call`/`Private Call`/`All Call`), `aprs.manual_tx_interval`, `aprs.auto_tx_interval`,
  `aprs.your_call` (max 6 chars), `aprs.your_call_ssid`, `aprs.to_call`.
- `optional.vf_mr_b` (`MEM`/`VFO`), `optional.sms_format`, `optional.poweron_interface`, `optional.poweron_display_1/2` (max 14 ASCII),
  `optional.poweron_password_char`, `optional.startup_sound`, `optional.startup_zone_a/b` (zone name), `optional.startup_channel_a/b`
  (channel name inside that zone), `optional.mem_zone_a/b`.
Per-channel roaming exclusion is `Exclude Roaming`; the GPS roaming area list (`gps_roaming`) has no file input.

Contacts: `write` does not send the DMR user database. `--contacts` only fills it into the `.atd`; send it with
`build/tests/contacts-tool write <port> new.atd` (it replaces the whole database and refuses files with fewer than 100000 contacts; the radio holds 500000). Prefabricated SMS texts are not written by `write` either.

## Why names, not slot numbers
Zones, scan lists and startup channels are stored on the radio as raw indices, so inserting a channel shifts
everything. The CSV flow identifies channels by (name, RX, TX) and resolves indices at build time; startup/priority
zones and channels are given by name. Regenerate everything from the spec instead of editing slots.

## Known quirks (found by reading the code)
- The stock channel CSV importer keeps the "Scan List" and "Receive Group List" columns as names but never links them;
  `anytone-cli build` resolves them itself (`0xff` = none). Imports through the GUI do not.
- The channel edit dialog in the GUI sets the scan list pointer but not the stored index, so choosing a scan list there
  may not reach the radio. Prefer the CLI for scan lists. (Not fixed in the GUI yet.)
- Startup channel is the position *inside the chosen startup zone*; zones must be contiguous (no empty slot between
  named zones) so zone index == position shown in the GUI. The CSV zone numbering 1..N guarantees this.
- New scan lists copy timing (look-back, dropout, dwell) from the first non-empty scan list of the baseline.
- Fresh channels get defaults for everything not in the CSV (no DTMF/2-tone/5-tone IDs, no encryption).
- Frequencies must be inside the radio's bands (VHF 136-174, UHF 400-520, 220 MHz 220-225 MHz).
- Do not write single blocks or partial regions; the D878UVII erases the surrounding flash block.

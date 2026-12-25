# Codeplug generator

Builds two identical AnyTone D878UVII codeplugs (radio A and radio B) from repeater data and one config file.
Every decision that is not derived from data lives in the config. The code holds mechanics: dedupe, band-plan simplex
handling, the out-of-band skip, the drop-simplex-on-repeater-output rule, ordering and the naming algorithm.

## The command

    python3 codeplug/make_codeplugs.py --audit

Inputs: `personal/repeaters.json` (merged sources), the RepeaterBook API, `codeplug/dmr_plans.json`,
`personal/cache/radioid_user.csv`, `personal/cache/fm_broadcast.json`, `personal/codeplug.json`, and the baseline
`personal/backup-*.atd` read from the radio. Rerunning without `--fetch` on the same inputs gives byte-identical CSVs.

## RepeaterBook access

RepeaterBook fills the FM zone and missing color codes. Set it up once:

1. Accept the export agreement and generate your `rbuapp_` token for `anytone-codeplug`:
   https://www.repeaterbook.com/user/api_apps.php (the token is shown once).
2. Put `REPEATERBOOK_TOKEN=rbuapp_...` and `REPEATERBOOK_EMAIL=<your email>` in `.env` at the repository root.

A build asks for NJ, NY, CT and PA, the states the app is approved for, in four requests.

RepeaterBook's approval requires two things: cache the raw responses for up to 24 hours, then delete them. A file
cannot promise the second on its own, because it stays until something removes it. So the responses are never written
to disk. Each one is held in the memory of a small background process (`codeplug/rb_keeper.py`), which later builds
read from and which exits within 24 hours of the request. A reboot or `pkill -f rb_keeper.py` ends it sooner.

A refused or failed request stops the build before any radio is touched. Data courtesy of RepeaterBook.com.

## Flags

| Flag | Effect |
|---|---|
| `--fetch` | run `fetch_all.py` (BrandMeister, radioid, merge into `repeaters.json`), download `user.csv` again, refresh the FCC FM list |
| `--no-repeaterbook` | build without RepeaterBook: no token needed, no FM repeaters |
| `--no-llm` | deterministic only: no `claude -p` calls, cached answers are not read either |
| `--audit` | ask a model to review the output into `AUDIT-llm.md` (advisory) |
| `--no-contacts` | skip the radioid contact database (about 320000 rows, 500000 fit on the radio) |
| `--no-fm-broadcast` | skip the FCC FM broadcast list |
| `--write A\|B` | after a good build, program that radio over USB (see below); an agent runs it only when the user said so for that radio |
| `--port PATH` | serial port for `--write` (default: the only `/dev/cu.usbmodem*`, an error when there are none or several) |
| `--with-contacts` | with `--write`: also send the DMR contact database (slow, off by default) |
| `--verify-contacts` | with `--with-contacts`: read the contacts back and compare (slow, off by default) |
| `--out DIR` | output directory (default `personal/out`) |
| `--config PATH` | config file (default `personal/codeplug.json`) |
| `--repeaters PATH` | merged repeater file (default `personal/repeaters.json`) |

## Config

`codeplug/codeplug.example.json` is the committed template and holds every default. `personal/codeplug.json`
holds the real values. Keys missing from the personal file fall back to the template, nested objects merge key by key, a
list or scalar replaces the template value, and a `null` deletes a template key (use it when you rename a zone).
Both radios share everything except `radios.A|B`.

| Key | Controls |
|---|---|
| `callsign`, `ham_dmr_id` | your call (channel Radio ID, APRS call) and DMR id |
| `home.lat`, `home.lon`, `radius_mi` | where you are; repeaters farther than the radius are left out; distance ordering |
| `bm_aprs_repeater` | callsign of the BrandMeister repeater that carries digital APRS; empty builds no dedicated BM APRS channel (every BM channel beacons on its own) |
| `radios.A\|B.home_id`, `.aprs_ssid` | per-radio private-call id and APRS SSID |
| `zones.order` | zone names in radio order; also the order of the channel number blocks |
| `zones.roles` | which zone name plays which role: `home`, `aprs`, `bm`, `local`, `fm`, `gmrs`, `simplex` |
| `zones.sorted_by_distance` | zones sorted nearest first (ties by frequency); their scan lists are the nearest `scan_list_cap` |
| `zones.exclude_roaming` | zones whose channels get Exclude Roaming on |
| `zones.max_channels`, `zones.scan_list_cap` | radio limits per zone and per scan list |
| `zones.scan_revert_channel` | channel the radio lands on when a scan stops: `Last Called` stays on the channel that was last active, `Selected` goes back to the zone's channel (also `Selected + TalkBack`, `Last Used`) |
| `zones.block` | channel number blocks: `first_no`, `min_size`, `growth`, `max_no`; a zone's block is `max(min_size, roundup(growth x count, min_size))` |
| `zones.default_channel` | channel that A and B select when a zone opens, by callsign and rx (default: the zone's first channel) |
| `zones.startup` | startup zone and channel for A and B, and the fallback B when the APRS repeater is missing |
| `static_channels` | channels that are not derived from repeater data, per zone: Q&A, APRS analog, GMRS 1-22 and 15R-22R, MURS, SIMPLEX, NOAA. Optional keys per channel: `aprs` (APRS Report Type, `Digital` needs `aprs_report_channel`), `aprs_rx` (APRS RX on), `aprs_report_channel` (1 or 2, default 1), `sms_confirmation` |
| `static_dmr_defaults` | fields a static channel gets with `"dmr": true` |
| `power.default`, `power.by_zone` | transmit power (`Low`, `Mid`, `High`, `Turbo`); the example uses `High`, and `Low` on MURS and GMRS 8-14; a channel may carry its own `power` |
| `names.width` | visible characters of a channel and contact name (15 measured, 16 stored) |
| `names.min_city`, `names.city_abbreviations` | shortest city part and the known short forms |
| `names.home_contact_prefix` | `Q&A-` for the A/B private-call contacts (radio id list, talkgroup list of the other radio, friend entry) |
| `aprs` | digital APRS contact name and id, channel name, auto TX interval index (4 = 120 s). DMR BM channels send the beacon on their own slot |
| `aprs.home_report` | `{channel, slot}`: Digi GPS report channel 2 sends a private call to the other radio's `home_id` on that channel and slot, so each radio's Digi GPS beacon reaches the other one. The channel must be D-Digital or D+A TX D |
| `talkgroups.favourites`, `.regional`, `.extra_contacts`, `.private_contacts` | talkgroups every receive group gets, regional set for slot choice, extra group contacts, fixed private contacts |
| `talkgroups.bm_default_tg` | talkgroup that BrandMeister channels transmit on |
| `talkgroups.bm_prefix`, `.bm_names`, `.fixed_names` | BrandMeister name prefix, curated short names, names for non-network talkgroups |
| `talkgroups.names` | full-name overrides `{id: name}` that beat every other naming rule (cryptic BrandMeister names) |
| `talkgroups.list_order` | order of the talkgroup list: `other_home`, `group:<id>`, `private:<id>`, `favourites`, `aprs_contact`, `rest` (sorted by name); leftovers follow |
| `keys` | programmable keys `pf1_short pf2_short pf3_short p1_short p2_short` and the `_long` ones, each a function name of `KEY_FUNCTION_D878UVII` in `anytone-lib/src/constants.cpp`; unknown names fail the build |
| `talkgroups.network_short_names`, `.network_prefix` | short names and prefixes of other networks (`NYD Metro 444`) |
| `networks` | network labels, order and rank, per-network talkgroup plans, main talkgroup per slot and preference |
| `roaming` | roaming zone name, member cap, zones that feed it |
| `radio_settings` | `settings.json` keys applied to both radios (repeater check, GPS, SMS format, APRS channel) |
| `sources.precedence` | which source wins a field: BrandMeister API, dmr_plans, radioid, RepeaterBook, LLM |
| `llm.models`, `llm.review_model`, `llm.min_confidence` | models tried in order, the audit model, acceptance threshold (0.7) |
| `fm_broadcast` | FCC states, radius in km, maximum stations (100) |
| `contacts` | `min_entries` (contacts-tool needs 100000) and `max_entries` (500000, the build fails above) |

Static channel fields: `name`, `rx`, `tx` or `tx_offset_mhz`, `bw`, `dec`, `enc`, `squelch`, `power`, `prohibit`, `excl`,
`dmr`, plus `contact` (`private:other_home` or `tg:<id>`) and `radio_id` (`{home}` or `{call}`) for DMR channels.

## Talkgroup names and the contact lists

A talkgroup nobody names (no BrandMeister or plan name) is named after the repeaters that carry it statically: one callsign
gives `<CALL> <city>`, several give `<nearest CALL>+<other callsigns>` (`W2NJR+2`). Named talkgroups use the BrandMeister
short name with `bm_prefix`, or the network prefix (`NYD Metro 444`). Each radio's talkgroup list holds the other radio
(`Q&A-B` on A) and never itself. The same name also sits in the radio's digital contact database as the friend entry: that is
a different list on the radio, and the friend flag needs it. The radio id list holds both ids on both radios.

## Adjust common things

| Want | Edit |
|---|---|
| add a channel | append an object to `static_channels.<zone>` |
| change the default channel of a zone | `zones.default_channel` (repeater zones) or reorder `static_channels.<zone>` |
| change transmit power | `power.default`, `power.by_zone.<zone>`, or `power` on one static channel |
| add a zone | add its name to `zones.order` and its channels to `static_channels.<zone>` |
| rename a zone | change `zones.order`, `zones.roles`, `zones.startup`, `zones.exclude_roaming` and the `static_channels` key (`null` on the old key) |
| shorter or longer names | `names.width`; add short forms to `names.city_abbreviations` |
| other startup channel | `zones.startup` |
| change a programmable key | `keys.<slot>` to a function name |
| other talkgroup names | `talkgroups.bm_names`, `network_short_names`, `network_prefix` |

## Outputs

`personal/out/` holds, per radio in `A/` and `B/`: `channels.csv`, `zones.csv`, `scanlists.csv`, `talkgroups.csv`,
`radio_ids.csv`, `rxgroups.csv`, `roaming_channels.csv`, `roaming_zones.csv`, `friends.csv`, `order.csv`,
`settings.json`, `codeplug.atd`, `fields.txt` (decoded values), `build.log`, `dryrun.log`, `summary.txt` (zones, power,
channel blocks, skipped repeaters, RepeaterBook links). Shared: `contacts.csv`, `fm_broadcast.csv`, `AUDIT.md` (checks and decisions),
`AUDIT-llm.md` (advisory review), `MANIFEST.json` (sha256 of every input, the generator commit and source hash, the LLM
cache keys used).

## Write a radio

    python3 codeplug/make_codeplugs.py --write A [--port PATH] [--with-contacts [--verify-contacts]]

The build runs first; a failed dryrun or audit stops before the radio is touched. Then, for radio A (or B):

1. wait up to 120 s for the port (the radio takes a while to boot)
2. back the radio up: `anytone-cli read` into `personal/backup-<date>-<radio>.atd`
3. `anytone-cli write --yes`
4. the radio restarts and drops off USB: wait for the port to disappear, reappear, then settle 10 s; after 120 s without it
   the run prints `power-cycle radio A` and keeps waiting up to 5 more minutes
5. with `--with-contacts`: `contacts-tool write`, the same restart wait; with `--verify-contacts` also `contacts-tool verify` (must report `mismatching 0`)
6. read the radio back with `anytone-cli read` into a temp file and compare its decoded fields with the built file; the
   run prints `OK` or the differing fields and exits non-zero on a difference

Connect one radio at a time. A failure after step 3 names the backup file to restore. The sequencing lives in
`radio_write.py`; `test_radio_write.py` drives it with a fake port watcher and command runner.

## Tests

    for t in test_make_codeplugs test_plan_rules test_names test_tg_names test_keys test_contacts test_config test_radio_write test_dedupe test_fetch_repeaterbook; do
      python3 codeplug/$t.py; done
    bash cps/tests/cli_roundtrip/run.sh build/cli/anytone-cli

`test_make_codeplugs` builds twice and asserts byte-identical output. `test_config` asserts that config changes take effect
and that the generator modules repeat no template decision.

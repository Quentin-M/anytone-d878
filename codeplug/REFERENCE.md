# AT-D878UVII (FW 4.00) fixed-channel reference, NYC / NJ

Scope: non-repeater channels and radio features. Facts carry an inline source. "Not found" marks gaps. "Inference" marks reasoning that no source states.

## 1. GMRS

### 1.1 Channels, power, bandwidth

Rules: [47 CFR 95.1763](https://www.ecfr.gov/current/title-47/part-95/section-95.1763) (channels), [95.1767](https://www.ecfr.gov/current/title-47/part-95/section-95.1767) (power), [95.1773](https://www.ecfr.gov/current/title-47/part-95/section-95.1773) (bandwidth). The CFR gives frequencies only. The channel numbers 1-22 are the radio-industry convention, not in the CFR.

| Ch | Output MHz | Class (CFR) | Power limit | Bandwidth | Repeater input |
|---|---|---|---|---|---|
| 1 | 462.5625 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 2 | 462.5875 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 3 | 462.6125 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 4 | 462.6375 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 5 | 462.6625 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 6 | 462.6875 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 7 | 462.7125 | 462 interstitial | 5 W ERP | 20 kHz | none |
| 8 | 467.5625 | 467 interstitial, handheld only | 0.5 W ERP | 12.5 kHz | none |
| 9 | 467.5875 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 10 | 467.6125 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 11 | 467.6375 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 12 | 467.6625 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 13 | 467.6875 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 14 | 467.7125 | 467 interstitial | 0.5 W ERP | 12.5 kHz | none |
| 15 | 462.5500 | 462 main | 50 W (mobile/base/repeater) | 20 kHz | 15R 467.5500 |
| 16 | 462.5750 | 462 main | same | 20 kHz | 16R 467.5750 |
| 17 | 462.6000 | 462 main | same | 20 kHz | 17R 467.6000 |
| 18 | 462.6250 | 462 main | same | 20 kHz | 18R 467.6250 |
| 19 | 462.6500 | 462 main | same | 20 kHz | 19R 467.6500 |
| 20 | 462.6750 | 462 main | same | 20 kHz | 20R 467.6750 |
| 21 | 462.7000 | 462 main | same | 20 kHz | 21R 467.7000 |
| 22 | 462.7250 | 462 main | same | 20 kHz | 22R 467.7250 |

Facts that change a codeplug:

- Channels 1-7 are interstitial 462 channels capped at 5 W ERP, not full power. Only 15-22 are main channels. 95.1767(a) lists the 50 W cap for mobile, repeater and base stations (15 W fixed) and names no separate handheld cap on main channels. Handheld power on mains is therefore bounded by certification, not by 95.1767(a).
- 467 main frequencies (15R-22R) are repeater inputs. Handhelds may transmit there "only when communicating through a repeater station or making brief test transmissions" (95.1763(c)).
- 467 interstitial (8-14) are handheld-only, 0.5 W ERP (95.1767(c)), 12.5 kHz (95.1773(b)).
- The D878UVII offers 12.5 kHz and 25 kHz channel widths. Use 25 kHz on 1-7 and 15-22 (nearest to the 20 kHz limit) and 12.5 kHz on 8-14. Deviation adjustment is not exposed (not verified).

### 1.2 Antenna: SignalStuff 19 inch Signal Stick

What SignalStuff publishes:

- 1/4 wave on 2 m, 3/4 wave on 70 cm ([SWR FAQ](https://signalstuff.com/support/swr-results/)).
- "Signal Sticks perform adequately on GMRS" with less gain than some commercial antennas ([GMRS support page](https://signalstuff.com/support/does-it-work-with-my-non-ham-radio/)).
- The dual-band 19 inch stick "works well for GMRS and MURS, though not perfectly". In theory trim it 1.1 inch for GMRS. Trimming voids the warranty, and they advise trying it as-is first (SignalStuff FAQ, [signalstuff.com/support](https://signalstuff.com/support/)).
- SignalStuff advises against trusting bench SWR, since the reading depends on coax, meter and hand position ([SWR FAQ](https://signalstuff.com/support/swr-results/)).

Not found: any published SWR sweep or SWR at a GMRS frequency for the 19 inch stick. The chart image referenced in search results (`signalstuff.com/wp-content/uploads/2016/05/g.png`) returns 404. A search for third-party sweeps found none for this antenna.

Inference: the antenna is 3/4 wave on 70 cm and SignalStuff says it must be shortened to match GMRS, so its resonance sits below 462 MHz. GMRS channels nearer 450 MHz match best, which makes the lowest main channel the best fit.

**Pick: channel 15, 462.5500 MHz** (main channel, lowest GMRS frequency, closest to the 70 cm design band).

- Full-power main channel, 20 kHz.
- It is also the 15R repeater output (input 467.5500). Simplex there can key into repeater users nearby, so use a DCS code and short transmissions. Whether NYC has active 15 repeaters: not checked.
- Fallback: 462.5625 (ch 1) is 12.5 kHz closer to resonance but capped at 5 W ERP.
- A NanoVNA sweep of the antenna on the actual radio would settle it. Nothing published does.

### 1.3 DCS code

Pick **D411N**, fallback **D664N**.

Reasoning (inference, no usage statistics for NYC were found):

- Cheap radios default to the first and last codes in the standard list, D023 and D754 ([Garmin RINO DCS chart](https://www8.garmin.com/manuals/webhelp/rino700/EN-US/GUID-2C7E22FE-5DF6-445C-B257-076024D2005D.html) puts D023 at index 1 and D754 at 74; [Baofeng default D023 reports via RadioReference](https://forums.radioreference.com/threads/tone-codes-used-on-frs-gmrs-murs-radios.323588)). Avoid the low-numbered codes that "code 1" users pick.
- D411 and D664 sit mid-list (index 42 and 66) and appear in the standard DCS table, so consumer FRS/GMRS radios can match them.
- DCS only mutes your receiver. Others still hear you, and you still hear them if the squelch opens without the code. It adds no privacy.

## 2. Legal checks

| Question | Answer | Citation |
|---|---|---|
| DMR / digital voice on GMRS | No. Only A1D F1D G1D H1D J1D R1D (data), A3E F3E G3E H3E J3E R3E (analog telephony), F2D G2D are authorized. DMR is 4FSK digital voice and matches none. Use is limited to "plain language voice". | [95.1771(b)](https://www.ecfr.gov/current/title-47/part-95/section-95.1771), [95.1731](https://www.ecfr.gov/current/title-47/part-95/section-95.1731). The mapping of DMR to a designator is inference. |
| APRS / data on GMRS | Only narrowly. Handhelds may send digital data with location info, a request for location, or a brief text to a specific GMRS or FRS unit, on 462 MHz channels (1-7 and 15-22), not 467 interstitial. AX.25 1200 bd AFSK (F2D) is on the emission list. Position beacons to the public internet via an APRS-IS iGate are outside the stated purpose. | [95.1731(d)](https://www.ecfr.gov/current/title-47/part-95/section-95.1731), [95.1773(c)](https://www.ecfr.gov/current/title-47/part-95/section-95.1773), [95.1771(b)](https://www.ecfr.gov/current/title-47/part-95/section-95.1771). The iGate point is inference. |
| Non-Part-95 ham radio (D878UVII) transmitting on GMRS | No. Every GMRS transmitter must be certified under Part 95 subpart E, and a radio with amateur capability or externally accessible programming cannot be certified. A Part 97-only radio is not certified for GMRS. RX is unrestricted. No Part 95 grant for the D878UVII was found, and the FCC grant database was not checked. | [95.1761(a),(c)](https://www.ecfr.gov/current/title-47/part-95/section-95.1761) |
| Other prohibitions that matter | No messages to amateur stations except emergencies, no coded messages ("10 codes" allowed), no continuous transmission. | [95.1733(a)](https://www.ecfr.gov/current/title-47/part-95/section-95.1733) |

Practical consequence: GMRS channels in this codeplug are legal to program for receive only. Transmit on them requires a certified GMRS radio and a GMRS license. Decide whether to keep any TX-enabled GMRS entries.

## 3. NOAA Weather Radio

Seven frequencies (MHz): 162.400, 162.425, 162.450, 162.475, 162.500, 162.525, 162.550 ([NWS NWR](https://www.weather.gov/nwr/)).

Transmitters from NWS station data ([CCL.js](https://www.weather.gov/source/nwr/JS/CCL.js), the file behind the NWS station list):

| Call | MHz | Site | Power | Covers (from the county list) |
|---|---|---|---|---|
| KWO35 | 162.550 | New York City, Empire State Building | 1000 W | New York, Kings, Queens, Bronx, Richmond, Nassau, Westchester, Rockland NY; Hudson (Weehawken), Bergen, Essex, Passaic, Union NJ |
| KZZ31 | 162.500 | Hardyston, Rudeville NJ | 1000 W | Bergen, Essex, Passaic, Union NJ; Rockland NY |
| WXJ42 | 162.400 | Meriden, West Peak CT | 500 W | Nassau NY |
| WXM80 | 162.475 | Riverhead NY | 500 W | Nassau NY |
| WXM60 | 162.450 | Southard, Howell Township NJ | 300 W | Union NJ |

Weehawken (Hudson County) lists only KWO35. Program 162.550 as the primary WX channel, 162.500 as the backup. Whether the D878UVII receives 162 MHz in a stock VHF channel: not verified here.

## 4. Simplex

### 4.1 Analog FM, US band plan

From the [ARRL band plan](https://www.arrl.org/band-plan):

- 2 m: 146.52 MHz National Simplex Calling Frequency inside the 146.40-146.58 simplex segment. A second simplex segment is 147.42-147.57. The note says 146.40 is a repeater input in some areas.
- 70 cm: 446.00 MHz national simplex frequency. 445-447 is shared "(local option)" between auxiliary and control links, repeaters and simplex.
- 144.90-145.10 is weak signal and FM simplex, with packet around 145.01-.09.
- 223.500 is the national 1.25 m FM calling frequency per regional coordinators, but the ARRL plan does not list it.
- NYC/NJ regional coordination (for example local use of 446.xxx or 147.42-147.57 channels): not found. Local coordination overrides the national plan.

### 4.2 DMR simplex (Americas)

Convention: CC1, TS1, TG99 "Simplex", channel mode simplex/DMO ([evoham list](https://evoham.com/dmr-simplex-frequencies/), [RadioReference thread](https://forums.radioreference.com/threads/dmr-simplex-channels.476287/), [rats.net codeplugs](https://codeplugs.rats.net/help/simplex)).

| MHz | Note |
|---|---|
| 441.0000 | 70 cm DMR simplex. A local band plan reported it as a remote-control frequency with no voice (RadioReference), so check NYC/NJ coordination. |
| 446.5000 | 70 cm DMR simplex. OneSDR lists TS2 for this one, which differs from the TS1 convention. |
| 446.0750 | special events calling |
| 145.5100, 145.7900 | 2 m DMR calling frequencies listed for Region 2 |
| 223.4000 | proposed calling frequency |

On AnyTone set the channel's DMR mode to simplex (DMO) and give the channel a contact TG99 (a NONE contact transmits no audio). 446.000 is the analog national simplex frequency, and one poster calls DMR there "obnoxious" to FM monitors.

### 4.3 Band plan used to name simplex nodes and flag splits

Offsets are never inferred: every repeater is programmed exactly as its source lists it (`dmr_plans.json` values come from cited pages). `bandplan.py` only decides which rx == tx records get the ` S` simplex suffix and which splits are logged as nonstandard. Segments are MHz, inclusive, from the [ARRL band plan](https://www.arrl.org/band-plan).

| Segment | ARRL band plan entry |
|---|---|
| 144.90-145.10 | weak signal and FM simplex |
| 145.50-145.80 | miscellaneous and experimental modes |
| 146.40-146.58 | simplex, 146.52 national calling frequency |
| 147.42-147.57 | simplex |
| 445.90-446.20 | the plan lists only 446.00 as the national simplex frequency; the wider range is the owner's rule |

Rules applied to a record:

- rx == tx and RepeaterBook offset `s`, or rx inside a segment above: simplex node, name ends in ` S`.
- rx == tx anywhere else: programmed as listed (same rx and tx), plain name. DMR ones use simplex mode.
- A split other than 600 kHz or 1 MHz (2 m) or 5 MHz (70 cm): kept, logged in AUDIT.md as "nonstandard split, kept". BrandMeister API records are authoritative and not checked.
- A tx outside 144-148 / 420-450 MHz (the radio must not or cannot transmit there): skipped and logged.

## 5. BrandMeister APRS, SMS, roaming on FW 4.00

FW 4.00 (2025-08-15) removes the Satellite function and fixes APRS download in the CPS. Stay on V3.08N only if you need Satellite ([Bridgecom change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf)). CPS field names below come from the [dmr-tools codeplug map for FW 4.00](https://dmr-tools.github.io/codeplugs/d878uv_4.00.html). Exact CPS menu labels were not checked in the live CPS.

### 5.1 Digital APRS to BrandMeister (positions)

1. SelfCare at brandmeister.network: set Brand to "Chinese Radio" (or "Motorola"; sources differ), and set the APRS callsign with an SSID, for example `CALL-7` (`-7` is the handheld convention). Optionally enable text capture so the network holds messages while the radio is off. Sources: [Techwolf12](https://techwolf12.nl/blog/dmr-setup-anytone-d878uv-aprssms/), [MichiganOne](https://michiganonedmrtech.net/brandmeister-selfcare-codeplug-settings-for-sms-text-messaging/), [acceptdefaults](https://acceptdefaults.com/2022/07/28/smsc-on-brandmeister-dmr/).
2. CPS, Optional Setting: GPS on, SMS format `M-SMS`. FW 3.03 added "Text Capture on BM" support ([change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf)).
3. CPS, APRS, Digital: configure Report Channel 1 (8 are available). Destination is the BM APRS gateway ID as a **Private Call**: first three digits of the BM master ID plus 999, so `310999` for US masters ([coloradodigital](https://coloradodigital.net/?p=660), [m5mat](https://www.qsl.net/m5mat/gps-and-sms-messaging-via-aprs-on-motorola-mototrbo-radios.html), [New England Digital Radio](https://newenglanddigitalradio.com/wordpress/index.php/aprs-setup-anytone-d878uv/)). The report channel can be a fixed channel, VFO A/B, or "current". Time slot options: channel slot, TS1, TS2.
4. On each digital channel that should beacon: APRS Report Type = Digital, Digital APRS Report Channel = 1. The per-channel PTT mode (Off/On) enables beaconing at PTT.
5. Interval: the CPS exposes auto TX intervals under APRS. The digital-specific interval field name and range were not found for FW 4.00.
6. Leave "APRS Receive" (Digi APRS RX) off on channels where you want SMS. Users report it can break SMS receive ([Techwolf12](https://techwolf12.nl/blog/dmr-setup-anytone-d878uv-aprssms/)).
7. Verify on aprs.fi. BrandMeister gateway outages dropped DMR positions from aprs.fi in January and April 2025 ([aprs.fi group](https://groups.google.com/g/aprsfi/c/J6aj97PJSrA)).

Notes on 5057 and 262993:

- 5057 is not documented as an APRS destination. The BM position-to-APRS tool treats IDs 5050-5059 as location-service IDs that pick the APRS symbol (5057 would be the ID7 walking-person symbol) and applies only with multiple service IDs ([bm-pos2aprs README](https://github.com/BrandMeister/bm-pos2aprs)). Use xxx999 as the destination. The BM APRS wiki page itself could not be fetched (bot block), so the DMR ID to callsign/SSID mapping was taken from the SelfCare guides above.
- 262993 is the BM information service (GPS, WX), not the APRS gateway ([coloradodigital](https://coloradodigital.net/?p=660)). 262995 is the SMSC and 262994 the pager/DAPNET service ([acceptdefaults](https://acceptdefaults.com/2022/07/28/smsc-on-brandmeister-dmr/)).

### 5.2 DMR ID to APRS callsign and SSID

SelfCare holds one APRS callsign-with-SSID per DMR ID, entered by hand. BM does not derive the SSID from the DMR ID suffix in anything found. Two radios with separate DMR IDs each get their own SelfCare entry, for example `CALL-7` and `CALL-9`.

### 5.3 SMS

Send everything as a **Private Call** text. Keep text under 96 characters (BM recommendation; 127 on short mode, 256 max) per [acceptdefaults](https://acceptdefaults.com/2022/07/28/smsc-on-brandmeister-dmr/).

1. Radio to radio: Private Call to the other radio's DMR ID. Key PTT once first so the network has heard you ([MichiganOne](https://michiganonedmrtech.net/brandmeister-selfcare-codeplug-settings-for-sms-text-messaging/)). With text capture on, BM holds messages for a radio that is off.
2. Radio to an APRS user: Private Call to `310999`, body `CALL-SSID message`, for example `M5MAT-10 Hello` ([m5mat](https://www.qsl.net/m5mat/gps-and-sms-messaging-via-aprs-on-motorola-mototrbo-radios.html)). Alternative: Private Call to `262995` with `CALL message`.
3. To receive APRS messages and SMSC replies, send to `262995` once: `CONFIG ON`, `CONFIG SHORT`, `CONFIG DELAY 10`, then `DIRECT ON` (delivers right after your radio sends an APRS position). `INBOX` and `GET n` read stored mail ([Techwolf12](https://techwolf12.nl/blog/dmr-setup-anytone-d878uv-aprssms/), [acceptdefaults](https://acceptdefaults.com/2022/07/28/smsc-on-brandmeister-dmr/)). AnyTone radios may miss SMS during hang time and cannot take long messages.
4. Phone: `SMSGTE @<number> <text>` to the APRS gateway ID. Register with `SMSGTE #mynumber add <number>` ([coloradodigital](https://coloradodigital.net/?p=660), Techwolf12).
5. In an APRS client, message the SelfCare callsign-SSID; BM delivers it to the radio ([BM APRS wiki via search summary](https://wiki.brandmeister.network/index.php/APRS)).

### 5.4 Notify when the other radio comes online

Nothing native on the radio. The firmware has no buddy or presence alert. Workarounds: watch the other callsign-SSID on aprs.fi, or BrandMeister Last Heard for the DMR ID (not tested, no alert feature found). The "SMS alert" setting only signals incoming texts.

### 5.5 Roaming (repeater search)

Two separate features.

Auto Roaming (repeaters, DMR). Setup order from the codeplug fields ([dmr-tools](https://dmr-tools.github.io/codeplugs/d878uv_4.00.html)) and RT Systems definitions ([article](https://rtsystems.freshdesk.com/support/solutions/articles/72000632651-dmr-auto-repeater-preferences)):

1. Build the Roam Channel list (up to 250: RX, TX, optional CC and slot override, name).
2. Build a Roam Zone from up to 64 roam channels and name it.
3. Optional Setting: Auto Roaming = On, Roaming Zone = that zone.
4. Timed Roaming Start = "Out of Range" (start on an out-of-range event) or "Fixed Time" (every n minutes, period 1+ minutes).
5. Repeater Check = On, interval 5-50 s, retry count 3-5. The radio periodically checks for a nearby repeater and starts roaming after failed retries.
6. Out-of-range notify = Off, Tone or Voice, repeat count 1-10. The voice alert was broken until V3.08N, so FW 4.00 includes the fix ([change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf)).
7. Roaming delay ("Roaming Effect Wait") 0-30 s before switching to a stronger repeater.
8. Per channel, "exclude from roaming" removes it from the cycle.

How it chooses: BridgeCom says it moves to the "strongest and closest" repeater ([BridgeCom](https://www.bridgecomsystems.com/blogs/bridgecom-tx-rx-blog/what-is-the-roaming-feature)). A RadioReference user reports it does not pick the closest one and that some repeaters do not send the roaming beacon ([search summary of the thread](https://forums.radioreference.com/threads/digital-roaming.482504)). No source documents RSSI thresholds. Whether NYC/NJ repeaters send the roaming beacon: not found.

GPS Roaming (from FW 2.03): up to 32 entries, each a lat/lon point plus radius that switches to a named zone while the GPS fix is inside it. Requires GPS on and GPS Roaming on. Enabling it turns the sub band off by default ([change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf)).

Recipe for "search for a working repeater when out of range": Auto Roaming On + Start = Out of Range + Repeater Check On + Notify Tone or Voice.

## 6. Analog APRS on 144.390

The assumption that the radio cannot decode analog APRS is wrong. The AT-D878UVII (the unit with the APRS+BT board, which "PLUS" refers to) decodes analog APRS since FW 2.01b. It shows callsign, coordinates, bearing, distance and digipeater path, and keeps a log at Menu, APRS, Ana APRS Info ([change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf), [BridgeCom APRS RX setup](https://support.bridgecomsystems.com/anytone-at-d878uvii-aprs-rx-setup)). Whether a non-PLUS D878UVII has the APRS board: not found.

Setup:

1. Channel: analog, 144.390 MHz simplex, matching tone settings.
2. CPS APRS, Analog: Receive Allow = On. Leave the callsign filter empty to show all (filter entries restrict to listed call-SSID). Optional: PASS ALL (shows packets that fail the CRC) and APRS Verify.
3. For TX: analog APRS frequency list (8 entries), TX delay, bandwidth, path (for example WIDE1-1,WIDE2-1), manual and auto TX interval (auto in 30 s steps). On the channel set APRS Report Type = Analog, PTT mode Start or End of Transmission, and the report frequency index.
4. FM APRS SMS between two AnyTone radios on analog works from FW 2.03 (Menu, APRS, APRS SMS). The receiver needs matching frequency and tone and APRS RX on.

Location sharing via 144.390 needs an iGate in range to reach APRS-IS or aprs.fi. Radio-to-radio positions between the two radios work with no iGate. NYC iGate coverage: not checked.

## 7. Not possible or not found on this radio

- GMRS: no certified TX path for DMR, no internet APRS, no certification of this radio (section 2).
- Presence or "online" notification between two radios: not available.
- BM APRS wiki (wiki.brandmeister.network) blocks automated fetches, so the SSID mapping rests on SelfCare guides.
- SignalStuff SWR at 462 MHz: not published.
- NYC/NJ-specific simplex coordination and DMR 441.000 acceptability: not found.
- Digital APRS interval field name and range for FW 4.00: not found.

## 8. Channel name display

What is documented:

- Storage: 16 characters per channel name. The CPS and the radio store 16 bytes ([k7abd config builder](https://www.k7abd.net/anytone-config-builder/advanced-options.html): "the Anytone radios support only 16 character channel names"; a [RadioReference thread](https://forums.radioreference.com/threads/anytone-at-d868.361206/) says the same for channel and scan list names of the D868). Zone names may be shorter, not verified.
- Manual A12 ([AT-D878UV PLUS manual](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/User%20Manuals/AT-D878UV(PLUS)%20user%20manual%20A12%20230429.pdf), sections 5.3 and 7 "Display Func"): "Ch. Name" shows the channel name or the frequency of the current channel; with two channels on screen "the channel with bold characters is the main channel"; Sub Channel On shows both channels. The manual gives no character count, says nothing about scrolling or truncation, and has no font-size setting. Only colours are settable (CHG Font Color, CH Color A/B, Zone Color A/B).
- Screen and fonts: full-screen bitmaps for the D878 are 128 x 160 pixels, and the firmware holds five bitmap fonts: 8x5 (tiny), 12x10 (medium), 16x16 (main), 24x12 (VFO digits), plus an unused 24x16 ([VK7ZJA mods and information, D868/D878](http://www.radiomanual.eu/schemi/Vari/Alinco_DJ-MD5_AnyTone_AT-868UV_AT-D878UV_AT-D878UV-2_Btech_DMR-6X2_mods_and_information_VK7ZJA_2022.pdf), section "Changing the display font"; the sizes are listed for the 868 v2.33 firmware).

Not found in documentation: any source that states how many characters of a channel name the main screen shows, whether a name scrolls or is cut, or whether bold or dual-watch layout changes the width. The two ham forums searched (groups.io ANYTONE-878, RadioReference) have no report.

Consistent with the measurement: a 16 pixel high main font has 8 pixel wide ASCII cells, so a 128 pixel wide screen holds 16 characters, equal to the storage limit. The bold main channel and the sub channel rows are not documented to use a smaller font.

Measurement: the user counted 15 to 16 visible characters of a channel name on the radio. `names.py` sizes names to `WIDTH = 15`, the lower end of that count; storage (16) is never exceeded. Talkgroup (contact) names use the same width.

Naming scheme: `CALL City` (city shortened by `names.short_city`), DMR channels end in ` 1` or ` 2` for the slot, simplex nodes in ` S`. The full callsign and city of every channel are in AUDIT.md.

## 9. MURS and transmit power

Sources: [47 CFR 95.2763](https://www.ecfr.gov/current/title-47/section-95.2763) (MURS channels and bandwidth), [47 CFR 95.2767](https://www.ecfr.gov/current/title-47/section-95.2767) (2 W transmitter power limit), [47 CFR 95.1767](https://www.ecfr.gov/current/title-47/section-95.1767) (GMRS power: 5 W ERP on 462.5625-462.7125 channels 1-7, 0.5 W ERP on 467.5625-467.7125 channels 8-14, 50 W on 462.550-462.725 channels 15-22).

| MURS channel | MHz | bandwidth |
|---|---|---|
| 1 | 151.820 | 11.25 kHz, programmed 12.5K |
| 2 | 151.880 | 11.25 kHz, programmed 12.5K |
| 3 | 151.940 | 11.25 kHz, programmed 12.5K |
| 4 | 154.570 | 20 kHz, programmed 25K (wide allowed) |
| 5 | 154.600 | 20 kHz, programmed 25K (wide allowed) |

Power levels of the radio: Low, Mid, High, Turbo (`Constants::TX_POWER`). The example config programs High, and Low on MURS (2 W cap) and GMRS 8-14 (0.5 W ERP cap). GMRS 1-7 are capped at 5 W ERP. NOAA is receive only (transmit prohibited).

## 10. Mixed mode, SMS, hot keys

Sources: [manual A12](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/User%20Manuals/AT-D878UV(PLUS)%20user%20manual%20A12%20230429.pdf) (page numbers are the printed ones), [D878UVII change log](https://support.bridgecomsystems.com/hubfs/Tech%20(AnyTone)/AT-D878UVII/Change%20Log%20-%20D878UVII%20FW_CPS.pdf), [dmr-tools codeplug map FW 4.00](https://dmr-tools.github.io/codeplugs/d878uv_4.00.html), [RT Systems hot key article](https://rtsystems.freshdesk.com/support/solutions/articles/72000637369-dmr-hot-key-settings), [AesApp CPS manual](https://cps.aes.app/manual/en/dmr-basics).

### 10.1 Mixed channel types "A+D TX A" and "D+A TX D"

Verified (manual p.29, "Channel Type"):

- A+D TX A: "Mixed analog, allow receive analog and digital signal, TX is analog."
- D+A TX D: "Mixed digital, allow receive analog and digital signal, TX is digital."
- Switch ChType key cycles Analog, Digital, Ana+Dgi, Dgi+Ana.
- The codeplug stores it as the 2 bit channel mode: 0 FM, 1 DMR, 2 "FM + DMR RX", 3 "DMR + FM RX" (dmr-tools).
- FW history: V3.07 broke A+D and D+A (nothing received, even analog monitor); fixed in V3.08N and kept in V4.00. V2.03 fixed an echo when transmitting analog on an A+D channel (change log).
- AesApp: Reverse acts on A-Analog and A+D TX A only; Busy Lock follows the TX mode; D+A TX D needs a Radio ID like a digital channel.

Not documented anywhere found (needs a bench test with the second radio):

- Whether DMR private calls, SMS (data), call alert and APRS data are decoded on a mixed channel, or only voice.
- Which colour code, slot and receive group apply to the DMR side (expected: the channel's own fields, as the CPS keeps them for a mixed channel).
- Squelch or detection delay in mixed mode.
- Whether SMS or a hot key call sent while on "A+D TX A" goes out as DMR or is blocked. By the definition TX is analog, so DMR TX is expected to be blocked.

Related manual facts: "SMS Forbid" is a per channel switch (Chan Set item 22, CPS Channel tab since FW 1.17); "DataAck Forbid" ignores repeater data requests; "Slot Suit" receives both slots and answers on the slot heard; "Double Slot" with equal TX and RX frequency uses the slot set on the channel.

### 10.2 Which channel a manual SMS or hot key call uses

Not found in the manual, the change logs or forums. The manual says the main channel is the bold one and that Sub PTT (PF1 to PF3 only) starts a call on the sub channel; SMS has no such key. Expected: the main channel only. Bench test needed.

### 10.3 Hot keys

Verified:

- CPS Hot Key tab has 18 entries: Hot Key 1 to 6 (bound to PF/P keys via Optional Setting, Key function, or radio Menu, Settings, Radio Set, Key) and Func Key + 0 to 9, *, # (manual p.12, section 4.4).
- Func Key + digit: hold the Menu key (the single dash key under the LCD, icon printed in section 4.4 and the key diagram p.9) until the display shows "Next Please Press Dial Key", then press the digit.
- Entry fields in the codeplug (dmr-tools): Type Call or Menu; Menu item (None, SMS, New SMS, Hot Text, Inbox, Outbox, Contacts, Manual Dial, Call Log, Dialed, Received, Missed, Zone, Radio Settings, Channel Settings); Call Type FM or DMR; DMR Call Type Off, Group Call, Private Call, All Call, Hot Text, Call Tip, Status Message; Contact index; Message index (Hot Text or Status Message text).
- RT Systems: Hot Text and State Information need Mode Call, Call Type Digital.
- A digital call hot key "switch[es] the channel to the contact temporary" and returns to the original contact after the group or private call hold time (manual p.12). It changes the TX contact of the current channel, not the frequency or zone channel.

Uncertain:

- "Call Tip" is read as the call alert (the target beeps or vibrates and returns a success or fail message, manual section 6.2). Only the name and the menu route are documented, not the hot key.
- Whether Hot Text and Call Tip transmit at once or wait for PTT.

Library mismatch to fix: `anytone-lib/include/memory/hotkey.h` and `desktop/src/table_model/hotkey_key_table_model.cpp` label digi call type 4 as "Call Type" (firmware: "Call Tip"), leave values 1 and 2 (Private Call, All Call) blank and label 5 "State Information" (firmware map: "Status Message"). The editor delegate offers only "Analog" and "Digital" for that column.

### 10.4 BrandMeister disconnect (TG 4000)

- No built-in shortcut or menu on the radio.
- Disconnect is a group call to TG 4000; BridgeCom says the TG 4000 channel "can be programmed to any of the special buttons" ([BridgeCom](https://support.bridgecomsystems.com/tg-disconnect-disconnecting-from-dynamic-talk-groups)). A hot key Call, Digital, Group Call, contact TG 4000 fits the field model above (not run on a radio).
- A D578 user reported a "hotkey.csv error" when assigning TG 4000 ([BridgeCom blog comment](https://www.bridgecomsystems.com/blogs/bridgecom-tx-rx-blog/how-to-define-the-key-functions-on-the-anytone-878-578-radios)), likely an import issue with the contact index.
- Manual way: Menu, Talk Group, Manual Dial, enter 4000, switch to group call, key up.

# NY/NJ DMR networks (non-BrandMeister)

Researched 2026-12-12. Slot and talkgroup plans come from the cited pages and may lag reality; confirm on air before programming.

## Machine-readable repeater source

RadioID.net export: https://radioid.net/static/rptrs.json (public, ~6 MB, 11k repeaters). Fields: callsign, city, state, frequency (output), offset, color_code, ipsc_network, ts_linked, status. For NY and NJ the `ipsc_network` values seen include NY-DMR (20), NJ-TRBO (17), Bronx-TRBO (14) + "Bronx Trbo" (7), Interstate (8), GARA (8), MotoDMR (7), NEDECN (6), plus many BrandMeister spellings. The network field is free text, so normalize it. The `talkgroups` array is mostly empty, so talkgroup plans come from the pages below.

## Networks

| Network | Type | Where | Plan |
|---|---|---|---|
| NJ-TRBO (Tri-State) | c-Bridge, DMR-MARC partner | NJ, NY, PA, DE; sites Carmel NY, Westampton, Martinsville, Manahawkin, Warren (Montana Mtn) NJ, Boonton | see below |
| Bronx-TRBO | c-Bridge, DMR-MARC | Bronx, Westchester, Manhattan, N Queens, Nassau, CT, Hudson County NJ (N2AZT Cliffside Park) | TS1 TG 444 NY Metro systemwide; other TS1 talkgroups need PTT to activate; TS2 private |
| DMR-MARC | worldwide c-Bridge network | global | TG1 Worldwide, TG3 North America, TG13 English, TG3172 Northeast, TG3173 Mid Atlantic |
| TGIF | hotspot-centric, US-based | no NY/NJ repeater list found | master tgif.network:62031, TG 43389 slot 2 in club configs |
| FreeDMR | volunteer network | no NY/NJ repeater found | TG 91 is shared with BM and DMR-MARC |

## NJ-TRBO talkgroup plan

Source: https://www.radioreference.com/db/sid/8813 (page updated 2025-05-06)

- Full time: TG 2 Tri-State systemwide (slot 2); slot 1: TG 3 North America, TG 9 Local, TG 3134 NJ, TG 3136 NY, TG 3142 PA.
- On demand, slot 1, 10 minute timeout: 1, 13, 91, 93, 310 to 312 (TAC-310 stays inside NJ-TRBO), 315, 317, 913, 2350, 3100, 3172, 3174, 8951 to 8953, 9998 Parrot, 23550, 31121, 31124.
- 020 Project: TG 31340 CNJHAM (slot 1) at Martinsville and Montana Mtn.
- Bridge to BrandMeister: BM TG 31360 "NY-NJ-PA TriState" (API name) links to NJ-TRBO TG 2 (RepeaterBook states the link: https://www.repeaterbook.com/DMR/all_talk_groups.php). Yaesu users reach it via YSF reflector 09598.

## Notes

- NJ-TRBO and Bronx-TRBO repeaters use Motorola-style slot semantics: TS1 carries the regional and statewide groups, TS2 carries the Tri-State link (NJ-TRBO) or is private (Bronx-TRBO). Many sites are also on BrandMeister, so check `ipsc_network` per repeater.
- n2jti.net is named as the Tri-State website by the BrandMeister wiki; the BM wiki page https://wiki.brandmeister.network/index.php/TalkGroup/31360 blocked automated fetch.
- Bronx-TRBO sources: https://www.repeaterbook.com/repeaters/details.php?ID=16468&state_id=36 (N2YGI New Rochelle), https://www.repeaterbook.com/repeaters/details.php?ID=124&state_id=36 (NY4Z Midtown).
- DMR-MARC: https://dmr-marc.net (repeater list at /repeaters.html, talkgroup spreadsheet linked in FAQ).
- TGIF: https://tgif.network (no public repeater list API found; session API at tgif.network:5040/api/sessions is per-user).
- RepeaterBook lists NYC repeaters with network affiliation per entry: https://www.repeaterbook.com/repeaters/feature_search.php?state_id=36&type=DMR (not machine-readable without an API token).
- Older BM New York page (2018): https://wiki.radioreference.com/index.php/BrandMeister_New_York_Amateur_Repeater_Network

## Per-repeater plan sources (added 2026-12-13)

- NY Metro DMR / Bronx-TRBO per-repeater TG plans (club page, 2017 file name): http://nydmr.net/2017%20Repeater%20page.html (index http://nydmr.net/Metro%20DMR.html; HTTPS fails TLS, use HTTP).
- Interstate (WR3IRS) regional membership: http://www.broadsci.com/wr3irs/regional.html; Delaware Valley c-Bridge talkgroups: http://www.broadsci.com/wr3irs/delval_cb_tg.html (site certificate expired).
- N2FED / NJ2MC repeaters (TS1 TG 654): https://n2fed.net
- GARA (garanetwork.org) is an analog linked network; no DMR talkgroup plan is published there. Output: codeplug/dmr_plans.json.

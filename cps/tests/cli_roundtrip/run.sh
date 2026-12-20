#!/usr/bin/env bash
# Round-trip test of `anytone-cli build` inputs: every file flag must reach the radio image and decode back.
#   run.sh <anytone-cli> [baseline.atd]       baseline defaults to `anytone-cli new`
# Fails when a field is silently dropped (dryrun DROPPED/CHANGED), when an expected value is missing from the
# decoded image (a parser that sets nothing), or when a bad input is accepted.
set -u
CLI=${1:?usage: run.sh <anytone-cli> [baseline.atd]}
HERE=$(cd "$(dirname "$0")" && pwd)
IN=$HERE/inputs
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export QT_QPA_PLATFORM=offscreen
BASE=${2:-}
if [ -z "$BASE" ]; then "$CLI" new "$W/base.atd" >/dev/null 2>&1 || { echo "FAIL: cannot create baseline"; exit 1; }; BASE=$W/base.atd; fi

failures=0
fail(){ echo "FAIL: $*"; failures=$((failures + 1)); }
pass(){ echo "ok:   $*"; }

ALL=(--clear-channels --talkgroups "$IN/talkgroups.csv" --radio-ids "$IN/radio_ids.csv" --rxgroups "$IN/rxgroups.csv"
     --roaming-channels "$IN/roaming_channels.csv" --roaming-zones "$IN/roaming_zones.csv" --channels "$IN/channels.csv"
     --zones "$IN/zones.csv" --scanlists "$IN/scanlists.csv" --settings "$IN/settings.json" --contacts "$IN/contacts.csv"
     --fm-broadcast "$IN/fm_broadcast.csv" --hotkeys "$IN/hotkeys.csv" --sms "$IN/sms.txt")

# 1. build with every flag, applied settings diff is printed
"$CLI" build "$BASE" "$W/all.atd" "${ALL[@]}" >"$W/build.out" 2>"$W/build.err" || { fail "build with all flags: $(grep -v '^Skipping\|^CSV:' "$W/build.err" | head -5)"; }
grep -q '^setting optional.roaming_zone: .* -> 1 (WEST)' "$W/build.out" && pass "settings diff printed" || fail "settings diff missing"
grep -q '^prefab sms: 4' "$W/build.out" && pass "prefab sms counted" || fail "prefab sms not counted"
grep -q '^contacts: 2' "$W/build.out" && grep -q 'K2ABC' "$W/all.atd" && pass "contacts stored in the .atd" || fail "contacts not stored"

# 2. encode to a radio image, decode, compare; then assert the decoded values
"$CLI" dryrun "$W/all.atd" --fields --dump "$W/image.bin" >"$W/dry.out" 2>/dev/null; rc=$?
grep -a -E '^(DROPPED|CHANGED)' "$W/dry.out" | head -20
[ $rc -eq 0 ] && grep -a -q '^OK:' "$W/dry.out" && pass "dryrun round trip" || fail "dryrun round trip (exit $rc)"
while IFS= read -r line; do
  grep -a -qxF -- "$line" "$W/dry.out" || fail "missing after round trip: $line"
done < "$HERE/expected_fields.txt"
[ $failures -eq 0 ] && pass "all $(wc -l < "$HERE/expected_fields.txt" | tr -d ' ') expected fields present"

# startup selection sits where qdmr documents it (D878UV general settings 0x2500000: defaultChannels 0xd7, zone A/B 0xd8/0xd9,
# channel A/B 0xda/0xdb, default roaming zone 0xdc): on, SIMPLEX(0), DMR(1), W2ABC NYC(1), Bob Call(2), roaming WEST(1)
got=$(od -An -tx1 -j $((0x25000d7)) -N 6 "$W/image.bin" | tr -d ' \n')
[ "$got" = "010001010201" ] && pass "startup bytes at 0x25000d7: $got" || fail "startup bytes at 0x25000d7 are '$got', want 010001010201"

# channel DMR Mode is 0x21 bits 2-3 of each 0x40 entry at 0x800000 (128 per 0x40000 block) (0 DMO Simplex, 1 Repeater, 2 DCDM, 3 DCDM TS Split);
# 0x34 bit 1 (through mode) stays clear. Slots 102 Repeater, 103 DCDM TS Split, 301 DMO Simplex.
dmr_mode(){ echo $(( ($(od -An -tu1 -j $((0x800000 + ($1 - 1) / 128 * 0x40000 + ($1 - 1) % 128 * 0x40 + 0x21)) -N 1 "$W/image.bin") >> 2) & 3 )); }
through(){ echo $(( ($(od -An -tu1 -j $((0x800000 + ($1 - 1) / 128 * 0x40000 + ($1 - 1) % 128 * 0x40 + 0x34)) -N 1 "$W/image.bin") >> 1) & 1 )); }
got="$(dmr_mode 102)$(dmr_mode 103)$(dmr_mode 301) $(through 102)$(through 103)"
[ "$got" = "130 00" ] && pass "channel dmr mode bits: $got" || fail "channel dmr mode bits are '$got', want '130 00'"

# FW 4.00 reads channel 0x21 bit 0 as the time slot (0 TS1, 1 TS2) and bit 1 as SMS confirmation: the radio's channel
# menu writes bit 0 and then programs the call slot as bit0+1. Slot 102 is TS1 with SMS confirmation, 103 is TS2 without.
slot_bits(){ echo $(( $(od -An -tu1 -j $((0x800000 + ($1 - 1) / 128 * 0x40000 + ($1 - 1) % 128 * 0x40 + 0x21)) -N 1 "$W/image.bin") & 3 )); }
got="$(slot_bits 102)$(slot_bits 103)"
[ "$got" = "21" ] && pass "channel time slot is 0x21 bit 0, SMS confirmation bit 1: $got" || fail "channel 0x21 low bits are '$got', want '21' (TS2 = bit 0, SMS confirmation = bit 1)"

# Digi APRS report slots at 0x2501079.. hold 0 (keep the channel's slot), 1 (TS1) or 2 (TS2): FW 4.00 writes value-1 into
# the report channel's slot bit when the value is not 0. Inputs ask for Slot 2 and Slot 1.
got=$(od -An -tx1 -j $((0x2501079)) -N 2 "$W/image.bin" | tr -d ' \n')
[ "$got" = "0201" ] && pass "digital report slot bytes: $got" || fail "digital report slot bytes are '$got', want 0201"

# prefab SMS as the stock CPS writes them: bytemap 0x1640800 (100 bytes, 0x00 used, 0xff free, then zeros),
# linked list 0x1640000 (next at +2, 0xff after the last; own index at +3; free elements zero),
# bodies 0x2140000 (0x100 each)
got=$(od -An -tx1 -j $((0x1640800)) -N 6 "$W/image.bin" | tr -d ' \n')
[ "$got" = "00000000ffff" ] && pass "sms bytemap: $got" || fail "sms bytemap is '$got', want 00000000ffff"
got=$(od -An -tx1 -j $((0x1640862)) -N 4 "$W/image.bin" | tr -d ' \n')
[ "$got" = "ffff0000" ] && pass "sms bytemap ends at 100 entries" || fail "sms bytemap tail is '$got', want ffff0000"
got=$(od -An -v -tx1 -j $((0x1640000)) -N 0x44 "$W/image.bin" | tr -d ' \n')
want="00000100000000000000000000000000""00000201000000000000000000000000""00000302000000000000000000000000""0000ff03000000000000000000000000""00000000"
[ "$got" = "$want" ] && pass "sms linked list as the CPS writes it" || fail "sms list is '$got', want '$want'"
got=$(dd if="$W/image.bin" bs=1 skip=$((0x2140100)) count=9 2>/dev/null)
[ "$got" = "what's up" ] && pass "sms body 2 at 0x2140100" || fail "sms body 2 is '$got'"

# hot keys (qdmr hotkey layout, 0x30 each at 0x25c0500): Hot Key 1 = call, digital, private call, contact 3; Func Key+0 (slot 7) = group call, contact 1
got=$(od -An -tx1 -j $((0x25c0500)) -N 8 "$W/image.bin" | tr -d ' \n'); got2=$(od -An -tx1 -j $((0x25c0500 + 6*0x30)) -N 8 "$W/image.bin" | tr -d ' \n')
[ "$got" = "0000010103000000" ] && [ "$got2" = "0000010001000000" ] && pass "hot key bytes: $got $got2" || fail "hot key bytes '$got' '$got2'"
# Hot Key 3 = Call Tip (digital call type 4) to contact 3
got=$(od -An -tx1 -j $((0x25c0500 + 2*0x30)) -N 8 "$W/image.bin" | tr -d ' \n')
[ "$got" = "0000010403000000" ] && pass "call tip hot key bytes: $got" || fail "call tip hot key bytes '$got'"

# exactly 3 messages: bytemap, list and bank 0 (whole 0x800)
printf 'one\ntwo\nthree\n' > "$W/sms3.txt"
"$CLI" build "$BASE" "$W/sms3.atd" --sms "$W/sms3.txt" >/dev/null 2>&1 && "$CLI" dryrun "$W/sms3.atd" --dump "$W/sms3.bin" >/dev/null 2>&1 || fail "3-message sms build/dryrun"
got=$(od -An -tx1 -j $((0x1640800)) -N 5 "$W/sms3.bin" | tr -d ' \n')
[ "$got" = "000000ffff" ] && pass "3 sms bytemap" || fail "3 sms bytemap '$got'"
got=$(od -An -v -tx1 -j $((0x1640000)) -N 0x34 "$W/sms3.bin" | tr -d ' \n')
want="00000100000000000000000000000000""00000201000000000000000000000000""0000ff02000000000000000000000000""00000000"
[ "$got" = "$want" ] && pass "3 sms linked list" || fail "3 sms list '$got'"
got=$(od -An -c -j $((0x2140000)) -N 3 "$W/sms3.bin" | tr -d ' \n'); got2=$(od -An -c -j $((0x2140100)) -N 3 "$W/sms3.bin" | tr -d ' \n'); got3=$(od -An -c -j $((0x2140200)) -N 5 "$W/sms3.bin" | tr -d ' \n')
[ "$got$got2$got3" = "onetwothree" ] && pass "3 sms bodies at 0x100 stride" || fail "3 sms bodies '$got$got2$got3'"
got=$(od -An -tx1 -j $((0x2140300)) -N 0x500 -v "$W/sms3.bin" | tr -d ' \n' | tr -d '0'); [ -z "$got" ] && pass "bank 0 padded with zeros to 0x800" || fail "bank padding not zero"

# unset hot keys keep "no contact" (0xffffffff at +4 of each 0x30 entry at 0x25c0500); a 0 there dials contact 0
got=$(od -An -tx1 -j $((0x25c0534)) -N 4 "$W/image.bin" | tr -d ' \n')
[ "$got" = "ffffffff" ] && pass "unset hot key has no contact: $got" || fail "unset hot key contact bytes are '$got', want ffffffff"

# 3. spec.json flow of codeplug/make_codeplug_csv.py: zone A/B channels come from the zones CSV
python3 "$HERE/../../../codeplug/make_codeplug_csv.py" "$HERE/spec.json" "$W/spec" >/dev/null || fail "make_codeplug_csv.py"
"$CLI" build "$BASE" "$W/spec.atd" --clear-channels --channels "$W/spec/channels.csv" --zones "$W/spec/zones.csv" \
  --scanlists "$W/spec/scanlists.csv" --talkgroups "$IN/talkgroups.csv" --radio-ids "$IN/radio_ids.csv" --rxgroups "$IN/rxgroups.csv" \
  >/dev/null 2>"$W/spec.err" || fail "spec build: $(grep -v '^Skipping\|^CSV:' "$W/spec.err" | head -3)"
"$CLI" dryrun "$W/spec.atd" --fields >"$W/spec.out" 2>/dev/null || fail "spec dryrun"
while IFS= read -r line; do
  grep -a -qxF -- "$line" "$W/spec.out" || fail "spec flow missing: $line"
done < "$HERE/expected_spec_fields.txt"
[ $failures -eq 0 ] && pass "spec.json flow: zone A/B and receive group links"

# 4. bad input is rejected with a message, never silently dropped
expect_reject(){ # <description> <stderr pattern> <build args...>
  local what=$1 pat=$2; shift 2
  if "$CLI" build "$BASE" "$W/bad.atd" "$@" >/dev/null 2>"$W/bad.err"; then fail "accepted: $what"
  elif grep -q -- "$pat" "$W/bad.err"; then pass "rejected: $what"
  else fail "rejected without the expected message ($pat): $what: $(grep -v '^Skipping\|^CSV:' "$W/bad.err" | head -2)"; fi
}
mkdir -p "$W/bad"
# rejects <description> <pattern> <flag> <file>: the default inputs with one file swapped for a bad one
default_input(){
  case $1 in
    talkgroups) echo "$IN/talkgroups.csv";; radio-ids) echo "$IN/radio_ids.csv";; rxgroups) echo "$IN/rxgroups.csv";;
    roaming-channels) echo "$IN/roaming_channels.csv";; roaming-zones) echo "$IN/roaming_zones.csv";;
    channels) echo "$IN/channels.csv";; zones) echo "$IN/zones.csv";; scanlists) echo "$IN/scanlists.csv";;
    settings) echo "$IN/settings.json";;
  esac
}
swap_reject(){
  local what=$1 pat=$2 swapflag=$3 file=$4 args=(--clear-channels) f
  for f in talkgroups radio-ids rxgroups roaming-channels roaming-zones channels zones scanlists settings; do
    if [ "$f" = "$swapflag" ]; then args+=("--$f" "$file"); else args+=("--$f" "$(default_input $f)"); fi
  done
  expect_reject "$what" "$pat" "${args[@]}"
}
echo '{"optional.no_such_field": 1}' > "$W/bad/s1.json"
swap_reject "unknown settings key" 'Valid keys in group' settings "$W/bad/s1.json"
echo '{"optional.roaming_zone": "NOPE"}' > "$W/bad/s2.json"
swap_reject "unknown roaming zone name" "no roaming zone named" settings "$W/bad/s2.json"
echo '{"aprs.digital_report_slot_1": 3}' > "$W/bad/s3.json"
swap_reject "APRS slot out of range" "slot must be 0 (channel slot), 1 or 2" settings "$W/bad/s3.json"
printf 'No.,Group Name,Members\n1,Local,TAC310|Nobody\n' > "$W/bad/rx.csv"
swap_reject "receive group with unknown talkgroup" "no talkgroup named or numbered 'Nobody'" rxgroups "$W/bad/rx.csv"
printf 'Zone Name,Members\nEAST,RC One|Ghost\n' > "$W/bad/rz.csv"
swap_reject "roaming zone with unknown channel" "no roaming channel named 'Ghost'" roaming-zones "$W/bad/rz.csv"
printf 'No.,Radio ID,Name\n1,0,Q\n' > "$W/bad/id.csv"
swap_reject "radio id 0" "Radio ID must be" radio-ids "$W/bad/id.csv"
printf 'No.,Radio ID,Name\n1,3123456,Other\n' > "$W/bad/id2.csv"
swap_reject "channel uses a radio id name that is not in --radio-ids" "unknown radio id" radio-ids "$W/bad/id2.csv"
sed 's/,Bob Private,/,Nobody Private,/' "$IN/channels.csv" > "$W/bad/ch.csv"
swap_reject "unknown private call contact" "unknown contact Nobody Private" channels "$W/bad/ch.csv"
sed 's/,Digital,2,/,Digital,9,/' "$IN/channels.csv" > "$W/bad/ch2.csv"
swap_reject "digital APRS report channel 9" "invalid Digital APRS Report Channel" channels "$W/bad/ch2.csv"
sed 's/^1,SIMPLEX,0,\(.*\),W2ABC NYC,444.12500,449.12500,GMRS 1/1,SIMPLEX,0,\1,K2JRC TS1,444.50000,449.50000,GMRS 1/' "$IN/zones.csv" > "$W/bad/z.csv"
swap_reject "zone A channel that is not a member" "A channel K2JRC TS1 is not a member" zones "$W/bad/z.csv"
sed 's/,K2JRC TS1,Selected,/,Ghost,Selected,/' "$IN/scanlists.csv" > "$W/bad/sl.csv"
swap_reject "scan list priority channel that is not a member" "priority channel Ghost is not a member" scanlists "$W/bad/sl.csv"
sed 's/,2.5,1.5,/,9.9,1.5,/' "$IN/scanlists.csv" > "$W/bad/sl2.csv"
swap_reject "scan list dwell not on the 0.1 s grid" "Dwell Time must be one of" scanlists "$W/bad/sl2.csv"
printf 'Name,Frequency\nAM,88.0\nAIR,121.5\n' > "$W/bad/fm1.csv"
expect_reject "FM broadcast frequency outside 87.5-108" "frequency must be 87.5-108" --fm-broadcast "$W/bad/fm1.csv"
printf 'Name,Frequency\nA,93.9\nB,93.9\n' > "$W/bad/fm2.csv"
expect_reject "FM broadcast duplicate frequency" "duplicate frequency" --fm-broadcast "$W/bad/fm2.csv"
{ echo 'Name,Frequency'; for i in $(seq 0 100); do echo "S$i,$(awk "BEGIN{printf \"%.1f\", 88+$i*0.1}")"; done; } > "$W/bad/fm3.csv"
expect_reject "FM broadcast over 100 rows" "holds 100 FM broadcast" --fm-broadcast "$W/bad/fm3.csv"

printf 'Key,Call,Contact\nHot Key 1,Private Call,Nobody\n' > "$W/bad/hk1.csv"
expect_reject "hot key with an unknown contact" "unknown contact" --hotkeys "$W/bad/hk1.csv"
printf 'Key,Call,Contact\nHot Key 9,Private Call,Bob Private\n' > "$W/bad/hk2.csv"
expect_reject "unknown hot key slot" "unknown key" --talkgroups "$IN/talkgroups.csv" --hotkeys "$W/bad/hk2.csv"
printf 'one\n%0100d\n' 0 > "$W/bad/sms1.txt"
expect_reject "prefab sms over 99 characters" "holds 99" --sms "$W/bad/sms1.txt"
seq 1 101 > "$W/bad/sms2.txt"
expect_reject "more than 100 prefab sms" "holds 100" --sms "$W/bad/sms2.txt"

if [ $failures -ne 0 ]; then echo "$failures check(s) failed"; exit 1; fi
echo "cli_roundtrip: all checks passed"

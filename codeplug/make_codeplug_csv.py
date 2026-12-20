#!/usr/bin/env python3
"""Turn a simple JSON channel spec into the CSVs that `anytone-cli build` imports.

  make_codeplug_csv.py spec.json outdir

spec.json:
{
  "channels": [
    {"name": "GMRS 1", "rx": 462.5625, "tx": 462.5625, "mode": "fm", "bw": "12.5K", "power": "Low",
     "tone_tx": null, "tone_rx": null, "zone": "GMRS", "scanlist": "GMRS"},
    {"name": "W2ABC NYC", "rx": 444.125, "tx": 449.125, "tone_tx": 123.0, "zone": "LOCAL FM", "scanlist": "LOCAL FM"},
    {"name": "K2JRC TS1", "rx": 444.5, "tx": 449.5, "mode": "dmr", "cc": 1, "slot": 1, "tg": 3136,
     "radio_id": "Q", "zone": "LOCAL DMR", "scanlist": "LOCAL DMR"}
  ],
  "zone_order": ["GMRS", "LOCAL FM", "LOCAL DMR"]      (optional; default = first appearance)
}
Defaults: mode fm, bw 25K (fm) / 12.5K (dmr), power High, no tones. Channels land in slots 1..N in the
order given. Zones and scan lists are built from the "zone"/"scanlist" fields and reference channels by
name + frequency (never by slot number), so the order of channels never breaks them.
Limits (D878UVII): 4000 channels, 250 zones x 250 channels, 250 scan lists x 50 channels. Channel names are
truncated by the radio at 16 characters, keep them unique per (name, rx, tx).
"""
import csv, json, os, sys

CTCSS = ["62.5","67.0","69.3","71.9","74.4","77.0","79.7","82.5","85.4","88.5","91.5","94.8","97.4","100.0","103.5",
         "107.2","110.9","114.8","118.8","123.0","127.3","131.8","136.5","141.3","146.2","151.4","156.7","159.8",
         "162.2","165.5","167.9","171.3","173.8","177.3","179.9","183.5","186.2","189.9","192.8","196.6","199.5",
         "203.5","206.5","210.7","218.1","225.7","229.1","233.6","241.8","250.3","254.1"]

def f(v):  # frequency string as the CPS writes it
    return "%.5f" % float(v)

def tone(v):
    if v in (None, "", "Off"): return "Off"
    s = str(v)
    if s.startswith("D"): return s           # DCS code such as D023N
    s = "%.1f" % float(s)
    if s not in CTCSS: sys.exit("unknown CTCSS tone %s" % v)
    return s

def main(spec_path, outdir):
    spec = json.load(open(spec_path))
    chans = spec["channels"]
    if len(chans) > 4000: sys.exit("more than 4000 channels")
    seen = set()
    os.makedirs(outdir, exist_ok=True)
    zones, scans = {}, {}
    with open(os.path.join(outdir, "channels.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["No.","Channel Name","Receive Frequency","Transmit Frequency","Channel Type","Transmit Power","Band Width",
                    "CTCSS/DCS Decode","CTCSS/DCS Encode","Contact TG/DMR ID","Radio ID","Busy Lock/TX Permit","Squelch Mode",
                    "PTT ID","Color Code","Slot","Scan List","Receive Group List"])
        for i, c in enumerate(chans, 1):
            dmr = c.get("mode", "fm") == "dmr"
            key = (c["name"], f(c["rx"]), f(c["tx"]))
            if key in seen: sys.exit("duplicate channel %s" % (key,))
            seen.add(key)
            dec, enc = tone(c.get("tone_rx")), tone(c.get("tone_tx"))
            w.writerow([i, c["name"], f(c["rx"]), f(c["tx"]), "D-Digital" if dmr else "A-Analog",
                        c.get("power", "High"), c.get("bw", "12.5K" if dmr else "25K"), dec, enc,
                        c.get("tg", 0) if dmr else 0, c.get("radio_id", "") if dmr else "", "Off",
                        "CTCSS/DCS" if (dec != "Off" and not dmr) else "Carrier", "Off",
                        c.get("cc", 1) if dmr else "", c.get("slot", 1) if dmr else "",
                        c.get("scanlist", ""), c.get("rxgroup", "None")])
            if c.get("zone"): zones.setdefault(c["zone"], []).append(key)
            if c.get("scanlist"): scans.setdefault(c["scanlist"], []).append(key)
    order = spec.get("zone_order") or list(zones)
    with open(os.path.join(outdir, "zones.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["No.","Zone Name","Zone Hide","Zone Channel Member","Zone Channel Member RX Frequency",
                    "Zone Channel Member TX Frequency","A Channel","A Channel RX Frequency","A Channel TX Frequency",
                    "B Channel","B Channel RX Frequency","B Channel TX Frequency"])
        for i, z in enumerate(order, 1):
            m = zones[z]
            if len(m) > 250: sys.exit("zone %s has more than 250 channels" % z)
            b = m[1] if len(m) > 1 else m[0]
            w.writerow([i, z, 0, "|".join(k[0] for k in m), "|".join(k[1] for k in m), "|".join(k[2] for k in m),
                        m[0][0], m[0][1], m[0][2], b[0], b[1], b[2]])
    with open(os.path.join(outdir, "scanlists.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Scan List Name","Member","Member RX Frequency","Member TX Frequency"])
        for n, m in scans.items():
            if len(m) > 50: sys.exit("scan list %s has more than 50 channels" % n)
            w.writerow([n, "|".join(k[0] for k in m), "|".join(k[1] for k in m), "|".join(k[2] for k in m)])
    print("channels=%d zones=%d scanlists=%d -> %s" % (len(chans), len(order), len(scans), outdir))

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    main(*sys.argv[1:])

"""US (ARRL) band plan facts used to name simplex nodes and to flag odd splits. Offsets are never inferred.

Sources are listed in REFERENCE.md section 4.3. Segments are inclusive, MHz.
"""
EPS = 1e-6

# rx on one of these is a simplex frequency: a node on it is a simplex channel.
SIMPLEX = (
    (144.90, 145.099, "2 m weak signal and FM simplex (ARRL)"),
    (145.50, 145.80, "2 m miscellaneous and experimental modes (ARRL)"),
    (146.40, 146.58, "2 m FM simplex (ARRL)"),
    (147.42, 147.57, "2 m FM simplex (ARRL)"),
    (445.90, 446.20, "70 cm national simplex 446.000 (ARRL)"),
)

STANDARD_OFFSETS_2M = (0.6, 1.0)   # 1.0 MHz: some 220/2 m splits in the area
STANDARD_OFFSET_70CM = 5.0


def inside(f, lo, hi):
    return lo - EPS <= f <= hi + EPS


def simplex_segment(rx):
    return next((why for lo, hi, why in SIMPLEX if inside(rx, lo, hi)), None)


def standard_split(rx, tx):
    off = abs(tx - rx)
    if rx < 300:
        return any(abs(off - o) < 1e-4 for o in STANDARD_OFFSETS_2M)
    return abs(off - STANDARD_OFFSET_70CM) < 1e-4

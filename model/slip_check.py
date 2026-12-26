"""What if the chip misses clock pulses at one end of a message and sees extra ones at the other?
Then 48 bits arrive, but all in the wrong place. The review showed that a reading could then
become valid settings. This tries it for EVERY possible reading and every slip of 1 to 47 bits,
in both directions, with the extra bits all 0 or all 1. Old message format against the new one.

    python3 slip_check.py quick    every eighth block of powers, about half a minute, writes nothing
    python3 slip_check.py          about five minutes on 4 cores. Writes results/slip_check.txt
"""
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import chip_model as cm
from filter_heatsink import ROOT

U = np.uint64
SINK = np.arange(cm.COLDEST, cm.HOTTEST + 1)
OLD, NEW = (0x01, 0x02, 0x00), (cm.READING, cm.SETTINGS, 0xFF)      # reading, settings, start value of the check


def table(start):
    """CRC of 5 bytes, one lookup per byte position (the CRC is linear, so the parts are XORed)."""
    def crc(d, c):
        for x in d:
            c ^= x
            for _ in range(8): c = (c << 1 ^ 7 if c & 128 else c << 1) & 255
        return c
    t = np.array([[crc(bytes([0] * i + [v] + [0] * (4 - i)), 0) for v in range(256)] for i in range(5)], np.uint8)
    return t, crc(bytes(5), start)


def check(body, t):
    c = np.full(body.shape, t[1], np.uint8)
    for i in range(5):
        c ^= t[0][i][(body >> U(8 * (4 - i)) & U(255)).astype(np.uint8)]
    return c


def accepted(m, fmt, t):
    """-> how many of these 48-bit words the chip accepts as settings, and as readings"""
    kind = m >> U(40)
    out = []
    for k in (fmt[1], fmt[0]):
        q = m[kind == U(k)]
        q = q[check(q >> U(8), t) == (q & U(255)).astype(np.uint8)]
        a = (q >> U(24) & U(0xFFFF)).astype(np.uint16).astype(np.int16).astype(int)
        b = (q >> U(8) & U(0xFFFF)).astype(np.uint16)
        if k == fmt[0]:
            b = b.astype(np.int16); ok = (b >= cm.COLDEST) & (b <= cm.HOTTEST)
        elif fmt is OLD:
            ok = (a <= cm.T_MAX) & (b.astype(np.int16) < a)
        else:
            r = (b & 0xFFF).astype(int); r = np.where(r > 2047, r - 4096, r); ok = (a <= cm.T_MAX) & (16 * r < a)
        out.append(int(ok.sum()))
    return out


def part(a):
    name, first = a
    fmt = OLD if name == "old" else NEW
    t = table(fmt[2])
    p = np.arange(first, first + 2048, dtype=U)[:, None]
    body = U(fmt[0]) << U(32) | p << U(16) | (SINK & 0xFFFF).astype(U)[None]
    m = (body << U(8) | check(body, t)).ravel()
    n = np.zeros((2, 48, 2), np.int64)
    for s in range(1, 48):
        for fill in (0, 1):
            f = U((1 << s) - 1) if fill else U(0)
            n[0, s] += accepted((m << U(s) | f) & U(2 ** 48 - 1), fmt, t)       # first s bits missed
            n[1, s] += accepted(m >> U(s) | f << U(48 - s), fmt, t)             # s extra bits before
    return name, n


if __name__ == "__main__":
    jobs = [(n, i) for n in ("old", "new") for i in range(0, 65536, 2048)]
    if len(sys.argv) > 1:                                  # a quick look: only some of the powers
        jobs = jobs[::8]
    tot = {"old": 0, "new": 0}
    with ProcessPoolExecutor(4) as ex:
        for name, n in ex.map(part, jobs):
            tot[name] = tot[name] + n
    tried = len(jobs) // 2 * 2048 * len(SINK) * 2
    lines = [f"Readings: {len(jobs) // 2 * 2048:,} powers x {len(SINK):,} temperatures, extra bits all 0 or all 1: {tried:,} messages per slip and direction", "",
             f"{'accepted by mistake':<34}{'old format':>16}{'new format':>16}"]
    for lab, s in (("slip of 1 bit", slice(1, 2)), ("slips of 1 to 7 bits", slice(1, 8)), ("slips of 8 to 47 bits", slice(8, 48))):
        for i, what in enumerate(("as settings", "as a reading")):
            lines.append(f"{lab + ', ' + what:<34}{int(tot['old'][:, s, i].sum()):>16,}{int(tot['new'][:, s, i].sum()):>16,}")
    share = tot["new"][:, 8:].sum((0, 1)) / (tried * 2 * 40)
    lines += ["", f"New format, slips of 8 to 47 bits: 1 in {1 / share[0]:,.0f} is accepted as settings, 1 in {1 / share[1]:,.0f} as a reading" if share.all() else
              f"New format, slips of 8 to 47 bits: shares {share}"]
    ok = tot["new"][:, 1:8].sum() == 0 and tot["old"][:, 1:8].sum() > 0
    lines += ["", f"RESULT: {'PASS' if ok else 'FAIL'}, no reading that slips by 1 to 7 bits is accepted as anything"]
    print("\n".join(lines))
    if len(sys.argv) == 1:
        (ROOT / "results/slip_check.txt").write_text("\n".join(lines) + "\n")
    sys.exit(not ok)

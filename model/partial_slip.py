"""How often does a message get through when only a part of it slips? One clock pulse is missed and, at another place,
one bit is read twice. 48 bits arrive, but those in between have moved by one place. Only the check byte can notice.
Second review, problem 2.

    python3 partial_slip.py      every pair of places, on 20,000 random messages of each kind. Writes results/partial_slip.txt
"""
import sys
import numpy as np
import chip_model as cm
import slip_check as sc
from filter_heatsink import ROOT

U = np.uint64
N, SEED = 20000, 20261226


def fields(m):
    """Is this 48-bit word valid settings, or a valid reading? And its first value."""
    fmt = sc.NEW; t = fields.t; kind = m >> U(40)
    crc = sc.check(m >> U(8), t) == (m & U(255)).astype(np.uint8)
    a = (m >> U(24) & U(0xFFFF)).astype(np.int64); b = (m >> U(8) & U(0xFFFF)).astype(np.int64)
    sa, sb, r = np.where(a > 32767, a - 65536, a), np.where(b > 32767, b - 65536, b), b & 0xFFF
    r = np.where(r > 2047, r - 4096, r)
    return crc & (kind == U(fmt[1])) & (sa <= cm.T_MAX) & (16 * r < sa), crc & (kind == U(fmt[0])) & (sb >= cm.COLDEST) & (sb <= cm.HOTTEST), sa


fields.t = sc.table(sc.NEW[2])

if __name__ == "__main__":
    g = np.random.default_rng(SEED); out = []
    limit = g.integers(60 * 64, 175 * 64 + 1, N); restart = g.integers(20 * 4, 59 * 4, N); margin = g.integers(0, 16, N)
    kinds = {"settings": [cm.message(cm.SETTINGS, *cm.settings(int(a), int(b), int(c))) for a, b, c in zip(limit, restart, margin)],
             "readings": [cm.message(cm.READING, int(p), int(t)) for p, t in zip(g.integers(0, 300 * 64, N), g.integers(0, 120 * 16, N))]}
    ok = True
    for name, words in kinds.items():
        m = np.array(words, U); before = fields(m)[2]; changed = passed = higher = other = 0
        ok &= bool(fields(m)[0 if name == "settings" else 1].all())
        for lost in range(48):                             # counted from the last bit
            for twice in range(48):
                if lost == twice: continue
                bits = lambda lo, hi: U(((1 << hi) - 1) ^ ((1 << lo) - 1))               # places lo to hi - 1
                if lost > twice: v = (m & ~bits(twice, lost + 1)) | (m & bits(twice, lost)) << U(1) | (m & bits(twice, twice + 1))
                else: v = (m & ~bits(lost, twice + 1)) | (m & bits(lost + 1, twice + 1)) >> U(1) | (m & bits(twice, twice + 1))
                diff = v != m; s, r, a = fields(v)
                changed += int(diff.sum()); passed += int((diff & (s | r)).sum()); other += int((diff & (r if name == "settings" else s)).sum())
                if name == "settings": higher += int((diff & s & (a > before + 64)).sum())
        out.append(f"{name}: {N:,} messages x 2,256 pairs of places. {changed:,} came out changed, {passed:,} of those were accepted: 1 in {changed / passed:,.0f}")
        out.append(f"    accepted as the other kind of message: {other:,}" + (f". Raised the limit by more than 1 C: {higher:,}, 1 in {changed / higher:,.0f}" if higher else ""))
    print("\n".join(out)); (ROOT / "results/partial_slip.txt").write_text("$ python3 partial_slip.py\n\n" + "\n".join(out) + "\n"); sys.exit(not ok)

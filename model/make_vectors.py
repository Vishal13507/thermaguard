"""Writes the test files for tb/tb_thermal_filter.v into build/vectors.

Expected outputs come from the whole-number filter in filter_heatsink.py, never
from the Verilog. The reference column is the exact circuit. The seed is fixed.
"""
import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import filter_heatsink as fh

SEED = 20261225
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else fh.ROOT / "build/vectors"
NO_REF = -2147483647
NORMAL, RESET, ABORT, EARLY, WAIT = range(5)
n = lambda s: int(round(s / fh.TS))
seg, O = fh.seg, fh.O


def zero():
    return np.zeros(3000), np.zeros(3000)


def steps():
    p = seg((10, .3), (100 + O, 1), (10, .5), (40 + O, .7))
    t = np.r_[np.full(8000, 20.03), np.full(9000, 60.03), np.full(8000, 20.03)]
    return p, t


def bursts():
    p = np.r_[seg((10, .2), (200 + O, .001), (10, .3), (150 + O, .01), (10, .5), (100 + O, .1), (10, .7), (75 + O, .1), (10, .7), (50 + O, 1), (10, .5)),
              np.tile(seg((100 + O, .01), (10 + O, .19)), 8), np.tile(seg((60 + O, .1), (10 + O, .4)), 3)]
    return p, fh.board(p)


def maximum():
    top = 5000.0                                           # far outside: must become the highest code
    p = np.r_[seg((10, .1)), np.full(8000, top), seg((10, 1.2)), np.full(2000, 100.0)]
    t = np.r_[np.full(1000, 80.0), np.full(8000, top), np.full(12000, 80.0), np.full(1000, top), np.full(1000, 80.0)]
    return p, t


def cold():
    return np.r_[np.zeros(6000), seg((200 + O, .6)), np.zeros(3000)], np.r_[np.full(6000, -5000.0), np.full(9000, -40.03)]


def overflow():
    """Long enough at each extreme for the slowest section to get there, in all four mixes."""
    hi, lo = (1023.98, 255.94), (0.0, -256.0)
    mix = [(hi[0], hi[1]), (lo[0], lo[1]), (hi[0], lo[1]), (lo[0], hi[1]), (hi[0], hi[1]), (hi[0], lo[1])]
    p = np.concatenate([np.full(12000, a) for a, _ in mix] + [np.tile([hi[0], 0.0], 2000)])
    t = np.concatenate([np.full(12000, b) for _, b in mix] + [np.tile([hi[1], lo[1]], 2000)])
    return p, t


def random_codes(g):
    """New random values every sample over the whole range, then the same but held for a while.
    Most of those end up at the top of the output, so 20,000 more stay below 300 W and 150 C."""
    k = g.integers(1, 400, 100)
    hold = lambda a, b: np.repeat(g.uniform(a, b, 100), k)
    return (np.r_[g.uniform(0, 1024, 20000), hold(0, 1024), g.uniform(0, 300, 20000)],
            np.r_[g.uniform(-256, 256, 20000), hold(-256, 256), g.uniform(-40, 150, 20000)])


def realistic(g):
    k = g.integers(1, 400, 250)
    p = np.repeat(g.choice([5, 10, 20, 40, 80, 150, 300], 250) * g.uniform(.5, 1, 250), k) + g.normal(0, .5, k.sum())
    return np.maximum(p, 0), fh.board(np.maximum(p, 0)) + g.normal(0, .1, k.sum())


def tiny():
    p = seg((10, 1), (10.2, 3))
    return p, np.full(len(p), 82.0)


def slow_hot():
    return np.full(20000, 25 + O), np.linspace(120, 150, 20000)


def plan(name, g):
    """-> list of (action, arg), power, heatsink"""
    make = {"01_zero": zero, "02_steps": steps, "03_bursts": bursts, "04_maximum": maximum, "05_cold": cold,
            "06_overflow": overflow, "09_tiny": tiny, "10_slow_hot": slow_hot}
    if name in make:
        p, t = make[name]()
    elif name == "07_random":
        p, t = random_codes(g)
    elif name == "08_realistic":
        p, t = realistic(g)
    act = None
    if name == "11_resets":
        p, t = g.uniform(0, 300, 12000), np.repeat(g.uniform(-40, 150, 120), 100)
        act = [(RESET, int(g.integers(1, 5))) if g.random() < .01 else (NORMAL, 0) for _ in p]
    if name == "12_mid_reset":                             # 14 moments, 3 times each, 30 samples in between
        act, k = [], 0
        for _ in range(3):
            for clock in range(14):
                act += [(NORMAL, 0)] * 30 + [(ABORT, clock)]
        p, t = g.uniform(0, 1024, len(act)), g.uniform(-256, 256, len(act))
    if name == "13_too_early":
        act = []
        for _ in range(3):
            for clock in range(1, 14):
                act += [(NORMAL, 0)] * 30 + [(EARLY, clock)]
        p, t = g.uniform(0, 1024, len(act)), g.uniform(-256, 256, len(act))
    if name == "14_waiting":                               # 1,000 clocks from sample to sample, and a few long gaps
        act = [(WAIT, 50000 if i % 100 == 50 else 985) for i in range(600)]
        p, t = g.uniform(0, 300, 600), np.linspace(80, 90, 600)
    return act or [(NORMAL, 0)] * len(p), p, t


NAMES = ["01_zero", "02_steps", "03_bursts", "04_maximum", "05_cold", "06_overflow", "07_random", "08_realistic",
         "09_tiny", "10_slow_hot", "11_resets", "12_mid_reset", "13_too_early", "14_waiting"]


def one(name):
    act, p, t = plan(name, np.random.default_rng([SEED, NAMES.index(name)]))
    real = [i for i, (a, _) in enumerate(act) if a != ABORT]
    fresh, after = [], False                               # an aborted sample resets everything after it
    for a, _ in act:
        if a != ABORT:
            fresh.append(after or a == RESET); after = False
        else:
            after = True
    pc, tc = fh.to_codes(p, t)
    inside = []
    out, clip, big, total = fh.run_codes(pc[real], tc[real], fresh, sums=inside)
    assert max(big, total) < 2 ** (fh.Y_BITS - 1 - fh.Y_FRAC), "a state would overflow"
    ref = fh.run_float(np.clip(p[real], 0, 1024), np.clip(t[real], -256, 256), fresh)
    u = np.where(ref < 511.98, np.round(ref * 1e6), NO_REF).astype(np.int64)
    lines, j = [str(len(real))], 0
    for i, (a, arg) in enumerate(act):
        if a == ABORT:
            lines.append(f"{a} {arg} {pc[i]} {tc[i]} 0 0 0 {NO_REF}")
        else:
            lines.append(f"{a} {arg} {pc[i]} {tc[i]} {out[j]} {int(clip[j])} {inside[j]} {u[j]}"); j += 1
    text = "\n".join(lines) + "\n"
    (OUT / f"{name}.txt").write_text(text)
    return name, len(real), len(act) - len(real), max(big, total), hashlib.sha256(text.encode()).hexdigest()[:16]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, NAMES))
    print(f"Test files made by Python (seed {SEED})")
    for name, k, ab, big, h in res:
        print(f"  {name:<14}{k:>7} samples{f' + {ab} broken off by a reset' if ab else '':<30} largest inside value {big:6.0f} C   sha256 {h}")

"""The thermal filter in whole-number arithmetic, exactly as the Verilog does it.

This is the bit-exact reference for rtl/thermal_filter.v. It reads POWER and the
HEATSINK temperature. (filter_fixed.py is step 2's older version, which read the air.)

It is checked against the step 1 circuit in normal floating-point numbers, and the
error is split into two parts: simplifying the maths, and rounding.
Under a minute on 4 cores. Writes results/hs_filter_*.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import thermal_model as tm

ROOT = Path(__file__).resolve().parent.parent
TS = 100e-6                    # time step, s
P_FRAC, P_BITS = 6, 16         # power input: unsigned, 1/64 W per count
T_FRAC, T_BITS = 4, 13         # heatsink input: signed, 1/16 C per count
O_FRAC, O_BITS = 6, 16         # output: signed, 1/64 C per count
R_FRAC = 16                    # R of a section: unsigned, 16 bits
G_FRAC = 14                    # share of the heatsink temperature: signed, 16 bits
M_BITS = 16                    # speed of a section: k = m / 2^(16 + shift)
Y_FRAC, Y_BITS = 22, 34        # section state: 1 sign + 11 whole + 22 fraction bits
LIMIT = 0.5                    # largest allowed error, C (reason in SPEC.md)
P_MAX, T_MAX, T_MIN = 2 ** P_BITS - 1, 2 ** (T_BITS - 1) - 1, -2 ** (T_BITS - 1)


def circuit(ts=TS):
    """THE REFERENCE: step 1's MOSFET + grease circuit, standing on a heatsink of known temperature."""
    r = tm.CAUER_R.copy(); r[-1] += tm.R_CS
    return tm.ThermalModel(ts, fixed_case=True, cauer=(r, tm.CAUER_C))


def sections():
    """Split that circuit into 4 independent sections. Exact, nothing is left out.

    Each section slides toward  R x power + g x heatsink temperature.
    The four g add up to 1: with no power, the junction ends up at the heatsink temperature.
    """
    m = circuit()
    lam, V = (q.real for q in np.linalg.eig(m.A))
    w = V[0] * np.linalg.solve(V, m.B).T / -lam            # row 0: per watt, row 1: per degree
    o = np.argsort(-1 / lam)
    return (-1 / lam)[o], w[0][o], w[1][o]


def coefficients(r_frac=R_FRAC, g_frac=G_FRAC, m_bits=M_BITS):
    """The whole-number constants: (R code, g code, m code, shift) for each section."""
    tau, r, g = sections()
    gc = [round(v * 2 ** g_frac) for v in g]
    gc[-1] = 2 ** g_frac - sum(gc[:-1])                    # so that they add up to exactly 1
    out = []
    for t, res, gg in zip(tau, r, gc):
        k = -np.expm1(-TS / t)
        s = int(np.floor(-np.log2(k)))
        m = round(k * 2.0 ** (m_bits + s))
        if m == 2 ** m_bits:
            m, s = m // 2, s - 1
        out.append((round(res * 2 ** r_frac), gg, m, s))
    return out


def to_codes(p, t):
    """Watts and degrees -> the numbers on the input pins (nearest step, limited to the range)."""
    a = np.clip(np.floor(np.asarray(p) * 2 ** P_FRAC + 0.5), 0, P_MAX).astype(np.int64)
    b = np.clip(np.floor(np.asarray(t) * 2 ** T_FRAC + 0.5), T_MIN, T_MAX).astype(np.int64)
    return a, b


def run_codes(p, t, reset=None, r_frac=R_FRAC, g_frac=G_FRAC, m_bits=M_BITS, y_frac=Y_FRAC, truncate=False, sums=None):
    """The filter itself. p, t: input codes, one per time step. reset[i]: reset just before sample i.
    Returns output codes, clipped flags, and the largest state and sum seen (in C).
    sums: give a list to also collect the exact sum of the 4 sections after every sample."""
    c = coefficients(r_frac, g_frac, m_bits)
    up_r, up_g = y_frac - P_FRAC - r_frac, y_frac - T_FRAC - g_frac
    shl = lambda v, n: v << n if n >= 0 else v >> -n
    half = lambda n: 0 if truncate else 1 << (n - 1)
    con = [(i, R, g, m, m_bits + s, half(m_bits + s)) for i, (R, g, m, s) in enumerate(c)]
    out_sh = y_frac - O_FRAC
    rnd, top = 1 << (out_sh - 1), 2 ** (O_BITS - 1) - 1
    y, first = [0, 0, 0, 0], True
    out, clip, big, bigsum = [], [], 0, 0
    rs = [False] * len(p) if reset is None else list(reset)
    for P, T, r in zip(np.asarray(p).tolist(), np.asarray(t).tolist(), rs):
        first = first or r
        total = 0
        for i, R, g, m, s, h in con:
            warm = shl(g * T, up_g)                        # where the section sits with no power
            old = warm if first else y[i]
            new = old + (((shl(R * P, up_r) + warm - old) * m + h) >> s)
            y[i] = new
            total += new
            if new > big or -new > big:
                big = abs(new)
        first = False
        bigsum = max(bigsum, abs(total))
        if sums is not None:
            sums.append(total)
        q = (total + rnd) >> out_sh
        out.append(top if q > top else q)
        clip.append(q > top or P == P_MAX or T == T_MAX)
    return np.array(out, np.int64), np.array(clip), big / 2 ** y_frac, bigsum / 2 ** y_frac


def run_float(p, t, reset=None):
    """The reference: same time step, no rounding anywhere."""
    m = circuit()
    Ad, u = m.Ad, np.outer(p, m.Bd[:, 0]) + np.outer(t, m.Bd[:, 1])
    out, x = np.empty(len(p)), None
    for i in range(len(p)):
        if x is None or (reset is not None and reset[i]):
            x = np.full(4, float(t[i]))                    # after a reset: as warm as the heatsink
        x = Ad @ x + u[i]
        out[i] = x[0]
    return out


def run_split(p, t, shortcut=False):
    """The 4 sections in floating point: shows the error of the maths alone.
    shortcut=True is step 2's first try: add the heatsink reading with no delay."""
    tau, r, g = sections()
    a = np.exp(-TS / tau)
    y = np.zeros(4) if shortcut else g * t[0]
    tgt = np.outer(p, r) + (0 if shortcut else np.outer(t, g))
    out = np.empty(len(p))
    for i in range(len(p)):
        y = tgt[i] + (y - tgt[i]) * a
        out[i] = y.sum()
    return out + (t if shortcut else 0)


def board(p, start_w=tm.P_NORMAL):
    """What a real sensor (5 s delay) on the heatsink would read during this power profile."""
    m = tm.ThermalModel(TS, sensors=[("sink", tm.SENSOR_TAU)])
    return m.run(p, start=m.steady(start_w, tm.T_AMBIENT))["sensors"][0][1:]


def seg(*q):
    return np.concatenate([np.full(int(round(s / TS)), float(w)) for w, s in q])


O = 1 / 128                    # half a step: the worst case for input rounding


def tests():
    """name -> a function giving (power in W, heatsink reading in C).
    The filter forgets everything after about 2 s (6 x 0.33 s), so no test needs to be very long."""
    on_board = {
        "100 W fault": seg((10, 1), (100, 3)),
        "40 W fault, first 30 s": seg((40 + O, 30)),
        "eight single bursts": seg((30 + O, 10), (10, 3), (50 + O, 1), (10, 3), (75 + O, .1), (10, 2), (100, .01), (10, 2),
                                   (100 + O, .1), (10, 2), (150 + O, .01), (10, 2), (200 + O, .001), (10, 1), (200 + O, .01), (10, 2)),
        "100 W, 10 ms every 0.2 s, 20 s": np.tile(seg((100 + O, .01), (10 + O, .19)), 100),
        "60 W, 0.1 s every 1 s, 20 s": np.tile(seg((60 + O, .1), (10 + O, .9)), 20),
        "1000 W and 500 W spikes": seg((10, 1), (1000, .002), (0, 5), (500, .004), (10, 5)),
        "300 W for 1 s, then off": seg((10, 1), (300, 1), (0, 10)),
        "tiny change, 10 to 10.2 W": seg((10, 3), (10.2, 12)),
    }
    t = {name: (lambda p=p: (p, board(p))) for name, p in on_board.items()}
    ramp = lambda v, a, b: (v, np.linspace(a, b, len(v)))
    t["slow 25 W fault, heatsink 120 to 140 C"] = lambda: ramp(seg((25 + O, 30)), 120, 140)
    rnd = lambda top, n: (lambda g: np.repeat(g.uniform(0, top, n), g.integers(1, 300, n)))(np.random.default_rng(1))
    t["random power, heatsink drifts 25 to 60 C"] = lambda: ramp(rnd(60, 1500), 25, 60)

    def swing():
        v = rnd(200, 1500)
        return v, 80 + 30 * np.sin(2 * np.pi * np.arange(len(v)) * TS / 8)

    def jump():
        v = seg((10, 5)); a = np.full(len(v), 20.03); a[10000:] = 60.03
        return v, a
    t["random power, heatsink swings"] = swing
    t["heatsink reading jumps from 20 to 60 C"] = jump
    t["very cold, -40 C"] = lambda: (seg((0, 2), (200, 5)), np.full(70000, -40.03))
    return t


def one(a):
    name, kw = a
    p, t = tests()[name]()
    code = run_codes(*to_codes(p, t), **kw)
    ref = run_float(p, t)
    ok = ref < 2 ** (O_BITS - 1 - O_FRAC) - 1
    e = (code[0] / 2 ** O_FRAC - ref)[ok]
    extra = () if kw else (np.abs(run_split(p, t) - ref).max(), np.abs(run_split(p, t, True) - ref).max())
    return name, len(p), np.abs(e).max(), e.mean(), ref.max(), code[2], extra


def bound():
    """The worst error that rounding can ever cause, added up on paper (steady inputs, any size)."""
    tau, r, g = sections(); c = coefficients()
    top_p, top_t = P_MAX / 2 ** P_FRAC, 2.0 ** (T_BITS - 1 - T_FRAC)
    parts = {
        "power input, half a step": r.sum() / 2 ** (P_FRAC + 1),
        "heatsink input, half a step": np.abs(g).sum() / 2 ** (T_FRAC + 1),
        "R codes, at full power": sum(abs(q[0] / 2 ** R_FRAC - v) for q, v in zip(c, r)) * top_p,
        "g codes, at full temperature": sum(abs(q[1] / 2 ** G_FRAC - v) for q, v in zip(c, g)) * top_t,
        "states stop early": sum(2.0 ** (-Y_FRAC - 1) / (q[2] / 2 ** (M_BITS + q[3])) for q in c),
        "output, half a step": 1 / 2 ** (O_FRAC + 1),
    }
    biggest = [v * 2 ** P_BITS / 2 ** P_FRAC + abs(q) * top_t for v, q in zip(r, g)]
    return parts, biggest


def main():
    tau, r, g = sections(); c = coefficients()
    print("SECTIONS (time step 100 us)")
    rows = [["section", "time_constant_s", "R_degC_per_W", "g", "R_code", "g_code", "m_code", "shift"]]
    for i in range(4):
        rows.append([i + 1, f"{tau[i]:.6g}", f"{r[i]:.6f}", f"{g[i]:.6f}", *c[i]]); print("  ", rows[-1])
    with open(ROOT / "results/hs_filter_coefficients.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    parts, big = bound()
    print("\nWORST ROUNDING ERROR ON PAPER")
    for k, v in parts.items():
        print(f"   {k:<32}{v:.4f} C")
    print(f"   {'all at once':<32}{sum(parts.values()):.4f} C")
    print("   largest possible section values:", " ".join(f"{v:.0f}" for v in big), f"C, all together {sum(big):.0f} C (11 whole bits hold 2048)")

    names = list(tests())
    some = ["100 W fault", "random power, heatsink drifts 25 to 60 C", "1000 W and 500 W spikes", "tiny change, 10 to 10.2 W"]
    sweep = [("state fraction bits", "y_frac", v) for v in (12, 14, 16, 18, 20, 24)]
    sweep += [("speed bits (m)", "m_bits", v) for v in (6, 8, 12)]
    sweep += [("R fraction bits", "r_frac", v) for v in (8, 10, 12, 14)]
    sweep += [("g fraction bits", "g_frac", v) for v in (6, 8, 11)]
    sweep += [("always round down", "truncate", True)]
    hot = ["random power, heatsink swings", "heatsink reading jumps from 20 to 60 C", some[1], some[2]]
    use = lambda k: hot if k == "g_frac" else some         # g only matters when the heatsink reading moves
    jobs = [(q, {}) for q in names] + [(q, {k: v}) for _, k, v in sweep for q in use(k)]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, jobs))
    print(f"\nWHOLE-NUMBER FILTER AGAINST THE REFERENCE (limit {LIMIT} C)")
    rows = [["test", "steps", "worst_error_C", "average_error_C", "maths_only_error_C", "old_shortcut_error_C", "peak_junction_C", "biggest_state_C"]]
    for d in res[:len(names)]:
        rows.append([d[0], d[1], f"{d[2]:.4f}", f"{d[3]:+.4f}", f"{d[6][0]:.1e}", f"{d[6][1]:.3f}", f"{d[4]:.1f}", f"{d[5]:.0f}"]); print("  ", rows[-1])
    worst = max(d[2] for d in res[:len(names)])
    print(f"   WORST ERROR {worst:.4f} C, limit {LIMIT} C -> {'PASS' if worst <= LIMIT else 'FAIL'}")
    with open(ROOT / "results/hs_filter_error.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    print("\nOTHER WIDTHS, worst error over:", "; ".join(some), "| for g:", "; ".join(hot))
    base = max(res[names.index(q)][2] for q in some + hot)
    rows = [["changed", "value", "worst_error_C"], ["nothing (chosen widths)", "", f"{base:.3f}"]]; print("  ", rows[-1])
    for i, (label, _, v) in enumerate(sweep):
        q = res[len(names) + i * len(some):][:len(some)]
        rows.append([label, v, f"{max(d[2] for d in q):.3f}"]); print("  ", rows[-1])
    with open(ROOT / "results/hs_filter_width_sweep.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()

"""STEP 2'S VERSION, kept for its results. It reads the AIR temperature.
The Verilog follows filter_heatsink.py instead.

This was the bit-exact reference for the step 2 SPEC.md. It checks the chosen bit widths
against the normal floating-point model, and tries wider and narrower ones.
Takes under a minute on 4 cores. Writes results/filter_*.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import thermal_model as tm

ROOT = Path(__file__).resolve().parent.parent
TS = 100e-6                 # time step, s
P_FRAC, P_BITS = 6, 16      # power input: unsigned, 1/64 W per count
A_FRAC, A_BITS = 4, 12      # air temperature input: signed, 1/16 C per count
O_FRAC, O_BITS = 6, 16      # output: signed, 1/64 C per count
R_FRAC = 13                 # section resistance: unsigned, 16 bits
M_BITS = 16                 # section speed: 16-bit number times a power of two
Y_FRAC = 26                 # section state: signed, 40 bits = 1 sign + 13 whole + 26 fraction
LIMIT = 0.5                 # largest allowed error, C (reason in SPEC.md)


def sections(heatsink_input=False):
    """Split the whole joined circuit into independent sections: (time constant, R).

    This is exact, because the grease and heatsink are joined to the ladder
    BEFORE splitting. (Bug 3 was splitting first and joining after.)
    """
    if heatsink_input:
        r = tm.CAUER_R.copy(); r[-1] += tm.R_CS
        m = tm.ThermalModel(TS, fixed_case=True, cauer=(r, tm.CAUER_C))
    else:
        m = tm.ThermalModel(TS)
    lam, V = (q.real for q in np.linalg.eig(m.A))
    r = V[0] * (np.linalg.inv(V) @ m.B[:, 0]) / -lam
    o = np.argsort(-1 / lam)
    return -1 / lam[o], r[o]


def coefficients(tau, r, m_bits=M_BITS, r_frac=R_FRAC):
    """k = 1 - e^(-Ts/tau), stored as mantissa m and shift s: k = m / 2^(m_bits + s)."""
    out = []
    for t, res in zip(tau, r):
        k = -np.expm1(-TS / t)
        s = int(np.floor(-np.log2(k)))
        m = round(k * 2.0 ** (m_bits + s))
        if m == 2 ** m_bits:
            m, s = m // 2, s - 1
        out.append((round(res * 2 ** r_frac), m, s))
    return out


def run_fixed(p, amb, m_bits=M_BITS, r_frac=R_FRAC, y_frac=Y_FRAC, warm=None, truncate=False,
              heatsink_input=False):
    """p in W and amb in C, one per time step. Returns the output in C after each step."""
    tau, r = sections(heatsink_input)
    c = coefficients(tau, r, m_bits, r_frac)
    ps = np.clip(np.floor(p * 2 ** P_FRAC + 0.5), 0, 2 ** P_BITS - 1).astype(np.int64).tolist()
    am = np.floor(amb * 2 ** A_FRAC + 0.5).astype(np.int64)
    am = np.clip(am, -2 ** (A_BITS - 1), 2 ** (A_BITS - 1) - 1).tolist()
    up_p, up_a = y_frac - P_FRAC - r_frac, y_frac - A_FRAC
    one = 2 ** y_frac
    y = [0] * len(c) if warm is None else [round(v * one) for v in np.asarray(r) * warm]
    half = lambda n: 0 if truncate else 1 << (n - 1)
    sec = [(i, R << up_p, m, m_bits + s, half(m_bits + s)) for i, (R, m, s) in enumerate(c)]
    ma, sa = c[-1][1], m_bits + c[-1][2]
    ra = half(sa)
    ya = am[0] << up_a                       # first sample after reset loads the air temperature
    out_sh = y_frac - O_FRAC
    out_r, top = 1 << (out_sh - 1), 2 ** (O_BITS - 1) - 1
    big, out = 0, []
    for P, a in zip(ps, am):
        tot = 0
        for i, R, m, s, h in sec:
            v = y[i]
            v += ((R * P - v) * m + h) >> s
            y[i] = v
            tot += v
        if heatsink_input:
            ya = a << up_a
        else:
            ya += (((a << up_a) - ya) * ma + ra) >> sa
        q = (tot + ya + out_r) >> out_sh
        out.append(q if q < top else top)
        if y[-1] > big:
            big = y[-1]
    return np.array(out) / 2 ** O_FRAC, big / one


def run_float(p, amb, warm=None, heatsink_input=False):
    """The step 1 model with the same time step and unrounded inputs."""
    m = tm.ThermalModel(TS)
    if heatsink_input:
        r = tm.CAUER_R.copy(); r[-1] += tm.R_CS
        m = tm.ThermalModel(TS, fixed_case=True, cauer=(r, tm.CAUER_C))
    x = m.steady(0.0 if warm is None else warm, amb[0])
    Ad, Bp, Ba = m.Ad, m.Bd[:, 0], m.Bd[:, 1]
    u = np.outer(p, Bp) + np.outer(amb, Ba)
    out = np.empty(len(p))
    for i in range(len(p)):
        x = Ad @ x + u[i]
        out[i] = x[0]
    return out


def tests():
    """name -> (power, air temperature, watts it was warm at, or None for just reset)."""
    n = lambda s: int(round(s / TS))
    seg = lambda *q: np.concatenate([np.full(n(s), float(w)) for w, s in q])
    O = 1 / 128                              # half a count: the worst case for input rounding
    t = {}
    t["100 W fault"] = seg((100, 3))
    t["40 W fault"] = seg((40 + O, 80))
    t["single bursts (all 8)"] = seg((30 + O, 10), (10, 3), (35 + O, 5), (10, 3), (50 + O, 1), (10, 3),
        (60 + O, .3), (10, 3), (100, .01), (10, 2), (100 + O, .05), (10, 2), (150 + O, .01), (10, 2),
        (200 + O, .005), (10, 2))
    t["100 W, 10 ms bursts for 60 s"] = np.tile(seg((100 + O, .01), (10 + O, .19)), 300)
    t["60 W, 0.1 s bursts for 60 s"] = np.tile(seg((60 + O, .1), (10 + O, .9)), 60)
    out = {k: (v, np.full(len(v), 40.03), 10.0) for k, v in t.items()}
    rng = np.random.default_rng(1)
    v = np.repeat(rng.uniform(0, 60, 2000), rng.integers(1, 300, 2000))
    out["random power, air drifts 25 to 60 C"] = (v, np.linspace(25, 60, len(v)), None)
    v = seg((10, 1), (1000, .002), (0, 5), (500, .004), (10, 5))
    out["1000 W and 500 W spikes"] = (v, np.full(len(v), 40.0), 10.0)
    v = seg((10, 30))
    a = np.full(len(v), 20.0); a[n(1):] = 60.0
    out["air jumps from 20 to 60 C"] = (v, a, 10.0)
    v = seg((10 + O, 300))
    out["cold start, 10 W for 300 s"] = (v, np.full(len(v), 40.03), None)
    v = seg((10.2, 250))
    out["tiny change, 10 to 10.2 W for 250 s"] = (v, np.full(len(v), 40.0), 10.0)
    return out


def one(a):
    name, kw = a
    p, amb, warm = tests()[name]
    fx, big = run_fixed(p, amb, warm=warm, **kw)
    fl = run_float(p, amb, warm, kw.get("heatsink_input", False))
    e = fx - fl
    ok = fl < 2 ** (O_BITS - 1 - O_FRAC) - 1
    trips = []
    for th in (136.3, 156.8, 167.1):         # the three ThermaGuard thresholds in EARLIER_COMPARISONS.md
        i, j = (np.argmax(q >= th) if (q >= th).any() else -1 for q in (fx, fl))
        trips.append((int(i), int(j)))
    return name, len(p), np.abs(e[ok]).max(), e[ok].mean(), fl.max(), big, trips


def main():
    tau, r = sections()
    c = coefficients(tau, r)
    print("SECTIONS (Ts = 100 us)")
    rows = [["section", "time_constant_s", "R_degC_per_W", "R_code", "m_code", "shift"]]
    for i, (t, res, (R, m, s)) in enumerate(zip(tau, r, c)):
        rows.append([i + 1, f"{t:.6g}", f"{res:.6f}", R, m, s]); print("  ", rows[-1])
    with open(ROOT / "results/filter_coefficients.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)

    names = list(tests())
    sweep_on = ["40 W fault", "random power, air drifts 25 to 60 C", "1000 W and 500 W spikes"]
    slow = "tiny change, 10 to 10.2 W for 250 s"
    sweep = [("state fraction bits", "y_frac", v) for v in (20, 22, 24, 28)]
    sweep += [("speed bits (m)", "m_bits", v) for v in (6, 8, 12)]
    sweep += [("resistance fraction bits (R)", "r_frac", v) for v in (7, 9, 11)]
    sweep += [("always round down", "truncate", True)]
    on = lambda k: sweep_on + ([slow] if k in ("y_frac", "truncate") else [])
    jobs, own = [(q, {}) for q in names], []
    for _, k, v in sweep:
        own.append(range(len(jobs), len(jobs) + len(on(k))))
        jobs += [(q, {k: v}) for q in on(k)]
    alt = len(jobs)                          # the version that reads the heatsink instead of the air
    jobs += [(q, {"heatsink_input": True, "y_frac": 19}) for q in (names[0], sweep_on[1], sweep_on[2])]
    order = sorted(range(len(jobs)), key=lambda i: -(jobs[i][0][-5:] in ("300 s", "250 s")))   # longest first
    with ProcessPoolExecutor(4) as ex:
        done = list(ex.map(one, [jobs[i] for i in order]))
    res = [None] * len(jobs)
    for i, d in zip(order, done):
        res[i] = d

    print(f"\nCHOSEN WIDTHS against the floating-point model (limit {LIMIT} C)")
    rows = [["test", "steps", "worst_error_C", "average_error_C", "peak_junction_C", "biggest_state_C",
             "trip_step_fixed_vs_float_136.3C", "156.8C", "167.1C"]]
    late = 0
    for d in res[:len(names)]:
        tr = ["none" if i < 0 and j < 0 else f"{i} vs {j}" for i, j in d[6]]
        assert all((i < 0) == (j < 0) for i, j in d[6]), "a trip decision changed"
        late = max([late] + [abs(i - j) for i, j in d[6]])
        rows.append([d[0], d[1], f"{d[2]:.4f}", f"{d[3]:+.4f}", f"{d[4]:.1f}", f"{d[5]:.0f}"] + tr)
        print("  ", rows[-1])
    worst = max(d[2] for d in res[:len(names)])
    print(f"   WORST ERROR {worst:.3f} C, limit {LIMIT} C -> {'PASS' if worst <= LIMIT else 'FAIL'}; no trip decision changed")
    with open(ROOT / "results/filter_error.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)

    print("\nOTHER WIDTHS, worst error over:", "; ".join(sweep_on + [slow]))
    base = max(res[names.index(q)][2] for q in sweep_on + [slow])
    rows = [["changed", "value", "worst_error_C"], ["nothing (chosen widths)", "", f"{base:.3f}"]]
    print("  ", rows[-1])
    for i, (label, _, v) in enumerate(sweep):
        q = [res[j] for j in own[i]]
        rows.append([label, v, f"{max(d[2] for d in q):.3f}"]); print("  ", rows[-1])
    rows.append(["heatsink input, 4 sections, 31-bit state", "", f"{max(d[2] for d in res[alt:]):.3f}"]); print("  ", rows[-1])
    with open(ROOT / "results/filter_width_sweep.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()

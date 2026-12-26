"""Compare three ways to protect the MOSFET: outside alarm, ThermaGuard, fixed power limit.

ThermaGuard always believes the values in MODEL.md. The "real" board it protects is
different every time (see SPREAD), so ThermaGuard isn't graded against itself.

Takes about a minute on 4 cores. Writes results/method_*.csv and figures/method_tradeoff.png.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from math import erfc, sqrt
from pathlib import Path
import numpy as np
import thermal_model as tm

ROOT = Path(__file__).resolve().parent.parent
METHODS = ["alarm", "thermaguard", "fixed"]
EXTRA = METHODS + ["tg_heatsink"]     # ThermaGuard fed the heatsink reading, not the air reading
NAMES = {"alarm": "Outside alarm", "thermaguard": "ThermaGuard", "fixed": "Fixed limit",
         "tg_heatsink": "ThermaGuard with heatsink input"}
UNIT = {"alarm": "C", "thermaguard": "C", "fixed": "W", "tg_heatsink": "C"}
MIN_GAP = 2.0      # CHOICE: thresholds sit at least 2 C (or 2 W) above any healthy reading

# How far a real board may differ from what ThermaGuard believes: (low, high).
# Reasons and sources are in MODEL.md.
SPREAD = {
    "r_jc": (0.80, 1.20),      # times the Vishay junction-to-case R values
    "c_jc": (0.80, 1.20),      # times the Vishay C values
    "r_cs": (0.50, 1.00),      # degC/W, grease joint (ThermaGuard believes 0.50)
    "r_sa": (0.70, 1.10),      # times the heatsink-to-air R
    "c_sink": (0.80, 1.20),    # times the heatsink C
    "p_gain": (0.98, 1.02),    # power reading, gain error
    "p_offset": (-1.0, 1.0),   # power reading, W
    "amb_err": (-5.0, 5.0),    # ambient reading, degC
    "sens_err": (-2.0, 2.0),   # heatsink sensor reading, degC
}
BELIEF = dict(r_jc=1.0, c_jc=1.0, r_cs=tm.R_CS, r_sa=1.0, c_sink=1.0,
              p_gain=1.0, p_offset=0.0, amb_err=0.0, sens_err=0.0)

# Every case starts from a warm, healthy 10 W. A case is a list of (watts, seconds).
P0 = tm.P_NORMAL
REST = [(P0, 60.0)]            # keep watching, because the heatsink sensor is late
FAULTS = {"100 W fault": [(100, 1500.0)], "40 W fault": [(40, 1500.0)]}
BURSTS = {
    "30 W for 10 s": [(30, 10.0)] + REST,
    "35 W for 5 s": [(35, 5.0)] + REST,
    "50 W for 1 s": [(50, 1.0)] + REST,
    "60 W for 0.3 s": [(60, 0.3)] + REST,
    "100 W for 10 ms": [(100, 0.010)] + REST,
    "100 W for 50 ms": [(100, 0.050)] + REST,
    "150 W for 10 ms": [(150, 0.010)] + REST,
    "200 W for 5 ms": [(200, 0.005)] + REST,
    "100 W for 10 ms, every 0.2 s for 60 s": [(100, 0.010), (P0, 0.190)] * 300 + REST,
    "60 W for 0.1 s, every 1 s for 60 s": [(60, 0.1), (P0, 0.9)] * 60 + REST,
}


def boards(n, seed, scale=1.0, known=None):
    """n random boards. scale stretches every spread around ThermaGuard's belief.
    known names one value that ThermaGuard gets exactly right."""
    rng = np.random.default_rng(seed)
    out = {}
    for k, (lo, hi) in SPREAD.items():
        b = BELIEF[k]
        out[k] = b + (0.0 if k == known else scale) * (rng.uniform(lo, hi, n) - b)
    return out


def nominal():
    return {k: np.array([v]) for k, v in BELIEF.items()}


class Batch:
    """The step 1 circuit for many boards at once, solved exactly.

    For constant power the answer is steady state + a sum of decaying
    exponentials, so any time can be jumped to directly.
    """

    def __init__(self, b, sensor_tau):
        self.n = len(b["r_jc"])
        A, B = [], []
        for i in range(self.n):
            cauer = (tm.CAUER_R * b["r_jc"][i], tm.CAUER_C * b["c_jc"][i])
            m = tm.ThermalModel(1.0, sensors=[("sink", max(sensor_tau, 1e-3))], cauer=cauer,
                                r_sa=tm.R_SA * b["r_sa"][i], c_sink=tm.C_SINK * b["c_sink"][i],
                                r_cs=b["r_cs"][i])
            A.append(m.A); B.append(m.B)
        self.A, self.B = np.array(A), np.array(B)
        lam, V = np.linalg.eig(self.A)                    # an RC ladder has only real decay rates
        self.lam, self.V = lam.real, V.real
        assert np.abs(lam.imag).max() < 1e-6 * np.abs(lam.real).max()
        self.Vi = np.linalg.inv(self.V)
        self.gain = -np.linalg.solve(self.A, self.B)      # steady state per input

    def steady(self, p, amb):
        u = np.stack([np.broadcast_to(p, self.n), np.broadcast_to(amb, self.n)], -1)
        return np.einsum("nij,nj->ni", self.gain, u.astype(float))

    def step(self, x0, p, amb, t):
        """States at each time in t (boards, times, states)."""
        xs = self.steady(p, amb)
        z = np.einsum("nij,nj->ni", self.Vi, x0 - xs)
        e = np.exp(self.lam[:, None, :] * t[None, :, None]) * z[:, None, :]
        return xs[:, None, :] + np.einsum("nij,ntj->nti", self.V, e)


_r = tm.CAUER_R.copy(); _r[-1] += tm.R_CS          # junction down to a heatsink of known temperature
_m = tm.ThermalModel(1.0, fixed_case=True, cauer=(_r, tm.CAUER_C))
_lam, _V = (q.real for q in np.linalg.eig(_m.A))
_Vi, _gain = np.linalg.inv(_V), -np.linalg.solve(_m.A, _m.B[:, 0])


def simulate(b, case, sensor_tau=tm.SENSOR_TAU, cold_guess=False, plant=None, guard=None):
    """What really happens, and what each method sees. Nothing is shut off here."""
    plant = plant or Batch(b, sensor_tau)
    guard = guard or Batch(nominal(), sensor_tau)
    n, amb = plant.n, tm.T_AMBIENT
    meas = lambda p: p * b["p_gain"] + b["p_offset"]
    amb_m = amb + b["amb_err"]
    x = plant.steady(P0, amb)
    # ThermaGuard's own state per board: it has been reading 10 W for a long time
    gx = np.einsum("ij,nj->ni", guard.gain[0], np.stack([meas(P0), amb_m], -1))
    if cold_guess:                                         # just switched on: assumes a cold heatsink
        gx = np.repeat(amb_m[:, None], gx.shape[1], 1)
    kx = meas(P0)[:, None] * _gain                        # rise above the heatsink only
    if cold_guess:
        kx = kx * 0.0
    K = [kx[:, :1]]
    T, J, S, H, P = [np.array([0.0])], [x[:, :1]], [x[:, 5:6]], [gx[:, :1]], [np.full((n, 1), P0)]
    t0 = 0.0
    long_case = len(case) > 10
    for p, dur in case:
        pts = 14 if long_case and dur < 5 else 500
        t = np.geomspace(min(1e-5, dur / 100), dur, pts)
        X = plant.step(x, p, amb, t)
        gs = np.einsum("ij,nj->ni", guard.gain[0], np.stack([meas(p), amb_m], -1))
        z = (gx - gs) @ guard.Vi[0].T
        g = np.exp(guard.lam[0][None, :] * t[:, None])
        GX = gs[:, None, :] + np.einsum("nj,tj,ij->nti", z, g, guard.V[0])
        ks = meas(p)[:, None] * _gain
        KX = ks[:, None, :] + np.einsum("nj,tj,ij->nti", (kx - ks) @ _Vi.T,
                                        np.exp(_lam[None, :] * t[:, None]), _V)
        K.append(KX[:, :, 0]); kx = KX[:, -1]
        T.append(t0 + t); J.append(X[:, :, 0]); S.append(X[:, :, 5]); H.append(GX[:, :, 0])
        P.append(np.full((n, pts), float(p)))
        x, gx, t0 = X[:, -1], GX[:, -1], t0 + dur
    J, S, H, P, K = (np.concatenate(q, 1) for q in (J, S, H, P, K))
    return {"t": np.concatenate(T), "junction": J, "alarm": S + b["sens_err"][:, None],
            "tg_heatsink": S + b["sens_err"][:, None] + K,
            "thermaguard": H, "fixed": P * b["p_gain"][:, None] + b["p_offset"][:, None]}


def crossing(t, y, level):
    """First time each row reaches level (inf if never)."""
    hit = y >= level
    i = hit.argmax(1)
    r = np.arange(len(y))
    out = np.where(hit.any(1), t[i], np.inf)
    k = hit.any(1) & (i > 0)
    y0, y1 = y[r, i - 1], y[r, i]
    with np.errstate(divide="ignore", invalid="ignore"):
        mid = t[i - 1] + (level - y0) / (y1 - y0) * (t[i] - t[i - 1])
    return np.where(k, mid, out)


class Scored:
    """All boards x cases, reduced to two numbers per method.

    For a real fault:  best = the highest threshold that still trips in time.
    For a safe burst:  best = the highest reading, so any threshold above it is quiet.
    """

    def __init__(self, b, cases, sensor_tau=tm.SENSOR_TAU, cold_guess=False, keep=False):
        plant, guard = Batch(b, sensor_tau), Batch(nominal(), sensor_tau)
        self.b, self.names, self.runs = b, list(cases), {}
        fault, best, peak = [], {m: [] for m in EXTRA}, []
        for name, case in cases.items():
            r = simulate(b, case, sensor_tau, cold_guess, plant, guard)
            t175 = crossing(r["t"], r["junction"], tm.T_LIMIT)
            fault.append(np.isfinite(t175)); peak.append(r["junction"].max(1))
            before = r["t"][None, :] <= t175[:, None]
            before |= ~np.isfinite(t175)[:, None]
            for m in EXTRA:
                best[m].append(np.where(before, r[m], -np.inf).max(1))
            r["t175"] = t175
            if keep:
                self.runs[name] = r
        self.fault, self.peak = np.array(fault), np.array(peak)
        self.best = {m: np.array(v) for m, v in best.items()}
        idle = simulate(b, [(P0, 60.0)], sensor_tau, False, plant, guard)
        self.idle = {m: idle[m].max() for m in EXTRA}    # highest healthy reading

    def missed(self, m, th):
        return self.fault & (self.best[m] < th)

    def false(self, m, th):
        return ~self.fault & (self.best[m] >= th)

    def trip(self, m, name, th):
        r = self.runs[name]
        return crossing(r["t"], r[m], th)


def tune(s, m):
    """THE RULE, the same for every method:
    0. never trip a healthy 10 W board (stay at least MIN_GAP above its reading),
    1. then miss as few real faults as possible,
    2. then make as few false shutdowns as possible,
    3. then take the middle of the best range."""
    edges = np.unique(np.r_[s.idle[m] + MIN_GAP, s.best[m].ravel()])
    edges = edges[edges >= s.idle[m] + MIN_GAP]
    mids = (edges[:-1] + edges[1:]) / 2
    f = np.sort(s.best[m][s.fault]); q = np.sort(s.best[m][~s.fault])
    miss = np.searchsorted(f, mids)
    false = len(q) - np.searchsorted(q, mids)
    order = np.lexsort((false, miss))
    k = order[0]
    same = (miss == miss[k]) & (false == false[k])
    lo, hi = edges[:-1][same].min(), edges[1:][same].max()
    return (lo + hi) / 2, lo, hi


def write(name, rows):
    with open(ROOT / "results" / name, "w", newline="") as f:
        csv.writer(f).writerows(rows)


def show(x):
    return "never" if not np.isfinite(x) else ("0" if x < 1e-4 else f"{x*1e3:.0f} ms" if x < 1 else f"{x:.1f} s")


def job(a):
    """One batch of random boards (run in parallel)."""
    n, seed, scale, tau, cases, cold, keep = a[:7]
    return Scored(boards(n, seed, scale, *a[7:]), cases, tau, cold, keep)


def spread_text(t):
    return show(t[0]) if len(t) == 1 else f"{show(np.median(t))} ({show(t.min())} to {show(t.max())})"


def main():
    N, M = 1000, 400
    cases = {**FAULTS, **BURSTS}
    nf, D = len(FAULTS), tm.SENSOR_TAU
    powers = [25, 30, 35, 40, 50, 60, 80, 100, 150, 200, 300]
    steady = {f"{p}": [(p, 3000.0)] for p in powers}
    restart = {k: [(P0, 1.0)] + v for k, v in FAULTS.items()}
    delays, sizes = [0, 1, 10, 20], [1.5, 2.0]
    jobs = [(N, 1, 1.0, D, cases, False, False), (N, 2, 1.0, D, cases, False, False),
            (N, 3, 0.5, D, cases, False, False), (N, 4, 0.5, D, cases, False, False),
            (M, 5, 1.0, D, steady, False, False), (M, 6, 1.0, D, restart, True, False),
            (N, 2, 1.0, D, FAULTS, False, True), (N, 4, 0.5, D, FAULTS, False, True)]
    jobs += [(M, 7 + k, z, D, cases, False, False) for z in sizes for k in (0, 1)]
    jobs += [(M, 9 + k, 1.0, d, cases, False, False) for d in delays for k in (0, 1)]
    jobs += [(N, 11 + k, 1.0, D, cases, False, False, "r_cs") for k in (0, 1)]
    retune = range(21, 28)                   # other random boards to tune on: is 72% luck?
    jobs += [(N, k, 1.0, D, cases, False, False) for k in retune]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(job, jobs))
    ideal = Scored(nominal(), cases, keep=True)
    train, test, htrain, htest, stdy, rst, times, htimes = res[:8]

    # ---- thresholds and the one table
    blocks = [("Perfect knowledge", ideal, ideal, ideal), ("Half the errors", htrain, htest, htimes),
              ("Full errors", train, test, times)]
    TH, table, stats = {}, [["block", "case"] + [NAMES[m] for m in METHODS]], []
    print("Peak junction, as designed / hottest of", N, "boards / boards that really reach 175 C")
    for i, c in enumerate(cases):
        print(f"  {c:<40}{ideal.peak[i, 0]:7.1f}{test.peak[i].max():7.1f}{test.fault[i].sum():6d}")
    print("\nTHRESHOLDS from the one rule")
    for label, tr, te, tt in blocks:
        TH[label] = {}
        for m in EXTRA:
            TH[label][m], lo, hi = tune(tr, m)
            print(f"  {label:<18}{NAMES[m]:<32}{TH[label][m]:7.1f} {UNIT[m]}  best range {lo:.1f} to {hi:.1f}, healthy up to {tr.idle[m]:.1f}")
        th = TH[label]
        table.append([label, "threshold"] + [f"{th[m]:.1f} {UNIT[m]}" for m in METHODS])
        for i, name in enumerate(FAULTS):
            table.append([label, name + ", trip time"] + [spread_text(tt.trip(m, name, th[m])) for m in METHODS])
            table.append([label, name + ", missed"] + [f"{te.missed(m, th[m])[i].sum()}/{te.fault.shape[1]}" for m in METHODS])
        safe, hot = (~te.fault[nf:]).sum(), te.fault[nf:].sum()
        table.append([label, "safe bursts, false shutdowns"] + [f"{te.false(m, th[m])[nf:].sum()}/{safe}" for m in METHODS])
        table.append([label, "bursts that really reach 175 C, missed"] + [f"{te.missed(m, th[m])[nf:].sum()}/{hot}" for m in METHODS])
    print("\nTHE COMPARISON")
    for r in table:
        print("  " + " | ".join(r))
    write("method_comparison.csv", table)

    rows = [["case", "peak_junction_as_designed_C", "peak_junction_hottest_board_C", "boards_reaching_175C"] +
            [f"{m}_{x}" for m in METHODS for x in ("trip_perfect_s", "missed_boards_full_errors", "false_boards_full_errors")]]
    print("\nCASE BY CASE: trip with perfect knowledge | missed, false out of", N, "boards with full errors")
    for i, c in enumerate(cases):
        row, line = [c, f"{ideal.peak[i, 0]:.1f}", f"{test.peak[i].max():.1f}", int(test.fault[i].sum())], f"  {c:<40}"
        for m in METHODS:
            t = ideal.trip(m, c, TH["Perfect knowledge"][m])[0]
            q = TH["Full errors"][m]
            a, b = int(test.missed(m, q)[i].sum()), int(test.false(m, q)[i].sum())
            row += ["never" if np.isinf(t) else f"{t:.4g}", a, b]
            line += f"{show(t):>9} |{a:5d}{b:5d}  "
        rows.append(row); print(line)
    write("method_cases.csv", rows)

    # ---- every threshold, not just the chosen one
    low = test.idle["alarm"] + MIN_GAP       # lower than this would trip healthy boards
    grid = {"alarm": np.arange(np.ceil(low), 131, 2.0), "thermaguard": np.arange(110, 191, 2.5),
            "fixed": np.r_[np.arange(14, 60, 1.0), np.arange(60, 206, 5.0)]}
    rows = [["errors", "method", "threshold", "unit", "missed_100W_pct", "missed_40W_pct", "false_shutdown_pct"]]
    sweep = {}
    for label, te in (("full", test), ("half", htest)):
        for m in METHODS:
            q = []
            for g in grid[m]:
                miss = te.missed(m, g); f = te.false(m, g)[nf:].sum() / (~te.fault[nf:]).sum()
                q.append([100 * miss[0].mean(), 100 * miss[1].mean(), 100 * f])
                rows.append([label, m, g, UNIT[m]] + [f"{v:.1f}" for v in q[-1]])
            sweep[label, m] = np.array(q)
    write("method_threshold_sweep.csv", rows)

    # a gentler rule, as a check that the answer doesn't hang on one unlucky board
    print("\nIF 1% OF FAULTS MAY BE MISSED instead of none (full errors)")
    for m in EXTRA:
        f = np.sort(train.best[m][:nf][train.fault[:nf]])
        g = max(f[int(0.01 * len(f))], train.idle[m] + MIN_GAP)
        print(f"  {NAMES[m]:<32}{g:7.1f}  missed {100*test.missed(m, g)[:nf].mean():.1f}%  false {100*test.false(m, g)[nf:].sum()/(~test.fault[nf:]).sum():.0f}%")

    # ---- would a small filter error change any decision? (basis for the limit in SPEC.md)
    print("\nIF THERMAGUARD'S ESTIMATE IS OFF BY 0.5 C")
    for label, _, te, _ in blocks:
        g = TH[label]["thermaguard"]
        d = [((te.missed("thermaguard", g + e) != te.missed("thermaguard", g)) |
              (te.false("thermaguard", g + e) != te.false("thermaguard", g))).sum() for e in (-0.5, 0.5)]
        print(f"  {label:<18} decisions that change: {d[0]} or {d[1]} of {te.fault.size}")

    # ---- steady faults of any size with the full-error thresholds
    th = TH["Full errors"]
    print("\nOTHER STEADY FAULTS: missed % of the boards that really reach 175 C")
    rows = [["fault_W", "boards_reaching_175C_pct"] + [f"{m}_missed_pct" for m in METHODS]]
    for i, p in enumerate(powers):
        n = max(stdy.fault[i].sum(), 1)
        rows.append([p, f"{100*stdy.fault[i].mean():.0f}"] + [f"{100*stdy.missed(m, th[m])[i].sum()/n:.0f}" for m in METHODS])
        print("  ", rows[-1])
    write("method_sustained_faults.csv", rows)

    # ---- robustness: error size, sensor delay, heatsink input, restart
    print("\nROBUSTNESS (thresholds tuned again each time with the same rule)")
    rows = [["what", "value", "method", "threshold", "missed_100W_pct", "missed_40W_pct", "false_shutdown_pct"]]
    pairs = [("error_size", 0.5, htrain, htest), ("error_size", 1.0, train, test)]
    pairs += [("error_size", z, res[8 + 2 * i], res[9 + 2 * i]) for i, z in enumerate(sizes)]
    k = 8 + 2 * len(sizes)
    pairs += [("sensor_delay_s", d, res[k + 2 * i], res[k + 1 + 2 * i]) for i, d in enumerate(delays)]
    pairs += [("grease_joint_known", 1.0, res[-9], res[-8])]
    pairs += [("other_tuning_boards", k, res[i - 7], test) for i, k in enumerate(retune)]
    for what, v, a, b in pairs:
        for m in (EXTRA if what != "sensor_delay_s" else ["alarm"]):
            g = tune(a, m)[0]
            miss = b.missed(m, g); f = b.false(m, g)[nf:].sum() / (~b.fault[nf:]).sum()
            rows.append([what, v, m, f"{g:.1f}", f"{100*miss[0].mean():.1f}", f"{100*miss[1].mean():.1f}", f"{100*f:.1f}"])
            print("  ", rows[-1])
    for m in ("thermaguard", "tg_heatsink"):
        miss = rst.missed(m, th[m]).mean(1) * 100
        rows.append(["restart_1s_before_fault", 1.0, m, f"{th[m]:.1f}", f"{miss[0]:.1f}", f"{miss[1]:.1f}", ""])
        print("  ", rows[-1])
    write("method_robustness.csv", rows)

    noise(th["fixed"])
    figure(test, grid, sweep, TH)


def noise(limit):
    print(f"\nNOISE: chance that the {limit:.1f} W limit trips on a safe load, 10,000 readings a second")
    rows = [["noise_W_rms", "false_trip_35W_for_5s_pct", "false_trip_10W_for_1h_pct"]]
    for sd in (0.05, 0.5, 1.0, 2.0, 5.0):
        q = lambda p: 0.5 * erfc((limit - p) / sd / sqrt(2))
        pr = lambda p, sec: -100 * np.expm1(sec * 1e4 * np.log1p(-q(p)))
        rows.append([sd, f"{pr(35, 5):.1f}", f"{pr(10, 3600):.1f}"]); print("  ", rows[-1])
    write("method_noise.csv", rows)
    g = tm.ThermalModel(1e-4); x = g.steady(P0, tm.T_AMBIENT)
    r = g.run(np.r_[200.0, np.full(20, P0)], start=x)["junction"]
    print(f"   one wrong 100 us reading of 200 W: the limit trips, ThermaGuard's estimate moves {r.max()-r[0]:.1f} C")
    rng = np.random.default_rng(0)
    r = g.run(P0 + rng.normal(0, 5, 50000), start=x)["junction"]
    print(f"   5 W rms noise moves ThermaGuard's estimate by {r.std():.2f} C rms")


def figure(test, grid, sweep, TH):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
    COL = {"alarm": "#f47230", "thermaguard": "#257de0", "fixed": "#00b894"}
    plt.rcParams.update({"font.size": 10.5, "font.family": "DejaVu Sans", "text.color": INK,
                         "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})
    fig, ax = plt.subplots(figsize=(9.6, 6.2), dpi=160)
    xy = lambda q: (q[:, :2].mean(1), q[:, 2])
    for m, mk in (("fixed", "s"), ("alarm", "^"), ("thermaguard", "o")):
        ax.plot(*xy(sweep["full", m]), color=COL[m], lw=2, marker=mk, ms=4, zorder=3)
    ax.plot(*xy(sweep["half", "thermaguard"]), color=COL["thermaguard"], lw=2, ls=(0, (6, 2)), alpha=0.6, zorder=2)
    for m, mk in (("fixed", "s"), ("alarm", "^"), ("thermaguard", "o")):
        th = TH["Full errors"][m]; nf = len(FAULTS)
        x = 100 * test.missed(m, th)[:nf].mean()
        y = 100 * test.false(m, th)[nf:].sum() / (~test.fault[nf:]).sum()
        ax.plot([x], [y], mk, ms=12, color=COL[m], mec=INK, mew=1.5, zorder=5, clip_on=False)
    box = dict(fc="white", ec="none", pad=1.5)
    ax.text(24, 82.5, "Fixed power limit", va="bottom", bbox=box)
    ax.text(4.5, 34, "ThermaGuard, full errors", bbox=box)
    ax.annotate("ThermaGuard, half the errors (dashed)", (0.8, 5), (15, 18), va="center", bbox=box,
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.text(57, 6, "Outside alarm", bbox=box)
    ax.set(xlim=(-2.5, 102), ylim=(-2.5, 102), xlabel="Faults missed (%), 100 W and 40 W counted equally",
           ylabel="Safe bursts shut down by mistake (%)")
    ax.grid(color=GRID, lw=0.8); ax.set_axisbelow(True)
    for q in ("top", "right"):
        ax.spines[q].set_visible(False)
    for q in ("left", "bottom"):
        ax.spines[q].set_color("#bbbbbb")
    ax.tick_params(length=0)
    fig.subplots_adjust(left=0.085, right=0.97, top=0.85, bottom=0.15)
    fig.text(0.02, 0.945, "Every threshold for every method: closer to the bottom left is better", fontsize=14, weight="bold")
    fig.text(0.02, 0.9, "Each small mark is one threshold. The big outlined mark is the one the rule picked. 1,000 simulated boards.",
             fontsize=10, color=MUTED)
    fig.savefig(ROOT / "figures/method_tradeoff.png")


if __name__ == "__main__":
    main()

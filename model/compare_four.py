"""Step 3: compare four ways to protect the MOSFET, on the cases in TEST_PLAN.md.

    alarm    heatsink sensor over a temperature
    tg       ThermaGuard: heatsink sensor + calculated rise above the heatsink
    fixed    power reading over a limit, trips at once
    delayed  power reading over a limit for a set time
    tg_air   step 2's ThermaGuard (reads the air), kept only to see what changed

This file does the main table. compare_four_repeats.py does the repeats A to J.
Under a minute on 4 cores. Writes results/four_*.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import thermal_model as tm
import step3_cases as sc

ROOT = Path(__file__).resolve().parent.parent
METHODS = ["alarm", "tg", "fixed", "delayed"]
NAMES = {"alarm": "Outside alarm", "tg": "ThermaGuard", "fixed": "Fixed limit",
         "delayed": "Delayed limit", "tg_air": "ThermaGuard, old air input"}
UNIT = {"alarm": "C", "tg": "C", "fixed": "W", "tg_air": "C"}
CASES = list(sc.CASES)
GROUP = {**{k: "sustained" for k in sc.SUSTAINED}, **{k: "single" for k in sc.SINGLE},
         **{k: "repeated" for k in sc.REPEATED}}
G = np.array([GROUP[c] for c in CASES])
PMAX = np.array([sc.CASE_W[c] for c in CASES])


# ------------------------------------------------------------------ boards
def boards(n, seed, scale=1.0, known=None):
    rng = np.random.default_rng(seed)
    out = {}
    for k, (lo, hi) in sc.SPREAD.items():
        b = sc.BELIEF[k]
        out[k] = b + (0.0 if k == known else scale) * (rng.uniform(lo, hi, n) - b)
    return out


def as_designed():
    return {k: np.array([v]) for k, v in sc.BELIEF.items()}


class Modes:
    """A linear circuit x' = Ax + Bu split into separate decays, for many boards."""

    def __init__(self, A, B):
        lam, V = np.linalg.eig(A)
        assert np.abs(lam.imag).max() < 1e-6 * np.abs(lam.real).max()
        self.lam, self.V = lam.real, V.real
        self.Bz = np.linalg.solve(self.V, B) / -self.lam[..., None]     # steady state per input


def plant(b, tau):
    """The real boards. States: 4 ladder nodes, heatsink, sensor."""
    A, B = [], []
    for i in range(len(b["r_jc"])):
        cauer = (tm.CAUER_R * b["r_jc"][i], tm.CAUER_C * b["c_jc"][i])
        m = tm.ThermalModel(1.0, sensors=[("sink", tau)], cauer=cauer, r_sa=tm.R_SA * b["r_sa"][i],
                            c_sink=tm.C_SINK * b["c_sink"][i], r_cs=b["r_cs"][i])
        a = m.A.copy()
        # the sensor sits beside the MOSFET: it reads r_place x (heat into the heatsink) low
        q = b["r_place"][i] / (cauer[0][-1] + b["r_cs"][i]) / tau
        a[5, 4] += q; a[5, 3] -= q
        A.append(a); B.append(m.B)
    return Modes(np.array(A), np.array(B))


_r = tm.CAUER_R.copy(); _r[-1] += tm.R_CS           # junction down to a heatsink of known temperature
_m = tm.ThermalModel(1.0, fixed_case=True, cauer=(_r, tm.CAUER_C))
RISE = Modes(_m.A, _m.B[:, :1])                     # ThermaGuard's own model: rise above the heatsink
_m = tm.ThermalModel(1.0)
AIR = Modes(_m.A, _m.B)                             # step 2's ThermaGuard: everything down to the air


# -------------------------------------------------------------- simulation
class Sim:
    """All boards through one case at a time. Nothing is ever switched off here."""

    def __init__(self, b, tau=tm.SENSOR_TAU, air=tm.T_AMBIENT, cold=False):
        self.b, self.n, self.air, self.cold = b, len(b["r_jc"]), air, cold
        self.p = plant(b, tau)
        self.meas = lambda w: w * b["p_gain"] + b["p_offset"]
        self.cache = {}

    def start(self):
        m0 = self.meas(sc.P0)
        z = self.p.Bz[:, :, 0] * sc.P0 + self.p.Bz[:, :, 1] * self.air
        k = np.zeros((self.n, 4)) if self.cold else m0[:, None] * RISE.Bz[:, 0]
        a = (0.0 if self.cold else m0[:, None]) * AIR.Bz[:, 0] + (self.air + self.b["amb_err"])[:, None] * AIR.Bz[:, 1]
        return z, k, a

    def steady(self, w):
        m = self.meas(w)[:, None]
        return (self.p.Bz[:, :, 0] * w + self.p.Bz[:, :, 1] * self.air, m * RISE.Bz[:, 0],
                m * AIR.Bz[:, 0] + (self.air + self.b["amb_err"])[:, None] * AIR.Bz[:, 1])

    def grid(self, dur, pts):
        key = (dur, pts)
        if key not in self.cache:
            t = np.geomspace(min(1e-5, dur / 100), dur, pts)
            self.cache[key] = (t, np.exp(self.p.lam[:, None, :] * t[:, None]),
                               np.exp(RISE.lam * t[:, None]), np.exp(AIR.lam * t[:, None]))
        return self.cache[key]

    def read(self, d, s, t=None, e=None):
        """Junction, sensor, ThermaGuard and old ThermaGuard at times t (one per board) or on a grid e."""
        if e is None:
            e = (np.exp(self.p.lam * t[:, None])[:, None], np.exp(RISE.lam * t[:, None])[:, None],
                 np.exp(AIR.lam * t[:, None])[:, None])
            kt = "nj,nij,j->ni"
        else:
            kt = "nj,ij,j->ni"
        V = self.p.V
        J = np.einsum("nj,nij,nj->ni", d[0], e[0], V[:, 0]) + (s[0] * V[:, 0]).sum(1)[:, None]
        S = np.einsum("nj,nij,nj->ni", d[0], e[0], V[:, 5]) + (s[0] * V[:, 5]).sum(1)[:, None]
        S = S + self.b["sens_err"][:, None]
        K = np.einsum(kt, d[1], e[1], RISE.V[0]) + (s[1] @ RISE.V[0])[:, None]
        A = np.einsum(kt, d[2], e[2], AIR.V[0]) + (s[2] @ AIR.V[0])[:, None]
        return J, S, S + K, A

    def run(self, case, series=False):
        """Returns, per board: is it a fault, when, and for every method the highest reading
        seen before the junction reaches 175 C (the whole run if it never does)."""
        n = self.n
        x = self.start()
        if self.cold:
            case = [(sc.P0, 1.0)] + case
        best = np.full((3, n), -np.inf)
        t175, peak = np.full(n, np.inf), np.full(n, -np.inf)
        timer = np.zeros((len(sc.TIMERS), n)); top = timer.copy()
        t0, many = 0.0, len(case) > 10
        for w, dur in case:
            pts = (6 if w != sc.P0 else 4) if many and dur < 5 else 400 if dur > 100 else 80
            t, *e = self.grid(dur, pts)
            s = self.steady(w)
            d = tuple(a - c for a, c in zip(x, s))
            J, S, H, A = self.read(d, s, e=e)
            alive = np.isinf(t175)
            hit = (J >= tm.T_LIMIT).any(1) & alive
            stop = np.full(n, dur)
            peak = np.maximum(peak, J.max(1))
            if hit.any():                          # find the exact moment by halving the interval
                i = (J >= tm.T_LIMIT).argmax(1)
                hi = t[i]; lo = np.where(i > 0, t[i - 1], 0.0)
                for _ in range(45):
                    mid = (lo + hi) / 2
                    up = self.read(d, s, t=mid)[0][:, 0] >= tm.T_LIMIT
                    lo, hi = np.where(up, lo, mid), np.where(up, mid, hi)
                stop = np.where(hit, hi, dur)
                at = self.read(d, s, t=stop)
                for k in range(3):
                    best[k] = np.where(alive, np.maximum(best[k], at[k + 1][:, 0]), best[k])
                t175 = np.where(hit, t0 + stop, t175)
            ok = (t[None] <= stop[:, None]) & alive[:, None]
            for k, q in enumerate((S, H, A)):
                best[k] = np.maximum(best[k], np.where(ok, q, -np.inf).max(1))
            for k, rate in enumerate(sc.TIMERS.values()):
                if w > sc.P0:
                    timer[k] += stop
                    top[k] = np.where(alive, np.maximum(top[k], timer[k]), top[k])
                else:
                    timer[k] = 0.0 if rate is None else np.maximum(0.0, timer[k] - rate * dur)
            x = tuple(c + a * q[..., -1, :] for a, c, q in zip(d, s, e))
            t0 += dur
            if series:
                return t, J, S, H, A, t175
            if np.isfinite(t175).all():
                break
        return dict(fault=np.isfinite(t175), t175=t175, peak=peak, alarm=best[0], tg=best[1], tg_air=best[2],
                    fixed=self.meas(max(w for w, _ in case)), timer=np.round(top, 8))


class Scored:
    """Boards x cases, boiled down to one number per method (two for the delayed limit)."""

    def __init__(self, b, names=CASES, **kw):
        s = Sim(b, **kw)
        r = [s.run(sc.CASES[c]) for c in names]
        self.names = list(names)
        for k in ("fault", "t175", "peak", "alarm", "tg", "tg_air", "fixed"):
            setattr(self, k, np.array([q[k] for q in r]))
        self.timer = {k: np.array([q["timer"][i] for q in r]) for i, k in enumerate(sc.TIMERS)}
        t, J, S, H, A, _ = s.run([(sc.P0, 60.0)], series=True) if not s.cold else (None,) * 6
        self.idle = None if t is None else {"alarm": S.max(), "tg": H.max(), "tg_air": A.max(),
                                            "fixed": s.meas(sc.P0).max()}

    def trips(self, m, th):
        """Does the method say "off" before the junction reaches 175 C?"""
        if m == "delayed":
            L, D, kind = th
            return (self.fixed >= L) & (self.timer[kind] >= D)
        return getattr(self, m) >= th

    def missed(self, m, th):
        return self.fault & ~self.trips(m, th)

    def false(self, m, th):
        return ~self.fault & self.trips(m, th)


# ------------------------------------------------------------------ tuning
def pick(miss, false, allow):
    """Fewest misses (beyond the allowance), then fewest false shutdowns, then fewest misses."""
    return np.lexsort((miss, false, np.maximum(miss - allow, 0)))[0]


def tune(s, m, use=None, allow=0.0):
    """The one rule from TEST_PLAN.md section 5. use = which cases, allow = share of faults."""
    use = np.ones(len(s.names), bool) if use is None else use
    fault = s.fault[use]
    allow = allow * fault.sum()
    if m == "delayed":
        q = [(tune_delayed(s, k, use, allow), k) for k in sc.TIMERS]
        return q
    v, floor = getattr(s, m)[use], s.idle[m] + sc.LIMIT_GAP
    edges = np.unique(np.r_[floor, v.ravel()])
    edges = edges[edges >= floor]
    if len(edges) == 1:
        edges = np.r_[edges, edges[0] + 1.0]
    mids = (edges[:-1] + edges[1:]) / 2
    miss = np.searchsorted(np.sort(v[fault]), mids)
    false = (~fault).sum() - np.searchsorted(np.sort(v[~fault]), mids)
    k = pick(miss, false, allow)
    same = (miss == miss[k]) & (false == false[k])
    lo, hi = edges[:-1][same].min(), edges[1:][same].max()
    return (lo + hi) / 2, lo, hi


def tune_delayed(s, kind, use, allow):
    """Tries every watts setting on a 0.25 W grid with every delay that makes a difference."""
    p, run, fault = s.fixed[use].ravel(), s.timer[kind][use].ravel(), s.fault[use].ravel()
    o = np.argsort(run, kind="stable")
    p, run, fault = p[o], run[o], fault[o]
    cut = np.nonzero(np.diff(np.r_[0.0, run]) > 0)[0]          # delay between run[i-1] and run[i]
    lo, hi = np.r_[0.0, run][cut], run[cut]
    found, least = [], np.inf
    for L in np.arange(np.ceil((s.idle["fixed"] + sc.LIMIT_GAP) / sc.L_STEP) * sc.L_STEP, p.max(), sc.L_STEP):
        on = p >= L
        if max((fault & ~on).sum() - allow, 0) > least:
            break                                                  # higher watts can only miss more
        cf = np.r_[np.cumsum((on & fault)[::-1])[::-1], 0][cut]    # caught faults for each delay
        cs = np.r_[np.cumsum((on & ~fault)[::-1])[::-1], 0][cut]
        miss = fault.sum() - cf
        k = pick(miss, cs, allow)
        least = min(least, max(miss[k] - allow, 0))
        found.append((max(miss[k] - allow, 0), cs[k], miss[k], L, lo[(miss == miss[k]) & (cs == cs[k])].min(),
                      hi[(miss == miss[k]) & (cs == cs[k])].max()))
    b = min(q[:3] for q in found)
    tied = [q for q in found if q[:3] == b]
    q = tied[len(tied) // 2]
    return dict(L=q[3], D=(q[4] + q[5]) / 2, lo=q[4], hi=q[5], L_lo=tied[0][3], L_hi=tied[-1][3], miss=q[2], false=q[1])


def thresholds(s, use=None, allow=0.0, kind=None, methods=METHODS + ["tg_air"]):
    """All thresholds. kind fixes the delayed limit's timer type; None = the best on these boards."""
    out, info = {}, {}
    for m in methods:
        if m == "delayed":
            q = [(r["miss"] if allow == 0 else max(r["miss"] - allow, 0), r["false"], i, k, r)
                 for i, (r, k) in enumerate(tune(s, m, use, allow)) if kind in (None, k)]
            r, k = min(q, key=lambda a: a[:3])[4], min(q, key=lambda a: a[:3])[3]
            out[m], info[m] = (r["L"], r["D"], k), {a[3]: a[4] for a in q}
        else:
            out[m], *info[m] = tune(s, m, use, allow)
    return out, info


# --------------------------------------------------------------- reporting
def write(name, rows):
    with open(ROOT / "results" / name, "w", newline="") as f:
        csv.writer(f).writerows(rows)


def sec(x):
    return "never" if not np.isfinite(x) else "0" if x < 1e-4 else f"{x*1e3:.1f} ms" if x < 0.0995 else \
        f"{x*1e3:.0f} ms" if x < 1 else f"{x:.1f} s"


def th_text(m, th):
    return f"{th[0]:.2f} W for {sec(th[1])}, {th[2]}" if m == "delayed" else f"{th:.1f} {UNIT[m]}"


def share(a, of):
    return (int(a.sum()), int(of.sum()))


def groups(s, th, m, use=None):
    """The rows of the table: (count, out of) for each group."""
    use = np.ones(len(CASES), bool) if use is None else use
    out = {}
    for g in ("sustained", "single", "repeated"):
        q = (G == g) & use
        out["missed", g] = share(s.missed(m, th)[q], s.fault[q])
        out["false", g] = share(s.false(m, th)[q], ~s.fault[q])
    b = (G != "sustained") & use
    out["missed", "all"] = share(s.missed(m, th)[use], s.fault[use])
    out["false", "bursts"] = share(s.false(m, th)[b], ~s.fault[b])
    return out


def pct(q):
    return float("nan") if q[1] == 0 else 100 * q[0] / q[1]


def trip_times(b, th, kw=None):
    """Trip time in every sustained fault, per board (inf = never)."""
    s = Sim(b, **(kw or {}))
    out = {}
    for c, case in sc.SUSTAINED.items():
        t, J, S, H, A, t175 = s.run(case, series=True)
        meas = s.meas(case[0][0])
        q = {"t175": t175, "fixed": np.where(meas >= th["fixed"], 0.0, np.inf),
             "delayed": np.where(meas >= th["delayed"][0], th["delayed"][1], np.inf)}
        for m, y in (("alarm", S), ("tg", H), ("tg_air", A)):
            hit = y >= th[m]; i = hit.argmax(1); r = np.arange(len(y))
            lo = np.maximum(i - 1, 0)
            with np.errstate(divide="ignore", invalid="ignore"):
                f = np.where(i > 0, (th[m] - y[r, lo]) / (y[r, i] - y[r, lo]), 1.0)
            q[m] = np.where(hit.any(1), t[lo] + f * (t[i] - t[lo]), np.inf)
        out[c] = q
    return out


def score_job(a):
    n, seed, scale, known, names, kw = a
    return Scored(boards(n, seed, scale, known), names, **kw)


def job(n, seed, scale=1.0, known=None, names=CASES, **kw):
    return (n, seed, scale, known, names, kw)


def run_jobs(jobs):
    with ProcessPoolExecutor(4) as ex:
        return list(ex.map(score_job, jobs))


LABEL = {"exact": "Exact values", "half": "Half errors", "full": "Full errors"}


def main():
    exact = Scored(as_designed())
    jobs = [job(sc.N, s, z) for k, z in (("half", 0.5), ("full", 1.0)) for s in sc.SEEDS[k]]
    ht, hs, ft, fs = run_jobs(jobs)
    pairs = {"exact": (exact, exact), "half": (ht, hs), "full": (ft, fs)}
    kind = thresholds(ft)[0]["delayed"][2]                     # timer type chosen on the full-error tuning boards
    print(f"Timer type chosen on the tuning boards: {kind}\n")

    print("WHAT EACH CASE DOES: peak junction as designed (at most, if it reaches 175), share of boards that really fault")
    rows = [["case", "group", "peak_as_designed_C", "reaches_175C_as_designed_s", "half_error_boards_faulting_pct", "full_error_boards_faulting_pct"]]
    for i, c in enumerate(CASES):
        rows.append([c, G[i], f"{exact.peak[i, 0]:.1f}", "never" if np.isinf(exact.t175[i, 0]) else f"{exact.t175[i, 0]:.4g}",
                     f"{100*hs.fault[i].mean():.1f}", f"{100*fs.fault[i].mean():.1f}"])
        print("  %-44s %9s %8s %10s %7s %7s" % tuple(rows[-1]))
    write("four_cases.csv", rows)

    TH, table, detail = {}, [["errors", "row"] + [NAMES[m] for m in METHODS + ["tg_air"]]], []
    detail = [["errors", "case", "boards_faulting"] + [f"{m}_{x}" for m in METHODS + ["tg_air"] for x in ("missed", "false")]]
    for k, (a, b) in pairs.items():
        TH[k], info = thresholds(a, kind=kind)
        print(f"\nTHRESHOLDS, {LABEL[k]}")
        for m in METHODS + ["tg_air"]:
            extra = info[m] if m != "delayed" else {q: round(float(v), 5) for q, v in info[m][kind].items()}
            print(f"  {NAMES[m]:<28}{th_text(m, TH[k][m]):<34} best range {extra if isinstance(extra, dict) else ' to '.join(f'{v:.1f}' for v in extra)}")
        brd = as_designed() if k == "exact" else boards(sc.N, sc.SEEDS[k][1], 0.5 if k == "half" else 1.0)
        tt = trip_times(brd, TH[k])
        table.append([LABEL[k], "threshold"] + [th_text(m, TH[k][m]) for m in METHODS + ["tg_air"]])
        res = {m: groups(b, TH[k][m], m) for m in METHODS + ["tg_air"]}
        for key, name in ((("missed", "sustained"), "sustained faults missed"), (("missed", "single"), "real faults among single bursts, missed"),
                          (("missed", "repeated"), "real faults among repeated bursts, missed"), (("missed", "all"), "ALL FAULTS MISSED"),
                          (("false", "single"), "safe single bursts shut down"), (("false", "repeated"), "safe repeated bursts shut down"),
                          (("false", "bursts"), "ALL SAFE BURSTS SHUT DOWN"), (("false", "sustained"), "safe 25-30 W loads shut down")):
            table.append([LABEL[k], name] + [f"{res[m][key][0]}/{res[m][key][1]}" + (f" ({pct(res[m][key]):.1f}%)" if res[m][key][1] else "")
                                             for m in METHODS + ["tg_air"]])
        for c in ("25 W forever", "40 W forever", "100 W forever", "300 W forever"):
            table.append([LABEL[k], f"trip time, {c[:-8]}"] + [sec(np.median(tt[c][m])) for m in METHODS + ["tg_air"]])
        for i, c in enumerate(CASES):
            row = [LABEL[k], c, int(b.fault[i].sum())]
            for m in METHODS + ["tg_air"]:
                row += [int(b.missed(m, TH[k][m])[i].sum()), int(b.false(m, TH[k][m])[i].sum())]
            detail.append(row)
        rows = [["fault_W", "junction_at_175C_s_median", "earliest_s"] + [f"{m}_trip_s_median" for m in METHODS] + [f"{m}_missed_pct" for m in METHODS]]
        for i, c in enumerate(sc.SUSTAINED):
            f = b.fault[i]
            rows.append([sc.SUSTAINED_W[i], f"{np.median(tt[c]['t175']):.4g}", f"{tt[c]['t175'].min():.4g}"] +
                        [f"{np.median(tt[c][m]):.4g}" for m in METHODS] + [f"{100*b.missed(m, TH[k][m])[i].sum()/max(f.sum(),1):.1f}" for m in METHODS])
        write(f"four_fault_powers_{k}.csv", rows)
        print(f"\nFAULT POWERS, {LABEL[k]}")
        for r in rows:
            print("  " + " | ".join(str(q) for q in r))
    print("\nTHE TABLE")
    for r in table:
        print("  " + " | ".join(r))
    write("four_table.csv", table)
    write("four_case_by_case.csv", detail)
    # would a small filter error change a decision? (basis for the error limit in SPEC.md)
    rows = [["errors", "decisions", "change_if_reading_0.5C_high", "change_if_reading_0.5C_low"]]
    for k, (_, b) in pairs.items():
        g = TH[k]["tg"]; now = b.trips("tg", g)
        rows.append([LABEL[k], now.size] + [int((b.trips("tg", g + e) != now).sum()) for e in (-0.5, 0.5)])
        print("\nIF THERMAGUARD READS 0.5 C WRONG" if k == "exact" else "", rows[-1])
    write("four_half_degree.csv", rows)
    print("\nCASE BY CASE, full errors: faults, then missed/false per method (alarm, tg, fixed, delayed, tg_air)")
    for r in detail[1:]:
        if r[0] == "Full errors":
            print("  %-44s %5d  " % (r[1], r[2]) + "  ".join(f"{r[3+2*i]:>4}/{r[4+2*i]:<4}" for i in range(5)))


if __name__ == "__main__":
    main()

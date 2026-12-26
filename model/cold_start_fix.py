"""The cold-start fix: one lower fixed limit (F) against a margin on the rise above the heatsink (R).

Follows TEST_PLAN_COLD_START.md, which was saved before the first run.

    python3 cold_start_fix.py            everything, about five minutes on 4 cores
    python3 cold_start_fix.py tune full  one part: tune or score, then full, half or exact
    python3 cold_start_fix.py report     tune, score, print, write results/cold_start_*.csv
"""
import csv
import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare_four as cf
import filter_heatsink as fh
import step3_cases as sc
import thermal_model as tm

RAW = cf.ROOT / "build/cold"
LATE = 0.3e-3                                      # s: "off" must come this long before 175 C
MARGIN = np.arange(16) / 8                         # 0/8 ... 15/8
RANGES = {"0 to 40 C": (0, 20, 40), "25 to 40 C": (25, 40)}
AIRS = (0, 20, 25, 40)
HOT = 90.0                                         # sensor reading at a hot restart
WATTS = [*range(22, 121), *range(125, 301, 5)]
BURSTS = [*sc.SINGLE, *sc.REPEATED]
SIZE = {"exact": 0.0, "half": 0.5, "full": 1.0}
SEED = {("full", "tune"): 301, ("full", "score"): 302, ("half", "tune"): 303, ("half", "score"): 304}
DELAYED = {"exact": (22.75, 0.0032), "half": (22.5, 0.0026), "full": (22.5, 0.0021)}   # results/four_table.csv


def corners(size):
    """All 512 boards that have every error at one end of its range."""
    q = np.array(list(itertools.product((0, 1), repeat=9)))
    out = {k: np.full(512, v) for k, v in sc.BELIEF.items()}
    for i, k in enumerate(k for k in sc.SPREAD if k != "amb_err"):
        lo, hi = sc.SPREAD[k]
        out[k] = sc.BELIEF[k] + size * (np.where(q[:, i], hi, lo) - sc.BELIEF[k])
    return out


def boards(errors, use):
    if errors == "exact":
        return cf.as_designed()
    if use == "score":
        return cf.boards(2000, SEED[errors, use], SIZE[errors])
    a, b = cf.boards(1000, SEED[errors, use], SIZE[errors]), corners(SIZE[errors])
    return {k: np.r_[a[k], b[k]] for k in a}


class Bench:
    """Boards with the chip's filter attached. 10 numbers per board: 4 layers, heatsink, sensor, 4 filter sections.
    Everything is linear, so each stretch of constant power is solved exactly."""

    def __init__(self, b):
        self.b, n = b, len(b["r_jc"])
        A, B = np.zeros((n, 10, 10)), np.zeros((n, 10, 3))         # inputs: power, air, 1
        for i in range(n):
            m = tm.ThermalModel(1.0, sensors=[("sink", tm.SENSOR_TAU)], r_sa=tm.R_SA * b["r_sa"][i], c_sink=tm.C_SINK * b["c_sink"][i],
                                cauer=(tm.CAUER_R * b["r_jc"][i], tm.CAUER_C * b["c_jc"][i]), r_cs=b["r_cs"][i])
            A[i, :6, :6], B[i, :6, :2] = m.A, m.B
            q = b["r_place"][i] / (tm.CAUER_R[-1] * b["r_jc"][i] + b["r_cs"][i]) / tm.SENSOR_TAU
            A[i, 5, 4] += q; A[i, 5, 3] -= q                       # the sensor sits beside the MOSFET
        tau, r, g = fh.sections()
        for k in range(4):
            f = 1 / tau[k]
            A[:, 6 + k, 6 + k] = -f; A[:, 6 + k, 5] = f * g[k]
            B[:, 6 + k, 0] = f * r[k] * b["p_gain"]
            B[:, 6 + k, 2] = f * (r[k] * b["p_offset"] + g[k] * b["sens_err"])
        lam, V = np.linalg.eig(A)
        assert np.abs(lam.imag).max() < 1e-9
        self.lam, V = lam.real, V.real
        self.Vi = np.linalg.inv(V)
        self.Z = np.einsum("nij,njk->nik", self.Vi, B) / -self.lam[..., None]   # steady state per input
        self.C = np.stack([V[:, 0], V[:, 5], V[:, 6:].sum(1)], 1)               # junction, sensor, estimate
        self.g = g

    def steady(self, w, air):
        return self.Z[:, :, 0] * w + self.Z[:, :, 1] * air + self.Z[:, :, 2]

    def start(self, how, air):
        if how == "warm":
            return self.steady(sc.P0, air)
        if how == "after reset":
            return self.after_reset(air)
        t = np.full(len(self.lam), float(air)) if how == "cold" else HOT - self.b["sens_err"]
        x = np.repeat(t[:, None], 10, 1)
        x[:, 6:] = np.outer(t + self.b["sens_err"], self.g)        # no power yet: the filter sits at the reading
        return np.einsum("nij,nj->ni", self.Vi, x)

    def after_reset(self, air, wait=1.6384):
        """The worst moment for a reset: junction at 175 C, heatsink still at air temperature. Then the wait, with no power.
        The filter starts again at the heatsink reading and knows nothing of the heat that is left."""
        quiet = Bench({**self.b, "p_offset": self.b["p_offset"] * 0})      # no power reads as exactly 0 W
        b = self.b; n = len(self.lam)
        drop = tm.CAUER_R * b["r_jc"][:, None]; w = (tm.T_LIMIT - air) / (drop.sum(1) + b["r_cs"])
        x = np.full((n, 10), float(air))
        x[:, :4] += (w * b["r_cs"])[:, None] + np.cumsum((w[:, None] * drop)[:, ::-1], 1)[:, ::-1]
        x[:, 6:] = np.outer(air + b["sens_err"], self.g)
        z, zs = np.einsum("nij,nj->ni", quiet.Vi, x), quiet.steady(0.0, air)
        x = np.einsum("nij,nj->ni", np.linalg.inv(quiet.Vi), zs + (z - zs) * np.exp(quiet.lam * wait))
        return np.einsum("nij,nj->ni", self.Vi, x)

    def values(self, z):
        """Sensor and estimate -> what version R compares with its limit, for all 16 margins."""
        s = (self.C[:, 1] * z).sum(-1) + self.b["sens_err"]; e = (self.C[:, 2] * z).sum(-1)
        return e[:, None] + np.maximum(e - s, 0)[:, None] * MARGIN

    def forever(self, w, how, air):
        """Constant fault: does it reach 175 C, and the highest value until 0.3 ms before that."""
        z0, zs = self.start(how, air), self.steady(w, air)
        d = z0 - zs; C = self.C[:, 0]
        J = lambda t: ((zs + d * np.exp(self.lam * t[:, None])) * C).sum(1)
        n = len(d); fault = J(np.full(n, 3000.0)) >= tm.T_LIMIT
        lo, hi = np.full(n, np.log(1e-6)), np.full(n, np.log(3000.0))
        for _ in range(45):                                        # the junction only climbs, so halving finds the moment
            mid = (lo + hi) / 2; up = J(np.exp(mid)) >= tm.T_LIMIT
            lo, hi = np.where(up, lo, mid), np.where(up, mid, hi)
        t = np.maximum(np.exp(hi) - LATE, 0)
        return fault, self.values(zs + d * np.exp(self.lam * t[:, None]))

    def case(self, segs, how, air):
        z = self.start(how, air)
        n = len(z); best = np.full((n, 16), -np.inf); hit = np.full(n, np.inf); t0 = 0.0
        cache = {}; train = len(segs) > 10
        for w, dur in segs:
            if (w, dur) not in cache:
                t = np.geomspace(min(1e-4, dur / 20), dur, 4 if train and dur < 5 else 30)
                e = np.exp(self.lam[:, None] * t[:, None])
                zs = self.steady(w, air)
                # outputs = CE x (state - steady state) + D, for all moments at once
                CE = (self.C[:, :, None] * e[:, None]).reshape(n, -1, 10)
                cache[w, dur] = t, e[:, -1], zs, CE, np.einsum("nkj,nj->nk", self.C, zs)[..., None]
            t, e_end, zs, CE, D = cache[w, dur]
            d = z - zs
            out = (CE @ d[..., None])[..., 0].reshape(n, 3, -1) + D
            alive = np.isinf(hit)
            over = out[:, 0] >= tm.T_LIMIT
            new = over.any(1) & alive
            stop = np.full(n, dur)
            if new.any():
                i = over.argmax(1); hi = t[i]; lo = np.where(i > 0, t[i - 1], 0.0)
                for _ in range(40):
                    mid = (lo + hi) / 2
                    up = ((zs + d * np.exp(self.lam * mid[:, None])) * self.C[:, 0]).sum(1) >= tm.T_LIMIT
                    lo, hi = np.where(up, lo, mid), np.where(up, mid, hi)
                stop = np.where(new, hi - LATE, dur)
                last = self.values(zs + d * np.exp(self.lam * np.maximum(stop, 0)[:, None]))
                use = new & (stop > 0)
                best[use] = np.maximum(best[use], last[use])
                hit = np.where(new, t0 + hi, hit)
            rise = np.maximum(out[:, 2] - out[:, 1] - self.b["sens_err"][:, None], 0)
            v = out[:, 2, :, None] + rise[..., None] * MARGIN
            ok = (t[None] <= stop[:, None]) & alive[:, None]
            if not ok.all():
                v[~ok] = -np.inf
            np.maximum(best, v.max(1), out=best)
            z = zs + d * e_end
            t0 += dur
            if np.isfinite(hit).all():
                break
        return np.isfinite(hit), best


def job(a):
    errors, use, kind, how, air, what = a
    global _bench
    if "_bench" not in globals() or _bench[0] != (errors, use):
        _bench = ((errors, use), Bench(boards(errors, use)))
    b = _bench[1]
    if kind == "forever":
        r = [b.forever(float(w), how, air) for w in what]
    elif kind == "healthy":
        r = [(np.zeros(len(b.lam), bool), b.values(b.steady(sc.P0, air)))]
    else:
        r = [b.case(sc.CASES[c], how, air) for c in what]
    return np.array([q[0] for q in r]), np.array([q[1] for q in r], np.float32)


def simulate(use, e):
    jobs = []
    for e in (e,):
        for air in AIRS:
            jobs.append((e, use, "healthy", "warm", air, ()))
            for how in ("warm", "cold"):
                jobs.append((e, use, "forever", how, air, tuple(WATTS)))
                jobs += [(e, use, "case", how, air, (c,)) for c in sc.REPEATED]
                jobs.append((e, use, "case", how, air, tuple(sc.SINGLE)))
        jobs.append((e, use, "forever", "hot", 40, tuple(WATTS)))
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(job, jobs))
    RAW.mkdir(parents=True, exist_ok=True)
    data = {}
    for (e, _, kind, how, air, what), (f, v) in zip(jobs, res):
        key = f"{e}|{kind}|{how}|{air}"
        if kind == "case":                                         # put the bursts back together in order
            data.setdefault(key, {})[what[0]] = (f, v)
        else:
            data[key] = (f, v)
    flat = {}
    for k, d in data.items():
        if isinstance(d, dict):
            first = [*sc.SINGLE][0]
            d = tuple(np.concatenate([d[first][i], *[d[c][i] for c in sc.REPEATED]]) for i in (0, 1))
        flat[k + "|f"], flat[k + "|v"] = d
    np.savez(RAW / f"{use}_{e}.npz", **flat)
    print(f"{use} {e}: {len(jobs)} jobs done")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        simulate(sys.argv[1], sys.argv[2])
    else:
        import cold_start_report
        if len(sys.argv) == 1:
            for part in itertools.product(("tune", "score"), SIZE):
                simulate(*part)
        cold_start_report.main()

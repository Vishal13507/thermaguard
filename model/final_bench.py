"""The simulated boards of the final comparison, and what each of the five methods sees on them.

Follows TEST_PLAN_FINAL.md. For every run it works out, up to the last moment at which "off" still helps:
the highest heatsink reading (alarm), the highest cautious temperature for all 16 margins (ThermaGuard in
floating point), and the longest time the power was high, for the three timers. final_compare.py does the rest.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import cold_start_fix as cs
import compare_four as cf
import step3_cases as sc
import thermal_model as tm

RAW = cf.ROOT / "build/final2"
LATE, AIRS, WATTS, BURSTS = cs.LATE, (0, 20, 40), cs.WATTS, cs.BURSTS
MIXES = [(how, air) for how in ("warm", "cold") for air in AIRS]
SIZE = cs.SIZE
SEED = {("full", "tune"): 601, ("full", "score"): 602, ("half", "tune"): 603, ("half", "score"): 604}
DRAW = {"full": 605, "half": 606}
RATES = list(sc.TIMERS.values())                  # reset, count down, slow drain
END = 3000.0                                      # s, a constant load is watched this long
NEAR = 0.25                                       # C: from here on the exact Verilog matters


def boards(errors, use):
    if errors == "exact":
        return cf.as_designed()
    if use == "score":
        return cf.boards(2000, SEED[errors, use], SIZE[errors])
    a, b = cf.boards(1000, SEED[errors, use], SIZE[errors]), cs.corners(SIZE[errors])
    return {k: np.r_[a[k], b[k]] for k in a}


class Bench(cs.Bench):
    points = (4, 30)                               # moments looked at in each stretch: in long trains of bursts, and otherwise

    def see(self, z):
        """State -> heatsink reading, and the cautious temperature for all margins."""
        s = (self.C[:, 1] * z).sum(-1) + self.b["sens_err"]
        return s, self.values(z)

    def constant(self, w, how, air, tg=None):
        z0, zs = self.start(how, air), self.steady(w, air)
        d, n = z0 - zs, len(z0)
        at = lambda t: zs + d * np.exp(self.lam * t[:, None])
        J = lambda t: (at(t) * self.C[:, 0]).sum(1)

        def moment(over):                          # everything only climbs here, so halving finds the moment
            lo, hi = np.full(n, np.log(1e-6)), np.full(n, np.log(END))
            for _ in range(45):
                mid = (lo + hi) / 2; up = over(np.exp(mid))
                lo, hi = np.where(up, lo, mid), np.where(up, mid, hi)
            return np.exp(hi)
        fault = J(np.full(n, END)) >= tm.T_LIMIT
        t175 = np.where(fault, moment(lambda t: J(t) >= tm.T_LIMIT), np.inf)
        last = np.where(fault, np.maximum(t175 - LATE, 0), END)
        s, v = self.see(at(last))
        r = dict(fault=fault, t175=t175, sink=s, value=v, timer=np.repeat(last[None], 3, 0), top=last)
        if tg:
            m, limit = tg
            val = lambda t, level: self.see(at(t))[1][:, m] >= level
            r["near"] = np.where(v[:, m] >= limit - NEAR, moment(lambda t: val(t, limit - NEAR)), last)
            r["trip"] = np.where(v[:, m] >= limit, moment(lambda t: val(t, limit)), np.inf)
        return r

    def sink_trip(self, w, how, air, limit):
        """When does the heatsink reading reach the alarm's limit under a constant load? (inf = never)"""
        z0, zs = self.start(how, air), self.steady(w, air); d = z0 - zs
        t = np.geomspace(1e-3, END, 500)
        s = np.einsum("nj,ntj->nt", self.C[:, 1] * d, np.exp(self.lam[:, None] * t[:, None])) + ((self.C[:, 1] * zs).sum(1) + self.b["sens_err"])[:, None]
        hit = s >= limit; i = hit.argmax(1); r = np.arange(len(s)); lo = np.maximum(i - 1, 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            f = np.where(i > 0, (limit - s[r, lo]) / (s[r, i] - s[r, lo]), 1.0)
        return np.where(hit.any(1), t[lo] + f * (t[i] - t[lo]), np.inf)

    def burst(self, segs, how, air, tg=None):
        z = self.start(how, air)
        n = len(z); best, sink = np.full((n, 16), -np.inf), np.full(n, -np.inf)
        t175 = np.full(n, np.inf); t0 = 0.0
        timer, top = np.zeros((3, n)), np.zeros((3, n))
        near, trip, when = np.full(n, np.inf), np.full(n, np.inf), np.zeros(n)
        cache = {}; train = len(segs) > 10
        for w, dur in segs:
            if (w, dur) not in cache:
                t = np.geomspace(min(1e-4, dur / 20), dur, *self.points[:1] if train and dur < 5 else self.points[1:])
                e = np.exp(self.lam[:, None] * t[:, None])
                zs = self.steady(w, air)
                CE = (self.C[:, :, None] * e[:, None]).reshape(n, -1, 10)
                cache[w, dur] = t, e[:, -1], zs, CE, np.einsum("nkj,nj->nk", self.C, zs)[..., None]
            t, e_end, zs, CE, D = cache[w, dur]
            d = z - zs
            out = (CE @ d[..., None])[..., 0].reshape(n, 3, -1) + D
            alive = np.isinf(t175)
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
                s_last, last = self.see(zs + d * np.exp(self.lam * np.maximum(stop, 0)[:, None]))
                use = new & (stop > 0)
                sink[use] = np.maximum(sink[use], s_last[use])
                if tg:
                    m = tg[0]; up = use & (last[:, m] > best[:, m])
                    when[up] = t0 + stop[up]
                    trip = np.where(use & np.isinf(trip) & (last[:, m] >= tg[1]), t0 + hi, trip)
                    near = np.where(use & np.isinf(near) & (last[:, m] >= tg[1] - NEAR), t0 + np.where(i > 0, t[i - 1], 0.0), near)
                best[use] = np.maximum(best[use], last[use])
                t175 = np.where(new, t0 + hi, t175)
            read = out[:, 1] + self.b["sens_err"][:, None]
            v = out[:, 2, :, None] + np.maximum(out[:, 2] - read, 0)[..., None] * cs.MARGIN
            ok = (t[None] <= stop[:, None]) & alive[:, None]
            if not ok.all():
                v[~ok] = -np.inf; read = np.where(ok, read, -np.inf)
            if tg:
                m = tg[0]; q = v[..., m]; k = q.argmax(1); r = np.arange(n)
                first = q >= tg[1] - NEAR; j = first.argmax(1)
                near = np.minimum(near, np.where(first.any(1), t0 + np.where(j > 0, t[j - 1], 0.0), np.inf))
                over = q >= tg[1]                                  # accurate to one point of the time grid, that is enough here
                trip = np.minimum(trip, np.where(over.any(1), t0 + t[over.argmax(1)], np.inf))
                up = q[r, k] > best[:, m]; when[up] = (t0 + t[k])[up]
            np.maximum(best, v.max(1), out=best); np.maximum(sink, read.max(1), out=sink)
            for k, rate in enumerate(RATES):
                if w > sc.P0:
                    timer[k] += np.maximum(stop, 0)
                    top[k] = np.where(alive, np.maximum(top[k], timer[k]), top[k])
                else:
                    timer[k] = 0.0 if rate is None else np.maximum(0.0, timer[k] - rate * dur)
            z = zs + d * e_end
            t0 += dur
            if np.isfinite(t175).all():
                break
        r = dict(fault=np.isfinite(t175), t175=t175, sink=sink, value=best, timer=np.round(top, 8), top=when)
        if tg: r["near"], r["trip"] = np.where(np.isfinite(near), near, when), trip
        return r


def job(a):
    errors, use, kind, how, air, what, tg = a
    global _bench
    if "_bench" not in globals() or _bench[0] != (errors, use):
        _bench = ((errors, use), Bench(boards(errors, use)))
    b = _bench[1]
    r = [b.constant(float(w), how, air, tg) if kind == "constant" else b.burst(sc.CASES[w], how, air, tg) for w in what]
    return {k: np.array([q[k] for q in r]).astype(bool if k == "fault" else np.float64 if k in ("t175", "top", "near", "trip") else np.float32) for k in r[0]}


def simulate(errors, use, tg=None):
    """All mixes. -> {(kind, start, air): {quantity: array [case, board, ...]}}. tg = (margin index, limit) adds the
    moments at which the Verilog has to be watched."""
    jobs = []
    for how, air in [*MIXES, ("hot", 40)]:
        jobs += [("constant", how, air, tuple(WATTS[i::4])) for i in range(4)]
        if how != "hot":
            jobs += [("burst", how, air, (c,)) for c in sc.REPEATED] + [("burst", how, air, tuple([*sc.SINGLE][i::3])) for i in range(3)]
    order = sorted(jobs, key=lambda j: j[3][0] not in ("R5: 100 W, 50 ms every 0.25 s, 600 s", "R6: 60 W, 0.1 s every 0.3 s, 600 s"))
    with ProcessPoolExecutor(4) as ex:
        res = dict(zip(order, ex.map(job, [(errors, use, *j, tg) for j in order])))
    out = {}
    for how, air in [*MIXES, ("hot", 40)]:
        for kind, names in (("constant", WATTS), ("burst", BURSTS)):
            parts = [(j, res[j]) for j in jobs if j[:3] == (kind, how, air)]
            if parts:
                where = {c: (r, i) for j, r in parts for i, c in enumerate(j[3])}
                out[kind, how, air] = {k: np.stack([where[c][0][k][where[c][1]] for c in names]) for k in parts[0][1]}
    RAW.mkdir(parents=True, exist_ok=True)
    np.savez(RAW / f"{use}_{errors}.npz", **{"|".join(map(str, (*k, q))): v for k, d in out.items() for q, v in d.items()})
    return out


def load(errors, use):
    out = {}
    with np.load(RAW / f"{use}_{errors}.npz") as z:
        for k in z.files:
            kind, how, air, q = k.split("|")
            out.setdefault((kind, how, int(air)), {})[q] = z[k]
    return out


if __name__ == "__main__":
    simulate(sys.argv[1], "tune")
    print("tuning boards simulated:", sys.argv[1])

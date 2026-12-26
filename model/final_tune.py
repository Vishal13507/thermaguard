"""Tunes all five methods by the one rule in TEST_PLAN_FINAL.md section 4. Only looks at the tuning boards."""
import numpy as np
import final_bench as fb
import step3_cases as sc

METHODS = ["alarm", "tg", "fixed", "delayed", "both"]
NAMES = {"alarm": "Outside alarm", "tg": "ThermaGuard", "fixed": "Fixed limit", "delayed": "Delayed limit", "both": "Delayed + alarm"}
TIMERS = ["reset", "count down", "slow drain"]
ROOM_C, ROOM_W, ROOM_D = 1.0, 0.25, 1.02
NEVER = 1e9                                       # an alarm temperature that is never reached


def down(x, step):
    return np.floor(x / step + 1e-9) * step


def watts(kind):
    return np.array(fb.WATTS if kind == "constant" else [sc.CASE_W[c] for c in fb.BURSTS], float)


class Runs:
    """Many runs in one long list: is it a fault, and what each method saw in time."""

    def __init__(self, data, b, p_max=1e9, pick=None):
        """pick: list of (kind, start, air, cases, boards), one entry per run. Without it: every run up to p_max watts."""
        q = {k: [] for k in ("fault", "sink", "value", "timer", "p", "group", "mix", "case", "board", "t175", "near", "top", "trip")}
        if pick is None:
            pick = [(*k, *np.nonzero(np.broadcast_to((watts(k[0]) <= p_max)[:, None], d["fault"].shape))) for k, d in data.items()]
        for kind, how, air, i, j in pick:
            d, w = data[kind, how, air], watts(kind)
            for k in ("fault", "sink", "value", "t175", "near", "top", "trip"):
                if k in d: q[k].append(d[k][i, j])
            q["timer"].append(d["timer"][i, :, j])
            q["p"].append(w[i] * b["p_gain"][j] + b["p_offset"][j])
            q["group"].append(np.full(len(i), f"{how}, {kind}", "U16"))
            q["mix"].append(np.full(len(i), fb.MIXES.index((how, air)) if how != "hot" else 6))
            q["case"].append(i); q["board"].append(j)
        self.b = b
        for k, v in q.items():
            if v: setattr(self, k, np.concatenate(v))
        self.burst = np.char.endswith(self.group, "burst")
        safe = self.burst & ~self.fault
        count = np.bincount(self.mix[safe], minlength=7)
        self.weight = np.where(safe, 1 / np.maximum(count[self.mix], 1) / 6, 0.0)   # the average over the 6 mixes

    def off(self, m, th):
        """Does the method say "off" in time?"""
        if m == "tg": return self.value[:, th["margin"]] >= th["limit"]
        a = self.sink >= th["T"] if "T" in th else False
        if m == "alarm": return a
        if m == "fixed": return self.p >= th["L"]
        return a | ((self.p >= th["L"]) & (self.timer[:, TIMERS.index(th["timer"])] >= th["D"] - 1e-9))

    def false(self, off):
        return 100 * self.weight[off].sum()

    def missed(self, off):
        """(all, {group: share}) in percent"""
        g = {n: 100 * (~off[f]).mean() for n in np.unique(self.group) for f in [self.fault & (self.group == n)] if f.any()}
        return 100 * (~off[self.fault]).mean(), g


def tune(r, healthy):
    """r: Runs of the tuning boards. healthy: highest readings at a steady 10 W, {alarm, watts, tg[16]}."""
    f, s, w = r.fault, r.weight > 0, r.weight
    out = {}
    grid = np.arange(np.ceil((healthy["alarm"] + sc.LIMIT_GAP) * 2) / 2, 175.01, 0.5)
    lowest_w = np.ceil((healthy["watts"] + sc.LIMIT_GAP) * 4) / 4

    # alarm: the highest safe one, if there is any
    top = down(r.sink[f].min() - ROOM_C, 0.5)
    out["alarm"] = dict(T=float(max(top, grid[0])), safe=bool(top >= grid[0]))

    # ThermaGuard: for each margin the highest safe limit
    rows = []
    for m in range(16):
        need = r.value[f, m].min(); limit = min(down(need - ROOM_C, 0.5), 175.0)
        rows.append(dict(margin=m, limit=float(limit), need=float(need), healthy=float(healthy["tg"][m]), safe=bool(limit >= healthy["tg"][m] + sc.LIMIT_GAP),
                         false=r.false(r.value[:, m] >= limit)))
    out["tg"] = min((q for q in rows if q["safe"]), key=lambda q: (round(q["false"], 6), q["margin"]))
    out["tg_all"] = rows

    # fixed limit: the highest safe watts
    L = down(r.p[f].min() - ROOM_W, 0.25)
    out["fixed"] = dict(L=float(max(L, lowest_w)), safe=bool(L >= lowest_w))

    # delayed limit, without and with the alarm. For each alarm temperature, the power limit has to catch what the alarm doesn't.
    def best(temps):
        found = []
        for T in temps:
            rest = f & ~(r.sink >= T + ROOM_C)
            if not rest.any(): continue
            high = down(r.p[rest].min() - ROOM_W, 0.25)
            if high < lowest_w: continue
            alarm = r.sink >= T
            for k in range(3):
                D = down(r.timer[rest, k].min() / ROOM_D, 1e-4)
                if D <= 0: continue
                late = s & ~alarm & (r.timer[:, k] >= D - 1e-9)
                false = w[s & alarm].sum() + w[late & (r.p >= high)].sum()
                below = r.p[late & (r.p < high)]                        # tie: the lowest watts that change nothing
                L = max(lowest_w, np.floor(below.max() * 4 + 1) / 4 if len(below) else lowest_w)
                found.append((round(100 * false, 6), T, L, k, dict(T=float(T), L=float(L), L_high=float(high), D=float(round(D, 6)), timer=TIMERS[k], safe=True, false=100 * false)))
        return found
    alone = best([NEVER])
    out["delayed_all"] = [q[-1] for q in alone]
    out["delayed"] = {k: v for k, v in min(alone, key=lambda q: q[:4])[-1].items() if k != "T"}
    both = best([*grid, NEVER])
    out["both"] = min(both, key=lambda q: q[:4])[-1]
    out["both_all"] = [q[-1] for q in both]
    return out


def healthy(errors):
    b = fb.Bench(fb.boards(errors, "tune"))
    see = [b.see(b.steady(sc.P0, a)) for a in fb.AIRS]
    return dict(alarm=max(s.max() for s, _ in see), watts=(sc.P0 * b.b["p_gain"] + b.b["p_offset"]).max(), tg=np.max([v.max(0) for _, v in see], 0))


def text(m, th):
    if m == "alarm": return f"{th['T']:.1f} C" + ("" if th["safe"] else " (can't be safe)")
    if m == "tg": return f"{th['limit']:.1f} C, margin {th['margin']}/8"
    if m == "fixed": return f"{th['L']:.2f} W"
    a = f"{th['L']:.2f} W for {th['D'] * 1e3:.1f} ms, {th['timer']}"
    return a if m == "delayed" else a + (", or " + f"{th['T']:.1f} C" if th["T"] < NEVER else ", alarm never used")


if __name__ == "__main__":
    import sys
    for e in sys.argv[1:] or ("exact", "half", "full"):
        r = Runs(fb.load(e, "tune"), fb.boards(e, "tune")); h = healthy(e)
        t = tune(r, h)
        print(f"\n{e}: {len(r.fault)} runs, {r.fault.sum()} faults. Healthy: sensor {h['alarm']:.1f} C, {h['watts']:.1f} W")
        for m in METHODS:
            off = r.off(m, t[m]); print(f"  {NAMES[m]:<16}{text(m, t[m]):<52} false {r.false(off):5.1f}%  missed {r.missed(off)[0]:.2f}%")
        print("   tg margins:", " ".join(f"{q['margin']}:{q['limit']}/{q['false']:.1f}" for q in t["tg_all"]))
        print("   delayed timers:", [(q["timer"], q["L"], q["D"], round(q["false"], 1)) for q in t["delayed_all"]])

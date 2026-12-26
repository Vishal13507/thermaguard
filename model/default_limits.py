"""OLD: where the first version's default limit (120 C) came from. Replaced by cold_start_fix.py.

The review showed that 120 C isn't safe: this file only looks at random boards, and chose the number
for 40 C air. It stays because BUGS.md 17 uses its numbers, and SPEC_CHIP.md those on the 1.6 s wait.

The four-method comparison always starts from a warm, healthy board. A chip that restarts
by itself also has to survive a COLD start: the heatsink is cool, so more of the 175 C is
inside the MOSFET, where ThermaGuard's values are least certain. This file measures that.

Uses the boards, error sizes and seeds of the comparison (step3_cases.py). Nothing there changes.
Under a minute on 4 cores. Writes results/default_limits.csv.
"""
import csv
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import compare_four as cf
import step3_cases as sc
import thermal_model as tm

WATTS = [25, 30, 35, *range(40, 91), 95, 100, 120, 150, 200, 300]   # faults that never stop
SIZE = {"exact": (0.0, 0, 0), "half": (0.5, *sc.SEEDS["half"]), "full": (1.0, *sc.SEEDS["full"])}
DELAYED = {"exact": (22.75, 0.0032), "half": (22.5, 0.0026), "full": (22.5, 0.0021)}  # results/four_table.csv
WAITS = [0.0, 0.1, 0.2, 0.4, 0.8192, 1.6384, 3.2768]


class ColdStart(cf.Sim):
    """The whole board at air temperature, no power until the case starts. The filter is right about that."""

    def start(self):
        return self.p.Bz[:, :, 1] * self.air, np.zeros((self.n, 4)), np.zeros((self.n, 5))


class AfterReset(ColdStart):
    """Junction at 175 C, then a reset and WAIT seconds off. The filter knows nothing of the leftover heat."""

    def start(self):
        z, k, a = super().start()
        m = hot(self.b, self.p)
        return z + (m - z) * np.exp(self.p.lam * WAIT), k, a


WAIT = 1.6384                                      # s, 16384 time steps


def hot(b, p):
    """The largest hidden heat: heatsink still at air temperature, just enough steady power for 175 C."""
    w = (tm.T_LIMIT - tm.T_AMBIENT) / (tm.CAUER_R.sum() * b["r_jc"] + b["r_cs"])
    drop = (w[:, None] * tm.CAUER_R) * b["r_jc"][:, None]
    x = np.full((len(w), 6), tm.T_AMBIENT)
    x[:, :4] += (w * b["r_cs"])[:, None] + np.cumsum(drop[:, ::-1], 1)[:, ::-1]
    return np.linalg.solve(p.V, x[..., None])[..., 0]


START = {0: cf.Sim, 1: ColdStart, 2: AfterReset}


def boards(size, seed):
    return cf.boards(sc.N, seed, size) if size else cf.as_designed()


def job(a):
    errors, seed, cold, air, case = a
    s = START[cold](boards(SIZE[errors][0], seed), air=air)
    r = s.run(sc.CASES[case] if case in sc.CASES else [(float(case), 3000.0)])
    return a, r["fault"], r["tg"], r["fixed"], r["timer"][0]


def leftover(b):
    """Junction 175 C when the power goes off. How much hotter than the heatsink is it after each wait?"""
    p = cf.plant(b, tm.SENSOR_TAU)
    air = p.Bz[:, :, 1] * tm.T_AMBIENT; d = hot(b, p) - air
    out = []
    for t in WAITS:
        x = np.einsum("nij,nj->ni", p.V, air + d * np.exp(p.lam * t))
        out.append((x[:, 0] - x[:, 4]).max())
    return out


def main():
    jobs = [(e, SIZE[e][1], 1, air, w) for e in SIZE for air in (40.0, 25.0) for w in WATTS]
    jobs += [("full", SIZE["full"][1], 2, 40.0, w) for w in WATTS]
    jobs += [(e, SIZE[e][2], cold, 40.0, c) for e in SIZE for cold in (0, 1) for c in sc.CASES]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(job, jobs, chunksize=8))
    rows = [["what", "errors", "start", "air_C", "setting", "value"]]
    tune = [r for r in res if r[0][4] not in sc.CASES and r[0][2] == 1]
    again = [(r[2][r[1]].min(), r[0][4]) for r in res if r[0][2] == 2 and r[1].any()]
    print("LOWEST ESTIMATE AT THE MOMENT THE JUNCTION REACHES 175 C, cold start (the limit must be below this)")
    for e in SIZE:
        for air in (40.0, 25.0):
            q = [(r[2][r[1]].min(), r[0][4]) for r in tune if r[0][0] == e and r[0][3] == air and r[1].any()]
            v, w = min(q)
            rows.append(["limit needed for a cold start", e, "cold", air, f"worst fault {w} W", f"{v:.1f}"]); print("  ", rows[-1])
    v, w = min(again)
    rows.append(["limit needed after a reset at 175 C", "full", f"cold heatsink, {WAIT} s off", 40.0, f"worst fault {w} W", f"{v:.1f}"]); print("  ", rows[-1])
    print("\nTHERMAGUARD WITH DIFFERENT LIMITS, the comparison's 51 cases, scoring boards")
    for e in SIZE:
        for cold in (0, 1):
            q = [r for r in res if r[0][4] in sc.CASES and r[0][0] == e and r[0][2] == cold]
            f = np.array([r[1] for r in q]); tg = np.array([r[2] for r in q])
            fx, tmr = np.array([r[3] for r in q]), np.array([r[4] for r in q])
            burst = ~f & np.array([r[0][4] not in sc.SUSTAINED for r in q])[:, None]
            start = "cold" if cold else "warm"
            for L in (115.0, 120.0, 136.5, 151.0, 169.8):
                rows.append(["ThermaGuard", e, start, 40.0, f"{L} C", f"missed {100 * (tg[f] < L).mean():.2f}% / false {100 * (tg[burst] >= L).mean():.1f}%"])
                print("  ", rows[-1])
            w, d = DELAYED[e]; t = (fx >= w) & (tmr >= d)
            rows.append(["Delayed limit", e, start, 40.0, f"{w} W for {d * 1e3:.1f} ms", f"missed {100 * (~t[f]).mean():.2f}% / false {100 * t[burst].mean():.1f}%"])
            print("  ", rows[-1])
    print("\nSINGLE FAULTS THAT A LIMIT MISSES, cold start, full errors (percent of 1,000 tuning boards)")
    for L in (115.0, 120.0, 136.5):
        for air in (40.0, 25.0):
            q = [(100 * (r[2][r[1]] < L).mean(), r[0][4]) for r in tune if r[0][0] == "full" and r[0][3] == air and r[1].any()]
            v, w = max(q)
            rows.append(["worst single fault missed", "full", "cold", air, f"{L} C", f"{v:.1f}% at {w} W" if v else "0%"]); print("  ", rows[-1])
    t, J, S, H, A, _ = cf.Sim(boards(1.0, SIZE["full"][1])).run([(sc.P0, 60.0)], series=True)
    print("\nHEALTHY 10 W BOARDS, full errors")
    rows.append(["hottest healthy heatsink reading", "full", "warm", 40.0, "", f"{S.max():.1f}"]); print("  ", rows[-1])
    rows.append(["hottest healthy estimate", "full", "warm", 40.0, "", f"{H.max():.1f}"]); print("  ", rows[-1])
    print("\nHEAT THAT THE FILTER CAN'T KNOW ABOUT AFTER A RESET: junction above heatsink, worst of 1,000 boards, power off")
    for w, v in zip(WAITS, leftover(boards(1.0, SIZE["full"][1]))):
        rows.append(["junction above heatsink", "full", "175 C at reset", 40.0, f"{w} s off", f"{v:.1f}"]); print("  ", rows[-1])
    with open(cf.ROOT / "results/default_limits.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()

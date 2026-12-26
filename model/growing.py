"""Faults that suddenly grow: first a slow one, then a jump to a much higher power. Follows TEST_PLAN_GROWING.md.

For every board it answers one question per method: how high may the setting be, so that the junction is still
below 175 C when the method switches off, whatever the first power, the second power and the moment of the jump?
"""
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import cold_start_fix as cs
import final_bench as fb
import step3_cases as sc
import thermal_model as tm

FIRST = [12, 15, 18, 20, 22, 25, 28, 30, 35, 40, 45, 50, 60, 70, 80, 100, 130, 160, 200, 250]   # W
SECOND = [60, 100, 150, 200, 300]                 # W
STARTS = [*fb.MIXES, ("hot", 40)]
STEP = 1e-4                                       # s, one reading
REACT = 126.4e-6                                  # s, from the end of a reading's 100 us to drive_on = 0, worst case
QUICK = 26.4e-6                                   # s, the same for a chip that decides as soon as the message is there
READINGS = [1, 2, 3, 4, 5, 6, 8, 10, 14, 20, 30, 50, 100, 300, 1000, 5000]   # which reading switches off
T = np.r_[0.0, np.geomspace(1e-3, fb.END, 240)]   # s, moments of the jump

with open(fb.cf.ROOT / "results/datasheet_curve_check.csv") as f:
    _c = np.array([[float(r["time_ms"]) / 1e3, float(r["curve_degC_per_W"]) - float(r["model_degC_per_W"])] for r in csv.DictReader(f)])


def missing_part(t):
    """Vishay's curve minus the model, in C/W, t seconds after a jump. The model reads low below 0.5 ms (BUGS.md 6)."""
    return np.interp(np.log(np.maximum(t, 1e-9)), np.log(np.r_[1e-9, _c[:, 0]]), np.r_[0, np.maximum(_c[:, 1], 0)])


class Grow(fb.Bench):
    def path(self, w, how, air, t=T):
        """State at the times t under a constant power w: steady part, and the part that fades [board, time, 10]."""
        z0, zs = self.start(how, air), self.steady(w, air)
        return zs, (z0 - zs)[:, None] * np.exp(self.lam[:, None] * t[:, None])

    def after(self, C, zs, fade, z2, h):
        """Output C at h seconds after a jump from each moment of the path. -> [board, time, h]"""
        w = C[:, :, None] * np.exp(self.lam[:, :, None] * np.atleast_1d(h))
        return fade @ w + ((zs - z2)[:, None] @ w) + (C * z2).sum(1)[:, None, None]

    def before(self, zs, fade):
        """Cautious temperature for all margins at each moment of the path, and the highest one so far. [board, time, 16]"""
        s = fade @ self.C[:, 1, :, None] + (self.C[:, 1] * zs).sum(1)[:, None, None] + self.b["sens_err"][:, None, None]
        e = fade @ self.C[:, 2, :, None] + (self.C[:, 2] * zs).sum(1)[:, None, None]
        v = e + np.maximum(e - s, 0) * cs.MARGIN
        return v, np.maximum.accumulate(v, 1)

    def need(self, how, air, first=FIRST, second=SECOND, react=REACT, lost=True):
        """The lowest value of the limit that would be too high. -> [second power, board, margin]"""
        n = len(self.lam); result = np.full((len(second), n, 16), np.inf); r = np.arange(n)
        k = np.array(READINGS)
        ways = [(k - part, k - part, 0) for part in (0, .25, .5, .75)] + ([(k - part, k - 1.0, 1) for part in (0, .5)] if lost else [])
        for w1 in first:
            zs, fade = self.path(float(w1), how, air)
            _, seen = self.before(zs, fade)
            for j, w2 in enumerate(second):
                if w2 <= w1: continue
                worst = result[j]
                z2 = self.steady(float(w2), air)
                for ends, knows, _ in ways:                     # in units of one reading: end of reading k, and how much of the new power it knows
                    h = ends * STEP + react
                    J = self.after(self.C[:, 0], zs, fade, z2, h) + missing_part(h) * (w2 - w1) * self.b["r_jc"][:, None, None]
                    prev = np.maximum(knows - 1, 0)
                    e = self.after(self.C[:, 2], zs, fade, z2, prev * STEP); s = self.after(self.C[:, 1], zs, fade, z2, prev * STEP) + self.b["sens_err"][:, None, None]
                    hot = J >= tm.T_LIMIT
                    for q in range(len(k)):
                        if not hot[:, -1, q].any(): continue
                        i = hot[:, :, q].argmax(1); ok = hot[r, i, q]; a = np.maximum(i - 1, 0)
                        with np.errstate(divide="ignore", invalid="ignore"):
                            f = np.where(i > 0, (tm.T_LIMIT - J[r, a, q]) / (J[r, i, q] - J[r, a, q]), 1.0)[:, None]
                        g = seen[r, a] + f * (seen[r, i] - seen[r, a])       # what the chip had seen before the jump
                        if k[q] > 1:                                          # and in the readings before the one that is too late
                            ee, ss = (x[r, a, q] + f[:, 0] * (x[r, i, q] - x[r, a, q]) for x in (e, s))
                            g = np.maximum(g, ee[:, None] + np.maximum(ee - ss, 0)[:, None] * cs.MARGIN)
                        np.minimum(worst, np.where(ok[:, None], g, np.inf), out=worst)
        return result


def _job(a):
    errors, use, how, air, first, kw = a
    global _g
    if "_g" not in globals() or _g[0] != (errors, use):
        _g = ((errors, use), Grow(fb.boards(errors, use)))
    return _g[1].need(how, air, first, **kw)


def needs(errors, use, **kw):
    """-> [start and air, second power, board, margin]: the lowest limit that would be too high. Kept in build/ for the next time."""
    name = fb.RAW / ("needs_" + "_".join([errors, use, *(f"{k}{v}" for k, v in kw.items())]) + ".npy")
    if name.exists(): return np.load(name)
    jobs = [(errors, use, how, air, tuple(FIRST[i::4]), kw) for how, air in STARTS for i in range(4)]
    with ProcessPoolExecutor(4) as ex:
        res = np.array(list(ex.map(_job, jobs)))
    res = res.reshape(len(STARTS), 4, *res.shape[1:]).min(1); np.save(name, res)
    return res


if __name__ == "__main__":
    import time
    for e in sys.argv[1:]:
        t0 = time.time(); q = needs(e, "tune").min(1); i = np.unravel_index(q[..., 6].argmin(), q.shape[:2])
        print(e, "lowest limits needed per margin:", np.round(q.min((0, 1)), 1), "worst at 6/8:", STARTS[i[0]], "board", i[1], f"{time.time() - t0:.0f} s")

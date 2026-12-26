"""Scores all five methods on faults that suddenly grow. TEST_PLAN_GROWING.md section 6, the new runs.

ThermaGuard: decided by the real Verilog with its real 1,000 clocks per step, and with every message just too late for
the current step. The four others are worked out here and react at once after their delay.

    python3 growing_compare.py           after final_compare.py has made the settings
"""
import csv
import json
import subprocess
import sys
import numpy as np
import final_bench as fb
import final_compare as fc
import final_tune as ft
import growing as gr
import growing_tune as gt
import step3_cases as sc
import thermal_model as tm

SEED = {"full": 607, "half": 608, "exact": 609}
FARM = fb.cf.ROOT / "build/farm1000"
EACH = 8                                          # growing faults per board: 4 at the method's worst moment, 4 at a random one
CLOSE = 0.05                                      # C: the "last moment" for ThermaGuard is this far below its limit
M = ft.METHODS


def draw(e):
    n = 2000; rng = np.random.default_rng(SEED[e]); size = (n, EACH)
    d = dict(board=np.repeat(np.arange(n)[:, None], EACH, 1), w1=rng.uniform(12, 80, size), mix=rng.integers(0, 7, size),
             lost=np.tile([0, 1], (n, EACH // 2)), worst=np.tile(np.arange(EACH) < EACH // 2, (n, 1)), t=np.exp(rng.uniform(np.log(1e-2), np.log(1e3), size)))
    pick = rng.random(size); d["w2"] = np.zeros(size)
    for i in np.ndindex(size):
        more = [w for w in gr.SECOND if w > d["w1"][i]]; d["w2"][i] = more[int(pick[i] * len(more))]
    d = {k: v.ravel() for k, v in d.items()}
    if e == "exact": d["board"][:] = 0
    return d


class Growing:
    """Many growing faults in one long list, one per row."""

    def __init__(self, e, d):
        self.d = d; g = gr.Grow(fb.boards(e, "score")); j = d["board"]; self.b = {k: v[j] for k, v in g.b.items()}; self.raw = g.b
        self.lam, self.C = g.lam[j], g.C[j]; air = np.array([a for _, a in gr.STARTS])[d["mix"]]
        self.z0 = np.stack([g.start(*s) for s in gr.STARTS])[d["mix"], j]
        steady = lambda w: g.Z[j, :, 0] * w[:, None] + g.Z[j, :, 1] * air[:, None] + g.Z[j, :, 2]
        self.zs, self.z2, self.air = steady(d["w1"]), steady(d["w2"]), air
        self.p1, self.p2 = (d[w] * self.b["p_gain"] + self.b["p_offset"] for w in ("w1", "w2"))
        self.jump_size = (d["w2"] - d["w1"]) * self.b["r_jc"]

    def see(self, z, margin):
        s = (self.C[:, 1] * z).sum(1) + self.b["sens_err"]; e = (self.C[:, 2] * z).sum(1)
        return s, e + np.maximum(e - s, 0) * margin / 8

    def before(self, t): return self.zs + (self.z0 - self.zs) * np.exp(self.lam * np.minimum(t, 1e5)[:, None])
    def after(self, t, h): return self.z2 + (self.before(t) - self.z2) * np.exp(self.lam * np.minimum(h, 1e5)[:, None])
    def junction(self, t, h): return (self.C[:, 0] * self.after(t, h)).sum(1) + np.where(h > 0, gr.missing_part(h) * self.jump_size, 0)

    @staticmethod
    def first(over, n, low, high, points=500):
        """The first moment at which over(t) is true, inf if never."""
        grid = np.geomspace(low, high, points); lo, hi = np.zeros(n), np.full(n, np.inf); last = 0.0
        for t in grid:
            new = np.isinf(hi) & over(np.full(n, t)); lo[new], hi[new] = last, t; last = t
        k = np.isfinite(hi)
        for _ in range(40):
            mid = np.where(k, (lo + np.where(k, hi, 0)) / 2, 1.0); up = over(mid); hi = np.where(k & up, mid, hi); lo = np.where(k & ~up, mid, lo)
        return hi

    def run(self, m, th):
        """-> when it would switch off under the first load alone, the jump, and the junction when it switches off in the end."""
        n = len(self.p1); never = np.full(n, np.inf); d = self.d
        alarm = lambda: self.first(lambda t: self.see(self.before(t), 0)[0] >= th["T"], n, 1e-3, fb.END)
        if m == "tg": alone = last = self.first(lambda t: self.see(self.before(t), th["margin"])[1] >= th["limit"] - CLOSE, n, 1e-4, fb.END)
        elif m == "alarm": alone = last = alarm()
        else:
            hit = self.p1 >= th["L"]; D = th.get("D", 0.0)
            other = alarm() if "T" in th and th["T"] < ft.NEVER else never
            alone = np.where(hit, np.minimum(D, other), other); last = np.where(hit, 0.0, other)   # above its watts: worst if the load jumps right away
        t = np.where(d["worst"], np.minimum(last, fb.END), d["t"])
        early = np.where(d["worst"], (m == "fixed") & (self.p1 >= th.get("L", np.inf)), alone <= t)     # it had switched off before the jump
        # after the jump
        if m == "tg":
            k = self.first(lambda h: self.see(self.after(t, np.maximum(np.ceil(h / gr.STEP), 1) * gr.STEP), th["margin"])[1] >= th["limit"], n, gr.STEP, fb.END)
            h = np.maximum(np.ceil(k / gr.STEP - 1e-6), 1) * gr.STEP + d["lost"] * gr.STEP + gr.REACT
        else:
            h = never
            if "T" in th and th["T"] < ft.NEVER: h = self.first(lambda q: self.see(self.after(t, q), 0)[0] >= th["T"], n, 1e-6, fb.END)
            if "L" in th:
                begun = np.where(self.p1 >= th["L"], t, 0.0) if th.get("D") else 0.0
                h = np.minimum(h, np.where(self.p2 >= th["L"], np.maximum(th.get("D", 0.0) - begun, 0), np.inf))
        J = np.where(early, (self.C[:, 0] * self.before(np.minimum(alone, t))).sum(1), self.junction(t, np.minimum(h, fb.END)))
        J = np.where(~early & np.isinf(h), np.inf, J)
        J = np.maximum(J, np.where(early, -np.inf, (self.C[:, 0] * self.before(t)).sum(1)))              # the first load alone may already be too much
        return dict(alone=alone, t=t, h=h, early=early, J=J)


def verilog(name, g, q, th):
    """Plays every run on the Verilog. -> its answers"""
    d, DT = g.d, fc.DT; jump = np.maximum(np.ceil(q["t"] / DT), 1).astype(int); alone = q["alone"]
    first_off = np.isfinite(alone) & (alone < q["t"] - 1) & ~d["worst"]    # it should switch off long before the jump
    begin = np.where(first_off, np.where(first_off, alone, 0), np.minimum(alone, q["t"])); end = np.where(first_off, np.where(first_off, alone, 0) + fc.WINDOW, jump * DT + np.minimum(q["h"], 1e3) + 1)

    def play(tag, begin, end, sel):
        p = fb.RAW / tag; p.mkdir(parents=True, exist_ok=True); n = len(sel)
        fc.six_layers(g.raw).astype("f8").tofile(p / "boards.bin"); fc.write_missing(p)
        (p / "profiles.txt").write_text("".join(f"1 {w:.17g} {round((fb.END + 1000) / DT)}\n" for w in d["w1"]))
        t = np.zeros(n, fc.RUN); start = np.array([fc.STARTS[s] for s, _ in gr.STARTS])[d["mix"]]
        for k, v in dict(board=d["board"], start=start, air=g.air, profile=np.arange(len(start)), first=np.maximum(np.floor((begin - 3) / DT), 0), last=np.ceil(end / DT),
                         limit=round(th["limit"] * 64), margin=th["margin"], restart=round((th["limit"] - 1) * 4), jump=jump, lost=d["lost"], second=d["w2"]).items():
            t[k] = (np.broadcast_to(v, len(start)))[sel]
        t.tofile(p / "runs.bin")
        print(f"  {tag}: " + subprocess.run([FARM / "farm", p, p / "farm.out"], check=True, capture_output=True, text=True).stdout.strip(), flush=True)
        return np.fromfile(p / "farm.out", fc.RESULT)

    a = play(name, begin, end, np.arange(len(jump)))
    again = np.nonzero((a["status"] == 0) & first_off)[0]                    # it was so slow that the chip stayed on: go on to the jump
    if len(again):
        a[again] = play(name + "_late", q["t"], jump * DT + np.minimum(q["h"], 1e3) + 1, again)
    return a, jump


def build():
    subprocess.run([sys.executable, fb.cf.ROOT / "sim/make_farm.py", FARM, "1000", "8"], check=True)
    subprocess.run(["g++", "-O2", "-march=native", "-DLATE_MESSAGE", f"-I{FARM}", fb.cf.ROOT / "sim/chip_farm.cpp", "-o", FARM / "farm", "-lpthread"], check=True)


def can_be_pushed(e, use, th):
    """-> {method: board can be pushed over 175 C by any of the cases}: the plain faults and the growing ones."""
    b = fb.boards(e, use); g = gr.Grow(b); whole = ft.Runs(fb.load(e, use), b); n = len(b["r_jc"]); out = {}
    for m in M:
        bad = np.bincount(whole.board[whole.fault & ~whole.off(m, th[m])], minlength=n) > 0
        if m == "tg": bad |= gr.needs(e, use)[..., th[m]["margin"]].min((0, 1)) < th[m]["limit"]
        elif m != "alarm": bad |= gt.pushed(g, th[m]["L"] - 1e-6, th[m].get("T", ft.NEVER), np.array([th[m].get("D", 0.0)]))[:, 0] >= tm.T_LIMIT
        out[m] = bad
    return out


def main():
    if "report" not in sys.argv: build()
    rows = [["errors", "settings", "row", *(ft.NAMES[m] for m in M)]]; lines = []; checks = [["errors", "settings", "check", "value"]]
    for e in [q for q in fc.ERRORS if q in sys.argv] or fc.ERRORS:
        d = draw(e); g = Growing(e, d)
        for kind in ("with", "without"):
            th = json.loads((fb.RAW / f"settings_{kind}_{e}.json").read_text()); th["tg"]["margin"] = int(th["tg"]["margin"]); bad = {}
            for m in M:
                q = g.run(m, th[m]); bad[m] = q["J"] >= tm.T_LIMIT
                if m == "tg":
                    name = f"grow_{kind}_{e}"
                    if "report" in sys.argv: a, jump = np.fromfile(fb.RAW / f"answers_{name}.bin", fc.RESULT), np.maximum(np.ceil(q["t"] / fc.DT), 1).astype(int)
                    else: a, jump = verilog(name, g, q, th[m]); a.tofile(fb.RAW / f"answers_{name}.bin")
                    assert np.isin(a["status"], (0, 1, 2, 3)).all()
                    good = np.isin(a["status"], (1, 3)); formula = bad[m]; bad[m] = ~good; late = good & (a["step"] > jump)
                    before = good & (a["step"] <= jump) & d["worst"]
                    checks += [[e, kind, "runs on the Verilog", len(a)], [e, kind, "steps played", int(a["steps"].sum())], [e, kind, "Verilog and formula disagree", int((formula != bad[m]).sum())],
                               [e, kind, "of these: farthest from 175 C by the formula", f"{np.abs(q['J'] - tm.T_LIMIT)[formula != bad[m]].max():.2f}" if (formula != bad[m]).any() else "-"],
                               [e, kind, "worst-moment runs in which the chip switched off before the jump", int(before.sum())],
                               [e, kind, "junction when switched off after the jump, highest, C", f"{a['junction'][a['step'] > jump].max():.2f}"],
                               [e, kind, "Verilog minus formula, junction at switch-off after the jump, C, lowest and highest", "{:.2f} to {:.2f}".format(*np.quantile((a["junction"] - q["J"])[late & ~q["early"]], (0, 1)))]]
            add = lambda row, f: rows.append([e, kind, row, *(f(m) for m in M)])
            share = lambda s: lambda m: f"{100 * bad[m][s].mean():.2f}%"
            add("setting", lambda m: ft.text(m, th[m]))
            add("GROWING FAULTS MISSED", share(np.ones(len(d["w1"]), bool)))
            add("jump at the method's worst moment", share(d["worst"])); add("jump at a random moment", share(~d["worst"]))
            add("jump to 300 W, worst moment", share(d["worst"] & (d["w2"] == 300))); add("with a lost message, worst moment", share(d["worst"] & (d["lost"] == 1)))
            push = can_be_pushed(e, "score", th)
            add("boards that some fault can push over 175 C", lambda m: f"{int(push[m].sum())} of {len(push[m])}")
    for q in rows + [[""]] + checks: s = " | ".join(map(str, q)); print(s); lines.append(s)
    for name, t in (("growing_table.csv", rows), ("growing_checks.csv", checks)):
        with open(fc.RESULTS / name, "w", newline="") as f: csv.writer(f).writerows(t)


if __name__ == "__main__":
    main()

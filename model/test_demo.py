"""Checks the calculation of demo/thermaguard_demo.html.

    python3 test_demo.py            against the Python model, for everything that the page can show (about a minute)
    python3 test_demo.py verilog    against the real Verilog, through its pins (needs what final_compare.py needs)
    python3 test_demo.py break      puts bugs into the page and looks whether the first check notices them
"""
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import final_bench as fb
import make_demo as md
import step3_cases as sc

ROOT = md.ROOT; PAGE = ROOT / "demo/thermaguard_demo.html"
SECONDS, AIRS, SETTINGS = (.001, .01, .1, 1, 10, 0), (0, 20, 40), ("any", "exact")
NAMES = ("ThermaGuard", "alarm", "fixed", "delayed", "delayed + alarm")
CASES = [(b, w, s, cold, air, q) for b in md.BOARDS for s in SECONDS for cold in (0, 1) for air in AIRS for q in SETTINGS for w in range(10, 301)]


def ask_page(cases, page=PAGE, parts=4):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); (d / "cases.json").write_text(json.dumps(cases))
        jobs = [subprocess.Popen(["node", ROOT / "demo/run_page.js", page, d / "cases.json", d / f"out{k}", str(k), str(parts)], stderr=subprocess.PIPE, text=True) for k in range(parts)]
        for j in jobs:
            err = j.communicate()[1]
            if j.returncode: return err
        r = np.concatenate([np.fromfile(d / f"out{k}").reshape(-1, 13) for k in range(parts)])
    r = r[np.argsort(r[:, 0])]; r[r == 1e99] = np.inf
    return dict(burns=r[:, 1], off=r[:, 2:7], in_time=r[:, 7:12] > 0, junction=r[:, 12])


def python(job):
    """The final comparison's own functions: does it burn, when, and which methods are in time (or stop a safe load)?"""
    s, cold, air = job; how = "cold" if cold else "warm"
    b = {k: np.concatenate([md.board(c)[k] for c in md.BOARDS.values()]) for k in sc.BELIEF}; bench = fb.Bench(b); data = md.data()["settings"]; out = {}
    for w in range(10, 301):
        r = bench.burst([(w, s)] + sc.REST, how, air) if s else bench.constant(w, how, air)
        seen = w * b["p_gain"] + b["p_offset"]
        if not s and w <= sc.P0: r["timer"] = r["timer"] * 0                       # 10 W is the healthy load, no jump
        for q, t in data.items():
            timer = lambda x, d: (seen >= x["watts"]) & (r["timer"][0] >= d - 1e-9) & (r["timer"][0] > 0)
            off = np.stack([r["value"][:, t["guard"]["margin"]] >= t["guard"]["limit"], r["sink"] >= t["alarm"]["temp"], timer(t["fixed"], 0), timer(t["delayed"], t["delayed"]["delay"]),
                            timer(t["both"], t["both"]["delay"]) | (r["sink"] >= t["both"]["temp"])], 1)
            for k, name in enumerate(md.BOARDS):
                out[name, w, s, cold, air, q] = r["t175"][k], off[k]
    return out


def reference():
    with ProcessPoolExecutor(4) as pool:
        out = {}
        for part in pool.map(python, [(s, c, a) for s in SECONDS for c in (0, 1) for a in AIRS]): out.update(part)
    return np.array([out[c][0] for c in CASES]), np.array([out[c][1] for c in CASES])


def at_that_time(cases, page):
    """The moments that the page gives: put them back into the Python model. The curve has to be exactly at the limit there."""
    bench = {k: fb.Bench(md.board(c)) for k, c in md.BOARDS.items()}; data = md.data()["settings"]; worst = 0.0; n = 0
    for (b, w, s, cold, air, q), burns, off in zip(cases, page["burns"], page["off"]):
        x, t = bench[b], data[q]; how = "cold" if cold else "warm"
        def state(at):
            z, zs = x.start(how, air), x.steady(w, air)
            if s and at > s: z, at, zs = zs + (z - zs) * np.exp(x.lam * s), at - s, x.steady(sc.P0, air)
            return zs + (z - zs) * np.exp(x.lam * at)
        looks = [(burns, 175.0, lambda z: (z * x.C[:, 0]).sum(1)), (off[0], t["guard"]["limit"], lambda z: x.values(z)[:, t["guard"]["margin"]]),
                 (off[1], t["alarm"]["temp"], lambda z: (z * x.C[:, 1]).sum(1) + x.b["sens_err"])]
        for at, limit, f in looks:
            if np.isfinite(at) and at > 1e-9: worst = max(worst, abs(float(f(state(at))[0]) - limit)); n += 1
    return worst, n


def check(page=PAGE, ref=None, talk=print, some=None):
    """some: only these cases (to notice planted bugs quickly)"""
    cases = CASES if some is None else [CASES[i] for i in some]
    r = ask_page(cases, page)
    if isinstance(r, str): return 1
    t175, off = ref if ref is not None else reference()
    if some is not None: t175, off = t175[some], off[some]
    bad = (np.isfinite(t175) != np.isfinite(r["burns"])); fault = np.isfinite(t175)
    wrong = [int((r["in_time"][:, k] != off[:, k]).sum()) for k in range(5)]
    late = np.abs(r["burns"][fault & ~bad] / t175[fault & ~bad] - 1).max()
    look = np.random.default_rng(1).choice(len(cases), min(4000, len(cases)), replace=False)
    worst, n = at_that_time([cases[i] for i in look], {k: v[look] for k, v in r.items()})
    ok = not bad.any() and not any(wrong) and late < 1e-6 and worst < 1e-3
    talk(f"Page against the Python model: {len(cases):,} cases, everything that the page can show")
    talk(f"  Dangerous or safe: {int(bad.sum())} differences ({int(fault.sum()):,} dangerous)\n  Largest difference in the moment of 175 C: {late * 100:.7f}%")
    talk("  Which methods switch off in time: " + ", ".join(f"{a} {b}" for a, b in zip(NAMES, wrong)) + " differences")
    talk(f"  {n:,} moments put back into the model: at most {worst:.6f} C away from the limit\n  {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def verilog():
    """The page against the chip itself: random cases, and in every combination the last power that is left on and the first one that is stopped."""
    import final_compare as fc
    page = ask_page(CASES); off = page["off"][:, 0]; on = np.isinf(off).reshape(-1, 291)
    edge = [k * 291 + j + d for k, row in enumerate(on) if row.any() and not row.all() for j in [np.nonzero(row[:-1] & ~row[1:])[0]] for j in j for d in (0, 1)]
    pick = np.unique(np.r_[edge, np.random.default_rng(2).choice(len(CASES), 600, replace=False)])
    boards = {k: np.concatenate([md.board(c)[k] for c in md.BOARDS.values()]) for k in sc.BELIEF}; names = list(md.BOARDS); data = md.data()["settings"]
    d = fc.RAW / "demo"; d.mkdir(parents=True, exist_ok=True); fc.six_layers(boards).astype("f8").tofile(d / "boards.bin"); fc.write_missing(d)
    peak = {}; bench = fb.Bench(boards)
    profiles, t = [], np.zeros(len(pick), fc.RUN)
    for k, i in enumerate(pick):
        b, w, s, cold, air, q = CASES[i]; g = data[q]["guard"]
        end = page["burns"][i] if np.isfinite(page["burns"][i]) else s or fb.END
        top = min(end, off[i])
        r = bench.burst([(w, s)] + sc.REST, "cold" if cold else "warm", air) if s else bench.constant(w, "cold" if cold else "warm", air)
        peak[i] = r["value"][names.index(b), g["margin"]] - g["limit"]
        profiles.append(f"2 {w} {round((s or fb.END + 10) / fc.DT)} 10 600000\n")
        first = max(int((top - 6) / fc.DT), 0) if top > 8 else 0
        last = int(np.ceil((min(end, top + 20) if np.isinf(page["burns"][i]) or np.isfinite(off[i]) else end) / fc.DT)) + 30
        t[k] = (names.index(b), cold, air, k, first, last, round(g["limit"] * 64), g["margin"], round((g["limit"] - 1) * 4), -1, 0, 0)
    (d / "profiles.txt").write_text("".join(profiles)); t.tofile(d / "runs.bin")
    fc.play("demo")
    a = fc.answers("demo")
    fault = np.isfinite(page["burns"][pick]); says = np.where(fault, page["in_time"][pick, 0], np.isfinite(off[pick]))
    odd = ~np.isin(a["status"], (0, 1, 2)); same = (a["status"] == 1) == says
    both = (a["status"] == 1) & says; delay = a["step"][both] * fc.DT - off[pick][both]
    gap = max([abs(peak[i]) for i, s in zip(pick, same) if not s], default=0)
    fast = both & (off[pick] < .1); d_fast = a["step"][fast] * fc.DT - off[pick][fast]
    ok = not odd.any() and gap < .05 and not (fault & (a['status'] != 1) & np.array([CASES[i][5] == 'any' for i in pick])).any()
    print(f"Page against the real Verilog: {len(pick)} cases, {len(edge)} of them right at the edge between on and off")
    print(f"  Same decision: {int(same.sum())} of {len(pick)}. Where it differs, ThermaGuard's highest value is at most {gap:.3f} C away from its limit")
    through = fault & (a["status"] != 1); rule = np.array([CASES[i][5] for i in pick]); kind = np.array([CASES[i][0] for i in pick])
    print(f"  Dangerous loads that the chip lets through with the settings for any board: {int((through & (rule == 'any')).sum())} of {int((fault & (rule == 'any')).sum())}")
    print("  The same with the settings for the average board: " + ", ".join(f"{int((through & (rule == 'exact') & (kind == b)).sum())} of {int((fault & (rule == 'exact') & (kind == b)).sum())} on the {b} board" for b in names))
    print(f"  Loads stopped within 0.1 s: the chip is {np.median(d_fast) * 1e3:.2f} ms later than the page says in the middle case, 99% are between {np.quantile(d_fast, .005) * 1e3:.2f} and {np.quantile(d_fast, .995) * 1e3:.2f} ms, all between {d_fast.min() * 1e3:.2f} and {d_fast.max() * 1e3:.2f} ms\n  {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


# Not in the list: leaving out "never below 0" in the margin changes no answer in any case that the page can show (tried on all of them).
BUGS = [("margin / 8", "margin / 4"), ("p.sensor(t), 0)", "p.junction(t), 0)"), ("+ b.error", ""), ("LATE = 0.3e-3", "LATE = 0"), ("T_MAX = 175", "T_MAX = 170"), ("HEALTHY = 10", "HEALTHY = 0"),
        ("REST = 60", "REST = 0.001"), ("* b.gain + b.offset", ""), ("[HEALTHY, REST]", "[0, REST]"), ("b.ca[k] * what.air", "b.ca[k] * 20"), ("b.Za[k] * what.air", "b.Za[k] * 20"), ('first("sensor", set.both.temp)', "Infinity"),
        ("r.delay <= what.seconds", "0 <= what.seconds"), ("burns - LATE", "burns + LATE"), ("i < 500", "i < 400"), ('first("sensor", set.alarm.temp)', 'first("junction", set.alarm.temp)'), ("t0 += dur", "t0 += 0")]


def break_it():
    ref = reference(); text = PAGE.read_text(); missed = 0; few = np.random.default_rng(3).choice(len(CASES), 3000, replace=False)
    for k, (a, b) in enumerate(BUGS):
        assert text.count(a) == 1, a
        with tempfile.NamedTemporaryFile("w", suffix=".html") as f:
            f.write(text.replace(a, b)); f.flush(); seen = check(f.name, ref, lambda *_: None, few) or check(f.name, ref, lambda *_: None)
        missed += not seen; print(f"  {'noticed' if seen else 'MISSED '}  {a}  ->  {b or '(nothing)'}", flush=True)
    print(f"{len(BUGS) - missed} of {len(BUGS)} bugs noticed"); return missed


if __name__ == "__main__":
    sys.exit(verilog() if "verilog" in sys.argv else break_it() if "break" in sys.argv else check())

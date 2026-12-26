"""Tunes and scores the two versions of the cold-start fix by the rules in TEST_PLAN_COLD_START.md.
Reads the simulated boards that cold_start_fix.py saved. Called by: python3 cold_start_fix.py report"""
import csv
import numpy as np
import cold_start_fix as c
import step3_cases as sc


def load(use):
    z = [np.load(c.RAW / f"{use}_{e}.npz") for e in c.SIZE]
    return {k: q[k] for q in z for k in q.files}


def groups(d, e, airs):
    """Every group of runs in which something can go wrong: (name, fault?, highest value before it is too late)."""
    out = [("hot restart, constant fault, 40 C", d[f"{e}|forever|hot|40|f"], d[f"{e}|forever|hot|40|v"])]
    for how in ("warm", "cold"):
        for a in airs:
            for kind, name in (("forever", "constant fault"), ("case", "burst")):
                out.append((f"{how} start, {name}, {a} C", d[f"{e}|{kind}|{how}|{a}|f"], d[f"{e}|{kind}|{how}|{a}|v"]))
    return out


def false(d, e, airs, m, limit):
    """Share of safe bursts shut down, for every start and air temperature."""
    out = {}
    for how in ("warm", "cold"):
        for a in airs:
            f, v = d[f"{e}|case|{how}|{a}|f"], d[f"{e}|case|{how}|{a}|v"][..., m]
            out[how, a] = 100 * (v[~f] >= limit).mean()
    return out


def tune(d, e, airs):
    """-> for every margin: lowest value needed, hottest healthy value, limit, allowed?, false shutdowns"""
    rows = []
    g = groups(d, e, airs)
    for m in range(16):
        need, where = min(((v[..., m][f]).min(), n) for n, f, v in g if f.any())
        healthy = max(d[f"{e}|healthy|warm|{a}|v"][..., m].max() for a in airs)
        limit = min(np.floor((need - 1) * 2) / 2, 175.0)
        rows.append(dict(m=m, need=need, where=where, healthy=healthy, limit=limit, ok=limit >= healthy + 2,
                         false=np.mean(list(false(d, e, airs, m, limit).values()))))
    return rows


def main():
    T, S = load("tune"), load("score")
    out = [["errors", "air", "version", "margin", "limit_C", "possible", "measure", "value"]]
    grid = [["errors", "air", "margin", "lowest_value_needed_C", "in", "hottest_healthy_C", "limit_C", "allowed", "false_pct_tuning_boards"]]
    for e in ("full", "half", "exact"):
        for rname, airs in c.RANGES.items():
            rows = tune(T, e, airs)
            for r in rows:
                grid.append([e, rname, f"{r['m']}/8", f"{r['need']:.2f}", r["where"], f"{r['healthy']:.2f}", r["limit"], r["ok"], f"{r['false']:.2f}"])
            ok = [r for r in rows if r["ok"]]
            best = min(ok, key=lambda r: (round(r["false"], 6), r["m"])) if ok else rows[0]
            print(f"\n{e.upper()} ERRORS, AIR {rname}")
            for name, r in (("F: fixed limit", rows[0]), ("R: margin on the rise", best)):
                fa = false(S, e, airs, r["m"], r["limit"])
                miss = [(n, 100 * (v[..., r["m"]][f] < r["limit"]).mean(), int(f.sum())) for n, f, v in groups(S, e, airs) if f.any()]
                total = sum(q[1] * q[2] for q in miss) / sum(q[2] for q in miss)
                worst = max(miss, key=lambda q: q[1])
                trip = 100 * np.mean([(S[f"{e}|healthy|warm|{a}|v"][..., r["m"]] >= r["limit"]).mean() for a in airs])
                corner = 100 * np.mean([(T[f"{e}|healthy|warm|{a}|v"][..., r["m"]] >= r["limit"]).mean() for a in airs])
                warm, cold = (np.mean([v for (h, _), v in fa.items() if h == q]) for q in ("warm", "cold"))
                print(f"  {name:<24}margin {r['m']}/8  limit {r['limit']:5.1f} C  {'possible' if r['ok'] else 'NOT POSSIBLE'} (needs < {r['need']:.1f}, healthy up to {r['healthy']:.1f})")
                print(f"      false shutdowns {np.mean(list(fa.values())):5.1f}%   warm {warm:.1f}%  cold {cold:.1f}%   " + "  ".join(f"{h} {a} C: {v:.1f}%" for (h, a), v in fa.items()))
                print(f"      faults missed {total:.4f}% of {sum(q[2] for q in miss)}, worst group {worst[1]:.3f}% ({worst[0]});  healthy new boards switched off {trip:.1f}%")
                base = [e, rname, name[0], f"{r['m']}/8", r["limit"], r["ok"]]
                out += [base + [k, v] for k, v in (("false shutdowns, average", f"{np.mean(list(fa.values())):.2f}%"), ("false shutdowns, warm", f"{warm:.2f}%"),
                        ("false shutdowns, cold", f"{cold:.2f}%"), *((f"false shutdowns, {h} start, {a} C", f"{v:.2f}%") for (h, a), v in fa.items()),
                        ("faults missed, all", f"{total:.4f}%"), ("faults missed, worst group", f"{worst[1]:.4f}% ({worst[0]})"), ("healthy 10 W boards switched off", f"{trip:.2f}%"))]
                # safe loads of 25 and 30 W that never end
                k = [c.WATTS.index(25), c.WATTS.index(30)]
                f = np.concatenate([S[f"{e}|forever|warm|{a}|f"][k] for a in airs]); v = np.concatenate([S[f"{e}|forever|warm|{a}|v"][k][..., r["m"]] for a in airs])
                if (~f).any():
                    out.append(base + ["safe lasting 25 and 30 W loads shut down", f"{int((v[~f] >= r['limit']).sum())} of {int((~f).sum())}"])
                    print(f"      safe lasting 25 and 30 W loads shut down: {out[-1][-1]}")
            # the delayed power limit with its old settings, for comparison. It doesn't look at temperatures at all.
            w, delay = c.DELAYED[e]; b = c.boards(e, "score"); fa = {}
            on = np.array([(sc.CASES[k][0][0] * b["p_gain"] + b["p_offset"] >= w) & (sc.CASES[k][0][1] >= delay) for k in c.BURSTS])
            for how in ("warm", "cold"):
                for a in airs:
                    fa[how, a] = 100 * on[~S[f"{e}|case|{how}|{a}|f"]].mean()
            warm, cold = (np.mean([v for (h, _), v in fa.items() if h == q]) for q in ("warm", "cold"))
            print(f"  Delayed power limit, {w} W for {delay * 1e3:.1f} ms\n      false shutdowns {np.mean(list(fa.values())):5.1f}%   warm {warm:.1f}%  cold {cold:.1f}%")
            out += [[e, rname, "delayed power limit", "", f"{w} W for {delay * 1e3:.1f} ms", "", k, f"{v:.2f}%"] for k, v in
                    (("false shutdowns, average", np.mean(list(fa.values()))), ("false shutdowns, warm", warm), ("false shutdowns, cold", cold))]
    print("\nTHE DEFAULT (171 C, margin 6/8) ON BOARDS THAT ARE BETTER THAN IT ASSUMES, AIR 0 to 40 C")
    for e in ("half", "exact"):
        fa = false(S, e, c.RANGES["0 to 40 C"], 6, 171.0); warm, cold = (np.mean([v for (h, _), v in fa.items() if h == q]) for q in ("warm", "cold"))
        print(f"  {e} errors: false shutdowns {np.mean(list(fa.values())):.1f}%   warm {warm:.1f}%  cold {cold:.1f}%")
        out.append([e, "0 to 40 C", "R with the full-error default", "6/8", 171.0, True, "false shutdowns, average", f"{np.mean(list(fa.values())):.2f}%"])
    print("\nA RESET AT 175 C, 1.6384 s OFF, THEN A LASTING FAULT. Default setting, tuning boards and corners, full errors")
    b = c.Bench(c.boards("full", "tune"))
    for a in (0, 20, 40):
        need = min((v[f][:, 6].min(), w) for w in c.WATTS for f, v in [b.forever(float(w), "after reset", a)] if f.any())
        print(f"  air {a} C: the limit must be below {need[0]:.1f} C (worst fault {need[1]} W)")
        out.append(["full", f"{a} C", "R", "6/8", 171.0, True, "after a reset at 175 C: limit must be below", f"{need[0]:.2f} C"])
    for name, rows in (("cold_start_fix.csv", out), ("cold_start_tuning.csv", grid)):
        with open(c.cf.ROOT / "results" / name, "w", newline="") as f:
            csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()

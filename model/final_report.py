"""Tables and graph of the final comparison, from the runs that final_compare.py saved. TEST_PLAN_FINAL.md says what counts."""
import csv
import json
import numpy as np
import final_bench as fb
import final_compare as fc
import final_tune as ft
import growing
import growing_tune
import step3_cases as sc

M, N = ft.METHODS, ft.NAMES
LABEL = {"full": "Full errors", "half": "Half errors", "exact": "Exact values"}
POWERS = (40, 60, 100, 150, 200, 300)


def write(name, rows):
    with open(fc.RESULTS / name, "w", newline="") as f:
        csv.writer(f).writerows(rows)


def settings(e, kind="with"):
    t = json.loads((fb.RAW / f"settings_{kind}_{e}.json").read_text())
    t["tg"]["margin"] = int(t["tg"]["margin"])
    return t


def part(r, off, sel):
    """False shutdowns over the bursts in sel, averaged over their mixes of start and air."""
    v = [off[q].mean() for m in range(6) for q in [sel & r.burst & ~r.fault & (r.mix == m)] if q.any()]
    return 100 * np.mean(v)


def seconds(x):
    return "never" if not np.isfinite(x) else "at once" if x == 0 else f"{x * 1e3:.1f} ms" if x < 0.0995 else f"{x * 1e3:.0f} ms" if x < 1 else f"{x:.1f} s" if x < 99.5 else f"{x:.0f} s"


def share(a, of):
    return f"{int(a.sum())} of {int(of.sum())}"


def trips(e, r, t, answer):
    """When each method says "off" under a constant load, for every run (nan for bursts)."""
    out = {m: np.full(len(r.fault), np.nan) for m in M}
    con = ~r.burst
    b = fb.Bench(r.b); w = ft.watts("constant")
    for c in np.unique(r.case[con]):
        if w[c] not in sc.SUSTAINED_W: continue
        for k, (how, air) in enumerate([*fb.MIXES, ("hot", 40)]):
            q = con & (r.case == c) & (r.mix == k)
            if q.any():
                for m in ("alarm", "both"):
                    out[m][q] = b.sink_trip(float(w[c]), how, air, t[m]["T"])[r.board[q]]
    late = lambda th: np.where(r.p >= th["L"], th.get("D", 0.0), np.inf)
    out["fixed"], out["delayed"], out["both"] = late(t["fixed"]), late(t["delayed"]), np.minimum(out["both"], late(t["both"]))
    out["tg"] = np.where(np.isin(answer["status"], (1, 3)), answer["step"] * fc.DT, np.inf)
    return out


def closer(r, i, th):
    """The formula's answer for one run, with a much finer look at the time."""
    b = fb.Bench({k: v[r.board[i]:r.board[i] + 1] for k, v in r.b.items()}); b.points = (200, 1500)
    how, air = [*fb.MIXES, ("hot", 40)][r.mix[i]]
    q = b.burst(sc.CASES[fb.BURSTS[r.case[i]]], how, air) if r.burst[i] else b.constant(float(fb.WATTS[r.case[i]]), how, air)
    return bool(q["value"][0, th["margin"]] >= th["limit"])


def main():
    lines = []
    def say(s=""):
        print(s); lines.append(s)
    table = [["errors", "row", *(N[m] for m in M)]]
    checks = [["errors", "check", "value"]]
    times = [["errors", "start", "watts", "faults", "junction_at_175C_s", *(f"{m}_s" for m in M)]]
    cases = [["errors", "case", "safe_runs", *(f"{m}_shut_down" for m in M), "faults", *(f"{m}_missed" for m in M)]]
    graph = {}
    for e in fc.ERRORS:
        t, old = settings(e), settings(e, "without"); b = fb.boards(e, "score"); pick, grid = fc.draw(e); score = fb.load(e, "score")
        r = ft.Runs(score, b, pick=pick); answer = np.fromfile(fb.RAW / f"answers_{e}.bin", fc.RESULT)
        assert len(answer) == len(r.fault) == len(grid) and np.isin(answer["status"], (0, 1, 2, 3)).all()
        off = {m: r.off(m, t[m]) for m in M}; formula = off["tg"]
        off["tg"] = np.isin(answer["status"], (1, 3))
        add = lambda row, f: table.append([LABEL[e], row, *(f(m) for m in M)])
        add("setting", lambda m: ft.text(m, t[m]))
        add("runs", lambda m: len(r.fault))
        add("FAULTS MISSED", lambda m: f"{r.missed(off[m])[0]:.2f}%")
        for g in np.unique(r.group):
            f = r.fault & (r.group == g); add(f"faults missed, {g}", lambda m: f"{share(f & ~off[m], f)} ({100 * (~off[m][f]).mean():.2f}%)")
        add("SAFE BURSTS SHUT DOWN", lambda m: f"{r.false(off[m]):.1f}%")
        warm, cold = r.mix < 3, (r.mix >= 3) & (r.mix < 6)
        add("safe bursts, warm start", lambda m: f"{part(r, off[m], warm):.1f}%")
        add("safe bursts, cold start", lambda m: f"{part(r, off[m], cold):.1f}%")
        for k, air in enumerate(fb.AIRS): add(f"safe bursts, air {air} C", lambda m: f"{part(r, off[m], r.mix % 3 == k):.1f}%")
        single = r.case < len(sc.SINGLE)
        add("safe bursts, single", lambda m: f"{part(r, off[m], single):.1f}%"); add("safe bursts, repeated", lambda m: f"{part(r, off[m], ~single):.1f}%")
        slow = ~r.burst & ~grid & np.isin(ft.watts("constant")[np.where(r.burst, 0, r.case)], (25, 30)) & ~r.fault
        add("safe lasting 25 and 30 W loads shut down", lambda m: share(slow & off[m], slow))
        whole = ft.Runs(score, b); woff = {m: whole.off(m, t[m]) for m in M}
        add("check, all mixes in Python: faults missed", lambda m: f"{whole.missed(woff[m])[0]:.3f}%")
        add("check, all mixes in Python: safe bursts shut down", lambda m: f"{whole.false(woff[m]):.1f}%")
        before = {m: r.off(m, old[m]) for m in M}          # tuned without growing faults. ThermaGuard: by the Python formula
        add("tuned WITHOUT growing faults: setting", lambda m: ft.text(m, old[m]))
        add("tuned WITHOUT growing faults: faults missed", lambda m: f"{r.missed(before[m])[0]:.2f}%")
        add("tuned WITHOUT growing faults: safe bursts shut down", lambda m: f"{r.false(before[m]):.1f}%")
        for name, sel in (("warm", warm), ("cold", cold)): add(f"tuned WITHOUT growing faults: safe bursts, {name} start", lambda m: f"{part(r, before[m], sel):.1f}%")
        graph[e] = {m: (r.false(before[m]), r.false(off[m])) for m in M}

        for burst, names in ((True, fb.BURSTS), (False, [f"{p} W forever" for p in fb.WATTS])):
            for c, name in enumerate(names):
                q = (r.burst == burst) & (r.case == c) & ~grid; s, f = q & ~r.fault, q & r.fault
                if q.any(): cases.append([LABEL[e], name, int(s.sum()), *(int((s & off[m]).sum()) for m in M), int(f.sum()), *(int((f & ~off[m]).sum()) for m in M)])

        T = trips(e, r, t, answer); w = ft.watts("constant")[np.where(r.burst, 0, r.case)]
        for how, sel in (("warm", warm), ("cold", cold)):
            for p in sc.SUSTAINED_W:
                q = ~r.burst & ~grid & sel & (w == p) & r.fault
                if q.any(): times.append([LABEL[e], how, p, int(q.sum()), f"{np.median(r.t175[q]):.4g}", *(f"{np.median(T[m][q]):.4g}" for m in M)])

        # the Verilog against the formula
        diff = np.nonzero(off["tg"] != formula)[0]
        limit, value = t["tg"]["limit"], r.value[:, t["tg"]["margin"]]
        checks += [[LABEL[e], "runs decided by the Verilog", len(answer)], [LABEL[e], "steps of 100 us played on the Verilog", int(answer["steps"].sum())],
                   [LABEL[e], "Verilog and Python formula disagree", len(diff)],
                   [LABEL[e], "of these: farthest from the limit, C", f"{np.abs(value[diff] - limit).max():.3f}" if len(diff) else "-"],
                   [LABEL[e], "of these: still disagree when the formula looks at 50 times more moments", sum(closer(r, i, t["tg"]) != off["tg"][i] for i in diff)],
                   [LABEL[e], "of these: real faults", int(r.fault[diff].sum())],
                   [LABEL[e], "closest call: hottest junction when the Verilog switched off in a real fault, C", f"{answer['junction'][off['tg'] & r.fault].max():.2f}"],
                   [LABEL[e], "runs played a second time around their highest value", len(np.load(fb.RAW / f"again_{e}.npy"))]]
        same = ~r.burst & r.fault & off["tg"] & np.isfinite(r.trip) & (r.trip > 0)
        lag = answer["step"][same] * fc.DT - r.trip[same]
        checks.append([LABEL[e], "Verilog later than the formula, constant faults, middle and 1% to 99%, ms", f"{np.median(lag) * 1e3:.2f} ({np.quantile(lag, .01) * 1e3:.2f} to {np.quantile(lag, .99) * 1e3:.2f})"])
        if e != "exact":
            i = np.load(fb.RAW / f"rtl_{e}.npy"); a, c = (np.fromfile(fb.RAW / f"rtl_{e}/farm_rtl.out", fc.RESULT), np.fromfile(fb.RAW / f"rtl_{e}/farm.out", fc.RESULT))
            checks.append([LABEL[e], "untouched Verilog in Verilator: runs identical in result, step and all five pins on every step", f"{int((a == c).sum())} of {len(i)}"])
            i = np.load(fb.RAW / f"whole_{e}.npy"); a = np.fromfile(fb.RAW / f"whole_{e}/farm.out", fc.RESULT)
            ok = np.isin(a["status"], (1, 3)) == off["tg"][i]; near = np.abs(a["step"] - answer["step"][i])[np.isin(a["status"], (1, 3)) & off["tg"][i]]
            checks.append([LABEL[e], "runs played from their very beginning: same decision", f"{int(ok.sum())} of {len(i)}, 'off' at most {near.max() if len(near) else 0} steps apart ({len(near)} switched off)"])
    say("THE FINAL TABLE. ThermaGuard: decided by the real Verilog in every run.")
    for q in table:
        if q[1] == "setting": say()
        say(f"  {q[0]:<13}{q[1]:<52}" + " | ".join(str(v) for v in q[2:]))
    say("\nTRIP TIMES, constant faults, middle of the runs (junction at 175 C | " + " | ".join(N[m] for m in M) + ")")
    for q in times[1:]:
        say(f"  {q[0]:<13}{q[1]:<5}{q[2]:>4} W {q[3]:>5} faults  " + " | ".join(seconds(float(v)) for v in q[4:]))
    say("\nCHECKS OF THE VERILOG RUNS")
    for q in checks[1:]: say(f"  {q[0]:<13}{q[1]}: {q[2]}")
    write("final_table.csv", table); write("final_trip_times.csv", times); write("final_checks.csv", checks); write("final_case_by_case.csv", cases)

    # section 7: circuits that can't produce so much power
    rows = [["largest_power_W", "tuned", "what", *(N[m] for m in M)]]
    e = "full"; T, S = fb.load(e, "tune"), fb.load(e, "score"); bt, bs, h = fb.boards(e, "tune"), fb.boards(e, "score"), ft.healthy(e)
    for p in POWERS:
        name = fb.RAW / f"by_power_{p}.json"
        if p == 300: both = settings(e, "without"), settings(e)
        elif name.exists(): both = json.loads(name.read_text())
        else:
            both = growing_tune.tune(e, ft.Runs(T, bt, p), h, growing.needs(e, "tune"), p); name.write_text(json.dumps(both, default=float))
        r = ft.Runs(S, bs, p)
        for kind, t in zip(("without growing faults", "with growing faults"), both):
            t["tg"]["margin"] = int(t["tg"]["margin"]); off = {m: r.off(m, t[m]) for m in M}
            rows += [[p, kind, "setting", *(ft.text(m, t[m]) for m in M)], [p, kind, "faults missed", *(f"{r.missed(off[m])[0]:.2f}%" for m in M)],
                     [p, kind, "safe bursts shut down", *(f"{r.false(off[m]):.1f}%" for m in M)]]
    say("\nSMALLER CIRCUITS: full errors, tuned and scored again without everything above this power, growing faults included (Python only)")
    for q in rows[1:]: say(f"  {q[0]:>4} W  {q[1]:<24}{q[2]:<24}" + " | ".join(q[3:]))
    write("final_by_power.csv", rows)
    (fc.RESULTS / "final_comparison_output.txt").write_text("$ python3 final_compare.py report\n\n" + "\n".join(lines) + "\n")
    import final_graph
    final_graph.draw(graph)


if __name__ == "__main__":
    main()

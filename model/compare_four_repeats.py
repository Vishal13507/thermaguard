"""Step 3, repeats A to J from TEST_PLAN.md section 6: how solid is the main table?

About a minute and a half on 4 cores. Writes results/four_repeats.csv, results/four_by_power.csv
and figures/trip_curves.png, figures/by_power.png. Run compare_four.py for the main table.
"""
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import thermal_model as tm
import step3_cases as sc
import compare_four as cf
from compare_four import METHODS, NAMES, G, PMAX, job, pct, th_text

ALL5 = METHODS + ["tg_air"]
FAIL = []


def tune_job(a):
    s, use, allow, kind = a
    return cf.thresholds(s, use, allow, kind)[0]


def line(s, th, use=None):
    """method -> (missed %, false % of all safe bursts)"""
    out = {}
    for m in th:
        q = cf.groups(s, th[m], m, use)
        out[m] = (pct(q["missed", "all"]), pct(q["false", "bursts"]), pct(q["missed", "sustained"]))
    return out


def self_check():
    """The fast method against plain time stepping, on one random board with full errors."""
    b = cf.boards(1, 9)
    dt, g = 1e-4, {k: float(v[0]) for k, v in b.items()}
    case = sc.train(100, 0.050, 0.25, 5)[:-1] + [(60.0, 1.0)]
    m = tm.ThermalModel(dt, cauer=(tm.CAUER_R * g["r_jc"], tm.CAUER_C * g["c_jc"]), r_sa=tm.R_SA * g["r_sa"],
                        c_sink=tm.C_SINK * g["c_sink"], r_cs=g["r_cs"])
    r = tm.CAUER_R.copy(); r[-1] += tm.R_CS
    k = tm.ThermalModel(dt, fixed_case=True, cauer=(r, tm.CAUER_C))
    flow = lambda x: (x[3] - x[4]) / (tm.CAUER_R[-1] * g["r_jc"] + g["r_cs"])
    x = m.steady(sc.P0, tm.T_AMBIENT); meas = lambda p: p * g["p_gain"] + g["p_offset"]
    y = np.linalg.solve(np.eye(4) - k.Ad, k.Bd[:, 0] * meas(sc.P0))
    s = x[4] - g["r_place"] * flow(x)
    J, S, K, on, longest = [], [], [], 0, 0
    for w, d in case:
        for _ in range(round(d / dt)):
            x = m.Ad @ x + m.Bd @ np.array([w, tm.T_AMBIENT]); y = k.Ad @ y + k.Bd[:, 0] * meas(w)
            s += (x[4] - g["r_place"] * flow(x) - s) * -np.expm1(-dt / tm.SENSOR_TAU)
            on = on + 1 if w > sc.P0 else 0; longest = max(longest, on)
            J.append(x[0]); S.append(s); K.append(s + y[0])
            if x[0] >= tm.T_LIMIT:
                break
        if x[0] >= tm.T_LIMIT:
            break
    q = cf.Sim(b).run(case)
    pairs = [("time to 175 C, s", len(J) * dt, q["t175"][0], 2 * dt), ("highest alarm reading, C", max(S) + g["sens_err"], q["alarm"][0], 0.01),
             ("highest ThermaGuard reading, C", max(K) + g["sens_err"], q["tg"][0], 0.05), ("longest time over the limit, s", longest * dt, q["timer"][0, 0], 2 * dt)]
    print("SELF CHECK: plain time stepping against the fast method")
    for n, a, c, tol in pairs:
        ok = abs(a - c) <= tol
        FAIL.extend([] if ok else [n])
        print(f"  {n:<34}{a:12.4f}{c:12.4f}   {'ok' if ok else 'DIFFERENT'}")


def main():
    self_check()
    assert not FAIL, FAIL
    jobs = [job(sc.N, s, z) for k, z in (("half", 0.5), ("full", 1.0)) for s in sc.SEEDS[k]]
    jobs += [job(sc.N, s) for s in sc.SEEDS_LUCK]
    jobs += [job(sc.N, s, 1.0, "r_cs") for s in sc.SEEDS_GREASE]
    jobs += [job(sc.M, s, z) for z, q in sc.SEEDS_SIZE.items() for s in q]
    jobs += [job(sc.M, s, tau=float(d)) for d, q in sc.SEEDS_DELAY.items() for s in q]
    jobs += [job(sc.M, sc.SEED_AIR, air=float(a)) for a in (25, 40, 55)]
    jobs += [job(sc.M, sc.SEED_RESTART, names=list(sc.SUSTAINED), cold=c) for c in (True, False)]
    with ProcessPoolExecutor(4) as ex:
        r = list(ex.map(cf.score_job, jobs))
        ht, hs, ft, fs = r[:4]
        luck, grease, size, delay, air, rst = r[4:9], r[9:11], r[11:15], r[15:21], r[21:24], r[24:26]
        full = tune_job((ft, None, 0.0, None)); kind = full["delayed"][2]
        use = {p: PMAX <= p for p in sc.P_MAX}
        once = {p: use[p] & (G != "repeated") for p in sc.P_MAX}
        ask = [(s, u[p], 0.0, None) for u in (use, once) for s in (ht, ft) for p in sc.P_MAX]
        ask += [(s, None, 0.0, None) for s in luck] + [(ft, None, 0.01, None)] + [(ft, None, 0.0, k) for k in sc.TIMERS]
        ask += [(s, None, 0.0, None) for s in (grease[0], size[0], size[2], delay[0], delay[2], delay[4])]
        ask += [(ht, None, 0.0, kind)]
        T = list(ex.map(tune_job, ask))
    n = len(sc.P_MAX)
    rows = [["repeat", "setting", "method", "threshold", "all_faults_missed_pct", "safe_bursts_shut_down_pct"]]

    def add(rep, name, s, th, methods=METHODS, u=None, show=True):
        q = line(s, {m: th[m] for m in methods}, u)
        for m in methods:
            rows.append([rep, name, m, th_text(m, th[m]), f"{q[m][0]:.2f}", f"{q[m][1]:.1f}"])
        if show:
            print(f"  {name:<34}" + " | ".join(f"{NAMES[m]} {th_text(m, th[m])}: {q[m][0]:.1f}% missed, {q[m][1]:.0f}% false" for m in methods))
        return q

    print("\nA. LARGEST POWER THE CIRCUIT CAN PRODUCE (timer type picked again for each)")
    power = [["repeated_bursts", "errors", "largest_power_W", "method", "threshold", "all_faults_missed_pct", "safe_bursts_shut_down_pct", "safe_burst_runs"]]
    curves, i = {}, 0
    for rep, u in (("yes", use), ("no", once)):
        for lab, s in (("half", hs), ("full", fs)):
            print(f" {lab} errors" + ("" if rep == "yes" else ", without the repeated bursts (added after the first run)"))
            for p in sc.P_MAX:
                th = T[i]; i += 1
                q = add(f"A {lab}" + ("" if rep == "yes" else ", no repeated bursts"), f"up to {p} W", s, th, u=u[p])
                safe = (~s.fault[u[p] & (G != "sustained")]).sum()
                for m in METHODS:
                    power.append([rep, lab, p, m, th_text(m, th[m]), f"{q[m][0]:.2f}", f"{q[m][1]:.1f}", int(safe)])
                    curves.setdefault((rep, lab, m), []).append(q[m][:2])
    cf.write("four_by_power.csv", power)
    k = 4 * n
    print("\nB. OTHER TUNING BOARDS (full errors, scored on the same boards as the main table)")
    add("B", "main table", fs, full)
    for i, s in enumerate(sc.SEEDS_LUCK):
        add("B", f"tuning seed {s}", fs, T[k + i])
    k += len(luck)
    print("\nC. 1% OF FAULTS MAY BE MISSED"); add("C", "1% allowed", fs, T[k]); k += 1
    print("\nD. TIMER TYPES (full errors)")
    for i, t in enumerate(sc.TIMERS):
        add("D", t, fs, T[k + i], ["delayed"])
    k += len(sc.TIMERS)
    print("\nE. HEATSINK INPUT OR AIR INPUT")
    for lab, s, th in (("half errors", hs, T[-1]), ("full errors", fs, full)):
        add("E", lab, s, th, ["tg", "tg_air"])
    print("\nF, G, H. BIGGER ERRORS, OTHER SENSOR DELAYS, GREASE JOINT KNOWN")
    add("H", "grease joint known", grease[1], T[k], ALL5)
    add("F", "1.5 times the errors", size[1], T[k + 1]); add("F", "2 times the errors", size[3], T[k + 2])
    for i, d in enumerate(sc.SEEDS_DELAY):
        add("G", f"sensor delay {d} s", delay[2 * i + 1], T[k + 3 + i], ["alarm", "tg"])
    print("\nI. OTHER WEATHER, thresholds still tuned for 40 C air (full errors)")
    for a, s in zip((25, 40, 55), air):
        add("I", f"air at {a} C", s, full, ALL5)
    print("\nJ. CHIP RESTARTS 1 s BEFORE A SUSTAINED FAULT, heatsink already hot")
    for lab, s in zip(("restarted", "not restarted"), rst):
        for m in ("tg", "tg_air"):
            v = 100 * s.missed(m, full[m]).sum() / s.fault.sum()
            rows.append(["J", lab, m, th_text(m, full[m]), f"{v:.2f}", ""]); print(f"  {lab:<16}{NAMES[m]:<30}{v:.1f}% missed")
    cf.write("four_repeats.csv", rows)
    figures(full, fs, curves)


def figures(th, fs, curves):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
    COL = {"alarm": "#f47230", "tg": "#257de0", "fixed": "#00b894", "delayed": "#8a4fd3", "limit": "#ec4647"}
    plt.rcParams.update({"font.size": 10.5, "font.family": "DejaVu Sans", "text.color": INK,
                         "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})

    def tidy(ax):
        ax.grid(color=GRID, lw=0.8); ax.set_axisbelow(True); ax.tick_params(length=0)
        for q in ("top", "right"):
            ax.spines[q].set_visible(False)
        for q in ("left", "bottom"):
            ax.spines[q].set_color("#bbbbbb")

    # ---- when does each method trip, for any power held for any time?
    P = np.geomspace(12, 300, 160)
    b, s = cf.as_designed(), cf.Sim(cf.as_designed())
    many = cf.boards(300, sc.SEEDS["full"][1]); sm = cf.Sim(many)
    lim, tg, al, lo, hi = [], [], [], [], []
    def first(t, y, v):                        # first crossing, straight line between points
        i = (y >= v).argmax(1); r = np.arange(len(y)); a = np.maximum(i - 1, 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            x = np.where(i > 0, t[a] + (v - y[r, a]) / (y[r, i] - y[r, a]) * (t[i] - t[a]), t[i])
        return np.where((y >= v).any(1), x, np.inf)
    for p in P:
        t, J, S, H, A, t175 = s.run([(p, 3000.0)], series=True)
        lim.append(t175[0]); tg.append(first(t, H, th["tg"])[0]); al.append(first(t, S, th["alarm"])[0])
        q = sm.run([(p, 3000.0)], series=True)[5]; lo.append(q.min()); hi.append(q.max())
    fig, ax = plt.subplots(figsize=(9.6, 6.6), dpi=160)
    lo, hi = np.array(lo), np.minimum(hi, 1e4)
    ax.fill_betweenx(P, np.minimum(lo, 1e4), hi, color=COL["limit"], alpha=0.13, lw=0)
    ax.plot(lim, P, color=COL["limit"], lw=2.4)
    ax.plot(tg, P, color=COL["tg"], lw=2.2)
    ax.plot(al, P, color=COL["alarm"], lw=2.2)
    L, D, _ = th["delayed"]
    ax.plot([D, D, 3000], [300, L, L], color=COL["delayed"], lw=2.2)
    ax.plot([1e-4, 3000], [th["fixed"]] * 2, color=COL["fixed"], lw=2.2, ls=(0, (5, 2)))
    for i, (w, d) in enumerate([(w, d) for w in sc.BURST_W for d in sc.BURST_S.values()]):
        f = fs.fault[len(sc.SUSTAINED) + i].mean()
        ax.plot([d], [w], "o", ms=7, mec=INK, mew=1.1, color="white" if f == 0 else INK if f == 1 else "#aaaaaa", zorder=5)
    ax.set(xscale="log", yscale="log", xlim=(1e-4, 3000), ylim=(12, 330), xlabel="How long the power lasts", ylabel="Power (W)")
    ax.set_xticks([1e-4, 1e-3, 1e-2, 1e-1, 1, 10, 100, 1000], ["0.1 ms", "1 ms", "10 ms", "0.1 s", "1 s", "10 s", "100 s", "1000 s"])
    ax.set_yticks([20, 30, 50, 75, 100, 150, 200, 300], ["20", "30", "50", "75", "100", "150", "200", "300"]); ax.minorticks_off()
    tidy(ax)
    box = dict(fc="white", ec="none", pad=1.2)
    ax.text(0.021, 236, "Junction reaches 175 °C\n(shaded: 300 different boards)", color=COL["limit"], bbox=box, weight="bold", fontsize=10)
    ax.annotate("ThermaGuard", (np.interp(-88, -P[::-1], np.array(tg)[::-1]), 88), (0.0052, 58), color=COL["tg"], weight="bold", bbox=box,
                arrowprops=dict(arrowstyle="-", color=COL["tg"], lw=0.8))
    ax.text(0.00235, 33.5, f"Delayed limit\n({L:.1f} W for {D*1e3:.1f} ms)", color=COL["delayed"], weight="bold", bbox=box, fontsize=10)
    ax.text(1.2e-4, 25, f"Fixed limit ({th['fixed']:.1f} W, instant)", color=COL["fixed"], weight="bold", bbox=box, fontsize=10)
    ax.text(16, 58, "Outside\nalarm", color=COL["alarm"], weight="bold", bbox=box)
    fig.subplots_adjust(left=0.075, right=0.975, top=0.86, bottom=0.17)
    fig.text(0.02, 0.945, "Each method shuts off everything above and to the right of its line", fontsize=14, weight="bold")
    fig.text(0.02, 0.9, "The best line stays just left of the red one. Lines are for the board as designed, with the thresholds tuned for full errors.", fontsize=10, color=MUTED)
    fig.text(0.02, 0.025, "Circles are the 35 single bursts. White: safe on every board. Grey: a fault on some boards. Black: a fault on every board.\n"
             "A line left of a white circle means that burst is shut down by mistake.", fontsize=9.3, color=MUTED)
    fig.savefig(cf.ROOT / "figures/trip_curves.png"); plt.close(fig)

    # ---- does the answer depend on the largest power?
    fig, axs = plt.subplots(1, 2, figsize=(9.6, 5.2), dpi=160, sharey=True)
    x = np.arange(len(sc.P_MAX))
    for ax, lab, head in zip(axs, ("half", "full"), ("Half errors", "Full errors")):
        for m, mk in (("fixed", "s"), ("delayed", "D"), ("tg", "o"), ("alarm", "^")):
            y = np.array(curves["yes", lab, m])
            ax.plot(x, y[:, 1], color=COL[m], lw=2, marker=mk, ms=6, label=NAMES[m])
        ax.set_xticks(x, [str(p) for p in sc.P_MAX]); ax.set(ylim=(-2, 102), xlabel="Largest power the circuit can produce (W)")
        ax.set_title(head, loc="left", fontsize=11, weight="bold"); tidy(ax)
    axs[0].set_ylabel("Safe bursts shut down by mistake (%)")
    fig.subplots_adjust(left=0.075, right=0.975, top=0.78, bottom=0.2, wspace=0.08)
    fig.text(0.02, 0.935, "Whether the delay helps depends on the largest fault", fontsize=14, weight="bold")
    fig.text(0.02, 0.885, "All four methods tuned again for each size. Lower is better, but the alarm misses nearly every fault of 60 W or more.", fontsize=10, color=MUTED)
    h, l = axs[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower left", bbox_to_anchor=(0.06, 0.0), ncol=4, frameon=False)
    fig.savefig(cf.ROOT / "figures/by_power.png"); plt.close(fig)


if __name__ == "__main__":
    main()

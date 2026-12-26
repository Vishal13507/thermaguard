"""Junction temperature versus an ordinary outside alarm.

Writes results/alarm_sweep.csv, results/alarm_margin_sweep.csv and
figures/junction_vs_sensor.png.
"""
import csv
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import thermal_model as tm

ROOT = Path(__file__).resolve().parent.parent
DELAYS = [0, 1, 2, 5, 10, 20]                   # CHOICE around the sourced 5 s
POWERS = [30, 40, 50, 60, 70, 80, 100, 120, 150]  # CHOICE: mild to severe
SENSORS = [("sink", d) for d in DELAYS] + [("case", 0), ("case", 5)]


def fault(power, seconds, dt=1e-3, **kw):
    m = tm.ThermalModel(dt, sensors=SENSORS, **kw)
    start = m.steady(tm.P_NORMAL, tm.T_AMBIENT)
    r = m.run(np.full(int(seconds / dt), float(power)), start=start)
    r["normal"] = [r["sink"][0] if p == "sink" else r["case"][0] for p, _ in SENSORS]
    return r


def show(x):
    return "never" if x is None else (f"{x*1e3:.0f} ms" if x < 1 else f"{x:.1f} s")


print("Healthy state: junction %.1f, heatsink %.1f, case %.1f degC" % (
    lambda r: (r["junction"][0], r["sink"][0], r["case"][0]))(fault(10, 0.01)))

# --- main sweep: every fault power against every sensor
names = [f"{p} {d}s" for p, d in SENSORS]
print("\nWhen the junction reaches 175 degC, and when each alarm trips")
print(f"{'fault':>6}{'150 C':>9}{'175 C':>9}" + "".join(f"{n:>10}" for n in names))
rows = []
for p in POWERS:
    r = fault(p, 400, dt=2e-3)
    t150 = tm.first_crossing(r["t"], r["junction"], 150.0)
    tlim = tm.first_crossing(r["t"], r["junction"], tm.T_LIMIT)
    trips = [tm.first_crossing(r["t"], s, n + tm.ALARM_MARGIN)
             for s, n in zip(r["sensors"], r["normal"])]
    print(f"{p:>4} W{show(t150):>9}{show(tlim):>9}" + "".join(f"{show(x):>10}" for x in trips))
    for (place, d), x in zip(SENSORS, trips):
        in_time = tlim is None or (x is not None and x < tlim)
        peak = None if x is None else np.interp(x, r["t"], r["junction"])
        rows.append([p, place, d, tlim, x, "yes" if in_time else "NO",
                     None if peak is None else round(float(peak), 1)])
with open(ROOT / "results/alarm_sweep.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["fault_W", "sensor_place", "sensor_delay_s", "junction_hits_175C_s",
                "alarm_trips_s", "alarm_in_time", "junction_at_alarm_degC"])
    w.writerows([[f"{c:.4f}" if isinstance(c, float) and i in (3, 4) else c
                  for i, c in enumerate(q)] for q in rows])

# --- the largest fault each sensor still catches (bisection)
print("\nLargest fault each alarm still catches before 175 degC, by alarm margin")
print(f"{'sensor':>10}" + "".join(f"{'+'+str(g)+' C':>9}" for g in (2, 5, 10, 20)))
out = []
for k, (place, d) in enumerate(SENSORS):
    line = []
    for margin in (2, 5, 10, 20):
        lo, hi = 20.0, 200.0
        while hi - lo > 0.5:
            mid = (lo + hi) / 2
            r = fault(mid, 60 if mid > 45 else 400, dt=5e-3)
            a = tm.first_crossing(r["t"], r["sensors"][k], r["normal"][k] + margin)
            b = tm.first_crossing(r["t"], r["junction"], tm.T_LIMIT)
            ok = b is None or (a is not None and a < b)
            lo, hi = (mid, hi) if ok else (lo, mid)
        line.append(round(lo))
    print(f"{names[k]:>10}" + "".join(f"{x:>7} W" for x in line))
    out.append([place, d] + line)
with open(ROOT / "results/alarm_margin_sweep.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["sensor_place", "sensor_delay_s"] + [f"largest_fault_caught_W_margin_{g}C" for g in (2, 5, 10, 20)])
    w.writerows(out)

# --- how much do the uncertain choices matter? (100 W fault, sensor 5 s)
print("\nWhat if the uncertain values are wrong? (100 W fault, heatsink sensor, 5 s)")
for label, kw in [("as modelled", {}),
                  ("heatsink resistance -20%", dict(r_sa=tm.R_SA * 0.8)),
                  ("heatsink heat capacity -20%", dict(c_sink=tm.C_SINK * 0.8)),
                  ("heatsink heat capacity +20%", dict(c_sink=tm.C_SINK * 1.2)),
                  ("Vishay's own Cauer values", dict(cauer=(tm.VISHAY_CAUER_R, tm.VISHAY_CAUER_C)))]:
    r = fault(100, 40, **kw)
    a = tm.first_crossing(r["t"], r["junction"], tm.T_LIMIT)
    b = tm.first_crossing(r["t"], r["sensors"][3], r["normal"][3] + tm.ALARM_MARGIN)
    print(f"  {label:<30} junction at 175 C: {show(a):>7}   alarm: {show(b):>6}")
# shortcut that ignores joining rules: Foster terms + grease + heatsink in series
t = np.arange(1, 20000) * 1e-4
base = 96.675 + 90 * (tm.foster_zth(t) + tm.R_CS + tm.R_SA * (1 - np.exp(-t / (tm.R_SA * tm.C_SINK))))
print(f"  {'Foster simply added to heatsink':<30} junction at 175 C: {show(tm.first_crossing(t, base, 175)):>7}")

# --- the one graph -----------------------------------------------------------
P_SHOW = 100
r = fault(P_SHOW, 20)
pre = np.array([-3.0, 0.0])
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, RED = "#257de0", "#f47230", "#ec4647"
plt.rcParams.update({"font.size": 10.5, "font.family": "DejaVu Sans", "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})
fig, ax = plt.subplots(figsize=(9.6, 6.4), dpi=160)
t = r["t"]
tj, tr = r["junction"], r["normal"][3] + tm.ALARM_MARGIN
fast, mid, slow = r["sensors"][0], r["sensors"][3], r["sensors"][5]
ax.plot(np.r_[pre, t], np.r_[[tj[0]] * 2, tj], color=BLUE, lw=2, label="Junction temperature (model)")
ax.plot(np.r_[pre, t], np.r_[[mid[0]] * 2, mid], color=ORANGE, lw=2, label="Outside sensor reading, 5 s delay (Vishay NTCALUG01A)")
ax.fill_between(t, slow, fast, color=ORANGE, alpha=0.18, lw=0, label="Sensor reading for any delay from 0 to 20 s")
ax.axhline(tm.T_LIMIT, color=RED, lw=1.8, label="Junction limit, 175 °C (datasheet)")
ax.axhline(tr, color=MUTED, lw=1.2, ls=(0, (5, 4)), label=f"Alarm setting, {tr:.0f} °C (normal reading + 10 °C)")
ta = tm.first_crossing(t, tj, tm.T_LIMIT)
tb = tm.first_crossing(t, mid, tr)
ax.plot([ta], [175], "o", ms=8, color=BLUE, mec="white", mew=1.5, zorder=5)
ax.plot([tb], [tr], "o", ms=8, color=ORANGE, mec="white", mew=1.5, zorder=5)
ax.annotate(f"Junction passes the limit\n{ta*1e3:.0f} ms after the fault starts", (ta, 175), (1.4, 146),
            arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8), va="center",
            bbox=dict(fc="white", ec="none", pad=2))
ax.annotate(f"Alarm trips after {tb:.1f} s.\nJunction is already {np.interp(tb, t, tj):.0f} °C", (tb, tr), (10.6, 68),
            arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8), va="center",
            bbox=dict(fc="white", ec="none", pad=2))
ax.set(xlim=(-3, 20), ylim=(40, 275), xlabel="Seconds after the fault starts",
       ylabel="Temperature (°C)")
ax.set_xticks(range(0, 21, 5))
ax.grid(axis="y", color=GRID, lw=0.8)
ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#bbbbbb")
ax.tick_params(length=0)
fig.subplots_adjust(left=0.075, right=0.975, top=0.86, bottom=0.27)
fig.text(0.02, 0.945, f"At {P_SHOW} W, the junction overheats long before the outside sensor notices",
         fontsize=14, weight="bold")
fig.text(0.02, 0.9, f"IRFZ44 on a small heatsink, 40 °C air. Power jumps from 10 W to {P_SHOW} W at 0 s and is never shut off.",
         fontsize=10, color=MUTED)
fig.legend(loc="lower left", bbox_to_anchor=(0.012, 0.045), ncol=2, frameon=False, fontsize=9.3)
fig.text(0.02, 0.022, "This is one severe case. For faults below about 53 W the same 5 s alarm trips in time (see MODEL.md).",
         fontsize=9.3, color=MUTED)
fig.savefig(ROOT / "figures/junction_vs_sensor.png")

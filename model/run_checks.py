"""Check the model against hand calculations and the datasheet curve.

Prints two tables and writes them to results/.
"""
import csv
from pathlib import Path
import numpy as np
import thermal_model as tm

ROOT = Path(__file__).resolve().parent.parent
rows = []


def add(name, hand, model, unit):
    err = model - hand
    rows.append([name, f"{hand:.4g}", f"{model:.4g}", unit, f"{err:+.3g}",
                 f"{100 * err / hand:+.2f}%"])


# --- hand calculations: numbers typed in from the working in MODEL.md, not computed
m = tm.ThermalModel(1e-3)
add("1. Steady junction, 10 W, 40 C ambient", 96.68, m.steady(10, 40)[0], "degC")

pulse = tm.ThermalModel(1e-5, fixed_case=True)
j = pulse.run(np.full(1000, 100.0), ambient=25.0)["junction"]
add("2a. Junction rise, 100 W for 1 ms, case held", 13.40, j[100] - 25, "degC")
add("2b. Junction rise, 100 W for 10 ms, case held", 36.93, j[1000] - 25, "degC")

m = tm.ThermalModel(0.01)
r = m.run(np.full(21263, 10.0), ambient=40.0)
add("3. Heatsink after one time constant (212.6 s), 10 W", 66.34, r["sink"][-1], "degC")

m = tm.ThermalModel(1e-3, sensors=[("sink", 5.0)])
r = m.run(np.full(25000, 100.0), start=m.steady(10, 40))
add("4. Sensor lag behind heatsink, 25 s into 100 W fault", 7.84,
    r["sink"][-1] - r["sensors"][0][-1], "degC")

# --- independent integrator: tiny Euler steps on the same circuit equations
x = m.steady(10, 40)
dt, u = 1e-5, np.array([100.0, 40.0])
for _ in range(20000):
    x = x + dt * (m.A @ x + m.B @ u)
r = m.run(np.full(200, 100.0), start=m.steady(10, 40))
add("5. Junction 0.2 s into fault, second solver", x[0], r["junction"][-1], "degC")

# --- our Foster->Cauer conversion against the Foster formula it came from
t = np.arange(1, 1001) * 1e-5
gap = np.abs(j[1:] - 25 - 100 * tm.foster_zth(t)).max()
print(f"Foster to Cauer conversion: worst gap {gap:.2e} degC over 10 ms at 100 W")
print("Converted Cauer R:", np.round(tm.CAUER_R, 4), " C:", np.round(tm.CAUER_C, 4))
print("Vishay's Cauer  R:", tm.VISHAY_CAUER_R, " C:", tm.VISHAY_CAUER_C)

print("\nHAND CALCULATIONS")
for row in rows:
    print("{:<54}{:>9}{:>9} {:<5}{:>10}{:>9}".format(*row))
with open(ROOT / "results/hand_checks.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["check", "hand", "model", "unit", "error", "error_percent"])
    w.writerows(rows)

# --- datasheet curve ---------------------------------------------------------
# Pixel positions of known grid lines in the two pictures (the scan is slightly
# tilted, so the level of the "1" and "0.1" lines is given at several places).
X_AXIS = {"L": ([27.9, 407, 789.5, 1167], [-5, -4, -3, -2]),
          "R": ([53, 435.5, 815.5, 1194], [-2, -1, 0, 1])}
Y_ONE = {"L": ([162, 535, 710, 1010], [48.4, 47.6, 45.9, 44.1]),
         "R": ([162, 535, 710, 1010], [42.5, 42, 42, 40])}
Y_TENTH = {"L": ([162, 710, 1010], [561, 555.5, 556.9]),
           "R": ([162, 535], [553.8, 553.1])}

curve = []
for line in open(ROOT / "data/irfz44_fig11_single_pulse.csv"):
    if line.startswith("#"):
        continue
    side, px, py, how = line.strip().split(",")
    px, py = float(px), float(py)
    t = 10 ** np.interp(px, *X_AXIS[side])
    one, tenth = np.interp(px, *Y_ONE[side]), np.interp(px, *Y_TENTH[side])
    z = 10 ** (-(py - one) / (tenth - one))
    curve.append((t, z, how))

# model values come from the time-stepping simulator, not from the formula
model = []
for t, z, how in curve:
    s = tm.ThermalModel(t / 200, fixed_case=True)
    model.append(s.run(np.full(200, 1.0), ambient=0.0)["junction"][-1])

print("\nDATASHEET CURVE (IRFZ44 Fig. 11, single pulse)")
print(f"{'time (ms)':>10}{'curve':>9}{'model':>9}{'error':>9}{'at 100 W':>11}")
out = []
for (t, z, how), v in zip(curve, model):
    e = 100 * (v / z - 1)
    out.append([f"{t*1e3:.3g}", f"{z:.4f}", f"{v:.4f}", f"{e:+.1f}", f"{100*(v-z):+.1f}", how])
    print(f"{t*1e3:>10.3g}{z:>9.4f}{v:>9.4f}{e:>+8.1f}%{100*(v-z):>+9.1f} C")
with open(ROOT / "results/datasheet_curve_check.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["time_ms", "curve_degC_per_W", "model_degC_per_W", "error_percent",
                "error_degC_at_100W", "read_method"])
    w.writerows(out)
ts = np.array([c[0] for c in curve])
es = np.array([float(o[3]) for o in out])
for lo, hi, name in [(0, 3e-4, "below 0.3 ms"), (3e-4, 1e-3, "0.3 to 1 ms"),
                     (1e-3, 1e9, "above 1 ms")]:
    k = (ts >= lo) & (ts < hi)
    print(f"{name:<14} {k.sum():>2} points, average size of error "
          f"{np.abs(es[k]).mean():.1f}%, worst {es[k][np.abs(es[k]).argmax()]:+.1f}%")

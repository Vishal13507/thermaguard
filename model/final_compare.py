"""The final comparison: five ways to protect the MOSFET. Follows TEST_PLAN_FINAL.md, and TEST_PLAN_GROWING.md for faults that suddenly grow. Both were saved before their first run.

    python3 final_compare.py            everything, the growing faults too. About two hours on 4 cores
    python3 final_compare.py half       only the runs of one size of errors
    python3 final_compare.py verify     only the checks of section 6
    python3 final_compare.py report     only the tables, from the saved runs

ThermaGuard's answers come from the real Verilog, through its pins (sim/chip_farm.cpp). The other four methods, and
a floating-point check of ThermaGuard, are worked out here. Needs yosys, verilator, g++ and a processor with AVX-512.
"""
import csv
import json
import subprocess
import sys
import numpy as np
import compare_four as cf
import final_bench as fb
import final_tune as ft
import step3_cases as sc

RAW, FARM, RESULTS = fb.RAW, fb.cf.ROOT / "build/farm", fb.cf.ROOT / "results"
DT = 1e-4
LOADS = [fb.WATTS.index(w) for w in sc.SUSTAINED_W]
STARTS = {"warm": 0, "cold": 1, "hot": 2}
ERRORS = ("full", "half", "exact")
FULL_PLAY = 60.0                                  # s
WINDOW = 20.0                                     # s, before and after the moment at which the formula reaches the limit
RUN = np.dtype([(k, "i4") for k in ("board", "start", "air", "profile", "first", "last", "limit", "margin", "restart", "jump", "lost")] + [("second", "f4")])
RESULT = np.dtype([("status", "i4"), ("step", "i4"), ("junction", "f8"), ("hottest", "f8"), ("pins", "u8"), ("steps", "i8")])


# ----------------------------------------------------------------- the runs of the final table
def draw(errors):
    """-> list of (kind, start, air, cases, boards), and for each run whether it comes from the fault grid."""
    if errors == "exact":
        g = [("burst", *m) for m in fb.MIXES] + [("constant", *m) for m in [*fb.MIXES, ("hot", 40)]]
        pick = [(*k, np.arange(n), np.zeros(n, int)) for k in g for n in [len(fb.BURSTS if k[0] == "burst" else fb.WATTS)]]
        return pick, np.concatenate([np.isin(p[3], LOADS, invert=True) | (p[1] == "hot") if p[0] == "constant" else np.zeros(len(p[3]), bool) for p in pick])
    rng = np.random.default_rng(fb.DRAW[errors]); n = 2000
    j = np.arange(n)
    b_mix, c_mix = rng.integers(0, 6, (len(fb.BURSTS), n)), rng.integers(0, 6, (len(LOADS), n))
    g_mix, g_w = rng.integers(0, 7, (4, n)), rng.integers(0, len(fb.WATTS), (4, n))
    pick, grid = [], []
    for m, (how, air) in enumerate([*fb.MIXES, ("hot", 40)]):
        if m < 6:
            c, q = np.nonzero(b_mix == m); pick.append(("burst", how, air, c, j[q])); grid.append(np.zeros(len(c), bool))
            c, q = np.nonzero(c_mix == m); pick.append(("constant", how, air, np.array(LOADS)[c], j[q])); grid.append(np.zeros(len(c), bool))
        c, q = np.nonzero(g_mix == m); pick.append(("constant", how, air, g_w[c, q], j[q])); grid.append(np.ones(len(c), bool))
    return pick, np.concatenate(grid)


def six_layers(b):
    """The boards for the C++ program: the same circuit as in final_bench.py, without the chip's filter."""
    p = cf.plant(b, fb.tm.SENSOR_TAU); n = len(b["r_jc"])
    return np.concatenate([p.lam, p.V.reshape(n, -1), np.linalg.inv(p.V).reshape(n, -1), p.Bz[:, :, 0], p.Bz[:, :, 1],
                           np.stack([b["p_gain"], b["p_offset"], b["sens_err"], b["r_jc"]], 1)], 1)


def write_missing(d):
    """What the thermal model leaves out just after a jump, every 1 us. Only used in growing faults."""
    import growing
    growing.missing_part(np.arange(5000) * 1e-6).astype("f8").tofile(d / "missing.bin")


def write_runs(name, r, pick, b, th, select=None, whole=False, late=None):
    """whole: play from the very beginning. late: these runs only have to be watched around their highest value."""
    d = RAW / name; d.mkdir(parents=True, exist_ok=True)
    six_layers(b).astype("f8").tofile(d / "boards.bin")
    segs = [sc.CASES[c] for c in fb.BURSTS] + [[(w, fb.END + 10)] for w in fb.WATTS]
    (d / "profiles.txt").write_text("".join(f"{len(s)} " + " ".join(f"{w} {round(t / DT)}" for w, t in s) + "\n" for s in segs))
    burst = np.concatenate([np.full(len(p[3]), p[0] == "burst") for p in pick])
    start = np.concatenate([np.full(len(p[3]), STARTS[p[1]]) for p in pick]); air = np.concatenate([np.full(len(p[3]), p[2]) for p in pick])
    crosses = np.isfinite(r.trip)
    begin = np.where(crosses, np.maximum(r.near, np.where(crosses, r.trip, 0) - WINDOW), r.top)
    end = np.where(r.fault, np.where(np.isfinite(r.t175), r.t175, 0) + 20 * DT, r.top + 0.1)
    if late is not None: begin = np.where(late, r.top, begin)
    if late is None and not whole: end = np.where(crosses, np.minimum(end, r.trip + WINDOW), end)
    first = np.zeros(len(start)) if whole else np.maximum(np.floor((np.minimum(begin, r.top) - 3) / DT), 0)
    last = end / DT
    limit = np.full(len(start), round(th["limit"] * 64))
    t = np.zeros(len(start), RUN); write_missing(d)
    for k, v in dict(board=r.board, start=start, air=air, profile=r.case + np.where(burst, 0, len(fb.BURSTS)), first=first, last=np.ceil(last), limit=limit,
                     margin=th["margin"], restart=round((th["limit"] - 1) * 4), jump=-1).items(): t[k] = v
    (t if select is None else t[select]).tofile(d / "runs.bin")
    return first, last


def play(name, program="farm"):
    out = subprocess.run([FARM / program, RAW / name, RAW / name / f"{program}.out"], check=True, capture_output=True, text=True).stdout
    print(f"  {name}: {out.strip()} ({program})", flush=True)


def answers(name, program="farm"):
    return np.fromfile(RAW / name / f"{program}.out", RESULT)


def play_all(e, r, pick, b, th):
    """Every run around the moment when the formula reaches the limit. If the chip stays on there, once more around the
    highest value, because a very slow load can need longer than WINDOW for the last hundredths of a degree."""
    write_runs(e, r, pick, b, th); play(e); a = answers(e)
    end = np.where(r.fault, np.where(np.isfinite(r.t175), r.t175, 0), r.top)
    again = np.nonzero((a["status"] == 0) & (r.trip + WINDOW < end))[0]
    if len(again):
        write_runs(f"{e}_late", r, pick, b, th, again, late=True); play(f"{e}_late")
        a[again] = answers(f"{e}_late")
    a.tofile(RAW / f"answers_{e}.bin"); np.save(RAW / f"again_{e}.npy", again)


def build():
    root = fb.cf.ROOT
    subprocess.run([sys.executable, root / "sim/make_farm.py", FARM], check=True)
    subprocess.run(["g++", "-O2", "-march=native", f"-I{FARM}", root / "sim/chip_farm.cpp", "-o", FARM / "farm", "-lpthread"], check=True)
    rtl = [root / f"rtl/{n}.v" for n in ("thermaguard", "serial_in", "shutdown", "thermal_filter")]
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-O3", "--threads", "1", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", "thermaguard", "-GSTEP_CLOCKS=300", "-GWAIT_STEPS=8",
                    "-CFLAGS", f"-O3 -march=native -DRTL -I{FARM}", "-Mdir", FARM / "rtl", *rtl, root / "sim/chip_farm.cpp", "-o", FARM / "farm_rtl"], check=True, capture_output=True)


def main():
    if "verify" in sys.argv: return verify()
    if "report" not in sys.argv:
        build()
        for e in [q for q in ERRORS if q in sys.argv] or ERRORS:
            fb.simulate(e, "tune")
            import growing, growing_tune
            old, t = growing_tune.tune(e, ft.Runs(fb.load(e, "tune"), fb.boards(e, "tune")), ft.healthy(e), growing.needs(e, "tune"))
            for kind, s in (("without", old), ("with", t)): (RAW / f"settings_{kind}_{e}.json").write_text(json.dumps(s, default=float))
            print(f"{e}: " + "; ".join(f"{ft.NAMES[m]} {ft.text(m, t[m])}" for m in ft.METHODS), flush=True)
            fb.simulate(e, "score", (t["tg"]["margin"], t["tg"]["limit"]))
            pick, _ = draw(e); b = fb.boards(e, "score"); r = ft.Runs(fb.load(e, "score"), b, pick=pick)
            play_all(e, r, pick, b, t["tg"])
        if any(q in ERRORS for q in sys.argv): return
        import growing_compare
        growing_compare.main(); verify()
    import final_report
    final_report.main()


def verify():
    """Section 6: 1,000 runs on the untouched Verilog, and 40 runs from their very beginning."""
    rng = np.random.default_rng(507)
    for e in ("full", "half"):
        t = json.loads((RAW / f"settings_with_{e}.json").read_text())["tg"]; t["margin"] = int(t["margin"])
        pick, _ = draw(e); b = fb.boards(e, "score"); r = ft.Runs(fb.load(e, "score"), b, pick=pick)
        first, last = write_runs(e, r, pick, b, t)
        some = np.sort(rng.choice(len(first), 500, replace=False)); np.save(RAW / f"rtl_{e}.npy", some)
        write_runs(f"rtl_{e}", r, pick, b, t, some); play(f"rtl_{e}"); play(f"rtl_{e}", "farm_rtl")
        cut = np.nonzero((first > 0) & (last * DT <= FULL_PLAY))[0]
        some = np.sort(rng.choice(cut, 20, replace=False)); np.save(RAW / f"whole_{e}.npy", some)
        write_runs(f"whole_{e}", r, pick, b, t, some, whole=True); play(f"whole_{e}")


if __name__ == "__main__":
    main()

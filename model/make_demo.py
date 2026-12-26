"""Builds demo/thermaguard_demo.html: one file that works by itself, with the numbers of the final comparison in it.

    python3 make_demo.py

Boards: the circuit of final_bench.py. Settings and scores: read from results/final_table.csv and results/growing_table.csv.
"""
import csv
import json
import re
import numpy as np
import final_bench as fb
import step3_cases as sc

ROOT = fb.cf.ROOT
# Every error at the end that makes a real board hotter than ThermaGuard believes (or cooler)
HOT = dict(r_jc=1.2, c_jc=.8, r_cs=1.0, r_sa=1.1, c_sink=.8, p_gain=.98, p_offset=-1.0, sens_err=-3.0, r_place=.2)
COOL = dict(r_jc=.8, c_jc=1.2, r_cs=.5, r_sa=.7, c_sink=1.2, p_gain=1.02, p_offset=1.0, sens_err=3.0, r_place=0.0)
BOARDS = {"average": {}, "hot": HOT, "cool": COOL}
COLUMNS = {"alarm": "Outside alarm", "guard": "ThermaGuard", "fixed": "Fixed limit", "delayed": "Delayed limit", "both": "Delayed + alarm"}


def board(change):
    return {k: np.array([change.get(k, v)], float) for k, v in sc.BELIEF.items()}


def numbers(change):
    """One board, as the page needs it."""
    b = fb.Bench(board(change)); one = lambda v: [float(x) for x in np.ravel(v)]
    s, g = b.b["sens_err"][0], b.g
    unit = np.r_[np.ones(6), g]; shift = np.r_[np.zeros(6), s * g]             # cold start: everything at the air's temperature
    return dict(lam=one(b.lam), J=one(b.C[0, 0]), S=one(b.C[0, 1]), E=one(b.C[0, 2]), Zw=one(b.Z[0, :, 0]), Za=one(b.Z[0, :, 1]), Z1=one(b.Z[0, :, 2]),
                ca=one(b.Vi[0] @ unit), c1=one(b.Vi[0] @ shift), gain=float(b.b["p_gain"][0]), offset=float(b.b["p_offset"][0]), error=float(s))


def table(name, errors, row):
    with open(ROOT / "results" / name, newline="") as f:
        for r in csv.DictReader(f):
            if r["errors"] == errors and r["row"] == row and r.get("settings", "with") == "with":
                return {k: r[v] for k, v in COLUMNS.items()}
    raise SystemExit(f"{row} is not in {name}")


def settings(errors):
    """The text of the final table, like "21.50 W for 0.1 ms, reset, or 101.5 C" -> numbers"""
    t = table("final_table.csv", errors, "setting")
    num = lambda pattern, text: [float(x) for x in re.match(pattern, text).groups()]
    w, d = num(r"([\d.]+) W for ([\d.]+) ms, reset$", t["delayed"])
    bw, bd, bt = num(r"([\d.]+) W for ([\d.]+) ms, reset, or ([\d.]+) C$", t["both"])
    limit, margin = num(r"([\d.]+) C, margin (\d+)/8$", t["guard"])
    return dict(alarm=dict(temp=num(r"([\d.]+) C", t["alarm"])[0]), guard=dict(limit=limit, margin=int(margin)), fixed=dict(watts=num(r"([\d.]+) W$", t["fixed"])[0]),
                delayed=dict(watts=w, delay=round(d * 1e-3, 7)), both=dict(watts=bw, delay=round(bd * 1e-3, 7), temp=bt))


def data():
    score = {k: table("final_table.csv", "Full errors", r) for k, r in (("missed", "FAULTS MISSED"), ("false", "SAFE BURSTS SHUT DOWN"))}
    score["jumps"] = table("growing_table.csv", "full", "GROWING FAULTS MISSED")
    return dict(boards={k: numbers(v) for k, v in BOARDS.items()}, settings=dict(any=settings("Full errors"), exact=settings("Exact values")), score=score)


def main():
    page = (ROOT / "demo/template.html").read_text(); engine = (ROOT / "demo/engine.js").read_text()
    for mark, text in (("/*ENGINE*/", engine), ("/*DATA*/null", json.dumps(data(), separators=(",", ":")))):
        assert page.count(mark) == 1, mark
        page = page.replace(mark, text)
    out = ROOT / "demo/thermaguard_demo.html"; out.write_text(page)
    print(f"{out.relative_to(ROOT)}: {len(page) // 1024} KB")


if __name__ == "__main__":
    main()

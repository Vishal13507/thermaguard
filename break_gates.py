#!/usr/bin/env python3
"""Can the gate test fail? Swaps one gate at a time in a temporary COPY of the finished netlist (AND-NOT for
OR-NOT, XOR for XNOR) and runs the same comparison as run_gates.sh. The 16 gates are picked by a fixed seed.

    ./run_gates.sh && python3 break_gates.py          about five minutes on 4 cores

The real file is never changed. Writes results/gates_broken_on_purpose.txt.
"""
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NET, CELLS = (ROOT / "layout/gates.v").read_text(), ROOT / "layout/cells.v"
KNOWN = set(re.findall(r"^module (\w+)", CELLS.read_text(), re.M))
P = "sky130_fd_sc_hd__"
SWAP = {"nand2": "nor2", "nor2": "nand2", "xor2": "xnor2", "xnor2": "xor2"}
places = [m for m in re.finditer(P + r"(nand2|nor2|xor2|xnor2)(_\d) (\S+) \(.*?\);", NET, re.S) if f"{P}{SWAP[m[1]]}{m[2]}" in KNOWN]
picked = sorted(random.Random(2026).sample(places, 16), key=lambda m: m.start())
TESTS = [("13_around_a_tick", 10 ** 9), ("20_random", 10 ** 9),
         ("01_real_numbers", 10 ** 9)]           # 01: the long wait before switching on needs 1.6 s


def swapped(m):
    text = m[0].replace(m[1], SWAP[m[1]], 1)
    return {"xor2": text.replace(".X(", ".Y("), "xnor2": text.replace(".Y(", ".X(")}.get(m[1], text)    # XOR's output is called X


def run(m):
    name = f"{m[1]}{m[2]} {m[3]} becomes {SWAP[m[1]]}"
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "net.v").write_text(NET[:m.start()] + swapped(m) + NET[m.end():])
        subprocess.run(["yosys", "-q", "-p", f"read_verilog {CELLS} {tmp}/net.v; hierarchy -check -top tt_um_vishal13507_thermaguard; "
                        f"proc; flatten; opt_clean; write_verilog -noattr {tmp}/flat.v"], check=True, capture_output=True)
        subprocess.run(["python3", str(ROOT / "model/look_inside.py"), f"{tmp}/net.v", tmp], check=True, capture_output=True)
        subprocess.run(["verilator", "-DGATES", f"-I{tmp}", "--binary", "--timing", "-O3", "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Wno-TIMESCALEMOD",
                        "--top-module", "tb_tiny_tapeout", "-Mdir", f"{tmp}/v", "-o", "sim", f"{tmp}/flat.v",
                        *map(str, sorted((ROOT / "rtl").glob("*.v"))), str(ROOT / "tb/tb_tiny_tapeout.v")], check=True, capture_output=True)
        for test, clocks in TESTS:
            out = subprocess.run([f"{tmp}/v/sim", f"+test={test}", f"+clocks={min(clocks, 2 ** 31 - 1)}", "+stop"],
                                 capture_output=True, text=True, cwd=ROOT).stdout
            if "FAIL" in out:
                return f"caught  {name}  (test {test[:2]})"
            if "PASS" not in out:
                return f"BROKEN  {name}: no result"
    return f"MISSED  {name}"


with ThreadPoolExecutor(4) as pool:
    lines = list(pool.map(run, picked))
lines.append(f"{sum(x.startswith('caught') for x in lines)} of {len(picked)} swapped gates were caught")
print("\n".join(lines))
(ROOT / "results/gates_broken_on_purpose.txt").write_text("\n".join(lines) + "\n")
raise SystemExit(any(not x.startswith("caught") for x in lines[:-1]))

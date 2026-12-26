#!/usr/bin/env python3
"""Can the wrapper test fail? Puts one wiring bug at a time into a temporary COPY of src/project.v.

    ./run_tiny_tapeout.sh && python3 break_wrapper.py

The real file is never changed. About three minutes on 4 cores. Writes results/wrapper_broken_on_purpose.txt.
"""
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GOOD = (ROOT / "src/project.v").read_text()
SHORT = ["09_lengths", "16_resets"]
BUGS = [
    ("the reset is upside down", ".rst_n(rst_n)", ".rst_n(!rst_n)"),
    ("the reset is never given", ".rst_n(rst_n)", ".rst_n(1'b1)"),
    ("the clock is upside down", ".clk(clk)", ".clk(!clk)"),
    ("ena can hold the chip in reset", ".rst_n(rst_n)", ".rst_n(rst_n && ena)"),
    ("cs_n on the wrong pin", ".cs_n(ui_in[0])", ".cs_n(ui_in[2])"),
    ("mosi and sck are swapped", ".mosi(ui_in[1]), .sck(ui_in[3])", ".mosi(ui_in[3]), .sck(ui_in[1])"),
    ("mosi comes from a two-way pin", ".mosi(ui_in[1])", ".mosi(uio_in[1])"),
    ("cs_n is upside down", ".cs_n(ui_in[0])", ".cs_n(!ui_in[0])"),
    ("no_data and bad_frame are swapped", ".no_data(uo_out[2]), .bad_frame(uo_out[3])", ".no_data(uo_out[3]), .bad_frame(uo_out[2])"),
    ("clipped isn't connected", ".clipped(uo_out[4])", ".clipped()"),
    ("the two-way pins are outputs", "uio_oe      = 8'h00", "uio_oe      = 8'hFF"),
    ("one two-way output is 1", "uio_out     = 8'h00", "uio_out     = 8'h01"),
    ("an unused output is 1", "3'b000", "3'b100"),
    ("drive_on and too_hot are swapped", ".drive_on(uo_out[0]), .too_hot(uo_out[1])", ".drive_on(uo_out[1]), .too_hot(uo_out[0])"),
    ("drive_on isn't connected", ".drive_on(uo_out[0])", ".drive_on()"),
]


def run(bug):
    name, old, new = bug
    assert GOOD.count(old) == 1, name
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "project.v").write_text(GOOD.replace(old, new))
        subprocess.run(["iverilog", "-g2005", "-o", f"{tmp}/sim", f"{tmp}/project.v", *map(str, sorted((ROOT / "rtl").glob("*.v"))),
                        str(ROOT / "tb/tb_tiny_tapeout.v")], check=True, capture_output=True)
        for test in SHORT + ["01_real_numbers"]:            # 01 is the only one in which drive_on goes to 1
            out = subprocess.run(["vvp", "-n", f"{tmp}/sim", f"+test={test}", "+stop"], capture_output=True, text=True, cwd=ROOT).stdout
            if "FAIL" in out:
                return f"caught  {name}  (test {test[:2]})"
    return f"MISSED  {name}"


with ThreadPoolExecutor(4) as pool:
    lines = list(pool.map(run, BUGS))
lines.append(f"{sum(x.startswith('caught') for x in lines)} of {len(BUGS)} wiring bugs were caught")
print("\n".join(lines))
(ROOT / "results/wrapper_broken_on_purpose.txt").write_text("\n".join(lines) + "\n")
raise SystemExit(any(x.startswith("MISSED") for x in lines))

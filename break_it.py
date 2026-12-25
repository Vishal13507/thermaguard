#!/usr/bin/env python3
"""Can the tests fail? Puts one bug at a time into a temporary COPY of the Verilog
(or of the test files) and runs all tests on it. Every bug must be caught.

    ./run_tests.sh && python3 break_it.py

The real files are never changed. Under a minute on 4 cores. Writes results/verilog_broken_on_purpose.txt.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RTL = (ROOT / "rtl/thermal_filter.v").read_text()

# Some reset bugs would show at power-up, before the reset tests get their turn. With this line
# the power-up is fine, so only a reset in the middle of a run can find them.
START = "initial begin step = IDLE; n = 0; first = 1; t_junction = 0; out_valid = 0; clipped = 0; end"

BUGS = [  # what is broken, original text, broken text, and sometimes a line to add
    ("R of section 4 is one count too small", "r_code = 16'd55867", "r_code = 16'd55866"),
    ("speed of section 3 is one count too big", "m_code = 16'd64110", "m_code = 16'd64111"),
    ("g of section 3 has the wrong sign", "g_code = -16'sd1548", "g_code =  16'sd1548"),
    ("section 4 rounds down instead of to nearest", "(product + (52'sd1 <<< 26)) >>> 27", "product >>> 27"),
    ("output rounds down instead of to nearest", "(sum + (34'sd1 <<< 15)) >>> 16", "sum >>> 16"),
    ("section 4 shifts without keeping the sign", "(product + (52'sd1 <<< 26)) >>> 27", "(product + (52'sd1 <<< 26)) >> 27"),
    ("states are 2 bits too narrow and wrap around", "state[n] <= new_value;", "state[n] <= {{2{new_value[31]}}, new_value[31:0]};"),
    ("sum is 1 bit too narrow and wraps around", "sum      <= sum + new_value;", "sum      <= {long_sum[32], long_sum[32:0]};",
     "wire signed [33:0] long_sum = sum + new_value;"),
    ("output wraps around instead of stopping at the top", "too_big ? 16'sd32767 : rounded[15:0]", "rounded[15:0]"),
    ("clipped ignores the power input", " || (power_q == 16'hFFFF)", ""),
    ("clipped ignores the heatsink input", " || (sink_q == 13'sh0FFF)", ""),
    ("heatsink input has only 12 bits, as in version 1", "sink_q  <= t_sink;", "sink_q  <= {t_sink[11], t_sink[11:0]};"),
    ("heatsink reading isn't kept during the calculation", "{{22{sink_q[12]}}, sink_q}", "{{22{t_sink[12]}}, t_sink}"),
    ("old section values survive a reset", "first      <= 1'b1;", "first      <= first;", START),
    ("reset doesn't stop a running calculation", "            step       <= IDLE;\n            n          <= 2'd0;\n", "", START),
    ("reset leaves the old output standing", "            t_junction <= 16'sd0;\n", "", START),
    ("a second sample overwrites the first", "                SINK: begin", "                SINK: begin if (sample_valid) power_q <= power_w;"),
    ("sum isn't cleared before a new sample", "                        sum     <= 34'sd0;\n", ""),
    ("out_valid stays high", "            out_valid <= 1'b0;               // high for one clock only\n", ""),
    ("result comes one clock late", "step     <= (n == 2'd3) ? FINISH : POWER;", "step     <= (n == 2'd3) ? 3'd5 : POWER;"),
]
LATE = ("                default: begin               // FINISH", "                3'd5: step <= FINISH;\n                default: begin")


def run(a):
    title, rtl, vectors = a
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "f.v").write_text(rtl)
        c = subprocess.run(["iverilog", "-g2005", "-o", d / "tb", d / "f.v", ROOT / "tb/tb_thermal_filter.v"], capture_output=True, text=True)
        if c.returncode:
            return title, "DID NOT COMPILE", c.stderr[:200]
        out = subprocess.run(["vvp", "-n", d / "tb", f"+vectors={vectors}", "+stop"], capture_output=True, text=True).stdout
    fail = re.search(r"^FAIL\s+(\d+)\s+(.*?)\s{2,}.*?(\d+) wrong", out, re.M)
    if "RESULT: ALL TESTS PASSED" in out:
        return title, "NOT CAUGHT", ""
    return title, "caught", f"test {fail[1]}: {fail[2]}" if fail else out[-200:]


def main():
    good = ROOT / "build/vectors"
    jobs = []
    for title, a, b, *extra in BUGS:
        assert RTL.count(a) >= 1, f"text not found: {title}"
        t = RTL.replace(a, b, 1)
        if "one clock late" in title:
            assert LATE[0] in t
            t = t.replace(*LATE)
        assert t != RTL
        for line in extra:
            t = t.replace("\nendmodule", f"\n    {line}\nendmodule") if "initial" in line else \
                t.replace("    // ----------------------------------- round the sum", f"    {line}\n    // ----------------------------------- round the sum")
            assert line in t
        jobs.append((title, t, good))
    tmp = Path(tempfile.mkdtemp())
    for name in ("one", "empty", "short"):
        shutil.copytree(good, tmp / name)
    f = tmp / "one/08_realistic.txt"; q = f.read_text().split("\n")
    w = q[40000].split(); w[4] = str(int(w[4]) + 1); q[40000] = " ".join(w); f.write_text("\n".join(q))
    (tmp / "empty/07_random.txt").write_text("0\n")
    f = tmp / "short/02_steps.txt"; f.write_text("\n".join(f.read_text().split("\n")[:-500]) + "\n")
    jobs += [("test file: one expected value of 52,478 is off by 1/64 C", RTL, tmp / "one"),
             ("test file: random test is empty", RTL, tmp / "empty"),
             ("test file: the last 500 samples are missing", RTL, tmp / "short")]
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(run, jobs))
    shutil.rmtree(tmp)
    lines = ["$ python3 break_it.py", "", f"{'What was broken on purpose':<58}{'Result':<12}First test that failed", ""]
    lines += [f"{t:<58}{r:<12}{w}" for t, r, w in res]
    ok = sum(r == "caught" for _, r, _ in res)
    lines += ["", f"RESULT: {ok} of {len(res)} caught"]
    print("\n".join(lines))
    (ROOT / "results/verilog_broken_on_purpose.txt").write_text("\n".join(lines) + "\n")
    sys.exit(ok != len(res))


if __name__ == "__main__":
    main()

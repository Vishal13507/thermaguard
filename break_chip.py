#!/usr/bin/env python3
"""Can the chip tests fail? Puts one bug at a time into a temporary COPY of the Verilog and runs
the test that is meant to find it. If that one misses it, all other fast tests get a try.

    ./run_chip_tests.sh && python3 break_chip.py

The real files are never changed. About a minute on 4 cores. Writes results/chip_broken_on_purpose.txt.
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = {n: (ROOT / f"rtl/{n}.v").read_text() for n in ("thermaguard", "serial_in", "shutdown", "thermal_filter")}
TESTS = sorted(p.name for p in (ROOT / "build/chip").iterdir() if p.is_dir() and not p.name.startswith("01"))
S, D, T = "serial_in", "shutdown", "thermaguard"

BUGS = [  # what is broken, file, original text, broken text, test meant to find it
    ("messages that are too long count", S, "(count == 6'd48)", "(count >= 6'd48)", "09"),
    ("the number of bits isn't checked", S, "(count == 6'd48) && ", "", "09"),
    ("the check byte is ignored", S, " && (crc == 8'd0)", "", "10"),
    ("the first byte is ignored for readings", S, "(data[39:32] == READING)  && ", "", "11"),
    ("the bit counter isn't cleared between messages", S, "            count <= 6'd0;\n            crc   <= 8'd0;\n        end else if (new_bit)", "            crc   <= 8'd0;\n        end else if (new_bit)", "09"),
    ("the coldest reading is one count too low", S, "-16'sd880", "-16'sd881", "12"),
    ("the hottest reading is one count too high", S, "16'sd2400", "16'sd2401", "12"),
    ("the highest limit is one count too high", S, "16'sd11200", "16'sd11201", "12"),
    ("a restart temperature equal to the limit is accepted", S, "(b < limit)", "(b <= limit)", "07"),
    ("the limit is compared without its sign", S, "(limit <= T_MAX)", "(data[31:16] <= 16'd11200)", "12"),
    ("bad_frame never clears", S, "bad_frame <= !(reading_ok || settings_ok);", "bad_frame <= bad_frame || !(reading_ok || settings_ok);", "09"),
    ("bits are read when sck falls", S, "sck_s[1] && !sck_s[2]", "!sck_s[1] && sck_s[2]", "19"),
    ("off only above the limit, not at it", D, "t_junction >= limit", "t_junction > limit", "04"),
    ("on already at the restart temperature", D, "t_junction < restart", "t_junction <= restart", "04"),
    ("on again without looking at the restart temperature", D, "else if (t_junction < restart) begin", "else begin", "04"),
    ("clipped is ignored", D, " || clipped;", ";", "18"),
    ("the wait is one step too short", D, "WAIT_STEPS - 1", "WAIT_STEPS - 2", "03"),
    ("a hot estimate doesn't restart the wait", D, "                too_hot    <= 1'b1;\n                good_steps <= 14'd0;", "                too_hot    <= 1'b1;", "05"),
    ("missing readings don't switch off", D, "            drive_on   <= 1'b0;\n            good_steps <= 14'd0;\n        end else if (est_valid)", "            good_steps <= 14'd0;\n        end else if (est_valid)", "08"),
    ("missing readings don't restart the wait", D, "            drive_on   <= 1'b0;\n            good_steps <= 14'd0;\n        end else if (est_valid)", "            drive_on   <= 1'b0;\n        end else if (est_valid)", "08"),
    ("too_hot stays on after the restart", D, "                    too_hot  <= 1'b0;\n", "", "03"),
    ("the reset waits for the clock", D, "always @(posedge clk or negedge rst_n)", "always @(posedge clk)", "16"),
    ("default limit is 120.02 C", T, "16'sd7680", "16'sd7681", "17"),
    ("default restart temperature is 90.02 C", T, "16'sd5760", "16'sd5761", "17"),
    ("a reset doesn't bring the default settings back", T, "        if (!awake) begin\n            limit   <= LIMIT_0;\n            restart <= RESTART_0;\n        end else if", "        if", "17",
     "initial begin limit = LIMIT_0; restart = RESTART_0; end"),
    ("only the limit is changed, not the restart temperature", T, "            restart <= b;\n", "", "06"),
    ("a time step is one clock too long", T, "STEP_CLOCKS - 1)", "STEP_CLOCKS)", "02"),
    ("every message starts a time step", T, "tick = (clocks == STEP_CLOCKS - 1)", "tick = got_reading", "14"),
    ("two readings in a step: the last power wins", T, "if (!keep_power) power <= a;", "power <= a;", "13"),
    ("the higher power is kept forever", T, "fresh && !tick && (power > a)", "(power > a)", "03"),
    ("the higher power is kept across a tick", T, "fresh && !tick && (power > a)", "fresh && (power > a)", "13"),
    ("a reading on the same clock as a tick is lost", T, "            if (got_reading) begin ", "            if (got_reading && !tick) begin ", "13"),
    ("one missing reading is enough to switch off", T, "missing <= missing + 2'd1", "missing <= 2'd2", "08"),
    ("three missing readings are needed", T, "else if (missing != 2'd2) missing <= missing + 2'd1;", "else if (missing != 2'd3) missing <= missing + 2'd1;", "08", "", ("missing[1]", "(missing == 2'd3)"), ("missing <= 2'd2; ", "missing <= 2'd3; ")),
    ("old readings count as new ones", T, "                fresh <= 1'b0;\n                if (fresh)", "                if (fresh)", "08"),
    ("settings count as readings", T, "if (tick) begin", "if (got_settings) fresh <= 1'b1;\n            if (tick) begin", "08"),
    ("the filter starts before the first reading", T, "tick && any", "tick", "16"),
    ("the end of a reset isn't lined up with the clock", T, "wire awake = rst_s[1];", "wire awake = rst_n;", "17"),
]


def run(a):
    title, name, old, new, aim, *extra = a
    text = FILES[name]
    assert text.count(old) == 1, f"{title}: found {text.count(old)} times"
    text = text.replace(old, new)
    line = extra[0] if extra else ""
    for o, n in extra[1:]:
        assert text.count(o) >= 1, title
        text = text.replace(o, n)
    text = text.replace("\nendmodule", f"\n{line}\nendmodule")
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for n, t in FILES.items():
            (d / f"{n}.v").write_text(text if n == name else t)
        c = subprocess.run(["iverilog", "-g2005", "-o", d / "tb", *d.glob("*.v"), ROOT / "tb/tb_thermaguard.v"], capture_output=True, text=True)
        if c.returncode:
            return title, "DID NOT COMPILE", c.stderr[:200]
        for t in sorted(TESTS, key=lambda q: (not q.startswith(aim), q)):
            out = subprocess.run(["vvp", "-n", d / "tb", f"+test={t}", f"+dir={ROOT / 'build/chip'}", "+min_steps=1", "+stop"], capture_output=True, text=True).stdout
            if not re.search(r"^PASS", out, re.M):
                why = re.search(r"WRONG \((.*?)\)", out) or re.search(r"(WRONG.*)", out)
                return title, "caught", f"test {t}: {why[1] if why else 'no result'}" + ("" if t.startswith(aim) else f"   (test {aim} missed it)")
    return title, "NOT CAUGHT", ""


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(run, BUGS))
    lines = ["$ python3 break_chip.py", "", f"{'What was broken on purpose':<58}{'Result':<12}By which test", ""]
    lines += [f"{t:<58}{r:<12}{w}" for t, r, w in res]
    ok = sum(r == "caught" for _, r, _ in res)
    lines += ["", f"RESULT: {ok} of {len(res)} caught"]
    print("\n".join(lines))
    (ROOT / "results/chip_broken_on_purpose.txt").write_text("\n".join(lines) + "\n")
    sys.exit(ok != len(res))

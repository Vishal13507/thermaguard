#!/usr/bin/env python3
"""Can the chip tests fail? Puts one bug at a time into a temporary COPY of the Verilog and runs
the test that is meant to find it. If that one misses it, all others get a try.

    ./run_chip_tests.sh && python3 break_chip.py

The real files are never changed. About four minutes on 4 cores. Writes results/chip_broken_on_purpose.txt.
"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = {n: (ROOT / f"rtl/{n}.v").read_text() for n in ("thermaguard", "serial_in", "shutdown", "thermal_filter")}
TESTS = sorted(p.name for p in (ROOT / "build/chip").iterdir() if p.is_dir())
S, D, T = "serial_in", "shutdown", "thermaguard"

BUGS = [  # what is broken, file, original text, broken text, test meant to find it
    ("messages that are too long count", S, "(count == 6'd48)", "(count >= 6'd48)", "09"),
    ("the number of bits isn't checked", S, "(count == 6'd48) && ", "", "09"),
    ("the check byte is ignored", S, " && (crc == 8'd0)", "", "10"),
    ("the first byte is ignored for readings", S, "(data[39:32] == READING)  && ", "", "11"),
    ("the bit counter isn't cleared between messages", S, "            count <= 6'd0;\n            crc   <= 8'hFF;\n        end else if (new_bit)", "            crc   <= 8'hFF;\n        end else if (new_bit)", "09"),
    ("the coldest reading is one count too low", S, "-16'sd880", "-16'sd881", "12"),
    ("the hottest reading is one count too high", S, "16'sd2400", "16'sd2401", "12"),
    ("the highest limit is one count too high", S, "16'sd11200", "16'sd11201", "12"),
    ("a restart temperature equal to the limit is accepted", S, "(restart < limit)", "(restart <= limit)", "07"),
    ("the limit is compared without its sign", S, "(limit <= T_MAX)", "(data[31:16] <= 16'd11200)", "12"),
    ("bad_frame never clears", S, "bad_frame <= !(reading_ok || settings_ok);", "bad_frame <= bad_frame || !(reading_ok || settings_ok);", "09"),
    ("bits are read when sck falls", S, "sck_s[1] && !sck_s[2]", "!sck_s[1] && sck_s[2]", "19"),
    ("off only above the limit, not at it", D, "cautious >= $signed", "cautious > $signed", "04"),
    ("on already at the restart temperature", D, "cautious <  $signed", "cautious <= $signed", "04"),
    ("on again without looking at the restart temperature", D, "else if (cool) begin", "else begin", "04"),
    ("clipped is ignored", D, " || clipped;\n", ";\n", "18"),
    ("the wait is one step too short", D, "WAIT_STEPS - 1", "WAIT_STEPS - 2", "03"),
    ("a hot estimate doesn't restart the wait", D, "                if (drive_on) too_hot <= 1'b1;\n                good_steps <= 14'd0;", "                if (drive_on) too_hot <= 1'b1;", "05"),
    ("missing readings don't switch off", D, "            drive_on   <= 1'b0;\n            good_steps <= 14'd0;             // too_hot stays", "            good_steps <= 14'd0;             // too_hot stays", "08"),
    ("missing readings don't restart the wait", D, "            good_steps <= 14'd0;             // too_hot stays", "            // too_hot stays", "08"),
    ("too_hot stays on after the restart", D, "                    too_hot  <= 1'b0;\n", "", "03"),
    ("the reset waits for the clock", D, "always @(posedge clk or negedge rst_n)", "always @(posedge clk)", "16"),
    ("default limit is 141.52 C", T, "16'sd9056", "16'sd9057", "17"),
    ("default restart temperature is 90.25 C", T, "12'sd360", "12'sd361", "17"),
    ("a reset doesn't bring the default settings back", T, "        if (!awake) begin\n            limit   <= LIMIT_0;\n            restart <= RESTART_0;\n            margin  <= MARGIN_0;\n        end else if", "        if", "17",
     "initial begin limit = LIMIT_0; restart = RESTART_0; margin = MARGIN_0; end"),
    ("only the limit is changed, not the restart temperature", T, "            restart <= b[11:0];\n", "", "06"),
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
    # ---- the margin on the rise, and the fixes after the review
    ("the margin is never added", D, "+ $signed({2'b00, extra})", "", "26"),
    ("the default margin is 4/8", T, "4'd5", "4'd4", "17"),
    ("the default margin is 6/8", T, "4'd5", "4'd6", "17"),
    ("the margin setting is ignored", T, "            margin  <= b[15:12];\n", "", "26"),
    ("the rise may count below 0", D, "difference[16] ? 16'd0 : difference[15:0];", "difference[15:0];", "26"),
    ("the heatsink reading is taken 4 times too small", D, "$signed({sink, 2'b00})", "sink", "26"),
    ("the margin sum is 1 bit too narrow", D, "wire        [19:0] extra ", "wire        [15:0] extra ", "26"),
    ("the restart ignores the margin", D, "cool =  cautious <", "cool =  $signed({t_junction, 3'b000}) <", "26"),
    ("too_hot is set although the MOSFET was off already", D, "if (drive_on) too_hot <= 1'b1;", "too_hot <= 1'b1;", "28"),
    ("clipped waits for the clock in a reset", T, "clipped_inside && awake", "clipped_inside", "28"),
    ("the old first bytes: 0x01 and 0x02", S, "READING = 8'hCA, SETTINGS = 8'hF4", "READING = 8'h01, SETTINGS = 8'h02", "02"),
    ("the check starts at 0 again", S, "            crc   <= 8'hFF;\n        end else if (new_bit)", "            crc   <= 8'h00;\n        end else if (new_bit)", "02"),
    # ---- the reviewer's own bugs. The first three passed every test before the review
    ("R: default time step is 100 clocks, not 1,000", T, "STEP_CLOCKS = 1000", "STEP_CLOCKS = 100", "01"),
    ("R: default wait is 1 step, not 16,384", T, "WAIT_STEPS  = 16384", "WAIT_STEPS  = 1", "01"),
    ("R: bit counter wraps instead of stopping at 49", S, "if (count < 6'd49) count", "count", "09"),
    ("R: temperature isn't updated when the higher power is kept", T, "                sink  <= b[12:0];", "                if (!keep_power) sink <= b[12:0];", "13"),
    ("R: too_hot is also set when readings are missing", D, "            good_steps <= 14'd0;             // too_hot stays", "            too_hot <= 1'b1; good_steps <= 14'd0;   // too_hot stays", "08"),
    ("R: 'any' isn't cleared by a reset", T, "            any     <= 1'b0;\n", "", "02"),
    ("R: coldest allowed reading refused", S, "b >= COLDEST", "b > COLDEST", "12"),
    ("R: hottest allowed reading refused", S, "b <= HOTTEST", "b < HOTTEST", "12"),
    ("R: 175 C limit refused", S, "limit <= T_MAX", "limit < T_MAX", "12"),
    ("R: wait is one step too long", D, "WAIT_STEPS - 1", "WAIT_STEPS", "03"),
    ("R: no_data clears as soon as a reading arrives", T, "                fresh <= 1'b1;\n", "                fresh <= 1'b1; missing <= 2'd0;\n", "02"),
    ("R: settings ignored while the MOSFET is on", T, "end else if (got_settings) begin", "end else if (got_settings && !drive_on) begin", "06"),
    ("R: a new limit can only go up", T, "            limit   <= a;", "            if ($signed(a) > limit) limit <= a;", "06"),
    ("R: reset doesn't clear bad_frame", S, "if (!rst_n)     bad_frame <= 1'b0;\n        else if", "if", "02"),
    ("R: one flip-flop less on sck", S, "sck_s[1] && !sck_s[2]", "sck_s[0] && !sck_s[1]", "19"),
    ("R: check byte of settings ignored", S, "wire settings_ok = whole", "wire settings_ok = (count == 6'd48)", "10"),
    ("R: heatsink range check looks at 13 bits only", S, "(b >= COLDEST) && (b <= HOTTEST)", "($signed(b[12:0]) >= COLDEST) && ($signed(b[12:0]) <= HOTTEST)", "12"),
    ("R: reset ends one clock earlier", T, "wire awake = rst_s[1];", "wire awake = rst_s[0];", "02"),
    ("R: clipped only counts while on", D, "|| clipped;\n", "|| (clipped && drive_on);\n", "18"),
    ("R: good-step counter is 13 bits", D, "reg [13:0] good_steps;", "reg [12:0] good_steps;", "01"),
    ("R: step counter is cleared by an early reading", T, "else        clocks <= tick ?", "else        clocks <= (tick || (got_reading && clocks < 10'd5)) ?", "13"),
    ("R: filter, R of the slowest section 1 count low", "thermal_filter", "16'd55867", "16'd55866", "02"),
    ("R: filter, clipped not set by power at its top", "thermal_filter", "|| (power_q == 16'hFFFF) ", "", "18"),
    # ---- the second review. Both passed every test before it
    ("R2: the rise uses the reading that the filter used", T, ".sink(sink), .limit", ".sink(sink_old), .limit", "32",
     "reg signed [12:0] sink_old; always @(posedge clk) if (tick) sink_old <= sink;"),
    ("R2: the rise loses its lowest bit", D, "margin * rise;", "margin * {rise[15:1], 1'b0};", "32"),
]
# One of the reviewer's 24 is left out: "a reset doesn't clear the count of good steps" changes nothing at the pins,
# because no_data clears it too.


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
        for binary, flags in (("tb", ()), ("tb01", ("-DAS_BUILT",))):    # test 1 uses the chip exactly as it gets built
            c = subprocess.run(["iverilog", "-g2005", *flags, "-o", d / binary, *d.glob("*.v"), ROOT / "tb/tb_thermaguard.v"], capture_output=True, text=True)
            if c.returncode:
                return title, "DID NOT COMPILE", c.stderr[:200]
        for t in sorted(TESTS, key=lambda q: (not q.startswith(aim), q.startswith("01"), q)):
            out = subprocess.run(["vvp", "-n", d / ("tb01" if t.startswith("01") else "tb"), f"+test={t}", f"+dir={ROOT / 'build/chip'}", "+min_steps=1", "+stop"], capture_output=True, text=True).stdout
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

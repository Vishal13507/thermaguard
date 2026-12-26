"""Turns the real Verilog into a C function that works out 512 chips side by side.

Yosys rewrites rtl/*.v as flip-flops and logic functions of up to 3 inputs. This file writes each of
those as one processor instruction on 512 bits (AVX-512), one bit per chip. Nothing of the design is
written by hand here. final_compare.py checks the result against the untouched Verilog in Verilator.

    python3 make_farm.py OUT_DIR [STEP_CLOCKS WAIT_STEPS]
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL = [ROOT / f"rtl/{n}.v" for n in ("thermaguard", "serial_in", "shutdown", "thermal_filter")]


def main(out, step=300, wait=8):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    script = (f"read_verilog {' '.join(map(str, RTL))}; chparam -set STEP_CLOCKS {step} -set WAIT_STEPS {wait} thermaguard; "
              "synth -top thermaguard -flatten; dfflegalize -cell $_DFF_P_ x -cell $_DFF_PN0_ x -cell $_DFF_PN1_ x; opt_clean; "
              f"abc -lut 3; opt_clean; check -assert; write_json {out}/chip.json")
    subprocess.run(["yosys", "-q", "-p", script], check=True)
    top = json.loads((out / "chip.json").read_text())["modules"]["thermaguard"]
    ports = {n: p["bits"][0] for n, p in top["ports"].items()}
    name = {ports[n]: f"i_{n}" for n in ("rst_n", "cs_n", "sck", "mosi")}
    luts, ffs = {}, []
    for c in top["cells"].values():
        t, q = c["type"], c["connections"]
        if t == "$lut":
            luts[q["Y"][0]] = (int(c["parameters"]["LUT"], 2), q["A"])
        elif t in ("$_DFF_P_", "$_DFF_PN0_", "$_DFF_PN1_"):
            assert q["C"][0] == ports["clk"]
            name[q["Q"][0]] = f"s[{len(ffs)}]"; ffs.append((t, q["D"][0], q.get("R", [None])[0]))
        else:
            raise SystemExit(f"unexpected cell {t}")
    named = {}                                                   # flip-flop -> its name in the Verilog
    for n, w in top["netnames"].items():
        for b in w["bits"]: named.setdefault(b, []).append(n)
    quiet = [k for k, c in enumerate(c for c in top["cells"].values() if c["type"] != "$lut")
             if any(n.startswith("serial.") or n == "clocks" for n in named.get(c["connections"]["Q"][0], []))]
    code, done = [], {}

    def wire(b):
        """C name of a net. Writes the logic in front of it first."""
        if b in ("0", "1", "x"): return "ONE" if b == "1" else "ZERO"
        if b in name: return name[b]
        if b in done: return done[b]
        stack = [b]
        while stack:
            n = stack[-1]
            if n in done: stack.pop(); continue
            lut, ins = luts[n]
            miss = [i for i in ins if i not in name and i not in done and i not in ("0", "1", "x")]
            if miss: stack += miss; continue
            k = 2 ** len(ins); full = sum((lut >> (j % k) & 1) << j for j in range(8))
            a = [wire(i) for i in ins] + ["ZERO"] * (3 - len(ins))
            code.append(f"  const __m512i w{n} = _mm512_ternarylogic_epi64({a[2]}, {a[1]}, {a[0]}, {full});")
            done[n] = f"w{n}"; stack.pop()
        return done[b]

    def next_value(i):
        t, d, r = ffs[i]; v = wire(d)
        if t != "$_DFF_P_":                                     # reset is active low and wins at once
            v = f"_mm512_and_si512({v}, {wire(r)})" if t == "$_DFF_PN0_" else f"_mm512_ternarylogic_epi64({v}, {wire(r)}, ZERO, 0xF3)"
        return f"  const __m512i n{i} = {v};"

    # Between a tick's work and the next message only the serial input and the clock counter move. chip_clock_quiet
    # works out just those. chip_farm.cpp compares it with the full version again and again while it runs.
    some = [next_value(i) for i in quiet]
    small = code + some + [f"  s[{i}] = n{i};" for i in quiet]; few = len(code)
    code = []; done.clear()
    nxt = [next_value(i) for i in range(len(ffs))]
    logic = len(code)
    pins = ("drive_on", "too_hot", "no_data", "bad_frame", "clipped")
    outs = {p: wire(ports[p]) for p in pins}
    clock = code[:logic] + nxt + [f"  s[{i}] = n{i};" for i in range(len(ffs))]
    head = "  const __m512i ZERO = _mm512_setzero_si512(), ONE = _mm512_set1_epi64(-1); (void)ZERO; (void)ONE;\n"
    args = "__m512i *s, __m512i i_rst_n, __m512i i_cs_n, __m512i i_sck, __m512i i_mosi"
    show = "\n".join(f"// s[{i}] {t} {sorted(named.get(c['connections']['Q'][0], ['?']))[0]}" for i, (t, c) in enumerate((c["type"], c) for c in top["cells"].values() if c["type"] != "$lut"))
    text = (show + "\n// Written by make_farm.py. Don't edit.\n#include <immintrin.h>\n"
            f"enum {{ FLIPFLOPS = {len(ffs)}, STEP_CLOCKS = {step} }};\n"
            f"static __attribute__((noinline)) void chip_clock({args}) {{\n{head}" + "\n".join(clock) + "\n}\n"
            f"static __attribute__((noinline)) void chip_clock_quiet({args}) {{\n{head}" + "\n".join(small) + "\n}\n"
            f"static __attribute__((noinline)) void chip_pins(__m512i *s, __m512i *p) {{\n{head}  __m512i i_rst_n = ONE, i_cs_n = ONE, i_sck = ZERO, i_mosi = ZERO; (void)i_rst_n; (void)i_cs_n; (void)i_sck; (void)i_mosi;\n"
            + "\n".join(code) + "\n" + "\n".join(f"  p[{k}] = {outs[p]};" for k, p in enumerate(pins)) + "\n}\n")
    (out / "chip.h").write_text(text)
    print(f"{len(luts)} logic functions, {len(ffs)} flip-flops. In quiet clocks {few} and {len(quiet)}")


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:4]))

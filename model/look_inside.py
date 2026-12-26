"""Writes inside.vh for tb/tb_tiny_tapeout.v: joins the chip's memory bits that the finished gates still have by name.

    python3 model/look_inside.py netlist.v folder

The pins show little of what goes on inside. With this the testbench can also compare the memory of the gates
with the memory of the Verilog, bit by bit, on every clock.
"""
import re
import sys

MEMORY = {                                  # name: bits. All in all 507
    "limit": 16, "restart": 12, "margin": 4, "clocks": 10, "any": 1, "fresh": 1, "missing": 2, "a": 16, "b": 16,
    "serial.cs_s": 3, "serial.sck_s": 3, "serial.mosi_s": 2, "serial.count": 6, "serial.crc": 8, "serial.data": 40,
    "decide.limit": 16, "decide.restart": 12, "decide.margin": 4, "decide.sink": 13, "decide.t_junction": 16,
    "decide.good_steps": 14, "decide.drive_on": 1, "decide.too_hot": 1,
    "filter.first": 1, "filter.n": 2, "filter.power_w": 16, "filter.power_q": 16, "filter.sink_q": 13, "filter.sum": 34,
    "filter.from_power": 34, "filter.from_sink": 34, **{f"filter.state[{k}]": 34 for k in range(4)}}

text = open(sys.argv[1]).read()
names = set(re.findall(r"wire \\chip\.(\S+) ;", text))
found = [n for name, bits in MEMORY.items() for n in ([name] if bits == 1 else [f"{name}[{k}]" for k in range(bits)]) if n in names]
if len(found) < 350:
    sys.exit(f"only {len(found)} bits of the memory still have their name")
gates, rtl = ",\n    ".join(rf"wrapped.\chip.{n} " for n in found), ",\n    ".join(f"alone.{n}" for n in found)
open(f"{sys.argv[2]}/inside.vh", "w").write(f"wire [{len(found) - 1}:0] in_gates = {{{gates}}},\n    in_rtl = {{{rtl}}};\n")
print(f"{len(found)} bits inside are compared as well")

# SPEC: thermal filter

> "Step 1, 2, 3" on this page are old names: the model, the first comparison, and the four-method comparison with the thermal filter.

The first Verilog block of ThermaGuard. It turns power and heatsink readings into an estimated junction temperature. It does **not** decide when to shut down. That is the job of the shutdown logic, which has its own page: [SPEC_CHIP.md](SPEC_CHIP.md).

**Status:** version 2, for the heatsink input. Written and tested in Python before the Verilog. The Verilog is now built (`rtl/thermal_filter.v`) and passes every test in section 9. Section 10 lists what changed from version 1.

| Key number | Value |
|---|---|
| Time step | 100 µs |
| Stored state | 4 numbers of 34 bits |
| Largest allowed error against the reference | **0.5 °C** (not changed) |
| Largest error in the Python tests | 0.039 °C |
| Largest error of the Verilog | **0.042 °C** |
| Worst case added up on paper | 0.088 °C |

## 1. What it calculates

The heat path from the junction down to the heatsink (MOSFET + grease) is split into **four independent sections**. Each one slides toward a target, like a capacitor charging:

> new value = old value + k × (target − old value)
>
> target = R × power + g × heatsink temperature

The output is the sum of all four.

| Section | Time constant | R (°C/W) | g | R code | g code | m code | shift |
|---|---|---|---|---|---|---|---|
| 1 | 0.534 ms | 0.069183 | −0.000014 | 4534 | 0 | 44736 | 2 |
| 2 | 1.83 ms | 0.133421 | 0.000595 | 8744 | 10 | 55716 | 4 |
| 3 | 26.1 ms | 0.445764 | −0.094459 | 29214 | −1548 | 64110 | 8 |
| 4 | 330 ms | 0.852469 | 1.093878 | 55867 | 17922 | 40703 | 11 |

- R = R code ÷ 2¹⁶ and g = g code ÷ 2¹⁴
- k = m code ÷ 2^(16 + shift), which equals 1 − e^(−100 µs ÷ time constant)
- The four g codes add up to exactly 16384, which is 1. So with no power, the output settles at the heatsink temperature.
- The codes are constants inside the block. They fit the IRFZ44 with 0.50 °C/W of grease only.

**What does g do?** When the heatsink warms, the junction follows about 0.4 s later. Step 2's first try ignored that and added the heatsink reading straight to the output. The four g values put the delay in, and that is exact, not an approximation. A negative g looks odd, but only the sum means something: a single section is not a real place in the MOSFET.

## 2. Inputs and outputs

"Fraction bits" says how finely a number is stored: 6 fraction bits means steps of 1/64.

| Signal | Direction | Bits | Format | Range and step | Why |
|---|---|---|---|---|---|
| `clk` | in | 1 | | 10 MHz (choice) | 1,000 clocks per time step, so one multiplier can be shared |
| `rst_n` | in | 1 | active low, read on the clock edge | | Everything changes only on `clk` |
| `sample_valid` | in | 1 | high for one clock | every 100 µs | Marks a new pair of readings |
| `power_w` | in | 16 | unsigned, 6 fraction bits | 0 to 1023.98 W, 1/64 W | Over three times the largest tested fault (300 W) |
| `t_sink` | in | 13 | signed, 4 fraction bits | −256 to 255.94 °C, 1/16 °C | See below |
| `t_junction` | out | 16 | signed, 6 fraction bits | −512 to 511.98 °C, 1/64 °C | Well past 175 °C both ways |
| `out_valid` | out | 1 | high for one clock | | `t_junction` is new |
| `clipped` | out | 1 | updated with `out_valid` | | An input was at its highest code, or the output hit its top. The estimate may be too low |

**Why 13 bits for the heatsink?** Version 1 had 12 bits, which stop at 127.94 °C. In a slow 25 W fault the heatsink is near 137 °C when the junction reaches 175 °C. With 12 bits the filter would never see that fault coming.

- `power_w` must be the **average** power over the last 100 µs. Negative readings must be sent as 0.
- `t_sink` is the newest sensor reading. A slower sensor just repeats its last value.

## 3. Inside

| Number | Bits | Format | Why this size |
|---|---|---|---|
| R code | 16 | unsigned, 16 fraction bits | 14 fraction bits also pass (0.033 °C). 10 gives 0.38 °C, 8 fails |
| g code | 16 | signed, 14 fraction bits | Same multiplier input as R |
| m code | 16 | unsigned | 12 also pass |
| State | 34 | signed: 1 sign, 11 whole, 22 fraction | See below |
| Target − state | 35 | signed | One bit more than the state |
| Product with m | 52 | signed | 35 + 17 |

**Whole bits: overflow can't happen.** Take 1024 W and a heatsink reading of 256 °C, the largest the inputs can say. The four sections then reach at most 71, 137, 481 and 1153 °C, and 1841 °C together. 11 whole bits hold 2048. So the state and the sum need no overflow logic. Only the output is limited.

**Fraction bits.** R × power has 16 + 6 = 22 fraction bits, so it fits the state with no rounding at all. 14 bits would also pass (0.12 °C) and 12 bits come close to the limit (0.44 °C).

**Rounding:** add half of the last kept bit, then shift right, keeping the sign. Use it for the state update and for the output. The output stops at 511.98 °C and never wraps around.

## 4. Why 100 µs

| Time step | Rise between readings near 167 °C, 200 W | Same at 500 W |
|---|---|---|
| **100 µs** | 0.27 °C | 3.6 °C |
| 1 ms | about 2.7 °C | about 36 °C |

- 1 ms is too slow for big faults.
- 100 µs also leaves room for one voltage and one current conversion of 50 µs each, the fastest setting of a real power monitor, the [TI INA228](https://www.ti.com/lit/gpn/ina228). That part is an example, not a chosen part.
- The filter stays stable at any time step, because k is calculated exactly.

## 5. Timing and reset

| Item | Rule |
|---|---|
| Delay from `sample_valid` to `out_valid` | Always 13 clocks (1.3 µs): 3 for each section, 1 for the output |
| New sample before the last one is finished | Not allowed. The block ignores it |
| No new samples | Everything holds. Noticing missing readings is the job of the rest of the chip ([SPEC_CHIP.md](SPEC_CHIP.md), section 4) |
| Reset | `t_junction`, `out_valid` and `clipped` go to 0. A calculation that was running is dropped. All registers inside go to 0 as well |
| First sample after reset | Every section starts at g × `t_sink`, so the junction is taken to be as warm as the heatsink |

**After a reset the filter reads low for a moment.** It doesn't know how much power there was before. At 10 W it starts 15 °C low and is within 1 °C after about 0.7 s. Version 1 was up to 42 °C low and needed minutes.

## 6. Why the error limit is 0.5 °C

It is small enough not to change shutdown decisions. The numbers are from the four-method comparison in EARLIER_COMPARISONS.md, `results/four_half_degree.csv` and `results/four_fault_powers_exact.csv`.

| If the estimate is 0.5 °C off | Effect |
|---|---|
| 100 W fault, exact values | About 2 ms earlier or later, with 23 ms to spare |
| 40 W fault, exact values | About 0.7 s earlier or later, with 7 s to spare |
| Exact values | 0 of 51 decisions change |
| Half or full errors | At most 143 of 51,000 decisions change (0.3%) |

Unknowns such as the grease joint shift the estimate by far more, so a tighter limit would add bits without protecting the MOSFET better.

## 7. What it is compared with

**The reference** is step 1's circuit, in normal floating-point numbers, from the junction down to a heatsink whose temperature is the reading. Same 100 µs steps, inputs not rounded. It lives in `filter_heatsink.py` as `circuit()` and doesn't use the four sections.

**The sensor's own delay and error are not in this 0.5 °C.** The filter can't know them. They belong to the comparison of the four methods, where they are included.

The error has two sources, measured apart:

| Source | Largest error |
|---|---|
| **The maths:** four sections in floating point against the reference | 0.000000001 °C |
| **The rounding:** whole numbers against the reference | 0.039 °C |
| *For comparison: step 2's shortcut, heatsink reading added with no delay* | *0.2 to 0.6 °C in ordinary cases, 8 °C with a fast-moving heatsink, 40 °C if the reading jumps by 40 °C* |

So step 2's 0.47 °C was not rounding. It came from the missing delay, and more bits would not have helped.

**Worst case on paper** for steady inputs of any size, if every rounding went wrong the same way:

| Part | °C |
|---|---|
| Power input | 0.012 |
| Heatsink input | 0.037 |
| R codes, at 1024 W | 0.016 |
| g codes, at 256 °C | 0.015 |
| States stop a little early | 0.0004 |
| Output | 0.008 |
| **Together** | **0.088** |

## 8. Python tests, done before the Verilog

| Test | Steps | Worst error |
|---|---|---|
| 100 W fault | 40,000 | 0.029 °C |
| 40 W fault, first 30 s | 300,000 | 0.038 °C |
| Eight single bursts | 282,310 | 0.038 °C |
| 100 W, 10 ms every 0.2 s | 200,000 | **0.039 °C** |
| 60 W, 0.1 s every 1 s | 200,000 | 0.038 °C |
| 1000 W and 500 W spikes | 110,060 | 0.033 °C |
| 300 W for 1 s, then off | 120,000 | 0.030 °C |
| Tiny change, 10 to 10.2 W | 150,000 | 0.033 °C |
| Slow 25 W fault, heatsink 120 to 140 °C | 300,000 | 0.020 °C |
| Random power, heatsink drifts 25 to 60 °C | 222,933 | 0.014 °C |
| Random power, heatsink swings 50 to 110 °C | 222,933 | 0.014 °C |
| Heatsink reading jumps from 20 to 60 °C | 50,000 | 0.038 °C |
| Very cold, −40 °C | 70,000 | 0.039 °C |

## 9. Verilog tests, listed before writing the Verilog

| Pass mark | Compare |
|---|---|
| **Identical, every sample, every output bit** | Verilog against `filter_heatsink.py` |
| At most 0.5 °C | Verilog output against the reference, while the true value is inside the output range |

| # | Test | Samples | What it could catch |
|---|---|---|---|
| 1 | Zero power, heatsink at 0 °C | at least 1,000 | Offsets, signs. Output must be exactly 0 |
| 2 | Steps: 10 to 100 W and back, heatsink 20 to 60 °C and back | at least 20,000 | Wrong constants or speed |
| 3 | Bursts: single and repeated, with a real sensor delay on the heatsink | at least 50,000 | Wrong adding up |
| 4 | Highest codes on both inputs, held, then back to normal | at least 10,000 | The output must stop at the top, flag it, and recover |
| 5 | Lowest heatsink code, and −40 °C | at least 10,000 | Sign errors |
| 6 | Overflow: jumping between highest and lowest codes | at least 20,000 | A state that wraps around |
| 7 | Random codes over the whole input range, fixed seed | at least 20,000 | Anything the others miss |
| 8 | Random but realistic power and heatsink, fixed seed | at least 20,000 | Error in normal use |
| 9 | Tiny change, 10 to 10.2 W | at least 20,000 | A filter that gets stuck |
| 10 | Slow fault with the heatsink above 128 °C | at least 10,000 | The old 12-bit input |
| 11 | Resets at random moments between samples | at least 10,000 | State left over from before |
| 12 | Reset in every clock of a running calculation | all 14 clocks | A half-finished result that slips out |
| 13 | A sample that arrives too early, in every clock | all 13 clocks | It must be ignored |
| 14 | No samples for a long time, and real 1,000-clock spacing | | Outputs must hold |

Every test also checks that `out_valid` comes after exactly 13 clocks and lasts one clock, and counts its comparisons. A test that compared nothing fails.

**Result:** all 14 pass. 400,417 samples compared, 0 differences, largest error 0.042 °C. The full output is in `results/verilog_test_output.txt`.

**One check was added after the first run:** the exact sum inside the filter is now compared too. In test 7, 96% of the random samples sat at the top of the output, where a wrong number could hide. See bug 15 in BUGS.md. Nothing was removed or loosened.

## 10. What changed from version 1

| | Version 1 (air) | Version 2 (heatsink) |
|---|---|---|
| Temperature input | Air, 12 bits | Heatsink, 13 bits |
| Sections | 6 | 4 |
| Heatsink values needed | Yes, R and C | No |
| State | 6 × 40 bits | 4 × 34 bits |
| Slowest memory | 215 s | 0.33 s |
| After a restart | Minutes to recover | Under 1 s at 10 W |
| Largest error in Python | 0.074 °C | 0.039 °C |
| Error limit | 0.5 °C | 0.5 °C |
| Reset | "Released in step with `clk`" | Read on the clock edge |

## 11. What this spec doesn't cover

- The shutdown decision, its limit and the restart. They are in [SPEC_CHIP.md](SPEC_CHIP.md).
- Reading the sensors, or working out power from voltage and current.
- A broken or loose heatsink sensor. The filter believes what it is told.
- Any other MOSFET, or a different grease joint.
- Chip area and speed.

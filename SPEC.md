# SPEC: thermal filter

The first Verilog block of ThermaGuard. It turns power readings into an estimated junction temperature. It does **not** decide when to shut down. That is a later block.

**Status:** written before any Verilog. Every width below was tested with whole-number arithmetic in `model/filter_fixed.py`.

| Key number | Value |
|---|---|
| Time step | 100 µs |
| Stored state | 6 numbers of 40 bits |
| Largest allowed error against Python | **0.5 °C** |
| Largest error measured in simulation | **0.074 °C** |

## 1. What it calculates

The step 1 model (MOSFET + grease + heatsink) is split into **five independent sections**. Each one slides toward a target, like a capacitor charging:

> new value = old value + k × (target − old value), where target = R × power

A sixth section does the same with the air temperature as its target, using section 5's k. The output is the sum of all six.

**Isn't that the Foster shortcut from bug 3?** No. The shortcut split the MOSFET first and glued the heatsink on afterwards. Here the grease and heatsink are joined first, and the finished circuit is split. That is exact for power. For air temperature, one section replaces a tiny correction, which costs 0.07 °C when the air jumps by 40 °C.

| Section | Time constant | R (°C/W) | R code | m code | shift |
|---|---|---|---|---|---|
| 1 | 0.534 ms | 0.069183 | 567 | 44736 | 2 |
| 2 | 1.83 ms | 0.133421 | 1093 | 55716 | 4 |
| 3 | 26.1 ms | 0.445746 | 3652 | 64111 | 8 |
| 4 | 327 ms | 0.838601 | 6870 | 41073 | 11 |
| 5 | 214.6 s | 4.180553 | 34247 | 64057 | 21 |
| 6 (air) | 214.6 s | none | none | 64057 | 21 |

- R = R code ÷ 2¹³
- k = m code ÷ 2^(16 + shift), which equals 1 − e^(−100 µs ÷ time constant)
- The codes are constants inside the block. They fit the IRFZ44 on the step 1 heatsink only.

## 2. Inputs and outputs

"Fraction bits" says how finely a number is stored: 6 fraction bits means steps of 1/64.

| Signal | Direction | Bits | Format | Range and step | Why |
|---|---|---|---|---|---|
| `clk` | in | 1 | | 10 MHz (choice) | 1,000 clocks per time step, so one multiplier can be shared |
| `rst_n` | in | 1 | active low, released in step with `clk` | | Usual style |
| `sample_valid` | in | 1 | high for one clock | every 100 µs | Marks a new pair of readings |
| `power_w` | in | 16 | unsigned, 6 fraction bits | 0 to 1023.98 W, 1/64 W | Five times the largest tested burst (200 W). Rounding costs at most 0.044 °C |
| `t_air` | in | 12 | signed, 4 fraction bits | −128 to 127.94 °C, 1/16 °C | Same step and width as a common sensor, the [TI TMP102](https://www.ti.com/lit/gpn/tmp102) |
| `t_junction` | out | 16 | signed, 6 fraction bits | −512 to 511.98 °C, 1/64 °C | Well past 175 °C both ways |
| `out_valid` | out | 1 | high for one clock | | `t_junction` is new |
| `clipped` | out | 1 | updated with `out_valid` | | Power input was at its maximum code, or the output hit its top. The estimate may be too low |

`power_w` must be the **average** power over the last 100 µs. Negative readings must be sent as 0.

## 3. Inside

| Number | Bits | Format | Why this size |
|---|---|---|---|
| R code | 16 | unsigned, 13 fraction bits | 11 fraction bits also pass (0.086 °C). 9 fail (1.25 °C at 1000 W) |
| m code | 16 | unsigned | 12 also pass (0.070 °C). 16 lets R and m share one multiplier input |
| State | 40 | signed: 1 sign, 13 whole, 26 fraction | See below |
| Target − state | 41 | signed | One bit more than the state |
| Product with m | 57 | signed | 41 + 16 |

**Whole bits: overflow can't happen.** The largest possible sum is 1024 W × 5.67 °C/W + 128 °C = 5,931 °C, and 13 whole bits reach 8,192. So the state needs no overflow logic. Only the output is limited.

**Fraction bits: the slow section sets them.** Section 5 covers only about half a millionth of the remaining distance per step. If the state is too coarse, that rounds to zero and the filter sticks:

| Fraction bits | Can stick this far from the right answer | Worst error in the tests |
|---|---|---|
| 20 | 1.0 °C | 0.579 °C, **fails** |
| 22 | 0.26 °C | 0.069 °C |
| 24 | 0.064 °C | 0.069 °C |
| **26** | **0.016 °C** | **0.069 °C** |
| 28 | 0.004 °C | 0.069 °C |

26 makes sticking smaller than the budget by a factor of 30, and 40 bits is a round size.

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
| Delay from `sample_valid` to `out_valid` | At most 100 clocks (10 µs), always the same number |
| New sample before the last one is finished | Not allowed. The block ignores it |
| No new samples | Everything holds. Noticing missing samples is a later block's job |
| Reset | Sections 1 to 5 go to 0, `t_junction`, `out_valid` and `clipped` go to 0 |
| First sample after reset | Section 6 loads `t_air` directly. Otherwise it would need minutes to catch up |

**Known weakness:** after a reset the filter assumes a cold heatsink. If the heatsink is hot, it reads up to 42 °C low at a 10 W load and needs minutes to recover. In the full-error study ThermaGuard then missed 63% of 100 W faults and 56% of 40 W faults. See section 8.

## 6. Why the error limit is 0.5 °C

It is small enough not to change shutdown decisions:

| If the estimate is 0.5 °C off | Effect |
|---|---|
| 100 W fault, trip at 167 °C | 2 ms earlier or later, with 34 ms to spare |
| 40 W fault, trip at 167 °C | About 1 s earlier or later, with 18 s to spare |
| Perfect-knowledge comparison | 0 of 12 decisions change (the threshold has about 7 °C of room each way) |
| Full-error comparison | At most 156 of 12,000 decisions change (1.3%) |

Unknowns such as the grease joint shift the estimate by far more, so a tighter limit would add bits without protecting the MOSFET better.

**How it is measured:** the largest difference at any time step between the filter's output and `thermal_model.py`, using the same 100 µs steps and *unrounded* inputs. So it includes input rounding, constants, state rounding and output rounding. It counts only while the true value is inside the output range.

## 7. How the Verilog will be checked

| Level | Compare | Pass mark |
|---|---|---|
| 1 | Verilog against `filter_fixed.py`, every output | **Identical, zero difference** |
| 2 | `filter_fixed.py` against `thermal_model.py` | 0.5 °C (measured 0.074 °C) |

Level 1 uses test vectors: files of input codes and expected output codes written by the Python filter. Level 2 is already done:

| Test | Steps | Worst error |
|---|---|---|
| 100 W fault, 3 s | 30,000 | 0.035 °C |
| 40 W fault, 80 s | 800,000 | 0.035 °C |
| The 8 single bursts | 363,750 | 0.036 °C |
| 100 W repeated bursts, 60 s | 600,000 | 0.036 °C |
| 60 W repeated bursts, 60 s | 600,000 | 0.034 °C |
| Random power, air drifting 25 to 60 °C | 293,238 | 0.069 °C |
| 1000 W and 500 W spikes | 110,060 | 0.043 °C |
| Air jumps from 20 to 60 °C | 300,000 | **0.074 °C** |
| Cold start, 10 W for 300 s | 3,000,000 | 0.036 °C |
| Tiny change, 10 to 10.2 W for 250 s | 2,500,000 | 0.023 °C |

Every trip decision matched at the three thresholds in the README. Extra Verilog-only tests: reset in the middle of a run, a sample that arrives too early, power held at the maximum code, and air below 0 °C.

## 8. One choice to settle before the Verilog

This spec reads **air** temperature, as in step 1. Reading the **heatsink** instead looks better in simulation:

| | Air (this spec) | Heatsink |
|---|---|---|
| False shutdowns, full errors | 72% | 42% |
| False shutdowns, half the errors | 14% | 4% |
| 100 W / 40 W faults missed after a restart while hot | 63% / 56% | 0% / 0.2% |
| Sections | 6 | 4, plus an addition |
| State width | 40 bits | 31 bits tried |
| Catch | Must know the heatsink's values | Needs a sensor on the heatsink |

It would change the input, the section table and the widths, and the error would need its own check. In a first try it was 0.47 °C, because the filter adds the heatsink reading with no delay while the model takes about 0.4 s to follow it.

## 9. What this spec doesn't cover

- The shutdown decision, its threshold and its latch.
- Reading the sensors, or working out power from voltage and current.
- Any other MOSFET or heatsink.
- Chip area and speed. Nothing has been built in hardware yet.

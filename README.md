# ThermaGuard

ThermaGuard will be a small Verilog chip that predicts when a power MOSFET is about to overheat and shuts it down early.

**Status:** the whole chip is designed in Verilog and passes all its tests in simulation. An independent review found one serious problem and seven smaller ones, and all are fixed. No layout has been made, and nothing here has been tested on real hardware.

| Part | What it answers |
|---|---|
| [The shutdown logic and serial input](#the-shutdown-logic-and-serial-input) | How does the chip decide, and does the whole thing work? |
| [Four methods compared](#four-methods-compared) | Does ThermaGuard beat a power limit with a delay? |
| [The thermal filter](#the-thermal-filter-in-verilog) | Does the temperature estimate do what Python says? |
| [The first comparison](#the-first-comparison-is-thermaguard-better-than-a-simple-limit) | Three methods, now replaced |
| [The model](#the-model) | How the temperature model works, and how it was checked |
| [SPEC_CHIP.md](SPEC_CHIP.md) | What the whole chip must do, with its test list |
| [SPEC.md](SPEC.md) | What the thermal filter must do |
| [TEST_PLAN.md](TEST_PLAN.md) | The cases and rules of the four-method comparison, written before any run |
| [TEST_PLAN_COLD_START.md](TEST_PLAN_COLD_START.md) | How the fix for cold starts was chosen, written before any run |
| [BUGS.md](BUGS.md) | What went wrong on the way |

**About old step numbers:** parts are named by what they are, because the plan was renumbered on the way. In older pages, comments and file names, "step 1" is the model, "step 2" the first comparison, and "step 3" the four-method comparison with the thermal filter.

# The shutdown logic and serial input

```
cs_n, sck, mosi --> serial_in --> newest reading --> thermal_filter --> shutdown --> drive_on
                        |                                                  ^
                        +------ limit, margin, restart temperature --------+
```

| Step | What happens |
|---|---|
| 1 | Another chip measures power and heatsink temperature and sends them over three wires, about every 100 µs |
| 2 | `serial_in` checks the message. If anything is wrong, it doesn't count |
| 3 | Every 100 µs, by the chip's own clock, the filter estimates the junction temperature |
| 4 | `shutdown` adds a safety margin to the junction's rise above the heatsink. If the result reaches the limit, or can't be trusted, the MOSFET goes off |
| 5 | After at least 1.6 s off, and below the restart temperature, it may go on again |

## Pins

| Pin | In or out | Meaning |
|---|---|---|
| `clk` | in | 10 MHz |
| `rst_n` | in | Reset, active low |
| `cs_n`, `sck`, `mosi` | in | Serial input (SPI, receive only) |
| `drive_on` | out | **1 = the MOSFET may be on** |
| `too_hot` | out | The last shutdown was for temperature |
| `no_data` | out | Readings are missing |
| `bad_frame` | out | The last message was refused |
| `clipped` | out | A reading or the estimate was at its top |

[Tiny Tapeout](https://tinytapeout.com/specs/gpio) gives 8 inputs, 8 outputs and 8 two-way pins besides clock and reset, so the pins fit easily.

## The margin on the rise

The filter's estimate is the *most likely* junction temperature. The chip compares a **cautious** one with its limit:

> cautious temperature = estimate + 6/8 × (estimate − heatsink reading)

**Why:** the heatsink is measured, but the rise above it is calculated from values that may be wrong. A cold start is nearly all rise, so it needs the most margin.

| Setting | Default | Why |
|---|---|---|
| Shutdown limit | **171 °C** (cautious) | The highest that catches every simulated fault in time, minus 1 °C |
| Margin | **6/8** of the rise | Fewest false shutdowns of all margins from 0/8 to 15/8 |
| Restart temperature | **90 °C** (cautious) | The hottest healthy heatsink reading is 88.8 °C |
| Air temperature it is made for | **0 to 40 °C** | Commercial parts start at 0 °C, and the project's enclosure is at 40 °C |

**The first version had a fixed limit of 120 °C, and that was not safe.** The review showed boards that passed 175 °C from a cold start. So the margin was compared with an even lower fixed limit, on 2,000 new boards:

| 0 to 40 °C air, warm and cold starts | Lower fixed limit | **Margin on the rise** | Delayed power limit, old setting |
|---|---|---|---|
| **Unknown board** (full errors): setting | 97.5 °C | **171 °C, 6/8** | 22.5 W for 2.1 ms |
| Safe bursts shut down | 40% | **18%** | 59% |
| Healthy 10 W boards shut down | **4.5%** | 0% | not checked here |
| **Half errors:** setting | 125.5 °C | **171 °C, 3/8** | 22.5 W for 2.6 ms |
| Safe bursts shut down | 19% | **11%** | 60% |
| **Exact board:** setting | 165 °C | 165 °C, 0/8 (the same) | 22.75 W for 3.2 ms |
| Safe bursts shut down | 4% | 4% | 61% |
| Faults missed, all three | 0 | 0 | not checked here |

- **The downside:** on a board that matches exactly, the margin only costs. The default then shuts down 22% of the safe bursts instead of 4%. So it pays to measure the board and send a better setting over the serial input.
- "Safe" includes all 512 corners, where every error is at one end of its range.
- The full table is in `results/cold_start_fix.csv`.

## When something goes wrong

| Problem | What the chip does |
|---|---|
| Reset, even with the clock stopped | Off at once, then at least 1.6 s of good readings before it goes on |
| 1 reading missing | Uses the last one again |
| 2 in a row missing | Off |
| Noise, too few or too many bits, broken-off message | Refuses the message |
| Heatsink reading outside the sensor's −55 to 150 °C | Refuses it, so a broken sensor wire ends in "off" |
| Restart temperature at or above the limit, or a limit above 175 °C | Refuses all three settings, keeps the old ones |
| A message whose bits slipped by 1 to 7 places | Refuses it, whatever it says |
| A reading or the estimate at its top | Off, because the real value may be higher |

**What it can't notice:** air below 0 °C, a loose sensor that still gives a believable temperature, a sender that repeats an old reading forever, its own clock stopping while the MOSFET is on, or a MOSFET that is stuck on. [SPEC_CHIP.md](SPEC_CHIP.md) section 8 has the full list.

## Tests

| Check | Result |
|---|---|
| Tests 1 to 20 and 26 to 28, through the real pins, against the whole chip in Python | **23 of 23 pass** |
| Clocks on which all five outputs were compared | 77,599,016, with **0 wrong** |
| Shutdowns / switch-ons / refused messages in them | 366 / 377 / 1,923 |
| Test 21, reset with a stopped clock | **Passes**, 328 checks |
| Tests 22 to 25, with a simulated MOSFET that really heats and cools | **8 of 8 stories pass** |
| Test 29, cold starts of up to 37 s at 40, 25 and 0 °C air | **8 of 8 pass.** Hottest junction 173.6 °C, limit 175 °C |
| Six of those boards with the limits from before the review | 6 of 6 overheat (176.5 to 180.7 °C), as they must |
| Test 30, the chip exactly as it gets built | **Passes** |
| Bugs put in on purpose, 23 of them from the review | **73 of 73** caught |
| Every possible reading, slipped by 1 to 7 bits | 0 accepted. With the first message format, 15.9 million slips became settings |
| The filter's own 14 tests, unchanged | **14 of 14 pass** |

The real output is in `results/`: [`chip_test_output.txt`](results/chip_test_output.txt), [`closed_loop_output.txt`](results/closed_loop_output.txt), [`cold_start_output.txt`](results/cold_start_output.txt), [`chip_broken_on_purpose.txt`](results/chip_broken_on_purpose.txt) and [`slip_check.txt`](results/slip_check.txt).

**What the tests don't cover**

- **Real metastability.** The input flip-flops are there for it, but a normal simulation can't show it. A test may not notice one taken away.
- Gates after synthesis, and timing at 10 MHz. No layout yet.
- The Python chip model and the Verilog come from the same author. The reviewer wrote a second, separate judge for the first version and found 0 differences in 80 million clocks. That was not repeated for the version with the margin.
- Every simulated MOSFET, the reviewer's too, is the same kind of circuit as the filter.
- The closest call is only 1.4 °C below 175 °C. That is by design: the limit sits just under the worst corner. Errors larger than the assumed ranges are not covered.
- Most tests use a shorter time step and a shorter wait to save time. Tests 1 and 30 use the real 1,000 clocks and 16,384 steps.
- Reset release exactly on a clock edge, and bits flipped inside the chip (radiation, supply dips).
- **Size.** Yosys counts about 7,450 simple cells, of which the filter alone is about 6,000. [Tiny Tapeout says](https://tinytapeout.com/faq/) one tile holds about 1,000 gates, so expect several tiles. The layout step will measure it.

# Four methods compared

> This comparison is from before the review. It uses one fixed limit for ThermaGuard, and only warm starts at 40 °C air. The chip now has a [margin on the rise](#the-margin-on-the-rise) instead.

**ThermaGuard wins overall in simulation, by the rule written down before the run.** Like the two power limits, it catches all faults (the fixed limit let 2 of 21,817 through). But it shuts down far fewer harmless bursts.

- **It is never the fastest.** The fixed limit is.
- **It still makes mistakes:** 15% to 24% of the safe bursts with realistic errors.
- **One strong rival is untested:** a delayed limit *together with* the outside alarm. See [the end of this section](#what-this-doesnt-settle).

ThermaGuard now reads the **heatsink** temperature instead of the air, through a real sensor with a 5 s delay and its own errors.

## The table

| | Outside alarm | ThermaGuard | Fixed limit | Delayed limit |
|---|---|---|---|---|
| **Exact values** (1 board) | | | | |
| *Setting* | *85.6 °C* | *169.8 °C* | *22.5 W* | *22.75 W for 3.2 ms* |
| Faults missed | **16 of 21** | 0 of 21 | 0 of 21 | 0 of 21 |
| Safe bursts shut down | 5 of 30 | **1 of 30** | 24 of 30 | 17 of 30 |
| Trip time, 40 / 100 / 300 W | 12 s / 6 s / 3 s | 60 s / 81 ms / 3.7 ms | instant | 3.2 ms |
| **Half errors** (1,000 boards) | | | | |
| *Setting* | *86.7 °C* | *151.0 °C* | *22.5 W* | *22.5 W for 2.6 ms* |
| Faults missed | **82%** | 0% | 0% | 0% |
| Safe bursts shut down | 8% | **15%** | 80% | 56% |
| Trip time, 40 / 100 / 300 W | 21 s / 12 s / 7 s | 29 s / 37 ms / 2.0 ms | instant | 2.6 ms |
| **Full errors** (1,000 boards) | | | | |
| *Setting* | *89.7 °C* | *136.5 °C* | *23.6 W* | *22.5 W for 2.1 ms* |
| Faults missed | **85%** | 0% | 0% | 0% |
| Safe bursts shut down | 3% | **24%** | 79% | 55% |
| Trip time, 40 / 100 / 300 W | 35 s / 18 s / 12 s | 4.9 s / 20 ms / 1.3 ms | instant | 2.1 ms |

**Safe loads of 25 and 30 W that never end** have their own row, as the test plan promised. Cool boards can hold them forever. **ThermaGuard does badly here, and so do all others:**

| Shut down, though safe | Outside alarm | ThermaGuard | Fixed limit | Delayed limit |
|---|---|---|---|---|
| Half errors | 274 of 274 | 274 of 274 | 274 of 274 | 274 of 274 |
| Full errors | 441 of 441 | 441 of 441 | 439 of 441 | 441 of 441 |

Trip times are for the middle board. As designed, the junction reaches 175 °C after 67 s at 40 W, 104 ms at 100 W and 4.4 ms at 300 W. More detail is in `results/four_table.csv` and `results/four_case_by_case.csv`.

![When each method trips](figures/trip_curves.png)

## Who wins where

| Case | Winner | Why |
|---|---|---|
| Trip speed, any fault | **Fixed limit** | It has nothing to wait for |
| Faults above 40 W | ThermaGuard and both limits, tied | All catch them. The alarm misses nearly all |
| Slow faults, 25 to 30 W | All four, about tied | The heatsink itself gets hot, so even the alarm sees it |
| Bursts of 1 ms | ThermaGuard, delayed limit and alarm, tied | Too short to trip any of them |
| 200 W for 2 ms, repeated | **Delayed limit** (and the alarm, which misses real faults) | Shorter than its delay. ThermaGuard trips on 41% of the boards |
| 20 W bursts, repeated for 10 minutes | **Both power limits** | Below their watts setting. ThermaGuard trips on 2% |
| 30 W for up to 10 s, 50 to 100 W for 10 ms | **ThermaGuard** | It trips on 0% to 0.2% of these, both limits on all of them. They can't tell a cool burst from a hot one |
| Bursts that come near 175 °C, like 50 W for 1 s or 100 W for 0.1 s | Nobody | With full errors, ThermaGuard and both limits trip on nearly every safe one |
| Everything together | **ThermaGuard** | Fewest false shutdowns among the methods that catch the faults |

**Why the delay doesn't help more:** a 300 W fault overheats the junction in about 4 ms (2.2 ms on the worst board), so the delay must be about 2 ms. A 25 W fault also has to be caught, so the watts must be about 22. That leaves a limit that trips on nearly everything longer than 2 ms.

## Does it depend on the largest fault?

Yes, for the delayed limit. If a circuit can't produce 300 W, the delay can be longer:

![False shutdowns by largest power](figures/by_power.png)

| Largest power | ThermaGuard, half / full errors | Delayed limit, half / full errors |
|---|---|---|
| 40 W | 0% / 0% | 0% (for 22 s) / 9% (3.8 s) |
| 60 W | 14% / 17% | 33% (295 ms) / 31% (197 ms) |
| 100 W | 14% / 20% | 39% (15 ms) / 37% (15 ms) |
| 150 W | 13% / 22% | 36% (15 ms) / 34% (12 ms) |
| 300 W | 15% / 24% | 56% (2.6 ms) / 55% (2.1 ms) |

**With faults up to 40 W, the delayed limit is just as good if the errors are modest.** Then the simple method is the better choice. I expected it to win up to 60 or 100 W too. That was wrong.

## How fair is the tuning?

- **One rule for all four**, unchanged from the first comparison: never trip a healthy board, then miss the fewest faults, then make the fewest false shutdowns, then take the middle. Tuned on 1,000 boards, scored on 1,000 others.
- **The delayed limit gets more freedom:** watts, delay and one of three timer types. The others get one number. On the tuning boards it can't do worse than the fixed limit.
- **ThermaGuard gets nine built-in values** from data sheets, and is scored on boards where they are wrong.
- **The cases were saved to GitHub before the first run.** I had already seen the first comparison's results, and the plan says which.
- **The timer type hardly matters here.** All three give the same setting and 55%, because the delay is so short.

## How solid is it?

| Question | ThermaGuard | Delayed limit |
|---|---|---|
| Five other sets of tuning boards | 23% to 25% | 55% each time |
| 1 in 100 faults may be missed | 13% | 55% |
| Errors 1.5 times / 2 times as big | 33% / 46% | 58% / 58% |
| Grease joint measured exactly | 11% | 56% |
| Air at 55 °C, still tuned for 40 °C | 37% | 50%, and 0.8% of faults missed |
| Heatsink sensor delay 1 s / 20 s | 22% / 26% | doesn't use it |
| No repeated bursts in the list | 20% | 54% |

These are false shutdowns with full errors. All settings were tuned again, except for the 55 °C air.

## What did reading the heatsink change?

| Full errors, same cases | Air input (first comparison) | Heatsink input (now) |
|---|---|---|
| Safe bursts shut down | 29% | **24%** |
| Same, half errors | 15% | 15% |
| Same, air at 55 °C | 46% | **37%** |
| Faults missed after a restart while hot | 50% | **0%** |

The restart is the big win. The rest is smaller than the first comparison suggested (72% to 42% on its shorter list), partly because the sensor now has larger errors: ±3 °C instead of ±2 °C, and it reads up to 0.2 °C per watt low because it sits beside the MOSFET.

## What this doesn't settle

- **A delayed limit plus the outside alarm is not tested, and it could be close.** The delayed limit is held down at 22 W only because it must catch slow faults alone. The alarm catches those. Together, the watts could go up a lot.
- A two-stage limit (instant above a high power, delayed above a low one) is not tested either.
- The percentages depend on the list of bursts. A real circuit has its own.
- No noise on the readings. The boards are simulated and have the same kind of circuit as ThermaGuard's model.
- In this comparison ThermaGuard is still the Python maths, and it adds the heatsink reading without the 0.4 s delay that the Verilog has. The difference is under 0.4 °C before the junction reaches 175 °C. An error of 0.5 °C changes at most 143 of 51,000 decisions.

# The thermal filter in Verilog

[`rtl/thermal_filter.v`](rtl/thermal_filter.v) turns power and heatsink readings into a junction temperature. It has one shared multiplier and takes 13 clocks for each new reading.

| Check | Result |
|---|---|
| Tests | **14 of 14 pass** |
| Samples compared with Python, bit for bit | 400,417 |
| Differences | **0** |
| Largest error against the exact circuit | **0.042 °C** (limit 0.5 °C) |
| Random samples | 111,238 in tests 7 and 8, seed 20261225 |
| Bugs put in on purpose | 23 of 23 caught |
| Yosys can turn it into gates | Yes, no latches |

The real output is in [`results/verilog_test_output.txt`](results/verilog_test_output.txt) and [`results/verilog_broken_on_purpose.txt`](results/verilog_broken_on_purpose.txt).

**What the tests don't cover**

- The Python filter and the Verilog were written by the same author from the same spec. If the spec is wrong, both are wrong. The comparison with the exact circuit guards against that for the maths, not for the choice of inputs.
- Only normal simulation was run. Not the gates after Yosys, and no timing at 10 MHz.
- A broken sensor and missing samples are not the filter's job. The [shutdown logic](#the-shutdown-logic-and-serial-input) handles them.

# The first comparison: is ThermaGuard better than a simple limit?

> **Replaced by [four methods compared](#four-methods-compared).** This one has three methods, 12 cases, and ThermaGuard reading the **air**. The newer one adds the delayed limit and slower and larger faults, so the numbers differ. The fixed limit is 37 W here and 24 W there because the newer one also asks it to catch 25 W faults.

**For the two faults, no. The simple limit wins both.** It shuts off instantly and misses nothing.

**For short bursts, it depends on how well ThermaGuard knows its board.** The simple limit shuts down 8 of 10 harmless bursts. ThermaGuard shuts down none if its values are perfect, 14% with modest errors, and 56% to 72% with large errors, which is only a little better than the limit.

So ThermaGuard is only worth building if the circuit has real bursts above about 37 W, **and** its values are matched to the board.

## The three methods

| Method | Shuts off when | What it needs to know |
|---|---|---|
| Outside alarm | A heatsink sensor (5 s delay) gets too hot | Heatsink temperature |
| ThermaGuard | Its *estimated* junction temperature gets too high | Power, air temperature, and R and C values it was given |
| Fixed limit | Power is above a set number of watts | Power |

## The table

| Boards | Case | Outside alarm | ThermaGuard | Fixed limit |
|---|---|---|---|---|
| **Perfect knowledge** (1 board) | *Threshold* | *99.4 °C* | *167.1 °C* | *37.5 W* |
| | 100 W fault | **Missed**, trips at 15.5 s | Caught, 70 ms | Caught, instantly |
| | 40 W fault | Caught, 38.2 s | Caught, 49.4 s | Caught, instantly |
| | False shutdowns, 10 safe bursts | 0 of 10 | 0 of 10 | **8 of 10** |
| **Half the errors** (1,000 boards) | *Threshold* | *94.0 °C* | *156.8 °C* | *37.5 W* |
| | 100 W fault | **100% missed**, 13.4 s | 0% missed, 43 ms | 0% missed, instantly |
| | 40 W fault | 0% missed, 31.6 s | 0% missed, 28.2 s | 0% missed, instantly |
| | False shutdowns, safe bursts | 0% | 14% | **80%** |
| **Full errors** (1,000 boards) | *Threshold* | *89.7 °C* | *136.3 °C* | *37.4 W* |
| | 100 W fault | **100% missed**, 12.3 s | 0% missed, 15 ms | 0% missed, instantly |
| | 40 W fault | 6.5% missed, 28.3 s | 0% missed, 0.5 s | 0% missed, instantly |
| | False shutdowns, safe bursts | 1.6% | **72%** | **80%** |

Trip times are for the middle board. As designed, the junction hits 175 °C after 104 ms at 100 W and 67 s at 40 W.

| Word | Exact meaning here |
|---|---|
| Fault | Left alone, the junction would reach 175 °C |
| Missed fault | The junction reaches 175 °C before the method trips |
| False shutdown | The method trips on a burst that would never reach 175 °C on that board |
| Trip time | From the start of the fault until the method says "off" |
| Instantly | On the first power reading, at most 100 µs later |

## Who wins, and why

| Case | Winner | Why |
|---|---|---|
| 100 W fault | **Fixed limit** | It reacts to power directly, so there is nothing to wait for. ThermaGuard is second and also in time. The heat reaches the alarm too late |
| 40 W fault | **Fixed limit** | Same reason. But the junction takes about a minute to overheat, so being instant gains little, and all three work as designed |
| Safe bursts | **Outside alarm** | A burst is over before the heatsink warms. But the same slowness makes it miss every 100 W fault |
| Everything together | **No clear winner** | ThermaGuard is the only one that can do all three, and only with well-matched values |

## The bursts

| Burst, starting from 10 W | Peak junction as designed | Hottest of 1,000 boards | Fixed limit trips? |
|---|---|---|---|
| 30 W for 10 s | 130 °C | 154 °C | No |
| 35 W for 5 s | 136 °C | 163 °C | No |
| 50 W for 1 s | 155 °C | 186 °C | Yes |
| 60 W for 0.3 s | 155 °C | 176 °C | Yes |
| 100 W for 10 ms | 130 °C | 146 °C | Yes |
| 100 W for 50 ms | 160 °C | 180 °C | Yes |
| 150 W for 10 ms | 148 °C | 167 °C | Yes |
| 200 W for 5 ms | 151 °C | 169 °C | Yes |
| 100 W for 10 ms, every 0.2 s for 60 s | 137 °C | 155 °C | Yes |
| 60 W for 0.1 s, every 1 s for 60 s | 145 °C | 164 °C | Yes |

- All ten stay below 175 °C as designed. On 76 of the 10,000 burst runs, a hot board really did pass 175 °C. Those count as faults, not as safe bursts. ThermaGuard and the limit caught all 76, and the alarm missed all 76.
- **"8 of 10" depends on my list.** A circuit whose bursts all stay under 37 W would see no false shutdowns from the fixed limit, and then the simple limit is the better choice.

## How the thresholds were set

One rule for all three methods:

1. Never trip a healthy 10 W board. Stay at least 2 °C (or 2 W) above any healthy reading.
2. Then miss as few faults as possible, because a missed fault can destroy the MOSFET.
3. Then make as few false shutdowns as possible.
4. If a range of thresholds is equally good, take the middle.

Thresholds were tuned on 1,000 boards and scored on 1,000 different ones.

ThermaGuard's full-error threshold is set by the single worst tuning board, so it moves with luck. With seven other sets of tuning boards it landed between 139 and 143 °C, with 56% to 66% false shutdowns. The table shows the first set, which was the unluckiest at 72%. The other two methods hardly moved.

**Does the result hang on that rule?** The graph shows every threshold.

![Missed faults against false shutdowns for every threshold](figures/method_tradeoff.png)

- **Fixed limit:** no setting fixes both sides. Raise it past 40 W and it misses the 40 W fault. Even at 70 to 95 W it still trips on half of the bursts.
- **ThermaGuard:** if 1 in 100 faults may be missed, the threshold rises to 149 °C and false shutdowns fall from 72% to 41%. The limit stays at 80%.
- **Alarm:** no allowed setting catches the 100 W fault.

## How wrong can ThermaGuard be?

If ThermaGuard and the "real" MOSFET used the same numbers, it would look perfect by design. So each simulated board is really different from what ThermaGuard believes:

| Unknown | ThermaGuard believes | Real board, full errors | Basis |
|---|---|---|---|
| Grease joint | 0.50 °C/W | 0.50 to 1.00 | Vishay's typical value, and [onsemi AN1040](https://onsemi.com/pub/Collateral/AN1040-D.PDF), Table 1: 1.0 for a greased TO-220 |
| MOSFET R | Vishay values | ±20% | Choice. [Rohm](https://fscdn.rohm.com/en/products/databook/applinote/discrete/common/rthjc_measurement_and_usage_an-e.pdf) saw 16% from moving a probe 1 mm |
| MOSFET C | Vishay values | ±20% | Choice |
| Heatsink R | 4.17 °C/W | −30% to +10% | Choice. Extending Wakefield's two points (6 W and 10 W) to 40 W gives about −29% |
| Heatsink C | 51.0 J/°C | ±20% | Choice, as in the model below |
| Power reading | Exact | ±2% and ±1 W | Choice. A good part, the [TI INA228](https://www.ti.com/lit/gpn/ina228), is within 0.5% of full scale, which is ±1 W on a 200 W range |
| Air reading | Exact | ±5 °C | ±2 °C from the [TI TMP102](https://www.ti.com/lit/gpn/tmp102), and 3 °C as a choice for a badly placed sensor |
| Heatsink sensor (alarm) | Exact | ±2 °C | Same sensor |

Every value is picked evenly from its range. "Half the errors" halves every gap, for example a grease joint of 0.50 to 0.75. The alarm and the limit get the same boards and reading errors.

| Size of the errors | ThermaGuard false shutdowns | Fixed limit |
|---|---|---|
| None | 0% | 80% |
| Half | 14% | 80% |
| Full | 72% | 80% |
| 1.5 times | 85% | 79% |
| Double | 93% | 88% |

With errors above the full size, **ThermaGuard is worse than the simple limit**. The grease joint matters most: with it known exactly, false shutdowns fall from 72% to 30%, and to 8% if ThermaGuard also reads the heatsink instead of the air.

## Other weak spots

| Question | Result |
|---|---|
| Steady 25 to 35 W faults | The fixed limit misses all of them, because it sits at 37 W. The alarm and ThermaGuard catch them |
| ThermaGuard restarts while the heatsink is hot | It assumes a cold heatsink and misses 63% of 100 W and 56% of 40 W faults |
| ThermaGuard reads the heatsink instead of the air | False shutdowns fall from 72% to 42%, and the restart problem nearly disappears. The newer comparison made this switch |
| Noisy power readings | With 1 W of random noise, the instant limit is certain to trip on a safe 35 W, 5 s burst. With 0.05 W, about what the INA228 datasheet suggests on a 200 W range, it doesn't |
| One wrong 200 W reading | The instant limit trips. ThermaGuard's estimate moves by 4 °C |
| Sensor delay from 0 to 20 s | The alarm misses every 100 W fault at any delay. At 40 W it misses 0.8% to 18.5% |

**A power limit that waits a moment** was not tested here. The newer comparison does that.

# The model

## The result: junction against the outside alarm

![Junction temperature, sensor reading and limit](figures/junction_vs_sensor.png)

A MOSFET runs happily at 10 W. A fault pushes it to 100 W.

- The silicon inside (the **junction**) passes its 175 °C limit after about **0.1 s**.
- A normal alarm on the heatsink trips after about **10.5 s**. By then the junction is near 249 °C.
- The alarm is not broken. The heat has to warm 57 g of aluminium before the sensor can see it.

**The ordinary alarm is good enough for mild faults.** With its real 5 s delay it trips in time for faults up to about 53 W. Bigger faults need something faster. The two comparisons above look at the options.

| Fault power | Junction hits 175 °C | Alarm, 0 s delay | Alarm, 5 s | Alarm, 20 s | Does the 5 s alarm save it? |
|---|---|---|---|---|---|
| 30 W | 187 s | 27.8 s | 32.8 s | 46.3 s | Yes |
| 40 W | 67 s | 18.2 s | 23.2 s | 35.1 s | Yes |
| 50 W | 25.7 s | 13.6 s | 18.5 s | 29.1 s | Yes |
| 60 W | 4.1 s | 10.9 s | 15.7 s | 25.4 s | **No** |
| 80 W | 0.27 s | 7.8 s | 12.4 s | 20.8 s | **No** |
| 100 W | 0.10 s | 6.2 s | 10.5 s | 17.9 s | **No** |
| 150 W | 0.03 s | 4.1 s | 8.0 s | 14.0 s | **No** |

All delays (0, 1, 2, 5, 10, 20 s) are in `results/alarm_sweep.csv`.

## Run it

```
python3 -m pip install -r requirements.txt
cd model
python3 run_checks.py
python3 run_comparison.py
python3 compare_methods.py
python3 filter_fixed.py
python3 compare_four.py
python3 compare_four_repeats.py
python3 filter_heatsink.py
python3 cold_start_fix.py
python3 slip_check.py quick
cd ..
./run_tests.sh
python3 break_it.py
./run_chip_tests.sh
python3 break_chip.py
./run_closed_loop.sh
./run_cold_start.sh
```

Each one takes about a minute or less on a 4-core computer (`compare_four_repeats.py` and `run_chip_tests.sh` a little more, `run_closed_loop.sh` about two, `run_cold_start.sh` and `cold_start_fix.py` up to five). The scripts after `cd ..` need Icarus Verilog (`apt-get install iverilog`), and `run_cold_start.sh` also needs Verilator (`apt-get install verilator g++`).

| File | What it does |
|---|---|
| `model/thermal_model.py` | The model and every number it uses |
| `model/run_checks.py` | Hand checks and datasheet curve check |
| `model/run_comparison.py` | The model: fault sweep, alarm comparison, the graph |
| `model/compare_methods.py` | First comparison: the three methods on 1,000 boards |
| `model/filter_fixed.py` | First comparison: the older filter that read the air |
| `model/step3_cases.py` | Four methods: cases, error sizes and seeds |
| `model/compare_four.py` | Four methods: main table |
| `model/compare_four_repeats.py` | Four methods: repeats and both graphs |
| `model/filter_heatsink.py` | The filter in whole-number arithmetic, exactly as the Verilog does it |
| `model/make_vectors.py` | Writes the test files for the Verilog |
| `model/cold_start_fix.py`, `model/cold_start_report.py` | Where the default limit and margin come from |
| `model/default_limits.py` | The first version's limit, replaced |
| `model/slip_check.py` | Proves that slipped messages are refused |
| `model/chip_model.py` | The whole chip in Python, the judge of tests 1 to 20 |
| `model/make_chip_vectors.py`, `model/make_loop_vectors.py` | Write the test files for the whole chip |
| `rtl/thermaguard.v` | **The whole chip**: reset, time step, wiring |
| `rtl/serial_in.v`, `rtl/thermal_filter.v`, `rtl/shutdown.v` | Its three blocks |
| `tb/tb_thermal_filter.v` | Checks the filter |
| `tb/tb_thermaguard.v`, `tb/tb_reset_no_clock.v`, `tb/tb_closed_loop.v` | Check the whole chip |
| `run_tests.sh`, `break_it.py` | The filter: run its tests, and prove that they can fail |
| `run_chip_tests.sh`, `break_chip.py`, `run_closed_loop.sh`, `run_cold_start.sh` | The same for the whole chip |
| `data/` | Points read from the datasheet curve |
| `results/` | All output tables |

## Where every number comes from

| Value | Number | Source |
|---|---|---|
| MOSFET | Vishay IRFZ44, 60 V, TO-220 | [Datasheet 91291 Rev. C](https://www.vishay.com/docs/91291/irfz44.pdf) |
| Foster R (°C/W) | 0.3885044, 0.4097317, 0.0691825, 0.1334184 | [Vishay RC model 90614](https://www.vishay.com/docs/90614/irfz44.pdf), page 1, "tank" table |
| Foster C (J/°C) | 0.0644325, 0.2419438, 0.0077249, 0.0137277 | Same table |
| Junction limit | 175 °C | Datasheet, page 1 |
| Case to heatsink | 0.50 °C/W, typical, flat and greased | Datasheet, page 2 |
| Heatsink to air | 25 °C at 6 W = 4.17 °C/W | [Wakefield-Vette 647-25ABEP](https://wakefieldthermal.com/content/data_sheets/647%20%281%29.pdf), 647 series table |
| Heatsink mass | 56.70 g | Same table |
| Aluminium heat capacity | 0.900 J/(g·°C) | [6063-T5 at MakeItFrom](https://www.makeitfrom.com/material-properties/6063-T5-Aluminum) |
| Sensor delay | 5 s, screwed to an aluminium plate | [Vishay NTCALUG01A 29092](https://www.vishay.com/docs/29092/ntcalug01a.pdf), page 1 |

Heatsink heat capacity = 56.70 × 0.900 = **51.03 J/°C**.

## How the model works

Heat flow behaves like electric current: power is current, temperature is voltage, and each material has a thermal resistance R and a thermal capacitance C.

1. **Foster values.** Vishay gives four R and C pairs that reproduce the junction's heating curve.
2. **Convert to Cauer form.** Foster parts are only a curve fit, so their nodes are not real places and a heatsink can't be attached to them. The code converts them, exactly, to a Cauer ladder, where heat passes through one layer after another.
3. **Attach the grease and heatsink** to the end of that ladder.
4. **Step through time.** Power and ambient go in, temperatures come out. Any power profile works.

The second point matters. Simply adding the Foster terms to the heatsink says the junction hits 175 °C in 10 ms at 100 W. The proper join says 104 ms.

[Infineon's thermal model note](https://www.mouser.lt/pdfDocs/TransientThermalMeasurementsandthermalequivalentcircuitmodels.pdf) (section 2.3.2) warns that even a Cauer join is not perfect, because the heatsink changes how heat spreads in the package. Only a measurement of the whole assembly would remove that error.

## Assumptions

**Choices I made (not from a source)**

| Choice | Value | Why |
|---|---|---|
| Ambient | 40 °C | Warm enclosure |
| Healthy load | 10 W | Heatsink sits near 82 °C, junction near 97 °C |
| Fault | Sudden step, 30 to 150 W | Covers mild to severe. The graph shows 100 W |
| Alarm setting | 10 °C above the normal reading | Tight, which helps the alarm. Other margins are tested below |
| Delay range | 0 to 20 s | From perfect to four times the datasheet delay |

**Simplifications**

- The heatsink is all at one temperature. Its alloy isn't stated, so 6063 is assumed (a common extrusion alloy).
- Heatsink resistance is constant. Wakefield's own curve reads about 38 °C at 10 W and the model gives 41.7 °C, so the model runs slightly hot.
- The grease stores no heat, and heat leaves only through the heatsink.
- Power is an input. The real MOSFET's resistance rises with temperature, which would make a fault worse.
- The sensor has one delay, no measuring error, and does not cool the heatsink.
- Nothing shuts the power off, so the graph keeps climbing. Above 175 °C the real part may already be damaged and the values are only an extrapolation.
- 0.50 °C/W is a typical value. The Foster values describe Vishay's maximum curve, so a typical part should run cooler.

## Is the comparison fair to the alarm?

Largest fault each alarm still catches in time:

| Sensor | +2 °C margin | +5 °C | +10 °C (used) | +20 °C |
|---|---|---|---|---|
| Heatsink, 0 s (perfect) | 61 W | 59 W | 56 W | 49 W |
| Heatsink, 5 s (datasheet) | 59 W | 56 W | **53 W** | 47 W |
| Heatsink, 20 s | 56 W | 53 W | 48 W | 42 W |
| On the MOSFET tab, 5 s | 66 W | 62 W | 61 W | 58 W |
| On the MOSFET tab, 0 s (perfect) | 147 W | 116 W | 98 W | 75 W |

- A faster sensor on the heatsink barely helps. The heatsink itself is the slow part.
- An instant sensor on the tab would do much better. That would be a strong rival to ThermaGuard, though I found no source for a real one that fast.
- Changing the heatsink's heat capacity by 20% moves the 100 W alarm between 9.2 and 11.8 s. The conclusion stays the same.

## Checks

### 1. Hand calculations

| Check | Hand | Model | Error |
|---|---|---|---|
| Steady junction, 10 W | 96.68 °C | 96.68 °C | −0.01% |
| Rise after 1 ms at 100 W, case held | 13.40 °C | 13.40 °C | −0.01% |
| Rise after 10 ms at 100 W, case held | 36.93 °C | 36.93 °C | 0.00% |
| Heatsink after 212.6 s, 10 W | 66.34 °C | 66.17 °C | −0.25% |
| Sensor lag, 25 s into the 100 W fault | 7.84 °C | 7.91 °C | +0.91% |

Working:

- **Steady:** 40 + 10 × (1.0008 + 0.50 + 4.1667) = 96.68
- **1 ms:** each term is R × (1 − e^(−t/RC)). The RC times are 25.03, 99.13, 0.534 and 1.832 ms, so the terms are 0.01521 + 0.00411 + 0.05853 + 0.05613 = 0.13398, times 100 W
- **10 ms:** 0.12795 + 0.03932 + 0.06918 + 0.13285 = 0.36930, times 100 W
- **Heatsink:** one time constant is 4.1667 × 51.03 = 212.6 s, so 40 + 41.67 × 0.632 = 66.34. The hand sum ignores the heat stored in the MOSFET
- **Sensor lag:** the heatsink climbs 375 / 212.6 × e^(−25/212.6) = 1.568 °C/s, times 5 s. This is a rule of thumb, so about 1% is expected

A second, simpler solver (tiny Euler steps) also agrees to 0.001 °C at 0.2 s into the fault. It uses the same circuit, so it checks the time stepping only.

### 2. Datasheet curve

The model against the single pulse line in Fig. 11, page 5 of the IRFZ44 datasheet:

| Time | Curve (°C/W) | Model (°C/W) | Error | Error at 100 W |
|---|---|---|---|---|
| 0.039 ms | 0.0222 | 0.0084 | **−62%** | −1.4 °C |
| 0.108 ms | 0.0383 | 0.0224 | **−41%** | −1.6 °C |
| 0.283 ms | 0.0634 | 0.0531 | −16% | −1.0 °C |
| 0.432 ms | 0.0789 | 0.0748 | −5% | −0.4 °C |
| 1.07 ms | 0.1258 | 0.1392 | +11% | +1.3 °C |
| 2.36 ms | 0.1865 | 0.2094 | +12% | +2.3 °C |
| 5.21 ms | 0.2696 | 0.2887 | +7% | +1.9 °C |
| 12.8 ms | 0.3981 | 0.4076 | +2% | +0.9 °C |
| 43.7 ms | 0.6383 | 0.6694 | +5% | +3.1 °C |
| 150 ms | 0.8620 | 0.9093 | +5% | +4.7 °C |
| 358 ms | 0.9603 | 0.9898 | +3% | +3.0 °C |

All 28 points are in `results/datasheet_curve_check.csv`.

- **Above 1 ms:** average error 6%, worst +12.5%. The model reads high, which is the safe side.
- **Below 0.3 ms:** poor, up to −67% (the model reads low). In degrees that is under 2 °C at 100 W, but don't trust the model for very short, very large pulses.
- **Why:** Vishay fitted four RC pairs to this curve, and that fit is loose at the short end.
- **Partly circular:** the values were fitted to this same curve, so the check proves they were copied and used correctly. It doesn't prove a real part behaves this way.
- **How the points were read:** by pixel position on a zoomed picture of a scanned, slightly tilted graph. Expect 3 to 5% reading error, more where several lines merge (above about 0.6 ms).

## What this doesn't prove

- The chip exists only as a design, tested only in simulation.
- The 1,000 boards in both comparisons are simulated. Several error sizes are my choices, and the result depends on them.
- Every simulated board still has the same kind of circuit as ThermaGuard's model. A real part could differ in ways that no R or C value describes.
- The healthy load is always 10 W. Air is 40 °C, except for one repeat in the four-method comparison and the cold-start work at the top of this page.
- The 0.1 s figure depends on the package and grease details, so treat it as "around a tenth of a second".

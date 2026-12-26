# ThermaGuard

ThermaGuard will be a small Verilog chip that predicts when a power MOSFET is about to overheat and shuts it down early.

**Status:** the whole chip is designed in Verilog and passes all its tests in simulation. Two rounds of independent review found two serious problems and nine smaller ones, and all are fixed. No layout has been made, and nothing here has been tested on real hardware.

| Part | What it answers |
|---|---|
| [The shutdown logic and serial input](#the-shutdown-logic-and-serial-input) | How does the chip decide, and does the whole thing work? |
| [**The final comparison**](#the-final-comparison) | Does ThermaGuard beat four other ways to protect a MOSFET? |
| [The thermal filter](#the-thermal-filter-in-verilog) | Does the temperature estimate do what Python says? |
| [The model](#the-model) | How the temperature model works, and how it was checked |
| [SPEC_CHIP.md](SPEC_CHIP.md) | What the whole chip must do, with its test list |
| [SPEC.md](SPEC.md) | What the thermal filter must do |
| [EARLIER_COMPARISONS.md](EARLIER_COMPARISONS.md) | The first two comparisons, now replaced |
| [TEST_PLAN_FINAL.md](TEST_PLAN_FINAL.md) | The rules of the final comparison, written before any run |
| [TEST_PLAN_GROWING.md](TEST_PLAN_GROWING.md) | The plan for faults that suddenly grow, written before any run |
| [TEST_PLAN.md](TEST_PLAN.md) | The cases, and why the errors have the sizes they have |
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

> cautious temperature = estimate + 5/8 × (estimate − heatsink reading)

**Why:** the heatsink is measured, but the rise above it is calculated from values that may be wrong. A cold start is nearly all rise, so it needs the most margin.

| Setting | Default | Why |
|---|---|---|
| Shutdown limit | **141.5 °C** (cautious) | The highest that catches every simulated fault in time, minus 1 °C |
| Margin | **5/8** of the rise | Fewest false shutdowns of all margins from 0/8 to 15/8 |
| Restart temperature | **90 °C** (cautious) | The hottest healthy heatsink reading is 88.8 °C |
| Air temperature it is made for | **0 to 40 °C** | Commercial parts start at 0 °C, and the project's enclosure is at 40 °C |

**The default changed twice, both times because a review found an unsafe case:**

| Version | Default | What was wrong |
|---|---|---|
| 1 | 120 °C, no margin | Some boards passed 175 °C from a **cold start** |
| 2 | 171 °C, 6/8 | Safe for any single fault. But a **slow fault that suddenly grew** to 300 W reached up to 184.5 °C |
| **3, now** | **141.5 °C, 5/8** | |

### Cold starts: why a margin on the rise

It was compared with one even lower fixed limit, on 2,000 new boards. These are the settings of version 2, before faults could grow:

| Safe bursts shut down, 0 to 40 °C air | Lower fixed limit | **Margin on the rise** |
|---|---|---|
| Unknown board (full errors) | 40% (97.5 °C), and 4.5% of the healthy boards | **18%** (171 °C, 6/8) |
| Half errors | 19% (125.5 °C) | **11%** (171 °C, 3/8) |
| Exact board | 4% (165 °C) | 4% (165 °C, 0/8, the same) |

Both missed no fault. The full table is in `results/cold_start_fix.csv`.

### Sudden jumps: why the limit had to come down

A small fault warms the junction until the chip is just about to switch off. At that moment the power jumps to 300 W.

| The chip needs | |
|---|---|
| To measure the new power (average of 100 µs) | 100 µs |
| To get the message, wait for its next step and decide, at worst | 126 µs |
| One lost message on top | 100 µs |
| **Together** | **326 µs, in which 300 W adds about 20 °C** |

No logic can shorten the first part. So the limit must leave room for it. **@LOGIC@**

**Settings for a better known board.** The default is made for an unknown one, so it pays to measure the board and send a better setting over the serial input:

| How well do the chip's values fit? | Limit | Margin | Safe bursts shut down |
|---|---|---|---|
@BETTER@

"Safe" always includes all 512 corners, where every error is at one end of its range.

## When something goes wrong

| Problem | What the chip does |
|---|---|
| Reset, even with the clock stopped | Off at once, then at least 1.6 s of good readings before it goes on |
| 1 reading missing | Uses the last one again |
| 2 in a row missing | Off |
| Noise, too few or too many bits, broken-off message | Refuses the message |
| Heatsink reading outside the sensor's −55 to 150 °C | Refuses it, so a broken sensor wire ends in "off" |
| Restart temperature at or above the limit, or a limit above 175 °C | Refuses all three settings, keeps the old ones |
| A whole message that slipped by 1 to 7 places | Refuses it, whatever it says |
| A message of which only a part slipped (one bit missed, another read twice) | Refuses it nearly always. **1 in 619** changed settings and 1 in 848 changed readings get through. The sender should repeat its settings regularly, which repairs it |
| A reading or the estimate at its top | Off, because the real value may be higher |

**What it can't notice:** a jump to more than 300 W or two lost messages right at a jump, air below 0 °C, a loose sensor that still gives a believable temperature, a sender that repeats an old reading forever, its own clock stopping while the MOSFET is on, or a MOSFET that is stuck on. [SPEC_CHIP.md](SPEC_CHIP.md) section 8 has the full list.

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

# The final comparison

**ThermaGuard wins in simulation, by the rule written down before the run.** It misses no fault, and it shuts down 18.5% of the safe bursts. The best rival, a delayed limit together with the outside alarm, shuts down 51.4%.

![Faults missed and safe bursts shut down, for all five methods](figures/final_comparison.png)

- **New boards:** all five were tuned on one set of boards and scored on 2,000 others.
- **Real Verilog:** ThermaGuard's answers in the table come from the Verilog, through its pins, in all 221,203 runs.
- **Same rule for all:** never miss a fault on the tuning boards or in their 512 worst corners, then make as few false shutdowns as possible.

## The table

| | Outside alarm | **ThermaGuard** | Fixed limit | Delayed limit | Delayed + alarm |
|---|---|---|---|---|---|
| **Full errors** | | | | | |
| *Setting* | *91 °C* | *171 °C, 6/8* | *20.25 W* | *20.25 W for 1.5 ms* | *31 W for 1.5 ms, or 92 °C* |
| Faults missed | **86.8%** | 0% | 0% | 0% | 0% |
| Safe bursts shut down | 1.2% | **18.5%** | 88.3% | 68.3% | 51.4% |
| Same, warm / cold start | 1.3 / 1.1% | **22.7 / 14.4%** | 87.7 / 88.9% | 66.7 / 70.0% | 48.9 / 54.0% |
| Safe lasting 25 and 30 W loads shut down | 81% | **59%** | 100% | 100% | 80% |
| **Half errors** | | | | | |
| *Setting* | *87.5 °C* | *171 °C, 3/8* | *21 W* | *20.75 W for 2.4 ms* | *31 W for 2.4 ms, or 106 °C* |
| Faults missed | **81.7%** | 0% | 0% | 0% | 0% |
| Safe bursts shut down | 2.3% | **10.6%** | 81.4% | 59.7% | 47.3% |
| Same, warm / cold start | 2.8 / 1.8% | **12.0 / 9.1%** | 80.7 / 82.2% | 58.0 / 61.5% | 45.0 / 49.7% |
| Safe lasting 25 and 30 W loads shut down | 99% | **47%** | 100% | 100% | 71% |
| **Exact values** (1 board) | | | | | |
| *Setting* | *84 °C* | *165 °C, 0/8* | *23.75 W* | *20.25 W for 3.9 ms* | *50.25 W for 3.9 ms, or 90 °C* |
| Faults missed | **65.9%** | 0% | 0% | 0% | 0% |
| Safe bursts shut down | 5.3% | **4.0%** | 81.8% | 60.6% | 34.4% |

The alarm shuts down so little because it does so little: no setting of it is safe. "Delayed + alarm" is off when either one says off, and both were tuned together. The whole table is in `results/final_table.csv`.

## How fast?

**ThermaGuard is the slowest of the four safe methods.** That is the price for waiting to see how hot the MOSFET really gets. Middle of the runs, full errors, warm / cold start:

| Fault | Junction at 175 °C after | **ThermaGuard** | Delayed limit | Delayed + alarm | Outside alarm |
|---|---|---|---|---|---|
| 25 W | 372 / 464 s | 138 / 238 s | 1.5 ms | 62 / 168 s | 57 / 164 s |
| 30 W | 264 / 329 s | 94 / 167 s | 1.5 ms | 88 / 160 s | 91 / 161 s |
| 40 W | 107 / 163 s | 29 / 85 s | 1.5 ms | 1.5 ms | 85 / 144 s |
| 60 W | 13 / 49 s | 0.18 / 0.89 s | 1.5 ms | 1.5 ms | 50 / 87 s, **too late** |
| 100 W | 230 / 745 ms | 27 / 101 ms | 1.5 ms | 1.5 ms | 30 / 52 s, **too late** |
| 150 W | 51 / 186 ms | 9.4 / 29 ms | 1.5 ms | 1.5 ms | 24 / 37 s, **too late** |
| 200 W | 23 / 66 ms | 4.4 / 15 ms | 1.5 ms | 1.5 ms | 20 / 30 s, **too late** |
| 300 W | 8.1 / 22 ms | 1.7 / 5.3 ms | 1.5 ms | 1.5 ms | 17 / 23 s, **too late** |

The fixed limit switches off at once.

## Who wins where

| | Winner | Why |
|---|---|---|
| Speed | **Fixed limit** | It doesn't wait for anything |
| Bursts of 1 ms | ThermaGuard, both delayed limits, alarm: tied | Too short for any of them |
| 20 W bursts, up to 10 s | ThermaGuard, delayed + alarm, alarm: tied | The simpler power limits trip on 38%, because of errors in the power reading |
| 30 W up to 10 s, 50 to 100 W for 10 ms | **ThermaGuard** | 0 to 1%. Delayed + alarm: 8% at 30 W, 100% above |
| 50 W for 1 s, 100 W for 0.1 s, 200 W for 10 ms | **ThermaGuard, but not well** | It still trips on 38%, 73% and 52% |
| Anything that comes really near 175 °C, like 75 W for 1 s | Nobody | Every safe method trips on all of them |
| Everything together | **ThermaGuard** | Also with half errors and exact values, and for warm and cold starts alone |

## When is the simple method good enough?

**When the circuit can't produce much power.** Then the delay can be longer. Full errors, all tuned again:

| Largest power | **ThermaGuard** | Delayed + alarm | Delayed limit |
|---|---|---|---|
| 40 W | 0.0% | 2.4% (1.0 s) | 12.5% (1.0 s) |
| 60 W | 10.1% | 24.7% (228 ms) | 40.1% (228 ms) |
| 100 W | 16.3% | 33.3% (19 ms) | 48.8% (19 ms) |
| 150 W | 17.7% | 32.1% (11 ms) | 46.3% (11 ms) |
| 200 W | 18.4% | 48.3% (4.8 ms) | 65.2% (4.8 ms) |
| 300 W | 18.4% | 51.4% (1.5 ms) | 68.3% (1.5 ms) |

At 40 W, a delayed limit plus an alarm is nearly as good and much simpler. I would use that.

## Verilog against Python

| Check | Result |
|---|---|
| Runs decided by the Verilog | 221,203, which is 5.5 billion time steps of 100 µs |
| Faults it missed | **0 of 86,959** |
| Verilog and the Python formula disagree | **22 runs**, all safe ones, all within 0.04 °C of the limit |
| The fast way of running it against the untouched Verilog | 1,000 of 1,000 runs identical, all five pins at every step |
| Runs also played from their very beginning | 40 of 40 give the same decision |

To save time, only the part of a run that matters is played. [TEST_PLAN_FINAL.md](TEST_PLAN_FINAL.md) section 6 says how.

## What surprised me

- **The fifth method is worse than I guessed:** 51%, not 45%. The alarm lets the watts go up from 20 to 31, but the delay must stay at 1.5 ms because of the 300 W fault.
- **The rivals look worse than in the [earlier comparison](EARLIER_COMPARISONS.md)** (delayed limit 55% there). They now have to be safe in the worst corners and from a hot restart too. Without the corners, all improve a little: ThermaGuard 16%, delayed + alarm 50%, delayed 66%. The order stays.
- **The heatsink sensor can fall when the power rises.** It sits beside the MOSFET, so it reads a bit lower while more heat flows. The Python formula with its coarser time steps missed one such peak. The Verilog didn't.

## What it can't show

- **All boards are simulated,** and are the same kind of circuit as ThermaGuard's own model. That helps ThermaGuard most.
- **The percentages depend on the list of bursts.** Another circuit has other bursts.
- No noise on the readings. The rivals are ideal: no rounding, no delay.
- A fuse-like limit with several watts-and-time pairs isn't tested. It should do better than one pair.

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
python3 final_compare.py
cd ..
./run_tests.sh
python3 break_it.py
./run_chip_tests.sh
python3 break_chip.py
./run_closed_loop.sh
./run_cold_start.sh
```

Each one takes about a minute or less on a 4-core computer (`compare_four_repeats.py` and `run_chip_tests.sh` a little more, `run_closed_loop.sh` about two, `run_cold_start.sh` and `cold_start_fix.py` up to five). **`final_compare.py` takes about an hour** and needs a processor with AVX-512, Yosys and Verilator. The scripts after `cd ..` need Icarus Verilog (`apt-get install iverilog`), and `run_cold_start.sh` also needs Verilator (`apt-get install verilator g++`).

| File | What it does |
|---|---|
| `model/final_compare.py` | **The final comparison**, starts all the others below |
| `model/final_bench.py`, `model/final_tune.py` | Its simulated boards, and the tuning rule |
| `model/final_report.py`, `model/final_graph.py` | Its tables and graph |
| `sim/make_farm.py`, `sim/chip_farm.cpp` | Play 512 simulated boards at once on the real Verilog |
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

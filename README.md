# ThermaGuard

ThermaGuard will be a small Verilog chip that predicts when a power MOSFET is about to overheat and shuts it down early.

**Status:** the whole chip is designed in Verilog and passes all its tests in simulation. Two rounds of independent review found two serious problems and nine smaller ones, and all are fixed. It also has a finished [chip layout](LAYOUT.md) that fits into 6 Tiny Tapeout tiles. It wasn't submitted, and nothing here has been tested on real hardware.

| Part | What it answers |
|---|---|
| [The shutdown logic and serial input](#the-shutdown-logic-and-serial-input) | How does the chip decide, and does the whole thing work? |
| [**The final comparison**](#the-final-comparison) | Does ThermaGuard beat four other ways to protect a MOSFET? |
| [The thermal filter](#the-thermal-filter-in-verilog) | Does the temperature estimate do what Python says? |
| [The model](#the-model) | How the temperature model works, and how it was checked |
| [**The demo page**](demo/README.md) | Change the power yourself and see what all five methods do |
| [**LAYOUT.md**](LAYOUT.md) | Does it fit on a real chip, and is it fast enough? |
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

No logic can shorten the first part. So the limit must leave room for it. **Settings alone fixed it, and the logic stayed as it was.** The price is 11 points more false shutdowns (19% before, 30% now). A chip that decides the moment a message arrives would win back only 2 of them, so I didn't change the Verilog for that (`results/growing_variants.txt`).

**Settings for a better known board.** The default is made for an unknown one, so it pays to measure the board and send a better setting over the serial input:

| How well do the chip's values fit? | Limit | Margin | Safe bursts shut down |
|---|---|---|---|
| Unknown (the default) | 141.5 °C | 5/8 | 29.7% |
| Errors half as big | 151.5 °C | 3/8 | 18.1% |
| Exact | 152 °C | 0/8 | 8.7% |

**The downside of the default:** on a board that matches exactly it shuts down 34% of the safe bursts. The right setting makes that 9%.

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
| Tests 1 to 20, 26 to 28 and 32, through the real pins, against the whole chip in Python | **24 of 24 pass** |
| Clocks on which all five outputs were compared | 81,484,026, with **0 wrong** |
| Shutdowns / switch-ons / refused messages in them | 450 / 461 / 1,937 |
| Test 21, reset with a stopped clock | **Passes**, 328 checks |
| Tests 22 to 25, with a simulated MOSFET that really heats and cools | **8 of 8 stories pass** |
| Test 29, cold starts of up to 37 s at 40, 25 and 0 °C air | **8 of 8 pass.** Hottest junction 157.9 °C, limit 175 °C |
| Six of those boards with the limits from before the review | 6 of 6 overheat (176.5 to 180.7 °C), as they must |
| Test 30, the chip exactly as it gets built | **Passes** |
| Test 31, a slow fault that jumps to 300 W at the worst moment, with a lost message | **8 of 8 pass.** Hottest junction 173.8 °C |
| The second review's five cases with the settings from before | 5 of 5 overheat (182.6 to 191.0 °C), as they must |
| Bugs put in on purpose, 25 of them from the reviews | **75 of 75** caught |
| Every possible reading, slipped by 1 to 7 bits | 0 accepted. With the first message format, 15.9 million slips became settings |
| The filter's own 14 tests, unchanged | **14 of 14 pass** |
| The finished gates from the layout against the Verilog, 43 million clocks | **11 of 11 pass**, 0 wrong |

The real output is in `results/`: [`chip_test_output.txt`](results/chip_test_output.txt), [`closed_loop_output.txt`](results/closed_loop_output.txt), [`cold_start_output.txt`](results/cold_start_output.txt), [`growing_test_output.txt`](results/growing_test_output.txt), [`chip_broken_on_purpose.txt`](results/chip_broken_on_purpose.txt) , [`slip_check.txt`](results/slip_check.txt) and [`partial_slip.txt`](results/partial_slip.txt).

**What the tests don't cover**

- **Real metastability.** The input flip-flops are there for it, but a normal simulation can't show it. A test may not notice one taken away.
- Timing. The layout tools calculated it: 10 MHz is fine ([LAYOUT.md](LAYOUT.md)).
- The Python chip model and the Verilog come from the same author. The reviewer wrote a second, separate judge. It found 0 differences in 40 million clocks of version 2, and the gates from Yosys behaved the same. Since then only the two default numbers have changed.
- Every simulated MOSFET, the reviewer's too, is the same kind of circuit as the filter.
- The closest call is only 1.2 °C below 175 °C. That is by design: the limit sits just under the worst corner. Errors larger than the assumed ranges are not covered.
- Most tests use a shorter time step and a shorter wait to save time. Tests 1, 30 and 31 use the real 1,000 clocks and 16,384 steps.
- Reset release exactly on a clock edge, and bits flipped inside the chip (radiation, supply dips).

**Size:** Yosys counts 7,461 simple gates, of which the filter alone is about 6,000. The layout needs 6 tiles.

# The final comparison

**ThermaGuard wins in simulation, by the rule written down before the run.** It misses no fault, and it shuts down 29.7% of the safe bursts. The best rival, a delayed limit together with the outside alarm, shuts down 81.4%.

![Suddenly growing faults missed and safe bursts shut down, for all five methods](figures/final_comparison.png)

- **New since the second review:** every method must now also survive a slow fault that suddenly grows to 300 W. That made four of them worse, ThermaGuard too: 18.6% before, 29.7% now.
- **New boards:** all five were tuned on one set of boards and scored on 2,000 others.
- **Real Verilog:** ThermaGuard's answers in the first table come from the Verilog, through its pins.
- **Same rule for all:** never miss a fault on the tuning boards or in their 512 worst corners, then make as few false shutdowns as possible.

## The table: safe against sudden jumps

| | Outside alarm | **ThermaGuard** | Fixed limit | Delayed limit | Delayed + alarm |
|---|---|---|---|---|---|
| **Full errors** | | | | | |
| *Setting now* | *91 °C* | *141.5 °C, 5/8* | *18.25 W* | *13.25 W for 0.6 ms* | *21.5 W for 0.1 ms, or 101.5 °C* |
| Ordinary faults missed | 86.78% | **0%** | 0% | 0% | 0% |
| Suddenly growing faults missed | 77.49% | **0%** | 0% | 0% | 0% |
| **Safe bursts shut down** | 1.2% | **29.7%** | 100.0% | 100.0% | 81.4% |
| Same, warm / cold start | 1.4 / 1.1% | **37.5 / 22.0%** | 100.0 / 100.0% | 100.0 / 100.0% | 80.6 / 82.2% |
| Safe lasting 25 and 30 W loads shut down | 80% | **93%** | 100% | 100% | 100% |
| **Half errors** | | | | | |
| *Setting now* | *87.5 °C* | *151.5 °C, 3/8* | *20.5 W* | *12.75 W for 1.3 ms* | *31 W for 0.1 ms, or 97 °C* |
| Ordinary faults missed | 81.80% | **0%** | 0% | 0% | 0% |
| Suddenly growing faults missed | 60.62% | **0%** | 0% | 0% | 0% |
| **Safe bursts shut down** | 2.3% | **18.1%** | 82.5% | 78.4% | 66.5% |
| Same, warm / cold start | 2.7 / 1.8% | **23.2 / 13.1%** | 81.8 / 83.1% | 77.3 / 79.4% | 65.1 / 67.9% |
| Safe lasting 25 and 30 W loads shut down | 99% | **82%** | 100% | 100% | 86% |
| **Exact values** (1 board) | | | | | |
| *Setting now* | *84 °C* | *152 °C, 0/8* | *23.5 W* | *12 W for 2.8 ms* | *30.25 W for 1.2 ms, or 85.5 °C* |
| Ordinary faults missed | 65.91% | **0%** | 0% | 0% | 0% |
| Suddenly growing faults missed | 53.21% | **0%** | 0% | 0% | 0% |
| **Safe bursts shut down** | 5.3% | **8.7%** | 81.8% | 75.7% | 52.5% |

- **The alarm** can't be made safe at any setting. It keeps the one from before.
- **The delayed limit alone is now useless.** During its delay it is blind, and a jump can come at any moment. So its watts had to go down to 13.25 W, and it trips on every burst.
- **Delayed + alarm** has a delay of only 0.1 ms left. It is nearly a fixed limit.
- **The fixed limit** reacts at once, so jumps don't hurt it. But I had never tried it with a load just below its watts (bug 33). Now it is safe for that too, and trips on every burst.
- **ThermaGuard pays most for loads that last.** It now switches off 93% of the safe 25 and 30 W loads that never end. Before, it was 59%.
- "Delayed + alarm" is off when either one says off, and both were tuned together. The whole table is in `results/final_table.csv`.

## The same five without sudden jumps

So that nobody has to guess what changed: tuned as in the last comparison, scored on the same new boards.

| | Outside alarm | **ThermaGuard** | Fixed limit | Delayed limit | Delayed + alarm |
|---|---|---|---|---|---|
| **Full errors** | | | | | |
| *Old setting* | *91 °C* | *171 °C, 6/8* | *20.25 W* | *20.25 W for 1.5 ms* | *31 W for 1.5 ms, or 92 °C* |
| Safe bursts shut down | 1.2% | **18.6%** | 88.4% | 68.5% | 51.5% |
| Growing faults missed, jump at the worst moment | 62.50% | **0.54%** | 0.00% | 1.03% | 0.33% |
| Boards that some fault can push over 175 °C | 2000 | **750** | 13 | 1952 | 1994 |
| **Half errors** | | | | | |
| *Old setting* | *87.5 °C* | *171 °C, 3/8* | *21 W* | *20.75 W for 2.4 ms* | *31 W for 2.4 ms, or 106 °C* |
| Safe bursts shut down | 2.3% | **10.9%** | 81.5% | 59.8% | 47.5% |
| Growing faults missed, jump at the worst moment | 43.38% | **4.64%** | 0.00% | 2.19% | 2.06% |
| Boards that some fault can push over 175 °C | 2000 | **1964** | 0 | 2000 | 2000 |
| **Exact values** | | | | | |
| *Old setting* | *84 °C* | *165 °C, 0/8* | *23.75 W* | *20.25 W for 3.9 ms* | *50.25 W for 3.9 ms, or 90 °C* |
| Safe bursts shut down | 5.3% | **4.0%** | 81.8% | 60.6% | 34.4% |
| Growing faults missed, jump at the worst moment | 32.62% | **36.05%** | 0.00% | 2.45% | 0.49% |

- **With these old settings, no method that waits is safe.** The last row counts how many of the 2,000 boards can be pushed over 175 °C by at least one of the growing or ordinary faults.
- **ThermaGuard was not better here.** On half-error and exact boards its old settings missed more of the worst-moment jumps than the delayed limits did, because they left the least room.
- Here ThermaGuard's bursts come from the Python formula. Its growing faults come from the Verilog.

**How the growing faults were scored:** 8 per board, first 12 to 80 W, then a jump to 60 to 300 W. Half of the jumps come at the worst moment for the method, half at a random one. Half of them lose a message at the jump. The four rivals react without any delay of their own, which is better than real parts. The plan is in [TEST_PLAN_GROWING.md](TEST_PLAN_GROWING.md), the numbers in `results/growing_table.csv`.

## How fast?

**ThermaGuard is slower than the power limits.** It waits to see how hot the MOSFET really gets. Middle of the runs, full errors, warm / cold start:

| Fault | Junction at 175 °C after | **ThermaGuard** | Delayed limit | Delayed + alarm | Outside alarm |
|---|---|---|---|---|---|
| 25 W | 411 / 487 s | 15 / 123 s | 0.6 ms | 0.1 ms | 60 / 167 s |
| 30 W | 257 / 346 s | 18 / 99 s | 0.6 ms | 0.1 ms | 90 / 173 s |
| 40 W | 110 / 161 s | 411 ms / 46 s | 0.6 ms | 0.1 ms | 85 / 140 s |
| 60 W | 14 / 49 s | 59 / 398 ms | 0.6 ms | 0.1 ms | 51 / 86 s, **too late** |
| 100 W | 235 / 754 ms | 13 / 61 ms | 0.6 ms | 0.1 ms | 31 / 53 s, **too late** |
| 150 W | 53 / 180 ms | 4.5 / 21 ms | 0.6 ms | 0.1 ms | 24 / 37 s, **too late** |
| 200 W | 23 / 69 ms | 2.1 / 11 ms | 0.6 ms | 0.1 ms | 20 / 30 s, **too late** |
| 300 W | 8.2 / 23 ms | 1.1 / 3.7 ms | 0.6 ms | 0.1 ms | 16 / 23 s, **too late** |

The fixed limit switches off at once.

## Who wins where

Full errors, with the settings of today:

| | Winner | Why |
|---|---|---|
| Speed | **Fixed limit** | It doesn't wait for anything |
| 20 W bursts, up to 10 s | ThermaGuard, delayed + alarm, alarm: tied | The two simpler power limits trip on all of them |
| 30 W up to 0.1 s, 50 to 100 W up to 10 ms | **ThermaGuard** | 0 to 19%. Every safe rival: 100% |
| 50 W for 1 s, 100 W for 0.1 s, 200 W for 10 ms | **ThermaGuard, but badly** | It still trips on 69%, 88% and 70% |
| Safe 25 and 30 W loads that never end | Nobody | ThermaGuard trips on 93%, the power limits on all, even the alarm on 80% |
| Anything that comes really near 175 °C, like 75 W for 1 s | Nobody | Every safe method trips on all of them |
| Everything together | **ThermaGuard** | Also with half errors and exact values, and for warm and cold starts alone |

## When is the simple method good enough?

**When the circuit can't produce much power.** Full errors, all tuned again, sudden jumps up to that power included:

| Largest power | **ThermaGuard** | Delayed + alarm | Delayed limit |
|---|---|---|---|
| 40 W | 0.0% | 2.3% (1.0 s) | 12.6% (1.0 s) |
| 60 W | 10.4% | 45.6% (11 ms) | 67.0% (35 ms) |
| 100 W | 18.6% | 62.3% (1.1 ms) | 81.1% (7.5 ms) |
| 150 W | 22.2% | 62.6% (1.1 ms) | 79.2% (2.3 ms) |
| 200 W | 25.0% | 78.1% (1.9 ms) | 78.1% (1.2 ms) |
| 300 W | 29.6% | 81.4% (0.1 ms) | 100.0% (0.6 ms) |

At 40 W, a delayed limit plus an alarm is nearly as good and much simpler. I would use that. The times are the longest delays that are still safe. (The plan has no jumps to less than 60 W, so the 40 W row has none.)

## Verilog against Python

| Check | Result |
|---|---|
| Ordinary runs decided by the Verilog | 221,203, which is 5.3 billion time steps of 100 µs |
| Faults it missed | **0 of 86,585** |
| Verilog and the Python formula disagree | **19 runs**, all safe ones, all within 0.07 °C of the limit |
| Growing faults decided by the Verilog, settings of today | 48,000. It missed **0**, and the formula agrees every time |
| The same with the old settings | 48,000. The formula disagrees in 67, where one reading more or less decides |
| The fast way of running it against the untouched Verilog | 1,000 of 1,000 ordinary runs identical, all five pins at every step |
| Runs also played from their very beginning | 40 of 40 give the same decision |

To save time, only the part of a run that matters is played. [TEST_PLAN_FINAL.md](TEST_PLAN_FINAL.md) section 6 says how. In the growing faults the chip runs with its real 1,000 clocks per step, and every message just misses a step.

## What surprised me

- **One moment of blindness costs a lot.** ThermaGuard needs up to 326 µs to react. Leaving room for that took the limit from 171 down to 141.5 °C.
- **It cost ThermaGuard more than I guessed.** The plan says about 150 °C and 25%. It became 141.5 °C and 29.7%.
- **It cost the rivals even more,** because the delay is all that the delayed methods have. So the lead grew.
- **The heatsink sensor can fall when the power rises.** It sits beside the MOSFET, so it reads a bit lower while more heat flows.

## What it can't show

- **All boards are simulated,** and are the same kind of circuit as ThermaGuard's own model. That helps ThermaGuard most.
- **The percentages depend on the list of bursts.** Another circuit has other bursts.
- **Jumps to more than 300 W** aren't covered, and neither are two lost messages right at a jump.
- No noise on the readings. The rivals are ideal: no rounding, no reaction time.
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
- These 14 tests run on the Verilog. The finished gates and the timing are checked in [LAYOUT.md](LAYOUT.md).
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
python3 partial_slip.py
python3 final_compare.py
cd ..
./run_tests.sh
python3 break_it.py
./run_chip_tests.sh
python3 break_chip.py
./run_closed_loop.sh
./run_cold_start.sh
./run_growing.sh
./run_tiny_tapeout.sh
python3 break_wrapper.py
./run_gates.sh
./run_gates_start.sh
python3 break_gates.py
./run_demo_tests.sh
python3 demo/check_in_browser.py
```

Each one takes about a minute or less on a 4-core computer (`compare_four_repeats.py` and `run_chip_tests.sh` a little more, `run_closed_loop.sh` about two, `run_cold_start.sh`, `run_growing.sh` and `cold_start_fix.py` up to five). **`final_compare.py` takes about two hours** and needs a processor with AVX-512, Yosys and Verilator. The scripts after `cd ..` need Icarus Verilog (`apt-get install iverilog`), and `run_cold_start.sh`, `run_growing.sh` and the three gate scripts also need Verilator (and Yosys for the gates) (`apt-get install verilator g++`). `run_demo_tests.sh` takes about six minutes and needs Node.js and what `final_compare.py` needs. `check_in_browser.py` needs `webkit2gtk-driver` and `xvfb`.

| File | What it does |
|---|---|
| `model/final_compare.py` | **The final comparison**, starts all the others below |
| `model/final_bench.py`, `model/final_tune.py` | Its simulated boards, and the tuning rule |
| `model/final_report.py`, `model/final_graph.py` | Its tables and graph |
| `sim/make_farm.py`, `sim/chip_farm.cpp` | Play 512 simulated boards at once on the real Verilog |
| `model/growing.py`, `model/growing_tune.py`, `model/growing_compare.py` | Faults that suddenly grow: what they need, the tuning with them, and the scoring |
| `model/growing_reset.py`, `model/growing_variants.py` | Extra checks: a jump right after a reset, and what faster logic would buy |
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
| `model/slip_check.py`, `model/partial_slip.py` | Whole and partly slipped messages: which ones are refused |
| `model/chip_model.py` | The whole chip in Python, the judge of tests 1 to 20 |
| `model/make_chip_vectors.py`, `model/make_loop_vectors.py`, `model/make_growing_vectors.py` | Write the test files for the whole chip |
| `rtl/thermaguard.v` | **The whole chip**: reset, time step, wiring |
| `rtl/serial_in.v`, `rtl/thermal_filter.v`, `rtl/shutdown.v` | Its three blocks |
| `tb/tb_thermal_filter.v` | Checks the filter |
| `tb/tb_thermaguard.v`, `tb/tb_reset_no_clock.v`, `tb/tb_closed_loop.v`, `tb/tb_growing.v` | Check the whole chip |
| `run_tests.sh`, `break_it.py` | The filter: run its tests, and prove that they can fail |
| `src/`, `info.yaml`, `docs/info.md`, `test/`, `.github/workflows/` | What Tiny Tapeout's template needs, with the wrapper around the chip |
| `layout/` | The results of the layout: gates, picture, timing |
| `tb/tb_tiny_tapeout.v`, `run_tiny_tapeout.sh`, `break_wrapper.py` | Check the wrapper |
| `run_gates.sh`, `run_gates_start.sh`, `break_gates.py`, `model/look_inside.py` | Check the finished gates |
| `run_chip_tests.sh`, `break_chip.py`, `run_closed_loop.sh`, `run_cold_start.sh`, `run_growing.sh` | The same for the whole chip |
| `demo/`, `model/make_demo.py`, `model/test_demo.py`, `run_demo_tests.sh` | The demo page, the program that builds it, and its checks |
| `data/` | Points read from the datasheet curve |
| `results/` | All output tables. `results/without_growing_faults/` has those of the comparison before |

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

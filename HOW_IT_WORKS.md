# How the chip works

[Back to the short version](README.md)

1. [The shutdown logic and serial input](#the-shutdown-logic-and-serial-input)
2. [Tests](#tests)
3. [The thermal filter](#the-thermal-filter-in-verilog)

## The shutdown logic and serial input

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

### Pins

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

### The margin on the rise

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

#### Cold starts: why a margin on the rise

It was compared with one even lower fixed limit, on 2,000 new boards. These are the settings of version 2, before faults could grow:

| Safe bursts shut down, 0 to 40 °C air | Lower fixed limit | **Margin on the rise** |
|---|---|---|
| Unknown board (full errors) | 40% (97.5 °C), and 4.5% of the healthy boards | **18%** (171 °C, 6/8) |
| Half errors | 19% (125.5 °C) | **11%** (171 °C, 3/8) |
| Exact board | 4% (165 °C) | 4% (165 °C, 0/8, the same) |

Both missed no fault. The full table is in `results/cold_start_fix.csv`.

#### Sudden jumps: why the limit had to come down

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

### When something goes wrong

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

### Tests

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
- The Python chip model and the Verilog come from the same author. The reviewer wrote a second, separate judge. It found 0 differences in 40 million clocks of version 2, and the gates from Yosys behaved the same. Since then the two default numbers and the reset have changed, and the reviewer hasn't seen the new reset or the wrapper for Tiny Tapeout. After that change, all 269,203 runs of the final comparison were played again and gave the same answers.
- Every simulated MOSFET, the reviewer's too, is the same kind of circuit as the filter.
- The closest call is only 1.2 °C below 175 °C. That is by design: the limit sits just under the worst corner. Errors larger than the assumed ranges are not covered.
- Most tests use a shorter time step and a shorter wait to save time. Tests 1, 30 and 31 use the real 1,000 clocks and 16,384 steps.
- Reset release exactly on a clock edge, and bits flipped inside the chip (radiation, supply dips).

**Size:** Yosys counts 7,461 simple gates, of which the filter alone is about 6,000. The layout needs 6 tiles.

## The thermal filter in Verilog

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

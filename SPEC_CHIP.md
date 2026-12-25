# SPEC: shutdown logic and serial input

This turns the tested thermal filter into a complete chip: readings come in over three wires, and one pin says whether the MOSFET may be on.

**Written before the Verilog,** which is now built and passes every test in section 9. Section 10 lists what changed on the way. The filter itself has its own spec, [SPEC.md](SPEC.md), and isn't changed.

| Key number | Default | Can be changed over the serial input |
|---|---|---|
| Shutdown limit | **120.0 °C** estimated junction | Yes, up to 175 °C |
| Restart temperature | **90.0 °C** estimated junction | Yes, anything below the limit |
| Shortest time off | **1.6384 s** | No |
| Missing readings | Off after 2 time steps in a row without one | No |

## 1. The parts

| Part | File | Job |
|---|---|---|
| Serial input | `rtl/serial_in.v` | Collects 48 bits, checks them, passes on only good messages |
| Thermal filter | `rtl/thermal_filter.v` | Power + heatsink → estimated junction temperature (unchanged) |
| Shutdown logic | `rtl/shutdown.v` | Decides on or off |
| Whole chip | `rtl/thermaguard.v` | Reset, the 100 µs clock tick, and the wiring |

## 2. Pins

| Pin | Direction | Meaning |
|---|---|---|
| `clk` | in | 10 MHz |
| `rst_n` | in | Reset, active low |
| `cs_n` | in | Low while a message is being sent |
| `sck` | in | Serial clock |
| `mosi` | in | Serial data |
| `drive_on` | **out** | **1 = the MOSFET may be on. 0 = shut down** |
| `too_hot` | out | The last shutdown was for temperature. Goes away at the restart |
| `no_data` | out | Readings are missing |
| `bad_frame` | out | The last message was refused |
| `clipped` | out | From the filter: a reading or the estimate was at its top |

`drive_on` = 0 with `too_hot` = 0 and `no_data` = 0 means the chip is waiting out its 1.6 s after a reset or a data loss.

**Does it fit Tiny Tapeout?** Yes for pins. [Tiny Tapeout's own page](https://tinytapeout.com/specs/gpio) (read 25 Dec 2026) gives every design 8 inputs, 8 outputs, 8 two-way pins, plus `clk` and `rst_n`. This chip needs 3 inputs and 5 outputs. Without the serial input the readings alone would need 29 inputs. Whether the *area* fits is a separate, later question.

**Outside the chip**, on a real board:
- `drive_on` goes to a gate driver, with a resistor that pulls the gate down. An unpowered chip can't hold a pin low, so the resistor has to. TI says the same for its [UCC21520](https://ti.com/document-viewer/UCC21520/datasheet/GUID-A1EC10CD-4789-4C5C-B99F-8E8FCF49E608) driver.
- `rst_n` must be low while the power comes up.

## 3. The serial message

It is plain SPI, mode 0, one direction only. Tiny Tapeout's [pin advice](https://www.tinytapeout.com/specs/pinouts) says a design that only receives can leave out the return wire.

- `cs_n` goes low, 48 bits follow, `cs_n` goes high. Highest bit first.
- The chip reads `mosi` when `sck` rises. The sender changes it when `sck` falls.

| Bits | 8 | 16 | 16 | 8 |
|---|---|---|---|---|
| **Reading** | `0x01` | Power, 1/64 W | Heatsink, 1/16 °C, signed | Check byte |
| **Settings** | `0x02` | Limit, 1/64 °C, signed | Restart temperature, 1/64 °C, signed | Check byte |

**The check byte** is CRC-8 with polynomial 0x07, starting from 0, the one [SMBus](https://www.analog.com/en/resources/design-notes/how-to-use-packeterror-checking-to-secure-your-temperature-reading.html) uses. It is a remainder of a division, so a changed bit changes it. For messages this short it catches every error of up to 3 wrong bits ([Koopman's table](https://users.ece.cmu.edu/%7Ekoopman/crc/crc8.html): good up to 119 data bits, this has 40). Random rubbish of exactly 48 bits still gets past it 1 time in 256, and then the first byte must match too.

**A message counts only if everything is right:**

| Problem | What happens |
|---|---|
| Too few or too many bits, or broken off | Refused |
| Check byte wrong (noise) | Refused |
| Unknown first byte. A wire stuck at 0 or 1 gives `0x00` or `0xFF` | Refused |
| Heatsink reading outside −55 to 150 °C | Refused. That is the [sensor's rated range](https://www.vishay.com/docs/29092/ntcalug01a.pdf), so a broken wire or a short must be the reason |
| Limit above 175 °C | Refused. It is the [MOSFET's absolute maximum](https://www.vishay.com/docs/91291/irfz44.pdf) |
| Restart temperature at or above the limit | Refused, both values |

- **Refused means nothing changes** except `bad_frame` = 1. A refused reading counts as a missing one. `bad_frame` clears with the next good message.
- **Settings always arrive as a pair,** so the chip can never hold a new limit with an old restart temperature.

**Speed:** `sck` up to 2 MHz, so high and low last at least 250 ns each. `cs_n` must go low at least 250 ns before the first rising `sck`, stay low 250 ns after the last falling one, and stay high for at least 500 ns. One message takes about 25 µs, so a reading and a setting both fit into 100 µs.

**Into the chip's clock:** `sck` and `cs_n` can change at any moment, even exactly on the clock edge, where a flip-flop may hesitate. Each line passes through two flip-flops first, the [usual cure](https://people.ece.ubc.ca/edc/7660.jan2018/lec11.pdf). The edges are found after that. `mosi` takes the same path, so it stays in step. A message counts 2 clocks after the one that first saw `cs_n` high.

## 4. The time step belongs to the chip

The filter's constants are only right for steps of exactly 100 µs. If every message started a step, a sender at half speed would make the filter heat up at half speed. It would read low, and nobody would notice.

So the chip counts 1,000 of its own clocks and then steps the filter with the newest reading.

| Sender | Effect |
|---|---|
| One message is lost | The last reading is used again |
| 2 steps in a row with no new reading | Shutdown |
| Two readings within one step | The **higher power** and the newest temperature are used, so a short spike can't get lost |
| Slower than one reading every 200 µs | Shutdown |

**Why 2 steps?** One lost message is likely (noise), two in a row means trouble. The MOSFET is then without a fresh reading for at most 300 µs. In that time a 300 W fault adds about 17 °C.

## 5. When is it on?

**One rule for off, one for on.** After each step:

| | Condition |
|---|---|
| **Off** | Estimate at or above the limit, **or** `clipped`, **or** readings missing, **or** reset |
| **On again** | All of these are gone for 1.6384 s without a break, **and then** the estimate is below the restart temperature |

- `clipped` means the real value may be higher than the estimate, so the chip assumes the worst.
- The delay from a tick to a decision is 14 clocks (1.4 µs). Waiting for the tick adds up to 100 µs.

**Why wait 1.6 s?** Two reasons:

1. **After a reset the filter doesn't know how hot the MOSFET was.** It starts at the heatsink temperature. With the MOSFET off, that slowly becomes true. In the worst of 1,000 simulated boards, a junction at 175 °C is 135 °C above the heatsink at the reset, and 7.5 °C after 1.6 s. By then it no longer changes which limit is needed. With almost no wait, a reset during a 300 W fault takes the worst board to 161 °C instead of 136 °C.
2. **It can't chatter.** Without it, a lasting 300 W fault would switch on and off hundreds of times a second. A real part does the same: TI's [TPS2597](https://www.ti.com/document-viewer/lit/html/SLVSGG5D/GUID-50BE1302-C78B-419E-8E0C-8EB350987AED) waits until it has cooled and then for a fixed delay.

1.6384 s is 16,384 steps, five times the filter's slowest memory (0.33 s), and a 14-bit counter does it.

**Want it to stay off after one shutdown?** Set the restart temperature to −512 °C. It then stays off until a reset.

## 6. Why 120 °C and 90 °C

These are the values for a chip that nobody has set up. So they have to be safe for a board whose real values differ a lot from the filter's ("full errors" in [TEST_PLAN.md](TEST_PLAN.md)).

**The comparison's own limit, 136.5 °C, is not safe enough here.** I found this while choosing the default. The comparison always starts from a warm board. This chip restarts by itself and may also start cold. With a cold heatsink, more of the 175 °C sits inside the MOSFET, where the filter's values are least certain.

| Limit | Worst single fault missed from a cold start, 40 °C air | Safe bursts shut down, warm / cold start |
|---|---|---|
| 136.5 °C | **16.5% of boards** (63 W) | 24% / 6% |
| **120 °C** | 0% (the lowest that was needed: 120.9 °C) | 44.5% / 14% |
| 115 °C | 0% | 52% / 18% |
| *Delayed power limit, for comparison* | *0%* | *55% / 59%* |

All with full errors, from `results/default_limits.csv`.

- **The price is real:** more false shutdowns. Someone who measured their board can set a higher limit. The comparison's values are 136.5, 151.0 and 169.8 °C for full, half and no errors, all for a **warm** start. With half errors, a cold start needs 141 °C or less.
- **At 25 °C air, 120 °C isn't quite enough:** 0.6% of boards at 65 W. Use 115 °C there.

**90 °C restart:** the hottest healthy heatsink reading of 1,000 boards is 87.7 °C, plus the 2 °C gap that every threshold in this project gets, rounded up. Any lower and a healthy warm board might have to cool down before it may restart. After the restart, a healthy load brings the estimate to at most about 105 °C, well below 120.

## 7. Reset

| Moment | What happens |
|---|---|
| `rst_n` goes low | `drive_on` goes to 0 **at once, even if the clock has stopped** |
| While it is low | `drive_on` = 0, `no_data` = 1, everything else 0 |
| `rst_n` goes high | The chip wakes up two clock edges later, so all parts start together |
| After that | Off until 1.6384 s of unbroken good readings are in, and the estimate is below the restart temperature |
| Settings | Back to 120 °C and 90 °C. **The sender must send its own again.** `no_data` after a reset is the hint |

So a reset can only ever turn the MOSFET off. A reset pulse too short for the clock to see still counts.

## 8. What the chip can't notice

| Danger | Why |
|---|---|
| A loose heatsink sensor that still gives a believable temperature | It looks like a cool heatsink |
| A sender that repeats the same old reading forever | Every message is valid |
| A wrong but believable power reading | Same |
| Its own clock stopping while the MOSFET is on | Nothing inside moves any more, so `drive_on` stays 1. Only an outside watchdog can catch that |
| Its own clock at the wrong speed | The filter then runs too fast or too slow |
| A MOSFET that is broken and stays on | Pulling its gate low no longer helps |
| Settings that are valid but wrong for the board | A limit of 175 °C is accepted |

## 9. How it is tested, listed before the Verilog

**Two judges, both going through the real pins:**

1. **`model/chip_model.py`**, the whole chip in Python, written from this page. It gets the same wire changes, in nanoseconds, and says when each output pin must change. The testbench compares all five outputs **on every clock**, and the filter's estimate at every step.
2. **A simulated MOSFET in the testbench.** It really heats up when `drive_on` is 1 and really cools when it is 0. Here the pass mark is physical: the junction must stay below 175 °C.

To keep the run short, most tests use a time step of 500 clocks and a wait of 40 steps. Tests marked **R** use the real 1,000 and 16,384.

| # | Test | What it could catch |
|---|---|---|
| 1 | **R** Reset, 1.6384 s, switch on, 100 W fault, shutdown | Wrong real numbers |
| 2 | Healthy load and safe bursts | Shutting down for nothing |
| 3 | Faults of 40 to 300 W, wait, restart, fault again | Missing a fault, restarting too early |
| 4 | Estimate exactly at the limit and one step below. Same for the restart temperature | "At or above" mixed up with "above" |
| 5 | Load that hovers around the limit | Chattering |
| 6 | Settings changed while running: lower, higher, lowest possible | Old or half-changed settings |
| 7 | Settings that must be refused | Restart at or above the limit, limit above 175 °C |
| 8 | 1, 2, 3 or many readings missing | A shutdown too early, too late or never |
| 9 | Messages of 0 to 100 bits | A wrong length that counts |
| 10 | Every single wrong bit, and random double and triple ones | Check byte |
| 11 | Unknown first bytes, all 256 | Same |
| 12 | Heatsink and settings at the edges of their ranges | Comparisons, signs |
| 13 | A message that ends on every clock around a tick, one or two per step | Lost readings, the "higher power" rule |
| 14 | Sender at 99%, 101%, 200%, 51% and 49% of the right speed | Trusting the sender's time |
| 15 | Spikes on all three wires, short and long | Noise |
| 16 | Reset at every clock of a step, and at every bit of a message | Leftovers |
| 17 | Reset pulses shorter than a clock | A half-finished reset |
| 18 | Highest codes: `clipped` | A too-low estimate that is believed |
| 19 | Fastest allowed `sck`, at random moments between clock edges | Timing between the two clocks |
| 20 | Everything at random, fixed seed | What the others miss |
| 21 | Reset with the clock stopped, and power-up with no clock yet | A MOSFET that stays on |
| 22 | Closed loop: healthy, then a fault that never goes away. Designed board and worst boards, warm and cold | Anything that matters in the end |
| 23 | Closed loop: a reset at the hottest moment | Filter that reads low after a reset |
| 24 | Closed loop: the sender dies in the middle of a fault | Missing readings |
| 25 | Closed loop: the fault goes away | It must come back on, and stay on |

Every test has a minimum number of comparisons, shutdowns and restarts it must reach, so an empty test fails. All 14 filter tests run again, unchanged.

**Result:** all 25 pass, and so do the 14 filter tests. The real output is in `results/chip_test_output.txt` (1 to 20), `results/closed_loop_output.txt` (21 to 25) and `results/verilog_test_output.txt` (filter).

## 10. What changed after the first version of this page

| What | Why |
|---|---|
| Three small numbers in sections 3, 4 and 5 (2 clocks, 17 °C, 14 clocks) | I had counted or estimated them slightly wrong. The behaviour is the same |
| Test 17 also checks the default settings, one count away from each | Breaking the default limit on purpose wasn't noticed (bug 18 in [BUGS.md](BUGS.md)) |
| Test 8 also sends settings without any readings | Settings must not count as readings |
| Test 9 stops at 100 bits, tests 22 to 25 use a time step of 300 clocks | Only to save simulation time |

No rule, default or pass mark was changed, and no test was loosened.

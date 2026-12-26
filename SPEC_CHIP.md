# SPEC: shutdown logic and serial input

This turns the tested thermal filter into a complete chip: readings come in over three wires, and one pin says whether the MOSFET may be on.

**Version 3,** after two rounds of independent review. Section 10 lists what changed. The Verilog is built and passes every test in section 9. The filter itself has its own spec, [SPEC.md](SPEC.md), and isn't changed.

| Key number | Default | Can be changed over the serial input |
|---|---|---|
| Shutdown limit | **141.5 °C** cautious temperature | Yes, up to 175 °C |
| Margin | **5/8** of the rise above the heatsink | Yes, 0/8 to 15/8 |
| Restart temperature | **90 °C** cautious temperature | Yes, anything below the limit |
| Shortest time off | **1.6384 s** | No |
| Missing readings | Off after 2 time steps in a row without one | No |
| Air temperature it is made for | **0 to 40 °C** | |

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
| `too_hot` | out | The last time the MOSFET was switched off, it was for temperature (or `clipped`). Goes away at the restart |
| `no_data` | out | Readings are missing |
| `bad_frame` | out | The last message was refused |
| `clipped` | out | From the filter: a reading or the estimate was at its top |

`drive_on` = 0 with `too_hot` = 0 and `no_data` = 0 means the chip is waiting after a reset or a data loss.

**Does it fit Tiny Tapeout?** Yes for pins. [Tiny Tapeout's own page](https://tinytapeout.com/specs/gpio) (read 25 Dec 2026) gives every design 8 inputs, 8 outputs, 8 two-way pins, plus `clk` and `rst_n`. This chip needs 3 inputs and 5 outputs. Without the serial input the readings alone would need 29 inputs. The area fits too: 6 tiles, see [LAYOUT.md](LAYOUT.md).

**Outside the chip**, on a real board:
- `drive_on` goes to a gate driver, with a resistor that pulls the gate down. An unpowered chip can't hold a pin low, so the resistor has to. TI says the same for its [UCC21520](https://ti.com/document-viewer/UCC21520/datasheet/GUID-A1EC10CD-4789-4C5C-B99F-8E8FCF49E608) driver.
- `rst_n` must be low while the power comes up.

## 3. The serial message

It is plain SPI, mode 0, one direction only. Tiny Tapeout's [pin advice](https://www.tinytapeout.com/specs/pinouts) says a design that only receives can leave out the return wire.

- `cs_n` goes low, 48 bits follow, `cs_n` goes high. Highest bit first.
- The chip reads `mosi` when `sck` rises. The sender changes it when `sck` falls.

| Bits | 8 | 16 | 16 | 8 |
|---|---|---|---|---|
| **Reading** | `0xCA` | Power, 1/64 W | Heatsink, 1/16 °C, signed | Check byte |
| **Settings** | `0xF4` | Limit, 1/64 °C, signed | 4 bits margin in eighths, then 12 bits restart temperature, 1/4 °C, signed | Check byte |

**The check byte** is CRC-8 with polynomial 0x07, the one [SMBus](https://www.analog.com/en/resources/design-notes/how-to-use-packeterror-checking-to-secure-your-temperature-reading.html) uses, but starting from 0xFF instead of 0. It is a remainder of a division, so a changed bit changes it. For messages this short it catches every error of up to 3 wrong bits ([Koopman's table](https://users.ece.cmu.edu/%7Ekoopman/crc/crc8.html): good up to 119 data bits, this has 40). Random rubbish of exactly 48 bits still gets past it 1 time in 256, and then the first byte must match too.

**Why 0xCA and 0xF4?** If the chip misses a clock pulse and sees an extra one later, all bits arrive one place too far. With the first version's `0x01` and `0x02`, a slipped reading could become valid settings and raise the limit. The review found that. The new pair is chosen so that:

- after a slip of 1 to 7 bits, either way, neither byte can look like itself or the other one, whatever the data is
- at least 3 bits must be lost or added inside the byte to turn one into the other

`model/slip_check.py` tries every possible reading. Slips of 8 bits or more can still pass by luck, about 1 in 900,000.

**That is only about whole messages.** If a pulse is missed in the middle and a bit is read twice later, only the bits in between move, and only the check byte can notice. `model/partial_slip.py` tried every pair of places in 20,000 messages: 1 in 619 of the changed settings and 1 in 848 of the changed readings get through. That is better than the 1 in 256 of random rubbish, but not never. Repeating the settings regularly repairs it.

**A message counts only if everything is right:**

| Problem | What happens |
|---|---|
| Too few or too many bits, or broken off | Refused |
| Check byte wrong (noise) | Refused |
| Unknown first byte, such as `0x00` or `0xFF` from a stuck wire | Refused |
| Heatsink reading outside −55 to 150 °C | Refused. That is the [sensor's rated range](https://www.vishay.com/docs/29092/ntcalug01a.pdf), so a broken wire or a short must be the reason |
| Limit above 175 °C | Refused. It is the [MOSFET's absolute maximum](https://www.vishay.com/docs/91291/irfz44.pdf) |
| Restart temperature at or above the limit | Refused, all three values |

- **Refused means nothing changes** except `bad_frame` = 1. A refused reading counts as a missing one. `bad_frame` clears with the next good message.
- **Settings always arrive together,** so the chip can never hold a new limit with an old margin.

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

**Why 2 steps?** One lost message is likely (noise), two in a row means trouble. The MOSFET is then without a fresh reading for at most 300 µs. In that time a 300 W fault adds about 19 °C (0.0634 °C/W at 0.283 ms, read from the datasheet curve). **The limit leaves room for that,** see section 6.

## 5. When is it on?

**The cautious temperature.** The filter gives the most likely junction temperature. The chip doesn't compare that with the limit. It first adds a margin:

> rise = estimate − newest heatsink reading (never below 0)
>
> **cautious temperature = estimate + margin × rise**

The heatsink is measured. Only the rise above it is calculated from R and C values, which may be wrong for this board. So the margin belongs on the rise. It is **not** what the junction most likely has. It is what the junction could have if the values are wrong.

| | Heatsink | Estimate | Rise | Cautious, 5/8 |
|---|---|---|---|---|
| Healthy, warm | 82 °C | 97 °C | 15 °C | 106 °C |
| Fault from a cold start | 30 °C | 98 °C | 68 °C | **140.5 °C** |
| Same estimate, warm heatsink | 90 °C | 98 °C | 8 °C | 103 °C |

The chip calculates in steps of 1/512 °C, so the eighths need no rounding. The largest possible sum is about 1,950 °C and fits.

**One rule for off, one for on.** After each step:

| | Condition |
|---|---|
| **Off** | Cautious temperature at or above the limit, **or** `clipped`, **or** readings missing, **or** reset |
| **On again** | None of these for 16,384 steps (1.6384 s) in a row, **and then** the cautious temperature is below the restart temperature |

- `clipped` means the real value may be higher than the estimate, so the chip assumes the worst.
- "Readings missing" always means two steps in a row. A single lost reading doesn't restart the wait.
- While the sender is silent the filter goes on with the last reading, although the MOSFET is off. The estimate can then be far too high, so the chip may stay off longer. That is the safe side.
- The delay from a tick to a decision is 14 clocks (1.4 µs). Waiting for the tick adds up to 100 µs.

**Why wait 1.6 s?** Two reasons:

1. **After a reset the filter doesn't know how hot the MOSFET was.** It starts at the heatsink temperature. With the MOSFET off, that slowly becomes true. In the worst of 1,000 simulated boards, a junction at 175 °C is 135 °C above the heatsink at the reset, and 7.5 °C after 1.6 s. By then it no longer changes which limit is needed. With almost no wait, a reset during a 300 W fault takes a bad board to 157 °C instead of 131 °C.
2. **It can't chatter.** Without it, a lasting 300 W fault would switch on and off hundreds of times a second. A real part does the same: TI's [TPS2597](https://www.ti.com/document-viewer/lit/html/SLVSGG5D/GUID-50BE1302-C78B-419E-8E0C-8EB350987AED) waits until it has cooled and then for a fixed delay.

1.6384 s is 16,384 steps, five times the filter's slowest memory (0.33 s), and a 14-bit counter does it.

**Want it to stay off after one shutdown?** Set the restart temperature to −512 °C. It then stays off until a reset.

## 6. Why 141.5 °C, 5/8 and 90 °C

**First, why a margin on the rise.** Version 1 had one fixed limit of 120 °C. Some boards passed 175 °C from a cold start. Two fixes were compared by a plan saved before the first run, [TEST_PLAN_COLD_START.md](TEST_PLAN_COLD_START.md). On 2,000 new boards a lower fixed limit shut down 40% of the safe bursts, the margin on the rise 18%. So the margin won, with 171 °C and 6/8.

**Then, why the limit came down.** A slow fault can heat the junction until the chip is just about to switch off. If the power then jumps to 300 W, the chip still needs time:

| | Time |
|---|---|
| A reading is the average of 100 µs, so the jump shows fully only in the next one | 100 µs |
| Message, waiting for the chip's next step at worst, decision | 126 µs |
| One lost message | 100 µs |
| **Together** | **326 µs, about 20 °C at 300 W** |

With 171 °C and 6/8 the junction reached 184.5 °C in the second review. The new settings were chosen by [TEST_PLAN_GROWING.md](TEST_PLAN_GROWING.md), also saved before the first run: safe for every jump up to 300 W at any moment, with one lost message, plus 1 °C of room. Then the margin with the fewest false shutdowns.

**Why not faster logic?** Deciding the moment a message arrives saves 100 µs. That would allow 144.5 °C and 28% false shutdowns instead of 141.5 °C and 30%. Not worth a new design (`results/growing_variants.txt`).

**Settings for a better known board**, all safe from a cold start, for jumps to 300 W and for 0 to 40 °C air:

| How well do the chip's values fit? | Limit | Margin | Safe bursts shut down | Before, not safe for jumps |
|---|---|---|---|---|
| Unknown (the default) | **141.5 °C** | **5/8** | 30% | 171 °C, 6/8: 19% |
| Errors half as big | 151.5 °C | 3/8 | 18% | 171 °C, 3/8: 11% |
| Exact | 152 °C | 0/8 | 9% | 165 °C, 0/8: 4% |

**What if the circuit can't produce 300 W?** Then the limit can be higher, for an unknown board with 5/8: 161.5 °C for at most 60 W, 158 °C for 100 W, 153.5 °C for 150 W and 149.5 °C for 200 W. (Tuned in the same way, but only checked in Python.)

"Safe" was tested on random boards **and** on all 512 corners, where every error sits at one end of its range. It covers warm starts, cold starts, hot restarts, and jumps right after a reset (`results/growing_after_reset.txt`).

**Why 0 to 40 °C air?** 0 °C is where commercial-grade parts usually start. 40 °C is the warm enclosure that the whole project uses. Colder than 0 °C is not tested.

**90 °C restart:** with every error at its worst, a healthy 10 W board has a heatsink reading of up to 88.8 °C. Any lower and it might have to cool down before it may restart. In a place warmer than 40 °C that can still happen.

## 7. Reset

| Moment | What happens |
|---|---|
| `rst_n` goes low | `drive_on` goes to 0 **at once, even if the clock has stopped** |
| While it is low | `drive_on` = 0, `no_data` = 1, everything else 0 |
| `rst_n` goes high | The chip wakes up two clock edges later, so all parts start together |
| After that | Off until 16,384 steps have passed without two missing readings in a row, and the cautious temperature is below the restart temperature |
| Settings | Back to 141.5 °C, 5/8 and 90 °C. **The sender should repeat its own settings regularly,** for example once a second. No pin says reliably that a reset happened: `no_data` is only 1 until the next reading |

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
| Settings that are valid but wrong for the board | A limit of 175 °C with no margin is accepted |
| A load that jumps to more than 300 W, or more than one lost message at the moment of the jump | The limit leaves room for 300 W and one lost message |
| Air below 0 °C, or a board with larger errors than assumed | The margin was chosen for the ranges in [TEST_PLAN.md](TEST_PLAN.md) section 4 |

## 9. How it is tested

**Two judges, both going through the real pins:**

1. **`model/chip_model.py`**, the whole chip in Python, written from this page. It gets the same wire changes, in nanoseconds, and says when each output pin must change. The testbench compares all five outputs **on every clock**, and the filter's estimate at every step.
2. **A simulated MOSFET in the testbench.** It really heats up when `drive_on` is 1 and really cools when it is 0. Here the pass mark is physical: the junction must stay below 175 °C.

To keep the run short, most tests use a time step of 600 clocks and a wait of 40 steps. Tests marked **R** use the chip exactly as it gets built, with no parameter overridden: 1,000 clocks and 16,384 steps.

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
| 9 | Messages of 0 to 100, 111 to 113, 127 and 128 bits | A wrong length that counts |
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
| 21 | Reset with the clock stopped, and power-up with no clock yet. All five pins | A MOSFET that stays on |
| 22 | Closed loop: healthy, then a fault that never goes away. Designed board and worst boards, warm and cold | Anything that matters in the end |
| 23 | Closed loop: a reset at the hottest moment | Filter that reads low after a reset |
| 24 | Closed loop: the sender dies in the middle of a fault | Missing readings |
| 25 | Closed loop: the fault goes away | It must come back on, and stay on |
| 26 | Every margin from 0/8 to 15/8, cautious temperature just below the limit and exactly on it. Heatsink reading above the estimate | The margin sum |
| 27 | Readings and settings that slip by 1 to 7 bits, both ways | A slipped reading that becomes settings |
| 28 | Silence after a high reading, `clipped` in a reset | Pins that say the wrong thing |
| 29 | Closed loop, up to 37 s: cold starts at 40, 25 and 0 °C air, with the review's cases B to F and the two closest calls. Each review case also runs with the old limit and must then overheat | The mistake that the review found |
| 30 | **R** Closed loop: test 22a on the chip as it gets built | Wrong default numbers |
| 31 | **R** Closed loop: a slow fault, then a jump to 300 W at the last moment before the chip would switch off, every message at its latest, and the next one lost. The second review's five cases and the three worst ones found. The five also run with the settings from before, and must then overheat | A limit that leaves no room for the chip's own reaction time |
| 32 | A new heatsink reading on every clock around a decision, and limits that only the last bit of the rise reaches | The two planted bugs that the second review got past the tests |

Tests 1 to 25 were listed before the first Verilog, 26 to 30 came after the review, 31 and 32 after the second one. Every test has a minimum number of comparisons, shutdowns and restarts it must reach, so an empty test fails. All 14 filter tests run again, unchanged.

**Result:** all pass. The real output is in `results/chip_test_output.txt` (1 to 20, 26 to 28, 32), `results/closed_loop_output.txt` (21 to 25), `results/cold_start_output.txt` (29, 30), `results/growing_test_output.txt` (31) and `results/verilog_test_output.txt` (filter).

## 10. What changed

**After the second review** (version 3)

| What | Why |
|---|---|
| Default 141.5 °C with 5/8 instead of 171 °C with 6/8, and lower limits for better known boards | A slow fault that suddenly grew could overheat the MOSFET before the chip could react |
| Tests 31 and 32 are new | Nothing tested a growing fault, and two planted bugs had passed every test |

The Verilog's logic didn't change, only two default numbers.

**Old tests whose expected values changed, only because the default did:**

| Tests | Why |
|---|---|
| 1, 22 to 25, 29, 30 | They use the defaults, so the MOSFET now switches off earlier. The Python judge made the expected values again |
| 3 | It uses "the default limit and margin", so it got the new ones. Its restart temperature went from 150 to 130 °C, because it must be below the limit |
| 17 | Checks the new default numbers one count away |
| 23 | The worst board's reset came at a junction of 125 °C. The chip now switches off before that, so the reset comes at 117 °C |
| 27 | One more settings message, with the new default |
| 29 | Two stories use the new suggested settings for half errors and exact boards |

No tolerance, minimum count or pass mark was loosened. Tests 22 to 25 got stricter: they now fail if the reset or the silence of the story never comes.

**After the review** (version 2)

| What | Why |
|---|---|
| Margin on the rise. Default 171 °C with 6/8 instead of 120 °C | 120 °C let some boards overheat from a cold start |
| First bytes `0xCA` and `0xF4`, check byte starts at 0xFF | A slipped reading could become settings |
| Settings carry the margin. The restart temperature has steps of 1/4 °C | The message has no spare bits |
| `too_hot` only changes when the MOSFET is really switched off or on | It could be 1 after a shutdown for missing readings |
| `clipped` drops at once in a reset | It waited for the clock, against section 7 |
| Test 1 overrides nothing, test 9 goes up to 128 bits, tests 26 to 30 are new | Three planted bugs had passed every test |

**Old tests whose expected values changed, only because the chip's behaviour did:**

| Tests | Why |
|---|---|
| All of 1 to 21 | New message format. The files are made again by the Python judge. Test 21 also checks more pins |
| 1, 17, 22 to 25 | They use the defaults, so the MOSFET now switches off at another temperature. Test 17 checks the new defaults one count away |
| 2 | Uses the setting for an exact board (165 °C, 0/8). With the default margin these bursts are too much |
| 3 | Uses the default limit and margin, with longer faults, so there are more shutdowns than before |
| 4, 5, 6, 13 | Restart temperatures are now rounded to 1/4 °C |
| 20 | Settings now carry random margins |
| 28 | `too_hot` and `clipped`, new rules above |

No tolerance, minimum count or pass mark was loosened.

**While building version 1:** three small numbers were corrected, tests 8 and 17 got stricter, and tests 22 to 25 use a time step of 300 clocks to save time.

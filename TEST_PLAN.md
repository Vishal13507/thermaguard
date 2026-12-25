# Step 3 test plan

> "Step 1, 2, 3" on this page are old names: the model, the first comparison, and the four-method comparison with the thermal filter.

**Written before any step 3 simulation was run.** The git history shows the order: this file and `model/step3_cases.py` were pushed first, the code and results came later. Any later change is logged in section 10.

## 1. What I already knew when I chose the cases

All of step 2's results. The ones that could bias me:

- The fixed limit (37 W) shut down 8 of 10 safe bursts, because 8 of those bursts were above 37 W.
- ThermaGuard reading the heatsink made 42% false shutdowns with full errors, against 72% reading the air. With half errors, 4% against 14%.
- The alarm missed every 100 W fault.

I also did hand sums before writing this:

- The heatsink can hold about 23.8 W forever as designed: (175 − 40) ÷ 5.67 °C/W. So 25 W is already a slow fault.
- A 300 W fault needs only about 4 ms to reach 175 °C, and 100 W needs about 104 ms.

**So I knew that including 200 and 300 W faults would force the delayed limit to use a very short delay.** That works against it. Section 6 therefore repeats the whole comparison for circuits that can't produce such powers.

## 2. The four methods

| Method | Trips when | Settings tuned |
|---|---|---|
| Outside alarm | Heatsink sensor reads above a temperature | 1 |
| ThermaGuard | Heatsink reading + calculated rise above the heatsink is over a temperature | 1 |
| Fixed limit | Power reading is above a number of watts | 1 |
| Delayed limit | Power reading has been above a number of watts for a set time | 2, plus the timer type |

**ThermaGuard's new input.** It gets the reading of a real sensor, not the true heatsink temperature. The sensor is the one from step 1 ([Vishay NTCALUG01A](https://www.vishay.com/docs/29092/ntcalug01a.pdf), 5 s time constant when screwed to aluminium), screwed to the heatsink close to the MOSFET. The outside alarm uses the same sensor with the same delay and errors.

**The delayed limit's timer.** What it does when power drops for a moment matters for repeated bursts, so three types are tested:

| Type | While power is below the limit | Basis |
|---|---|---|
| Reset | Timer goes back to zero at once | The simplest design |
| Count down | Timer runs down as fast as it ran up | Between the two |
| Slow drain | Timer runs down ten times slower | A real part: the [TI TPS2490](https://ti.com/document-viewer/TPS2490/datasheet/timer-slvs5037005) charges its timer with 25 µA and drains it with 2.5 µA |

The main table uses the type that does best on the full-error tuning boards. That gives the rival its best chance. All three are reported.

**Is that fair?** The delayed limit gets two numbers and a timer type to tune, the others get one number. With a delay of zero it *is* the fixed limit, so on the tuning boards it can never do worse than the fixed limit. ThermaGuard has one tuned number but carries nine fixed values from data sheets, and it is scored on boards where those values are wrong.

## 3. The cases

Every case starts from a healthy, warm 10 W. Air is at 40 °C. 51 cases in total.

| Group | Cases | Why |
|---|---|---|
| Sustained faults (8) | 25, 30, 40, 60, 100, 150, 200, 300 W, never switched off | From just above what the heatsink can hold, to twice the MOSFET's 150 W rating ([datasheet](https://www.vishay.com/docs/91291/irfz44.pdf), page 1) |
| Single bursts (35) | Every mix of 20, 30, 50, 75, 100, 150, 200 W with 1 ms, 10 ms, 100 ms, 1 s, 10 s | A full grid, so I can't pick favourites. Some are harmless and some are real faults. The simulation decides, board by board |
| Repeated bursts (8) | R1 to R8 below | Heat can build up between bursts |

| | Repeated burst | For | Average power |
|---|---|---|---|
| R1 | 100 W, 10 ms every 0.2 s | 60 s | 14.5 W |
| R2 | 60 W, 0.1 s every 1 s | 60 s | 15 W |
| R3 | 200 W, 2 ms every 0.1 s | 60 s | 13.8 W |
| R4 | 50 W, 1 s every 5 s | 60 s | 18 W |
| R5 | 100 W, 50 ms every 0.25 s | 600 s | 28 W, more than the heatsink can hold |
| R6 | 60 W, 0.1 s every 0.3 s | 600 s | 26.7 W, same |
| R7 | 20 W, 1 s every 2 s | 600 s | 15 W |
| R8 | 100 W with a 1 ms dip every 20 ms | 10 s | 95.5 W, a fault that stutters |

R1 and R2 come from step 2.

**Which cases should suit which method?**

| Method | Should do well on | Should do badly on |
|---|---|---|
| Outside alarm | All short bursts, slow faults (25 to 40 W) | Every fault above about 50 W |
| Fixed limit | Every fault, bursts of 20 W, R7 | Any burst above its limit |
| Delayed limit | 1 ms and 10 ms bursts, R1, R3, slow faults | 200 and 300 W, R5, R6, and R8 with a reset timer |
| ThermaGuard | Long bursts that stay cool, R5, R6, R8 | Boards that differ a lot from its values |

## 4. Settings errors, and why each has its size

Each simulated board gets one random value from every range, all values equally likely.

| Unknown | ThermaGuard believes | Real board, full errors | Reason for the size |
|---|---|---|---|
| MOSFET R | Vishay values | ±20% | [Rohm](https://fscdn.rohm.com/en/products/databook/applinote/discrete/common/rthjc_measurement_and_usage_an-e.pdf) saw 16% from moving a probe by 1 mm. Rounded up |
| MOSFET C | Vishay values | ±20% | Step 1's model was up to 12.5% off the datasheet curve above 1 ms. Rounded up |
| Grease joint | 0.50 °C/W | 0.50 to 1.00 | Vishay says 0.50 typical, [onsemi AN1040](https://onsemi.com/pub/Collateral/AN1040-D.PDF) says 1.0 for a greased TO-220 |
| Heatsink R | 4.17 °C/W | −30% to +10% | Wakefield's two points extended to 40 W give about −29%. The +10% is my allowance for dust or blocked air |
| Heatsink C | 51.0 J/°C | ±20% | My choice, as in steps 1 and 2: the alloy is assumed and the MOSFET and screw add metal |
| Power reading, gain | Exact | ±2% | Two 1% resistors in the measuring circuit, one for current and one for voltage |
| Power reading, offset | Exact | ±1 W | 0.5% of a 200 W range, as in step 2 ([TI INA228](https://www.ti.com/lit/gpn/ina228)) |
| Heatsink sensor | Exact | ±3 °C | **Changed.** Step 2 used ±2 °C, but the [TI TMP102](https://www.ti.com/lit/gpn/tmp102) only promises that up to 85 °C. It promises ±3 °C up to 125 °C, and this heatsink starts at 82 °C |
| Sensor position | Exact | Reads 0 to 0.20 °C/W low | **New.** The sensor sits beside the MOSFET, not under it. My choice: heat spreading 15 mm through a 2 mm aluminium plate drops very roughly 0.1 to 0.3 °C per watt. Leaving this out would flatter ThermaGuard |
| Air reading | Exact | ±5 °C | As in step 2. Only the old air-input version uses it |

"Half errors" halves every gap. "Exact" is one board where ThermaGuard is right about everything.

## 5. Scoring and tuning

| Word | Meaning |
|---|---|
| Fault | On this board, left alone, the junction would reach 175 °C |
| Missed | The junction reaches 175 °C before the method trips |
| False shutdown | The method trips on a run that would never reach 175 °C on this board |
| Trip time | From the start of the fault until the method says "off" |

**The tuning rule is step 2's, unchanged, for all four:**

1. Stay at least 2 °C (or 2 W) above any healthy 10 W reading.
2. Then miss as few faults as possible.
3. Then make as few false shutdowns as possible.
4. If a range is equally good, take the middle. For two settings: the middle of the equally good watts, then the middle of the delay range for those watts.

- Tuned on 1,000 boards, scored on 1,000 different ones. Every case counts equally. The seeds are in `step3_cases.py`.
- A 25 or 30 W load that never reaches 175 °C on a cool board counts as "safe" in the tuning. It gets its own row, so it doesn't hide in the burst numbers.

**Who wins a row:** fewest missed faults first (under 0.5 points apart is a tie), then fewest false shutdowns (under 2 points is a tie), then the fastest trip.
**Who wins overall:** a method must be best or tied on missed faults over all groups, and then have the fewest false shutdowns over all safe bursts. If the answer changes between half and full errors, I say so.

## 6. Repeats that test how solid the answer is

| | Question | How |
|---|---|---|
| A | What if the circuit can't produce 300 W? | Keep only cases up to 40, 60, 100, 150, 200 or 300 W. Tune and score all four again |
| B | Does it hang on one unlucky tuning board? | Five other sets of tuning boards |
| C | What if 1% of the faults may be missed? | Same rule with that allowance |
| D | Which timer type is best? | All three types |
| E | What did the heatsink input change? | The old air-input ThermaGuard on the same cases |
| F | Bigger errors | 1.5 and 2 times the full size |
| G | Slower or faster sensor | 1, 10 and 20 s |
| H | Grease joint measured | That one value exact |
| I | Different weather | Real air at 25 and 55 °C, thresholds still tuned for 40 °C |
| J | Restart while hot | ThermaGuard's filter starts from zero 1 s before each sustained fault |

The main table is the one with all 51 cases, whatever A to J show.

## 7. What I expect

Written down so that I can be proved wrong:

- The delayed limit gets a delay of about 2 to 3 ms because of the 300 W fault, so it ignores only the 1 ms bursts and R3.
- For circuits up to 60 or 100 W, the delayed limit gets much better and may beat ThermaGuard with full errors.
- ThermaGuard makes the fewest false shutdowns of the three methods that catch everything, with a clear gap for half errors and a small gap for full errors.

## 8. What this plan can't show

- All boards are simulated with the same kind of circuit as ThermaGuard's own model.
- The share of false shutdowns depends on which bursts are in the list. A real circuit has its own bursts. Section 6 A helps, but doesn't remove this.
- No reading noise is simulated here. Step 2 looked at noise separately.
- A two-stage limit (instant above a high power, delayed above a low one) is not one of the four methods.

## 9. Part 2, the Verilog filter

Its tests are listed in SPEC.md, which is updated and pushed before any Verilog.

## 10. Changes after the first run

No case, error size, seed or rule was changed. Three things around them were:

| | What changed | Why | Effect |
|---|---|---|---|
| 1 | Repeat J, the old air-input version | My code forgot to reset it when "restarting", so it showed 0% missed | Now 50% missed. ThermaGuard with the heatsink stays at 0%. Main table not affected |
| 2 | Repeat A, timer type | My code kept the main table's timer type instead of picking it again for each size, as this plan says | The delayed limit gets better at 60 W (42% to 31% false shutdowns with full errors). Main table not affected |
| 3 | Repeat A, extra version without the repeated bursts | Added after seeing results, to check that R5, R6 and R8 don't unfairly decide the outcome | Both change by at most 7 points at any size. Same order |

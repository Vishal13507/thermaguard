# Earlier comparisons

> **Both are replaced by the [final comparison](README.md#the-final-comparison).** They stay because the final one builds on them. Their numbers are for warm starts at 40 °C air, and ThermaGuard was Python maths with one fixed limit.

## Four methods compared

> This comparison is from before the review. It uses one fixed limit for ThermaGuard, and only warm starts at 40 °C air. The chip now has a [margin on the rise](README.md#the-margin-on-the-rise) instead.

**ThermaGuard wins overall in simulation, by the rule written down before the run.** Like the two power limits, it catches all faults (the fixed limit let 2 of 21,817 through). But it shuts down far fewer harmless bursts.

- **It is never the fastest.** The fixed limit is.
- **It still makes mistakes:** 15% to 24% of the safe bursts with realistic errors.
- **One strong rival is untested:** a delayed limit *together with* the outside alarm. See [the end of this section](#what-this-doesnt-settle).

ThermaGuard now reads the **heatsink** temperature instead of the air, through a real sensor with a 5 s delay and its own errors.

### The table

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

### Who wins where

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

### Does it depend on the largest fault?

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

### How fair is the tuning?

- **One rule for all four**, unchanged from the first comparison: never trip a healthy board, then miss the fewest faults, then make the fewest false shutdowns, then take the middle. Tuned on 1,000 boards, scored on 1,000 others.
- **The delayed limit gets more freedom:** watts, delay and one of three timer types. The others get one number. On the tuning boards it can't do worse than the fixed limit.
- **ThermaGuard gets nine built-in values** from data sheets, and is scored on boards where they are wrong.
- **The cases were saved to GitHub before the first run.** I had already seen the first comparison's results, and the plan says which.
- **The timer type hardly matters here.** All three give the same setting and 55%, because the delay is so short.

### How solid is it?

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

### What did reading the heatsink change?

| Full errors, same cases | Air input (first comparison) | Heatsink input (now) |
|---|---|---|
| Safe bursts shut down | 29% | **24%** |
| Same, half errors | 15% | 15% |
| Same, air at 55 °C | 46% | **37%** |
| Faults missed after a restart while hot | 50% | **0%** |

The restart is the big win. The rest is smaller than the first comparison suggested (72% to 42% on its shorter list), partly because the sensor now has larger errors: ±3 °C instead of ±2 °C, and it reads up to 0.2 °C per watt low because it sits beside the MOSFET.

### What this doesn't settle

- **A delayed limit plus the outside alarm is not tested, and it could be close.** The delayed limit is held down at 22 W only because it must catch slow faults alone. The alarm catches those. Together, the watts could go up a lot.
- A two-stage limit (instant above a high power, delayed above a low one) is not tested either.
- The percentages depend on the list of bursts. A real circuit has its own.
- No noise on the readings. The boards are simulated and have the same kind of circuit as ThermaGuard's model.
- In this comparison ThermaGuard is still the Python maths, and it adds the heatsink reading without the 0.4 s delay that the Verilog has. The difference is under 0.4 °C before the junction reaches 175 °C. An error of 0.5 °C changes at most 143 of 51,000 decisions.

## The first comparison: is ThermaGuard better than a simple limit?

> **Replaced by [four methods compared](#four-methods-compared).** This one has three methods, 12 cases, and ThermaGuard reading the **air**. The newer one adds the delayed limit and slower and larger faults, so the numbers differ. The fixed limit is 37 W here and 24 W there because the newer one also asks it to catch 25 W faults.

**For the two faults, no. The simple limit wins both.** It shuts off instantly and misses nothing.

**For short bursts, it depends on how well ThermaGuard knows its board.** The simple limit shuts down 8 of 10 harmless bursts. ThermaGuard shuts down none if its values are perfect, 14% with modest errors, and 56% to 72% with large errors, which is only a little better than the limit.

So ThermaGuard is only worth building if the circuit has real bursts above about 37 W, **and** its values are matched to the board.

### The three methods

| Method | Shuts off when | What it needs to know |
|---|---|---|
| Outside alarm | A heatsink sensor (5 s delay) gets too hot | Heatsink temperature |
| ThermaGuard | Its *estimated* junction temperature gets too high | Power, air temperature, and R and C values it was given |
| Fixed limit | Power is above a set number of watts | Power |

### The table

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

### Who wins, and why

| Case | Winner | Why |
|---|---|---|
| 100 W fault | **Fixed limit** | It reacts to power directly, so there is nothing to wait for. ThermaGuard is second and also in time. The heat reaches the alarm too late |
| 40 W fault | **Fixed limit** | Same reason. But the junction takes about a minute to overheat, so being instant gains little, and all three work as designed |
| Safe bursts | **Outside alarm** | A burst is over before the heatsink warms. But the same slowness makes it miss every 100 W fault |
| Everything together | **No clear winner** | ThermaGuard is the only one that can do all three, and only with well-matched values |

### The bursts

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

### How the thresholds were set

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

### How wrong can ThermaGuard be?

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

### Other weak spots

| Question | Result |
|---|---|
| Steady 25 to 35 W faults | The fixed limit misses all of them, because it sits at 37 W. The alarm and ThermaGuard catch them |
| ThermaGuard restarts while the heatsink is hot | It assumes a cold heatsink and misses 63% of 100 W and 56% of 40 W faults |
| ThermaGuard reads the heatsink instead of the air | False shutdowns fall from 72% to 42%, and the restart problem nearly disappears. The newer comparison made this switch |
| Noisy power readings | With 1 W of random noise, the instant limit is certain to trip on a safe 35 W, 5 s burst. With 0.05 W, about what the INA228 datasheet suggests on a 200 W range, it doesn't |
| One wrong 200 W reading | The instant limit trips. ThermaGuard's estimate moves by 4 °C |
| Sensor delay from 0 to 20 s | The alarm misses every 100 W fault at any delay. At 40 W it misses 0.8% to 18.5% |

**A power limit that waits a moment** was not tested here. The newer comparison does that.

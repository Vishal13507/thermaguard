# ThermaGuard

ThermaGuard will be a small Verilog chip that predicts when a power MOSFET is about to overheat and shuts it down early.

**Status: step 2 of the project.** There is a Python model, a comparison of three shutdown methods, and a [spec for the first Verilog block](SPEC.md). There is no Verilog yet, and nothing here has been tested on real hardware.

| Part | What it answers |
|---|---|
| [Step 2](#step-2-is-thermaguard-better-than-a-simple-limit) | Is ThermaGuard better than a simple power limit? |
| [Step 1](#step-1-the-model) | How the temperature model works, and how it was checked |
| [SPEC.md](SPEC.md) | What the first Verilog block must do |
| [BUGS.md](BUGS.md) | What went wrong on the way |

# Step 2: is ThermaGuard better than a simple limit?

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
| Heatsink C | 51.0 J/°C | ±20% | Choice, as in step 1 |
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
| ThermaGuard reads the heatsink instead of the air | False shutdowns fall from 72% to 42%, and the restart problem nearly disappears. See [SPEC.md](SPEC.md), section 8 |
| Noisy power readings | With 1 W of random noise, the instant limit is certain to trip on a safe 35 W, 5 s burst. With 0.05 W, about what the INA228 datasheet suggests on a 200 W range, it doesn't |
| One wrong 200 W reading | The instant limit trips. ThermaGuard's estimate moves by 4 °C |
| Sensor delay from 0 to 20 s | The alarm misses every 100 W fault at any delay. At 40 W it misses 0.8% to 18.5% |

**Not tested:** a power limit that waits a moment before tripping. It would ignore short bursts and is probably the strongest rival to ThermaGuard.

# Step 1: the model

## The result: junction against the outside alarm

![Junction temperature, sensor reading and limit](figures/junction_vs_sensor.png)

A MOSFET runs happily at 10 W. A fault pushes it to 100 W.

- The silicon inside (the **junction**) passes its 175 °C limit after about **0.1 s**.
- A normal alarm on the heatsink trips after about **10.5 s**. By then the junction is near 249 °C.
- The alarm is not broken. The heat has to warm 57 g of aluminium before the sensor can see it.

**The ordinary alarm is good enough for mild faults.** With its real 5 s delay it trips in time for faults up to about 53 W. Bigger faults need something faster, and step 2 shows that a simple power limit can be that too.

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
```

Each script takes under a minute on a 4-core computer. Steps 1 and 2 print every number used on this page.

| File | What it does |
|---|---|
| `model/thermal_model.py` | The model and every number it uses |
| `model/run_checks.py` | Hand checks and datasheet curve check |
| `model/run_comparison.py` | Step 1: fault sweep, alarm comparison, the graph |
| `model/compare_methods.py` | Step 2: the three methods on 1,000 boards |
| `model/filter_fixed.py` | The filter in whole-number arithmetic, for SPEC.md |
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

Step 2 matters. Simply adding the Foster terms to the heatsink says the junction hits 175 °C in 10 ms at 100 W. The proper join says 104 ms.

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

- ThermaGuard isn't built, so nothing here shows that it works.
- The 1,000 boards in step 2 are simulated. Several error sizes are my choices, and the result depends on them.
- Every simulated board still has the same kind of circuit as ThermaGuard's model. A real part could differ in ways that no R or C value describes.
- Step 2 always uses 40 °C air and a 10 W healthy load.
- The 0.1 s figure depends on the package and grease details, so treat it as "around a tenth of a second".

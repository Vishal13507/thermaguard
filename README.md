# ThermaGuard

ThermaGuard will be a small Verilog chip that predicts when a power MOSFET is about to overheat and shuts it down early.

**Status: step 1 of the project.** This is only the Python reference model, the trusted answer the chip will be compared with later. There is no Verilog yet, and nothing here has been tested on real hardware.

## The result

![Junction temperature, sensor reading and limit](figures/junction_vs_sensor.png)

A MOSFET runs happily at 10 W. A fault pushes it to 100 W.

- The silicon inside (the **junction**) passes its 175 °C limit after about **0.1 s**.
- A normal alarm on the heatsink trips after about **10.5 s**. By then the junction is near 249 °C.
- The alarm is not broken. The heat has to warm 57 g of aluminium before the sensor can see it.

**The ordinary alarm is good enough for mild faults.** With its real 5 s delay it trips in time for faults up to about 53 W. ThermaGuard is only worth building for faults bigger than that.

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
```

| File | What it does |
|---|---|
| `model/thermal_model.py` | The model and every number it uses |
| `model/run_checks.py` | Hand checks and datasheet curve check |
| `model/run_comparison.py` | Fault sweep, alarm comparison, the graph |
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
- An instant sensor on the tab would do much better. That is the strongest rival to ThermaGuard, though I found no source for a real one that fast.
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
- A chip using this model would look perfect against it, because both would be the same model. Later tests need wrong R and C values, noisy power readings and rounding.
- The 0.1 s figure depends on the package and grease details, so treat it as "around a tenth of a second".

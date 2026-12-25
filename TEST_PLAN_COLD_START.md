# Test plan: the cold-start fix

**Written and saved before the first run.** The review showed that the 120 °C default lets some boards pass 175 °C from a cold start (BUGS.md 17 and 20). Sai asked for this fix to be tested: put the safety margin on the junction's **rise above the heatsink**, instead of using one lower fixed limit.

## 1. The two versions

| | Version F: fixed limit | Version R: margin on the rise |
|---|---|---|
| Switches off when | estimate ≥ limit | **estimate + margin × rise** ≥ limit |
| Rise | | estimate − newest heatsink reading, never below 0 |
| Knobs | limit | limit, and margin = 0/8, 1/8, 2/8 ... 15/8 |

**Why it might help:** almost all of ThermaGuard's error is in the rise, because that is where its R and C values are used. The heatsink is measured. A cold start is all rise, so it needs more margin than a warm board. A fixed limit gives both the same.

**Is that fair?** With margin 0, R *is* F. So on the tuning boards R can't do worse. The scoring boards are new, so there it can. It also costs a few more gates.

## 2. What I already knew

- From `default_limits.py` and the review: with every error at its worst, F needs less than 115.8 °C at 40 °C air, 109.8 at 25 °C and 99.6 at 0 °C. A healthy board can read about 103 °C. **So I expect F to be impossible at 0 °C.**
- From a quick trial by the session that checks my work (300 boards, down to 25 °C air): F near 109 °C with 62% false shutdowns warm and 27% cold, R with margin 4/8 near 153 °C with 32% and 15%. On a perfect board that margin was worse than none, 13% against 3%.

## 3. Air temperature

**The chip will promise 0 to 40 °C air.** 0 °C is where commercial-grade electronics usually starts. 40 °C is this project's warm enclosure, and with 10 W on this heatsink there is little room above it. Because F may be impossible at 0 °C, everything is also done for a room, 25 to 40 °C.

| Range | Air temperatures used |
|---|---|
| **Promised, 0 to 40 °C** | 0, 20, 40 °C |
| Room, 25 to 40 °C | 25, 40 °C |

## 4. What "safe" means

The version must say "off" **at least 0.3 ms before** the junction reaches 175 °C. The 0.3 ms covers the averaging of the power reading, the message and the wait for the next step. It has to hold for all of these:

| | Values |
|---|---|
| Faults that never stop | 22 to 120 W in steps of 1 W, then 125 to 300 W in steps of 5 W |
| The 51 cases of the four-method comparison | Every run in which the junction would reach 175 °C |
| Starts | **Warm:** steady at 10 W. **Cold:** everything at air temperature. **Hot restart:** MOSFET and heatsink such that the sensor reads 90 °C, the highest at which the chip restarts (faults only, 40 °C air) |
| Boards | 1,000 random ones **and all 512 corners** of the nine error ranges |

The filter in this simulation is the one in the Verilog, with its 0.4 s heatsink delay, in floating point.

## 5. Tuning, the same rule for both

For each error size (exact, half, full) and each air range:

1. For each margin, find the lowest value at which any fault on any tuning board or corner needs the "off". The limit is 1 °C below that, rounded down to a half degree, and never above 175 °C. The 1 °C is for rounding, the grid of faults, and boards I didn't draw.
2. The limit must be at least 2 °C above the highest value of any healthy 10 W board or corner, warm, at any air temperature in the range. If not, this margin is out.
3. Of the margins left, take the one with the fewest false shutdowns on the tuning boards. Tie: the smaller margin.

F is margin 0 only. If F fails point 2, I report the safe limit anyway, and how many healthy boards it would switch off.

## 6. Scoring

- **New boards:** 2,000 random ones for full errors and 2,000 for half errors, never used before. Exact errors have only one possible board.
- **Seeds:** tuning 301 (full) and 303 (half), scoring 302 and 304.
- **False shutdown:** "off" in a burst that would never reach 175 °C on that board. The 43 bursts of the comparison, warm and cold, at each air temperature. The deciding number is the average over all starts and air temperatures of the range.
- Safe loads of 25 and 30 W get their own row.
- **Missed faults** are counted on the scoring boards too, both for the constant faults and the 51 cases.
- The delayed power limit from the comparison is shown beside them, with its old settings.

## 7. Who wins

1. A version that isn't possible (section 5, point 2), or that misses more than 0.1% of any group of faults on the scoring boards, is not safe and is out.
2. Of the safe ones, the version with fewer false shutdowns for **full errors** in the **promised** range wins. If they are within 2 points, F wins, because it is simpler.
3. If half or exact errors, or the room range, would give another winner, I say so.

The winner goes into the Verilog. Its full-error setting for the promised range becomes the default.

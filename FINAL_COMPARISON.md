# The final comparison

[Back to the short version](README.md)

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
| Everything above with the settings of today played again, after the reset was changed for the layout ([bug 34](BUGS.md)) | 269,203 of 269,203 runs identical: same step, same temperature, same pins (`results/replay_after_reset.txt`) |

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

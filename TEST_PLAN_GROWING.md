# Test plan: a slow fault that suddenly grows

**Written and saved before the first run.** The second review found this: a small fault heats the junction to near 170 °C while the chip is still on. Then the power jumps to 300 W, and the junction passes 175 °C before any chip could react. Reviewer's worst case with today's default: 184.5 °C.

## 1. Why the old plans missed it

All faults started from a healthy board. "Off 0.3 ms before 175 °C" was checked for those only. No case put a second, bigger fault on top of a first one.

## 2. How long is the MOSFET unprotected?

| | Time |
|---|---|
| A power reading is the average of 100 µs, so a jump shows fully in the first reading that starts after it | 100 µs |
| Message (25 µs), then in the worst case it has just missed the chip's step and waits for the next (100 µs), then the decision (1.4 µs) | 126.4 µs |
| **Sum** | **226.4 µs** |
| One lost message at the wrong moment | + 100 µs |
| **Worst case** | **326.4 µs** |

No logic can shorten the first 100 µs. In 326 µs a 300 W fault heats the junction by about 20 °C. So the limit must leave that much room. **I expect that settings alone can fix it, and that it costs false shutdowns.**

**The model reads low at such short times** (BUGS.md 6), by up to 0.016 °C/W. So in every growing fault the missing part, Vishay's curve minus the model at the time since the jump, is added to the junction (times the power step and times the board's R error). The chip's filter doesn't know about it.

## 3. The new cases

| | Values |
|---|---|
| First power | 12, 15, 18, 20, 22, 25, 28, 30, 35, 40, 45, 50, 60, 70, 80, 100, 130, 160, 200, 250 W. For methods with a watts limit also **just under that limit**, because that is their worst |
| Second power | 60, 100, 150, 200, 300 W, if higher than the first. 300 W is the largest power in this project |
| Moment of the jump | For tuning: **any moment**, so the worst one counts, and at 0, 25, 50 or 75% of a reading |
| Lost message | Without, and with one lost at the jump |
| Start and air | Warm and cold at 0, 20 and 40 °C, hot restart at 40 °C |
| Boards | Same ranges as before: 1,000 random and all 512 corners for tuning, 2,000 new random ones for scoring |

A jump is the worst way to grow. A ramp gives the chip more time.

## 4. The rule, the same for all five

Section 4 of [TEST_PLAN_FINAL.md](TEST_PLAN_FINAL.md) stays word for word, with one more demand under "safe": **in every growing fault the junction must be below 175 °C when the method switches off.** The room is the same too: it must still hold with temperature limits 1 °C higher, watts 0.25 W higher and delays 2% longer.

- ThermaGuard gets the reaction time of section 2.
- **The four others react at once,** after their delay. That is better than real parts, and better than what ThermaGuard gets.
- A method that can't meet this gets the setting that is safe without growing faults, and the table says so.
- For the two delayed methods, watts, delay and alarm temperature are searched together: first coarsely (1 W, 4 °C), then finely (0.25 W, 0.5 °C) around the best.

If no setting makes ThermaGuard safe for every case, I take the safest one that passes the "quiet" rule and say how large a jump it can take.

## 5. Settings or logic?

Settings are tried first. To see what a change of the logic would buy, the same tuning is repeated in Python only for a chip that decides the moment a message arrives (26 µs instead of 126 µs), and for no lost message. The Verilog's logic changes only if the settings alone can't make it safe, or if that costs more than 15 points of false shutdowns and the faster chip would save at least half of the cost.

## 6. Scoring

New boards for everything. All five methods are scored twice: with settings tuned **without** growing faults (as in the last comparison) and **with** them.

- **The old runs:** drawn as before, 110,000 per error size.
- **The new runs:** every board gets 8 growing faults with random first power (12 to 80 W), second power, start and air, half of them with a lost message.
  - 4 with the jump at the **worst moment for the method** that is being scored
  - 4 with the jump at a **random moment** between 10 ms and 1,000 s, the same for all methods. If a method has already switched off by then, it did its job
- **How many boards can be pushed over 175 °C at all?** For all five in Python, over every case of section 3.
- ThermaGuard's answers with the new settings come from the Verilog, in the old and the new runs. With the old settings only the new runs do, and its bursts come from the Python formula (22 differences in 221,203 runs last time).
- In the new runs the Verilog runs with its real 1,000 clocks per step, and each message arrives just after a step, which is the worst moment. A lost message is one with a wrong bit.
- The missing part of Vishay's curve is added there too.

| Seeds | Tuning | Scoring | Drawing |
|---|---|---|---|
| Full errors | 601 | 602 | 605, new runs 607 |
| Half errors | 603 | 604 | 606, new runs 608 |

## 7. Tests on the Verilog

- The reviewer's cases G1 to G5 become closed-loop tests. With the settings of today they must pass 175 °C. With the new ones they must not.
- The two worst cases that the search finds, with a lost message, come on top.
- The reset check of the cold-start plan (junction at 175 °C, reset, 1.6384 s, lasting fault) is repeated for the new default.

## 8. What I expect

- ThermaGuard: a limit near 150 °C, and about 25% false shutdowns with full errors instead of 18%.
- The delayed methods get worse too, because they are blind for their whole delay. Their watts and their delay both have to go down.
- The fixed limit doesn't change.

## 9. What had to change after the first run

Added afterwards. Sections 1 to 8 are as they were saved.

| What | Why |
|---|---|
| The fixed limit is tuned down too | I forgot to apply section 4 to it. It has to be safe for a load just below its watts (BUGS.md 33). Section 8 was wrong there |
| Delays up to 1 s are searched, not only up to 10 ms | In the table for smaller circuits, 60 W hit the end of my search. That was unfair to the delayed methods |
| 33 of the 32,000 new runs with full errors were played again | My script started them after the moment at which the chip should have switched off. All growing faults were then scored again with the corrected script |
| The worst first power was looked at again in steps of 1 W | The steps of section 3 were coarse. The finest look needs a limit 0.2 to 0.3 °C lower, and the tuning leaves 1 °C of room |

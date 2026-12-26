# Test plan: the final comparison

**Written and saved before the first run.** The design is finished and reviewed, so this compares it with its rivals once more, as Sai asked:

- Every method is tuned on one set of simulated boards and scored on **new** ones.
- A **fifth method** joins: the delayed limit combined with the outside alarm.
- ThermaGuard's decisions come from the **real Verilog**, through its serial pins.

## 1. The five methods

| Method | Says "off" when | Settings to tune |
|---|---|---|
| Outside alarm | Heatsink sensor ≥ T | T |
| **ThermaGuard** | The Verilog's `drive_on` drops. Inside: estimate + margin × rise ≥ limit | limit, margin (0/8 to 15/8) |
| Fixed limit | Power reading ≥ L, at once | L |
| Delayed limit | Power reading ≥ L for a time D | L, D, timer type |
| **Delayed + alarm** | **Either one** of the two says "off" | L, D, timer type, T, **all tuned together** |

- The timer types are the three from [TEST_PLAN.md](TEST_PLAN.md): back to zero, count down, slow drain.
- The fifth method can't do worse than the delayed limit on the tuning boards, because its alarm can be set so high that it never acts. On new boards it can.
- The two simple power methods and the alarm are ideal here: no rounding, no message delay.

## 2. What I already know

| From | Result |
|---|---|
| [TEST_PLAN_COLD_START.md](TEST_PLAN_COLD_START.md), other boards | ThermaGuard 18% false shutdowns with full errors, 11% half, 4% exact. Delayed limit with its **old** settings 59 to 61% |
| First four-method comparison (warm, 40 °C only) | Alarm misses 85% of the faults. Fixed limit 79% false shutdowns |
| Hand sum | A 300 W fault leaves about 2 ms on the worst board, so any delay must be about that short |

**My guess:** the fifth method beats the delayed limit, because the alarm catches the slow faults and L can go up. I expect about 45%. ThermaGuard stays ahead, but by less than against the delayed limit alone.

**The case list is not neutral.** Bursts of 75 to 200 W for 10 ms are in it, and they hurt every method with a delay of about 2 ms. Section 7 has a repeat for that.

## 3. Cases, starts, air

| | Values |
|---|---|
| Cases | The same 51 as before: 8 constant loads, 35 single bursts, 8 repeated bursts |
| Fault grid | Constant 22 to 120 W in steps of 1 W, 125 to 300 W in steps of 5 W |
| Starts | **Warm:** steady at 10 W. **Cold:** everything at air temperature. **Hot restart:** sensor reads 90 °C (fault grid only, 40 °C air) |
| Air | 0, 20 and 40 °C |
| Errors | Exact, half, full, the ranges from [TEST_PLAN.md](TEST_PLAN.md) section 4 |

## 4. Tuning: one rule for all five

For each error size, on 1,000 random boards **and all 512 corners**:

1. **Safe:** "off" must come at least 0.3 ms before 175 °C, in every fault of section 3, on every board. And there must be room: it must still be so with the temperature limits 1 °C higher, the watts 0.25 W higher and the delay 2% longer. (Heating goes with the square root of time, so 1 °C in 100 is about 2% of the time.)
2. **Quiet:** at least 2 °C or 2 W above every healthy 10 W reading.
3. For every choice of the other settings, the last one (limit, or delay) goes as high as 1 allows.
4. Of all that is left, take the **fewest false shutdowns** over the 43 bursts, averaged over the 6 mixes of start and air. Tie: lower margin, alarm temperature and watts, in that order. For the timer: the simpler type, in the order above.
5. A method that can't be safe takes the quiet setting that misses the fewest faults.

Grids: temperatures 0.5 °C, watts 0.25 W, delay 0.1 ms, all rounded down. Rule 1 to 4 give ThermaGuard the same rule as in the cold-start plan.

## 5. Scoring

- **2,000 new boards** for full errors and 2,000 for half errors. Exact has one board.
- **The runs of the final table:** every board plays all 51 cases once. Start (warm or cold) and air are drawn at random before, for each run. It also plays 4 faults from the grid, with random watts and one of the 7 starts. That makes 110,000 runs for full and 110,000 for half errors. The exact board plays everything, 1,244 runs.
- **All five methods are scored on exactly these runs.** ThermaGuard's answer is the Verilog's in every one.
- **Missed:** the junction gets to 175 °C first. For the four others "off" must again come 0.3 ms before. The Verilog has its real delays instead (averaging, message, next step), so it only has to be earlier than 175 °C.
- **False shutdown:** "off" in a burst that would never reach 175 °C on that board. The number that decides is the average over the 6 mixes of start and air.
- Constant 25 and 30 W loads that are safe on a board get their own row.
- **Trip time** for the 8 constant loads: from the start of the fault to "off", middle board.
- As a check, the floating-point versions are also scored on **all** mixes, not only the drawn ones.

| Seeds | Tuning | Scoring | Drawing starts, air and watts |
|---|---|---|---|
| Full errors | 501 | 502 | 505 |
| Half errors | 503 | 504 | 506 |

## 6. How the Verilog takes part

- A simulated board plays the case as if nothing ever switched it off. A sender gives the chip the power and heatsink readings through `cs_n`, `sck` and `mosi`, once every 100 µs. I note when `drive_on` drops.
- **Speed:** Yosys turns the Verilog into 3-input logic functions, and a C++ program works out 512 chips side by side. So that this step can't hide a mistake, 1,000 runs, drawn at random, are played again on the untouched Verilog in Verilator. Both must agree on the exact time step in **every** run.
- **Only the part that matters is played.** A run starts 3 s before the moment when the Python formula first comes within 0.25 °C of the limit, or else 3 s before its highest value. 3 s is 9 times the filter's slowest time constant. It ends at "off", at 175 °C, or 0.1 s after the highest value. 40 runs, drawn at random from those that are cut, are also played in full as a check, up to 60 s of board time each.
- A step has 300 clocks instead of 1,000 and the switch-on wait is 8 steps, as in most chip tests. The restart temperature is 1 °C below the limit, so that the chip switches on at the start of a run.
- **Every disagreement** between the Verilog and the Python formula is counted, and is a finding.

## 7. One repeat: circuits that can't produce so much power

The largest power is cut to 40, 60, 100, 150, 200 and 300 W: cases and faults above it are left out, then all five are tuned and scored again (full errors, all mixes, Python only). Here I expect the delayed limits to do much better at 60 W and below.

## 8. Who wins

1. A method that misses more than 0.1% of any group of faults is not safe and can't win overall. Groups: start × (constant or burst).
2. **Overall:** the safe method with the fewest false shutdowns with **full errors**. Within 2 points is a tie.
3. Each row also gets its own winner, and I say where ThermaGuard loses.
4. If half errors, exact values, or warm or cold starts alone give another winner, I say so.

## 9. What this can't show

- Every board is the same kind of circuit as ThermaGuard's own model.
- The shares depend on the list of bursts.
- No noise on the readings. No real MOSFET.
- Protection with more than one watts-and-time pair, like a fuse curve, isn't one of the five.

## 10. Changes after this plan was saved

| | What changed | Why | Known at that time |
|---|---|---|---|
| 1 | The exact board has 1,203 runs, not 1,244 | I counted the 8 constant loads twice. They are part of the fault grid | No Verilog result |
| 2 | A run on the Verilog starts at most 20 s (+ 3 s) before the Python formula reaches the limit, and ends 20 s after it. If the chip is still on then, the run is played again around its highest value. If the formula never reaches the limit, only the 3 s before the highest value are played | A 25 W load can creep towards the limit for 40 minutes. One such run would take hours | The tuned settings, no Verilog result |
| 3 | An extra: all five tuned without the 512 corners | To see whether that strict rule hurts the rivals more than ThermaGuard. It doesn't | **All results.** It is not used in the final table |

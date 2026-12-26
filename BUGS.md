# Bug log

> "Step 1, 2, 3" on this page are old names: the model, the first comparison, and the four-method comparison with the thermal filter.

Real problems met while building, with the cause and the fix.

| # | Problem | Status |
|---|---|---|
| 1 | First MOSFET's values didn't match its own curve | Fixed |
| 2 | Curve reader followed grid lines | Fixed |
| 3 | Adding Foster values straight to a heatsink gives wrong timing | Avoided |
| 4 | A hand check value was typed wrong | Fixed |
| 5 | Graph legend covered the junction line | Fixed |
| 6 | Model reads low below 0.3 ms | Open |
| 7 | Realistic errors remove most of ThermaGuard's advantage | Smaller, still open |
| 8 | ThermaGuard is blind after a restart | Fixed in the design |
| 9 | The threshold rule let the alarm cheat | Fixed |
| 10 | Filter tests missed a filter that gets stuck | Fixed |
| 11 | Heatsink reading was added with no delay | Fixed |
| 12 | Heatsink input was one bit too small | Fixed |
| 13 | A restart test forgot to restart one version | Fixed |
| 14 | The delayed limit was held to the wrong timer type | Fixed |
| 15 | Random test hid behind the top of the output | Fixed |
| 16 | Reset bugs were only caught at power-up | Fixed |
| 17 | The comparison's limit misses faults from a cold start | Fixed with bug 20 |
| 18 | Breaking the default limit wasn't noticed | Fixed |
| 19 | First chip tests never switched the MOSFET on | Fixed |
| **20** | **The 120 °C default lets some boards overheat** (review 1) | Fixed |
| 21 | The suggested limits for measured boards overheat too (review 2) | Fixed |
| 22 | A slipped reading becomes valid settings (review 3) | Fixed |
| 23 | Three planted bugs passed every test (review 4) | Fixed |
| 24 | `clipped` waits for the clock in a reset (review 5) | Fixed |
| 25 | `too_hot` after a shutdown that wasn't for temperature (review 6) | Fixed |
| 26 | README left out the air temperature and a bad result (review 7) | Fixed |
| 27 | Three loose lines in the spec (review 8) | Fixed |
| 28 | The fast way to run 512 chips forgot a reset | Fixed |
| 29 | The Python formula stepped over a short peak | Harmless, explained |
| 30 | A slow fault that suddenly grows overheats the MOSFET (second review 1, serious) | Fixed |
| 31 | README claimed too much about slipped messages (second review 2) | Fixed |
| 32 | Two small planted bugs passed all 23 chip tests (second review 3) | Fixed |
| 33 | Power limits were never tried with a load just below them | Fixed |
| 34 | The finished gates couldn't be simulated: registers without a reset | Fixed |
| 35 | My own gate test passed although both chips were asleep | Fixed |

**Bugs 20 to 27 were found by an independent reviewer** who didn't write the code. In the Verilog, 24 and 25 were small mistakes and 22 was a weak message format. The serious one, 20, was not a coding mistake: the Verilog did what the spec said, but the spec's number was wrong.

## 1. First MOSFET's values didn't match its own curve

- **Seen:** the first pick was Infineon's IRFB4110. Using its R and tau table as Foster values gave results mostly 9 to 24% above the curve printed in the same figure.
- **Cause:** the figure draws capacitors to ground, which is a ladder and not Foster. Treated as a ladder, the same numbers matched the curve within about 3% at most points.
- **Fix:** switched to the Vishay IRFZ44, whose document names its Foster and Cauer tables separately.
- **Lesson:** "R and tau" in a datasheet doesn't always mean Foster. Test it against the curve.

## 2. Curve reader followed grid lines

- **Seen:** an automatic line tracer reported errors of over 400% for points in the middle of the curve.
- **Cause:** it locked on to horizontal grid lines where they crossed the curve.
- **Fix:** picked 28 positions by hand, away from grid lines, and saved their pixel positions in `data/`.

## 3. Adding Foster values straight to a heatsink

- **Seen:** at 100 W the junction hit 175 °C after 10 ms with this shortcut, and 104 ms with the proper join. I ran the shortcut on purpose to see how much it matters.
- **Cause:** the shortcut sends full power through the grease instantly, so the grease adds its whole temperature step at time zero.
- **Fix:** the model converts Foster to Cauer first. The shortcut stays in `run_comparison.py` as a comparison.

## 4. A hand check value was typed wrong

- **Seen:** the sensor lag check showed +1.4% error.
- **Cause:** 7.80 was typed in, but the working gives 1.568 × 5 = 7.84.
- **Fix:** corrected the hand value. The error is now +0.9%. The model wasn't changed.

## 5. Graph legend covered the junction line

- **Seen:** in the first picture the legend sat on top of the blue line.
- **Fix:** moved the legend below the graph.

## 6. Model reads low below 0.3 ms (open)

- **Seen:** up to 67% below the datasheet curve at 0.03 ms.
- **Cause:** Vishay's four-part fit is loose at very short times.
- **Effect:** under 2 °C at 100 W, so it doesn't change today's result. It would matter for short pulses of many hundreds of watts.
- **Possible fix:** fit an extra RC pair to the curve. Not done, because those values would be mine and not Vishay's.

## 7. Realistic errors remove most of ThermaGuard's advantage (smaller, still open)

- **Step 3 update:** on step 3's cases, with the heatsink input, full errors give 24% false shutdowns against 55% for the best simple rival. Measuring the grease joint would bring it to 11%. The text below is from step 2.

- **Seen:** with perfect values ThermaGuard makes no false shutdowns. With full errors it makes 56% to 72%, depending on the random boards used for tuning, and the simple limit makes 80%.
- **Cause:** to catch every fault on the worst board, its threshold drops from 167 °C to 136 °C. Most safe bursts peak above that. The grease joint is the biggest unknown, since sources give 0.5 and 1.0 °C/W for the same kind of joint.
- **Possible fix:** measure the grease joint on the real board, or read the heatsink temperature instead of the air. In simulation, knowing the joint exactly gives 30%, and doing both gives 8%. Neither is done on real hardware.

## 8. ThermaGuard is blind after a restart (fixed in the design)

- **Step 3 update:** the chip now reads the heatsink. In simulation it misses 0% of the faults after a restart, and the old air version misses 50%. The text below is from step 2.

- **Seen:** if the chip restarts while the heatsink is hot, it misses 63% of 100 W faults and 56% of 40 W faults.
- **Cause:** it starts by assuming a cold heatsink and needs minutes to learn otherwise.
- **Possible fix:** reading the heatsink temperature brings this to 0% and 0.2% in simulation. This is the open choice in SPEC.md, section 8.

## 9. The threshold rule let the alarm cheat

- **Seen:** the first rule picked an alarm threshold exactly at the hottest healthy reading.
- **Cause:** the rule only said "don't trip a healthy board", so it allowed a gap of zero. On a real board, any small change would trip it.
- **Fix:** every threshold must now sit at least 2 °C (or 2 W) above any healthy reading, for all three methods.

## 10. Filter tests missed a filter that gets stuck

- **Seen:** a 20-fraction-bit version of the filter passed the first tests with 0.06 °C error, although the arithmetic says it can stop up to 1 °C away from the right answer.
- **Cause:** every test had big power changes. The filter only sticks when the change is tiny and slow.
- **Fix:** added a test that moves from 10 to 10.2 W and waits 250 s. The 20-bit version now fails with 0.58 °C, and the chosen 26-bit version passes.
- **Lesson:** a passing test only counts if it could have failed.

## 11. Heatsink reading was added with no delay

- **Seen:** step 2's first try at a heatsink input was 0.47 °C off, just inside the 0.5 °C limit.
- **Cause:** not rounding. When the heatsink warms, the junction follows about 0.4 s later, and the filter ignored that. More bits would never have helped.
- **Fix:** every section now also slides toward its share of the heatsink temperature. The maths error is now zero and rounding leaves 0.04 °C. The limit wasn't touched.
- **Lesson:** before adding bits, find out whether the error comes from rounding or from the maths.

## 12. Heatsink input was one bit too small

- **Seen:** while writing the new spec. Version 1's 12-bit temperature input stops at 127.94 °C.
- **Cause:** 12 bits were chosen for air. In a slow 25 W fault the heatsink is near 137 °C when the junction reaches 175 °C, so the filter would have read low.
- **Fix:** 13 bits, up to 255.94 °C, and a test with the heatsink above 128 °C.

## 13. A restart test forgot to restart one version

- **Seen:** the old air-input ThermaGuard missed 0% of faults after a restart. Step 2 had said 56% to 63%.
- **Cause:** my new code cleared the memory of the heatsink version but not of the air version.
- **Fix:** both are cleared. The air version now misses 50%. The main table never used this code.

## 14. The delayed limit was held to the wrong timer type

- **Seen:** the delayed limit looked poor for circuits up to 60 W.
- **Cause:** my code kept the timer type that was best for 300 W circuits. The test plan says to pick it again for each size.
- **Fix:** it is picked again. At 60 W the delayed limit went from 42% to 31% false shutdowns. That bug was unfair to ThermaGuard's rival.

## 15. Random test hid behind the top of the output

- **Seen:** all tests passed, but 58,631 of 61,045 random samples were at the top of the output.
- **Cause:** most random powers up to 1024 W mean far more than 512 °C, so the output just says "maximum". A wrong number inside would not show.
- **Fix:** the testbench also compares the exact sum inside the filter, and test 7 got 20,000 random samples that stay in range.

## 16. Reset bugs were only caught at power-up

- **Seen:** when I broke the reset on purpose, the very first test failed instead of the reset tests.
- **Cause:** in simulation everything is unknown at power-up, so any reset bug shows at once. That says nothing about a reset in the middle of a run.
- **Fix:** those broken copies now start with clean values. Then the bugs are caught by later resets, and the "reset doesn't stop a calculation" bug by test 12, as it should be.

## 17. The comparison's limit misses faults from a cold start (see 20)

- **Update:** lowering the default to 120 °C was not enough. Bug 20 has the real fix. The text below is from before the review.

- **Seen:** while choosing the chip's default limit. At 136.5 °C, a 63 W fault from a cold start gets through on 16.5% of the badly matched boards.
- **Cause:** the four-method comparison always starts from a warm, healthy board. With a cold heatsink more of the 175 °C is inside the MOSFET, where ThermaGuard's values are least certain. A chip that restarts by itself will meet that case.
- **Fix:** the default is 120 °C, just below the 120.9 °C that the worst of 1,000 boards needs at 40 °C air. The price is 44.5% false shutdowns from a warm start instead of 24%. The delayed power limit makes 55%.
- **Still open:** the comparison's own tables don't contain cold starts. At 25 °C air even 120 °C misses 0.6% of the boards at 65 W, and 115 °C is needed.
- **Lesson:** a threshold is only as good as the starting points it was tuned on.

## 18. Breaking the default limit wasn't noticed

- **Seen:** 37 of 38 bugs that I put in on purpose were caught. A default limit of 120.02 °C instead of 120 °C passed every test.
- **Cause:** in a fault the estimate jumps over the limit by more than that, so the shutdown came on the same step.
- **Fix:** test 17 now steers the estimate to exactly one count below the default limit, holds it there, and then puts it exactly on the limit.

## 19. First chip tests never switched the MOSFET on

- **Seen:** my first version of test 1 showed 0 shutdowns and 0 switch-ons.
- **Cause:** the test script sent 10 W even while the MOSFET was off. The estimate then stays above the 90 °C restart temperature forever. A real MOSFET that is off uses no power.
- **Fix:** the scripts send 0 W while it is off, and every test now has a minimum number of shutdowns and switch-ons that it must reach.

## 20. The 120 °C default lets some boards overheat (review, problem 1)

- **Seen by the reviewer:** a cold start in 25 °C air and a 64 W fault. The junction reached 180.6 °C. In 40 °C air the worst corner reached 179.7 °C.
- **Cause:** three mistakes of mine. I chose the number for 40 °C air only, although cool air is worse. I knew that 25 °C air failed and wrote it down instead of fixing it. And I trusted 1,000 random boards, which never include the worst corner.
- **Fix, Sai's idea:** put the safety margin on the junction's rise above the heatsink instead of lowering the limit. On new boards it makes 18% false shutdowns, a lower fixed limit 40%. The plan was saved before the first run.
- **Test:** test 29 runs the reviewer's cases B to F on the real Verilog. With the old limits they reach the same 176.5 to 180.7 °C as in the review. With the new settings the hottest is 171.4 °C. The three closest calls I could find reach 172.7 to 173.6 °C.
- **Lesson:** "0 of 1,000 random boards failed" is not "safe". Try the corners and the whole temperature range, and never pick and check a number on the same boards.

## 21. The suggested limits for measured boards overheat too (review, problem 2)

- **Seen by the reviewer:** 169.8 °C on a perfectly matched board gave 176.5 °C. The spec's 141 °C and 115 °C failed as well.
- **Cause:** 169.8 °C was tuned for warm starts. For the other two I had not tried the corners.
- **Fix:** the spec now has settings for exact, half and full errors, each safe from a cold start between 0 and 40 °C air. Test 29 runs them.

## 22. A slipped reading becomes valid settings (review, problem 3)

- **Seen by the reviewer:** if the chip misses the first clock pulse and sees an extra one at the end, an 80 W reading became "limit 160 °C".
- **Cause:** the first bytes were `0x01` and `0x02`, one shift apart. And a check byte that starts from 0 often stays right when everything shifts.
- **Fix:** first bytes `0xCA` and `0xF4`, which can't look like each other after a slip of 1 to 7 bits, and a check that starts at 0xFF.
- **Test:** `slip_check.py` tries every possible reading, and test 27 sends slipped messages to the Verilog.

## 23. Three planted bugs passed every test (review, problem 4)

- **Seen by the reviewer:** a default wait of 1 step, a default time step of 100 clocks, and a bit counter that wraps around.
- **Cause:** every testbench overrode the two defaults, so the numbers that get built were never tested. Test 9 stopped at 100 bits.
- **Fix:** tests 1 and 30 override nothing, and test 9 goes up to 128 bits. `break_chip.py` now contains 23 of the reviewer's 24 bugs. The last one changes nothing at the pins, so no test could see it.
- **Found again while fixing:** my first new test 9 still missed the bit counter bug, because the check byte refused the long message anyway. Now the check byte of those messages is right too, so only the counter can refuse them. Test 18 also missed one of the reviewer's bugs (`clipped` ignored while off) and got three more cases. And one line of the new `too_hot` rule could be left out without any change, so I removed it.
- **Lesson:** test what you ship, not a convenient version of it.

## 24. `clipped` waits for the clock in a reset (review, problem 5)

- **Cause:** the pin came straight from the filter, whose reset waits for the clock.
- **Fix:** one AND gate with the reset. Tests 21 and 28 check it.

## 25. `too_hot` after a shutdown that wasn't for temperature (review, problem 6)

- **Seen by the reviewer:** a high reading, then silence. The chip switched off for missing data. When the sender came back, `too_hot` was 1.
- **Cause:** the filter goes on with the last reading, so the estimate climbed although the MOSFET was off. `too_hot` was set for any hot estimate.
- **Fix:** `too_hot` only changes when the MOSFET is really switched off or on. Test 28.

## 26. README left out the air temperature and a bad result (review, problem 7)

- **Fix:** the README names the air range, and has the row for safe loads of 25 to 30 W that the test plan promised. All methods do badly on it.

## 27. Three loose lines in the spec (review, problem 8)

- "Unbroken good readings" now says what is really counted.
- The hint about `no_data` after a reset was useless. The spec now asks the sender to repeat its settings.
- 17 °C for 300 µs came from the model, which reads low there. The datasheet curve gives 19 °C.

## 28. The fast way to run 512 chips forgot a reset

- **Seen:** `chip_farm.cpp` stopped with "the quick way differs from the full one". It works out only the serial input while the rest of the chip is quiet, and checks itself against the full chip every 61st time.
- **Cause:** when a run ended, its chip was reset in the middle of that quiet time. Then the rest of the chip isn't quiet.
- **Fix:** the full chip is worked out for 12 clocks after any reset. After that: no difference in 5.5 billion steps, and 1,000 of 1,000 runs identical to the untouched Verilog.
- **Lesson:** a shortcut needs a built-in check against the slow way. No result had been used yet.

## 29. The Python formula stepped over a short peak

- **Seen:** in 22 of 221,203 runs the Verilog and Python disagree, always within 0.04 °C of the limit.
- **Cause:** in 3 of them Python was wrong. The cautious temperature peaked between two of its moments in time. In the other 19 the Verilog's rounding decides. None of the 22 is a real fault.
- **Kept as it is:** the final table uses the Verilog, and the tuning leaves 1 °C of room.

## 30. A slow fault that suddenly grows overheats the MOSFET (second review, problem 1, serious)

- **Seen by the reviewer, and seen again here:** a small fault warms the junction to about 170 °C with the chip still on. Then the power jumps to 300 W. The junction reached 184.5 °C on the worst board with the default, and 178.5 °C on the exact board with its 165 °C setting.
- **Cause:** the chip needs up to 326 µs to react: 100 µs to measure, 126 µs to send and decide, and 100 µs more if one message gets lost. In that time 300 W adds about 20 °C. The limit left no room for that. Every fault in my plans started from a healthy board, so no test showed it.
- **Fix:** settings only. The default is now **141.5 °C with 5/8** instead of 171 °C with 6/8. The suggested settings for better known boards changed too (SPEC_CHIP.md section 6). The logic is the same.
- **The price:** more false shutdowns. The numbers are in the README.
- **Test:** test 31. The reviewer's five cases overheat with the old settings and stay below 175 °C with the new ones, even with a lost message on top. So do the three worst cases that I could find.
- **Lesson:** a protection must also be safe one moment before it would have switched off.

## 31. README claimed too much about slipped messages (second review, problem 2)

- **The claim:** a message whose bits slip by 1 to 7 places is refused, "whatever it says".
- **What's true:** that holds when the whole message slips. If a clock pulse is missed in the middle and one bit is read twice later, only the bits in between move. Then only the check byte can notice.
- **Measured** with `model/partial_slip.py`, for every pair of places in 20,000 random messages: **1 in 619** of the changed settings messages gets through, and 1 in 4,131 raises the limit by more than 1 °C. For readings it is 1 in 848. The reviewer found 1 in 810 and 1 in 5,800 with a different mix of messages. No settings message ever became a reading, or the other way round.
- **Fix:** the README and the spec now say this. Sending the settings again regularly repairs it.

## 32. Two small planted bugs passed all 23 chip tests (second review, problem 3)

- **The first:** the rise is taken from the heatsink reading that the filter used, not from the newest one. That only matters when a reading arrives in the 14 clocks between a step and its decision.
- **The second:** the rise loses its lowest bit. That only matters within 15/512 °C of the limit.
- **Fix:** test 32 sends readings on every clock around the decision, and puts the limit where only the last bit decides. It catches both. Both are in `break_chip.py` now.

## 33. Power limits were never tried with a load just below them

- **Seen:** while scoring the growing faults. The fixed limit of 20.25 W should have been safe, but 13 of 2,000 boards could still overheat.
- **Cause:** my list of lasting loads starts at 22 W. On a board with a low power reading, 21.7 W still reads as less than 20.25 W. So the limit never trips, and on the worst boards 21.7 W is already too much. The old delayed limit has the same gap. So the last comparison was a little too kind to both.
- **Fix:** the watts must now also be safe for a load just below them, for as long as it likes. The fixed limit went from 20.25 to 18.25 W. The delayed ones were already tuned with that check in this round. ThermaGuard doesn't look at watts alone, and its search went down to 12 W.

## 34. The finished gates couldn't be simulated: registers without a reset

- **Seen:** the first layout was fine, but Tiny Tapeout's own test on the finished gates failed. After the first reading, `clipped` was "unknown", neither 0 nor 1.
- **Cause:** 263 flip-flops of the filter had no reset. The Verilog never uses their first values. In the finished gates the "unknown" still spreads, because a simulated gate doesn't know that two paths cancel out.
- **Would a real chip have failed?** Probably not. Started 200 times with random values, the gates gave the right pins every time. With the unknowns set to 0, the failing test passed.
- **Fix:** in the chip, not in the test. The reset now clears all of them.
- **Test:** `test/test.py` on the gates, and `run_gates.sh`, which counts an unknown value as wrong. It fails with the first layout.

## 35. My own gate test passed although both chips were asleep

- **Seen:** the new test that runs the gates beside the Verilog said PASS, with "0 steps" in its output.
- **Cause:** the simulator Verilator 5.020 lost the line `flip[w] = ~flip[w]`, so the reset never ended. Two sleeping chips agree perfectly.
- **Fix:** another way to write the same line. And the test now fails if the chip did fewer steps, or refused fewer messages, than it should.
- **Seen next:** 6 of 16 gates swapped on purpose still went unnoticed, because five pins show little of the arithmetic. So the test now compares the memory inside too.
- **Lesson:** a comparison must also prove that something happened. And swapping gates on purpose showed a hole that reading the test didn't.

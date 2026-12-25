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
| 17 | The comparison's limit misses faults from a cold start | Default lowered, still open for the comparison |
| 18 | Breaking the default limit wasn't noticed | Fixed |
| 19 | First chip tests never switched the MOSFET on | Fixed |

**No bug was found in the Verilog itself so far.** Both the filter and the whole chip matched Python on their first full run, so I spent the effort on testing the tests (15, 16, 18, 19). A reviewer who didn't write the code comes next.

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

## 17. The comparison's limit misses faults from a cold start (default lowered)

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

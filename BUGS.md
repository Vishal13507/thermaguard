# Bug log

Real problems met while building, with the cause and the fix.

| # | Problem | Status |
|---|---|---|
| 1 | First MOSFET's values didn't match its own curve | Fixed |
| 2 | Curve reader followed grid lines | Fixed |
| 3 | Adding Foster values straight to a heatsink gives wrong timing | Avoided |
| 4 | A hand check value was typed wrong | Fixed |
| 5 | Graph legend covered the junction line | Fixed |
| 6 | Model reads low below 0.3 ms | Open |
| 7 | Realistic errors remove most of ThermaGuard's advantage | Open |
| 8 | ThermaGuard is blind after a restart | Open |
| 9 | The threshold rule let the alarm cheat | Fixed |
| 10 | Filter tests missed a filter that gets stuck | Fixed |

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

## 7. Realistic errors remove most of ThermaGuard's advantage (open)

- **Seen:** with perfect values ThermaGuard makes no false shutdowns. With full errors it makes 56% to 72%, depending on the random boards used for tuning, and the simple limit makes 80%.
- **Cause:** to catch every fault on the worst board, its threshold drops from 167 °C to 136 °C. Most safe bursts peak above that. The grease joint is the biggest unknown, since sources give 0.5 and 1.0 °C/W for the same kind of joint.
- **Possible fix:** measure the grease joint on the real board, or read the heatsink temperature instead of the air. In simulation, knowing the joint exactly gives 30%, and doing both gives 8%. Neither is done on real hardware.

## 8. ThermaGuard is blind after a restart (open)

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

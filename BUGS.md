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

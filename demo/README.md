# The demo page

Open [`thermaguard_demo.html`](thermaguard_demo.html) in any browser, on a computer or a phone. It is one file, needs no internet and sends nothing anywhere.

Change the power, and see when each of the five methods switches off, and whether that was right.

| You can change | Choices |
|---|---|
| Power after the jump | 10 to 300 W, in steps of 1 W |
| How long | 1 ms to 10 s, or for good |
| Before the jump | Warm (10 W for a long time) or cold |
| Air | 0, 20 or 40 °C |
| Board | Average, or the two worst corners: hotter and cooler than the chip thinks |
| Settings of all five methods | Safe for any board, or made only for the average one |

**It is a simulation.** It uses the same circuit, settings and rules as [the final comparison](../README.md#the-final-comparison). The score table on the page is copied from `results/` by the program that builds it.

## Is it right?

The real output is in `results/demo_test_output.txt` and `results/demo_browser_output.txt`.

| Check | Result |
|---|---|
| Against the Python model, in everything that the page can show | 62,856 cases, **0 differences** |
| Against the real Verilog, through its pins | **953 of 954** the same decision, 356 of them right at the edge. In the one other case the value is 0.015 °C away from the limit |
| Reaction | The Verilog switches off up to 0.3 ms later than the page says (99% of the cases, at most 0.51 ms). It works in steps of 0.1 ms |
| Bugs put in on purpose | **17 of 17** noticed |
| In a real browser (WebKit, the engine of Safari) | **24 of 24 checks pass**, from 320 to 1,280 pixels wide, light and dark |

**What it doesn't show:** switching on again, a slow fault that suddenly jumps higher, noise, lost messages. "Made only for the average board" isn't safe on the hotter board: there the page shows ThermaGuard missing faults, and that is right.

## The files

| File | What it does |
|---|---|
| `template.html` | How the page looks |
| `engine.js` | Its calculation |
| `../model/make_demo.py` | Puts both together with the numbers of the boards and settings |
| `../model/test_demo.py`, `run_page.js`, `../run_demo_tests.sh` | Check the calculation |
| `check_in_browser.py` | Opens the page in a browser and uses it |

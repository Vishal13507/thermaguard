# ThermaGuard

A small chip, written in Verilog, that works out how hot a power MOSFET is **inside** and switches it off before it gets too hot.

**Status:** finished in simulation, with a chip layout that fits into 6 [Tiny Tapeout](https://tinytapeout.com) tiles. **No real chip or board exists, and the layout was not submitted.** All tests pass.

## What it does

An ordinary alarm sits on the heatsink, and the heatsink warms up slowly. At 100 W the inside of the MOSFET passes its limit of 175 °C in about 0.1 s, but the alarm needs about 10 s ([how this was calculated](MODEL.md)).

1. Another chip measures the power and the heatsink temperature. It sends both to ThermaGuard over 3 wires, every 0.1 ms.
2. ThermaGuard calculates the temperature inside.
3. It adds a safety margin. If the result reaches the limit, it switches the MOSFET off.
4. It also switches off when readings are missing or can't be trusted.
5. After at least 1.6 s, and when it is cool enough, the MOSFET may go on again.

[How the chip works, with its pins and tests](HOW_IT_WORKS.md)

## Try it

Open [`demo/thermaguard_demo.html`](demo/thermaguard_demo.html) in a browser, on a computer or a phone. Change the power and see what five methods do. It also shows loads that ThermaGuard gets wrong. [More about the page](demo/README.md)

## Results

Five methods, tuned by the same rule and scored on 2,000 simulated boards that none of them had seen:

| Method | Faults missed | Sudden jumps missed | Safe bursts shut down for nothing |
|---|---|---|---|
| **ThermaGuard** | **0%** | **0%** | **29.7%** |
| Delayed limit + alarm | 0% | 0% | 81.4% |
| Delayed limit | 0% | 0% | 100% |
| Fixed limit | 0% | 0% | 100% |
| Alarm on the heatsink | 86.8% | 77.5% | 1.2% |

**ThermaGuard wins by the rule written down before the run:** never miss a fault, then stop as few safe loads as possible. On better known boards it wins too: 18.1% against 66.5%, and 8.7% against 52.5%. [The whole comparison](FINAL_COMPARISON.md)

![Suddenly growing faults missed and safe bursts shut down, for all five methods](figures/final_comparison.png)

**Where it loses:**

- **Loads that last:** it stops 93% of the safe 25 and 30 W loads that never end. The slow alarm stops 80%.
- **Speed:** at 100 W it needs about 13 ms from a warm start. The power limits need less than 1 ms.
- **Small circuits:** if the power can't go above 40 W, a delayed limit with an alarm is nearly as good (2.3% against 0%) and much simpler. I would use that.

**The chip:**

| | |
|---|---|
| Gates (Yosys) | 7,461 |
| Layout | 6 tiles, 60.4% full, 0 drawing errors, all 19 of Tiny Tapeout's prechecks pass |
| Speed | The slowest path needs 45.9 of 100 ns, so 10 MHz is fine |

[More about the layout](LAYOUT.md)

## Run it

For Ubuntu 24.04. On other systems the package names may differ.

```
sudo apt-get install iverilog verilator yosys g++ nodejs python3-venv
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
./run_tests.sh
./run_chip_tests.sh
```

The first script checks the thermal filter and ends with `ALL TESTS PASSED`. The second one checks the whole chip and ends with `ALL 24 CHIP TESTS PASSED`.

`./run_all_tests.sh` runs everything. It also puts 163 bugs in on purpose, to prove that the tests notice them. It takes about 25 minutes on 4 cores. [The last output](results/all_tests_output.txt), [every script and file](RUN.md)

## Limitations

- **Everything is simulated.** Real parts could behave in ways that the model doesn't know.
- **All simulated boards are the same kind of circuit as ThermaGuard's own model.** That helps ThermaGuard. The percentages also depend on my list of loads.
- **It needs a good setting.** The default is made for an unknown board, and stops 34% of the safe bursts even on a perfect one. A measured board can get a better setting over the 3 wires.
- **Not covered:** jumps above 300 W, two lost messages right at a jump, air below 0 or above 40 °C, a loose sensor that still gives a believable temperature.
- **It is close.** The hottest junction in the chip's tests was 173.8 °C, with a limit of 175 °C.
- **1,665 warnings in the layout** about signals that change slowly, in the slowest corner only. At normal conditions there are at most 12.
- **The reviewer hasn't seen everything.** The last changes, a reset for all registers and the wrapper for Tiny Tapeout, came after the second review.

[Everything it can't notice](SPEC_CHIP.md), section 8

## Bugs found on the way

35 problems are written down in [BUGS.md](BUGS.md). 32 are fixed or avoided, and one is harmless. Two stay open:

- The temperature model reads low in the first 0.3 ms after a jump.
- When the chip's numbers don't fit the board, ThermaGuard loses much of its advantage. Measuring the board helps.

The two worst ones were found by the reviewer, and are fixed:

| Bug | How bad |
|---|---|
| **Cold start:** some boards passed 175 °C with the first setting | Up to 180.7 °C |
| **Sudden jump:** a slow fault that suddenly grew to 300 W was too fast for the second setting | 750 of 2,000 badly matched boards could be pushed over 175 °C. The first estimate, about 0.3%, was far too low |

## Built with AI

**AI helped build this project.** An AI assistant (Claude) wrote the Verilog, the Python, the tests and these pages. The project's owner decided what to build, in which order, and by which rules: score on boards that no method has seen, add a fifth and stronger rival, never weaken a test, never invent a result. The reviewer was a second AI session that hadn't written the code. It still needs a review by a person with chip experience.

## All pages

| Page | What is in it |
|---|---|
| [HOW_IT_WORKS.md](HOW_IT_WORKS.md) | The shutdown logic, the serial input, the thermal filter, and their tests |
| [FINAL_COMPARISON.md](FINAL_COMPARISON.md) | The five methods, with all tables |
| [MODEL.md](MODEL.md) | The temperature model, where every number comes from, and how it was checked |
| [LAYOUT.md](LAYOUT.md) | The chip layout |
| [demo/README.md](demo/README.md) | The demo page and its checks |
| [RUN.md](RUN.md) | Every script and file |
| [BUGS.md](BUGS.md) | What went wrong on the way |
| [SPEC_CHIP.md](SPEC_CHIP.md), [SPEC.md](SPEC.md) | What the whole chip, and its filter, must do |
| [TEST_PLAN_FINAL.md](TEST_PLAN_FINAL.md), [TEST_PLAN_GROWING.md](TEST_PLAN_GROWING.md) | The rules of the comparison, written before any run |
| [TEST_PLAN.md](TEST_PLAN.md) | The loads, and why the errors have the sizes they have |
| [TEST_PLAN_COLD_START.md](TEST_PLAN_COLD_START.md) | How the fix for cold starts was chosen, written before any run |
| [EARLIER_COMPARISONS.md](EARLIER_COMPARISONS.md) | The first two comparisons, now replaced |

**About old step numbers:** parts are named by what they are, because the plan was renumbered on the way. In older pages, comments and file names, "step 1" is the model, "step 2" the first comparison, and "step 3" the four-method comparison with the thermal filter.

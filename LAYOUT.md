# The chip layout, with Tiny Tapeout's official template

A layout is the drawing of every gate and wire that a chip factory would need. This one was made with Tiny Tapeout's own GitHub template and tools. **It was not submitted, and nothing was paid.**

| Question | Answer |
|---|---|
| Does it fit? | **Yes, in 3x2 = 6 tiles**, 60.4 % full |
| Gates, simple count by Yosys | **7,461** |
| Gates in the finished layout | 8,475, plus 9,152 that only fill space or connect power |
| Fast enough for 10 MHz? | **Yes.** The slowest path needs 45.9 of 100 ns, even at 1.60 V and 100 °C |
| Errors in the drawing | **None.** Drawing rules, wiring against the netlist, and antennas: 0 errors each |
| Tiny Tapeout's own precheck | **All 19 checks pass** |
| Do the finished gates behave like the Verilog? | **Yes.** Tiny Tapeout's own test and 11 longer ones pass |
| Tries | 2. The first one gave a layout too, but its gate test failed |

![The layout](layout/layout.png)

*0.51 mm wide, 0.23 mm high. Every small block is a gate, or filler without a function.*

## The rules it has to follow

All read on 26 December 2026.

| Rule | Value | This chip | Source |
|---|---|---|---|
| Sizes to choose from | 1x1, 1x2, 2x2, 3x2, 4x2, 6x2 or 8x2 tiles | 3x2 | [template, info.yaml](https://github.com/TinyTapeout/ttsky-verilog-template/blob/main/info.yaml) |
| Size of 3x2 tiles | 508.76 x 225.76 µm | the same | [tile_sizes.yaml](https://github.com/TinyTapeout/tt-support-tools/blob/main/tech/sky130A/tile_sizes.yaml) |
| Gates in one tile | "about 1000 digital logic gates, depending on their size" | about 1,400 (small ones) | [FAQ](https://tinytapeout.com/faq/) |
| Pins | 8 in, 8 out, 8 two-way, clock, reset | 3 in, 5 out | [GPIO page](https://tinytapeout.com/specs/gpio) |
| Reset | active low | the same | [GPIO page](https://tinytapeout.com/specs/gpio) |
| Clock | 1 Hz to 66.5 MHz | 10 MHz | [clock page](https://tinytapeout.com/specs/clock/) |
| Where SPI wires go | CS, MOSI, MISO, SCK in this order | `ui[0]`, `ui[1]`, unused, `ui[3]` | [pin advice](https://www.tinytapeout.com/specs/pinouts) |

**Why not fewer tiles?** The next smaller size, 2x2, has 0.076 mm². The gates alone cover 0.067 mm², which would fill it to about 89 %. The template says that its density setting went up to 80 % for some users. So I didn't try 2x2: that is arithmetic, not a measurement.

## The two tries

| | Try 1 | Try 2 |
|---|---|---|
| What changed | Template as it is, 3x2 tiles, clock 100 ns | The reset now clears every register of the filter |
| Layout finished | Yes, after 37 minutes | Yes, after 44 minutes |
| Tiles full | 58.0 % | 60.4 % |
| Gates / filler | 7,638 / 8,983 | 8,475 / 9,152 |
| Slowest path (1.60 V, 100 °C) | 50.6 ns of 100 | 45.9 ns of 100 |
| Hold time to spare, worst case | 0.107 ns | 0.109 ns |
| Drawing rules, wiring check, antennas | 0 errors | 0 errors |
| Precheck | 19 of 19 pass | 19 of 19 pass |
| **Tiny Tapeout's gate test** | **Failed** | **Passes** |

**Why try 1 failed its gate test.** 263 flip-flops of the filter had no reset. The Verilog never uses their first values. But a simulator marks them as "unknown", and in the finished gates that spread to the pins. Would a real chip have worked? I started the gates 200 times with random values, and the pins matched the Verilog every time. So it was a problem of the simulation. I still fixed it in the chip and not in the test: now everything is known after a reset (BUGS.md, 34). It costs about 4 % more area.

## Does the finished chip still do the same?

| Test | What it compares | Result |
|---|---|---|
| `run_tiny_tapeout.sh` | The wrapper against the chip alone, all 24 outputs, on every clock | 7 of 7 pass |
| `break_wrapper.py` | 15 wiring mistakes put in on purpose, like an upside-down reset | 15 of 15 caught |
| `test/test.py` on GitHub | Through the pins, on the Verilog | Passes |
| The same on the gates, with SkyWater's own gate models | | **Passes** |
| `run_gates.sh` | The gates against the Verilog on every clock: all outputs and 432 bits of memory inside. One run goes through a switch-on and a shutdown, 16.6 million clocks | 11 of 11 pass, 0 wrong |
| `run_gates_start.sh` | 200 random start values | 200 of 200 the same |
| `results/replay_after_reset.txt` | The final comparison's 269,203 runs with today's settings, on the Verilog with the new reset | All identical to the ones from before |
| `break_gates.py` | 16 gates swapped on purpose, one at a time | 16 of 16 noticed |

## Warnings, and what they mean

| Warning | What it means here |
|---|---|
| 1,665 pins with slow edges in the slowest corner, at most 12 at normal conditions | The signals there change more slowly than the gate library advises, nearly all in the slowest corner (1.60 V, 100 °C). The timing numbers above already include it. It isn't an error for Tiny Tapeout, but it isn't perfect either |
| 2 wires drive more gates than advised (11 and 12, the advice is 10) | The same kind of advice |
| 8 lint warnings | Different bit widths in a calculation or comparison (6), a few unused bits (1), and one register used both as a reset and as a value (1). I looked at each one. They are on purpose |
| 14 unconnected pins | The inputs that this chip doesn't use |
| KLayout's rule check skipped | The template switches it off in the layout step. The precheck runs KLayout's checks later |

## What this doesn't show

- **No real chip exists.** Everything here is calculated.
- `run_gates.sh` checks the logic, not the timing. The timing comes from the layout tools, with their typical settings for signals on the pins.
- Tiny Tapeout's gate test, with my `test/test.py`, is short, 0.7 ms of chip time. The long runs are mine, with gate models that Yosys made from SkyWater's library.
- Radiation, supply dips, and wires that change exactly on a clock edge.
- Whether a shuttle has 6 free tiles, and what they cost. I didn't look, because nothing gets submitted.

## Run it again

The layout runs on GitHub when `rtl/`, `src/`, `test/` or `info.yaml` change on a branch other than main. It takes about 40 minutes of the free time for private repositories ([2,000 minutes a month](https://docs.github.com/en/billing/concepts/product-billing/github-actions) at today's price). The template's viewer page is left out, because [GitHub Pages is always public](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site).

To copy the results into `layout/`, write the number of the run into `layout/run_id.txt` and push it. Then:

```bash
./run_tiny_tapeout.sh && python3 break_wrapper.py       # the wrapper, about 3 minutes each
./run_gates.sh && ./run_gates_start.sh                  # the finished gates, about 3 minutes
python3 break_gates.py                                  # about 5 minutes
```

| File | What it is |
|---|---|
| `info.yaml`, `src/project.v`, `src/config.json`, `docs/info.md` | What Tiny Tapeout needs. In `config.json` only the clock was changed |
| `layout/gates.v`, `layout/cells.v` | The finished gates, and what each kind of gate does |
| `layout/layout.gds.xz`, `layout/layout.png` | The drawing itself, and a picture of it |
| `layout/metrics.json`, `layout/timing_*`, `layout/limits_*`, `layout/lint.txt`, `layout/precheck.md` | The tools' own reports |

# Run everything

[Back to the short version](README.md)

**All tests at once:** `./run_all_tests.sh`. It prints one line for each script and takes about 25 minutes on 4 cores.

**Everything, one by one,** the simulations first and then the tests:

```
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cd model
python3 run_checks.py
python3 run_comparison.py
python3 compare_methods.py
python3 filter_fixed.py
python3 compare_four.py
python3 compare_four_repeats.py
python3 filter_heatsink.py
python3 cold_start_fix.py
python3 slip_check.py quick
python3 partial_slip.py
python3 final_compare.py
cd ..
./run_tests.sh
python3 break_it.py
./run_chip_tests.sh
python3 break_chip.py
./run_closed_loop.sh
./run_cold_start.sh
./run_growing.sh
./run_tiny_tapeout.sh
python3 break_wrapper.py
./run_gates.sh
./run_gates_start.sh
python3 break_gates.py
./run_demo_tests.sh
python3 demo/check_in_browser.py
```

| What | Time on 4 cores | Needs |
|---|---|---|
| Most scripts | A minute or less | Python with the packages of `requirements.txt`, and Icarus Verilog for the tests |
| `compare_four_repeats.py`, `run_chip_tests.sh` | A little more | The same |
| `run_closed_loop.sh` | About two minutes | The same |
| `run_cold_start.sh`, `run_growing.sh` | Up to five minutes | Verilator and g++ too |
| `cold_start_fix.py` | Up to five minutes | Python |
| `run_tiny_tapeout.sh`, `run_gates.sh`, `run_gates_start.sh`, `break_gates.py` | A few minutes | Verilator, g++ and Yosys too |
| `run_demo_tests.sh` | About a minute and a half | Node.js, and what `final_compare.py` needs |
| `demo/check_in_browser.py` | Under a minute | `webkit2gtk-driver` and `xvfb` |
| **`final_compare.py`** | **About two hours** | Verilator, g++, Yosys and a processor with AVX-512 |

Ubuntu's names for the packages: `iverilog verilator yosys g++ nodejs`.

## What is in which file

| File | What it does |
|---|---|
| `model/final_compare.py` | **The final comparison**, starts all the others below |
| `model/final_bench.py`, `model/final_tune.py` | Its simulated boards, and the tuning rule |
| `model/final_report.py`, `model/final_graph.py` | Its tables and graph |
| `sim/make_farm.py`, `sim/chip_farm.cpp` | Play 512 simulated boards at once on the real Verilog |
| `model/growing.py`, `model/growing_tune.py`, `model/growing_compare.py` | Faults that suddenly grow: what they need, the tuning with them, and the scoring |
| `model/growing_reset.py`, `model/growing_variants.py` | Extra checks: a jump right after a reset, and what faster logic would buy |
| `model/thermal_model.py` | The model and every number it uses |
| `model/run_checks.py` | Hand checks and datasheet curve check |
| `model/run_comparison.py` | The model: fault sweep, alarm comparison, the graph |
| `model/compare_methods.py` | First comparison: the three methods on 1,000 boards |
| `model/filter_fixed.py` | First comparison: the older filter that read the air |
| `model/step3_cases.py` | Four methods: cases, error sizes and seeds |
| `model/compare_four.py` | Four methods: main table |
| `model/compare_four_repeats.py` | Four methods: repeats and both graphs |
| `model/filter_heatsink.py` | The filter in whole-number arithmetic, exactly as the Verilog does it |
| `model/make_vectors.py` | Writes the test files for the Verilog |
| `model/cold_start_fix.py`, `model/cold_start_report.py` | Where the default limit and margin come from |
| `model/default_limits.py` | The first version's limit, replaced |
| `model/slip_check.py`, `model/partial_slip.py` | Whole and partly slipped messages: which ones are refused |
| `model/chip_model.py` | The whole chip in Python, the judge of tests 1 to 20 |
| `model/make_chip_vectors.py`, `model/make_loop_vectors.py`, `model/make_growing_vectors.py` | Write the test files for the whole chip |
| `rtl/thermaguard.v` | **The whole chip**: reset, time step, wiring |
| `rtl/serial_in.v`, `rtl/thermal_filter.v`, `rtl/shutdown.v` | Its three blocks |
| `tb/tb_thermal_filter.v` | Checks the filter |
| `tb/tb_thermaguard.v`, `tb/tb_reset_no_clock.v`, `tb/tb_closed_loop.v`, `tb/tb_growing.v` | Check the whole chip |
| `run_all_tests.sh` | Runs every test, and says whether everything passed |
| `run_tests.sh`, `break_it.py` | The filter: run its tests, and prove that they can fail |
| `src/`, `info.yaml`, `docs/info.md`, `test/`, `.github/workflows/` | What Tiny Tapeout's template needs, with the wrapper around the chip |
| `layout/` | The results of the layout: gates, picture, timing |
| `tb/tb_tiny_tapeout.v`, `run_tiny_tapeout.sh`, `break_wrapper.py` | Check the wrapper |
| `run_gates.sh`, `run_gates_start.sh`, `break_gates.py`, `model/look_inside.py` | Check the finished gates |
| `run_chip_tests.sh`, `break_chip.py`, `run_closed_loop.sh`, `run_cold_start.sh`, `run_growing.sh` | The same for the whole chip |
| `demo/`, `model/make_demo.py`, `model/test_demo.py`, `run_demo_tests.sh` | The demo page, the program that builds it, and its checks |
| `data/` | Points read from the datasheet curve |
| `results/` | All output tables. `results/without_growing_faults/` has those of the comparison before |

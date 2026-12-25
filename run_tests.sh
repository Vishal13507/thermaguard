#!/usr/bin/env bash
# Runs every test of the thermal filter and saves the full output.
#   ./run_tests.sh
# Needs Icarus Verilog (apt-get install iverilog) and Python with numpy. Takes under a minute.
set -uo pipefail
cd "$(dirname "$0")"
LOG=results/verilog_test_output.txt
mkdir -p build
{
  echo "\$ ./run_tests.sh"
  iverilog -V 2>/dev/null | head -1
  echo
  python3 model/make_vectors.py build/vectors || exit 1
  echo
  iverilog -g2005 -Wall -Wno-timescale -o build/tb rtl/thermal_filter.v tb/tb_thermal_filter.v || exit 1
  vvp -n build/tb +vectors=build/vectors
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL TESTS PASSED" "$LOG"

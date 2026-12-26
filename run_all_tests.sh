#!/bin/sh
# Runs every test, in two rows side by side. Prints one line for each script and saves its output in build/all_tests/.
cd "$(dirname "$0")" || exit 1
out=build/all_tests; rm -rf "$out"; mkdir -p "$out"
one() {
    name=$1; shift; start=$(date +%s)
    if "$@" > "$out/$name.txt" 2>&1; then word=pass; else word=FAIL; echo "$name" >> "$out/failed"; fi
    echo "  $word  $name ($(($(date +%s) - start)) s)"
}
( one filter ./run_tests.sh; one filter_with_bugs python3 break_it.py; one tiny_tapeout_wrapper ./run_tiny_tapeout.sh; one wrapper_with_bugs python3 break_wrapper.py
  one chip ./run_chip_tests.sh; one chip_with_bugs python3 break_chip.py ) &
( one closed_loop ./run_closed_loop.sh; one cold_starts ./run_cold_start.sh; one sudden_jumps ./run_growing.sh
  one gates ./run_gates.sh; one gates_random_start ./run_gates_start.sh; one gates_with_bugs python3 break_gates.py ) &
wait
if grep -q avx512f /proc/cpuinfo && command -v node > /dev/null; then one demo_page ./run_demo_tests.sh; else echo "  left out  demo_page (needs Node.js and a processor with AVX-512)"; fi
if [ -e "$out/failed" ]; then echo "SOMETHING FAILED, see $out"; exit 1; fi
echo "EVERYTHING PASSED"

#!/usr/bin/env bash
# Tests the Tiny Tapeout wrapper (src/project.v) and saves the full output.
#   ./run_tiny_tapeout.sh
# Side by side with the chip alone, exactly as both get built. Test 01 takes about three minutes, because
# switching on takes 16 million clocks. It needs the folders of ./run_chip_tests.sh and makes them if they are missing.
set -uo pipefail
cd "$(dirname "$0")"
LOG=results/tiny_tapeout_test_output.txt
rm -rf build/tt_out; mkdir -p build/tt_out
{
  echo "\$ ./run_tiny_tapeout.sh"
  iverilog -V 2>/dev/null | head -1
  echo
  [ -f build/chip/32_rise_details/plan.txt ] || python3 model/make_chip_vectors.py build/chip || exit 1
  iverilog -g2005 -Wall -Wno-timescale -o build/tt_rtl src/project.v rtl/*.v tb/tb_tiny_tapeout.v || exit 1
  printf '%s\n' "01_real_numbers +judge" 09_lengths 12_edges 13_around_a_tick 15_spikes 16_resets 17_short_resets \
    | xargs -P 4 -L 1 bash -c 'vvp -n build/tt_rtl +test=$0 $1 > build/tt_out/$0.txt 2>&1'
  cat build/tt_out/*.txt
  echo
  passed=$(cat build/tt_out/*.txt | grep -c "^PASS")
  if [ "$passed" = 7 ]; then echo "RESULT: ALL 7 WRAPPER TESTS PASSED"; else echo "RESULT: ONLY $passed OF 7 WRAPPER TESTS PASSED"; fi
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL 7 WRAPPER TESTS PASSED" "$LOG"

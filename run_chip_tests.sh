#!/usr/bin/env bash
# Runs tests 1 to 20 and 26 to 28 and 32 of the whole chip (SPEC_CHIP.md, section 9) and saves the full output.
#   ./run_chip_tests.sh
# Needs Icarus Verilog and Python with numpy. About a minute and a half on 4 cores.
set -uo pipefail
cd "$(dirname "$0")"
LOG=results/chip_test_output.txt
mkdir -p build/chip_out
rm -f build/chip_out/*.txt

# name, and the least that it must do: shutdowns, switch-ons, time steps
TESTS="01_real_numbers 1 1 16500
02_safe_bursts 0 1 5000
03_faults 6 7 10000
04_exact_limits 6 6 1000
05_hovering 40 40 5000
06_new_settings 10 10 5000
07_refused_settings 1 2 2000
08_missing 5 6 1000
09_lengths 0 1 150
10_wrong_bits 0 1 700
11_first_byte 2 3 400
12_edges 1 2 900
13_around_a_tick 40 40 2000
14_sender_speed 2 3 2000
15_spikes 10 10 2000
16_resets 80 80 3000
17_short_resets 40 40 2000
18_highest_codes 4 4 9000
19_fast_sck 0 1 1500
20_random 30 30 14000
26_margin 48 48 9000
27_slipped 0 1 230
28_flags 6 6 10000
32_rise_details 60 80 5000"

{
  echo "\$ ./run_chip_tests.sh"
  iverilog -V 2>/dev/null | head -1
  echo
  python3 model/chip_model.py || exit 1
  python3 model/make_chip_vectors.py build/chip || exit 1
  echo
  FLAGS="-g2005 -Wall -Wno-timescale"
  FILES="rtl/thermaguard.v rtl/serial_in.v rtl/shutdown.v rtl/thermal_filter.v tb/tb_thermaguard.v"
  iverilog $FLAGS -o build/chip_fast $FILES || exit 1
  iverilog $FLAGS -DAS_BUILT -o build/chip_real $FILES || exit 1
  # test 1 runs the chip exactly as it gets built, with no parameter overridden
  # four at a time, the longest first
  echo "$TESTS" | sort -k4 -n -r | xargs -P 4 -L 1 bash -c \
    'b=build/chip_fast; [ "$0" = 01_real_numbers ] && b=build/chip_real
     vvp -n $b +test=$0 +min_off=$1 +min_on=$2 +min_steps=$3 > build/chip_out/$0.txt 2>&1'
  cat build/chip_out/*.txt
  echo
  passed=$(cat build/chip_out/*.txt | grep -c "^PASS")
  cat build/chip_out/*.txt | awk '/^(PASS|FAIL)/ {c+=$3; s+=$6; o+=$8; n+=$10; r+=$12; w+=$14}
    END {printf "TOTAL: %d clocks compared, %d time steps, %d shutdowns, %d switch-ons, %d refused messages, %d wrong\n", c, s, o, n, r, w}'
  if [ "$passed" = 24 ]; then echo "RESULT: ALL 24 CHIP TESTS PASSED"; else echo "RESULT: ONLY $passed OF 24 CHIP TESTS PASSED"; fi
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL 24 CHIP TESTS PASSED" "$LOG"

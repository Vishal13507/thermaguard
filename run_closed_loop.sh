#!/usr/bin/env bash
# Tests 21 to 25 of SPEC_CHIP.md: reset without a clock, and the chip together with a
# simulated MOSFET that really heats up and cools down.
#   ./run_closed_loop.sh        everything, about two minutes on 4 cores
#   ./run_closed_loop.sh 1      first half   (or 2 for the second half), about a minute
set -uo pipefail
cd "$(dirname "$0")"
FIRST="22c_worst_board_300W 23a_reset_when_hot 23b_reset_worst_board 24_sender_dies"
SECOND="22d_worst_cold_start 25_fault_goes_away 22b_worst_board 22a_designed_board"
case "${1:-all}" in
  1) TESTS="$FIRST" ;;  2) TESTS="$SECOND" ;;  *) TESTS="$SECOND $FIRST" ;;
esac
mkdir -p build/loop_out
for t in $TESTS; do rm -f "build/loop_out/$t.txt"; done
python3 model/make_loop_vectors.py build/loop > build/loop_out/python.txt || exit 1
FLAGS="-g2005 -Wall -Wno-timescale"
RTL="rtl/thermaguard.v rtl/serial_in.v rtl/shutdown.v rtl/thermal_filter.v"
iverilog $FLAGS -o build/loop_tb $RTL tb/tb_closed_loop.v || exit 1
iverilog $FLAGS -o build/rst_tb $RTL tb/tb_reset_no_clock.v || exit 1
vvp -n build/rst_tb > build/loop_out/21.txt 2>&1
echo $TESTS | tr ' ' '\n' | xargs -P 4 -I{} sh -c 'vvp -n build/loop_tb +test={} > build/loop_out/{}.txt 2>&1'

LOG=results/closed_loop_output.txt; [ "$TESTS" = "$SECOND $FIRST" ] || LOG=build/loop_out/part.log
{
  echo "\$ ./run_closed_loop.sh ${1:-}"
  iverilog -V 2>/dev/null | head -1
  echo
  cat build/loop_out/python.txt
  echo
  cat build/loop_out/21.txt; for t in $(echo $TESTS | tr ' ' '\n' | sort); do cat "build/loop_out/$t.txt"; done
  echo
  want=$(( $(echo $TESTS | wc -w) + 1 ))
  passed=$( { cat build/loop_out/21.txt; for t in $TESTS; do cat "build/loop_out/$t.txt"; done; } | grep -c "^PASS")
  if [ "$passed" = "$want" ]; then echo "RESULT: ALL $want CLOSED-LOOP AND RESET TESTS PASSED"; else echo "RESULT: ONLY $passed OF $want PASSED"; fi
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL" "$LOG"

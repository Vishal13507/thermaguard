#!/usr/bin/env bash
# Tests 29 and 30 of SPEC_CHIP.md, on the real Verilog in closed loop with a simulated MOSFET:
#   29  long cold starts in warm, cool and freezing air, with the review's cases B to F.
#       Each review case also runs with the limit from before the review, and must then overheat.
#   30  the chip exactly as it gets built, with no parameter overridden.
#   ./run_cold_start.sh         everything, about three minutes on 4 cores
#   ./run_cold_start.sh new     only the settings of today and test 30   (or: old)
# These stories are up to 37 s long, so they use Verilator, which is about 15 times faster than
# Icarus here:  apt-get install verilator g++
set -uo pipefail
cd "$(dirname "$0")"
WHAT="${1:-all}"
mkdir -p build/cold_out build/v; rm -f build/cold_out/*.txt
RTL="rtl/thermaguard.v rtl/serial_in.v rtl/shutdown.v rtl/thermal_filter.v"
FLAGS="--binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD --top-module tb_closed_loop"
python3 model/make_loop_vectors.py build/loop cold > build/cold_out/python_new.txt &
python3 model/make_loop_vectors.py build/loop old  > build/cold_out/python_old.txt &
python3 model/make_loop_vectors.py build/loop real > build/cold_out/python_real.txt &
verilator $FLAGS -Mdir build/v/fast -o loop $RTL tb/tb_closed_loop.v > build/v/fast.log 2>&1 &
verilator $FLAGS -DAS_BUILT -Mdir build/v/real -o loop $RTL tb/tb_closed_loop.v > build/v/real.log 2>&1 &
wait
[ -x build/v/fast/loop ] && [ -x build/v/real/loop ] || { tail -5 build/v/*.log; exit 1; }
{
  [ "$WHAT" = old ] || { awk '{print "fast", $1}' build/cold_out/python_new.txt; echo "real 30_as_built"; }
  [ "$WHAT" = new ] || awk '{print "fast", $1, "+must_overheat"}' build/cold_out/python_old.txt
} > build/cold_out/jobs.list
xargs -P 4 -L 1 sh -c './build/v/$0/loop +test=$1 $2 > build/cold_out/$1.txt 2>&1' < build/cold_out/jobs.list
rm -f build/cold_out/python_*.txt
LOG=results/cold_start_output.txt; [ "$WHAT" = all ] || LOG=build/cold_out/part.log
{
  echo "\$ ./run_cold_start.sh ${1:-}"
  verilator --version
  echo
  cat build/cold_out/*.txt | grep -v 'Verilog \$finish'
  echo
  want=$(wc -l < build/cold_out/jobs.list); passed=$(cat build/cold_out/*.txt | grep -c "PASS")
  if [ "$passed" = "$want" ]; then echo "RESULT: ALL $want COLD-START AND AS-BUILT TESTS PASSED"; else echo "RESULT: ONLY $passed OF $want PASSED"; fi
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL" "$LOG"

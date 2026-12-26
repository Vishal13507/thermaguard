#!/usr/bin/env bash
# Test 31 of SPEC_CHIP.md: a slow fault that suddenly grows to 300 W, at the worst moment, on the real Verilog as it gets built.
#   Each story of the second review runs with the settings from before the fix, and must then overheat,
#   and with today's settings and a lost message on top, where it must not.
#   ./run_growing.sh          needs apt-get install verilator g++, and takes some minutes on 4 cores
set -uo pipefail
cd "$(dirname "$0")"
OUT=build/growing_out; mkdir -p $OUT build/v; rm -f $OUT/*.txt $OUT/done
RTL="rtl/thermaguard.v rtl/serial_in.v rtl/shutdown.v rtl/thermal_filter.v"
python3 model/make_growing_vectors.py build/growing > $OUT/python.log &
verilator --binary --timing -O3 -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD --top-module tb_growing -Mdir build/v/growing -o grow $RTL tb/tb_growing.v > build/v/growing.log 2>&1 &
wait
[ -x build/v/growing/grow ] || { tail -5 build/v/growing.log; exit 1; }
awk '{print $1, ($1 ~ /old_setting/ ? "+must_overheat" : "+must_stay_safe")}' $OUT/python.log > $OUT/jobs.list
xargs -P 4 -L 1 sh -c './build/v/growing/grow +dir=build/growing +test=$0 $1 > build/growing_out/$0.txt 2>&1' < $OUT/jobs.list
{
  echo "\$ ./run_growing.sh"
  verilator --version
  echo
  cat $OUT/*.txt | grep -v 'Verilog \$finish'
  echo
  want=$(wc -l < $OUT/jobs.list); passed=$(cat $OUT/*.txt | grep -c "^PASS")
  if [ "$want" -ge 12 ] && [ "$passed" = "$want" ]; then echo "RESULT: ALL $want SUDDEN-JUMP TESTS PASSED"; else echo "RESULT: ONLY $passed OF $want PASSED"; fi
} 2>&1 | tee results/growing_test_output.txt
grep -q "^RESULT: ALL" results/growing_test_output.txt

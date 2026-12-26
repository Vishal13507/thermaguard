#!/usr/bin/env bash
# The finished gates side by side with the Verilog they were made from: the same comparison as run_tiny_tapeout.sh,
# with the netlist that came out of the layout in place of src/project.v.
#   ./run_gates.sh [netlist]          default: layout/gates.v
# What each gate does comes from layout/cells.v (made from SkyWater's timing library, see LAYOUT.md).
# This checks the logic, not the timing. Timing is checked by the layout tools.
# Needs Yosys and Verilator. About two minutes on 4 cores.
set -uo pipefail
cd "$(dirname "$0")"
NET="${1:-layout/gates.v}"; OUT="${OUT:-build/gates}"; LOG="${LOG:-results/gate_test_output.txt}"
TESTS="${TESTS:-01_real_numbers 02_safe_bursts 09_lengths 12_edges 13_around_a_tick 15_spikes 16_resets 17_short_resets 18_highest_codes 20_random}"
mkdir -p "$OUT/out"; rm -f "$OUT"/out/*
[ -f build/chip/32_rise_details/plan.txt ] || python3 model/make_chip_vectors.py build/chip > /dev/null || exit 1
yosys -q -p "read_verilog layout/cells.v $NET; hierarchy -check -top tt_um_vishal13507_thermaguard; proc; flatten; opt_clean; write_verilog -noattr $OUT/flat.v" || exit 1
verilator --binary --timing -O3 --x-initial unique -Wno-fatal -Wno-lint -Wno-style -Wno-TIMESCALEMOD --top-module tb_tiny_tapeout -Mdir "$OUT/v" -o gates \
  "$OUT/flat.v" rtl/*.v tb/tb_tiny_tapeout.v > "$OUT/v.log" 2>&1 || { tail -5 "$OUT/v.log"; exit 1; }
{
  echo "\$ ./run_gates.sh"
  verilator --version
  echo "$(grep -c 'sky130_fd_sc_hd__' "$NET") gates in $NET"
  echo
  printf '%s\n' $TESTS | xargs -P 4 -I{} sh -c './'"$OUT"'/v/gates +test={} $([ {} = 01_real_numbers ] && echo +judge) '"${EXTRA:-}"' > '"$OUT"'/out/{}.txt 2>&1'
  cat "$OUT"/out/*.txt | tr -s ' ' | grep -v 'Verilog \$finish'
  echo
  want=$(echo $TESTS | wc -w); passed=$(cat "$OUT"/out/*.txt | grep -c "^PASS")
  if [ "$passed" = "$want" ]; then echo "RESULT: ALL $want GATE TESTS PASSED"; else echo "RESULT: ONLY $passed OF $want GATE TESTS PASSED"; fi
} 2>&1 | tee "$LOG"
grep -q "^RESULT: ALL" "$LOG"

#!/usr/bin/env bash
# A real flip-flop wakes up as 0 or 1 at random. Does the answer depend on it?
# Starts the finished gates with random values in every flip-flop, 200 times, side by side with the Verilog.
#   ./run_gates.sh && ./run_gates_start.sh [folder of run_gates.sh, default build/gates]          About a minute on 4 cores.
set -uo pipefail
cd "$(dirname "$0")"
OUT="${1:-build/gates}"; mkdir -p "$OUT/start"; rm -f "$OUT"/start/*
i=0
for s in $(seq 1 200); do
  case $((s % 4)) in 0) t=20_random;; 1) t=13_around_a_tick;; 2) t=15_spikes;; 3) t=18_highest_codes;; esac
  echo "$s $t"
done | xargs -P 4 -L 1 sh -c './'"$OUT"'/v/gates +test=$1 +clocks=150000 +verilator+rand+reset+2 +verilator+seed+$0 > '"$OUT"'/start/$0.txt 2>&1'
LOG="${LOG:-results/gate_start_output.txt}"
{ echo "\$ ./run_gates_start.sh"
  passed=$(cat "$OUT"/start/*.txt | grep -c "^PASS")
  echo "$passed of 200 runs with random start values gave the same outputs as the Verilog, on each of 150,000 clocks"
  [ "$passed" = 200 ] && echo "RESULT: ALL RANDOM STARTS PASSED" || { echo "RESULT: SOME FAILED"; grep -h WRONG "$OUT"/start/*.txt | head -5; }
} | tee "$LOG"
grep -q "ALL RANDOM" "$LOG"

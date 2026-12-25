"""Writes the scenarios for tb/tb_closed_loop.v into build/loop: tests 22 to 25 of SPEC_CHIP.md.

Here the testbench holds a simulated board (step 1's circuit: MOSFET, grease, heatsink, sensor).
It heats up when drive_on is 1 and cools when it is 0, so chip and board really act on each other.
This file only gives the board's numbers and the story. It also plays the same story in Python
and predicts on which steps the chip must switch, so that two separate programs have to agree.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import chip_model as cm
import compare_four as cf
import filter_heatsink as fh
import step3_cases as sc
import thermal_model as tm

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else fh.ROOT / "build/loop"
STEP, PHASE, DECIDE = 300, 40, 14         # clocks per step; the sender starts 40 clocks after a tick; decision 14 after it
WAIT = 16384
WORST = 206                               # of the 1,000 tuning boards with full errors, the one that needs the lowest limit
NOTHING, RESET, SILENCE = 0, 1, 2

# name: board, start, load as (steps, watts), what goes wrong, at which true junction temperature, for how many steps
STORIES = {
    "22a_designed_board": (None, "warm", [(17000, 10), (99999, 100)], NOTHING, 0, 0, 36000),
    "22b_worst_board": (WORST, "warm", [(17000, 10), (99999, 45)], NOTHING, 0, 0, 38000),
    "22c_worst_board_300W": (WORST, "warm", [(16500, 10), (99999, 300)], NOTHING, 0, 0, 34000),
    "22d_worst_cold_start": (WORST, "cold", [(99999, 62)], NOTHING, 0, 0, 46000),
    "23a_reset_when_hot": (None, "warm", [(17000, 10), (99999, 100)], RESET, 118, 1, 36000),
    "23b_reset_worst_board": (WORST, "cold", [(16500, 10), (99999, 300)], RESET, 125, 1, 34000),
    "24_sender_dies": (WORST, "warm", [(16500, 10), (99999, 100)], SILENCE, 110, 1500, 36000),
    "25_fault_goes_away": (None, "warm", [(17000, 10), (8000, 100), (99999, 10)], NOTHING, 0, 0, 42000),
}


def board(which):
    b = cf.as_designed() if which is None else {k: v[which:which + 1] for k, v in cf.boards(sc.N, sc.SEEDS["full"][0], 1.0).items()}
    p = cf.plant(b, tm.SENSOR_TAU)
    V, dt = p.V[0], fh.TS
    grow = np.exp(p.lam[0] * dt)
    A = (V * grow) @ np.linalg.inv(V)
    B = (V * (1 - grow)) @ p.Bz[0]                         # per watt and per degree of air
    warm, cold = V @ (p.Bz[0] @ [sc.P0, tm.T_AMBIENT]), V @ (p.Bz[0] @ [0.0, tm.T_AMBIENT])
    return A, B, {"warm": warm, "cold": cold}, float(b["p_gain"][0]), float(b["p_offset"][0]), float(b["sens_err"][0])


def play(name, WAIT=WAIT):
    which, start, loads, trouble, at, length, n = STORIES[name]
    A, B, x0, gain, off, serr = board(which)
    load = np.concatenate([np.full(k, float(w)) for k, w in loads])[:n]
    # the same story in Python
    x, f, drive, hot, good, missing, silent, done = x0[start].copy(), cm.Filter(), 0, 0, 0, 2, 0, trouble == NOTHING
    events, peak, power, last = [], -999.0, 0.0, None
    for i in range(n):
        dead = False
        x = x if i == 0 else A @ x + B @ [power, tm.T_AMBIENT]
        peak = max(peak, x[0])
        if not done and x[0] >= at:
            done = True
            if trouble == RESET:
                dead, f, good, missing, last = True, cm.Filter(), 0, 2, None
                if drive: events.append((i, 0))
                drive = hot = 0
            else:
                silent = length
        old = drive
        if not dead:
            if silent: silent -= 1; missing = min(missing + 1, 2)
            else:
                last = fh.to_codes(max(power * gain + off, 0) if i else 0, x[5] + serr); missing = 0
            if last is not None:
                est, clip = f.step(int(last[0]), int(last[1]))
            if missing == 2: drive, good = 0, 0
            elif est >= cm.LIMIT_0 or clip: drive, hot, good = 0, 1, 0
            elif not drive:
                good += 1
                if good >= WAIT and est < cm.RESTART_0: drive, hot = 1, 0
            if drive != old: events.append((i, drive))
        # the decision comes 14 clocks after the tick, so the power is a mix within this step
        cut = 1 if missing == 2 and not dead else DECIDE   # missing readings don't wait for the filter
        power = load[i] * (old * (STEP - PHASE + cut) + drive * (PHASE - cut)) / STEP
    d = OUT / name; d.mkdir(parents=True, exist_ok=True)
    num = lambda v: " ".join(f"{q:.17g}" for q in np.ravel(v))
    (d / "board.txt").write_text("\n".join([num(A), num(B), num(x0[start]), num([gain, off, serr, tm.T_AMBIENT])]) + "\n")
    (d / "story.txt").write_text(f"{n} {trouble} {at} {length} {len(events)} {peak:.6f} {len(loads)}\n" + "".join(f"{k} {w}\n" for k, w in loads)
                                 + "".join(f"{i} {v}\n" for i, v in events))
    return name, events, peak


def is_the_wait_needed(wait):
    """Python only: a reset during a 300 W fault on the worst board, with the wait and with almost none."""
    STORIES["what if"] = (WORST, "warm", [(wait + 100, 10), (99999, 300)], RESET, 118, 1, 2 * wait + 3000)
    return play("what if", wait)[2]


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        for name, e, p in ex.map(play, STORIES):
            print(f"  {name:<24}Python says: hottest {p:6.1f} C, switches " + " ".join(f"{'on' if v else 'off'}@{i}" for i, v in e))
        a, b = ex.map(is_the_wait_needed, (WAIT, 1))
        print(f"  Reset during a 300 W fault, worst board: hottest {a:.1f} C with the 16,384-step wait, {b:.1f} C with a wait of 1 step")

"""Writes the stories of test 31 for tb/tb_growing.v, and plays each one in Python first, as a second judge.

A slow fault heats the board until the junction is at a chosen temperature with the chip still on. Then the load
jumps to 300 W. The board and the chip's decisions are worked out here separately from the testbench.

    python3 make_growing_vectors.py DIR          prints one line per story: name, what to expect
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import chip_model as cm
import compare_four as cf
import growing as gr
import make_loop_vectors as ml
import step3_cases as sc
import thermal_model as tm

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else cf.ROOT / "build/loop"
WAIT, BLOCKS = 16384, 20                          # one step = 20 blocks of 5 us
TICK = 250                                        # clocks from the end of a reading to the chip's next step
DECIDE = TICK + 14
WHOLE = ("31a_G1",)                               # played from the very start, with no settings sent. The others start shortly before the interesting moment
SWITCH = 20000                                    # in those: the step at which the real restart temperature is sent
AFTER = 17500                                     # steps to go on after the jump: long enough for one restart

SLOW = ml.FAST                                    # every error at its worst, with the small heat capacities
HALF = {k: (v + sc.BELIEF[k]) / 2 for k, v in SLOW.items()}
G5 = dict(r_jc=1.198658, c_jc=.842271, r_cs=.986896, r_sa=.855487, c_sink=1.124707, p_gain=1.002215, p_offset=-.764197, sens_err=-2.333935, r_place=.149142)
OLD = {"default": (171, 90, 6), "exact": (165, 90, 0), "half": (171, 90, 3)}      # the settings before this fix
NEW = {"default": None, "exact": (152, 90, 0), "half": (151.5, 90, 3)}            # None: the chip's own default

# The second review's five cases. name: board, start, air, first power, setting. The load jumps at the last moment at which the chip is on
STORIES = {
    "31a_G1": (SLOW, "cold", 0, 60, "default"),
    "31b_G2": (SLOW, "warm", 40, 30, "default"),
    "31c_G3": (None, "cold", 40, 80, "exact"),
    "31d_G4": (HALF, "warm", 40, 40, "half"),
    "31e_G5": (G5, "warm", 40, 30, "default"),
    "31f_worst_default": (SLOW, "cold", 0, 57, "default"),      # the three worst cases that the search found
    "31g_worst_half": (HALF, "warm", 40, 25, "half"),
    "31h_worst_exact": (None, "cold", 0, 88, "exact"),
}


def board(which, air):
    b = cf.as_designed() if which is None else {k: np.array([float(v)]) for k, v in which.items()}
    p = cf.plant({**sc_defaults(b)}, tm.SENSOR_TAU); V, lam, Vi = p.V[0], p.lam[0], np.linalg.inv(p.V[0])
    step = lambda dt: ((V * np.exp(lam * dt)) @ Vi, (V * -np.expm1(lam * dt)) @ p.Bz[0])
    at = lambda w, start, t: V @ ((zs := p.Bz[0] @ [w, air]) + (Vi @ start - zs) * np.exp(lam * t))
    return {k: float(v[0]) for k, v in b.items()}, step, at, V @ (p.Bz[0] @ [sc.P0, air])


def sc_defaults(b):
    return {**{k: np.array([v]) for k, v in sc.BELIEF.items()}, **b}


def play(which, start, air, first, setting, trigger, lost, hold, late, second=300.0):
    """-> the chip's switches, the hottest junction, and everything the testbench needs.
    trigger None: no jump, but find the last moment at which the chip is still on (cautious 0.05 C below the limit)."""
    b, step, at, warm = board(which, air); limit, restart, margin = setting or (cm.LIMIT_0 / 64, cm.RESTART_0 / 4, cm.MARGIN_0)
    easy = round((limit - 1) * 4); limit, restart = round(limit * 64), round(restart * 4)
    send = {SWITCH: (limit, restart, margin)} if late or setting else {}
    if late: send[2] = (limit, easy, margin)       # a hot board: first let the chip switch on
    elif setting: send = {2: (limit, restart, margin)}
    A1, B1 = step(1e-4); A5, B5 = step(5e-6)
    x = np.asarray(hold, float); f = cm.Filter(); now = (cm.LIMIT_0, cm.RESTART_0, cm.MARGIN_0)
    drive, good, missing, last, queue, energy = 0, 0, 2, None, None, 0.0
    load, jumped, since, count, events, hottest = float(first), False, 0, 0, [], -999.0
    i = 0
    while i < 1500000:
        if trigger is not None and not jumped and drive and x[0] >= trigger:
            jumped, load, jump_at = True, float(second), i
        if jumped: count += 1
        if jumped and count > AFTER: break
        w = energy * b["p_gain"] + b["p_offset"] if energy else 0.0
        reading = ml.codes(max(w, 0), x[5] + b["sens_err"])
        if i in send: reading = send[i]
        if lost and count == 2: reading = "lost"
        # the chip's next step uses the reading before this one
        old = drive
        if i == 0: missing = 2
        elif queue == "lost" or len(queue) == 3:
            missing = min(missing + 1, 2)
            if queue != "lost": now = queue
        else: missing, last = 0, queue
        value = None
        if last is not None:
            est, clip = f.step(*last); value = cm.cautious(est, last[1], now[2])
        if missing == 2: drive, good = 0, 0
        elif value >= 8 * now[0] or clip: drive, good = 0, 0
        elif not drive:
            good += 1
            if good >= WAIT and value < 128 * now[1]: drive = 1
        if trigger is None and drive and value is not None and value >= 8 * now[0] - 26:
            return x[0]                                # 26 / 512 = 0.05 C below the limit
        if trigger is None and old and not drive: raise RuntimeError("switched off before the last moment was found")
        queue = reading
        if drive != old: events.append((i, drive))
        if not jumped and drive == old:                # nothing changes in this step: one move of 100 us
            x = A1 @ x + B1 @ [load * drive, air]; energy = load * drive
            hottest = max(hottest, x[0])
        else:
            energy = 0.0
            for k in range(BLOCKS):
                on = (min(max(DECIDE - 50 * k, 0), 50) * old + min(max(50 * k + 50 - DECIDE, 0), 50) * drive) / 50
                x = A5 @ x + B5 @ [load * on, air]; energy += load * on / BLOCKS
                shown = x[0]
                if jumped:
                    since += 1
                    if on > 0 and since < 100: shown += (second - first) * b["r_jc"] * gr.missing_part(since * 5e-6)
                hottest = max(hottest, shown)
        i += 1
    if not jumped: raise RuntimeError(f"the load never jumped: {first} W, {setting}, {trigger}, switches {events[:4]}")
    return dict(events=events, hottest=float(hottest), steps=i, jump=jump_at, A=A5, B=B5, b=b, own=2 if late else int(setting is not None), easy=easy, codes=(limit, restart, margin))


def head_start(which, start, air, first, setting=None, whole=False):
    """-> the board at the start of the story, and whether that is late. Most stories begin 5 s before the interesting moment, because
    the chip is off for its first 1.6 s and its filter needs time to settle.
    The moment: the chip's cautious temperature comes within 1 C of its limit."""
    b, step, at, warm = board(which, air); x0 = warm if start == "warm" else np.full(6, float(air))
    limit, _, margin = setting or (cm.LIMIT_0 / 64, cm.RESTART_0 / 4, cm.MARGIN_0)
    g = gr.Grow({k: np.array([v]) for k, v in b.items()}); z0, zs = g.start(start, air), g.steady(float(first), air)
    def there(t):
        z = zs + (z0 - zs) * np.exp(g.lam * t)
        return g.values(z)[0, margin] >= limit - 1
    lo, hi = 0.0, 3000.0
    for _ in range(60):
        mid = (lo + hi) / 2; lo, hi = (lo, mid) if there(mid) else (mid, hi)
    return (x0, False) if whole or hi < 6 else (at(first, x0, hi - 5.0), True)


def story(a):
    name, which, start, air, first, setting, lost = a
    b, step, at, warm = board(which, air)
    hold, late = head_start(which, start, air, first, setting, name in WHOLE)
    trigger = play(which, start, air, first, setting, None, 0, hold, late) - 1e-5      # the worst moment is the last one with the chip on
    r = play(which, start, air, first, setting, trigger, lost, hold, late)
    d = OUT / name; d.mkdir(parents=True, exist_ok=True)
    num = lambda v: " ".join(f"{q:.17g}" for q in np.ravel(v))
    part = [float(gr.missing_part(k * 5e-6)) if k else 0.0 for k in range(100)]
    q = r["b"]
    (d / "story.txt").write_text("\n".join([num(r["A"]), num(r["B"]), num(hold), num(part),
        num([q["p_gain"], q["p_offset"], q["sens_err"], q["r_jc"], air, first, 300.0, trigger]),
        f"{lost} {r['own']} {r['easy']} {' '.join(map(str, r['codes']))} {r['steps']} {len(r['events'])} {r['hottest']:.6f}"]) + "\n" + "".join(f"{i} {v}\n" for i, v in r["events"]))
    return name, r["hottest"], trigger, r["events"], r["jump"]


def jobs():
    out = []
    for name, (which, start, air, first, kind) in STORIES.items():
        if "worst" not in name: out.append((f"{name}_old_setting", which, start, air, first, OLD[kind], 0))
        out.append((name, which, start, air, first, NEW[kind], 1))      # with a lost message on top
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        for name, hot, at, ev, jump in ex.map(story, jobs()):
            print(f"  {name:<24} Python says: jump at {at:6.2f} C in step {jump}, hottest {hot:6.2f} C, switches " + " ".join(f"{'on' if v else 'off'}@{i}" for i, v in ev), flush=True)

"""Step 3 test cases, error sizes, seeds and settings. Data only, nothing runs here.

Written and pushed BEFORE any step 3 simulation. The reasons are in TEST_PLAN.md.
If something here has to change later, TEST_PLAN.md section 10 says what and why.
"""

P0 = 10.0                      # W, healthy load before and between bursts
REST = [(P0, 60.0)]            # keep watching for a late alarm
LIMIT_GAP = 2.0                # every threshold sits at least 2 C (or 2 W) above a healthy reading

# A. sustained faults: (watts, seconds). Power jumps from 10 W and stays there.
SUSTAINED_W = [25, 30, 40, 60, 100, 150, 200, 300]
SUSTAINED = {f"{p} W forever": [(p, 3000.0)] for p in SUSTAINED_W}

# B. single bursts: the FULL grid, nothing left out
BURST_W = [20, 30, 50, 75, 100, 150, 200]
BURST_S = {"1 ms": 0.001, "10 ms": 0.010, "100 ms": 0.100, "1 s": 1.0, "10 s": 10.0}
SINGLE = {f"{p} W for {n}": [(p, s)] + REST for p in BURST_W for n, s in BURST_S.items()}


def train(p, on, period, total):
    return [(p, on), (P0, period - on)] * round(total / period) + REST


# C. repeated bursts
REPEATED = {
    "R1: 100 W, 10 ms every 0.2 s, 60 s": train(100, 0.010, 0.2, 60),
    "R2: 60 W, 0.1 s every 1 s, 60 s": train(60, 0.1, 1.0, 60),
    "R3: 200 W, 2 ms every 0.1 s, 60 s": train(200, 0.002, 0.1, 60),
    "R4: 50 W, 1 s every 5 s, 60 s": train(50, 1.0, 5.0, 60),
    "R5: 100 W, 50 ms every 0.25 s, 600 s": train(100, 0.050, 0.25, 600),
    "R6: 60 W, 0.1 s every 0.3 s, 600 s": train(60, 0.1, 0.3, 600),
    "R7: 20 W, 1 s every 2 s, 600 s": train(20, 1.0, 2.0, 600),
    "R8: 100 W with a 1 ms dip every 20 ms, 10 s": train(100, 0.019, 0.020, 10),
}
CASES = {**SUSTAINED, **SINGLE, **REPEATED}
CASE_W = {**{k: v[0][0] for k, v in CASES.items()}}      # the high power of each case

# D. settings errors: how far a real board may differ from ThermaGuard's belief (low, high)
BELIEF = dict(r_jc=1.0, c_jc=1.0, r_cs=0.50, r_sa=1.0, c_sink=1.0, p_gain=1.0,
              p_offset=0.0, amb_err=0.0, sens_err=0.0, r_place=0.0)
SPREAD = dict(
    r_jc=(0.80, 1.20),         # times Vishay R
    c_jc=(0.80, 1.20),         # times Vishay C
    r_cs=(0.50, 1.00),         # C/W, grease joint
    r_sa=(0.70, 1.10),         # times heatsink-to-air R
    c_sink=(0.80, 1.20),       # times heatsink C
    p_gain=(0.98, 1.02),       # power reading
    p_offset=(-1.0, 1.0),      # W, power reading
    amb_err=(-5.0, 5.0),       # C, air reading (only the old air-input version uses it)
    sens_err=(-3.0, 3.0),      # C, heatsink sensor (step 2 used 2)
    r_place=(0.0, 0.20),       # C/W, sensor reads this much low because it isn't under the MOSFET (new)
)

# E. timers of the delayed limit: how fast the timer runs down while power is below the limit.
# None = back to zero at once. 1 = as fast as it counted up. 0.1 = ten times slower.
TIMERS = {"reset": None, "count down": 1.0, "slow drain": 0.1}
L_STEP = 0.25                  # W, grid for the watts knob

# F. random boards: (how many, seed for tuning, seed for scoring)
N = 1000
SEEDS = {"half": (103, 104), "full": (101, 102)}
SEEDS_LUCK = [111, 112, 113, 114, 115]        # other tuning boards, full errors
M = 400
SEEDS_SIZE = {1.5: (121, 122), 2.0: (123, 124)}
SEEDS_DELAY = {1: (131, 132), 10: (133, 134), 20: (135, 136)}   # sensor delay in s
SEEDS_GREASE = (141, 142)                     # grease joint known exactly
SEED_AIR = 151                                # real air at 25 and 55 C, thresholds unchanged
SEED_RESTART = 152                            # chip restarts 1 s before a sustained fault
P_MAX = [40, 60, 100, 150, 200, 300]          # section 6: largest power the circuit can produce

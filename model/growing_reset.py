"""Is the default still safe right after a reset? The filter then knows nothing of the heat that is left in the MOSFET.
Junction at 175 C, reset, 1.6384 s without power, then every growing fault, and lasting faults of 25 to 300 W.

    python3 growing_reset.py     about two minutes. Prints the lowest limit that would be too high, for a margin of 5/8
"""
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import final_bench as fb
import growing as gr


def one(a):
    use, air, first = a; g = gr.Grow(fb.boards("full", use))
    lasting = [g.forever(float(w), "after reset", air) for w in range(25, 301, 25)]
    return g.need("after reset", air, first=first)[..., 5].min(), min(np.where(f, v[:, 5], np.inf).min() for f, v in lasting)


if __name__ == "__main__":
    jobs = [(u, a, gr.FIRST[i::2]) for u in ("tune", "score") for a in (0, 20, 40) for i in range(2)]
    with ProcessPoolExecutor(4) as ex:
        for j, r in zip(jobs, ex.map(one, jobs)):
            print(j[0], j[1], "growing: limit must be below %.2f, lasting: %.2f" % r, flush=True)

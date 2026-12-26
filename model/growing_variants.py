"""What would faster logic buy? TEST_PLAN_GROWING.md section 5. ThermaGuard only, full errors, tuning boards, Python only.

    python3 growing_variants.py     about 15 minutes. Writes results/growing_variants.txt
"""
import numpy as np
import final_bench as fb
import final_tune as ft
import growing as gr

CASES = (("as built: 126 us, one lost message", {}), ("as built, but no message may get lost", dict(react=gr.REACT, lost=False)),
         ("decides when a message arrives: 26 us, one lost message", dict(react=gr.QUICK, lost=True)), ("both", dict(react=gr.QUICK, lost=False)))

if __name__ == "__main__":
    r = ft.Runs(fb.load("full", "tune"), fb.boards("full", "tune")); h = ft.healthy("full")["tg"]; lines = []
    for name, kw in CASES:
        need = gr.needs("full", "tune", **kw).min((0, 1, 2)); best = None
        for m in range(16):
            limit = min(ft.down(min(need[m], r.value[r.fault, m].min()) - ft.ROOM_C, .5), 175.0)
            if limit >= h[m] + ft.sc.LIMIT_GAP:
                false = r.false(r.value[:, m] >= limit)
                if best is None or false < best[0] - 1e-9: best = (false, limit, m)
        lines.append(f"{name:<58}{best[1]:.1f} C, {best[2]}/8: {best[0]:.1f}% of the safe bursts shut down"); print(lines[-1], flush=True)
    (fb.cf.ROOT / "results/growing_variants.txt").write_text("$ python3 growing_variants.py\n\n" + "\n".join(lines) + "\n")

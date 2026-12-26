"""Tunes all five methods with growing faults added. TEST_PLAN_GROWING.md section 4: the rule of final_tune.py plus one more demand."""
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import final_bench as fb
import final_tune as ft
import growing as gr
import step3_cases as sc
import thermal_model as tm

DELAYS = np.r_[np.arange(1, 101) * 1e-4, np.arange(11, 101) * 1e-3, np.arange(105, 1001, 5) * 1e-3]   # s
P_TOP = 300.0


def pushed(b, L, T, delays, top=P_TOP):
    """The two delayed methods: a load just under L watts for as long as it likes (until the alarm says off at T), then "top" watts.
    -> [board, delay] highest junction at the moment when the method switches off. b: growing.Grow"""
    n = len(b.lam); hottest = np.full((n, len(delays)), -np.inf); r = np.arange(n)
    w1 = (L - b.b["p_offset"]) / b.b["p_gain"]
    for how, air in gr.STARTS:
        z0 = b.start(how, air); zs = b.Z[:, :, 0] * w1[:, None] + b.Z[:, :, 1] * air + b.Z[:, :, 2]; d = z0 - zs
        t = np.geomspace(1e-2, fb.END, 160)
        s = np.exp(b.lam[:, None] * t[:, None]) @ (b.C[:, 1] * d)[:, :, None]
        s = s[..., 0] + ((b.C[:, 1] * zs).sum(1) + b.b["sens_err"])[:, None]
        over = s >= T; i = np.where(over.any(1), over.argmax(1), len(t) - 1); lo = np.maximum(i - 1, 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            f = np.where(over.any(1) & (i > 0), (T - s[r, lo]) / (s[r, i] - s[r, lo]), 1.0)
        end = np.exp(np.log(t[lo]) + f * (np.log(t[i]) - np.log(t[lo])))
        z = zs + d * np.exp(b.lam * end[:, None])
        z2 = b.steady(top, air)
        J = np.einsum("nj,njh->nh", b.C[:, 0] * (z - z2), np.exp(b.lam[:, :, None] * delays)) + (b.C[:, 0] * z2).sum(1)[:, None]
        J = J + gr.missing_part(delays) * ((top - w1) * b.b["r_jc"])[:, None]
        hottest = np.maximum(hottest, np.where((over[:, 0] & (T < ft.NEVER / 2))[:, None], -np.inf, J))
    return hottest


def _longest(a):
    errors, L, T, top = a
    global _b
    if "_b" not in globals() or _b[0] != errors: _b = (errors, gr.Grow(fb.boards(errors, "tune")))
    ok = (pushed(_b[1], L + ft.ROOM_W, T + ft.ROOM_C, DELAYS * ft.ROOM_D, top) < tm.T_LIMIT).all(0)
    return 0.0 if not ok[0] else DELAYS[-1] if ok.all() else DELAYS[ok.argmin() - 1]


def delayed(errors, r, healthy, with_alarm, top_w=P_TOP):
    """The best watts, delay, timer and alarm temperature, or None if nothing is safe."""
    lowest_w = np.ceil((healthy["watts"] + sc.LIMIT_GAP) * 4) / 4; lowest_t = np.ceil((healthy["alarm"] + sc.LIMIT_GAP) * 2) / 2
    f = r.fault; q = r.weight > 0; w, p, sink, timer = r.weight[q], r.p[q], r.sink[q], r.timer[q]
    found = {}

    def search(pairs):
        pairs = [x for x in pairs if x not in found]
        with ProcessPoolExecutor(4) as ex:
            grown = list(ex.map(_longest, [(errors, L, T, top_w) for L, T in pairs], chunksize=4))
        for (L, T), top in zip(pairs, grown):
            found[L, T] = None
            rest = f & ~(r.sink >= T + ft.ROOM_C)
            if top <= 0 or (rest & (r.p < L + ft.ROOM_W)).any(): continue
            for k in range(3):
                D = min(top, ft.down(r.timer[rest, k].min() / ft.ROOM_D, 1e-4)) if rest.any() else top
                if D <= 0: continue
                false = 100 * w[(sink >= T) | ((p >= L) & (timer[:, k] >= D - 1e-9))].sum()
                key = (round(false, 6), T, L, k)
                if found[L, T] is None or key < found[L, T][0]:
                    found[L, T] = (key, dict(T=float(T), L=float(L), D=float(round(D, 6)), timer=ft.TIMERS[k], safe=True, false=false))

    good = lambda: min((v for v in found.values() if v), key=lambda v: v[0], default=None)
    temps = [ft.NEVER] + ([*np.arange(lowest_t, 176, 4.0)] if with_alarm else [])
    search([(L, T) for L in np.arange(lowest_w, 45, 1.0) for T in temps])
    for wide in (True, False):
        g = good()
        if g is None: return None
        L, T = g[1]["L"], g[1]["T"]
        ls = np.arange(L - 1, L + 1.01, 0.25); ts = [T] if T > 1000 else np.arange(T - (4 if wide else 1), T + (4.1 if wide else 1.1), 1.0 if wide else 0.5)
        search([(x, y) for x in ls for y in ts if x >= lowest_w and (y > 1000 or lowest_t <= y <= 175)])
    return good()[1]


def fixed(errors, old, healthy, top):
    """The highest safe watts, also for a load that stays just below them for as long as it likes."""
    b = gr.Grow(fb.boards(errors, "tune")); L = old["L"]; lowest = np.ceil((healthy["watts"] + sc.LIMIT_GAP) * 4) / 4
    while L >= lowest:
        if (pushed(b, L + ft.ROOM_W, ft.NEVER, np.zeros(1), top) < tm.T_LIMIT).all(): return dict(L=float(L), safe=True, grows=True)
        L -= .25
    return dict(old, grows=False)


def tune(errors, r, healthy, need, top=P_TOP):
    """r: Runs of the tuning boards, need: growing.needs() of the same boards. -> settings with growing faults.
    top: the largest power that the circuit can produce."""
    need = need[:, [i for i, w in enumerate(gr.SECOND) if w <= top]]
    old = ft.tune(r, healthy); out = {"alarm": dict(old["alarm"], grows=False), "fixed": fixed(errors, old["fixed"], healthy, top) if need.size else dict(old["fixed"])}
    rows = []
    for m in range(16):
        n = min(r.value[r.fault, m].min(), need[..., m].min(initial=np.inf)); limit = min(ft.down(n - ft.ROOM_C, 0.5), 175.0)
        rows.append(dict(margin=m, limit=float(limit), need=float(n), healthy=float(healthy["tg"][m]), safe=bool(limit >= healthy["tg"][m] + sc.LIMIT_GAP),
                         false=float(r.false(r.value[:, m] >= limit))))
    out["tg_all"] = rows
    out["tg"] = dict(min((q for q in rows if q["safe"]), key=lambda q: (round(q["false"], 6), q["margin"])), grows=True)
    for m, alarm in (("delayed", False), ("both", True)):
        q = delayed(errors, r, healthy, alarm, top) if need.size else dict(old[m])
        out[m] = dict(q, grows=True) if q else dict(old[m], grows=False)
        if m == "delayed": out[m].pop("T", None)
    return old, out


if __name__ == "__main__":
    import sys, time
    for e in sys.argv[1:]:
        t0 = time.time(); r = ft.Runs(fb.load(e, "tune"), fb.boards(e, "tune")); h = ft.healthy(e)
        old, new = tune(e, r, h, gr.needs(e, "tune"))
        for name, t in (("without", old), ("with", new)):
            print(e, name, "growing faults")
            for m in ft.METHODS:
                off = r.off(m, t[m]); print(f"   {ft.NAMES[m]:<16}{ft.text(m, t[m]):<50} false {r.false(off):5.1f}%  missed {r.missed(off)[0]:.2f}%  {t[m].get('grows', '')}")
        print("   margins:", " ".join(f"{q['margin']}:{q['limit']}/{q['false']:.1f}{'' if q['safe'] else '!'}" for q in new["tg_all"]), f"{time.time() - t0:.0f} s", flush=True)

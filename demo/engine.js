// The page's calculation. The same maths as model/final_bench.py: every stretch of constant power is solved exactly.
// D (the numbers of the boards and the settings) is written into the page by model/make_demo.py.
const T_MAX = 175, LATE = 0.3e-3, FOREVER = 3000, REST = 60, HEALTHY = 10;     // C, s, s, s, W
const sum = (n, f) => { let s = 0; for (let k = 0; k < n; k++) s += f(k); return s; };

// what: {board, watts, seconds (0 = for good), cold, air, settings}
function simulate(D, what) {
  const b = D.boards[what.board], set = D.settings[what.settings], n = b.lam.length;
  const steady = w => b.lam.map((_, k) => b.Zw[k] * w + b.Za[k] * what.air + b.Z1[k]);
  let z = what.cold ? b.lam.map((_, k) => b.ca[k] * what.air + b.c1[k]) : steady(HEALTHY);
  const load = what.seconds ? [[what.watts, what.seconds], [HEALTHY, REST]] : [[what.watts, FOREVER]];
  const parts = [];
  let t0 = 0;
  for (const [w, dur] of load) {
    const zs = steady(w), d = z.map((v, k) => v - zs[k]);
    const at = (row, t) => sum(n, k => row[k] * (zs[k] + d[k] * Math.exp(b.lam[k] * t)));
    const p = {t0, w, dur, junction: t => at(b.J, t), sensor: t => at(b.S, t) + b.error, estimate: t => at(b.E, t)};
    p.cautious = t => { const e = p.estimate(t); return e + Math.max(e - p.sensor(t), 0) * set.guard.margin / 8; };
    parts.push(p);
    z = zs.map((v, k) => v + d[k] * Math.exp(b.lam[k] * dur));
    t0 += dur;
  }
  // the first moment at which a curve reaches a level: look at 500 moments, then halve the gap
  const first = (curve, level) => {
    for (const p of parts) {
      const low = Math.min(1e-5, p.dur / 100), step = Math.log(p.dur / low) / 499;
      let before = 0;
      for (let i = -1; i < 500; i++) {
        const t = i < 0 ? 0 : i === 499 ? p.dur : low * Math.exp(step * i);
        if (p[curve](t) >= level) {
          let lo = before, hi = t;
          for (let k = 0; k < 50; k++) { const m = (lo + hi) / 2; if (p[curve](m) >= level) hi = m; else lo = m; }
          return p.t0 + hi;
        }
        before = t;
      }
    }
    return Infinity;
  };
  const seen = what.watts * b.gain + b.offset, high = what.watts > HEALTHY;     // the power that the methods read
  const timer = r => high && seen >= r.watts && (!what.seconds || r.delay <= what.seconds + 1e-12) ? r.delay : Infinity;
  const burns = first("junction", T_MAX);
  const off = {
    guard: first("cautious", set.guard.limit),
    alarm: first("sensor", set.alarm.temp),
    fixed: high && seen >= set.fixed.watts ? 0 : Infinity,
    delayed: timer(set.delayed),
    both: Math.min(timer(set.both), first("sensor", set.both.temp)),
  };
  const value = (curve, t) => { const p = parts.findLast(q => q.t0 <= t); return p[curve](t - p.t0); };
  const inTime = {};
  for (const m in off) inTime[m] = off[m] < Infinity && off[m] <= burns - LATE;   // "off" has to come 0.3 ms before 175 C
  return {fault: burns < Infinity, burns, off, inTime, end: t0, value};
}

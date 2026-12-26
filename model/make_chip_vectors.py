"""Writes the test files for tb/tb_thermaguard.v into build/chip: tests 1 to 20 and 26 to 29 of SPEC_CHIP.md.

Each test is a script of messages, spikes and resets in nanoseconds. What the chip must do
comes from chip_model.py, never from the Verilog. The seed is fixed.
"""
import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import chip_model as cm
import filter_heatsink as fh

SEED = 20261226
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else fh.ROOT / "build/chip"
FAST, REAL = (600, 40), (1000, 16384)      # clocks per step, steps to wait
HALF = LEAD = 250                          # ns: 2 MHz, the fastest that the spec allows


class Script:
    """Sends one reading per step, unless told otherwise, and keeps track of the time."""

    def __init__(self, name, size=FAST):
        self.g = np.random.default_rng([SEED, int(name[:2])])
        self.step, self.wait = size
        self.frames, self.toggles = [], [(1005, cm.RST)]
        self.t = 1005                                      # ns, start of the sender's current step
        self.hold = 0                                      # steps the sender has made since the reset
        self.awake = 12                                    # clock edge at which the chip wakes up
        self.half = HALF
        self.filt, self.est = cm.Filter(), 0               # a rough idea of the estimate, to aim limits at it

    @property
    def period(self):
        return self.step * cm.CLK

    def send(self, kind, a, b, at=None, flips=(), n=48):
        v = cm.message(kind, a, b)
        for f in flips: v ^= 1 << f
        if n < 48: v >>= 48 - n                            # broken off
        if n > 48: v = v << n - 48 | int(self.g.integers(0, 2)) * (2 ** (n - 48) - 1)
        self.raw(v, n, at)

    def raw(self, v, n=48, at=None):
        t = self.t + 2000 + 2 * int(self.g.integers(0, 50)) if at is None else at
        self.frames.append((t | 1, self.half, LEAD, n, v))

    def next(self, k=1):
        self.t += k * self.period

    def read(self, w, c, steps=1):
        """Normal readings: w watts and c degrees for some steps."""
        p, t = fh.to_codes(w, c)
        for _ in range(steps):
            self.send(cm.READING, int(p), int(t)); self.next()
            self.est = self.filt.step(int(p), int(t))[0]

    def aim(self, target, c):
        """One reading with just the power that brings the estimate exactly to the target (1/64 C)."""
        lo, hi = 0, 65534
        while lo < hi:
            mid = (lo + hi) // 2; f = cm.Filter(); f.y = list(self.filt.y)
            lo, hi = (mid + 1, hi) if f.step(mid, c)[0] < target else (lo, mid)
        self.send(cm.READING, lo, c); self.next()
        self.est = self.filt.step(lo, c)[0]
        assert self.est == target

    def set(self, limit, restart, margin=0, at=None, **kw):
        """A settings message in the second half of the current step's slot. Limit and restart temperature in
        1/64 C; the restart temperature only has steps of 1/4 C and is rounded down."""
        a, b = cm.settings(limit, restart // 16, margin)
        self.send(cm.SETTINGS, a, b, at=self.t + 30500 + 2 * int(self.g.integers(0, 50)) if at is None else at, **kw)

    def tick(self, n):
        """Clock edge of tick number n (1, 2, ...) since the last reset."""
        return self.awake - 1 + n * self.step

    def ends_at(self, edge, n=48):
        """Start time of a message that counts exactly on this clock edge."""
        return edge * cm.CLK - 2 * cm.CLK + 21 - (2 * LEAD + (2 * n - 1) * self.half)

    def warm_up(self, w=10, c=82, extra=5, restart=118):
        """The MOSFET is off at first, so 0 W. Then the load w. A high restart temperature brings it back quickly."""
        if restart: self.set(120 * 64, restart * 64)
        self.read(0, c, self.wait + extra)
        self.read(w, c, 5)

    def reset(self, at, width):
        self.toggles += [(at | 1, cm.RST), ((at | 1) + 2 * (width // 2), cm.RST)]


def t01(s):
    s.read(0, 82, 16384 + 3); s.read(10, 82, 100); s.read(300, 82, 60); s.read(0, 82, 60)


def t02(s):
    s.set(165 * 64, 90 * 64); s.warm_up(restart=None)      # the setting for a board that matches the chip's values
    for w, n in ((30, 100), (75, 10), (150, 10), (200, 5), (60, 30), (20, 1500), (100, 10)):
        s.read(w, 82, n); s.read(10, 82, 700)


def t03(s):
    s.set(cm.LIMIT_0, 130 * 64, cm.MARGIN_0); s.warm_up(restart=None)  # the default limit and margin, a higher restart temperature
    for w, n in ((40, 5500), (60, 1300), (100, 600), (150, 150), (200, 80), (300, 60)):
        s.read(w, 88 if w == 40 else 80, n)                # the fault, longer than needed
        s.read(0, 150, 60); s.read(0, 80, 900)             # off: first the heatsink reads hot, then cool
        s.read(10, 80, 200)


def t04(s):
    """With no power the estimate is exactly the heatsink reading, so limits can be put right on it."""
    for c in (80 * 16 + 4, 25 * 16, -30 * 16 - 8):
        s.toggles += [(s.t + 1, cm.RST), (s.t + 1001, cm.RST)]; s.next()
        e = 4 * c                                          # the estimate, in 1/64 C
        keep = lambda n: [(s.send(cm.READING, 0, c), s.next()) for _ in range(n)]
        for limit, restart in ((e + 1, e), (e + 1, e - 16), (e + 17, e + 16), (e + 1, e), (e, e - 16), (e + 1, e - 80), (e + 25, e), (e + 25, e + 16), (e - 1, e - 16)):
            s.send(cm.READING, 0, c); s.set(limit, restart); s.next(); keep(s.wait + 6)


def t05(s):
    """The estimate swings around a limit that sits right on it, with the restart temperature close below."""
    s.warm_up(restart=None)
    for i in range(12):
        s.set(11000, 10900); s.read(20, 82, 60); s.set(s.est + 40, s.est + 16 + i)
        for j in range(400): s.read(20 + 12 * np.sin(j / 15) + s.g.normal(0, 2), 82)


def t06(s):
    s.warm_up(); s.read(10, 82, 500)
    for i in range(12):                                    # below the estimate: off. Above it: on again
        s.set(s.est - (1, 64, 640)[i % 3], -32768); s.read(10, 82, 20)
        s.set(s.est + 640, s.est + (17, 64, 320)[i % 3]); s.read(10, 82, 60 + i)
    s.set(110 * 64, -32768); s.read(10, 82, 50)            # lowest restart temperature: stays off after a shutdown
    s.read(150, 82, 200); s.read(0, -50, 4000)
    s.set(120 * 64, 90 * 64); s.read(0, 60, 60)
    s.set(175 * 64, 175 * 64 - 16); s.read(100, 82, 400)    # highest limit
    s.set(-100 * 64, -200 * 64); s.read(0, 0, 60)


def t07(s):
    s.warm_up(); s.set(110 * 64, 100 * 64)
    bad = [(0, 0), (100, 100), (100, 100.25), (100, 101), (-5, 3), (175.015625, 90), (300, 20), (511.98, -512), (-512, -512), (-512, 511.98), (-511, 200), (176, 175)]
    for limit, restart in bad:
        s.read(10, 82, 3); s.set(round(limit * 64), round(restart * 64)); s.read(10, 82, 6)
    for n in range(48):                                    # half a setting
        s.set(60 * 64, 50 * 64, n=n); s.read(10, 82, 2)
    s.read(45, 82, 1500); s.read(0, 82, 1200)              # the old pair must still be in use


def t08(s):
    s.warm_up()
    for gap in (1, 1, 2, 1, 3, 1, 5, 200, 1, 2):
        s.next(gap); s.read(10, 82, s.wait + 8)
    for _ in range(40): s.next(1); s.read(10, 82, 1)       # every second one lost: still allowed
    s.next(1); s.read(10, 82, 1); s.next(2); s.read(300, 82, 3); s.next(60); s.read(0, 82, 900)
    for i in range(12):                                    # settings alone are not readings
        s.set(120 * 64, (118 + i % 2) * 64); s.next()
    s.read(10, 82, s.wait + 5)


def t09(s):
    s.warm_up()
    for n in [*range(48), *range(49, 101), 111, 112, 113, 127, 128]:
        if n > 100:      # rubbish, then a perfect message as the last 48 bits, and a check byte that is right for all bits together
            front = int.from_bytes(s.g.bytes(10), "big") % 2 ** (n - 56) << 8
            front += next(k for k in range(256) if cm.crc_bits(front + k, n - 48) == 0xFF)
            s.next(2); s.raw(front << 48 | cm.message(cm.READING, 60000, 2400), n); s.next(2); s.read(10, 82, 2); continue
        s.send(cm.READING, 60000, 2400, n=n)               # would be 937 W and 150 C
        s.send(cm.READING, 640, 1312, at=s.t + 57000 if n > 56 else s.t + 32000) if n <= 56 else None
        s.next()
        if n > 56: s.read(10, 82)


def t10(s):
    s.warm_up(); s.set(115 * 64, 110 * 64); s.read(10, 82)
    pairs = [(f,) for f in range(48)] * 2
    pairs += [tuple(s.g.choice(48, k, replace=False)) for k in (2, 3) for _ in range(300)]
    for i, f in enumerate(pairs):                          # each would do damage if it counted
        kind, a, b = ((cm.READING, 65000, 2400), (cm.SETTINGS, *cm.settings(20 * 64, 10 * 4, 9)))[i // 48 % 2 if i < 96 else i % 2]
        s.send(kind, a, b, flips=[int(q) for q in f])
        s.send(cm.READING, 640, 1312, at=s.t + 32000); s.next()


def t11(s):
    s.warm_up()
    for kind in range(256):
        if kind in (cm.READING, cm.SETTINGS): continue
        s.send(kind, 65000, 2000); s.send(cm.READING, 640, 1312, at=s.t + 32000); s.next()
    for v in (0, 2 ** 48 - 1):                             # a wire stuck low or high
        for _ in range(5): s.raw(v); s.next()
        s.read(10, 82, s.wait + 5)


def t12(s):
    s.set(175 * 64, 174 * 64)
    for c in (-880, -881, 2400, 2401, -4096, 4095, 4096, 8191, -8192, 32767, -32768, 0, 1, -1):
        s.send(cm.READING, 320, c); s.next(); s.read(5, 100, s.wait + 4)
    for limit in (11199, 11200, 11201, 32767, -32768, -32767):
        s.set(limit, -32768); s.read(5, 100, 4)
        s.set(120 * 64, 90 * 64); s.read(5, 40, s.wait + 4)


def t13(s):
    n = 1
    s.set(11000, 10000, at=s.ends_at(s.tick(1) - 200))
    def both(first, second, e):
        """Two readings that end on chosen clocks of the same or neighbouring steps."""
        nonlocal n
        n += 1
        T = s.tick(n)
        s.send(cm.READING, first, 1312, at=s.ends_at(T - 280)); s.send(cm.READING, second, 1300 + e, at=s.ends_at(T + e))
    for r in range(2):
        for e in range(-9, 10):
            for a, b in ((640, 3200), (3200, 640), (3200, 3201), (700, 700)):
                both(a, b, e)
    for e in range(-9, 10):                                # one per step, coming ever later
        for _ in range(4):
            n += 1; s.send(cm.READING, 640 + e, 1312, at=s.ends_at(s.tick(n) + e))
    for e in range(-20, 21):                               # a new limit that arrives around the decision
        n += 1; s.send(cm.READING, 0, 1280, at=s.ends_at(s.tick(n) - 280))
        s.set(5000, -112, at=s.ends_at(s.tick(n) + e))
        n += 1; s.send(cm.READING, 0, 1280, at=s.ends_at(s.tick(n) - 280))
        s.set(9000, 8992, at=s.ends_at(s.tick(n) + 60))
        for _ in range(s.wait + 2):
            n += 1; s.send(cm.READING, 0, 1280, at=s.ends_at(s.tick(n) - 200))
    s.t = s.tick(n) * cm.CLK + 40001


def t14(s):
    s.warm_up()
    for percent, count in ((99, 400), (101, 400), (200, 600), (51, 300), (100, 60), (49, 60), (100, 60), (99.99, 300), (100.01, 300)):
        t = float(s.t)
        for i in range(count):
            s.send(cm.READING, *map(int, fh.to_codes(10 + 60 * (i % 7 == 3), 82)), at=int(t)); t += s.period * 100 / percent
        s.t = int(t) | 1
        s.read(10, 82, 2)


def t15(s):
    s.warm_up()
    for i in range(2000):
        at = s.t
        s.read(10 + 5 * (i % 9), 82)
        for _ in range(int(s.g.integers(0, 3)) if i % 60 < 40 else 0):
            t = at + 2 * int(s.g.integers(0, 20000)); w = int(s.g.integers(0, 3))
            s.toggles += [(t, w), (t + 2 * int(s.g.choice([5, 20, 60, 120, 600, 3000])), w)]


def t16(s):
    s.warm_up(60, 72, 3, restart=None)

    def restart():
        """The sender starts again right after the reset."""
        s.awake = (s.toggles[-1][0] - 50) // cm.CLK + 3
        s.t = (s.awake + 5) * cm.CLK + 1

    for e in range(-4, 24):                                # around a tick, the filter and the decision
        at = s.tick(s.wait + 5) * cm.CLK + 100 * e + 2 * int(s.g.integers(0, 50))
        s.frames = [f for f in s.frames if f[0] < at - 26000]
        s.reset(at, 2 * int(s.g.integers(1, 400))); restart()
        s.read(0, 72 + e / 3, s.wait + 3); s.read(60, 72, 5)
    for bit in range(-2, 52):                              # around every bit of a message
        s.send(cm.READING, 6000, 1600, at=s.t + 2000)
        s.reset(s.t + 2000 + bit * 500 + 136, 2 * int(s.g.integers(50, 900))); restart(); s.t += 60000
        s.read(0, 70, s.wait + 3)


def t17(s):
    """After every reset the default settings must be back, unless the sender sends its own again."""
    s.warm_up(restart=None)
    for i in range(60):
        s.read(12, 82, 3); s.filt = cm.Filter()
        s.reset(s.t - 9000 + int(s.g.integers(0, 50)) * 2, (6, 10, 20, 40, 90)[i % 5])
        if i % 4 == 0:
            s.set(100 * 64, 95 * 64); s.read(5, 75, s.wait + (3 if i % 3 else -5))
        elif i % 4 == 1:
            s.read(0, 90, s.wait + 5)                      # exactly the default restart temperature: stays off
        else:
            s.read(0, 90 - 1 / 16, s.wait + 5)             # just below: on, and then up to the default limit
            s.read(150, 90, 60)
    s.next(); s.filt = cm.Filter()                         # last: one step below the default limit, then exactly on it
    s.toggles += [(s.t - 9000, cm.RST), (s.t - 8000, cm.RST)]
    s.read(0, 80, s.wait + 5); s.read(150, 80, 30)
    top = 8 * cm.LIMIT_0                                   # the limit in 1/512 C, and a heatsink that allows to hit it exactly
    c = next(c for c in range(1280, 1400) if any(cm.cautious(e, c, cm.MARGIN_0) == top for e in range(7000, 10000)))
    e = next(e for e in range(7000, 10000) if cm.cautious(e, c, cm.MARGIN_0) == top)
    for target in [e - 1] * 20 + [e]:
        s.aim(target, c)
    s.read(0, 80, 30)


def t18(s):
    s.warm_up()
    for p, c in ((65535, 1312), (65534, 1312), (65535, -880), (640, 2400)):
        s.send(cm.READING, p, c); s.next(); s.read(0, 82, s.wait + 300)
    for k in (5, 20, 38):                                  # once more while off and cool: the wait must start again
        s.send(cm.READING, 65535, 1312); s.next(); s.read(0, 82, k)
        s.send(cm.READING, 65535, 1312); s.next(); s.read(0, 82, s.wait + 20)
    s.set(175 * 64, 90 * 64); s.read(0, 82, 5)
    s.send(cm.READING, 65535, -880); s.next(); s.read(0, -50, 300)   # far below the limit, still off
    for _ in range(1500): s.send(cm.READING, 65534, 2400); s.next()
    s.read(0, 82, 6000)


def t19(s):
    s.warm_up()
    for i in range(1500):
        s.half = int(s.g.integers(125, 160)) * 2           # 2.0 down to 1.56 MHz
        s.send(cm.READING, int(s.g.integers(0, 3000)), int(s.g.integers(1200, 1400)), at=s.t + 2 * int(s.g.integers(0, 4000)) + 1)
        s.next()


def t20(s):
    g = s.g
    s.set(140 * 64, 120 * 64, 4)
    w, c = 10.0, 70.0
    for i in range(14000):
        r = g.random()
        if r < .005: w = float(g.choice([0, 5, 10, 30, 60, 100, 300, 1023.99]))
        if r > .998: c = float(g.uniform(-60, 155))
        if i % 1500 > 900: w = min(w, 12); c = min(c, 85)
        q = g.random()
        if q < .012: s.next(int(g.integers(1, 4))); continue
        if q < .02: s.raw(int(g.integers(0, 2 ** 48)), int(g.integers(40, 53)), at=s.t + 30500)
        elif q < .024: s.set(int(g.integers(60 * 64, 180 * 64)), int(g.integers(60 * 64, 150 * 64)), int(g.integers(0, 16)))
        elif q < .0245: s.reset(s.t + 2 * int(g.integers(0, 25000)), 2 * int(g.integers(3, 2000)))
        elif q < .035:
            t = s.t + 2 * int(g.integers(0, 25000)); k = int(g.integers(0, 3))
            s.toggles += [(t, k), (t + 2 * int(g.integers(3, 2000)), k)]
        s.read(max(0, w + g.normal(0, .3)), c + g.normal(0, .1))


def t26(s):
    """The margin on the rise: every margin, exactly at the limit and one step of 1/512 C or more below it."""
    s.warm_up(restart=None)
    for m in range(16):
        for c in (300, 1200, -200):                        # 18.75, 75 and -12.5 C
            s.toggles += [(s.t + 1, cm.RST), (s.t + 1001, cm.RST)]; s.next(); s.filt = cm.Filter()
            s.set(175 * 64, 174 * 64, 0); s.read(0, c / 16, s.wait + 6)          # on
            s.read(60, c / 16, 30 + m)
            e = next(e for e in range(s.est + 1, s.est + 9) if cm.cautious(e, c, m) % 8 == 0)
            s.set(cm.cautious(e, c, m) // 8, -200 * 64, m)
            for target in (e - 1, e - 1, e):               # just below the limit, then exactly on it
                s.aim(target, c)
    s.set(171 * 64, 100 * 64, 15); s.read(0, 60, 1500)
    s.read(0, 99, 60)                                      # the heatsink reading jumps above the estimate: the rise counts as 0
    s.read(0, 60, 60)
    for m in (0, 5, 15):                                   # restart: the margin counts there too
        s.set(120 * 64, 100 * 64, m); s.read(100, 80, 200); s.read(0, 80, 900)


def t27(s):
    """Readings that slip by 1 to 7 bits, either way, at real powers and temperatures. None may count."""
    s.warm_up()
    ones = (1 << 48) - 1
    for w, c in ((80, 60), (200, 35), (30, 82), (300, 100), (100, 40.5)):
        p, t = map(int, fh.to_codes(w, c)); v = cm.message(cm.READING, p, t)
        for n in range(1, 8):
            for fill in (0, (1 << n) - 1):
                for x in ((v << n | fill) & ones, v >> n | fill << (48 - n)):
                    s.raw(x); s.send(cm.READING, 640, 1312, at=s.t + 32000); s.next()
    for limit, restart, m in ((171, 90, 6), (141, 90, 5), (120, 40, 3), (60, -512, 15)):                # settings that slip
        v = cm.message(cm.SETTINGS, *cm.settings(limit * 64, restart * 4, m))
        for n in range(1, 8):
            for x in ((v << n) & ones, v >> n):
                s.raw(x); s.send(cm.READING, 640, 1312, at=s.t + 32000); s.next()


def t28(s):
    """too_hot must only speak about the last shutdown, and clipped must behave like the other pins in a reset."""
    s.warm_up()
    for i in range(4):
        s.read(0, 60, s.wait + 5); s.read(300, 60, 1); s.next(4 + i)             # missing readings after a 300 W reading
        s.read(0, 60, 60); s.read(0, 60, 5000 if i == 3 else 200)                # the estimate is still high from that
    s.read(200, 60, 100); s.next(3); s.read(0, 60, 4000)                         # too hot first, then silence: too_hot stays
    for i in range(6):
        s.send(cm.READING, 65535, 960); s.next(); s.send(cm.READING, 65535, 960); s.next()
        s.reset(s.t - 9000 + 20 * i, 30); s.read(0, 60, 4)


def t32(s):
    """The rise uses the newest heatsink reading and every bit of it. Two planted bugs of the second review passed all other tests."""
    s.warm_up(restart=None)
    for k in range(-2, 18):                                # a reading that counts k clocks after a tick. The decision comes 14 clocks after it
        for new, old in ((1232, 1312), (1312, 1232)):      # colder than the one before: off at once. Warmer: it stays on
            s.set(175 * 64, 174 * 64, 0); s.read(0, old / 16, s.wait + 6)
            s.read(60, old / 16, 12)
            f = cm.Filter(); f.y = list(s.filt.y); p = int(fh.to_codes(60, 0)[0]); f.step(p, old); e = f.step(p, old)[0]
            s.set((cm.cautious(e, old, 8) + cm.cautious(e, new, 8)) // 16, -200 * 64, 8); s.read(60, old / 16)
            tick = s.tick((s.t - 1005) // s.period + 1)    # the end of this step. Both readings are sent in it
            s.read(60, old / 16); s.send(cm.READING, p, new, at=s.ends_at(tick + k)); s.next(); s.filt.step(p, new)
    for m in range(1, 16):                                 # exactly at the limit only thanks to the last bit of the rise
        for c in (300, 1200, -200):
            s.toggles += [(s.t + 1, cm.RST), (s.t + 1001, cm.RST)]; s.next(); s.filt = cm.Filter()
            s.set(175 * 64, 174 * 64, 0); s.read(0, c / 16, s.wait + 6)
            s.read(60, c / 16, 30 + m)
            e = next((e for e in range(s.est + 2, s.est + 18) if (e - 4 * c) % 2 and cm.cautious(e, c, m) % 8 < m), None)
            if e is None: continue                         # margins 1/8, 2/8 and 4/8: there the last bit can't change a decision
            s.set(cm.cautious(e, c, m) // 8, -200 * 64, m)
            for target in (e - 1, e - 1, e, e): s.aim(target, c)


TESTS = {
    "01_real_numbers": t01, "02_safe_bursts": t02, "03_faults": t03, "04_exact_limits": t04, "05_hovering": t05,
    "06_new_settings": t06, "07_refused_settings": t07, "08_missing": t08, "09_lengths": t09, "10_wrong_bits": t10,
    "11_first_byte": t11, "12_edges": t12, "13_around_a_tick": t13, "14_sender_speed": t14, "15_spikes": t15,
    "16_resets": t16, "17_short_resets": t17, "18_highest_codes": t18, "19_fast_sck": t19, "20_random": t20,
    "26_margin": t26, "27_slipped": t27, "28_flags": t28, "32_rise_details": t32}


def one(name):
    size = REAL if name.startswith("01") else FAST
    s = Script(name, size)
    TESTS[name](s)
    s.toggles.sort(); s.frames.sort()
    for a, b in zip(s.frames, s.frames[1:]):
        assert b[0] >= a[0] + 2 * a[2] + (2 * a[3] - 1) * a[1] * (a[3] > 0) + 500, f"{name}: messages too close at {b[0]} ns"
    end = s.t + 2 * s.period
    out, est = cm.run(s.frames, s.toggles, end, *size)
    d = [q[1] for q in out]
    offs = sum(a > b for a, b in zip(d, d[1:])); ons = sum(a < b for a, b in zip(d, d[1:]))
    refused = sum(a[4] < b[4] for a, b in zip(out, out[1:]))
    checks = (end - cm.CLK) // cm.CLK
    out = [q for q in out if q[0] <= checks]
    dir_ = OUT / name; dir_.mkdir(parents=True, exist_ok=True)
    text = {
        "plan": f"{checks} {len(s.frames)} {len(s.toggles)} {len(out)} {len(est)} {offs} {ons} {refused}\n",
        "frames": "".join(f"{t} {h} {l} {n} {v:x}\n" for t, h, l, n, v in s.frames),
        "toggles": "".join(f"{t} {w}\n" for t, w in s.toggles),
        "pins": "".join(f"{k} {a}{b}{c}{e}{f}\n" for k, a, b, c, e, f in out),
        "estimates": "".join(f"{k} {v}\n" for k, v in est)}
    for k, v in text.items(): (dir_ / f"{k}.txt").write_text(v)
    return name, size, len(s.frames), len(est), offs, ons, refused, hashlib.sha256("".join(text.values()).encode()).hexdigest()[:16]


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(one, TESTS))
    print(f"Test files for the whole chip made by Python (seed {SEED})")
    for n, z, fr, e, a, b, r, h in res:
        print(f"  {n:<20}{fr:>6} messages {e:>6} steps {a:>4} shutdowns {b:>4} switch-ons {r:>4} times refused   sha256 {h}")

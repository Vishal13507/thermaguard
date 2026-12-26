"""The whole chip in Python, written from SPEC_CHIP.md, not from the Verilog.

It gets the wires as they change over time (in nanoseconds) and says on which clock
each output pin must change. The testbench then compares every pin on every clock.

Clock edges are numbered 0, 1, 2 ... and edge k is at 50 + 100 k ns (10 MHz).
"check k" is halfway to the next edge, where the testbench looks at the pins.
"""
import heapq
import itertools
import filter_heatsink as fh

CLK = 100                      # ns
READING, SETTINGS = 0xCA, 0xF4
LIMIT_0, RESTART_0, MARGIN_0 = 171 * 64, 90 * 4, 6         # 1/64 C, 1/4 C, eighths
COLDEST, HOTTEST, T_MAX = -55 * 16, 150 * 16, 175 * 64
CS, SCK, MOSI, RST = range(4)  # wire numbers


def crc_bits(value, n):
    """The same check for a message of any number of bits."""
    c = 0xFF
    for k in range(n - 1, -1, -1):
        c = (c << 1) & 0xFF ^ (0x07 if c >> 7 ^ value >> k & 1 else 0)
    return c


def crc8(data):
    """CRC-8, polynomial 0x07, start value 0xFF. A plain byte-wise division."""
    c = 0xFF
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = ((c << 1) ^ 0x07 if c & 0x80 else c << 1) & 0xFF
    return c


def message(kind, a, b):
    """The 48 bits of a message as one number."""
    body = bytes([kind]) + (a & 0xFFFF).to_bytes(2, "big") + (b & 0xFFFF).to_bytes(2, "big")
    return int.from_bytes(body + bytes([crc8(body)]), "big")


def signed(v, bits=16):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def settings(limit, restart, margin):
    """The two 16-bit values of a settings message. limit in 1/64 C, restart in 1/4 C, margin in eighths."""
    return limit & 0xFFFF, (margin & 15) << 12 | restart & 0xFFF


def cautious(est, sink, margin):
    """The number that is compared with the limit, in 1/512 C."""
    return 8 * est + margin * max(est - 4 * sink, 0)


def judge(bits):
    """What a finished message means: ("reading", power, sink), ("settings", limit, restart, margin) or None = refused."""
    if len(bits) != 48:
        return None
    raw = int("".join(map(str, bits)), 2).to_bytes(6, "big")
    if crc8(raw[:5]) != raw[5]:
        return None
    a, b = int.from_bytes(raw[1:3], "big"), signed(int.from_bytes(raw[3:5], "big"))
    if raw[0] == READING and COLDEST <= b <= HOTTEST:
        return "reading", a, b
    if raw[0] == SETTINGS:
        limit, restart, margin = signed(a), signed(b & 0xFFF, 12), b >> 12 & 15
        if limit <= T_MAX and 16 * restart < limit:
            return "settings", limit, restart, margin
    return None


def wires(frames):
    """Frames (start, half period, lead, number of bits, value) -> wire changes (time, wire, value)."""
    out = []
    for t, half, lead, n, value in frames:
        out.append((t, CS, 0))
        fall = t                                           # the first bit goes on the wire together with cs_n
        for i in range(n):
            out.append((fall, MOSI, value >> (n - 1 - i) & 1))
            rise = t + lead + 2 * half * i
            fall = rise + half
            out += [(rise, SCK, 1), (fall, SCK, 0)]
        out.append((fall + lead, CS, 1))
    return out


class Filter:
    """One step of the thermal filter at a time (same whole numbers as filter_heatsink.run_codes)."""
    C = fh.coefficients()

    def __init__(self):
        self.y = None

    def step(self, p, t):
        warm = [g * t << 4 for _, g, _, _ in self.C]
        old = warm if self.y is None else self.y
        self.y = [o + (((r * p + w - o) * m + (1 << (15 + s))) >> (16 + s))
                  for (r, _, m, s), w, o in zip(self.C, warm, old)]
        est = (sum(self.y) + (1 << 15)) >> 16
        return min(est, 32767), est > 32767 or p == 0xFFFF or t == 0xFFF


def run(frames, toggles, end, step=1000, wait=16384):
    """toggles: (time, wire) flips a wire: spikes, and the reset line, which starts low.
    -> list of (check, drive_on, too_hot, no_data, bad_frame, clipped) at every change,
       list of (check, estimate)."""
    ev = [(t, 0, w, v) for t, w, v in wires(frames)] + [(t, 1, w, 0) for t, w in toggles]
    ev.sort(key=lambda e: e[0])
    assert all(t % 50 for t, *_ in ev), "a wire changes exactly on a clock edge"
    edge_after = lambda t: (t - 50) // CLK + 1             # first clock edge later than t
    base, flip = [1, 0, 0, 0], [0, 0, 0, 0]
    level = lambda w: base[w] ^ flip[w]
    out, est = [(0, 0, 0, 1, 0, 0)], []
    last = edge_after(end)

    i, n = 0, len(ev)
    while i < n:                                           # one round per life: from a reset to the next
        while i < n and not level(RST):                    # in reset: just follow the wires
            t, f, w, v = ev[i]; i += 1
            if f: flip[w] ^= 1
            else: base[w] = v
        if not level(RST):
            break
        awake = edge_after(t) + 2                          # first edge at which everything runs
        # ---- the serial lines as the chip sees them: once per clock, acted on two clocks later
        seen, inbox = [(awake, tuple(level(w) for w in (CS, SCK, MOSI)))], []
        died = None
        while i < n:
            t, f, w, v = ev[i]; i += 1
            if f: flip[w] ^= 1
            else: base[w] = v
            if w == RST:
                died = t; break
            k = max(edge_after(t), awake)
            now = tuple(level(q) for q in (CS, SCK, MOSI))
            if seen[-1][0] == k: seen[-1] = (k, now)
            else: seen.append((k, now))
        stop = edge_after(died) if died is not None else last + 1   # edges from here on don't happen any more
        cs, sck, bits = 1, 0, []
        for k, (c, s, m) in seen:
            if c:
                if not cs: inbox.append((k + 2, judge(bits)))
                bits = []
            elif s and not sck:
                bits.append(m)
                if len(bits) > 49: bits.pop()
            cs, sck = c, s
        # ---- everything that happens, in order. Same edge: decide first, then tick, then the message
        st = dict(drive=0, hot=0, nodata=1, bad=0, clip=0)
        limit, restart, margin, power, sink = LIMIT_0, RESTART_0, MARGIN_0, 0, 0
        any_, fresh, missing, good = False, False, 2, 0
        filt, result = Filter(), None
        q = [(k, 3, j) for j, (k, _) in enumerate(inbox)]
        q.append((awake - 1 + step, 2, 0))
        heapq.heapify(q)

        def show(k):
            new = (st["drive"], st["hot"], st["nodata"], st["bad"], st["clip"])
            if out[-1][1:] != new:
                if out[-1][0] == k: out[-1] = (k, *new)
                else: out.append((k, *new))

        while q:
            k, kind, j = heapq.heappop(q)
            if k >= stop:
                break
            if kind == 0:                                  # the filter is ready
                st["clip"] = int(result[1]); est.append((k, result[0]))
            elif kind == 1:                                # decide
                if missing == 2:
                    if st["drive"]: st["hot"] = 0          # this shutdown isn't for temperature
                    st["drive"], good = 0, 0
                elif j:                                    # j = 1: with a new estimate
                    value = cautious(result[0], sink, margin)
                    if value >= 8 * limit or result[1]:
                        if st["drive"]: st["hot"] = 1
                        st["drive"], good = 0, 0
                    elif not st["drive"]:
                        good += 1
                        if good >= wait and value < 128 * restart:
                            st["drive"], st["hot"] = 1, 0
            elif kind == 2:                                # tick: every step the chip makes for itself
                missing = 0 if fresh else min(missing + 1, 2)
                fresh = False
                st["nodata"] = int(missing == 2)
                if missing == 2:
                    heapq.heappush(q, (k + 1, 1, 0))
                if any_:
                    result = filt.step(power, sink)
                    heapq.heappush(q, (k + 13, 0, 0)); heapq.heappush(q, (k + 14, 1, 1))
                heapq.heappush(q, (k + step, 2, 0))
            else:                                          # a message is over
                what = inbox[j][1]
                st["bad"] = int(what is None)
                if what and what[0] == "settings":
                    _, limit, restart, margin = what
                elif what:
                    power = max(power, what[1]) if fresh else what[1]
                    sink, any_, fresh = what[2], True, True
            show(k)
        if died is not None:                               # reset: every pin at once
            st = dict(drive=0, hot=0, nodata=1, bad=0, clip=0)
            show((died - 1) // CLK)                        # first check after the reset
    assert all(a[0] < b[0] for a, b in zip(out, out[1:]))
    return out, est


if __name__ == "__main__":                                 # the model's own checks
    import numpy as np
    from_zero = lambda d: crc8(bytes([d[0] ^ 0xFF]) + d[1:])   # starting from 0xFF is the same as flipping the first byte
    assert from_zero(b"123456789") == 0xF4                 # the published test value for this polynomial, start value 0
    good = message(READING, 640, 1312)                     # every message with 1, 2 or 3 wrong bits must be refused
    n = 0
    for k in (1, 2, 3):
        for f in itertools.combinations(range(48), k):
            v = good
            for q in f: v ^= 1 << q
            assert crc8(v.to_bytes(6, "big")) != 0
            n += 1
    print(f"chip model: the check byte catches all {n} ways to get 1, 2 or 3 of the 48 bits wrong")
    g = np.random.default_rng(1)
    p, t = g.integers(0, 65536, 3000), g.integers(-880, 2401, 3000)
    f = Filter(); a = [f.step(int(x), int(y)) for x, y in zip(p, t)]
    b = fh.run_codes(p, t)
    assert [x[0] for x in a] == b[0].tolist() and [x[1] for x in a] == b[1].tolist()
    print("chip model: CRC and filter step agree with their references")

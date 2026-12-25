"""ThermaGuard Python reference model.

Predicts MOSFET junction temperature from power and ambient temperature.
Every number below is either copied from a named source or marked CHOICE.
Units: watts, degrees C, seconds, degC/W, J/degC.
"""
import numpy as np

# ---------------------------------------------------------------- sources
# Vishay IRFZ44_RC, doc 90614, 09-Sep-10, page 1, "tank" (Foster) table
FOSTER_R = np.array([0.3885044, 0.4097317, 0.0691825, 0.1334184])
FOSTER_C = np.array([0.0644325, 0.2419438, 0.0077249, 0.0137277])
# Same document, page 2, "filter" (Cauer) table. Used only as a check.
VISHAY_CAUER_R = np.array([0.1319016, 0.3049072, 0.4030857, 0.1600070])
VISHAY_CAUER_C = np.array([0.0033785, 0.0181986, 0.0686523, 0.3889263])

T_LIMIT = 175.0      # Vishay IRFZ44, doc 91291 Rev. C, page 1: max junction temp
R_CS = 0.50          # same, page 2: case-to-sink, flat greased surface, typical

# Wakefield-Vette 647-25ABEP, 647 series sheet: 25 degC rise at 6 W, 56.70 g
R_SA = 25.0 / 6.0
SINK_MASS_G = 56.70
CP_AL = 0.900        # J/(g degC), 6063-T5 aluminium (alloy is an ASSUMPTION)
C_SINK = SINK_MASS_G * CP_AL

SENSOR_TAU = 5.0     # Vishay NTCALUG01A, doc 29092, page 1: screwed to aluminium

# ---------------------------------------------------------------- choices
T_AMBIENT = 40.0     # CHOICE: warm enclosure
P_NORMAL = 10.0      # CHOICE: healthy load before the fault
ALARM_MARGIN = 10.0  # CHOICE: alarm set this far above the normal reading


def foster_zth(t, r=FOSTER_R, c=FOSTER_C):
    """Junction-to-case temperature rise per watt, t seconds after a step."""
    t = np.asarray(t, dtype=float)
    return (r * (1.0 - np.exp(-t[..., None] / (r * c)))).sum(axis=-1)


def foster_to_cauer(r, c):
    """Exact Foster -> Cauer conversion by continued-fraction division.

    Both circuits give the same junction response, but only Cauer nodes can be
    joined to a heatsink. Time is scaled to ms to keep the numbers well sized.
    """
    P = np.polynomial.polynomial
    tau = r * c * 1e3
    den = np.array([1.0])
    for x in tau:
        den = P.polymul(den, [1.0, x])
    num = np.zeros(1)
    for i in range(len(r)):
        term = np.array([r[i]])
        for j in range(len(r)):
            if j != i:
                term = P.polymul(term, [1.0, tau[j]])
        num = P.polyadd(num, term)
    out_r, out_c = [], []
    for k in range(len(r), 0, -1):
        cap = den[k] / num[k - 1]                  # peel off a capacitor
        den = (den - cap * np.r_[0.0, num])[:k]
        res = num[k - 1] / den[k - 1]              # peel off a resistor
        num = (num - res * den)[:k - 1]
        out_c.append(cap / 1e3)
        out_r.append(res)
    return np.array(out_r), np.array(out_c)


CAUER_R, CAUER_C = foster_to_cauer(FOSTER_R, FOSTER_C)


class ThermalModel:
    """Junction ladder + grease + heatsink, plus any number of outside sensors.

    sensors: list of (place, tau) with place "sink" or "case".
    fixed_case=True holds the case at ambient (used for the curve check).
    """

    def __init__(self, dt, sensors=(), fixed_case=False,
                 cauer=(CAUER_R, CAUER_C), r_sa=R_SA, c_sink=C_SINK, r_cs=R_CS):
        r, c = cauer
        n = len(r)
        self.fixed_case, self.sensors, self.n = fixed_case, list(sensors), n
        size = n + (0 if fixed_case else 1) + len(self.sensors)
        A = np.zeros((size, size))
        B = np.zeros((size, 2))                    # inputs: power, ambient
        B[0, 0] = 1.0 / c[0]
        g = 1.0 / r.copy()
        if not fixed_case:
            g[-1] = 1.0 / (r[-1] + r_cs)           # last ladder R + grease
        for i in range(n):                         # heat flow node i -> i+1
            A[i, i] -= g[i] / c[i]
            if i < n - 1:
                A[i, i + 1] += g[i] / c[i]
                A[i + 1, i] += g[i] / c[i + 1]
                A[i + 1, i + 1] -= g[i] / c[i + 1]
            elif fixed_case:
                B[i, 1] += g[i] / c[i]
            else:
                A[i, n] += g[i] / c[i]
                A[n, i] += g[i] / c_sink
                A[n, n] -= g[i] / c_sink
        if not fixed_case:
            A[n, n] -= 1.0 / (r_sa * c_sink)
            B[n, 1] += 1.0 / (r_sa * c_sink)
        # case temperature = mix of last ladder node and heatsink
        self.case_mix = r_cs / (r[-1] + r_cs)
        for k, (place, tau) in enumerate(self.sensors):
            s = n + 1 + k
            if tau == 0:
                continue                           # ideal sensor: filled in later
            A[s, s] = -1.0 / tau
            if place == "sink":
                A[s, n] = 1.0 / tau
            else:
                A[s, n - 1] = self.case_mix / tau
                A[s, n] = (1 - self.case_mix) / tau
        self.dt, self.A, self.B = dt, A, B
        # exact update for power held constant during one step:
        # exp of the block matrix [[A, B], [0, 0]] * dt (scaling and squaring)
        m = np.zeros((size + 2, size + 2))
        m[:size, :size], m[:size, size:] = A * dt, B * dt
        k = max(0, int(np.ceil(np.log2(max(np.abs(m).sum(1).max(), 1e-9)))) + 4)
        m /= 2.0 ** k
        e, term = np.eye(size + 2), np.eye(size + 2)
        for i in range(1, 16):
            term = term @ m / i
            e = e + term
        for _ in range(k):
            e = e @ e
        self.Ad, self.Bd = e[:size, :size], e[:size, size:]

    def steady(self, power, ambient):
        """Temperatures after a very long time at constant power."""
        idx = [i for i in range(len(self.A)) if self.A[i, i] != 0]
        x = np.full(len(self.A), float(ambient))
        x[idx] = np.linalg.solve(self.A[np.ix_(idx, idx)],
                                 -self.B[idx] @ np.array([power, ambient]))
        return x

    def run(self, power, ambient=T_AMBIENT, start=None):
        """power: one value per time step. Returns junction, sink, sensors."""
        x = np.full(len(self.A), float(ambient)) if start is None else start.copy()
        hist = np.empty((len(power) + 1, len(x)))
        hist[0] = x
        ba = self.Bd[:, 1] * ambient
        for i, p in enumerate(power):
            x = self.Ad @ x + self.Bd[:, 0] * p + ba
            hist[i + 1] = x
        t = np.arange(len(hist)) * self.dt
        if self.fixed_case:
            return {"t": t, "junction": hist[:, 0]}
        sink = hist[:, self.n]
        case = self.case_mix * hist[:, self.n - 1] + (1 - self.case_mix) * sink
        sens = []
        for k, (place, tau) in enumerate(self.sensors):
            ideal = sink if place == "sink" else case
            sens.append(ideal if tau == 0 else hist[:, self.n + 1 + k])
        return {"t": t, "junction": hist[:, 0], "case": case, "sink": sink,
                "sensors": sens}


def first_crossing(t, y, level):
    """Time when y first reaches level (interpolated), or None."""
    hit = np.nonzero(y >= level)[0]
    if len(hit) == 0:
        return None
    i = hit[0]
    if i == 0:
        return float(t[0])
    return float(t[i - 1] + (level - y[i - 1]) / (y[i] - y[i - 1]) * (t[i] - t[i - 1]))

"""Signal plans: read GDOT's, or choose new splits with the HCM delay equations.

Plans use standard NEMA numbering after undoing any mirrored numbering in GDOT's reports:
1 WBL, 2 EBT, 3 NBL, 4 SBT, 5 EBL, 6 WBT, 7 SBL, 8 NBT.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import cache

import numpy as np

from old_milton import data, hcm
from old_milton.replication import MIRROR, phase_flips, signal_timing

SPLIT_PHASED = {"state_bridge"}  # south and north legs run one after the other
PERMITTED_LEFT = {"cotton_creek", "vista_forest", "park_bridge", "parkview", "state_bridge"}
MIN_GREEN = {1: 6.0, 5: 6.0, 3: 6.0, 7: 6.0, 2: 20.0, 6: 20.0, 4: 8.0, 8: 8.0}

# Saturation flow per lane from GDOT's Synchro reports (AM values, 2-5% trucks).
SATURATION = {"left": 1753, "dual_left": 1700, "through_1": 1841, "through_2": 1749, "through_3": 1675,
              "shared": 1600}


@dataclass(frozen=True)
class SignalPlan:
    signal: str
    cycle: float
    duration: dict[int, float]  # green + yellow + all-red
    change: dict[int, float]  # yellow + all-red
    offset: float = 0.0
    source: str = ""
    extra: dict = field(default_factory=dict)

    def windows(self) -> dict[int, tuple[float, float]]:
        """Green start and end of each phase within the cycle, lefts leading."""
        d = self.duration
        out = {}

        def add(phase, start):
            if d.get(phase, 0) > 0:
                out[phase] = (start, start + d[phase] - self.change[phase])
            return start + d.get(phase, 0)

        barrier = max(add(2, add(1, 0.0)), add(6, add(5, 0.0)))
        if self.signal in SPLIT_PHASED:
            add(8, add(4, barrier))
        else:
            add(4, add(3, barrier))
            add(8, add(7, barrier))
        return out

    def with_offset(self, offset: float) -> SignalPlan:
        return replace(self, offset=float(offset) % self.cycle)


def gdot_plan(condition: str, period: str, signal: str) -> SignalPlan:
    """The average phase durations printed in GDOT's Synchro report."""
    key = (condition, period, signal)
    timing = signal_timing().loc[key]
    if timing.overfull:
        raise ValueError(f"{key}: printed phases sum to {timing.ring_sum:.0f} s, more than the cycle")
    row, flips = data.phases().loc[key], phase_flips(*key)
    duration, change = {}, {}
    for phase in range(1, 9):
        flipped = flips["EW"] if phase in (1, 2, 5, 6) else flips["NS"]
        source = MIRROR[phase] if flipped else phase
        duration[phase] = float(row[("duration", source)])
        change[phase] = float(row[("change", source)]) or 6.0
    # Rounding in the report leaves up to 0.2 s of slack. Give it to the through phases.
    for left, through in ((1, 2), (5, 6)):
        side = 0.0
        if signal in SPLIT_PHASED:
            side = duration[4] + duration[8]
        else:
            side = max(duration[3] + duration[4], duration[7] + duration[8])
        duration[through] = timing.cycle - side - duration[left]
    return SignalPlan(signal, float(timing.cycle), duration, change, source="GDOT Synchro report")


@cache
def lane_counts(signal: str, design: str) -> dict[str, dict[str, int]]:
    """Lanes by approach. Spot widening uses the six-lane layout at North Point and four lanes elsewhere."""
    if design == "spot_widening":
        design = "six_lane" if signal == "north_point" else "four_lane"
    df = data.lane_config()
    df = df[(df.signal == signal) & df.design.isin([design, "both"])].set_index("approach")
    return {a: {k: int(v) for k, v in df.loc[a, ["left", "shared_left_through", "through", "right"]].items()}
            for a in df.index}


def phase_groups(signal, design, volumes, cycle) -> dict[int, tuple[float, float]]:
    """Flow and saturation flow (veh/h) of the critical lane group on each phase."""
    lanes = lane_counts(signal, design)
    groups = {}
    for approach, left_phase, through_phase in (("EB", 5, 2), ("WB", 1, 6), ("NB", 3, 8), ("SB", 7, 4)):
        lane = lanes[approach]
        left = volumes[approach + "L"] + volumes[approach + "U"]
        through = volumes[approach + "T"] + (0 if lane["right"] else volumes[approach + "R"])
        if lane["shared_left_through"]:
            groups[through_phase] = (left + through, SATURATION["shared"])
            continue
        if signal in PERMITTED_LEFT and approach in ("EB", "WB"):
            # These lefts also turn through gaps; count on two clearing per cycle at the end of green.
            left = max(0.3 * left, left - 2 * 3600 / cycle)
        if lane["left"]:
            kind = "dual_left" if lane["left"] == 2 else "left"
            groups[left_phase] = (left, lane["left"] * SATURATION[kind])
        if lane["through"]:
            groups[through_phase] = (through, lane["through"] * SATURATION[f"through_{lane['through']}"])
    return groups


def best_splits(signal, design, volumes, cycle, peak_hour_factor=0.93) -> SignalPlan:
    """Search every feasible split (1 s steps) for the lowest total HCM control delay.

    Both designs go through the same search, so neither is compared against a badly timed rival.
    """
    groups = phase_groups(signal, design, volumes, cycle)
    change = {1: 6.0, 2: 6.4, 3: 6.4, 4: 7.0, 5: 6.0, 6: 6.4, 7: 6.4, 8: 7.0}
    if signal in SPLIT_PHASED:  # side legs never run lefts separately
        for left, through in ((3, 8), (7, 4)):
            if left in groups:
                flow, sat = groups.pop(left)
                f2, s2 = groups.get(through, (0, 1))
                if flow / sat > f2 / s2:
                    groups[through] = (flow, sat)

    def cost(phase, durations):
        if phase not in groups:
            return np.where(durations == 0, 0.0, np.inf) if phase in (1, 3, 5, 7) else np.zeros(len(durations))
        flow, sat = groups[phase]
        green = durations - change[phase]
        ok = green >= MIN_GREEN[phase]
        rate = max(flow, 1.0) / peak_hour_factor
        delay = hcm.control_delay(rate, sat, np.where(ok, green, 1.0), cycle)
        return np.where(ok, flow * delay, np.inf)

    def ring(left, through):
        """For every barrier length, the best split between a left phase and its through phase."""
        total = np.arange(0, int(cycle) + 1, dtype=float)
        table = np.full(len(total), np.inf)
        choice = np.zeros(len(total))
        for d in range(0, int(cycle)):
            if (d == 0) != (left not in groups):
                continue
            c = cost(left, np.array([float(d)]))[0]
            if not np.isfinite(c):
                continue
            value = c + cost(through, np.maximum(total - d, 0.0))
            better = value < table
            table[better], choice[better] = value[better], d
        return table, choice

    west, wc = ring(1, 2)
    east, ec = ring(5, 6)
    main = west + east
    n = int(cycle)
    if signal in SPLIT_PHASED:
        grid = np.arange(0, n + 1, dtype=float)
        c4, c8 = cost(4, grid), cost(8, grid)
        best = min((main[n - a - b] + c4[a] + c8[b], a, b)
                   for a in range(10, 60) for b in range(10, 60) if a + b < n)
        _, a, b = best
        m = n - a - b
        d = {3: 0.0, 7: 0.0, 4: float(a), 8: float(b)}
    else:
        north, nc = ring(3, 4)
        south, sc = ring(7, 8)
        side = north + south
        m = min(range(n + 1), key=lambda k: main[k] + side[n - k])
        s = n - m
        d = {3: nc[s], 4: s - nc[s], 7: sc[s], 8: s - sc[s]}
    d |= {1: wc[m], 2: m - wc[m], 5: ec[m], 6: m - ec[m]}
    return SignalPlan(signal, float(cycle), {k: float(v) for k, v in sorted(d.items())}, change, source="HCM search")

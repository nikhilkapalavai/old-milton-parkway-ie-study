"""Check that our reading of GDOT's inputs reproduces GDOT's own published delays."""

from __future__ import annotations

from functools import cache
from itertools import product

import numpy as np
import pandas as pd

from old_milton import data, hcm

KEYS = ["condition", "period", "signal"]
PHASE = {"EBL": 5, "EBT": 2, "EBR": 2, "WBL": 1, "WBT": 6, "WBR": 6,
         "NBL": 3, "NBT": 8, "NBR": 8, "SBL": 7, "SBT": 4, "SBR": 4}
SHARED_PHASE = {3: 8, 7: 4, 5: 2, 1: 6}  # a left with no phase of its own runs with its through phase
MIRROR = {1: 5, 5: 1, 2: 6, 6: 2, 3: 7, 7: 3, 4: 8, 8: 4}
AM_CYCLE = 160.0


@cache
def signal_timing() -> pd.DataFrame:
    """Cycle length per report, flagging reports whose printed phases do not fit in the cycle."""
    d = data.phases()["duration"]
    ring = d[1] + d[2] + d[3] + d[4]
    split = ring.index.get_level_values("signal") == "state_bridge"  # side legs run one after the other
    ring[split] = (d[1] + d[2] + d[4] + d[8])[split]
    overfull = ring > 181
    return pd.DataFrame({"ring_sum": ring, "overfull": overfull, "cycle": ring.where(~overfull, AM_CYCLE)})


def movement_phase(key, movement, flips) -> int:
    phase = PHASE[movement]
    if flips["EW" if movement[0] in "EW" else "NS"]:
        phase = MIRROR[phase]
    return SHARED_PHASE.get(phase, phase) if data.phases().loc[key, ("duration", phase)] == 0 else phase


def green_time(key, phase) -> float:
    row = data.phases().loc[key]
    return row[("duration", phase)] - row[("change", phase)]


@cache
def phase_flips(condition, period, signal) -> dict:
    """Some reports mirror the phase numbers. Pick the numbering whose greens explain the capacities."""
    key = (condition, period, signal)
    g = data.lane_groups()
    g = g[(g.condition == condition) & (g.period == period) & (g.signal == signal)
          & (g.grp_flow > 0) & (g.capacity > 0) & g.movement.isin(PHASE)]
    cycle = signal_timing().loc[key, "cycle"]
    best = None
    for ew, ns in product((False, True), repeat=2):
        flips = {"EW": ew, "NS": ns}
        misfit = 0.0
        for row in g.itertuples():
            green = green_time(key, movement_phase(key, row.movement, flips))
            lanes = np.arange(1, 4)
            fit = np.abs(np.log(np.maximum(lanes * row.sat_flow_per_lane * green / cycle, 1) / row.capacity))
            misfit += min(float(fit.min()), 0.5)
        if best is None or misfit < best[0] - 1e-6:
            best = (misfit, flips)
    return best[1]


def replicate() -> pd.DataFrame:
    """Recompute control delay for every lane group whose capacity comes from one green interval.

    Lane groups that also discharge outside that interval (protected-permitted lefts, right turns with
    overlaps) fail the capacity identity c = N s g / C and are excluded, not fitted.
    """
    g = data.lane_groups()
    g = g[(g.grp_flow > 0) & (g.capacity > 0) & g.movement.isin(PHASE)]
    rows = []
    for r in g.itertuples():
        key = (r.condition, r.period, r.signal)
        timing = signal_timing().loc[key]
        phase = movement_phase(key, r.movement, phase_flips(*key))
        green, cycle = green_time(key, phase), timing.cycle
        lanes = max(1, round(r.capacity / (r.sat_flow_per_lane * green / cycle)))
        one_interval = abs(lanes * r.sat_flow_per_lane * green / cycle / r.capacity - 1) < 0.02
        mainline_left = r.movement in ("EBL", "WBL") and r.signal not in ("north_point", "kimball_bridge")
        x, x_available = r.grp_flow / r.capacity, r.grp_flow / r.available_capacity
        coordinated = phase in (2, 6)
        k = 0.5 if coordinated else float(hcm.actuated_k(x_available))
        d1 = float(hcm.uniform_delay(x, green, cycle, r.platoon_ratio))
        d2 = float(hcm.incremental_delay(x, r.capacity, k))
        rows.append({**{k_: getattr(r, k_) for k_ in KEYS}, "movement": r.movement, "page": r.page,
                     "flow": r.grp_flow, "x": x, "green": green, "cycle": cycle,
                     "platoon_ratio": r.platoon_ratio, "included": one_interval and not mainline_left,
                     "published": r.delay, "computed": d1 + d2})
    out = pd.DataFrame(rows)
    out["error"] = out.computed - out.published
    return out


def summary_table_gaps() -> pd.DataFrame:
    """GDOT's printed delay table next to the Synchro report attached for the same case."""
    merged = data.delay_summary().merge(data.reports(), on=KEYS)
    merged["difference"] = (merged.intersection_delay - merged.delay).round(1)
    return merged


def corridor_delay() -> pd.DataFrame:
    """Vehicle-hours of control delay per design hour implied by GDOT's Synchro reports."""
    g = data.lane_groups()
    g = g[g.grp_flow > 0].assign(hours=lambda d: d.grp_flow * d.delay / 3600)
    return g.groupby(KEYS, as_index=False).agg(vehicles=("grp_flow", "sum"), delay_hours=("hours", "sum"))

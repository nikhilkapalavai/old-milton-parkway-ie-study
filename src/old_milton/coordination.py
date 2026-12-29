"""Choose signal offsets with a cyclic platoon model in the style of TRANSYT.

Each approach has an arrival profile over the cycle. Queues build on red and discharge at saturation
flow on green; the departure platoon spreads out (Robertson dispersion) on its way to the next signal.
One evaluation covers a whole batch of offsets, so a full search takes seconds. SUMO then judges the
winner: this model only proposes offsets, it does not report results.
"""

from __future__ import annotations

import numpy as np

from old_milton import data
from old_milton.demand import Volumes
from old_milton.network import SPEED, N
from old_milton.timing import SATURATION, SignalPlan, lane_counts

DISPERSION = 0.35
STEP = 2  # s


def green_mask(plan: SignalPlan, phase: int, cycle: int, offsets: np.ndarray) -> np.ndarray:
    """(batch, time) mask of green for one phase, shifted by each candidate offset."""
    start, end = plan.windows()[phase]
    t = (np.arange(0, cycle, STEP)[None, :] - offsets[:, None]) % plan.cycle
    return (t >= start) & (t < end)


def disperse(profile: np.ndarray, travel: float) -> np.ndarray:
    """Shift a cyclic profile by the travel time and smooth it with Robertson's recurrence."""
    steps = int(round(0.8 * travel / STEP))
    f = 1 / (1 + DISPERSION * 0.8 * travel / STEP)
    n = profile.shape[1]
    kernel = f * (1 - f) ** np.arange(n)
    kernel /= kernel.sum()
    spectrum = np.fft.rfft(profile, axis=1) * np.fft.rfft(kernel)[None, :]
    return np.roll(np.fft.irfft(spectrum, n, axis=1), steps, axis=1)


def queue(arrive: np.ndarray, capacity: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Cyclic queue: returns delay (veh-s per cycle) and the departure profile."""
    batch, n = arrive.shape
    q = np.zeros(batch)
    depart = np.zeros_like(arrive)
    total = np.zeros(batch)
    for _ in range(3):
        total[:] = 0
        for t in range(n):
            q = q + arrive[:, t]
            out = np.minimum(q, capacity[:, t])
            q = q - out
            depart[:, t] = out
            total += q
    return total * STEP, depart


def through_delay(plans: dict[str, SignalPlan], volumes: Volumes, design: str, offsets: np.ndarray) -> np.ndarray:
    """Mainline through delay (vehicle-hours per hour) for each row of offsets."""
    cycle = int(round(max(p.cycle for p in plans.values())))
    n = cycle // STEP
    x = data.link_lengths()
    total = np.zeros(len(offsets))
    for approach, phase, order in (("EB", 2, range(N)), ("WB", 6, range(N - 1, -1, -1))):
        incoming = None
        leg = "E" if approach == "EB" else "W"
        for j in order:
            signal, plan = data.SIGNALS[j], plans[data.SIGNALS[j]]
            demand = volumes.approach(j, approach) / 3600 * STEP  # vehicles per step
            if incoming is None:
                arrive = np.full((len(offsets), n), demand)
            else:
                carried = incoming.mean(axis=1, keepdims=True)
                extra = demand - carried
                arrive = incoming + extra if extra.mean() > 0 else incoming * demand / carried
            lanes = lane_counts(signal, design)[approach]["through"]
            share = volumes.table.iloc[j][approach + "T"] / max(volumes.approach(j, approach), 1)
            green = green_mask(plan, phase, cycle, offsets[:, j])
            capacity = green * lanes * SATURATION[f"through_{lanes}"] / 3600 * STEP
            delay, depart = queue(arrive * share, capacity)
            total += delay / cycle
            side = (volumes.departure(j, leg) - volumes.table.iloc[j][approach + "T"]) / 3600 * STEP
            merged = depart + side
            k = j if approach == "EB" else j - 1
            if 0 <= k < N - 1:
                incoming = disperse(merged, x[k] / SPEED)
    return total


def optimize_offsets(plans: dict[str, SignalPlan], volumes: Volumes, design: str, starts: int = 6, seed: int = 0):
    """Coordinate descent from several starting points. North Point is the reference (offset 0)."""
    cycle = max(p.cycle for p in plans.values())
    rng = np.random.default_rng(seed)
    travel = np.concatenate([[0], np.cumsum(data.link_lengths())]) / SPEED
    initial = [np.zeros(N), travel % cycle, (-travel) % cycle] + [rng.uniform(0, cycle, N) for _ in range(starts - 3)]
    best = (np.inf, None)
    grid = np.arange(0, cycle, 4.0)
    for guess in initial:
        current = guess.copy()
        current[0] = 0
        value = np.inf
        while True:
            before = value
            for j in range(1, N):
                batch = np.repeat(current[None, :], len(grid), axis=0)
                batch[:, j] = grid
                delays = through_delay(plans, volumes, design, batch)
                k = int(np.argmin(delays))
                if delays[k] < value - 1e-9:
                    value, current[j] = float(delays[k]), grid[k]
            if before - value < 1e-3 * max(value, 1e-9):
                break
        if value < best[0]:
            best = (value, current.copy())
    return {s: plans[s].with_offset(best[1][j]) for j, s in enumerate(data.SIGNALS)}, best[0]

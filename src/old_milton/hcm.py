"""HCM 6th Edition control-delay equations for signalized lane groups.

GDOT's concept report publishes Synchro 11 / HCM 6th reports for all seven signals. Re-deriving
their delays from the reported volumes, saturation flows and phase durations shows that we read the
inputs correctly, and gives a fast delay function for choosing signal splits.

Equation numbers refer to HCM 6th Edition, Chapter 19.
"""

from __future__ import annotations

import numpy as np

ANALYSIS_HOURS = 0.25


def progression_factor(x, g_ratio, platoon_ratio):
    """Adjust uniform delay for the share of vehicles arriving on green (Eq. 19-20/21)."""
    x1 = np.minimum(1.0, x)
    arrive_on_green = np.minimum(1.0, platoon_ratio * g_ratio)
    y = x1 * g_ratio
    with np.errstate(divide="ignore", invalid="ignore"):
        pf = (
            (1 - arrive_on_green)
            / (1 - g_ratio)
            * (1 - y)
            / (1 - x1 * arrive_on_green)
            * (1 + y * (1 - arrive_on_green / g_ratio) / (1 - g_ratio))
        )
    return np.where(arrive_on_green >= 1.0, 0.0, np.maximum(pf, 0.0))


def uniform_delay(x, green, cycle, platoon_ratio=1.0):
    """Delay from the red interval alone, with one effective green per cycle (d1, seconds)."""
    g_ratio = green / cycle
    base = 0.5 * cycle * (1 - g_ratio) ** 2 / (1 - np.minimum(1.0, x) * g_ratio)
    return base * progression_factor(x, g_ratio, platoon_ratio)


def incremental_delay(x, capacity, k=0.5, upstream=1.0, hours=ANALYSIS_HOURS):
    """Delay from random arrivals and oversaturation (d2, seconds; Eq. 19-26)."""
    x = np.asarray(x, dtype=float)
    return 900 * hours * ((x - 1) + np.sqrt((x - 1) ** 2 + 8 * k * upstream * x / (capacity * hours)))


def control_delay(flow, sat_flow, green, cycle, platoon_ratio=1.0, k=0.5):
    """Control delay per vehicle for a lane group served by one green interval."""
    capacity = np.maximum(sat_flow * green / cycle, 1e-6)
    x = flow / capacity
    return uniform_delay(x, green, cycle, platoon_ratio) + incremental_delay(x, capacity, k)


def level_of_service(delay):
    """HCM letter grade for signalized control delay."""
    for grade, limit in zip("ABCDE", (10, 20, 35, 55, 80), strict=True):
        if delay <= limit:
            return grade
    return "F"


def actuated_k(x_available, passage_time=3.0):
    """Incremental-delay factor for actuated phases (Eq. 19-22/23). Coordinated phases use 0.5."""
    p = passage_time
    k_min = max(0.04, -0.375 + 0.354 * p - 0.091 * p**2 + 0.00889 * p**3)
    return np.clip((1 - 2 * k_min) * (np.asarray(x_available, dtype=float) - 0.5) + k_min, 0.04, 0.5)

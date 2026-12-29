"""Value the simulated delay savings over a day, a year and the project's life.

The simulation covers two design hours. To reach a full weekday, each of the 24 hours counted at GDOT
station 121-0312 in April 2025 is placed on the simulated delay-versus-demand curve. Only travel time
is valued: no crash, emissions, reliability, maintenance or construction effects.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from old_milton import data

VALUE_OF_TIME = 21.80  # 2024 USD per person-hour, all purposes (USDOT BCA Guidance, 2026 update)
OCCUPANCY = 1.34  # people per passenger vehicle, weekday peak (same source)
WEEKDAYS = 250
DISCOUNT = 0.07  # real (same source)
YEARS = 20
PROJECT_COST = 29_196_795  # GDOT concept estimate for the inside widening (2021 USD, PDF p. 14)
COUNT_LINK = ("cotton_creek", "vista_forest")  # the station sits between these signals


def count_link_volume(period: str, condition: str = "2027_no_build") -> float:
    """Two-way design-hour volume GDOT forecast on the link that holds the count station."""
    row = data.turning_movements().sort_index().loc[(condition, period, COUNT_LINK[0])]
    return float(row[data.DEPARTURES["E"]].sum() + row[data.APPROACHES["WB"]].sum())


def hourly_demand() -> pd.DataFrame:
    """Each counted hour as a multiple of GDOT's 2027 design hour. Mornings use the AM pattern."""
    counts = np.mean(data.station_counts()["all_lanes"], axis=1)
    period = np.where(np.arange(24) < 12, "AM", "PM")
    base = {p: count_link_volume(p) for p in ("AM", "PM")}
    return pd.DataFrame({"hour": range(24), "count": counts, "period": period,
                         "scale": [c / base[p] for c, p in zip(counts, period, strict=True)]})


def savings_curve(sweep: pd.DataFrame, period: str) -> tuple[np.ndarray, np.ndarray]:
    """Vehicle-hours saved per design hour by six lanes, one column per seed, by demand level."""
    wide = sweep[sweep.period == period].pivot_table(index="scale", columns=["seed", "design"], values="delay_hours")
    saved = wide.xs("four_lane", axis=1, level="design") - wide.xs("six_lane", axis=1, level="design")
    return saved.index.to_numpy(), saved.to_numpy()


def daily_savings(sweep: pd.DataFrame, growth: float = 1.0, rng: np.random.Generator | None = None) -> np.ndarray:
    """Vehicle-hours saved in each hour of a weekday. With `rng`, resample seeds for uncertainty."""
    hours = hourly_demand()
    out = np.zeros(24)
    for period in ("AM", "PM"):
        scale, saved = savings_curve(sweep, period)
        pick = rng.integers(0, saved.shape[1], saved.shape[1]) if rng is not None else slice(None)
        mean = saved[:, pick].mean(axis=1)
        for row in hours[hours.period == period].itertuples():
            level = row.scale * growth
            if level < scale[0]:  # below the simulated range, fall to zero with demand
                out[row.hour] = mean[0] * level / scale[0]
            else:  # above it, hold the last simulated value
                out[row.hour] = np.interp(level, scale, mean)
    return out


def present_value(annual: np.ndarray, rate: float = DISCOUNT) -> float:
    return float(np.sum(annual / (1 + rate) ** np.arange(1, len(annual) + 1)))


def benefit(sweep: pd.DataFrame, growth=0.005, value=VALUE_OF_TIME, occupancy=OCCUPANCY, days=WEEKDAYS,
            rate=DISCOUNT, years=YEARS, rng=None) -> float:
    """Present value of travel time saved. Growth of 0.5% a year matches GDOT's 2027-2047 forecast."""
    state = rng.integers(0, 2**31) if rng is not None else None
    anchors = np.array([0, years // 2, years])
    levels = [daily_savings(sweep, (1 + growth) ** a, np.random.default_rng(state) if rng is not None else None).sum()
              for a in anchors]
    yearly = np.interp(np.arange(1, years + 1), anchors, levels) * days * occupancy * value
    return present_value(yearly, rate)


def uncertainty(sweep: pd.DataFrame, draws: int = 2000, seed: int = 1) -> np.ndarray:
    """Sample the valuation inputs and simulation noise together."""
    rng = np.random.default_rng(seed)
    return np.array([benefit(sweep, growth=rng.uniform(0, 0.01), value=rng.uniform(20.10, 23.50),
                             occupancy=rng.uniform(1.2, 1.5), days=rng.integers(240, 261),
                             rate=rng.uniform(0.03, 0.07), rng=rng) for _ in range(draws)])

"""Generate individual trips whose expected turning counts equal GDOT's design-hour volumes.

Vehicles enter at the corridor ends, the side streets, the State Bridge Way slip road and mid-block
driveways. At each signal they draw a movement from that approach's published turning shares, so
expected link flows match the traffic diagrams. The same seed gives the same trips for both road
designs, which makes every four-lane / six-lane comparison a paired one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from old_milton import data
from old_milton.network import PARKVIEW, N, approach_edges, first_edge

WARMUP = 900.0  # s
HOUR = 3600.0
CAR_TAU = 1.4  # following headway in s, from scripts/calibrate_saturation.py
TRUCK_SHARE = 0.03  # GDOT traffic diagrams: 3% trucks on SR 120 in the AM design hour
LEG = {"EB": {"L": "N", "T": "E", "R": "S", "U": "W"}, "WB": {"L": "S", "T": "W", "R": "N", "U": "E"},
       "NB": {"L": "W", "T": "N", "R": "E", "U": "S"}, "SB": {"L": "E", "T": "S", "R": "W", "U": "N"}}


@dataclass(frozen=True)
class Volumes:
    """Turning volumes at every signal plus the mid-block flows needed to balance the links."""

    table: pd.DataFrame  # index: signal, columns: movements

    @classmethod
    def from_diagrams(cls, condition: str, period: str, scale: float = 1.0) -> Volumes:
        table = data.turning_movements().sort_index().loc[(condition, period), data.MOVEMENTS].loc[data.SIGNALS]
        return cls(table * scale)

    def approach(self, j: int, a: str) -> float:
        return float(self.table.iloc[j][data.APPROACHES[a]].sum())

    def departure(self, j: int, leg: str) -> float:
        return float(self.table.iloc[j][data.DEPARTURES[leg]].sum())

    def midblock(self, j: int, a: str) -> float:
        """Vehicles gained (+) or lost (-) between the previous signal and signal j."""
        if a == "EB":
            return self.approach(j, a) - self.departure(j - 1, "E") if j > 0 else 0.0
        return self.approach(j, a) - self.departure(j + 1, "W") if j < N - 1 else 0.0


def quarter_hour_profile(peak_hour_factor: float) -> np.ndarray:
    """Share of the hourly rate in each quarter hour, with the peak in the second quarter."""
    peak = 1 / peak_hour_factor
    rest = (4 - peak) / 3
    return np.array([rest, peak, rest, rest])


def generate(volumes: Volumes, seed: int, peak_hour_factor: float = 0.93) -> pd.DataFrame:
    """Sample trips for a warm-up period and one design hour."""
    rng = np.random.default_rng(seed)
    shares = {}
    for j in range(N):
        for a, movements in data.APPROACHES.items():
            v = volumes.table.iloc[j][movements].to_numpy(dtype=float)
            if v.sum() > 0:
                shares[j, a] = np.cumsum(v / v.sum())
    leave = {}
    for j in range(N):
        for a in ("EB", "WB"):
            gain = volumes.midblock(j, a)
            if gain < 0:
                leave[j, a] = -gain / (volumes.approach(j, a) - gain)

    sources = [(0, "EB", "end", volumes.approach(0, "EB")), (N - 1, "WB", "end", volumes.approach(N - 1, "WB"))]
    for j in range(N):
        sources += [(j, a, "end", volumes.approach(j, a)) for a in ("NB", "SB")]
        for a in ("EB", "WB"):
            gain = volumes.midblock(j, a)
            if gain > 0:
                kind = "ramp" if (j, a) == (PARKVIEW, "WB") else "driveway"
                sources.append((j, a, kind, gain))

    profile = np.concatenate([[quarter_hour_profile(peak_hour_factor)[0]], quarter_hour_profile(peak_hour_factor)])
    trips = []
    for j, a, kind, rate in sources:
        for quarter, factor in enumerate(profile):
            count = rng.poisson(rate * factor / 4)
            for depart in rng.uniform(quarter * 900, (quarter + 1) * 900, count):
                trips.append((float(depart), j, a, kind))
    trips.sort()

    rows = []
    for depart, j, a, kind in trips:
        edges, turns, complete = route(rng, shares, leave, j, a, kind)
        rows.append((depart, f"{a}{j}", kind, edges, turns, complete, bool(rng.random() < TRUCK_SHARE)))
    df = pd.DataFrame(rows, columns=["depart", "origin", "kind", "edges", "turns", "complete", "truck"])
    df.insert(0, "id", np.arange(len(df)))
    df["measured"] = df.depart >= WARMUP
    return df


def route(rng, shares, leave, j, a, kind):
    """Walk through the corridor. `complete` is False when the trip ends at a mid-block driveway."""
    path = approach_edges(j, a)
    edges = ["ramp", *path[1:]] if kind == "ramp" else list(path)
    turns = []
    if kind == "driveway":
        edges = edges[-2:]
    while True:
        turn = [m[2] for m in data.APPROACHES[a]][int(np.searchsorted(shares[j, a], rng.random(), side="right"))]
        turns.append((j, a, turn))
        leg = LEG[a][turn]
        onward = first_edge(j, leg)
        if leg in "NS" or (leg == "E" and j == N - 1) or (leg == "W" and j == 0):
            return [*edges, *onward], turns, True
        j, a = (j + 1, "EB") if leg == "E" else (j - 1, "WB")
        if rng.random() < leave.get((j, a), 0.0):
            return [*edges, *onward[:-1]], turns, False
        edges += onward
        if len(turns) > 20:
            return edges[: -len(onward)], turns, False


def vehicle_types(tau: float = CAR_TAU) -> str:
    return (f'<vType id="car" length="4.8" minGap="2.2" tau="{tau}" sigma="0.5" accel="2.6" decel="4.5" '
            'speedFactor="normc(1.0,0.08,0.8,1.2)"/>'
            f'<vType id="truck" vClass="truck" length="10" minGap="2.5" tau="{tau}" accel="1.3" decel="4.0" '
            'speedFactor="normc(0.95,0.05,0.8,1.05)"/>')


def write_routes(trips: pd.DataFrame, target, tau: float | None = None) -> None:
    lines = ["<routes>", vehicle_types(tau or CAR_TAU)]
    for t in trips.itertuples():
        kind = "truck" if t.truck else "car"
        place = 'departLane="best" departPos="random_free" departSpeed="max"' if t.kind == "driveway" else \
            'departLane="best" departSpeed="max"'
        arrive = "" if t.complete else ' arrivalPos="random"'
        lines.append(f'<vehicle id="{t.id}" type="{kind}" depart="{t.depart:.1f}" {place}{arrive}>'
                     f'<route edges="{" ".join(t.edges)}"/></vehicle>')
    lines.append("</routes>")
    target.write_text("\n".join(lines))


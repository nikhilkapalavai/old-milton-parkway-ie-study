"""Run SUMO for one design, demand level, signal plan and seed, and measure delay."""

from __future__ import annotations

import re
import shutil
import tempfile
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from old_milton import data
from old_milton.demand import HOUR, WARMUP, Volumes, generate, write_routes
from old_milton.network import (
    BASE,
    ENTRY,
    PARKVIEW,
    RAMP_BEFORE_PARKVIEW,
    SIDE_LENGTH,
    SIDE_SPEED,
    SPEED,
    SPOT_EB,
    SPOT_WB,
    N,
    Variant,
    approach_edges,
    build,
    positions,
    sumo_binary,
    write_signals,
)

DRAIN_LIMIT = 5400.0  # keep simulating up to 90 min after the design hour so queues can clear
VEHICLE = re.compile(r'<vehicle id="(\d+)"[^>]*?depart="([\d.]+)"(?:[^>]*?arrival="([\d.]+)")?[^>]*>\s*'
                     r'<route edges="([^"]*)" exitTimes="([^"]*)"')
TRIP = re.compile(r'<tripinfo id="(\d+)"[^>]*?departDelay="([\d.]+)"[^>]*?duration="([\d.]+)"[^>]*?'
                  r'waitingTime="([\d.]+)"[^>]*?timeLoss="([\d.]+)"')


def run_sumo(net: Path, signals: Path, trips: pd.DataFrame, folder: Path, seed: int,
             variant: Variant = BASE) -> None:
    """Run SUMO in-process through libsumo until every vehicle has left or the drain limit passes."""
    sumo_binary("sumo")  # sets SUMO_HOME
    import libsumo

    routes = folder / "routes.xml"
    write_routes(trips, routes, variant.tau)
    libsumo.start(["sumo", "-n", str(net), "-r", str(routes), "-a", str(signals), "--seed", str(seed),
                   "--step-length", "1", "--time-to-teleport", "300",
                   # Without this, two cars stranded mid-junction at a phase change can yield to each
                   # other forever and gridlock the corridor. Real drivers sort that out in seconds.
                   "--ignore-junction-blocker", "5", "--no-step-log", "--no-warnings",
                   "--duration-log.disable",
                   "--tripinfo-output", str(folder / "trips.xml"), "--tripinfo-output.write-unfinished",
                   "--vehroute-output", str(folder / "vehroutes.xml"), "--vehroute-output.exit-times",
                   "--vehroute-output.write-unfinished", "--statistic-output", str(folder / "stats.xml")])
    try:
        clock = 0.0
        while clock < WARMUP + HOUR + DRAIN_LIMIT:
            clock += 60.0
            libsumo.simulationStep(clock)
            if clock >= WARMUP + HOUR and libsumo.simulation.getMinExpectedNumber() == 0:
                break
    finally:
        libsumo.close()


def simulate(design: str, volumes: Volumes, plans: dict, seed: int, net_root: Path, variant: Variant = BASE) -> dict:
    """Simulate one design hour. Delay covers every vehicle scheduled to depart within the hour."""
    net, connections = build(design, Path(net_root) / f"{design}-{variant.name}", variant)
    trips = generate(volumes, seed)
    folder = Path(tempfile.mkdtemp(prefix="omp_"))
    try:
        signals = write_signals(plans, connections, folder / "signals.add.xml")
        run_sumo(net, signals, trips, folder, seed, variant)
        return measure(trips, folder, variant)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def measure(trips: pd.DataFrame, folder: Path, variant: Variant = BASE) -> dict:
    info = pd.DataFrame(TRIP.findall((folder / "trips.xml").read_text()),
                        columns=["id", "depart_delay", "duration", "waiting", "time_loss"]).astype(float)
    df = trips.merge(info.astype({"id": int}), on="id", how="left")
    missing = int(df.time_loss.isna().sum())
    df = df[df.measured].fillna({"depart_delay": 0, "time_loss": 0, "duration": 0, "waiting": 0})
    df["delay"] = df.time_loss + df.depart_delay
    stats = (folder / "stats.xml").read_text()
    teleports = int(re.search(r'<teleports total="(\d+)"', stats).group(1))
    unfinished = int(re.search(r'running="(\d+)"', stats).group(1)) + int(re.search(r'waiting="(\d+)"', stats).group(1))
    side = df.origin.str[:2].isin(["NB", "SB"])
    movements, through = movement_delay(trips, folder, variant)
    return {
        "vehicles": len(df),
        "delay_hours": df.delay.sum() / 3600,
        "delay_per_vehicle": df.delay.mean(),
        "main_delay_hours": df.delay[~side].sum() / 3600,
        "side_delay_hours": df.delay[side].sum() / 3600,
        "main_delay_per_vehicle": df.delay[~side].mean(),
        "side_delay_per_vehicle": df.delay[side].mean(),
        "eb_through_minutes": through.get("EB", np.nan),
        "wb_through_minutes": through.get("WB", np.nan),
        "teleports": teleports, "unfinished": unfinished, "missing": missing,
        "movements": movements,
    }


def movement_delay(trips: pd.DataFrame, folder: Path, variant: Variant = BASE) -> tuple[pd.DataFrame, dict]:
    """Delay on the approach to each signal by movement, and end-to-end travel times."""
    meta = trips.set_index("id")[["turns", "measured", "origin", "depart"]]
    lengths = edge_lengths(variant)
    rows, through = [], {"EB": [], "WB": []}
    for vid, depart, _, edges, exits in VEHICLE.findall((folder / "vehroutes.xml").read_text()):
        vehicle = meta.loc[int(vid)]
        if not vehicle.measured:
            continue
        edge_list = edges.split()
        times = [float(t) for t in exits.split()]
        clock = dict(zip(edge_list, zip([float(depart), *times], times, strict=False), strict=False))
        for j, a, turn in vehicle.turns:
            seen = [e for e in approach_edges(j, a) if e in clock]
            if not seen or min(clock[e][1] for e in seen) < 0:
                continue
            start, end = clock[seen[0]][0], clock[seen[-1]][1]
            if edge_list[0] == seen[0]:
                start = min(start, vehicle.depart)
            free = sum(lengths[e] for e in seen) / (SPEED if a in ("EB", "WB") else SIDE_SPEED)
            rows.append((data.SIGNALS[j], f"{a}{'L' if turn == 'U' else turn}", max(0.0, end - start - free)))
        for a, first, last in (("EB", "eb0", f"ebp{N-1}"), ("WB", f"wb{N-1}", "wbp0")):
            if first in clock and last in clock and clock[last][1] > 0:
                through[a].append((clock[last][1] - clock[first][0]) / 60)
    table = pd.DataFrame(rows, columns=["signal", "movement", "delay"])
    table["no_stop"] = table.delay < 10  # drove through without a real stop
    table = table.groupby(["signal", "movement"]).agg(count=("delay", "size"), mean=("delay", "mean"),
                                                      no_stop=("no_stop", "mean"))
    return table, {a: float(np.mean(v)) for a, v in through.items() if v}


@cache
def edge_lengths(variant: Variant = BASE) -> dict[str, float]:
    x, out = positions(), {}
    for j in range(N):
        west, east = (x[j - 1] if j else x[0] - ENTRY), (x[j + 1] if j < N - 1 else x[-1] + ENTRY)
        out[f"ebp{j}"], out[f"wbp{j}"] = variant.bay("EB", j), variant.bay("WB", j)
        out[f"eb{j}"] = x[j] - variant.bay("EB", j) - west
        out[f"wb{j}"] = east - x[j] - variant.bay("WB", j)
        out[f"nb{j}"] = out[f"sb{j}"] = SIDE_LENGTH
    out[f"wb{PARKVIEW}a"] = x[PARKVIEW + 1] - x[PARKVIEW] - RAMP_BEFORE_PARKVIEW
    out[f"wb{PARKVIEW}"] = RAMP_BEFORE_PARKVIEW - variant.bay("WB", PARKVIEW)
    out[f"wb{PARKVIEW - 1}a"] = variant.lane_drop
    out[f"wb{PARKVIEW - 1}"] -= variant.lane_drop
    out["eb1a"], out["wb0a"] = SPOT_EB, out["wb0"] - SPOT_WB
    out["eb1"], out["wb0"] = out["eb1"] - SPOT_EB, SPOT_WB
    return out

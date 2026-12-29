"""The simulation experiment: which comparisons to run, and how to run them in parallel shards.

Every comparison is paired. Both designs face the same trips (same seed), and both get their signal
splits and offsets from the same search. Offsets are tuned on demand, never on the evaluation seeds.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from old_milton import data
from old_milton.coordination import optimize_offsets
from old_milton.demand import Volumes
from old_milton.network import BASE, Variant
from old_milton.simulate import simulate
from old_milton.timing import best_splits, gdot_plan

DESIGNS = ("four_lane", "spot_widening", "six_lane")
PERIODS = ("AM", "PM")
CYCLES = (100, 120, 140, 160, 180, 200, 220)
SEEDS = tuple(range(1, 11))
SWEEP_SEEDS = tuple(range(1, 6))
SWEEP = (0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5)
VARIANTS = {v.name: v for v in (
    BASE,
    Variant("longer_merge", lane_drop=250.0),
    Variant("bays_plus_30", bay_scale=1.3),
    Variant("bays_minus_30", bay_scale=0.7),
    Variant("slower_discharge", tau=1.5),  # about 4% less saturation flow
    Variant("faster_discharge", tau=1.3),  # about 4% more
)}
SENSITIVITY_CASES = (("2027_no_build", "AM"), ("2027_no_build", "PM"), ("2047_no_build", "AM"))
TUNING_SEEDS = (101, 102)  # never reused for evaluation


def plans_for(design: str, volumes: Volumes, cycle: float, source: str = "search", period: str = "AM"):
    if source == "gdot":
        condition = "2027_no_build" if design == "four_lane" else "2027_build"
        plans = {s: gdot_plan(condition, period, s) for s in data.SIGNALS}
    else:
        plans = {s: best_splits(s, design, volumes.table.loc[s], cycle) for s in data.SIGNALS}
    return optimize_offsets(plans, volumes, design)[0]


def jobs(stage: str) -> list[dict]:
    """List every simulation in a stage."""
    out = []
    if stage == "validate":  # reproduce existing and forecast no-build conditions with GDOT's timing
        for period in PERIODS:
            for seed in SEEDS[:5]:
                for condition in ("2020", "2027_no_build"):
                    out.append(dict(design="four_lane", condition=condition, period=period, seed=seed,
                                    scale=1.0, cycle=0, source="gdot"))
    elif stage == "cycles":  # choose the best cycle length for each design, condition and demand level
        for design in DESIGNS:
            for condition in ("2027_no_build", "2047_no_build", "2027_build", "2047_build"):
                if design != "six_lane" and condition.endswith("_build") and "no_build" not in condition:
                    continue
                for period in PERIODS:
                    for scale in SWEEP if condition == "2027_no_build" else (1.0,):
                        for cycle in CYCLES:
                            for seed in TUNING_SEEDS:
                                out.append(dict(design=design, condition=condition, period=period, seed=seed,
                                                scale=scale, cycle=cycle, source="search"))
    elif stage == "main":  # 4 lanes and 6 lanes on equal demand, then 6 lanes with GDOT's build demand
        for design, condition in (("four_lane", "2027_no_build"), ("spot_widening", "2027_no_build"),
                                  ("spot_widening", "2047_no_build"), ("six_lane", "2027_no_build"),
                                  ("six_lane", "2027_build"), ("four_lane", "2047_no_build"),
                                  ("six_lane", "2047_no_build"), ("six_lane", "2047_build")):
            for period in PERIODS:
                for seed in SEEDS:
                    out.append(dict(design=design, condition=condition, period=period, seed=seed,
                                    scale=1.0, cycle=0, source="search"))
    elif stage == "sweep":  # where does each design break down?
        for design in DESIGNS:
            for period in PERIODS:
                for scale in SWEEP:
                    for seed in SWEEP_SEEDS:
                        out.append(dict(design=design, condition="2027_no_build", period=period, seed=seed,
                                        scale=scale, cycle=0, source="search"))
    elif stage == "sensitivity":  # does the ranking survive different geometry and driver assumptions?
        for name in VARIANTS:
            if name != "base":
                for design in DESIGNS:
                    for condition, period in SENSITIVITY_CASES:
                        for seed in SEEDS[:5]:
                            out.append(dict(design=design, condition=condition, period=period, seed=seed,
                                            scale=1.0, cycle=0, source="search", variant=name))
    else:
        raise ValueError(stage)
    return out


def best_cycles(folder: Path) -> dict:
    """Cycle with the lowest mean delay on the tuning seeds, per design, condition, period and demand."""
    path = folder / "cycles.csv"
    if not path.exists():
        return {}
    df = pd.read_csv(path)
    case = ["design", "condition", "period", "scale"]
    mean = df.groupby([*case, "cycle"]).delay_hours.mean().reset_index()
    best = mean.loc[mean.groupby(case).delay_hours.idxmin()]
    return {(r.design, r.condition, r.period, round(r.scale, 2)): float(r.cycle) for r in best.itertuples()}


PLAN_KEYS = ("design", "condition", "period", "scale", "cycle", "source")


def tune(key: tuple) -> dict:
    design, condition, period, scale, cycle, source = key
    return plans_for(design, Volumes.from_diagrams(condition, period, scale), cycle, source, period)


def run(job: dict) -> tuple[dict, pd.DataFrame]:
    started = time.time()
    volumes, plans = Volumes.from_diagrams(job["condition"], job["period"], job["scale"]), job["plans"]
    result = simulate(job["design"], volumes, plans, job["seed"], Path(job["net_root"]),
                      VARIANTS[job.get("variant", "base")])
    movements = result.pop("movements").reset_index()
    keys = {k: v for k, v in job.items() if k not in ("net_root", "plans")}
    row = {**keys, **result, "offsets": json.dumps([plans[s].offset for s in data.SIGNALS]),
           "seconds": round(time.time() - started, 1)}
    for k, v in keys.items():
        movements[k] = v
    return row, movements


def run_stage(stage: str, folder: Path, shard: int = 0, shards: int = 1, workers: int | None = None) -> None:
    """Run one shard of a stage and write <stage>[-shard].csv plus movement delays."""
    from old_milton.network import build

    folder.mkdir(parents=True, exist_ok=True)
    net_root = folder / "net"
    for variant in {job.get("variant", "base") for job in jobs(stage)}:
        for design in DESIGNS:  # forked workers inherit these cached networks
            build(design, net_root / f"{design}-{variant}", VARIANTS[variant])
    chosen = best_cycles(folder)
    todo = []
    for job in jobs(stage)[shard::shards]:
        if job["cycle"] == 0 and job["source"] == "search":
            job["cycle"] = chosen[job["design"], job["condition"], job["period"], round(job["scale"], 2)]
        todo.append({**job, "net_root": str(net_root)})
    rows, movements = [], []
    with ProcessPoolExecutor(workers or os.cpu_count()) as pool:
        unique = sorted({tuple(job[k] for k in PLAN_KEYS) for job in todo})
        tuned = dict(zip(unique, pool.map(tune, unique), strict=True))
        for job in todo:
            job["plans"] = tuned[tuple(job[k] for k in PLAN_KEYS)]
        for i, (row, table) in enumerate(pool.map(run, todo), 1):
            rows.append(row)
            movements.append(table)
            print(f"{stage} {i}/{len(todo)} {row['design']} {row['condition']} {row['period']} x{row['scale']} "
                  f"C{row['cycle']:.0f} seed {row['seed']}: {row['delay_per_vehicle']:.0f} s/veh, "
                  f"{row['unfinished']} unfinished, {row['teleports']} teleports, {row['seconds']} s", flush=True)
    suffix = f"-{shard}" if shards > 1 else ""
    pd.DataFrame(rows).to_csv(folder / f"{stage}{suffix}.csv", index=False)
    if stage in ("validate", "main"):  # per-movement detail is only analyzed for these
        pd.concat(movements).round(3).to_csv(folder / f"{stage}_movements{suffix}.csv", index=False)


def merge(stage: str, folder: Path) -> None:
    for name in (stage, f"{stage}_movements"):
        parts = sorted(folder.glob(f"**/{name}-*.csv"))
        if parts:
            pd.concat([pd.read_csv(p) for p in parts]).to_csv(folder / f"{name}.csv", index=False)
            print(f"{name}: merged {len(parts)} shards")

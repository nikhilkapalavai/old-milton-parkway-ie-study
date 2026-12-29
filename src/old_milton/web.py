"""Export the data the website needs, plus fixtures that hold its delay model to the Python one."""

from __future__ import annotations

import json
from pathlib import Path

from old_milton import data, timing
from old_milton.demand import Volumes

SITE = data.ROOT / "website"
BENCH_CONDITIONS = ("2027_no_build", "2047_no_build")


def write(path: Path, value, indent=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=indent, separators=None if indent else (",", ":")), encoding="utf-8")


def bench_inputs() -> dict:
    signals = []
    for signal in data.SIGNALS:
        signals.append({
            "id": signal, "name": data.NAMES[signal], "permittedLeft": signal in timing.PERMITTED_LEFT,
            "splitPhased": signal in timing.SPLIT_PHASED,
            "lanes": {d: timing.lane_counts(signal, d) for d in ("four_lane", "six_lane")},
            "volumes": {f"{c}_{p}": Volumes.from_diagrams(c, p).table.loc[signal].astype(int).to_dict()
                        for c in BENCH_CONDITIONS for p in ("AM", "PM")},
        })
    return {"signals": signals}


def bench_fixture() -> list[dict]:
    """Average delay at the best split, from Python, for the TypeScript port to match."""
    from old_milton import hcm

    out = []
    for signal in data.SIGNALS:
        for design in ("four_lane", "six_lane"):
            for period in ("AM", "PM"):
                volumes = Volumes.from_diagrams("2047_no_build", period).table.loc[signal]
                for cycle in (120, 160):
                    plan = timing.best_splits(signal, design, volumes, cycle)
                    groups = timing.phase_groups(signal, design, volumes, cycle)
                    if signal in timing.SPLIT_PHASED:
                        for left, through in ((3, 8), (7, 4)):
                            if left in groups:
                                f, s = groups.pop(left)
                                if f / s > groups[through][0] / groups[through][1]:
                                    groups[through] = (f, s)
                    total = flow_sum = 0.0
                    for phase, (flow, sat) in groups.items():
                        green = plan.duration[phase] - plan.change[phase]
                        total += flow * float(hcm.control_delay(max(flow, 1.0) / 0.93, sat, green, cycle))
                        flow_sum += flow
                    out.append({"signal": signal, "design": design, "scenario": f"2047_no_build_{period}",
                                "cycle": cycle, "main": plan.duration[1] + plan.duration[2],
                                "delay": round(total / flow_sum, 4)})
    return out


def road_geometry(net_root: Path) -> dict:
    """Lane centerlines from each SUMO network, for drawing the playback."""
    import sumolib

    from old_milton.network import build

    roads = {}
    for design in ("four_lane", "spot_widening", "six_lane"):
        net = sumolib.net.readNet(str(build(design, net_root / f"{design}-base")[0]))
        roads[design] = {
            "lanes": [[[round(x, 1), round(y, 1)] for x, y in lane.getShape()]
                      for edge in net.getEdges() for lane in edge.getLanes()],
            "junctions": [[[round(x, 1), round(y, 1)] for x, y in node.getShape()]
                          for node in net.getNodes() if len(node.getShape()) > 2],
        }
    return roads


def export(summary: dict, net_root: Path) -> None:
    keep = {k: v for k, v in summary.items() if k != "replication"}
    keep["replication"] = {k: v for k, v in summary["replication"].items() if k != "points"}
    keep["names"] = data.NAMES
    write(SITE / "src/data/summary.json", keep, indent=1)
    write(SITE / "src/data/bench.json", bench_inputs(), indent=1)
    write(SITE / "test/fixture.json", bench_fixture(), indent=1)
    write(SITE / "public/playback/roads.json", road_geometry(net_root))

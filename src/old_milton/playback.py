"""Record vehicle positions from a simulation for the animated comparison on the website."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np

from old_milton import data
from old_milton.demand import Volumes, generate, write_routes
from old_milton.network import N, build, positions, sumo_binary, write_signals

START, SECONDS, STEP = 2040, 320, 2  # two AM cycles inside the peak quarter hour


def record(design: str, condition: str, period: str, plans: dict, seed: int, net_root: Path, out: Path) -> dict:
    """Write positions as little-endian int16 triples (vehicle slot, x, y in half meters) per frame."""
    net, connections = build(design, Path(net_root) / f"{design}-base")
    trips = generate(Volumes.from_diagrams(condition, period), seed)
    folder = Path(tempfile.mkdtemp(prefix="omp_play_"))
    signals = write_signals(plans, connections, folder / "signals.add.xml")
    write_routes(trips, folder / "routes.xml")
    sumo_binary("sumo")
    import libsumo

    libsumo.start(["sumo", "-n", str(net), "-r", str(folder / "routes.xml"), "-a", str(signals), "--seed", str(seed),
                   "--step-length", "1", "--time-to-teleport", "300", "--ignore-junction-blocker", "5",
                   "--no-step-log", "--no-warnings", "--duration-log.disable"])
    through = {}
    for c in connections:
        if c["turn"] == "T":
            through.setdefault((c["j"], c["approach"]), c["index"])
    slots, frames, lights = {}, [], []
    trucks = set(trips.id[trips.truck].astype(str))
    for t in range(1, START + SECONDS + 1):
        libsumo.simulationStep(t)
        if t < START or (t - START) % STEP:
            continue
        frame = []
        for vehicle in libsumo.vehicle.getIDList():
            x, y = libsumo.vehicle.getPosition(vehicle)
            if abs(x) < 16000 and abs(y) < 16000:
                frame += [slots.setdefault(vehicle, len(slots)), round(x * 2), round(y * 2)]
        frames.append(np.array(frame, dtype="<i2"))
        states = {j: libsumo.trafficlight.getRedYellowGreenState(f"J{j}") for j in range(N)}
        lights.append("".join(states[j][through[j, a]].lower() if (j, a) in through else "r"
                              for j in range(N) for a in ("EB", "WB", "NB", "SB")))
    libsumo.close()
    name = f"{design}-{period.lower()}"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.bin").write_bytes(np.concatenate(frames).tobytes())
    meta = {"design": design, "condition": condition, "period": period, "seed": seed, "step": STEP,
            "counts": [len(f) // 3 for f in frames], "lights": lights,
            "trucks": [slot for vehicle, slot in slots.items() if vehicle in trucks],
            "signals": [{"name": data.NAMES[s], "x": positions()[j]} for j, s in enumerate(data.SIGNALS)]}
    (out / f"{name}.json").write_text(json.dumps(meta))
    return meta

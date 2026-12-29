"""Calibrate SUMO so queues discharge the way GDOT's Synchro reports assume.

A permanently queued approach is run at several green lengths. Vehicles served per cycle grow linearly
with green: the slope is the saturation flow and the intercept is the lost time. SUMO drivers stop at
yellow, while HCM counts about 2 s of yellow as usable, so we (1) pick the following headway (tau) that
gives GDOT's 1,749 veh/h/lane and (2) show green long enough to cancel the measured lost time.

Usage: python scripts/calibrate_saturation.py [--workers 6]
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from old_milton import demand
from old_milton.network import NETCONVERT_OPTIONS, SPEED, sumo_binary

TARGET = {"through": 1749, "left": 1700}
CYCLE, CYCLES, SKIP = 100, 14, 3
GREENS = (15, 30, 60)


def served_per_cycle(job) -> float:
    """Vehicles per lane per cycle leaving a two-lane approach that always has a queue."""
    turn, tau, green, seed = job
    folder = Path(tempfile.mkdtemp(prefix="omp_cal_"))
    (folder / "n.nod.xml").write_text(
        '<nodes><node id="a" x="0" y="0"/><node id="t" x="1000" y="0" type="traffic_light"/>'
        '<node id="b" x="1600" y="0"/><node id="n" x="1000" y="500"/><node id="s" x="1000" y="-200"/></nodes>')
    (folder / "n.edg.xml").write_text(
        f'<edges><edge id="in" from="a" to="t" numLanes="2" speed="{SPEED}"/>'
        f'<edge id="through" from="t" to="b" numLanes="2" speed="{SPEED}"/>'
        f'<edge id="left" from="t" to="n" numLanes="2" speed="15.6"/>'
        '<edge id="side" from="s" to="t" numLanes="2" speed="15.6"/></edges>')
    links = "".join(f'<connection from="in" to="{out}" fromLane="{i}" toLane="{i}"/>'
                    for out in ("through", "left") for i in range(2))
    (folder / "n.con.xml").write_text(f"<connections>{links}</connections>")
    subprocess.run([sumo_binary("netconvert"), "-n", folder / "n.nod.xml", "-e", folder / "n.edg.xml",
                    "-x", folder / "n.con.xml", "-o", folder / "net.xml", *NETCONVERT_OPTIONS],
                   check=True, capture_output=True)
    flows = "".join(f'<flow id="{kind}" type="{kind}" begin="0" end="9999" vehsPerHour="{rate}" departLane="random" '
                    f'departSpeed="max"><route edges="in {turn}"/></flow>'
                    for kind, rate in (("car", 3300), ("truck", 100)))
    (folder / "r.xml").write_text(f"<routes>{demand.vehicle_types(tau)}{flows}</routes>")

    import libsumo

    libsumo.start(["sumo", "-n", str(folder / "net.xml"), "-r", str(folder / "r.xml"), "--seed", str(seed),
                   "--step-length", "1", "--no-step-log", "--no-warnings", "--time-to-teleport", "-1"])
    tls = libsumo.trafficlight.getIDList()[0]
    size = len(libsumo.trafficlight.getRedYellowGreenState(tls))
    last, count = set(), 0
    for t in range(1, CYCLE * CYCLES):
        phase = (t - 1) % CYCLE
        light = "G" if phase < green else "y" if phase < green + 4 else "r"
        libsumo.trafficlight.setRedYellowGreenState(tls, light * size)
        libsumo.simulationStep(t)
        now = set(libsumo.edge.getLastStepVehicleIDs(turn))
        if t > SKIP * CYCLE:
            count += len(now - last)
        last = now
    libsumo.close()
    return count / (CYCLES - SKIP) / 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=6)
    workers = parser.parse_args().workers
    jobs = [(turn, tau, green, 1) for turn in TARGET for tau in (0.9, 1.1, 1.3) for green in GREENS]
    with ProcessPoolExecutor(workers) as pool:
        served = dict(zip(jobs, pool.map(served_per_cycle, jobs), strict=True))
    for turn in TARGET:
        for tau in sorted({j[1] for j in jobs}):
            counts = [served[turn, tau, g, 1] for g in GREENS]
            slope, intercept = np.polyfit(GREENS, counts, 1)
            print(f"{turn:8s} tau {tau}: served {np.round(counts, 1)} per lane per cycle -> saturation "
                  f"{slope * 3600:.0f} veh/h/lane, lost time {-intercept / slope:.1f} s (target {TARGET[turn]})")


if __name__ == "__main__":
    main()

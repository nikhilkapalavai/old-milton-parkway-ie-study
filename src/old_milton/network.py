"""Build the SUMO network for the four-lane, six-lane and spot-widening designs.

Signal spacing comes from OpenStreetMap; lanes come from the lane diagrams in GDOT's Synchro reports.
The road is drawn straight because curvature does not affect queueing. Two details matter:

* The "six-lane" build keeps two through lanes at Kimball Bridge Rd (both directions) and at State
  Bridge Way (westbound).
* Spot widening adds a third through lane only at North Point Pkwy: about 450 m of the westbound
  approach and 300 m eastbound past the signal. Everything else stays four lanes.
* The slip road from State Bridge Way adds a third westbound lane before Parkview Ln in both designs.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from old_milton import data
from old_milton.timing import PERMITTED_LEFT, SPLIT_PHASED, SignalPlan, lane_counts

SPEED = 45 * 0.44704  # posted 45 mph
SIDE_SPEED = 35 * 0.44704
# Turn-bay lengths in meters, west to east, measured from lane tags and turn links in OpenStreetMap.
BAY = {"EB": [200, 80, 120, 135, 140, 174, 205], "WB": [204, 90, 105, 110, 142, 90, 160]}
ENTRY = 700.0
SIDE_LENGTH = 400.0
RAMP_BEFORE_PARKVIEW = 193.0  # distance from Parkview Ln to the State Bridge Way slip road, m
LANE_DROP = 83.0  # where the third westbound lane ends past Parkview Ln in the four-lane design, m
SPOT_EB = 300.0  # length of the third eastbound lane past North Point Pkwy with spot widening, m
SPOT_WB = 250.0  # third westbound lane upstream of the North Point turn bays with spot widening, m
NETCONVERT_OPTIONS = ["--no-turnarounds", "--junctions.join", "false", "--tls.default-type", "static",
                      "--no-warnings", "--offset.disable-normalization",
                      # SUMO's default cornering limit cuts left-turn saturation flow to 1,340 veh/h/lane.
                      "--junctions.limit-turn-speed", "20"]
N = len(data.SIGNALS)
PARKVIEW, STATE_BRIDGE = data.SIGNALS.index("parkview"), data.SIGNALS.index("state_bridge")


def sumo_binary(name: str) -> str:
    import sumo

    os.environ.setdefault("SUMO_HOME", sumo.SUMO_HOME)
    suffix = ".exe" if os.name == "nt" else ""
    return str(Path(sumo.SUMO_HOME) / "bin" / f"{name}{suffix}")


@cache
def positions() -> list[float]:
    x = [0.0]
    for length in data.link_lengths():
        x.append(x[-1] + length)
    return x


def through_lanes(signal_index: int, approach: str, design: str) -> int:
    return lane_counts(data.SIGNALS[signal_index], design)[approach]["through"]


@dataclass(frozen=True)
class Variant:
    """Assumptions that the sensitivity runs change."""

    name: str = "base"
    lane_drop: float = LANE_DROP
    bay_scale: float = 1.0
    tau: float | None = None  # following headway; None keeps the calibrated value

    def bay(self, approach: str, j: int) -> float:
        return BAY[approach][j] * self.bay_scale


BASE = Variant()


@dataclass(frozen=True)
class Path_:
    """Edges driven between leaving one signal and reaching the next stop line."""

    edges: tuple[str, ...]
    lanes: tuple[int, ...]


def eastbound(j: int, design: str) -> Path_:
    """Edges into signal j from the west."""
    if j == 1:
        return Path_(("eb1a", "eb1", "ebp1"), (2 if design == "four_lane" else 3, 3 if design == "six_lane" else 2,
                                               sum_lanes(j, "EB", design)))
    mid = 3 if j == 0 else through_lanes(j - 1, "EB", design)
    return Path_((f"eb{j}", f"ebp{j}"), (mid, sum_lanes(j, "EB", design)))


def westbound(j: int, design: str) -> Path_:
    """Edges into signal j from the east."""
    bay = sum_lanes(j, "WB", design)
    if j == 0:
        return Path_(("wb0a", "wb0", "wbp0"),
                     (3 if design == "six_lane" else 2, 2 if design == "four_lane" else 3, bay))
    if j == PARKVIEW:
        return Path_((f"wb{j}a", f"wb{j}", f"wbp{j}"), (2, 3, bay))
    if j == PARKVIEW - 1:
        return Path_((f"wb{j}a", f"wb{j}", f"wbp{j}"), (3, 3 if design == "six_lane" else 2, bay))
    mid = 2 if j == N - 1 else through_lanes(j + 1, "WB", design)
    return Path_((f"wb{j}", f"wbp{j}"), (mid, bay))


@cache
def sum_lanes(j: int, approach: str, design: str) -> int:
    return sum(lane_counts(data.SIGNALS[j], design)[approach].values())


@cache
def approach_edges(j: int, approach: str) -> tuple[str, ...]:
    """Edges on one approach, in driving order. The names are the same for both designs."""
    if approach == "EB":
        return eastbound(j, "four_lane").edges
    if approach == "WB":
        return westbound(j, "four_lane").edges
    return (f"{approach.lower()}{j}",)


@cache
def first_edge(j: int, leg: str) -> tuple[str, ...]:
    """Edges reached when leaving signal j by the given leg."""
    if leg == "E":
        return approach_edges(j + 1, "EB") if j + 1 < N else ("eb_out",)
    if leg == "W":
        return approach_edges(j - 1, "WB") if j > 0 else ("wb_out",)
    return (f"{leg.lower()}_out{j}",)


def lane_movements(signal: str, approach: str, design: str) -> list[str]:
    """Movements allowed from each stop-line lane, right to left."""
    c = lane_counts(signal, design)[approach]
    lanes = ["R"] * c["right"] + ["T"] * c["through"]
    lanes += [("" if c["right"] else "R") + "TL"] * c["shared_left_through"]
    return lanes + ["L"] * c["left"]


def write_plain(design: str, folder: Path, variant: Variant = BASE) -> list[dict]:
    """Write nodes, edges and connections. Returns the signalized connections with their movements."""
    x = positions()
    nodes = [("W", x[0] - ENTRY, 0, "priority"), ("E", x[-1] + ENTRY, 0, "priority")]
    edges, links, signalized = [], [], []

    def edge(name, a, b, lanes, speed=SPEED):
        edges.append(f'<edge id="{name}" from="{a}" to="{b}" numLanes="{lanes}" speed="{speed:.2f}" priority="3"/>')

    def link(a, b, la, lb):
        links.append(f'<connection from="{a}" to="{b}" fromLane="{la}" toLane="{lb}"/>')

    for j, signal in enumerate(data.SIGNALS):
        nodes.append((f"J{j}", x[j], 0, "traffic_light"))
        for leg, y in (("n", SIDE_LENGTH), ("s", -SIDE_LENGTH)):
            nodes.append((f"{leg}{j}", x[j], y, "priority"))
            approach = "SB" if leg == "n" else "NB"
            edge(f"{approach.lower()}{j}", f"{leg}{j}", f"J{j}", sum_lanes(j, approach, design), SIDE_SPEED)
            if not (leg == "n" and signal == "state_bridge"):  # State Bridge Way E is one-way toward SR 120
                edge(f"{leg}_out{j}", f"J{j}", f"{leg}{j}", 2, SIDE_SPEED)
        # eastbound link into j
        path = eastbound(j, design)
        nodes.append((f"EB{j}", x[j] - variant.bay("EB", j), -8, "priority"))
        start = "W" if j == 0 else f"J{j-1}"
        if len(path.edges) == 3:
            nodes.append((f"EBX{j}", x[j - 1] + SPOT_EB, -8, "priority"))
            edge(path.edges[0], start, f"EBX{j}", path.lanes[0])
            lane_change(path, link)
            start = f"EBX{j}"
        edge(path.edges[-2], start, f"EB{j}", path.lanes[-2])
        edge(path.edges[-1], f"EB{j}", f"J{j}", path.lanes[-1])
        # westbound link into j
        path = westbound(j, design)
        nodes.append((f"WB{j}", x[j] + variant.bay("WB", j), 8, "priority"))
        start = "E" if j == N - 1 else f"J{j+1}"
        if len(path.edges) == 3:
            at = {0: x[0] + variant.bay("WB", 0) + SPOT_WB, PARKVIEW: x[PARKVIEW] + RAMP_BEFORE_PARKVIEW,
                  PARKVIEW - 1: x[PARKVIEW] - variant.lane_drop}[j]
            nodes.append((f"WBX{j}", at, 8, "priority"))
            edge(path.edges[0], start, f"WBX{j}", path.lanes[0])
            start = f"WBX{j}"
            if j == PARKVIEW:
                nodes.append(("ramp", at + 120, 260, "priority"))
                edge("ramp", "ramp", f"WBX{j}", 1, SIDE_SPEED)
                link("ramp", path.edges[1], 0, 0)
                for i in range(path.lanes[0]):
                    link(path.edges[0], path.edges[1], i, i + 1)
            else:
                lane_change(path, link)
        edge(path.edges[-2], start, f"WB{j}", path.lanes[-2])
        edge(path.edges[-1], f"WB{j}", f"J{j}", path.lanes[-1])
        for approach, p in (("EB", eastbound(j, design)), ("WB", westbound(j, design))):
            bay_links(p, lane_movements(signal, approach, design), link)
    edge("eb_out", f"J{N-1}", "E", 2)
    edge("wb_out", "J0", "W", 3)
    lane_total = {e.split('"')[1]: int(e.split('numLanes="')[1].split('"')[0]) for e in edges}

    turn_leg = {"EB": {"L": "N", "T": "E", "R": "S"}, "WB": {"L": "S", "T": "W", "R": "N"},
                "NB": {"L": "W", "T": "N", "R": "E"}, "SB": {"L": "E", "T": "S", "R": "W"}}
    back = {"EB": "W", "WB": "E", "SB": "N"}
    for j, signal in enumerate(data.SIGNALS):
        for approach in ("EB", "WB", "NB", "SB"):
            source = approach_edges(j, approach)[-1]
            lanes = lane_movements(signal, approach, design)
            for turn in "RTL":
                leg = turn_leg[approach][turn]
                if leg == "N" and signal == "state_bridge":
                    continue
                target = first_edge(j, leg)[0]
                using = [i for i, m in enumerate(lanes) if turn in m]
                for k, i in enumerate(using):
                    if turn == "R":
                        to = 0
                    elif turn == "L":  # dual lefts fill the inside lanes of the receiving road
                        to = lane_total[target] - len(using) + k
                    else:
                        to = min(k, lane_total[target] - 1)
                    links.append(f'<connection from="{source}" to="{target}" fromLane="{i}" toLane="{to}"/>')
                    signalized.append(dict(j=j, signal=signal, approach=approach, turn=turn,
                                           source=source, lane=i, target=target, to=to))
            has_uturn = approach in ("EB", "WB") or (approach, signal) == ("SB", "kimball_bridge")
            if has_uturn and any("L" in m for m in lanes):
                target = first_edge(j, back[approach])[0]
                i, to = len(lanes) - 1, lane_total[target] - 1
                links.append(f'<connection from="{source}" to="{target}" fromLane="{i}" toLane="{to}"/>')
                signalized.append(dict(j=j, signal=signal, approach=approach, turn="U",
                                       source=source, lane=i, target=target, to=to))
    folder.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f'<node id="{n}" x="{px:.1f}" y="{py:.1f}" type="{t}"/>' for n, px, py, t in nodes)
    (folder / "net.nod.xml").write_text(f"<nodes>\n{body}\n</nodes>\n")
    (folder / "net.edg.xml").write_text("<edges>\n" + "\n".join(edges) + "\n</edges>\n")
    (folder / "net.con.xml").write_text("<connections>\n" + "\n".join(links) + "\n</connections>\n")
    return signalized


def lane_change(path: Path_, link) -> None:
    """Join the first two edges of a link. Lanes end on the right and open on the left (median) side."""
    a, b = path.lanes[0], path.lanes[1]
    for i in range(a):
        link(path.edges[0], path.edges[1], i, max(0, i - max(0, a - b)))
    for extra in range(a, b):
        link(path.edges[0], path.edges[1], a - 1, extra)


def bay_links(path: Path_, bay: list[str], link) -> None:
    """Connect the link lanes to the wider turn-bay section in front of the stop line."""
    source, target = path.edges[-2], path.edges[-1]
    lanes = path.lanes[-2]
    through = [i for i, m in enumerate(bay) if "T" in m]
    rights = [i for i, m in enumerate(bay) if m == "R"]
    lefts = [i for i, m in enumerate(bay) if m == "L"]
    for i in rights:
        link(source, target, 0, i)
    for i in range(lanes):
        if i < len(through):
            link(source, target, i, through[i])
    for i in lefts:
        link(source, target, lanes - 1, i)
        if lanes > len(through):  # a trap lane feeds the left bay, so let its neighbor use it too
            link(source, target, lanes - 2, i)


@cache
def build(design: str, folder: Path, variant: Variant = BASE) -> tuple[Path, tuple[dict, ...]]:
    """Run netconvert and look up the signal index SUMO gave each connection."""
    import sumolib

    folder = folder / f"process-{os.getpid()}"  # parallel workers must not rewrite each other's files
    signalized = write_plain(design, folder, variant)
    net = folder / "net.net.xml"
    subprocess.run([sumo_binary("netconvert"), "-n", folder / "net.nod.xml", "-e", folder / "net.edg.xml",
                    "-x", folder / "net.con.xml", "-o", net, *NETCONVERT_OPTIONS],
                   check=True, capture_output=True, text=True)
    index = {}
    for node in sumolib.net.readNet(str(net)).getNodes():
        for c in node.getConnections():
            if c.getTLSID():
                key = (c.getFrom().getID(), c.getFromLane().getIndex(), c.getTo().getID(), c.getToLane().getIndex())
                index[key] = (c.getTLSID(), c.getTLLinkIndex())
    out = []
    for s in signalized:
        tls, k = index.pop((s["source"], s["lane"], s["target"], s["to"]))
        out.append({**s, "tls": tls, "index": k})
    if index:
        raise ValueError(f"Signalized connections without a movement: {list(index)[:3]}")
    return net, tuple(out)


THROUGH_PHASE = {"EB": 2, "WB": 6, "NB": 8, "SB": 4}
LEFT_PHASE = {"EB": 5, "WB": 1, "NB": 3, "SB": 7}
# HCM counts about 2 s of yellow as usable green; SUMO drivers stop at yellow. Showing green 2 s longer
# cancels the lost time measured by scripts/calibrate_saturation.py.
GREEN_EXTENSION = 2.0
YELLOW = 3.0


def signal_program(plan: SignalPlan, connections: list[dict]) -> str:
    """Turn a dual-ring plan into a SUMO traffic-light program."""
    windows = {p: (a, b + GREEN_EXTENSION) for p, (a, b) in plan.windows().items()}
    cycle = plan.cycle
    cuts = {0.0, cycle}
    for start, end in windows.values():
        cuts |= {round(start, 1), round(end, 1), round(min(end + YELLOW, cycle), 1)}
    cuts = sorted(cuts)

    def light(connection, t):
        approach, turn = connection["approach"], connection["turn"]
        through, left = windows.get(THROUGH_PHASE[approach]), windows.get(LEFT_PHASE[approach])

        def state(window, on):
            if window and window[0] <= t < window[1]:
                return on
            return "y" if window and window[1] <= t < window[1] + YELLOW else None

        if turn == "T":
            return state(through, "G") or "r"
        if turn == "R":
            return state(through, "g") or "s"  # right turn on red after stopping
        if left:
            main = state(left, "G")
            if main:
                return main
            if plan.signal in PERMITTED_LEFT:
                return state(through, "g") or "r"
            return "r"
        return state(through, "G" if plan.signal in SPLIT_PHASED and approach in ("NB", "SB") else "g") or "r"

    size = max(c["index"] for c in connections) + 1
    rows = []
    for a, b in zip(cuts, cuts[1:], strict=False):
        if b - a < 0.05:
            continue
        mid = (a + b) / 2
        lights = ["r"] * size
        for c in connections:
            lights[c["index"]] = light(c, mid)
        rows.append(f'  <phase duration="{b - a:.1f}" state="{"".join(lights)}"/>')
    head = f'<tlLogic id="J{connections[0]["j"]}" type="static" programID="plan" offset="{plan.offset:.0f}">'
    return "\n".join([head, *rows, "</tlLogic>"])


def write_signals(plans: dict[str, SignalPlan], connections, target: Path) -> Path:
    programs = [signal_program(plans[s], [c for c in connections if c["signal"] == s]) for s in data.SIGNALS]
    target.write_text("<additional>\n" + "\n".join(programs) + "\n</additional>\n")
    return target

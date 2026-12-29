"""End-to-end check of the microsimulation at light demand, where the answer is easy to reason about."""

import pytest

pytest.importorskip("libsumo")

from old_milton import data, timing  # noqa: E402
from old_milton.demand import Volumes, generate  # noqa: E402
from old_milton.network import approach_edges, build  # noqa: E402
from old_milton.simulate import edge_lengths, simulate  # noqa: E402

pytestmark = pytest.mark.sumo


@pytest.fixture(scope="module")
def net_root(tmp_path_factory):
    return tmp_path_factory.mktemp("net")


@pytest.mark.parametrize("design", ["four_lane", "spot_widening", "six_lane"])
def test_network_matches_the_lane_diagrams(design, net_root):
    import sumolib

    net, connections = build(design, net_root / f"{design}-base")
    graph = sumolib.net.readNet(str(net))
    for j, signal in enumerate(data.SIGNALS):
        for approach, lanes in timing.lane_counts(signal, design).items():
            stop_line = graph.getEdge(approach_edges(j, approach)[-1])
            assert stop_line.getLaneNumber() == sum(lanes.values())
    for name, length in edge_lengths().items():
        assert graph.getEdge(name).getLength() == pytest.approx(length, abs=45)  # junction area is cut out
    assert len({(c["tls"], c["index"]) for c in connections}) == len(connections)


def test_light_traffic_clears_with_little_delay(net_root):
    volumes = Volumes.from_diagrams("2027_no_build", "AM", scale=0.25)
    plans = {s: timing.best_splits(s, "four_lane", volumes.table.loc[s], 100) for s in data.SIGNALS}
    result = simulate("four_lane", volumes, plans, seed=3, net_root=net_root)
    trips = generate(volumes, 3)
    assert result["vehicles"] == trips.measured.sum()
    assert result["missing"] == result["unfinished"] == result["teleports"] == 0
    assert 5 < result["delay_per_vehicle"] < 60
    assert 2.0 < result["eb_through_minutes"] < 6.0  # 2.8 min at the 45 mph limit

"""The extracted inputs must reconcile with themselves and with each other."""

import pytest

from old_milton import data, replication

SYNCHRO_COLUMNS = {"2027_no_build": "2027_no_build", "2027_build": "2027_build",
                   "2047_no_build": "2047_no_build", "2047_build": "2047_build"}


def test_every_printed_leg_total_matches_its_movements():
    assert data.leg_total_errors() == []
    assert data.turning_movements().filter(like="leg_").notna().sum().sum() == 426


def test_links_balance_except_for_driveways_and_the_slip_road():
    """Flow leaving one signal reaches the next, give or take driveways of under 100 veh/h."""
    from old_milton.demand import Volumes
    from old_milton.network import PARKVIEW, N

    for condition in data.CONDITIONS:
        for period in ("AM", "PM"):
            v = Volumes.from_diagrams(condition, period)
            for j in range(N):
                assert abs(v.midblock(j, "EB")) < 150
                if j != PARKVIEW:
                    assert abs(v.midblock(j, "WB")) < 150
            assert v.midblock(PARKVIEW, "WB") > 500  # State Bridge Way slip road


def test_synchro_volumes_agree_with_the_traffic_diagrams():
    """Two separate scans of the same forecast: Synchro input volumes and the AECOM diagrams."""
    groups = data.lane_groups()
    diagrams = data.turning_movements()
    checked = 0
    for r in groups[groups.volume.notna()].itertuples():
        if r.movement[2] in "U" or r.signal == "state_bridge" and r.movement == "SBR":
            continue  # Synchro folds U-turns into lefts, and the slip road into State Bridge SBR
        row = diagrams.loc[(r.condition, r.period, r.signal)]
        expected = row[r.movement]
        with_uturn = expected + (row[r.movement[:2] + "U"] if r.movement.endswith("L") else 0)
        assert min(abs(r.volume - expected), abs(r.volume - with_uturn)) <= 10, r
        checked += 1
    assert checked > 550


def test_reports_are_complete():
    r = data.reports()
    assert len(r) == 54 and r.intersection_delay.notna().all()
    absent = {(c, p) for c in SYNCHRO_COLUMNS for p in ("AM", "PM")} - set(
        map(tuple, r[r.signal == "cotton_creek"][["condition", "period"]].values))
    assert absent == {("2027_build", "AM"), ("2027_build", "PM")}


def test_station_counts_add_up():
    counts = data.station_counts()
    for day, total in enumerate(counts["daily_all_lane_totals"]):
        assert sum(hour[day] for hour in counts["all_lanes"]) == total
        for h in range(24):
            assert sum(lane[h][day] for lane in counts["lanes"].values()) == counts["all_lanes"][h][day]


def test_report_delay_is_the_flow_weighted_mean_of_its_lane_groups():
    merged = replication.corridor_delay().merge(data.reports(), on=replication.KEYS)
    error = merged.delay_hours * 3600 / merged.vehicles - merged.intersection_delay
    assert error.abs().max() < 0.1


@pytest.mark.parametrize("signal,expected", [("kimball_bridge", 2), ("cotton_creek", 3)])
def test_widening_adds_no_through_lane_at_kimball_bridge(signal, expected):
    from old_milton.timing import lane_counts

    assert lane_counts(signal, "six_lane")["EB"]["through"] == expected
    assert lane_counts(signal, "four_lane")["EB"]["through"] == 2


def test_signal_spacing_reproduces_from_the_map_snapshots():
    import sys

    sys.path.insert(0, str(data.ROOT / "scripts"))
    import measure_corridor

    assert measure_corridor.spacing(*measure_corridor.load()) == data.link_lengths()

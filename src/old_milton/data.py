"""Load and check the inputs extracted from GDOT's concept report and count station."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RESULTS = ROOT / "results"

# West to east. Short names are used as keys everywhere.
SIGNALS = ["north_point", "cotton_creek", "vista_forest", "park_bridge", "parkview", "state_bridge",
           "kimball_bridge"]
NAMES = {
    "north_point": "North Point Pkwy", "cotton_creek": "Cotton Creek / Brookside W",
    "vista_forest": "Vista Forest / Brookside E", "park_bridge": "Park Bridge / Alexander",
    "parkview": "Parkview / Southbridge", "state_bridge": "State Bridge Way",
    "kimball_bridge": "Kimball Bridge Rd",
}
CONDITIONS = ["2020", "2027_no_build", "2027_build", "2047_no_build", "2047_build"]
APPROACHES = {"EB": "EBU EBL EBT EBR", "WB": "WBU WBL WBT WBR", "NB": "NBU NBL NBT NBR",
              "SB": "SBU SBL SBT SBR"}
APPROACHES = {k: v.split() for k, v in APPROACHES.items()}
MOVEMENTS = [m for group in APPROACHES.values() for m in group]

# Movements that leave the intersection on each leg. WBU turns back east, EBU back west, and so on.
DEPARTURES = {"E": ["EBT", "SBL", "NBR", "WBU"], "W": ["WBT", "SBR", "NBL", "EBU"],
              "N": ["NBT", "EBL", "WBR", "SBU"], "S": ["SBT", "EBR", "WBL", "NBU"]}
ARRIVALS = {"E": "WB", "W": "EB", "N": "SB", "S": "NB"}


@cache
def turning_movements() -> pd.DataFrame:
    """Design-hour volumes transcribed from the AECOM traffic diagrams (PDF pp. 62-65, 72-75, ...)."""
    df = pd.read_csv(DATA / "turning_movements.csv").set_index(["condition", "period", "signal"])
    df[MOVEMENTS] = df[MOVEMENTS].fillna(0)
    return df


def leg_total_errors() -> list[tuple]:
    """Compare each printed leg total with the sum of its movements. Empty means all reconcile."""
    df = turning_movements()
    errors = []
    for leg in "NSEW":
        for column, movements in ((f"leg_{leg}_in", APPROACHES[ARRIVALS[leg]]),
                                  (f"leg_{leg}_out", DEPARTURES[leg])):
            printed = df[column].dropna()
            total = df.loc[printed.index, movements].sum(axis=1)
            errors += [(*key, column, printed[key], total[key]) for key in printed.index[printed != total]]
    return errors


@cache
def lane_groups() -> pd.DataFrame:
    return pd.read_csv(DATA / "synchro_lane_groups.csv")


@cache
def phases() -> pd.DataFrame:
    """Phase durations (green + yellow + all-red) by signal, with zeros for unused phases."""
    df = pd.read_csv(DATA / "synchro_phases.csv")
    keys = ["condition", "period", "signal"]
    wide = df.pivot_table(index=keys, columns="phase", values=["duration", "change"]).reindex(
        columns=pd.MultiIndex.from_product([["duration", "change"], range(1, 9)]))
    return wide.fillna(0.0)


@cache
def reports() -> pd.DataFrame:
    return pd.read_csv(DATA / "synchro_reports.csv")


@cache
def delay_summary() -> pd.DataFrame:
    """The intersection delay table printed in the body of the concept report (PDF pp. 128-130)."""
    return pd.read_csv(DATA / "gdot_delay_summary.csv", dtype={"condition": str})


@cache
def link_lengths() -> list[float]:
    """Signal spacing in meters, west to east, from OpenStreetMap."""
    return [link["length_m"] for link in json.loads((DATA / "network.json").read_text())["links"]]


@cache
def station_counts() -> dict:
    """Two complete weekdays (April 1-2, 2025) at GDOT count station 121-0312, by lane and hour."""
    return json.loads((DATA / "station_counts_2025.json").read_text())


@cache
def lane_config() -> pd.DataFrame:
    """Lanes per movement at each signal, read from the lane diagrams in the Synchro reports."""
    return pd.read_csv(DATA / "lane_config.csv")

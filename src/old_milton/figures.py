"""Static figures for the README. Blue is always four lanes, orange six, aqua the spot widening."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from old_milton import data  # noqa: E402

COLOR = {"four_lane": "#257de0", "spot_widening": "#00b894", "six_lane": "#f47230"}
LABEL = {"four_lane": "Four lanes", "spot_widening": "Four lanes, widened at North Point only", "six_lane": "Six lanes"}
INK, MUTED, GRID = "#191919", "#666666", "#e3e3e3"
FOLDER = data.ROOT / "docs" / "figures"

plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True, "axes.titlelocation": "left",
                     "axes.titleweight": "semibold", "axes.titlesize": 11, "figure.dpi": 160})


def save(fig, name):
    FOLDER.mkdir(parents=True, exist_ok=True)
    fig.savefig(FOLDER / f"{name}.png", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def demand_curves(summary):
    """Delay against demand for both designs, with the volumes GDOT counted in 2025 marked."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    hours = summary["economics"]
    marks = {"AM": max(hours["hourly_scale"][:12]), "PM": max(hours["hourly_scale"][12:])}
    for ax, period in zip(axes, ("AM", "PM"), strict=True):
        rows = [r for r in summary["sweep"] if r["period"] == period]
        x = [r["scale"] for r in rows]
        for design in COLOR:
            y = [r[design]["mean"] for r in rows]
            ax.fill_between(x, [r[design]["low"] for r in rows], [r[design]["high"] for r in rows],
                            color=COLOR[design], alpha=0.12, lw=0)
            ax.plot(x, y, color=COLOR[design], lw=2, marker="o", ms=5, mec="white", mew=1.2, label=LABEL[design])
        ax.axvline(marks[period], color=MUTED, lw=1.5, ls=(0, (6, 4)), zorder=1)
        ax.annotate(f"Counted, April 2025\n({marks[period]:.0%})", (marks[period], 0.98),
                    xycoords=("data", "axes fraction"), xytext=(-6, 0), textcoords="offset points",
                    ha="right", va="top", color=MUTED, fontsize=9)
        ax.set_title("Morning design hour" if period == "AM" else "Afternoon design hour")
        ax.set_xlabel("Demand, as a share of GDOT's 2027 forecast")
        ax.set_xticks(x, [f"{v:.0%}" for v in x])
        ax.grid(axis="x", visible=False)
        ax.set_ylim(0)
    axes[0].set_ylabel("Average delay per vehicle (s)")
    axes[1].legend(frameon=False, loc="center left", bbox_to_anchor=(0, 0.56))
    save(fig, "demand_curves")


def delay_by_signal(summary):
    """GDOT's own opening-year AM delay by signal, no-build and build."""
    rows = [r for r in summary["gdot"]["signals"] if r["period"] == "AM" and r["condition"].startswith("2047")]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    y = np.arange(len(data.SIGNALS))[::-1]
    for k, (condition, design) in enumerate((("2047_no_build", "four_lane"), ("2047_build", "six_lane"))):
        value = {r["signal"]: r["delay_hours"] for r in rows if r["condition"] == condition}
        bars = ax.barh(y + 0.2 - 0.4 * k, [value[s] for s in data.SIGNALS], height=0.36, color=COLOR[design],
                       label="Four lanes (no-build)" if k == 0 else "Six lanes (build)")
        ax.bar_label(bars, fmt="%.0f", padding=4, color=MUTED, fontsize=9)
    ax.set_yticks(y, [data.NAMES[s] for s in data.SIGNALS], color=INK)
    ax.set_xlabel("Vehicle-hours of delay in the 2047 morning design hour (GDOT Synchro reports)")
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 0.28))
    save(fig, "gdot_delay_by_signal")


def replication(summary):
    """Recomputed against published HCM delay for every lane group checked."""
    r = summary["replication"]
    points = np.array(r["points"])
    fig, ax = plt.subplots(figsize=(4.2, 4.2))
    top = points.max() * 1.05
    ax.plot([0, top], [0, top], color=MUTED, lw=1.5, ls=(0, (6, 4)))
    ax.scatter(points[:, 0], points[:, 1], s=26, color="#257de0", edgecolor="white", linewidth=0.7)
    ax.set(xlim=(0, top), ylim=(0, top), xlabel="Published by GDOT (s)", ylabel="Recomputed here (s)")
    ax.set_title(f"{r['lane_groups']} lane groups, median error {r['median_error']:.2f} s")
    save(fig, "hcm_replication")


def draw_all(summary):
    demand_curves(summary)
    delay_by_signal(summary)
    replication(summary)

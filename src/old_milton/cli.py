"""Command line entry point: `old-milton <command>`."""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(prog="old-milton", description="Reproduce the Old Milton Parkway study.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="verify extracted inputs and the HCM replication")
    p = sub.add_parser("simulate", help="run one stage of the SUMO experiment")
    p.add_argument("stage", choices=["validate", "cycles", "main", "sweep", "sensitivity"])
    p.add_argument("--out", type=Path, default=Path("results/simulation"))
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument("--workers", type=int)
    p = sub.add_parser("merge", help="combine the shards of a stage")
    p.add_argument("stage")
    p.add_argument("--out", type=Path, default=Path("results/simulation"))
    p = sub.add_parser("report", help="summarize the simulations, redraw the figures and export website data")
    p.add_argument("--net", type=Path, default=Path("work"), help="folder for the generated SUMO networks")
    p = sub.add_parser("playback", help="record vehicle trajectories for the website")
    p.add_argument("design", choices=["four_lane", "spot_widening", "six_lane"])
    p.add_argument("period", choices=["AM", "PM"])
    p.add_argument("--results", type=Path, default=Path("results/simulation"))
    p.add_argument("--out", type=Path, default=Path("website/public/playback"))
    args = parser.parse_args()

    if args.command == "check":
        from old_milton import data, replication

        errors = data.leg_total_errors()
        table = data.turning_movements()
        totals = int(table.filter(like="leg_").notna().sum().sum())
        rep = replication.replicate()
        rep = rep[rep.included]
        print(f"Turning movements: {len(errors)} of {totals} printed leg totals disagree with the transcription")
        print(f"HCM replication: {len(rep)} lane groups, median error {rep.error.abs().median():.2f} s, "
              f"mean {rep.error.abs().mean():.2f} s, correlation {rep.computed.corr(rep.published):.4f}")
    elif args.command == "simulate":
        from old_milton.experiment import run_stage

        run_stage(args.stage, args.out, args.shard, args.shards, args.workers)
    elif args.command == "merge":
        from old_milton.experiment import merge

        merge(args.stage, args.out)
    elif args.command == "report":
        from old_milton.analysis import summarize
        from old_milton.figures import draw_all
        from old_milton.web import export

        summary = summarize()
        draw_all(summary)
        export(summary, args.net)
        print(f"{summary['simulations']} simulations, {summary['vehicles_simulated']:,} vehicles summarized")
    elif args.command == "playback":
        from old_milton.experiment import best_cycles, tune
        from old_milton.playback import record

        key = (args.design, "2027_no_build", args.period)
        plans = tune((*key, 1.0, best_cycles(args.results)[(*key, 1.0)], "search"))
        meta = record(*key, plans, 1, args.results / "net", args.out)
        print(f"{key}: {len(meta['counts'])} frames, up to {max(meta['counts'])} vehicles")


if __name__ == "__main__":
    main()

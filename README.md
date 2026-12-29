# Did Old Milton Parkway need six lanes?

Georgia DOT is widening two miles of Old Milton Parkway (SR 120) in Alpharetta from four lanes to six. The median trees were cleared to make room. This project rebuilds the road in a traffic simulation from GDOT's own engineering data and asks whether better signal timing on four lanes could have done the job.

**It could not.** With signals optimized the same way for both roads, six lanes cut average delay in the 2027 morning design hour from 109 to 71 seconds per vehicle (35%). In the afternoon the two are close at the volumes GDOT forecast, 71 against 63 seconds. But GDOT's own counter recorded 141% of that forecast in April 2025, and at that level four lanes average 182 seconds against 118.

**[See the interactive version →](https://nikhilkapalavai.github.io/old-milton-parkway-ie-study/)** It plays back the simulated traffic on both roads side by side.

![Average delay against demand for four lanes, spot widening and six lanes, morning and afternoon](docs/figures/demand_curves.png)

## Findings

| 2027 design hour, seconds of delay per vehicle | Morning | Afternoon |
|---|---:|---:|
| Four lanes | 109 | 71 |
| Four lanes, widened only at North Point Parkway | 107 | 70 |
| Six lanes | 71 | 63 |
| Six lanes, with the extra traffic GDOT expects them to attract | 80 | 67 |

- **A smaller fix does not get there.** Adding lanes only at North Point Parkway, the busiest signal, recovers about 4% of the 2027 morning gain, which is too little to tell apart from zero.
- **Cross streets gain even more than the main road.** Four lanes need a 180-second signal cycle to carry the morning volume. Six lanes manage with 100, so average cross-street delay falls from 125 to 71 seconds.
- **The widening skips one of the two worst signals.** GDOT's design adds no through lane at Kimball Bridge Road. That signal and North Point Parkway held 60% of the corridor's delay in GDOT's 2027 morning analysis.
- **GDOT's published analysis shows a much smaller gain.** Its signal reports imply that widening saves 4% of delay in the 2027 morning. They study each signal alone and assume 91% of through traffic arrives on green. Simulated with the same timing, 56% gets through with under 10 seconds of delay.
- **The published tables do not agree with each other.** GDOT's summary table differs from the signal reports attached behind it in 24 of 26 widened cases.
- **Whether it pays depends on which volumes you believe.** Time savings over 20 years are worth about $40M ($31–79M) at GDOT's forecast and $132M ($109–235M) at the 2025 counts, against a 2021 cost estimate of $29M. Crashes, construction delay and the trees are not included.

## How it was built

1. **Data extraction.** GDOT's analysis exists only as scanned pages in a 680-page PDF. The turning volumes were transcribed, and OCR rebuilt 54 signal-analysis reports as tables. Both sources check themselves: all 426 printed totals match, and every report's internal arithmetic reconciles.
2. **Replication.** The Highway Capacity Manual delay equations, implemented in Python, reproduce 311 of GDOT's published delays with a median error of 0.05 seconds.
3. **Simulation.** The corridor is modeled in SUMO with the real lanes, turn bays and signal phases, and drivers calibrated to GDOT's saturation flows. All 310 simulated turning movements match GDOT's volumes (GEH below 5).
4. **Optimization.** An exhaustive split search and a platoon model for offsets time the signals. Every design and demand level goes through the same search.
5. **Experiment.** 1,457 simulated hours covering 12 million vehicles, run in parallel on GitHub Actions. Designs are compared on identical trips, and tuning seeds are never reused for evaluation.
6. **Sensitivity.** Six lanes stay ahead in all 15 cases with a longer merge, turn bays 30% longer or shorter, and queues that move off 4% faster or slower.

Details are in [docs/methods.md](docs/methods.md).

## Limits

The simulated delays have not been checked against measured travel times, because none are public. One count station and two weekdays stand in for the whole corridor. The model stops at North Point Parkway, so queues from the GA 400 ramps are missing. [The full list](docs/methods.md#5-limits) is in the methods.

An earlier version of this study found that four retimed lanes came close to six. [docs/corrections.md](docs/corrections.md) explains what was wrong with it.

## Run it

```sh
pip install -e .[sim,dev]
old-milton check          # verify the extracted data and the HCM replication
python -m pytest          # tests, including a short simulation
old-milton report         # rebuild results/summary.json, the figures and the website data
```

The full experiment takes hours on a laptop. Start the "Simulation experiment" workflow from the Actions tab to run it on GitHub instead, or run part of it with `old-milton simulate main --shard 0 --shards 10`.

```
data/                 extracted GDOT tables, counts, map snapshots
scripts/              OCR extraction, SUMO calibration, corridor measurement
src/old_milton/       HCM model, signal timing, network, simulation, analysis
results/              every simulation result, and summary.json
website/              React and TypeScript site
```

## Sources

GDOT approved concept report and 2025 counts for [PI 0017187](https://www.dot.ga.gov/applications/geopi/Pages/Dashboard.aspx?ProjectId=0017187). Road layout © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the ODbL. Travel-time values from USDOT's 2026 benefit-cost guidance. Code is under the MIT license.

This is a student project, not an official engineering study. Prepared with AI assistance.

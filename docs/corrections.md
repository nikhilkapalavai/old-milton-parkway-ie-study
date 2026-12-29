# What changed from the first version

The first version of this study (September 2026) found that, under its central assumptions, four lanes with retimed signals performed close to six. That does not hold up. The old code and reports are kept on the [`archive/2026-09-study`](https://github.com/nikhilkapalavai/old-milton-parkway-ie-study/tree/archive/2026-09-study) branch.

| Problem in the first version | Correction |
|---|---|
| Cross-street traffic was invented: 450 vehicles an hour at every signal. | GDOT's published turning volumes. Side streets carry from about 105 vehicles an hour at Cotton Creek to 1,365 at North Point (2027 morning). |
| "Six lanes" meant three through lanes at every signal. | GDOT's design keeps two through lanes at Kimball Bridge, and two westbound at State Bridge. |
| The gain from retiming was measured against made-up, uncoordinated signals. | GDOT's own four-lane analysis already assumes that nearly all through traffic arrives on green. Every design is now timed by the same search. |
| Results were never compared with GDOT's published delays. | 311 published lane-group delays are reproduced before anything is simulated. |
| Left turns, turn bays, separate turn phases and lane changing were missing. | Vehicle-level simulation with the mapped lanes, bays and dual-ring signal phases. |
| The website ran the oldest model, with State Bridge Way in the wrong place, below a notice sending readers elsewhere. | One model, one set of results, one site. |
| A stress test relabeled duplicate signal plans and counted them as separate candidates. | Removed. The new search covers every split in one-second steps. |
| It was unclear whether the 2025 counts were vehicles or axles. | They are vehicles. The daily total of about 55,000 is close to GDOT's 47,125 estimate for the same link, and passenger cars alone account for 46,000 of it. |
| Links to GDOT's report no longer worked. | Links go to GDOT's project page, which serves the current file. |

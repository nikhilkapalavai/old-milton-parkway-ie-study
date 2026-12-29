# Methods

## 1. Inputs from GDOT's concept report

The approved concept report for PI 0017187 is a 680-page PDF. Two parts of it carry the traffic analysis, and both are stored as images.

**Turning movements.** AECOM's traffic diagrams give morning and afternoon volumes for every movement at all seven signals, in five conditions: 2020, and 2027 and 2047 with and without the project. They were transcribed by hand into [`data/turning_movements.csv`](../data/turning_movements.csv). The diagrams also print a total for each leg of each intersection. All 426 legible totals equal the sum of their transcribed movements.

**Synchro reports.** [`scripts/extract_synchro.py`](../scripts/extract_synchro.py) reads 54 scanned Synchro 11 / HCM 6th reports with OCR and rebuilds the tables: volumes, capacities, delays and phase durations for each movement. The reports repeat themselves enough to act as a checksum. Volume divided by capacity must equal the printed v/c ratio, the delay components must add up, and the phase durations must fill the cycle. Every report passes. The volumes also agree with the separately transcribed diagrams.

GDOT's package has no opening-year build report for Cotton Creek, so opening-year totals leave that signal out on both sides.

## 2. Reproducing GDOT's delays

[`hcm.py`](../src/old_milton/hcm.py) implements the HCM 6th control-delay equations. Fed with the extracted inputs, it is compared with the published delay for every lane group whose capacity comes from a single green interval. Protected-permitted left turns and right turns with overlaps discharge in more than one interval, so they are excluded.

Three design-year morning reports list phases that add up to 218–227 seconds, although the corridor runs a 160-second cycle. Their delays reconcile only if the cycle is taken as 160 seconds. The code flags these reports and does not use their phase durations in the simulation.

## 3. Simulation

**Road.** [`network.py`](../src/old_milton/network.py) builds a SUMO network. Signal spacing and turn-bay lengths come from OpenStreetMap, and lanes come from the diagrams in the Synchro reports. The road is drawn straight.

| Design | Through lanes |
|---|---|
| Four lanes | Two each way. Westbound at Parkview has three today, because the State Bridge Way slip road adds one. |
| Six lanes | Three each way, except at Kimball Bridge Road (two each way) and westbound at State Bridge Way (two). GDOT's build design keeps those as they are. |
| Spot widening | Four lanes, plus a third through lane at North Point Parkway only: about 450 m of the westbound approach and 300 m eastbound past the signal. GDOT did not study this design. |

**Traffic.** [`demand.py`](../src/old_milton/demand.py) creates individual trips. At each signal a vehicle draws its movement from GDOT's turning shares, so expected volumes equal the diagrams. A 15-minute warm-up comes before the design hour, and the run continues until the road is empty. The same seed gives identical trips on every design.

**Drivers.** Default SUMO drivers do not match GDOT's saturation flows. [`scripts/calibrate_saturation.py`](../scripts/calibrate_saturation.py) sets the following headway to 1.4 s, which gives 1,760 vehicles per hour per through lane against GDOT's 1,749. It also relaxes SUMO's cornering limit, which otherwise cuts left-turn capacity by about a fifth.

**Signals.** Every design gets the same treatment, so a design never loses because its signals were timed badly.

1. For cycle lengths from 100 to 220 seconds, choose the splits that minimize HCM delay by exhaustive search ([`timing.py`](../src/old_milton/timing.py)).
2. Choose offsets with a TRANSYT-style platoon model ([`coordination.py`](../src/old_milton/coordination.py)).
3. Pick the cycle length with the least simulated delay on two tuning seeds.
4. Report results on different seeds.

Pedestrian crossing times are not enforced. That favors short cycles, which six lanes use more.

## 4. Money

[`economics.py`](../src/old_milton/economics.py) places each of the 24 hours counted at GDOT station 121-0312 on 1–2 April 2025 onto the simulated delay-against-demand curve. It values the time at USDOT's $21.80 per person-hour, 1.34 people per vehicle, 250 weekdays a year and a 7% real discount rate over 20 years, with traffic growing 0.5% a year as GDOT forecasts. The ranges sample those inputs together with the simulation noise.

Two volume cases are reported because GDOT's afternoon forecast and its own counts disagree. "Forecast" scales the afternoon so that its peak equals GDOT's 2027 design hour. "Counted" uses the counts directly, which scales every afternoon movement up by the ratio seen at one station.

## 5. Limits

- The simulation is calibrated to GDOT's volumes, geometry and saturation flows. It has not been checked against measured travel times or queues, because none are public.
- One count station and two weekdays stand in for the corridor.
- Trips do not change route, time or mode when delay changes. GDOT expects about 7% more traffic on the widened road; that case is reported separately.
- The model ends at North Point Parkway, so queues from the GA 400 ramps are not represented.
- Crashes, emissions, construction delay, maintenance and the value of the trees are outside the calculation.
- Vehicles stuck for five minutes are moved along by SUMO. That is rare except in the heaviest four-lane cases, where it understates delay.

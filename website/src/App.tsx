import DemandCurve from './DemandCurve.tsx';
import Playback from './Playback.tsx';
import SignalBars from './SignalBars.tsx';
import SignalBench from './SignalBench.tsx';
import summary from './data/summary.json';

const REPO = 'https://github.com/nikhilkapalavai/old-milton-parkway-ie-study';
const GDOT = 'https://www.dot.ga.gov/applications/geopi/Pages/Dashboard.aspx?ProjectId=0017187';
const s = (value: number) => `${Math.round(value)} s`;
const pct = (value: number) => `${Math.round(value * 100)}%`;
const millions = (value: number) => `$${Math.round(value / 1e6)}M`;

const find = (year: number, period: string) => summary.main.find((r) => r.year === year && r.period === period)!;
const am27 = find(2027, 'AM');
const pm27 = find(2027, 'PM');
const am47 = find(2047, 'AM');
const { economics, gdot, validation, replication, progression } = summary;
const cut = (r: typeof am27) => 1 - r.six_lane_same_demand.delay_per_vehicle.mean / r.four_lane.delay_per_vehicle.mean;

export default function App() {
  return (
    <main>
      <header>
        <h1>Did Old Milton Parkway need six lanes?</h1>
        <div className="prose">
          <p className="lede">
            Georgia is widening two miles of Old Milton Parkway in Alpharetta from four lanes to six, and the median
            trees came down to make room. This project rebuilds the road in a traffic simulation, using the
            state’s own engineering data, to see whether better signals on four lanes could have done the job.
          </p>
          <p className="lede">
            <b>They could not.</b> With the signals optimized the same way on both roads, six lanes cut the average
            morning delay by {pct(cut(am27))}. In the afternoon the two are close at the volumes the state planned
            for, but not at the volumes it has since counted.
          </p>
          <p className="byline">Nikhil Kapalavai <a href={REPO}>Code and data</a><a href={`${REPO}/blob/main/docs/methods.md`}>Methods</a></p>
        </div>
      </header>

      <Playback />
      <p className="caption">
        Recorded from the simulation at five times real speed, with GDOT’s 2027 volumes and the same cars on both
        roads. The strip under each road shows the whole corridor. Click it to move to another signal.
      </p>

      <dl className="figures">
        <div><dd>{s(am27.four_lane.delay_per_vehicle.mean)} → {s(am27.six_lane_same_demand.delay_per_vehicle.mean)}</dd><dt>Average delay per vehicle in the 2027 morning design hour, four lanes to six</dt></div>
        <div><dd>{s(pm27.four_lane.delay_per_vehicle.mean)} → {s(pm27.six_lane_same_demand.delay_per_vehicle.mean)}</dd><dt>The same in the afternoon</dt></div>
        <div><dd>{pct(am27.spot_share)}</dd><dt>Share of the morning gain from adding lanes at North Point Parkway alone</dt></div>
        <div><dd>{summary.simulations.toLocaleString()}</dd><dt>Simulated design hours behind these results</dt></div>
      </dl>

      <section>
        <div className="prose">
          <h2>Four lanes run out of room first</h2>
          <p>
            Each point is the average of five simulated hours, with signals retimed for that road and that level of
            traffic. In the morning, four lanes cope until demand nears GDOT’s 2027 forecast, and then delay climbs
            steeply. The state’s counter on this road already recorded {pct(Math.max(...economics.hourly_scale.slice(0, 12)))} of
            that forecast in April 2025.
          </p>
          <p>
            Cross streets gain too. Four lanes need a {am27.four_lane.cycle}-second signal cycle to carry the morning
            traffic. Six manage with {am27.six_lane_same_demand.cycle}, and cross-street delay falls
            from {s(am27.four_lane.side)} to {s(am27.six_lane_same_demand.side)}. Widening only the approaches to North Point Parkway, the busiest signal, barely helps.
          </p>
          <p>
            The afternoon looks easy at forecast volumes. But the forecast is low: in April 2025
            the busiest afternoon hour carried {pct(economics.peak_pm_scale)} of the volume GDOT planned for in 2027,
            and {economics.hours_above_pm_forecast} hours of the day were above it.
          </p>
        </div>
        <DemandCurve />
      </section>

      <section>
        <div className="prose">
          <h2>The two ends of the road keep their queues</h2>
          <p>
            These are GDOT’s own results, read from the scanned reports in its planning document. Widening clears the
            middle of the corridor in 2047. It does little at North Point Parkway and Kimball Bridge Road, which held{' '}
            {pct(gdot.totals['2027_AM'].end_signal_share)} of the delay in the 2027 morning. At Kimball Bridge the design adds no through lane at all.
          </p>
        </div>
        <SignalBars />
        <p className="caption">
          GDOT’s totals show a smaller gain than this simulation does: {pct(1 - gdot.totals['2027_AM'].build_hours / gdot.totals['2027_AM'].no_build_hours)} in
          the 2027 morning. Its method studies each signal alone and assumes {pct(progression.AM.assumed)} of
          through traffic arrives on green. In this simulation of the same signal plan, {pct(progression.AM.simulated)} gets
          through with under 10 seconds of delay. Its widened road also carries about 7% more traffic.
        </p>
      </section>

      <section>
        <div className="prose">
          <h2>Time a signal yourself</h2>
          <p>
            Every second of green for Old Milton Parkway is a second of red for the cross street. This uses the same
            delay equations as GDOT’s analysis, with 2047 volumes. Longer cycles waste less time switching, but everyone who stops waits longer.
          </p>
        </div>
        <SignalBench />
      </section>

      <section className="prose">
        <h2>Was it worth the money, and the trees?</h2>
        <p>
          At GDOT’s forecast volumes, the time saved over 20 years is worth about {millions(economics.forecast.present_value)}{' '}
          ({millions(economics.forecast.low)} to {millions(economics.forecast.high)}). The project was estimated at{' '}
          {millions(economics.project_cost)} in 2021. At the volumes counted in 2025, the time is worth
          about {millions(economics.counted.present_value)} ({millions(economics.counted.low)} to {millions(economics.counted.high)}).
          The second figure stretches one counting station across the whole road, so its direction is more reliable than its size.
        </p>
        <p>
          Neither figure includes crashes, construction delays or the trees. No tree inventory turned up in GDOT’s
          documents, so the canopy has no price here.
        </p>
      </section>

      <section className="prose">
        <h2>How far to trust this</h2>
        <ul>
          <li>The delay model reproduces {replication.lane_groups} delays that GDOT published. The median difference is {replication.median_error.toFixed(2)} seconds.</li>
          <li>All {validation.movements} simulated turning movements match GDOT’s volumes within the usual engineering tolerance (GEH below 5).</li>
          <li>Simulated westbound flow with 2020 volumes is {validation.westbound_throughput.simulated.toLocaleString()} vehicles an hour. The counter recorded {validation.westbound_throughput.observed_2025.toLocaleString()} in 2025.</li>
          <li>Six lanes stay ahead in every test with different merge lengths, turn bays and driver behavior. By 2047 the four-lane average is {s(am47.four_lane.delay_per_vehicle.mean)} against {s(am47.six_lane_same_demand.delay_per_vehicle.mean)}.</li>
          <li>No travel times have been published for this road, so the simulated delays themselves are unchecked.</li>
          <li>An earlier version of this study found that four retimed lanes came close to six. <a href={`${REPO}/blob/main/docs/corrections.md`}>It was wrong, and here is why.</a></li>
        </ul>
      </section>

      <footer>
        Traffic data from <a href={GDOT}>GDOT project 0017187</a>. Road layout © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>.
        This is a student project, not an official engineering study. Prepared with AI assistance.
      </footer>
    </main>
  );
}

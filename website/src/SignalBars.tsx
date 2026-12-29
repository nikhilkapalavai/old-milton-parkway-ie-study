import { useState } from 'react';
import summary from './data/summary.json';
import { Key, PERIODS, Segmented, type Period } from './ui.tsx';

type Year = '2027' | '2047';
const YEARS = [['2027', '2027'], ['2047', '2047']] as const;

/** GDOT's own Synchro results, by signal, before and after widening. */
export default function SignalBars() {
  const [year, setYear] = useState<Year>('2047');
  const [period, setPeriod] = useState<Period>('AM');
  const pick = (kind: string) => summary.gdot.signals.filter((r) => r.condition === `${year}_${kind}` && r.period === period);
  const before = pick('no_build');
  const after = pick('build');
  const top = Math.max(...summary.gdot.signals.map((r) => r.delay_hours ?? 0));
  const bar = (value: number | null | undefined, design: string) => value == null
    ? <div className="missing">Not in GDOT’s package</div>
    : <div className="bar"><i className={design} style={{ width: `${(value / top) * 82}%` }} /><span>{value.toFixed(0)}</span></div>;
  return (
    <div className="chart">
      <div className="controls">
        <Segmented label="Year" value={year} options={YEARS} onChange={setYear} />
        <Segmented label="Time of day" value={period} options={PERIODS} onChange={setPeriod} />
        <span className="keys"><Key kind="four_lane">Four lanes</Key><Key kind="six_lane">Six lanes</Key></span>
      </div>
      <p className="axis-title">Vehicle-hours of delay in the design hour</p>
      <div className="bars">
        {before.map((r) => (
          <div className="row" key={r.signal}>
            <span className="name">{r.name}</span>
            <div>{bar(r.delay_hours, 'four_lane')}{bar(after.find((a) => a.signal === r.signal)?.delay_hours, 'six_lane')}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

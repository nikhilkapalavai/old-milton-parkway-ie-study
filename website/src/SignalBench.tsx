import { useMemo, useState } from 'react';
import bench from './data/bench.json';
import { benchPoint, type BenchPoint, type SignalInput } from './hcm.ts';
import { Key, PERIODS, Segmented, useWidth, type Period } from './ui.tsx';

const M = { top: 30, right: 16, bottom: 44, left: 46 };
const LINES = [['all', 'Everyone'], ['main', 'Old Milton Pkwy'], ['side', 'Cross street']] as const;
const DESIGNS = [['four_lane', 'Four lanes'], ['six_lane', 'Six lanes']] as const;

export default function SignalBench() {
  const [box, width] = useWidth<HTMLDivElement>();
  const [id, setId] = useState('north_point');
  const [period, setPeriod] = useState<Period>('AM');
  const [design, setDesign] = useState<'four_lane' | 'six_lane'>('four_lane');
  const [cycle, setCycle] = useState(160);
  const [chosen, setChosen] = useState<number | null>(null);
  const signal = bench.signals.find((s) => s.id === id)!;
  const curve = useMemo(() => {
    const volumes = (signal.volumes as Record<string, Record<string, number>>)[`2047_no_build_${period}`];
    const input = { lanes: signal.lanes[design], volumes } as SignalInput;
    const out: (BenchPoint & { green: number })[] = [];
    for (let main = 26; main <= cycle - 14; main++) {
      const p = benchPoint(input, cycle, main, signal.permittedLeft, signal.splitPhased);
      if (p) out.push({ ...p, green: main });
    }
    return out;
  }, [signal, design, cycle, period]);
  const best = curve.reduce((b, p) => (p.all < b.all ? p : b), curve[0]);
  const at = curve.reduce((b, p) => (Math.abs(p.green - (chosen ?? best.green)) < Math.abs(b.green - (chosen ?? best.green)) ? p : b), curve[0]);
  const height = 300;
  const cap = 240;
  const low = curve[0].green;
  const high = curve[curve.length - 1].green;
  const x = (v: number) => M.left + ((v - low) / Math.max(1, high - low)) * (width - M.left - M.right);
  const y = (v: number) => height - M.bottom - (Math.min(v, cap) / cap) * (height - M.top - M.bottom);
  const path = (key: keyof BenchPoint) => {
    let d = '';
    curve.forEach((p, i) => { if (p[key] <= cap) d += `${i && curve[i - 1][key] <= cap ? 'L' : 'M'}${x(p.green)},${y(p[key])}`; });
    return d;
  };
  const reset = () => setChosen(null);
  return (
    <div className="chart">
      <div className="controls">
        <label className="select"><span>Signal</span>
          <select value={id} onChange={(e) => { setId(e.target.value); reset(); }}>
            {bench.signals.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select></label>
        <Segmented label="Time of day" value={period} options={PERIODS} onChange={(p) => { setPeriod(p); reset(); }} />
        <Segmented label="Road design" value={design} options={DESIGNS} onChange={setDesign} />
      </div>
      <div className="sliders">
        <label><span>Cycle length <b>{cycle} s</b></span>
          <input type="range" min={90} max={200} step={10} value={cycle} onChange={(e) => { setCycle(Number(e.target.value)); reset(); }} /></label>
        <label><span>Time for Old Milton Pkwy <b>{at.green} s</b></span>
          <input type="range" min={low} max={high} value={at.green} onChange={(e) => setChosen(Number(e.target.value))} /></label>
        <button type="button" className="plain" onClick={reset} disabled={at.green === best.green}>Use the best split</button>
      </div>
      <dl className="readout" aria-live="polite">
        {LINES.map(([key, label]) => <div key={key}><dt><i className={`swatch line ${key}`} />{label}</dt><dd>{Math.round(at[key])} s</dd></div>)}
        <div><dt>Best possible, everyone</dt><dd>{Math.round(best.all)} s</dd></div>
      </dl>
      <div ref={box} className="plot">
        {width > 0 && (
          <svg width={width} height={height} role="img" aria-label="Average delay for each way of splitting the cycle. The readout above gives the values at the selected split.">
            <text className="axis" x={0} y={14}>Average delay per vehicle, seconds</text>
            {[0, 60, 120, 180, 240].map((t) => (
              <g key={t}><line className="grid" x1={M.left} x2={width - M.right} y1={y(t)} y2={y(t)} />
                <text className="axis" x={M.left - 8} y={y(t) + 4} textAnchor="end">{t}</text></g>
            ))}
            {[low, Math.round((low + high) / 2), high].map((t, i) => (
              <text key={i} className="axis" x={x(t)} y={height - M.bottom + 18} textAnchor={i === 0 ? 'start' : i === 2 ? 'end' : 'middle'}>{t} s</text>
            ))}
            <text className="axis" x={M.left} y={height - 6}>Seconds of each cycle given to Old Milton Pkwy</text>
            {LINES.map(([key]) => <path key={key} className={`series ${key}`} d={path(key)} />)}
            <line className="crosshair" x1={x(at.green)} x2={x(at.green)} y1={M.top - 6} y2={height - M.bottom} />
            {LINES.map(([key]) => at[key] <= cap && <circle key={key} className={`dot ${key}`} cx={x(at.green)} cy={y(at[key])} r={5} />)}
          </svg>
        )}
      </div>
      <p className="keys">{LINES.map(([key, label]) => <Key key={key} kind={`line ${key}`}>{label}</Key>)}</p>
    </div>
  );
}

import { useState } from 'react';
import summary from './data/summary.json';
import { DESIGN_LABEL, Key, PERIODS, Segmented, useWidth, type Design, type Period } from './ui.tsx';

const DESIGNS: Design[] = ['four_lane', 'spot_widening', 'six_lane'];
const M = { top: 34, right: 112, bottom: 46, left: 46 };

export default function DemandCurve() {
  const [box, width] = useWidth<HTMLDivElement>();
  const [period, setPeriod] = useState<Period>('AM');
  const [hover, setHover] = useState<number | null>(null);
  const rows = summary.sweep.filter((r) => r.period === period);
  const scales = summary.economics.hourly_scale;
  const counted = Math.max(...(period === 'AM' ? scales.slice(0, 12) : scales.slice(12)));
  const right = width < 560 ? 22 : M.right;
  const height = width < 560 ? 300 : 360;
  const top = Math.ceil(Math.max(...summary.sweep.flatMap((r) => DESIGNS.map((d) => r[d].high))) / 100) * 100;
  const x0 = rows[0].scale;
  const x1 = rows[rows.length - 1].scale;
  const x = (v: number) => M.left + ((v - x0) / (x1 - x0)) * (width - M.left - right);
  const y = (v: number) => height - M.bottom - (Math.max(0, v) / top) * (height - M.top - M.bottom);
  const labelRight = x(counted) < 210; // no room on the left of the marker on phones
  const line = (d: Design) => rows.map((r, i) => `${i ? 'L' : 'M'}${x(r.scale)},${y(r[d].mean)}`).join('');
  const band = (d: Design) =>
    `${rows.map((r, i) => `${i ? 'L' : 'M'}${x(r.scale)},${y(r[d].high)}`).join('')}${[...rows].reverse().map((r) => `L${x(r.scale)},${y(r[d].low)}`).join('')}Z`;
  const step = top > 400 ? 200 : 100;
  const ticks = Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => i * step);
  const active = hover === null ? null : rows[hover];
  const move = (clientX: number, target: Element) => {
    const at = clientX - target.getBoundingClientRect().left;
    setHover(rows.reduce((b, r, i) => (Math.abs(x(r.scale) - at) < Math.abs(x(rows[b].scale) - at) ? i : b), 0));
  };
  return (
    <div className="chart">
      <div className="controls">
        <Segmented label="Time of day" value={period} options={PERIODS} onChange={setPeriod} />
        <span className="keys">{DESIGNS.map((d) => <Key key={d} kind={`line ${d}`}>{DESIGN_LABEL[d]}</Key>)}</span>
      </div>
      <div ref={box} className="plot">
        {width > 0 && (
          <svg width={width} height={height} role="img" tabIndex={0}
            aria-label={`Average delay by demand level, ${period === 'AM' ? 'morning' : 'afternoon'}. Values are in the table below.`}
            onPointerMove={(e) => move(e.clientX, e.currentTarget)} onPointerLeave={() => setHover(null)} onBlur={() => setHover(null)}
            onKeyDown={(e) => {
              if (e.key === 'ArrowRight') setHover((h) => Math.min(rows.length - 1, (h ?? -1) + 1));
              if (e.key === 'ArrowLeft') setHover((h) => Math.max(0, (h ?? rows.length) - 1));
            }}>
            <text className="axis" x={0} y={14}>Average delay per vehicle, seconds</text>
            {ticks.map((t) => (
              <g key={t}><line className="grid" x1={M.left} x2={width - right} y1={y(t)} y2={y(t)} />
                <text className="axis" x={M.left - 8} y={y(t) + 4} textAnchor="end">{t}</text></g>
            ))}
            {rows.map((r) => <text key={r.scale} className="axis" x={x(r.scale)} y={height - M.bottom + 20} textAnchor="middle">{Math.round(r.scale * 100)}%</text>)}
            <text className="axis" x={M.left} y={height - 6}>Demand, as a share of GDOT’s 2027 forecast</text>
            <line className="reference" x1={x(counted)} x2={x(counted)} y1={M.top - 16} y2={height - M.bottom} />
            <text className="axis strong" x={x(counted) + (labelRight ? 6 : -6)} y={M.top - 6} textAnchor={labelRight ? 'start' : 'end'}>Counted, April 2025: {Math.round(counted * 100)}%</text>
            {DESIGNS.map((d) => <path key={d} className={`band ${d}`} d={band(d)} />)}
            {DESIGNS.map((d) => <path key={d} className={`series ${d}`} d={line(d)} />)}
            {width >= 560 && DESIGNS.map((d) => (
              <text key={d} className="label" x={x(x1) + 10} y={y(rows[rows.length - 1][d].mean) + 4}>{DESIGN_LABEL[d]}</text>
            ))}
            {active && <line className="crosshair" x1={x(active.scale)} x2={x(active.scale)} y1={M.top} y2={height - M.bottom} />}
            {active && DESIGNS.map((d) => <circle key={d} className={`dot ${d}`} cx={x(active.scale)} cy={y(active[d].mean)} r={5} />)}
          </svg>
        )}
        {active && (
          <div className="tooltip" style={{ left: Math.min(Math.max(x(active.scale) + 12, 0), width - 190), top: 40 }}>
            <span>{Math.round(active.scale * 100)}% of forecast</span>
            {DESIGNS.map((d) => <div key={d}><i className={`swatch line ${d}`} /><b>{Math.round(active[d].mean)} s</b> {DESIGN_LABEL[d]}</div>)}
          </div>
        )}
      </div>
      <details>
        <summary>Show the numbers</summary>
        <div className="table-wrap"><table>
          <thead><tr><th>Demand</th>{DESIGNS.map((d) => [<th key={d}>{DESIGN_LABEL[d]} (s)</th>, <th key={`${d}r`}>95% range</th>])}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.scale}><td>{Math.round(r.scale * 100)}%</td>
              {DESIGNS.map((d) => [<td key={d}>{r[d].mean.toFixed(0)}</td>, <td key={`${d}r`}>{r[d].low.toFixed(0)}–{r[d].high.toFixed(0)}</td>])}</tr>
          ))}</tbody>
        </table></div>
      </details>
    </div>
  );
}

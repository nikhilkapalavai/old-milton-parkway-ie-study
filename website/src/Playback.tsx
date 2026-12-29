import { useEffect, useRef, useState } from 'react';
import { DESIGN_LABEL, Key, PERIODS, Segmented, useWidth, type Design, type Period } from './ui.tsx';

type Meta = { step: number; counts: number[]; lights: string[]; trucks: number[]; signals: { name: string; x: number }[] };
type Track = Meta & { data: Int16Array; offsets: number[]; slots: number; truckSet: Set<number> };
type Road = { lanes: [number, number][][]; junctions: [number, number][][] };
const DESIGNS: Design[] = ['four_lane', 'six_lane'];
const WEST = -700;
const EAST = 3821;
const BASE = import.meta.env.BASE_URL;

async function loadTrack(design: Design, period: Period): Promise<Track> {
  const name = `${BASE}playback/${design}-${period.toLowerCase()}`;
  const [meta, buffer] = await Promise.all([
    fetch(`${name}.json`).then((r) => r.json() as Promise<Meta>),
    fetch(`${name}.bin`).then((r) => r.arrayBuffer()),
  ]);
  const data = new Int16Array(buffer);
  const offsets = [0];
  for (const c of meta.counts) offsets.push(offsets[offsets.length - 1] + c);
  let slots = 0;
  for (let i = 0; i < data.length; i += 3) slots = Math.max(slots, data[i] + 1);
  return { ...meta, data, offsets, slots, truckSet: new Set(meta.trucks) };
}

/** Positions of every vehicle at a fractional frame, with heading and whether it is standing still. */
function sample(track: Track, time: number, headings: Float32Array) {
  const frame = Math.min(Math.floor(time), track.counts.length - 2);
  const mix = time - frame;
  const next = new Map<number, number>();
  for (let i = track.offsets[frame + 1]; i < track.offsets[frame + 2]; i++) next.set(track.data[i * 3], i * 3);
  const cars: { slot: number; x: number; y: number; angle: number; stopped: boolean }[] = [];
  for (let i = track.offsets[frame]; i < track.offsets[frame + 1]; i++) {
    const at = i * 3;
    const slot = track.data[at];
    const x = track.data[at + 1] / 2;
    const y = track.data[at + 2] / 2;
    const to = next.get(slot);
    const dx = to === undefined ? 0 : track.data[to + 1] / 2 - x;
    const dy = to === undefined ? 0 : track.data[to + 2] / 2 - y;
    const moved = Math.hypot(dx, dy);
    if (moved > 1) headings[slot] = Math.atan2(dy, dx);
    else if (Number.isNaN(headings[slot]))
      headings[slot] = Math.abs(y) > 40 ? (y > 0 ? -Math.PI / 2 : Math.PI / 2) : y > 0 ? Math.PI : 0;
    cars.push({ slot, x: x + dx * mix, y: y + dy * mix, angle: headings[slot], stopped: to !== undefined && moved < 2 });
  }
  return { cars, frame };
}

export default function Playback() {
  const [box, width] = useWidth<HTMLDivElement>();
  const [period, setPeriod] = useState<Period>('AM');
  const [focus, setFocus] = useState(0);
  const [playing, setPlaying] = useState(() => !window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [tracks, setTracks] = useState<Record<Design, Track> | null>(null);
  const [roads, setRoads] = useState<Record<Design, Road> | null>(null);
  const [failed, setFailed] = useState(false);
  const canvases = useRef<Partial<Record<Design, HTMLCanvasElement | null>>>({});
  const counters = useRef<Partial<Record<Design, HTMLElement | null>>>({});
  const time = useRef(0);
  const center = useRef(0);

  useEffect(() => {
    fetch(`${BASE}playback/roads.json`).then((r) => r.json()).then(setRoads).catch(() => setFailed(true));
  }, []);
  useEffect(() => {
    let current = true;
    Promise.all(DESIGNS.map((d) => loadTrack(d, period)))
      .then(([four_lane, six_lane]) => {
        if (!current) return;
        time.current = 0;
        setTracks({ four_lane, six_lane });
      })
      .catch(() => current && setFailed(true));
    return () => { current = false; };
  }, [period]);

  useEffect(() => {
    if (!tracks || !roads || !width) return;
    const signals = tracks.four_lane.signals;
    const headings = { four_lane: new Float32Array(tracks.four_lane.slots).fill(NaN),
                       six_lane: new Float32Array(tracks.six_lane.slots).fill(NaN) };
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const view = Math.max(150, Math.min(330, width / 3.1)); // meters shown across the close-up
    const scale = width / view;
    const closeUp = Math.round(Math.min(260, 74 * scale));
    const strip = 40;
    const height = closeUp + strip;
    for (const d of DESIGNS) {
      const c = canvases.current[d];
      if (!c) continue;
      c.width = width * ratio; c.height = height * ratio; c.style.height = `${height}px`;
    }
    let raf = 0;
    let last = performance.now();
    const target = signals[focus].x;

    const draw = (design: Design) => {
      const canvas = canvases.current[design];
      const g = canvas?.getContext('2d');
      if (!g) return;
      const track = tracks[design];
      const road = roads[design];
      const { cars, frame } = sample(track, time.current, headings[design]);
      const left = center.current - view / 2;
      const px = (x: number) => (x - left) * scale;
      const py = (y: number) => closeUp / 2 - y * scale;
      g.setTransform(ratio, 0, 0, ratio, 0, 0);
      g.fillStyle = '#5f7f5a';
      g.fillRect(0, 0, width, closeUp);
      g.lineCap = 'butt';
      g.strokeStyle = '#3a3f44';
      g.lineWidth = 3.3 * scale;
      const trace = (points: [number, number][]) => {
        g.beginPath();
        points.forEach(([x, y], i) => (i ? g.lineTo(px(x), py(y)) : g.moveTo(px(x), py(y))));
      };
      const visible = road.lanes.filter((l) => l.some(([x]) => x > left - 400 && x < left + view + 400));
      for (const lane of visible) { trace(lane); g.stroke(); }
      g.fillStyle = '#3a3f44';
      for (const j of road.junctions) { trace(j); g.closePath(); g.fill(); }
      g.strokeStyle = 'rgba(255,255,255,.2)';
      g.lineWidth = 1;
      g.setLineDash([6, 9]);
      for (const lane of visible) { trace(lane); g.stroke(); }
      g.setLineDash([]);

      signals.forEach((s, j) => {
        if (s.x < left - 60 || s.x > left + view + 60) return;
        const shape = road.junctions.find((p) => p.some(([x, y]) => Math.abs(x - s.x) < 4 || (Math.abs(x - s.x) < 30 && Math.abs(y) < 30)));
        if (!shape) return;
        const xs = shape.map((p) => p[0]); const ys = shape.map((p) => p[1]);
        const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
        const bars: [number, number, number, number][] = [[x0, 0, x0, y0], [x1, 0, x1, y1], [s.x, y0, x1, y0], [x0, y1, s.x, y1]];
        bars.forEach(([ax, ay, bx, by], a) => {
          const light = track.lights[frame][j * 4 + a];
          g.strokeStyle = light === 'g' ? '#35d07f' : light === 'y' ? '#ffd23f' : '#ff5a4f';
          g.lineWidth = Math.max(2, 1.1 * scale);
          g.beginPath(); g.moveTo(px(ax), py(ay)); g.lineTo(px(bx), py(by)); g.stroke();
        });
      });

      let stopped = 0;
      for (const car of cars) {
        if (car.stopped) stopped++;
        if (car.x < left - 15 || car.x > left + view + 15) continue;
        const long = (track.truckSet.has(car.slot) ? 10 : 4.8) * scale;
        const wide = Math.max(2, 1.9 * scale);
        g.save();
        g.translate(px(car.x), py(car.y));
        g.rotate(-car.angle);
        g.fillStyle = car.stopped ? '#ffb224' : '#f4f6f7';
        g.beginPath(); g.roundRect(-long, -wide / 2, long, wide, Math.min(3, wide / 3)); g.fill();
        g.restore();
      }

      // Whole-corridor strip: westbound above the line, eastbound below.
      const sx = (x: number) => ((x - WEST) / (EAST - WEST)) * width;
      g.fillStyle = '#22272b';
      g.fillRect(0, closeUp, width, strip);
      g.fillStyle = 'rgba(255,255,255,.13)';
      g.fillRect(sx(left), closeUp, Math.max(6, sx(left + view) - sx(left)), strip);
      for (const car of cars) {
        if (Math.abs(car.y) > 26) continue;
        g.fillStyle = car.stopped ? '#ffb224' : 'rgba(244,246,247,.75)';
        g.fillRect(sx(car.x) - 0.75, closeUp + (car.y > 0 ? 9 : 23) + (Math.abs(car.y) % 4), 1.6, 5);
      }
      g.fillStyle = 'rgba(255,255,255,.55)';
      for (const s of signals) g.fillRect(sx(s.x) - 0.5, closeUp + 3, 1, strip - 6);
      const counter = counters.current[design];
      if (counter) counter.textContent = String(stopped);
    };

    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const frames = tracks.four_lane.counts.length - 1;
      if (playing) time.current = (time.current + (dt * 5) / tracks.four_lane.step) % frames;
      center.current += (target - center.current) * Math.min(1, dt * 5);
      DESIGNS.forEach(draw);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [tracks, roads, width, focus, playing]);

  const signals = tracks?.four_lane.signals ?? [];
  const jump = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const r = event.currentTarget.getBoundingClientRect();
    const x = WEST + ((event.clientX - r.left) / r.width) * (EAST - WEST);
    if (event.clientY - r.top < r.height - 40 || !signals.length) return;
    setFocus(signals.reduce((best, s, i) => (Math.abs(s.x - x) < Math.abs(signals[best].x - x) ? i : best), 0));
  };
  return (
    <section className="playback" aria-label="Simulated traffic on both roads">
      <div className="controls">
        <Segmented label="Time of day" value={period} options={PERIODS} onChange={setPeriod} />
        <label className="select">
          <span>Signal</span>
          <select value={focus} onChange={(e) => setFocus(Number(e.target.value))}>
            {signals.map((s, i) => <option key={s.name} value={i}>{s.name}</option>)}
          </select>
        </label>
        <button type="button" className="plain" onClick={() => setPlaying((p) => !p)}>{playing ? 'Pause' : 'Play'}</button>
        <span className="keys"><Key kind="moving">Moving</Key><Key kind="stopped">Stopped</Key></span>
      </div>
      <div ref={box}>
        {DESIGNS.map((d) => (
          <figure key={d} className="view">
            <figcaption><b>{DESIGN_LABEL[d]}</b><span><b ref={(el) => { counters.current[d] = el; }}>–</b> vehicles stopped</span></figcaption>
            <canvas ref={(el) => { canvases.current[d] = el; }} onClick={jump}
              aria-label={`${DESIGN_LABEL[d]}: animated vehicles near ${signals[focus]?.name ?? 'the corridor'}`} role="img" />
          </figure>
        ))}
      </div>
      {failed && <p className="notice">The recorded traffic could not be loaded. Reload the page to try again.</p>}
    </section>
  );
}

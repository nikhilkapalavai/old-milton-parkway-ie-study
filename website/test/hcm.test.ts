import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { benchPoint, controlDelay, type SignalInput } from '../src/hcm.ts';

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const bench = read('../src/data/bench.json');
const fixture = read('./fixture.json');

test('matches the Python model at every exported plan', () => {
  assert.equal(fixture.length, 56);
  for (const f of fixture) {
    const s = bench.signals.find((x: { id: string }) => x.id === f.signal);
    const input: SignalInput = { lanes: s.lanes[f.design], volumes: s.volumes[f.scenario] };
    const point = benchPoint(input, f.cycle, f.main, s.permittedLeft, s.splitPhased);
    assert.ok(point, `${f.signal} has no feasible plan`);
    assert.ok(Math.abs(point.all - f.delay) < 0.01, `${JSON.stringify(f)} vs ${point.all}`);
  }
});

test('more green means less delay', () => {
  let last = Infinity;
  for (let green = 20; green <= 100; green += 10) {
    const d = controlDelay(1500, 3498, green, 160);
    assert.ok(d < last);
    last = d;
  }
});

test('refuses splits that break minimum greens', () => {
  const s = bench.signals[0];
  const input: SignalInput = { lanes: s.lanes.four_lane, volumes: s.volumes['2027_no_build_AM'] };
  assert.equal(benchPoint(input, 160, 20, s.permittedLeft, s.splitPhased), null);
});

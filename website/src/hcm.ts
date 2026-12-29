// TypeScript port of src/old_milton/hcm.py and the split search in timing.py.
// test/hcm.test.ts checks it against values exported from Python.

export type Lanes = { left: number; shared_left_through: number; through: number; right: number };
export type Approach = 'EB' | 'WB' | 'NB' | 'SB';
export type SignalInput = { lanes: Record<Approach, Lanes>; volumes: Record<string, number> };
type Group = { flow: number; sat: number };
export type BenchPoint = { main: number; side: number; all: number };

const SATURATION: Record<string, number> = {
  left: 1753, dual_left: 1700, through_1: 1841, through_2: 1749, through_3: 1675, shared: 1600,
};
const CHANGE: Record<number, number> = { 1: 6.0, 2: 6.4, 3: 6.4, 4: 7.0, 5: 6.0, 6: 6.4, 7: 6.4, 8: 7.0 };
const MIN_GREEN: Record<number, number> = { 1: 6, 5: 6, 3: 6, 7: 6, 2: 20, 6: 20, 4: 8, 8: 8 };
const PHASES: [Approach, number, number][] = [['EB', 5, 2], ['WB', 1, 6], ['NB', 3, 8], ['SB', 7, 4]];
export const PEAK_HOUR_FACTOR = 0.93;

export function controlDelay(flow: number, sat: number, green: number, cycle: number, k = 0.5): number {
  const capacity = Math.max((sat * green) / cycle, 1e-6);
  const x = flow / capacity;
  const ratio = green / cycle;
  const uniform = (0.5 * cycle * (1 - ratio) ** 2) / (1 - Math.min(1, x) * ratio);
  const hours = 0.25;
  const incremental = 900 * hours * (x - 1 + Math.sqrt((x - 1) ** 2 + (8 * k * x) / (capacity * hours)));
  return uniform + incremental;
}

export function phaseGroups(input: SignalInput, cycle: number, permittedLeft: boolean, splitPhased: boolean) {
  const groups = new Map<number, Group>();
  for (const [approach, leftPhase, throughPhase] of PHASES) {
    const lane = input.lanes[approach];
    const v = (turn: string) => input.volumes[approach + turn] ?? 0;
    let left = v('L') + v('U');
    const through = v('T') + (lane.right ? 0 : v('R'));
    if (lane.shared_left_through) {
      groups.set(throughPhase, { flow: left + through, sat: SATURATION.shared });
      continue;
    }
    if (permittedLeft && (approach === 'EB' || approach === 'WB'))
      left = Math.max(0.3 * left, left - (2 * 3600) / cycle);
    if (lane.left) groups.set(leftPhase, { flow: left, sat: lane.left * SATURATION[lane.left === 2 ? 'dual_left' : 'left'] });
    if (lane.through) groups.set(throughPhase, { flow: through, sat: lane.through * SATURATION[`through_${lane.through}`] });
  }
  if (splitPhased) {
    for (const [left, through] of [[3, 8], [7, 4]]) {
      const l = groups.get(left);
      if (!l) continue;
      groups.delete(left);
      const t = groups.get(through) ?? { flow: 0, sat: 1 };
      if (l.flow / l.sat > t.flow / t.sat) groups.set(through, l);
    }
  }
  return groups;
}

/** Total delay (vehicle-seconds per hour) on one phase, or Infinity if its green is too short. */
function cost(groups: Map<number, Group>, phase: number, duration: number, cycle: number): number {
  const g = groups.get(phase);
  if (!g) return phase % 2 === 1 ? (duration === 0 ? 0 : Infinity) : 0;
  const green = duration - CHANGE[phase];
  if (green < MIN_GREEN[phase]) return Infinity;
  return g.flow * controlDelay(Math.max(g.flow, 1) / PEAK_HOUR_FACTOR, g.sat, green, cycle);
}

/** Best split of `total` seconds between a left-turn phase and the through phase after it. */
function ring(groups: Map<number, Group>, left: number, through: number, total: number, cycle: number): number {
  if (!groups.has(left)) return cost(groups, through, total, cycle);
  let best = Infinity;
  for (let d = 1; d <= total; d++)
    best = Math.min(best, cost(groups, left, d, cycle) + cost(groups, through, total - d, cycle));
  return best;
}

/** Average delay per vehicle when `main` of the `cycle` seconds go to SR 120, with lefts split optimally. */
export function benchPoint(
  input: SignalInput, cycle: number, main: number, permittedLeft: boolean, splitPhased: boolean,
): BenchPoint | null {
  const groups = phaseGroups(input, cycle, permittedLeft, splitPhased);
  const flow = (phases: number[]) => phases.reduce((s, p) => s + (groups.get(p)?.flow ?? 0), 0);
  const side = cycle - main;
  const mainCost = ring(groups, 1, 2, main, cycle) + ring(groups, 5, 6, main, cycle);
  let sideCost: number;
  if (splitPhased) {
    sideCost = Infinity;
    for (let a = 1; a < side; a++)
      sideCost = Math.min(sideCost, cost(groups, 4, a, cycle) + cost(groups, 8, side - a, cycle));
  } else sideCost = ring(groups, 3, 4, side, cycle) + ring(groups, 7, 8, side, cycle);
  if (!Number.isFinite(mainCost + sideCost)) return null;
  const mainFlow = flow([1, 2, 5, 6]);
  const sideFlow = flow([3, 4, 7, 8]);
  return { main: mainCost / mainFlow, side: sideCost / sideFlow, all: (mainCost + sideCost) / (mainFlow + sideFlow) };
}

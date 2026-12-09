import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { ChartLevels } from '../../api/models';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.5 -- the trade between its original stop (−1R) and last target.
 * Past either end the dot clamps and prints its value, so a gap through the
 * stop never reads −1R. On a phone it carries R the plot leaves out (D5).
 */
export interface RulerTick { r: number; pct: number; label: string; }
export interface RulerGeometry {
  ticks: RulerTick[];
  dot: { pct: number; r: number; overflow: 'low' | 'high' | null; label: string } | null;
}

const LO = -1;
const EPS = 1e-6;
/** Minimum distance between two centred tick labels, in % of the track. */
const LABEL_GAP_PCT = 9;
/** Next to a 0% or 100% label, which is anchored inwards and so reaches a full width in. */
const END_GAP_PCT = LABEL_GAP_PCT * 1.5;

const finite = (x: number | null): x is number => x !== null && Number.isFinite(x);
const round2 = (r: number) => Math.round(r * 100) / 100;

function dotFor(r: number, hi: number, pctOf: (r: number) => number): RulerGeometry['dot'] {
  if (r < LO - EPS) return { pct: 0, r, overflow: 'low', label: `◄ ${rLabel(r)}` };
  if (r > hi + EPS) return { pct: 100, r, overflow: 'high', label: `${rLabel(r)} ►` };
  return { pct: Math.min(100, Math.max(0, pctOf(r))), r, overflow: null, label: rLabel(r) };
}

export function rulerGeometry(b: RBasis, levels: ChartLevels, dotR: number | null): RulerGeometry | null {
  const targets = [levels.target1, levels.target2].filter(finite).map((p) => round2(rAt(p, b))).filter((r) => r > 0);
  if (!targets.length) return null;
  const hi = Math.max(...targets);
  const pctOf = (r: number) => ((r - LO) / (hi - LO)) * 100;
  const rs = [...new Set([LO, 0, ...targets])].sort((x, y) => x - y);
  const ticks = rs.map((r) => ({ r, pct: pctOf(r), label: rLabel(r) }));
  return { ticks, dot: finite(dotR) ? dotFor(dotR, hi, pctOf) : null };
}

/**
 * Ascending tick positions (0% first, 100% last) pushed apart to the right,
 * then pulled back from 100% only as far as each gap needs.
 */
function labelLefts(pcts: readonly number[]): number[] {
  const last = pcts.length - 1;
  const gapBefore = (i: number) => (i === 1 || i === last ? END_GAP_PCT : LABEL_GAP_PCT);
  const lefts = [...pcts];
  for (let i = 1; i <= last; i++) lefts[i] = Math.max(lefts[i], lefts[i - 1] + gapBefore(i));
  if (last >= 0) lefts[last] = Math.min(lefts[last], 100);
  for (let i = last - 1; i >= 0; i--) lefts[i] = Math.min(lefts[i], lefts[i + 1] - gapBefore(i + 1));
  return lefts;
}

@Component({
  selector: 'sb-r-ruler',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './r-ruler.component.scss',
  template: `
    @if (geometry(); as g) {
      <div class="track" role="img" [attr.aria-label]="ariaLabel()">
        @for (t of g.ticks; track t.r) { <span class="tick" [style.left.%]="t.pct"></span> }
        @if (g.dot; as d) { <span class="dot" [class.overflow]="d.overflow !== null" [class.at-start]="d.pct <= 0" [class.at-end]="d.pct >= 100" [style.left.%]="d.pct"></span> }
      </div>
      <div class="labels" aria-hidden="true">
        @for (t of g.ticks; track t.r; let i = $index) {
          <span class="label" [class.low]="lefts()[i] <= 0" [class.high]="lefts()[i] >= 100"
                [style.left.%]="lefts()[i]">{{ t.label }}</span>
        }
        @if (g.dot; as d) {
          <!-- Within 10% of an end the label is wider than the gap: anchored inwards, it cannot overhang. -->
          <span class="dot-label" [class.low]="d.pct <= 10" [class.high]="d.pct >= 90"
                [style.left.%]="d.pct">{{ d.label }}</span>
        }
      </div>
    }
  `,
})
export class RRuler {
  readonly geometry = input<RulerGeometry | null>(null);

  protected readonly lefts = computed(() => labelLefts(this.geometry()?.ticks.map((t) => t.pct) ?? []));
  protected readonly ariaLabel = computed(() => {
    const g = this.geometry();
    if (!g) return null;
    const span = `R progress from ${g.ticks[0].label} to ${g.ticks[g.ticks.length - 1].label}`;
    return g.dot ? `${span}, at ${rLabel(g.dot.r)}` : span;
  });
}

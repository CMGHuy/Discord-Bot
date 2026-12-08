import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { ChartLevels } from '../../api/models';
import { stackLabels } from './fill-markers';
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
/** Minimum distance between tick labels, in % of the track. */
const LABEL_GAP_PCT = 9;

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

/** Tick labels pushed apart, then shifted back inside the track. */
function labelLefts(pcts: readonly number[]): number[] {
  const stacked = stackLabels(pcts, LABEL_GAP_PCT);
  const over = Math.max(0, (stacked.at(-1) ?? 0) - 100);
  return stacked.map((p) => Math.max(0, p - over));
}

@Component({
  selector: 'sb-r-ruler',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './r-ruler.component.scss',
  template: `
    @if (geometry(); as g) {
      <div class="track" role="img" [attr.aria-label]="ariaLabel()">
        @for (t of g.ticks; track t.r) { <span class="tick" [style.left.%]="t.pct"></span> }
        @if (g.dot; as d) { <span class="dot" [class.overflow]="d.overflow !== null" [style.left.%]="d.pct"></span> }
      </div>
      <div class="labels" aria-hidden="true">
        @for (t of g.ticks; track t.r; let i = $index) {
          <span class="label" [class.low]="lefts()[i] <= 0" [class.high]="lefts()[i] >= 100"
                [style.left.%]="lefts()[i]">{{ t.label }}</span>
        }
        @if (g.dot; as d) {
          <span class="dot-label" [class.low]="d.pct <= 0" [class.high]="d.pct >= 100"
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

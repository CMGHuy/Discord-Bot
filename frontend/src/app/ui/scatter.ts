import { ChangeDetectionStrategy, Component, ElementRef, computed, input, viewChild } from '@angular/core';

import { chartWidth } from './chart/chart-width';
import { TICK_GAP_X, axisGutter, lineChartTicks, tickLabels } from './chart/svg-axis';

export interface ScatterPoint { x: number; y: number; label?: string; tone?: 'pos' | 'neg' | 'muted'; }

const FALLBACK_W = 320, H = 220, TOP = 22, BOTTOM = 38, RIGHT = 20;
const FILL = { pos: 'var(--pos)', neg: 'var(--neg)', muted: 'var(--text-muted)' } as const;

/** Two quantities per trade, both from 0, each axis ticked and named (v277 §3.3). */
@Component({
  selector: 'sb-scatter',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (points().length) {
      <div class="plot" #plot>
        <svg [attr.viewBox]="'0 0 ' + w() + ' ' + h" width="100%" [attr.height]="h" role="img"
             [attr.aria-label]="points().length + ' trades plotted: ' + yLabel() + ' against ' + xLabel()">
          <text class="unit" x="0" y="12">{{ yLabel() }}</text>
          <line class="axis" [attr.x1]="left()" [attr.x2]="left()" [attr.y1]="top" [attr.y2]="base" />
          <line class="axis" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="base" [attr.y2]="base" />
          @for (t of yTicks(); track t.value) {
            <text class="tick y" [attr.x]="left() - 6" [attr.y]="y(t.value) + 4" text-anchor="end">{{ t.label }}</text>
          }
          @for (t of xTicks(); track t.value) {
            <text class="tick x" [attr.x]="x(t.value)" [attr.y]="base + 16" text-anchor="middle">{{ t.label }}</text>
          }
          <text class="unit" [attr.x]="w() - right" [attr.y]="h - 4" text-anchor="end">{{ xLabel() }}</text>
          @for (p of points(); track $index) {
            <circle class="pt" [attr.cx]="x(p.x)" [attr.cy]="y(p.y)" r="4" [attr.fill]="fill[p.tone ?? 'muted']"><title>{{ p.label }}</title></circle>
          }
        </svg>
      </div>
    }
  `,
  styleUrl: './scatter.component.scss',
})
export class ScatterComponent {
  readonly points = input.required<readonly ScatterPoint[]>();
  readonly xLabel = input.required<string>();
  readonly yLabel = input.required<string>();
  protected readonly h = H;
  protected readonly top = TOP;
  protected readonly right = RIGHT;
  protected readonly base = H - BOTTOM;
  protected readonly fill = FILL;
  private readonly plot = viewChild<ElementRef<HTMLElement>>('plot');
  protected readonly w = chartWidth(() => this.plot()?.nativeElement, FALLBACK_W);
  private readonly xMax = computed(() => Math.max(1, ...this.points().map((p) => p.x)));
  private readonly yMax = computed(() => Math.max(1, ...this.points().map((p) => p.y)));
  protected readonly yTicks = computed(() => labelled(lineChartTicks(0, this.yMax())));
  protected readonly left = computed(() => axisGutter(this.yTicks().map((t) => t.label)));
  protected readonly xTicks = computed(() =>
    labelled(lineChartTicks(0, this.xMax(), Math.floor((this.w() - this.left() - RIGHT) / TICK_GAP_X))));
  protected x(v: number): number { return this.left() + (v / this.xMax()) * (this.w() - this.left() - RIGHT); }
  protected y(v: number): number { return TOP + (1 - v / this.yMax()) * (H - TOP - BOTTOM); }
}

function labelled(ticks: readonly number[]): { value: number; label: string }[] {
  const labels = tickLabels(ticks);
  return ticks.map((value, i) => ({ value, label: labels[i] }));
}

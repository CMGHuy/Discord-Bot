import { fixed } from './format';
import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, signal, viewChild } from '@angular/core';
import { ViewportService } from './breakpoints';
import { chartWidth } from './chart/chart-width';
import { TICK_GAP_X, lineChartTicks } from './chart/svg-axis';
import { ChartTooltip, HoverState, hoverPosition } from './chart-tooltip';
export interface WaterfallStep { label: string; value: number; n?: number; }
/* v179 §3.3: VALUE_W reserves room for a value label on each side of the
 * plot, so labels anchored past a bar's end stay inside the viewBox;
 * LABEL_CHARS caps a strategy name to what fits in LABEL_W at 11px.
 * W is only the first-paint width: the drawing then takes its host's own
 * width (chartWidth), so 11px text is drawn at 11px, never scaled down.
 * A row's hit rect is exactly its own band, so no neighbour takes its tap.
 * Below 1024px, and on a coarse pointer at any width, the pitch is HIT, the
 * touch target, over 44 on purpose: in a host under chartWidth's 240 floor
 * (237px at 640) the drawing scales down with it. From 1024px with a fine
 * pointer it is the compact ROW. */
const HIT = 48, W = 320, ROW = 22, LABEL_W = 96, PAD = 8, VALUE_W = 44, LABEL_CHARS = 14, AXIS_H = 22;
@Component({ selector: 'sb-waterfall', changeDetection: ChangeDetectionStrategy.OnPush, imports: [ChartTooltip], template: `<div class="host" #host><svg [attr.viewBox]="'0 0 ' + width() + ' ' + height()" [attr.height]="height()" width="100%" role="img" aria-label="Contribution waterfall"><line class="zero" [attr.x1]="x(0)" [attr.x2]="x(0)" y1="0" [attr.y2]="rowsHeight()" /><line class="zero" [attr.x1]="x(domain().min)" [attr.x2]="x(domain().max)" [attr.y1]="rowsHeight()" [attr.y2]="rowsHeight()" /><text class="unit" [attr.x]="labelW - 6" [attr.y]="rowsHeight() + 16" text-anchor="end">{{ unit() }}</text>@for (t of ticks(); track t) { <text class="tick" [attr.x]="x(t)" [attr.y]="rowsHeight() + 16" text-anchor="middle">{{ format()(t) }}</text> }@for (row of rows(); track row.label; let i = $index) { <text class="label" [attr.x]="labelW - 6" [attr.y]="i * rowH() + rowH() / 2 + 4" text-anchor="end">{{ short(row.label) }}<title>{{ row.label }}</title></text><rect class="bar" rx="4" [attr.data-tone]="row.tone" [attr.x]="row.x" [attr.y]="i * rowH() + rowH() / 2 - 6" [attr.width]="row.w" height="12"/><rect class="hit" [attr.x]="0" [attr.y]="i * rowH()" [attr.width]="width()" [attr.height]="rowH()" tabindex="0" (pointermove)="show($event,row,host)" (focus)="show($event,row,host)" (pointerleave)="hover.set(null)" (blur)="hover.set(null)"/><text class="value num" [attr.x]="row.tx" [attr.y]="i * rowH() + rowH() / 2 + 4" [attr.text-anchor]="row.anchor">{{ format()(row.value) }}</text> }</svg><sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth" /></div>`, styleUrl: './waterfall.component.scss' })
export class Waterfall {
  /** The words drawn on the axis. */
  readonly unit = input.required<string>();
  readonly steps = input.required<readonly WaterfallStep[]>(); readonly format = input<(v: number) => string>((v) => fixed(v, 2)); readonly totalLabel = input('Total'); private readonly hostRef = viewChild<ElementRef<HTMLElement>>('host'); protected readonly width = chartWidth(() => this.hostRef()?.nativeElement, W); private readonly viewport = inject(ViewportService); protected readonly rowH = computed(() => this.viewport.isNarrow() || !this.viewport.finePointer() ? HIT : ROW); protected readonly labelW = LABEL_W; protected readonly hover = signal<HoverState | null>(null);
  protected readonly runs = computed<[number, number][]>(() => { let run = 0; const output: [number, number][] = []; for (const step of this.steps()) { output.push([run, run + step.value]); run += step.value; } output.push([0, run]); return output; });
  protected readonly domain = computed(() => { const values = this.runs().flat(); return { min: Math.min(0, ...values), max: Math.max(0, ...values) }; }); protected readonly rowsHeight = computed(() => (this.steps().length + 1) * this.rowH()); protected readonly height = computed(() => this.rowsHeight() + AXIS_H);
  protected readonly ticks = computed(() => {
    const { min, max } = this.domain();
    const fit = Math.floor((this.width() - LABEL_W - 2 * PAD - 2 * VALUE_W) / TICK_GAP_X);
    // Never a step under 0.01: a two-decimal format would repeat a label.
    return lineChartTicks(min, max, Math.min(fit, Math.floor((max - min) * 100)));
  });
  protected x(value: number): number { const { min, max } = this.domain(); return LABEL_W + PAD + VALUE_W + (value - min) / (max - min || 1) * (this.width() - LABEL_W - 2 * PAD - 2 * VALUE_W); }
  protected short(label: string): string { return label.length > LABEL_CHARS ? `${label.slice(0, LABEL_CHARS - 1)}…` : label; }
  protected readonly rows = computed(() => { const steps = [...this.steps(), { label: this.totalLabel(), value: this.runs().at(-1)![1] }]; return steps.map((step, index) => { const [a, b] = this.runs()[index]; const x0 = this.x(Math.min(a, b)), x1 = this.x(Math.max(a, b)), right = b >= a; return { label: step.label, value: index === steps.length - 1 ? b : step.value, n: (step as WaterfallStep).n, tone: index === steps.length - 1 ? 'total' : step.value >= 0 ? 'pos' : 'neg', x: x0, w: Math.max(2, x1 - x0), tx: right ? x1 + 4 : x0 - 4, anchor: right ? 'start' : 'end' }; }); });
  protected show(event: PointerEvent | FocusEvent, row: { label: string; value: number; n?: number }, host: HTMLElement): void { this.hover.set({ ...hoverPosition(event, host), title: row.label, rows: [{ label: 'contribution', value: this.format()(row.value) }, ...(row.n == null ? [] : [{ label: 'trades', value: String(row.n) }])] }); }
}

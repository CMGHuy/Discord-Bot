import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';


export interface TooltipRow { label: string; value: string; swatch?: string; }
export interface HoverState { x: number; y: number; title: string; rows: TooltipRow[]; }

/** Pointer or focus-target position relative to a chart host. */
export function hoverPosition(event: PointerEvent | FocusEvent, host: HTMLElement): { x: number; y: number } {
  const box = host.getBoundingClientRect();
  if ('clientX' in event) return { x: event.clientX - box.left, y: event.clientY - box.top };
  const target = (event.target as HTMLElement | null)?.getBoundingClientRect();
  return target ? { x: target.left - box.left + target.width / 2, y: target.top - box.top } : { x: 0, y: 0 };
}

/** One accessible, text-bound readout for every analytics chart (v94 D11). */
@Component({
  selector: 'sb-chart-tooltip', changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (state(); as s) { <div class="tooltip" role="status" aria-live="polite"
    [style.left.px]="s.x" [style.top.px]="s.y" [class.flip]="flip()">
    <div class="title">{{ s.title }}</div>
    @for (row of s.rows; track row.label) { <div class="row">
      @if (row.swatch) { <span class="swatch" [style.background]="row.swatch"></span> }
      <span class="value num">{{ row.value }}</span><span class="label">{{ row.label }}</span>
    </div> }
  </div> }`,
  styleUrl: './chart-tooltip.component.scss',
})
export class ChartTooltip {
  readonly state = input.required<HoverState | null>();
  readonly hostWidth = input<number | null>(null);
  protected readonly flip = computed(() => {
    const state = this.state(), width = this.hostWidth();
    return !!state && width !== null && state.x > width * .7;
  });
}

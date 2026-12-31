import { ChangeDetectionStrategy, Component, computed, contentChildren, input } from '@angular/core';
import { num } from './format';
import { Icon } from './icon';
import { CountUp } from './motion/count-up';
export type FigureTone = 'plain' | 'pnl' | 'caution';
@Component({ selector: 'sb-figure', changeDetection: ChangeDetectionStrategy.OnPush, imports: [CountUp, Icon],
  template: `<div class="figure"><span class="sb-label">@if (toneClass() === 'warn') {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span><span class="value" [class]="toneClass()" [sbCountUp]="value()" [countFormat]="format()" [countKey]="'figure:' + label()"></span>@if (sub(); as text) { <span class="sub num">{{ text }}</span> }</div>`,
  styleUrl: './figure.figure.component.scss',
})
export class Figure {
  readonly label = input.required<string>(); readonly value = input.required<number | null>(); readonly tone = input<FigureTone>('plain'); readonly unit = input(''); readonly decimals = input(2); readonly sub = input<string | null>(null);
  /** The value's text for any number, counted or final; `null` is CountUp's ABSENT. */
  protected readonly format = computed(() => { const decimals = this.decimals(); const unit = this.unit(); return (value: number) => `${num(value, decimals)}${unit}`; });
  protected readonly toneClass = computed(() => { const value = this.value(); if (value === null) return 'absent'; if (this.tone() === 'caution') return 'warn'; if (this.tone() !== 'pnl') return ''; return value > 0 ? 'pos' : value < 0 ? 'neg' : ''; });
}
@Component({ selector: 'sb-figure-strip', changeDetection: ChangeDetectionStrategy.OnPush, host: { class: 'sb-panel', '[style.--figure-columns]': 'columns()' }, template: `<div class="strip"><ng-content /></div>`, styleUrl: './figure.figure-strip.component.scss', })
export class FigureStrip { private readonly figures = contentChildren(Figure); protected readonly columns = computed(() => Math.min(4, Math.max(1, this.figures().length))); }

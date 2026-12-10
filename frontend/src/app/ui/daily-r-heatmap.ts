import {
  ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, input, output, viewChild,
} from '@angular/core';

import { DailyRDay } from '../api/models';
import { ViewportService } from './breakpoints';
import { signedR } from './chart/aggregate-caption';
import {
  capLegend, cellStep, colourCap, dayAriaLabel, dayLabel, weekLabel, weekRows, weekendCount, weekendNote,
} from './daily-r-grid';

/**
 * v255 §2.3 -- realised R by close day, for review and not as a scoreboard:
 * the cells carry a colour and a sign, never a total. Weeks run as columns
 * from 640px, inside their own scroller, and as rows on a phone, newest on
 * top. Each close day is a button.
 */
@Component({
  selector: 'sb-daily-r-heatmap',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './daily-r-heatmap.component.scss',
  template: `
    <div class="host">
      @if (weeks().length) {
        <div [class.frame]="!phone()" [class.phone-grid]="phone()">
          @if (!phone()) {
            <div class="weekdays" aria-hidden="true">
              <span></span>
              @for (name of names; track name) { <span>{{ name }}</span> }
            </div>
          }
          <div [class.scroll]="!phone()" #scroller>
            <div class="weeks" [class.phone]="phone()" role="group" [attr.aria-label]="label()">
              @if (phone()) {
                <span aria-hidden="true"></span>
                @for (name of names; track name) { <span class="weekday" aria-hidden="true">{{ name }}</span> }
              }
              @for (week of weeks(); track week.monday) {
                <span class="week-label" aria-hidden="true">{{ weekLabel(week.monday) }}</span>
                @for (day of week.days; track $index) {
                  @if (day) {
                    <button type="button" class="day" [attr.data-date]="day.date" [attr.data-step]="step(day)"
                            [attr.aria-label]="aria(day)" (click)="pick(day)"
                    ><span aria-hidden="true">{{ glyph(day) }}</span></button>
                  } @else {
                    <span class="empty-day" aria-hidden="true"></span>
                  }
                }
              }
            </div>
          </div>
        </div>
      }
      <p class="legend">
        <span class="ramp" aria-hidden="true">
          <span>−</span>
          @for (s of ramp; track s) { <span class="swatch" [attr.data-step]="s"></span> }
          <span>+</span>
        </span>
        <span>{{ legend() }}</span>
        @if (weekend(); as note) { <span>{{ note }}</span> }
      </p>
      <table class="sr-only">
        <caption>{{ label() }}</caption>
        <thead><tr><th scope="col">Close day</th><th scope="col">R</th><th scope="col">Trades</th></tr></thead>
        <tbody>
          @for (day of days(); track day.date) {
            <tr><th scope="row">{{ dayLabel(day.date) }} </th><td>{{ rText(day) }} </td><td>{{ day.n }}</td></tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class DailyRHeatmap {
  readonly days = input.required<readonly DailyRDay[]>();
  readonly closingDays = input.required<number>();
  /** The accessible name and the hidden table's caption. */
  readonly label = input.required<string>();
  readonly daySelected = output<DailyRDay>();

  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
  protected readonly ramp = [-4, -3, -2, -1, 0, 1, 2, 3, 4];
  protected readonly weekLabel = weekLabel;
  protected readonly dayLabel = dayLabel;
  protected readonly aria = dayAriaLabel;

  private readonly rows = computed(() => weekRows(this.days()));
  protected readonly weeks = computed(() => (this.phone() ? [...this.rows()].reverse() : this.rows()));
  private readonly cap = computed(() => colourCap(this.days(), this.closingDays()));
  protected readonly legend = computed(() => capLegend(this.cap()));
  protected readonly weekend = computed(() => weekendNote(weekendCount(this.days())));

  private readonly scroller = viewChild<ElementRef<HTMLElement>>('scroller');

  constructor() {
    afterRenderEffect(() => {
      const box = this.scroller()?.nativeElement;
      this.rows();
      if (box && !this.phone()) box.scrollLeft = box.scrollWidth;
    });
  }

  protected step(day: DailyRDay): number {
    return cellStep(day.r, this.cap().cap);
  }

  protected glyph(day: DailyRDay): string {
    if (day.r === 0) return '·';
    return day.r > 0 ? '+' : '−';
  }

  protected rText(day: DailyRDay): string {
    return signedR(day.r, 1);
  }

  protected pick(day: DailyRDay): void {
    this.daySelected.emit(day);
  }
}

import {
  ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, input, linkedSignal, output, signal, viewChild,
  viewChildren,
} from '@angular/core';

import { DailyRDay } from '../api/models';
import { ViewportService } from './breakpoints';
import { signedR } from './chart/aggregate-caption';
import {
  capLegend, cellStep, colourCap, dayAriaLabel, dayLabel, weekLabel, weekRows, weekendCount, weekendNote,
  moveIndex,
} from './daily-r-grid';
import { ChartTooltip, HoverState, hoverPosition } from './chart-tooltip';

let nextId = 0;

/**
 * v255 §2.3 -- realised R by close day, for review and not as a scoreboard:
 * the cells carry a colour and a sign, never a total. Weeks run as columns
 * from 640px, inside their own scroller, and as rows on a phone, newest on
 * top. Each close day is a button; the group is one tab stop.
 */
@Component({
  selector: 'sb-daily-r-heatmap',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChartTooltip],
  styleUrl: './daily-r-heatmap.component.scss',
  template: `
    <div class="host" #host>
      @if (weeks().length) {
        <div [class.frame]="!phone()" [class.phone-grid]="phone()">
          @if (!phone()) {
            <div class="weekdays" aria-hidden="true">
              <span></span>
              @for (name of names; track name) { <span>{{ name }}</span> }
            </div>
          }
          <div [class.scroll]="!phone()" #scroller>
            <div class="weeks" [class.phone]="phone()" role="group" [attr.aria-label]="label()"
                 [attr.aria-describedby]="helpId">
              @if (phone()) {
                <span aria-hidden="true"></span>
                @for (name of names; track name) { <span class="weekday" aria-hidden="true">{{ name }}</span> }
              }
              @for (week of weeks(); track week.monday) {
                <span class="week-label" aria-hidden="true">{{ weekLabel(week.monday) }}</span>
                @for (day of week.days; track $index) {
                  @if (day) {
                    <button type="button" class="day" #cell [attr.data-date]="day.date" [attr.data-step]="step(day)"
                            [attr.aria-label]="aria(day)" [tabIndex]="day.date === active() ? 0 : -1"
                            (click)="pick(day)" (keydown)="onKey($event, day)"
                            (pointermove)="show($event, day, host)" (focus)="show($event, day, host)"
                            (pointerleave)="hover.set(null)" (blur)="hover.set(null)"
                    ><span aria-hidden="true">{{ glyph(day) }}</span></button>
                  } @else {
                    <span class="empty-day" aria-hidden="true"></span>
                  }
                }
              }
            </div>
          </div>
        </div>
        <p class="sr-only" [id]="helpId">Arrow keys move between days, Home and End to the ends. Enter opens the day.</p>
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
      <sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth" />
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
  protected readonly helpId = `sb-daily-r-help-${nextId++}`;
  protected readonly hover = signal<HoverState | null>(null);
  private readonly cells = viewChildren<ElementRef<HTMLButtonElement>>('cell');
  protected readonly weekLabel = weekLabel;
  protected readonly dayLabel = dayLabel;
  protected readonly aria = dayAriaLabel;

  private readonly rows = computed(() => weekRows(this.days()));
  protected readonly weeks = computed(() => (this.phone() ? [...this.rows()].reverse() : this.rows()));
  private readonly drawn = computed(() =>
    this.weeks().flatMap((week) => week.days).filter((d): d is DailyRDay => d !== null));
  private readonly latest = computed(() =>
    this.drawn().reduce((last, d) => (d.date > last ? d.date : last), ''));
  /** The one tab stop: the latest day until an arrow key moves it. */
  protected readonly active = linkedSignal<readonly DailyRDay[], string>({
    source: this.days,
    computation: () => this.latest(),
  });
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
    this.active.set(day.date);
    this.daySelected.emit(day);
  }

  /** DOM order is reading order in both orientations. */
  protected onKey(event: KeyboardEvent, day: DailyRDay): void {
    const order = this.drawn();
    const target = moveIndex(event.key, order.indexOf(day), order.length);
    if (target === null) return;
    event.preventDefault();
    this.active.set(order[target].date);
    this.cells().find((c) => c.nativeElement.dataset['date'] === order[target].date)?.nativeElement.focus();
  }

  protected show(event: PointerEvent | FocusEvent, day: DailyRDay, host: HTMLElement): void {
    this.hover.set({
      ...hoverPosition(event, host), title: dayLabel(day.date),
      rows: [{ label: 'realised', value: signedR(day.r, 1) }, { label: 'trades', value: String(day.n) }],
    });
  }
}

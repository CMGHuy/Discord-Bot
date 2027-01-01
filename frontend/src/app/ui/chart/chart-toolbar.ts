import { ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, output, signal, viewChild } from '@angular/core';

import { ViewportService } from '../breakpoints';
import { Button } from '../button';
import { PopoverDismiss, PopoverPanel } from '../popover-panel';
import { SegmentOption, Segmented } from '../segmented';
import { ChartKey, ChartLayer, ChartPrefs } from './chart-prefs';

/** v255 §4 -- one toolbar for every full-size chart: the range, overlay
 *  toggles remembered per chart (Handoff 7), fullscreen. Below 640 the
 *  toggles fold into a Layers menu so the bar stays one row. v277 §3.3: its
 *  controls are sb-segmented and sb-button; it has no button style of its own. */
export interface ChartRange { key: string; label: string; window: number; }

export const CHART_RANGES: readonly ChartRange[] = [
  { key: '3M', label: '3M', window: 63 },
  { key: '6M', label: '6M', window: 120 },
  { key: '1Y', label: '1Y', window: 252 },
  { key: '2Y', label: '2Y', window: 500 },
];
/** The server's DEFAULT_WINDOW (120 bars) is the 6M range. */
export const DEFAULT_RANGE_KEY = '6M';

export const LAYER_LABELS: Record<ChartLayer, string> = {
  plan: 'Plan', mfeMae: 'MFE/MAE', rsi: 'RSI', macd: 'MACD', keltner: 'Keltner', volumeProfile: 'VP',
};

export function rangeKeyFor(window: number | null): string | null {
  if (window === null) return DEFAULT_RANGE_KEY;
  return CHART_RANGES.find((r) => r.window === window)?.key ?? null;
}

export function windowFor(key: string): number | null {
  return CHART_RANGES.find((r) => r.key === key)?.window ?? null;
}

@Component({
  selector: 'sb-chart-toolbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-toolbar.component.scss',
  imports: [Button, PopoverPanel, Segmented],
  template: `
    <div class="bar" role="toolbar" aria-label="Chart controls">
      <!-- A chart's own controls (the equity chart's Interval and Trades), before everything shared. -->
      <ng-content select="[chart-controls]" />
      @if (ranges().length) {
        <sb-segmented class="range" label="Range" [options]="rangeOptions()" [value]="range() ?? ''"
                      (valueChange)="rangeChange.emit($event)" />
      }
      @if (layers().length) {
        @if (phone()) {
          <div class="layers-menu">
            <button sb-button #trigger type="button" variant="ghost" class="layers-trigger" aria-haspopup="menu"
                    [attr.aria-expanded]="menuOpen()" (click)="menuOpen.set(!menuOpen())"
                    (keydown.escape)="menuOpen.set(false)">Layers</button>
            @if (menuOpen()) {
              <!-- Placed by the shared popover: under the button, above it near the bottom of the screen. -->
              <div class="menu" role="menu" aria-label="Layers" [sbPopoverPanel]="triggerElement()!" [open]="true"
                   [fit]="true" (dismissed)="onDismissed($event)">
                @for (l of layers(); track l) {
                  <!-- A menu item says aria-checked, not aria-pressed, so only the pressed look is borrowed. -->
                  <button sb-button type="button" variant="secondary" class="layer-toggle" role="menuitemcheckbox"
                          [class.pressed]="on()[l]" [attr.aria-checked]="on()[l]" (click)="toggle(l)">{{ labels[l] }}</button>
                }
              </div>
            }
          </div>
        } @else {
          <div class="layers" role="group" aria-label="Overlays">
            @for (l of layers(); track l) {
              <button sb-button type="button" variant="secondary" class="layer-toggle" [pressed]="on()[l] ?? false"
                      (click)="toggle(l)">{{ labels[l] }}</button>
            }
          </div>
        }
      }
      @if (showFullscreen()) {
        <button sb-button type="button" variant="icon" class="fullscreen" aria-label="Fullscreen"
                (click)="fullscreen.emit()">⤢</button>
      }
    </div>
  `,
})
export class ChartToolbar {
  /** Null only for a bar with no layers (the overview's fullscreen-only bar). */
  readonly chartKey = input<ChartKey | null>(null);
  readonly layers = input<readonly ChartLayer[]>([]);
  readonly ranges = input<readonly ChartRange[]>([]);
  readonly range = input<string | null>(null);
  /** False for a chart with no fullscreen view (the Dashboard's equity chart). */
  readonly showFullscreen = input(true);
  readonly rangeChange = output<string>();
  readonly fullscreen = output<void>();

  private readonly prefs = inject(ChartPrefs);
  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly menuOpen = signal(false);
  protected readonly labels = LAYER_LABELS;
  protected readonly rangeOptions = computed<SegmentOption[]>(() =>
    this.ranges().map(({ key, label }) => ({ value: key, label })));
  protected readonly on = computed<Partial<Record<ChartLayer, boolean>>>(() => {
    const key = this.chartKey();
    return key ? this.prefs.visibleFor(key)() : {};
  });

  /** The menu's anchor is the button itself, so the popover can hand focus
   *  back to it when an overlay closes the menu from under an item. */
  private readonly trigger = viewChild<unknown, ElementRef<HTMLElement>>('trigger', { read: ElementRef });
  protected readonly triggerElement = computed(() => this.trigger()?.nativeElement);

  /** Closed by Escape, focus goes back to the button it opened from. */
  protected onDismissed(reason: PopoverDismiss): void {
    this.menuOpen.set(false);
    if (reason === 'escape') this.triggerElement()?.focus();
  }

  protected toggle(layer: ChartLayer): void {
    const key = this.chartKey();
    if (key) this.prefs.toggleFor(key, layer);
  }
}

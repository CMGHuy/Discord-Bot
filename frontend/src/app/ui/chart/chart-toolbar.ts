import { ChangeDetectionStrategy, Component, computed, inject, input, output, signal } from '@angular/core';

import { ViewportService } from '../breakpoints';
import { ChartKey, ChartLayer, ChartPrefs } from './chart-prefs';

/** v255 §4 -- one toolbar for every full-size chart: range pills, overlay
 *  toggles remembered per chart (Handoff 7), fullscreen. Below 640 the
 *  toggles fold into a Layers menu so the bar stays one row. */
export interface ChartRange { key: string; label: string; window: number; }

export const CHART_RANGES: readonly ChartRange[] = [
  { key: '3M', label: '3M', window: 63 },
  { key: '6M', label: '6M', window: 120 },
  { key: '1Y', label: '1Y', window: 252 },
  { key: '2Y', label: '2Y', window: 500 },
];
/** The server's DEFAULT_WINDOW (120 bars) is the 6M pill. */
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
  template: `
    <div class="bar" role="toolbar" aria-label="Chart controls">
      @if (ranges().length) {
        <div class="ranges" role="group" aria-label="Range">
          @for (r of ranges(); track r.key) {
            <button type="button" class="pill" [class.active]="r.key === range()"
                    [attr.aria-pressed]="r.key === range()" (click)="rangeChange.emit(r.key)">{{ r.label }}</button>
          }
        </div>
      }
      @if (layers().length) {
        @if (phone()) {
          <div class="layers-menu">
            <button type="button" class="btn" aria-haspopup="menu" [attr.aria-expanded]="menuOpen()"
                    (click)="menuOpen.set(!menuOpen())" (keydown.escape)="menuOpen.set(false)">Layers</button>
            @if (menuOpen()) {
              <!-- eslint-disable-next-line @angular-eslint/template/interactive-supports-focus -->
              <div class="menu" role="menu" aria-label="Layers" (keydown.escape)="menuOpen.set(false)">
                @for (l of layers(); track l) {
                  <button type="button" role="menuitemcheckbox" class="item" [attr.aria-checked]="on()[l]"
                          (click)="toggle(l)">{{ labels[l] }}</button>
                }
              </div>
            }
          </div>
        } @else {
          <div class="toggles" role="group" aria-label="Overlays">
            @for (l of layers(); track l) {
              <button type="button" class="btn toggle" [attr.aria-pressed]="on()[l]" (click)="toggle(l)">{{ labels[l] }}</button>
            }
          </div>
        }
      }
      <button type="button" class="btn fullscreen" aria-label="Fullscreen" (click)="fullscreen.emit()">⤢</button>
    </div>
  `,
})
export class ChartToolbar {
  /** Null only for a bar with no layers (the overview's fullscreen-only bar). */
  readonly chartKey = input<ChartKey | null>(null);
  readonly layers = input<readonly ChartLayer[]>([]);
  readonly ranges = input<readonly ChartRange[]>([]);
  readonly range = input<string | null>(null);
  readonly rangeChange = output<string>();
  readonly fullscreen = output<void>();

  private readonly prefs = inject(ChartPrefs);
  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly menuOpen = signal(false);
  protected readonly labels = LAYER_LABELS;
  protected readonly on = computed<Partial<Record<ChartLayer, boolean>>>(() => {
    const key = this.chartKey();
    return key ? this.prefs.visibleFor(key)() : {};
  });

  protected toggle(layer: ChartLayer): void {
    const key = this.chartKey();
    if (key) this.prefs.toggleFor(key, layer);
  }
}

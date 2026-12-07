import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { IntradayFlip, IntradaySession, IntradayState } from '../../../api/models';
import { etClock } from '../../../stores/intraday-trend.store';
import { Panel } from '../../../ui/layout';
import { PANEL_HELP } from './panel-help';

export interface FlipRow {
  at: string;
  clock: string;
  label: string;
  tone: 'pos' | 'neg' | 'muted';
  detail: string;
}

const TO_STATE: Record<string, Pick<FlipRow, 'label' | 'tone'>> = {
  UP: { label: 'Up', tone: 'pos' },
  DOWN: { label: 'Down', tone: 'neg' },
  NEUTRAL: { label: 'Neutral', tone: 'muted' },
};

const two = (n: number) => n.toFixed(2);

/** One flip as the timeline shows it; `detail` is its title (SPY's numbers). */
export function flipRow(flip: IntradayFlip): FlipRow {
  const look = TO_STATE[flip.to_state] ?? { label: flip.to_state, tone: 'muted' as const };
  const clock = etClock(flip.flipped_at) ?? '—';
  const vwap = flip.vwap === null ? 'VWAP n/a' : `VWAP ${two(flip.vwap)}`;
  return {
    at: flip.flipped_at, clock, ...look,
    detail: `${clock} ET ${look.label}: SPY ${two(flip.spy_close)}, ${vwap}, `
      + `EMA 9 ${two(flip.ema_fast)} / EMA 21 ${two(flip.ema_slow)}`,
  };
}

/** The empty state: no reading, closed (off hours or a non-session day), or open with no flip yet. */
export function flipsEmptyText(state: IntradayState | null): string {
  if (!state) return 'No data';
  return state.state === 'OFF_HOURS' ? 'Market closed' : 'No flips yet today';
}

/** v259: today's SPY intraday trend flips, oldest first (spec § 3). */
@Component({
  selector: 'sb-intraday-flips',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel],
  template: `
    <sb-panel heading="Today's flips" [description]="about">
      @if (earlyClose(); as close) {
        <p class="note">Early close: the session ends at {{ close }} ET.</p>
      }
      @if (rows().length) {
        <ol class="timeline" aria-label="SPY intraday trend flips today, New York time">
          @for (row of rows(); track row.at; let first = $first) {
            <li class="flip" [attr.data-tone]="row.tone" [attr.title]="row.detail">
              @if (!first) { <span class="sep" aria-hidden="true">→</span> }
              <time class="clock" [attr.datetime]="row.at">{{ row.clock }}</time>
              <span class="state">{{ row.label }}</span>
              <span class="sr-only">{{ row.detail }}</span>
            </li>
          }
        </ol>
      } @else {
        <p class="empty">{{ emptyText() }}</p>
      }
    </sb-panel>
  `,
  styleUrl: './intraday-flips.component.scss',
})
export class IntradayFlips {
  protected readonly about = PANEL_HELP.intradayFlips;
  readonly flips = input<readonly IntradayFlip[]>([]);
  readonly session = input<IntradaySession | null>(null);
  readonly state = input<IntradayState | null>(null);

  /** UTC ISO strings of one format sort as time. */
  protected readonly rows = computed(() =>
    [...this.flips()].sort((a, b) => a.flipped_at.localeCompare(b.flipped_at)).map(flipRow));
  protected readonly emptyText = computed(() => flipsEmptyText(this.state()));
  protected readonly earlyClose = computed(() => {
    const session = this.session();
    return session?.early_close ? etClock(session.close) : null;
  });
}

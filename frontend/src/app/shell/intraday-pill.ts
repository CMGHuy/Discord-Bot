import { ChangeDetectionStrategy, Component, input, signal } from '@angular/core';

import { IntradaySegment } from '../stores/intraday-trend.store';

/**
 * v259: SPY's intraday trend in the phone top bar, beside sb-shock-pill.
 * Below 640px the banner's intraday segment is hidden, so a phone reads the
 * arrow and the time here and taps for the full sentence (spec § 3). Unlike
 * the shock pill it is a control: a 44px native button around a 24px face.
 */
@Component({
  selector: 'sb-intraday-pill',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(keydown.escape)': 'open.set(false)' },
  template: `
    @if (segment(); as s) {
      <button type="button" class="intraday-pill" [attr.data-tone]="s.tone" aria-controls="intraday-pill-text"
              [attr.aria-expanded]="open()" [attr.aria-label]="s.text" (click)="open.set(!open())">
        <span class="face"><span aria-hidden="true">{{ s.arrow }}</span> {{ s.since ?? s.label }}</span>
      </button>
      <span id="intraday-pill-text" class="intraday-pill-text" role="status" [hidden]="!open()">{{ s.text }}</span>
    }
  `,
  styleUrl: './intraday-pill.component.scss',
})
export class IntradayPill {
  readonly segment = input<IntradaySegment | null>(null);
  protected readonly open = signal(false);
}

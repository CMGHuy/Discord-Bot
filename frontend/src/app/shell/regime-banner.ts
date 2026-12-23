import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';

import { IntradayTrendStore } from '../stores/intraday-trend.store';
import { RegimeStore } from '../stores/regime.store';
import { Button } from '../ui/button';
import { Chip } from '../ui/chip';
import { Icon } from '../ui/icon';

/** v239: the daily trend (bear regime, shadow) as a strip under the tape.
 *  Collapsed it reads "Trend: <label>", the confirmed-session count, the
 *  pullback chip and the number line (hidden inline on a phone); expanded it
 *  adds the plain-words sentence. Renders nothing on NORMAL, off or loading.
 *  v259: the intraday segment follows the strip, and shows alone on NORMAL; a phone reads it in sb-intraday-pill instead. */
@Component({
  selector: 'sb-regime-banner',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, Chip, Icon],
  template: `
    @if (banner(); as b) {
      @if (b.kind === 'none') {
        <div class="regime-strip" data-tone="muted" role="status">Regime: no reading</div>
      } @else {
        <div class="regime-strip" [attr.data-tone]="b.tone">
          <button sb-button variant="ghost" type="button" class="regime-toggle" aria-controls="regime-detail"
                  [attr.aria-expanded]="open()" [attr.aria-label]="b.accessibleName" (click)="open.set(!open())">
            <span class="lead"><sb-icon class="glyph" name="risk" title="" />Trend: {{ b.label }}</span>
            @if (b.since !== null) {
              <span class="since">since {{ b.since }} {{ b.since === 1 ? 'session' : 'sessions' }}</span>
            }
            @if (b.pullback) { <sb-chip label="Pullback watch" tone="info" /> }
            @if (b.numbers) { <span class="numbers num">{{ b.numbers }}</span> }
          </button>
          <div id="regime-detail" class="regime-detail" [hidden]="!open()">
            @if (b.numbers) { <p class="num">{{ b.numbers }}</p> }
            @if (b.words) { <p>{{ b.words }}</p> }
          </div>
        </div>
      }
    }
    @if (intraday(); as s) {
      <div class="intraday-seg" role="status" [attr.data-tone]="s.tone">{{ s.text }}</div>
    }
  `,
  styleUrl: './regime-banner.component.scss',
})
export class RegimeBannerComponent {
  protected readonly banner = inject(RegimeStore).banner;
  protected readonly intraday = inject(IntradayTrendStore).segment;
  protected readonly open = signal(false);
}

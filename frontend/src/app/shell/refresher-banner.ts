import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { LiveValuesStore } from '../stores/live-values.store';

/** v201: the refresher stopped beating, so every price on screen is ageing. */
@Component({
  selector: 'sb-refresher-banner',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (live.stalled()) {<div class="refresher-strip" role="alert">Prices paused: refresher not running</div>}`,
  styleUrl: './refresher-banner.component.scss',
})
export class RefresherBanner {
  protected readonly live = inject(LiveValuesStore);
}

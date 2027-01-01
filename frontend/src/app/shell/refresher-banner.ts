import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { LiveValuesStore } from '../stores/live-values.store';
import { Icon } from '../ui/icon';

/** v201: the refresher stopped beating, so every price on screen is ageing. */
@Component({
  selector: 'sb-refresher-banner',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `@if (live.stalled()) {<div class="refresher-strip" role="alert"><sb-icon class="glyph" name="risk" title="" />Prices paused: refresher not running</div>}`,
  styleUrl: './refresher-banner.component.scss',
})
export class RefresherBanner {
  protected readonly live = inject(LiveValuesStore);
}

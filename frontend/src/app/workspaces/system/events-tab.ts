import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';

import { EventRange } from '../../stores/system.store';

/** System › Events (v261) — filled in V261-22. */
@Component({
  selector: 'sb-events-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: '',
})
export class EventsTab {
  readonly range = input.required<EventRange>();
  readonly rangeChange = output<EventRange>();
}

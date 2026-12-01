import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { PANEL_HELP } from './panel-help';
import { RouterLink } from '@angular/router';

import { Panel } from '../../../ui/layout';
import { Icon, IconName, STATUS_ICON } from '../../../ui/icon';
import { DirectionArrow } from '../../../ui/direction-arrow';
import { dateTime } from '../../../ui/format';
import { ActivityEvent } from './activity';

/** The word behind each STATUS_ICON glyph — same five statuses, human
 *  words instead of icon names ('opened' the glyph reads as "Open" the
 *  status, not literally the word "opened"). */
const STATUS_LABEL: Record<string, string> = {
  PENDING: 'Pending',
  ACTIVE: 'Open',
  PARTIAL: 'Partial',
  CLOSED: 'Closed',
  CANCELLED: 'Cancelled',
  EXPIRED: 'Cancelled',
};

/** The event's own verb, for the row's accessible name (v246 §A1). */
const KIND_WORD: Record<ActivityEvent['kind'], string> = {
  opened: 'opened',
  closed: 'closed',
  cancelled: 'cancelled',
};

/** The status each kind implies; a row whose current status differs has
 *  moved on since the event, and its name says so. */
const KIND_STATUS: Record<ActivityEvent['kind'], string> = {
  opened: 'Open',
  closed: 'Closed',
  cancelled: 'Cancelled',
};

/** What just happened, from the trade records themselves — v85 D15. */
@Component({
  selector: 'sb-recent-activity',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, Icon, DirectionArrow, RouterLink],
  template: `
    <sb-panel heading="Recent activity" [description]="about">
      <a panel-actions class="all-link sb-hit" routerLink="/trades">View all</a>

      @if (events().length) {
        <ul class="feed">
          @for (event of events(); track event.id) {
            <li [class]="'event ' + event.kind">
              <!-- A native button supplies keyboard activation and focus. -->
              <button type="button" class="event-hit" aria-haspopup="dialog"
                      [attr.aria-label]="rowName(event)"
                      (click)="eventActivate.emit(event)">
                <sb-icon [name]="icon(event)" [title]="statusLabel(event)"
                         [attr.aria-label]="statusLabel(event)" [size]="20" />
                <sb-direction-arrow [direction]="event.direction" />
                <span class="ticker">{{ event.ticker }}</span>
                <span class="detail" [class.pos]="(event.r ?? 0) > 0" [class.neg]="(event.r ?? 0) < 0">{{ event.detail }}</span>
                <time class="at" [attr.datetime]="event.at">{{ fmt(event.at) }}</time>
              </button>
            </li>
          }
        </ul>
      } @else {
        <p class="empty">No activity yet — it fills as plans open and close.</p>
      }
    </sb-panel>
  `,
  styleUrl: './recent-activity.component.scss',
})
export class RecentActivity {
  protected readonly about = PANEL_HELP.recentActivity;
  readonly events = input<readonly ActivityEvent[]>([]);
  /** Dashboard opens its drawer from the event's tradeId; this panel emits only. */
  readonly eventActivate = output<ActivityEvent>();
  protected fmt = dateTime;

  /** Falls back to `opened` for any status outside the five known ones,
   *  rather than rendering nothing -- a row IS a plan, and the closest
   *  reading of "unrecognised state" is still "something is live". */
  protected icon(event: ActivityEvent): IconName {
    return STATUS_ICON[event.status.toUpperCase()] ?? 'opened';
  }

  /** Matches `icon()`'s own fallback -- an unrecognised status still gets
   *  a word, not an empty tooltip. */
  protected statusLabel(event: ActivityEvent): string {
    return STATUS_LABEL[event.status.toUpperCase()] ?? 'Open';
  }

  /** The row's accessible name: "SOFI closed, −1.00R, <time>". The button's
   *  aria-label replaces its children's names, so the status word and the
   *  time the row shows are both carried here (v246 §A1). A close with no R
   *  prints "Closed" as its detail; the name says "closed" once. */
  protected rowName(event: ActivityEvent): string {
    const parts = [`${event.ticker} ${KIND_WORD[event.kind]}`];
    if (event.detail && event.detail !== 'Closed') parts.push(event.detail);
    parts.push(this.fmt(event.at));
    const status = this.statusLabel(event);
    if (status !== KIND_STATUS[event.kind]) parts.push(`now ${status}`);
    return parts.join(', ');
  }
}

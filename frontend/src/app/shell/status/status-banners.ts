import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { Icon } from '../../ui/icon';
import { StatusEntry } from '../live/live-state';

/** The states that gain a banner in v277 (§3.2, correction 5). Rank 1 keeps the
 *  killswitch strip and rank 5 the refresher banner; both live in shell.html. */
export type BannerKind = 'bot-down' | 'disconnected' | 'shock';

/** Each banner names the state, then what the trader loses while it holds. */
export const STATUS_BANNER_TEXT: Readonly<Record<BannerKind, string>> = {
  'bot-down': 'Bot down: fills and stops are not being tracked',
  disconnected: 'Disconnected: this page has stopped updating, so fills and stops may be out of date',
  shock: 'Market shock: a broad sell-off across indices and sectors',
};

/** Index Handoff 6: ranks 2 and 3 interrupt (alert); rank 4 is announced politely (status). */
const BANNER_ROLE: Readonly<Record<BannerKind, 'alert' | 'status'>> = {
  'bot-down': 'alert',
  disconnected: 'alert',
  shock: 'status',
};

interface Banner { kind: BannerKind; text: string; role: 'alert' | 'status' }

const isBannerKind = (kind: string): kind is BannerKind => Object.hasOwn(STATUS_BANNER_TEXT, kind);

/**
 * Ranks 2 to 4 as full-width banners under the bar (spec v277 §3.2): bot down,
 * disconnected, market shock, worst first. The states and their order are
 * live-state.ts's; the shell hands them over once for the button, the menu and
 * these. Nothing renders while none applies, so a calm book costs no height.
 */
@Component({
  selector: 'sb-status-banners',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    @for (banner of banners(); track banner.kind) {
      <div class="status-banner" [attr.data-kind]="banner.kind" [attr.role]="banner.role">
        <sb-icon class="glyph" name="risk" title="" />{{ banner.text }}
      </div>
    }
  `,
  styleUrl: './status-banners.component.scss',
})
export class StatusBanners {
  readonly entries = input.required<readonly StatusEntry[]>();

  protected readonly banners = computed<Banner[]>(() =>
    this.entries().flatMap((entry) =>
      entry.banner && isBannerKind(entry.kind)
        ? [{ kind: entry.kind, text: STATUS_BANNER_TEXT[entry.kind], role: BANNER_ROLE[entry.kind] }]
        : []));
}

import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService, ServedMark } from '../routing/page-memory.service';
import { timeInZone } from './format';

/** The viewer's own zone, the one every other admin time is shown in. */
const viewerZone = (): string => Intl.DateTimeFormat().resolvedOptions().timeZone;

/** U+26A0 with the text presentation selector: a glyph, never a colour emoji. */
const FAILED_GLYPH = '⚠︎';

/** The mark's words (v249). An entry is at most 60 s old, so no date is needed. */
export function asOfText(mark: ServedMark, timeZone: string = viewerZone()): string {
  const time = timeInZone(new Date(mark.fetchedAt).toISOString(), timeZone);
  return `as of ${time} · ${mark.status === 'failed' ? 'refresh failed' : 'updating'}`;
}

/**
 * The "as of" line of a page served from page memory (v249 spec § 1, § 7).
 *
 * It shows only while `PageMemoryService.served` names the page on screen:
 * from the moment a remembered page renders until its background load
 * settles (cleared) or fails ("refresh failed" + Retry). The paragraph is
 * always rendered, empty when there is nothing to say, so its polite live
 * region exists before the words change and its line is reserved: nothing
 * below it moves when the mark appears or clears.
 */
@Component({
  selector: 'sb-as-of-mark',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="as-of" [class.as-of--failed]="failed()" aria-live="polite">
      @if (mark()) {
        @if (failed()) {
          <span class="glyph" aria-hidden="true">{{ glyph }}</span>
        }
        <span class="as-of-text">{{ text() }}</span>
        @if (failed()) {
          <button type="button" class="retry sb-hit" (click)="loader.retry()">Retry</button>
        }
      }
    </p>
  `,
  styleUrl: './as-of-mark.component.scss',
})
export class AsOfMark {
  protected readonly loader = inject(PageLoader);
  private readonly memory = inject(PageMemoryService);

  protected readonly glyph = FAILED_GLYPH;
  protected readonly mark = this.memory.served;
  protected readonly failed = computed(() => this.mark()?.status === 'failed');
  protected readonly text = computed(() => {
    const current = this.mark();
    return current ? asOfText(current) : '';
  });
}

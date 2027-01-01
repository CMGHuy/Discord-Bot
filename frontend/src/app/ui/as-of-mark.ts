import { ChangeDetectionStrategy, Component, ElementRef, computed, inject } from '@angular/core';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService, ServedMark } from '../routing/page-memory.service';
import { BAR_HEADING_SELECTOR, focusHeading } from './focus-heading';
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
 * always rendered, empty when there is nothing to say, so its line is
 * reserved: nothing below it moves when the mark appears or clears.
 *
 * The line itself is not a live region (v269 § 3–4). Its polite child exists
 * before its words change and carries only "updating". The failure is a
 * sibling `role="alert"` created by `@if`, so each failure is announced once
 * and anew. A clean refresh clears silently by design (anti-goal 3). Retry
 * hands focus to the page's heading, the top bar's h1 (v277 §3.1).
 */
@Component({
  selector: 'sb-as-of-mark',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <p class="as-of" [class.as-of--failed]="failed()">
      <span class="as-of-live" aria-live="polite">
        @if (mark() && !failed()) {
          <span class="as-of-text">{{ text() }}</span>
        }
      </span>
      @if (mark() && failed()) {
        <span class="as-of-alert" role="alert">
          <span class="glyph" aria-hidden="true">{{ glyph }}</span>
          <span class="as-of-text">{{ text() }}</span>
          <button type="button" class="retry sb-hit" (click)="retryFromTitle()">Retry</button>
        </span>
      }
    </p>
  `,
  styleUrl: './as-of-mark.component.scss',
})
export class AsOfMark {
  private readonly loader = inject(PageLoader);
  private readonly memory = inject(PageMemoryService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly glyph = FAILED_GLYPH;
  protected readonly mark = this.memory.served;
  protected readonly failed = computed(() => this.mark()?.status === 'failed');
  protected readonly text = computed(() => {
    const current = this.mark();
    return current ? asOfText(current) : '';
  });

  /** Focus moves first: the button is destroyed when the state leaves `failed`. */
  protected retryFromTitle(): void {
    focusHeading(this.host.nativeElement.ownerDocument.querySelector<HTMLElement>(BAR_HEADING_SELECTOR));
    this.loader.retry();
  }
}

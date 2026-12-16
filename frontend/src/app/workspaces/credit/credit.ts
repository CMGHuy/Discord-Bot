import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';

import { CREDIT_CV_DOWNLOAD_URL } from '../../api/models';
import { CreditStore, isEmptyCredit } from '../../stores/credit.store';
import { SessionStore } from '../../stores/session.store';
import { Async, asyncInputs } from '../../ui/async';
import { ViewportService } from '../../ui/breakpoints';
import { date } from '../../ui/format';
import { Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { loadErrorMessage, mailtoHref, safeHttpsUrl, telHref } from './credit-links';

export const CREDIT_TITLE = 'Credit';
export const CREDIT_DESCRIPTION = 'Who built this site, and how to reach them';
export const EMPTY_TITLE = 'This page has not been filled in yet';

/** One line of the contact card; `note` is a link's URL, shown under its label. */
interface ContactItem {
  label: string;
  href: string;
  external: boolean;
  note: string | null;
}

/**
 * The Credit page (spec v274 Part B): who built the site and how to reach
 * them. One component for both homes -- the routed page inside the shell
 * (`mode="app"`) and the logged-out layout (`sb-public-credit`, `mode="public"`)
 * -- so the two can never drift.
 *
 * Profile text reaches the DOM only through interpolation, never innerHTML;
 * link hrefs only through safeHttpsUrl (B6). The preview iframe's URL is
 * built from the fixed CV path, which is why it may be trusted as a resource
 * URL.
 */
@Component({
  selector: 'sb-credit-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Async, Page, Panel],
  providers: [CreditStore],
  template: `
    <sb-page [heading]="title" [description]="description">
      <div page-primary class="credit">
        <sb-async
          [loading]="view().loading" [error]="view().error" [empty]="view().empty" [stale]="view().stale"
          emptyReason="no-data-yet" [emptyTitle]="emptyTitle" shape="panel" (retry)="store.load()"
        >
          @if (store.credit(); as credit) {
            <div class="credit-grid" [class.split]="hasAbout()">
              @if (hasAbout()) {
                <div class="credit-about">
                  @if (hasIdentity()) {
                    <sb-panel data-testid="credit-identity">
                      @if (credit.name) { <h2 class="credit-name">{{ credit.name }}</h2> }
                      @if (credit.headline) { <p class="credit-headline">{{ credit.headline }}</p> }
                      @if (credit.location) { <p class="credit-location">{{ credit.location }}</p> }
                      @if (credit.bio) { <p class="credit-bio">{{ credit.bio }}</p> }
                    </sb-panel>
                  }
                  @if (contact().length) {
                    <sb-panel heading="Contact" data-testid="credit-contact">
                      <ul class="credit-contact">
                        @for (item of contact(); track $index) {
                          <li>
                            @if (item.external) {
                              <a [href]="item.href" target="_blank" rel="noopener noreferrer">{{ item.label }}<span class="sr-only"> (opens in new tab)</span></a>
                            } @else {
                              <a [href]="item.href">{{ item.label }}</a>
                            }
                            @if (item.note) { <span class="credit-url">{{ item.note }}</span> }
                          </li>
                        }
                      </ul>
                    </sb-panel>
                  }
                </div>
              }
              <sb-panel heading="CV" data-testid="credit-cv">
                @if (credit.cv.has_cv) {
                  @if (preview(); as src) {
                    <iframe data-testid="cv-preview" class="cv-preview" title="CV preview" [src]="src"></iframe>
                  }
                  <div class="cv-actions">
                    <a data-testid="cv-download" class="cv-action" [href]="downloadUrl" download>Download CV</a>
                    <a data-testid="cv-open" class="cv-action" [href]="store.cvSrc()" target="_blank" rel="noopener">Open in new tab<span class="sr-only"> (opens in new tab)</span></a>
                  </div>
                  <p class="cv-updated">Updated {{ fmtDate(credit.cv.uploaded_at) }}</p>
                } @else {
                  <p class="cv-none">No CV uploaded yet</p>
                }
              </sb-panel>
            </div>
          }
        </sb-async>
      </div>
    </sb-page>
  `,
  styleUrl: './credit.component.scss',
})
export class CreditPage {
  /** `public`: rendered by sb-public-credit for a logged-out visitor; never
   *  shows an admin control, whoever the session store says is signed in. */
  readonly mode = input<'app' | 'public'>('app');

  protected readonly store = inject(CreditStore);
  private readonly session = inject(SessionStore);
  private readonly viewport = inject(ViewportService);
  private readonly sanitizer = inject(DomSanitizer);

  readonly isAdmin = computed(() => this.mode() === 'app' && this.session.isAdmin());

  protected readonly title = CREDIT_TITLE;
  protected readonly description = CREDIT_DESCRIPTION;
  protected readonly emptyTitle = EMPTY_TITLE;
  protected readonly downloadUrl = CREDIT_CV_DOWNLOAD_URL;
  protected readonly fmtDate = date;

  protected readonly view = computed(() => asyncInputs(
    { data: this.store.credit, loading: this.store.loading, error: () => loadErrorMessage(this.store.error()) },
    { isEmpty: isEmptyCredit },
  ));

  protected readonly hasIdentity = computed(() => {
    const credit = this.store.credit();
    return !!(credit?.name || credit?.headline || credit?.location || credit?.bio);
  });

  protected readonly contact = computed<ContactItem[]>(() => {
    const credit = this.store.credit();
    if (!credit) return [];
    const items: ContactItem[] = [];
    if (credit.email) items.push({ label: credit.email, href: mailtoHref(credit.email), external: false, note: null });
    if (credit.phone) items.push({ label: credit.phone, href: telHref(credit.phone), external: false, note: null });
    for (const link of credit.links) {
      const href = safeHttpsUrl(link.url);
      if (href) items.push({ label: link.label, href, external: true, note: href });
    }
    return items;
  });

  protected readonly hasAbout = computed(() => this.hasIdentity() || this.contact().length > 0);

  /** The preview's URL, or null on a phone (no iframe there, B2). An iframe
   *  src is a resource-URL context; this one may be trusted because it is the
   *  fixed CV path plus an encoded timestamp (CreditStore.cvSrc), never text
   *  from the profile. */
  protected readonly preview = computed<SafeResourceUrl | null>(() => {
    const src = this.store.cvSrc();
    return src && !this.viewport.isPhone() ? this.sanitizer.bypassSecurityTrustResourceUrl(src) : null;
  });

  constructor() {
    this.store.load();
  }
}

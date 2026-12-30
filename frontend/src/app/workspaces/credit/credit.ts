import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, input, signal, viewChild,
} from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';

import { CREDIT_CV_DOWNLOAD_URL } from '../../api/models';
import { CreditStore, isEmptyCredit } from '../../stores/credit.store';
import { SessionStore } from '../../stores/session.store';
import { ToastService } from '../../shell/toast.service';
import { Async, asyncInputs } from '../../ui/async';
import { Button } from '../../ui/button';
import { ViewportService } from '../../ui/breakpoints';
import { date } from '../../ui/format';
import { Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { CreditEditForm } from './credit-edit-form';
import { CvUpload } from './cv-upload';
import { loadErrorMessage, mailtoHref, safeHttpsUrl, telHref } from './credit-links';

export const CREDIT_TITLE = 'Credit';
/** Heads the left column's first card, so it shares the CV card's header baseline. */
export const ABOUT_HEADING = 'About';
export const CREDIT_DESCRIPTION = 'Who built this site, and how to reach them';
export const EMPTY_TITLE = 'This page has not been filled in yet';
export const CREDIT_SAVED = 'Credit page saved';
export const CV_UPLOADED = 'CV uploaded';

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
  imports: [Async, Button, CreditEditForm, CvUpload, Page, Panel],
  providers: [CreditStore],
  template: `
    <sb-page [heading]="title" [description]="description">
      <div page-primary class="credit">
        <sb-async
          [loading]="view().loading" [error]="view().error" [empty]="view().empty" [stale]="view().stale"
          emptyReason="no-data-yet" [emptyTitle]="emptyTitle" shape="panel" (retry)="store.load()"
          emptyWhen="It appears here once an admin adds details or a CV."
        >
          @if (store.credit(); as credit) {
            <div class="credit-grid" [class.split]="showAbout()">
              @if (showAbout()) {
                <div class="credit-about">
                  @if (editing()) {
                    <sb-panel heading="Edit details" data-testid="credit-editing">
                      <sb-credit-edit-form [credit]="credit" (saved)="onSaved()" (cancelled)="closeEdit()" />
                    </sb-panel>
                  } @else {
                    @if (isAdmin() && hasAbout()) {
                      <div class="credit-edit-bar">
                        <button sb-button #editButton type="button" data-testid="credit-edit" (click)="openEdit()">Edit</button>
                      </div>
                    }
                    @if (isAdmin() && !hasAbout()) {
                      <sb-panel [heading]="aboutHeading">
                        <p class="credit-empty-copy">{{ emptyTitle }}</p>
                        <button sb-button #addButton variant="primary" type="button" data-testid="credit-add-details" (click)="openEdit()">Add your details</button>
                      </sb-panel>
                    }
                    @if (hasIdentity()) {
                      <sb-panel [heading]="aboutHeading" data-testid="credit-identity">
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
                } @else if (!isAdmin()) {
                  <p class="cv-none">No CV uploaded yet</p>
                }
                @if (isAdmin()) {
                  <sb-cv-upload (uploaded)="onUploaded()" />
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
  private readonly toast = inject(ToastService);
  private readonly injector = inject(Injector);
  private readonly editButton = viewChild('editButton', { read: ElementRef });
  private readonly addButton = viewChild('addButton', { read: ElementRef });

  /** The admin's form is open in place of the identity and contact cards. */
  protected readonly editing = signal(false);

  // `!== 'public'`, never `=== 'app'`: the router's input binding sets `mode`
  // to undefined on the routed page, over its default.
  readonly isAdmin = computed(() => this.mode() !== 'public' && this.session.isAdmin());

  protected readonly title = CREDIT_TITLE;
  protected readonly description = CREDIT_DESCRIPTION;
  protected readonly emptyTitle = EMPTY_TITLE;
  protected readonly aboutHeading = ABOUT_HEADING;
  protected readonly downloadUrl = CREDIT_CV_DOWNLOAD_URL;
  protected readonly fmtDate = date;

  /** The admin never gets the empty state: an empty profile is where the
   *  admin starts (Add your details), not a dead end (spec v274 B2). */
  protected readonly view = computed(() => {
    const view = asyncInputs(
      { data: this.store.credit, loading: this.store.loading, error: () => loadErrorMessage(this.store.error()) },
      { isEmpty: isEmptyCredit },
    );
    return this.isAdmin() ? { ...view, empty: false } : view;
  });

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

  /** The left column: identity/contact, or for the admin Edit / Add your details. */
  protected readonly showAbout = computed(() => this.hasAbout() || this.isAdmin());

  /** The preview's URL, or null on a phone (no iframe there, B2). An iframe
   *  src is a resource-URL context; this one may be trusted because it is the
   *  fixed CV path plus an encoded timestamp (CreditStore.cvSrc), never text
   *  from the profile. */
  protected readonly preview = computed<SafeResourceUrl | null>(() => {
    const src = this.store.cvSrc();
    return src && !this.viewport.isPhone() ? this.sanitizer.bypassSecurityTrustResourceUrl(src) : null;
  });

  protected openEdit(): void {
    this.editing.set(true);
  }

  protected closeEdit(): void {
    this.editing.set(false);
    this.returnFocus();
  }

  protected onSaved(): void {
    this.toast.show(CREDIT_SAVED);
    this.closeEdit();
  }

  /** The store already holds the new file's metadata: the date, the preview
   *  URL and the links follow from it. Focus is the control's own job. */
  protected onUploaded(): void {
    this.toast.show(CV_UPLOADED);
  }

  /** Spec v274 B3: Save and Cancel hand focus back to Edit -- or to Add your
   *  details when the profile is still empty -- once it is rendered again. */
  private returnFocus(): void {
    afterNextRender(() => {
      const target = this.editButton() ?? this.addButton();
      (target?.nativeElement as HTMLElement | undefined)?.focus();
    }, { injector: this.injector });
  }

  constructor() {
    this.store.load();
  }
}

import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, OnInit, afterNextRender, computed, inject, input,
  output, signal, viewChild, viewChildren,
} from '@angular/core';

import { Credit, CreditLink, CreditProfileInput } from '../../api/models';
import { CreditStore, FieldProblem } from '../../stores/credit.store';
import { Button } from '../../ui/button';
import { TextArea, TextInput } from '../../ui/form-controls';

export const MAX_LINKS = 8;
const BIO_MAX = 2000;
const NAMED_FIELDS = new Set(['name', 'headline', 'location', 'bio', 'email', 'phone', 'links']);
const LINK_FIELD = /^links\.(\d+)\.(label|url)$/;

interface Focusable {
  focus(): void;
}

const orNull = (value: string): string | null => value.trim() || null;

/**
 * The admin's edit form for the Credit page (spec v274 B3). It replaces the
 * identity and contact cards while open; the page shows it only to the admin.
 *
 * Nothing typed is lost on a refused save: the fields are this component's own
 * signals and only a successful save closes it. Focus: the first field on open,
 * the field the server named after a refused save (the page returns it to Edit
 * on Save and Cancel).
 */
@Component({
  selector: 'sb-credit-edit-form',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, TextArea, TextInput],
  template: `
    <form class="edit" novalidate data-testid="credit-edit-form" aria-label="Edit the credit page" (submit)="submit($event)">
      <div class="edit-fields">
        <sb-text-input #nameField label="Name" name="name" autocomplete="name" [(value)]="name" [error]="errorFor('name')" />
        <sb-text-input #headlineField label="Headline" name="headline" [(value)]="headline" [error]="errorFor('headline')" />
        <sb-text-input #locationField label="Location" name="location" [(value)]="location" [error]="errorFor('location')" />
        <sb-textarea #bioField label="Bio" name="bio" [rows]="6" [maxlength]="bioMax" [(value)]="bio" [error]="errorFor('bio')" />
        <sb-text-input #emailField label="Email" name="email" autocomplete="email" [(value)]="email" [error]="errorFor('email')" />
        <sb-text-input #phoneField label="Phone" name="phone" autocomplete="tel" [(value)]="phone" [error]="errorFor('phone')" />
      </div>
      <fieldset class="links" [attr.aria-describedby]="errorFor('links') ? 'credit-links-error' : null">
        <legend class="links-legend">Links ({{ links().length }} of {{ maxLinks }})</legend>
        @for (link of links(); track $index; let i = $index) {
          <div class="link-row">
            <sb-text-input
              #linkLabel [label]="'Link ' + (i + 1) + ' label'" [value]="link.label"
              (valueChange)="setLink(i, 'label', $event)" [error]="errorFor('links.' + i + '.label')"
            />
            <sb-text-input
              #linkUrl [label]="'Link ' + (i + 1) + ' URL'" placeholder="https://" [value]="link.url"
              (valueChange)="setLink(i, 'url', $event)" [error]="errorFor('links.' + i + '.url')"
            />
            <button sb-button type="button" class="link-remove" [disabled]="store.saving()" [attr.aria-label]="'Remove link ' + (i + 1)" (click)="removeLink(i)">Remove</button>
          </div>
        }
        @if (errorFor('links'); as message) {
          <p class="links-error" id="credit-links-error">{{ message }}</p>
        }
        <button sb-button #addLinkButton type="button" class="link-add" [disabled]="links().length >= maxLinks" (click)="addLink()">Add link</button>
      </fieldset>
      @if (formError(); as message) {
        <p class="form-error" role="alert">{{ message }}</p>
      }
      <div class="edit-actions">
        <button sb-button variant="primary" type="submit" data-testid="credit-save" [loading]="store.saving()" [disabled]="store.saving()">Save</button>
        <button sb-button type="button" data-testid="credit-cancel" [disabled]="store.saving()" (click)="cancel()">Cancel</button>
      </div>
    </form>
  `,
  styleUrl: './credit-edit-form.component.scss',
})
export class CreditEditForm implements OnInit {
  readonly credit = input.required<Credit>();
  readonly saved = output<void>();
  readonly cancelled = output<void>();

  protected readonly store = inject(CreditStore);
  private readonly injector = inject(Injector);
  protected readonly bioMax = BIO_MAX;
  protected readonly maxLinks = MAX_LINKS;

  protected readonly name = signal('');
  protected readonly headline = signal('');
  protected readonly location = signal('');
  protected readonly bio = signal('');
  protected readonly email = signal('');
  protected readonly phone = signal('');
  protected readonly links = signal<CreditLink[]>([]);
  /** For each link row sent, the typed row it came from (empty rows are not sent). */
  private readonly sentRows = signal<number[]>([]);

  private readonly nameField = viewChild.required<TextInput>('nameField');
  private readonly headlineField = viewChild.required<TextInput>('headlineField');
  private readonly locationField = viewChild.required<TextInput>('locationField');
  private readonly bioField = viewChild.required<TextArea>('bioField');
  private readonly emailField = viewChild.required<TextInput>('emailField');
  private readonly phoneField = viewChild.required<TextInput>('phoneField');
  private readonly linkLabels = viewChildren<TextInput>('linkLabel');
  private readonly linkUrls = viewChildren<TextInput>('linkUrl');
  private readonly addLinkButton = viewChild.required('addLinkButton', { read: ElementRef });

  /** The store's problem with a link index moved from sent rows to typed rows. */
  private readonly problem = computed<FieldProblem | null>(() => {
    const problem = this.store.fieldError();
    const row = problem && LINK_FIELD.exec(problem.field);
    if (!problem || !row) return problem;
    const typed = this.sentRows()[Number(row[1])] ?? Number(row[1]);
    return { ...problem, field: `links.${typed}.${row[2]}` };
  });

  protected readonly formError = computed(() => {
    const problem = this.problem();
    return problem && !this.isNamed(problem.field) ? problem.message : null;
  });

  constructor() {
    afterNextRender(() => this.nameField().focus());
  }

  ngOnInit(): void {
    const credit = this.credit();
    this.name.set(credit.name ?? '');
    this.headline.set(credit.headline ?? '');
    this.location.set(credit.location ?? '');
    this.bio.set(credit.bio ?? '');
    this.email.set(credit.email ?? '');
    this.phone.set(credit.phone ?? '');
    this.links.set(credit.links.map((link) => ({ ...link })));
    this.store.clearFieldError();
  }

  protected errorFor(field: string): string | null {
    const problem = this.problem();
    return problem?.field === field ? problem.message : null;
  }

  protected setLink(index: number, key: keyof CreditLink, value: string): void {
    this.links.update((rows) => rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)));
  }

  /** Focus goes to the new row: the eighth one disables Add link. */
  protected addLink(): void {
    if (this.links().length >= MAX_LINKS) return;
    this.links.update((rows) => [...rows, { label: '', url: '' }]);
    this.focusAfterRender(() => this.linkLabels().at(-1));
  }

  /** A server error names a row by position, so removing a row drops it. */
  protected removeLink(index: number): void {
    this.store.clearFieldError();
    this.links.update((rows) => rows.filter((_, i) => i !== index));
    // The bottom row's Remove goes with it; higher up, the next one takes its place.
    if (index === this.links().length) this.focusAfterRender(() => this.addLinkButton().nativeElement);
  }

  private focusAfterRender(target: () => Focusable | undefined): void {
    afterNextRender(() => target()?.focus(), { injector: this.injector });
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    if (this.store.saving()) return;
    const { body, rows } = this.toInput();
    this.sentRows.set(rows);
    if (await this.store.save(body)) {
      this.saved.emit();
      return;
    }
    const problem = this.problem();
    if (problem) this.controlFor(problem.field)?.focus();
  }

  protected cancel(): void {
    this.store.clearFieldError();
    this.cancelled.emit();
  }

  private isNamed(field: string): boolean {
    return NAMED_FIELDS.has(field) || LINK_FIELD.test(field);
  }

  private toInput(): { body: CreditProfileInput; rows: number[] } {
    const rows: number[] = [];
    const links: CreditLink[] = [];
    this.links().forEach((link, index) => {
      const label = link.label.trim();
      const url = link.url.trim();
      if (!label && !url) return;
      rows.push(index);
      links.push({ label, url });
    });
    const body: CreditProfileInput = {
      name: orNull(this.name()), headline: orNull(this.headline()), location: orNull(this.location()),
      bio: orNull(this.bio()), email: orNull(this.email()), phone: orNull(this.phone()), links,
    };
    return { body, rows };
  }

  /** The control a field key names; `links` alone goes to the first row, or
   *  to Add link when there is none; null for a problem on the form. */
  private controlFor(field: string): Focusable | null {
    const fixed: Record<string, () => Focusable> = {
      name: () => this.nameField(),
      headline: () => this.headlineField(),
      location: () => this.locationField(),
      bio: () => this.bioField(),
      email: () => this.emailField(),
      phone: () => this.phoneField(),
      links: () => this.linkLabels()[0] ?? this.addLinkButton().nativeElement,
    };
    if (fixed[field]) return fixed[field]();
    const row = LINK_FIELD.exec(field);
    if (!row) return null;
    const list = row[2] === 'label' ? this.linkLabels() : this.linkUrls();
    return list[Number(row[1])] ?? null;
  }
}

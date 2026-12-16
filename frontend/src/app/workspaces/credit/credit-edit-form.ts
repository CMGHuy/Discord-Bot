import {
  ChangeDetectionStrategy, Component, OnInit, afterNextRender, computed, inject, input, output, signal, viewChild,
} from '@angular/core';

import { Credit, CreditProfileInput } from '../../api/models';
import { CreditStore, FieldProblem } from '../../stores/credit.store';
import { Button } from '../../ui/button';
import { TextArea, TextInput } from '../../ui/form-controls';

const BIO_MAX = 2000;
const NAMED_FIELDS = new Set(['name', 'headline', 'location', 'bio', 'email', 'phone']);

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
  protected readonly bioMax = BIO_MAX;

  protected readonly name = signal('');
  protected readonly headline = signal('');
  protected readonly location = signal('');
  protected readonly bio = signal('');
  protected readonly email = signal('');
  protected readonly phone = signal('');

  private readonly nameField = viewChild.required<TextInput>('nameField');
  private readonly headlineField = viewChild.required<TextInput>('headlineField');
  private readonly locationField = viewChild.required<TextInput>('locationField');
  private readonly bioField = viewChild.required<TextArea>('bioField');
  private readonly emailField = viewChild.required<TextInput>('emailField');
  private readonly phoneField = viewChild.required<TextInput>('phoneField');

  private readonly problem = computed<FieldProblem | null>(() => this.store.fieldError());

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
    this.store.clearFieldError();
  }

  protected errorFor(field: string): string | null {
    const problem = this.problem();
    return problem?.field === field ? problem.message : null;
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    if (this.store.saving()) return;
    if (await this.store.save(this.toInput())) {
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
    return NAMED_FIELDS.has(field);
  }

  private toInput(): CreditProfileInput {
    return {
      name: orNull(this.name()), headline: orNull(this.headline()), location: orNull(this.location()),
      bio: orNull(this.bio()), email: orNull(this.email()), phone: orNull(this.phone()),
      links: this.credit().links,
    };
  }

  /** The control a field key names, or null for a problem on the form. */
  private controlFor(field: string): Focusable | null {
    const fixed: Record<string, () => Focusable> = {
      name: () => this.nameField(),
      headline: () => this.headlineField(),
      location: () => this.locationField(),
      bio: () => this.bioField(),
      email: () => this.emailField(),
      phone: () => this.phoneField(),
    };
    return fixed[field]?.() ?? null;
  }
}

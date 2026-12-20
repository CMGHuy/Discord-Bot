import {
  ChangeDetectionStrategy, Component, DestroyRef, ElementRef, Injector, afterNextRender, computed, inject, output, signal,
  viewChild,
} from '@angular/core';

import { CreditStore, checkCvFile } from '../../stores/credit.store';
import { Button } from '../../ui/button';

/**
 * The admin's CV upload on the Credit page (spec v274 B3): a picker limited to
 * PDFs, the client-side check, an inline confirmation, a progress bar, and
 * focus back on the picker afterwards.
 *
 * The file input stays raw (primitives.spec RAW_CONTROL_ALLOWLIST): a picker
 * opens only from a real click on the real element. It lies transparent over
 * a label styled as a button, so a tap and keyboard focus both land on the
 * input, and the label draws the ring.
 */
@Component({
  selector: 'sb-cv-upload',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button],
  template: `
    <div class="cv-upload" data-testid="cv-upload">
      <label class="cv-pick" [class.disabled]="busy()">
        <input #picker class="cv-file" type="file" accept="application/pdf" [disabled]="busy()" (change)="onPick($event)" />
        <span>Upload new CV</span>
      </label>
      @if (pending(); as file) {
        <div #confirmGroup class="cv-confirm" role="group" tabindex="-1" aria-labelledby="cv-confirm-text">
          <p class="cv-confirm-text" id="cv-confirm-text">{{ file.name }} {{ replaces() ? 'replaces the current CV.' : 'becomes the CV.' }}</p>
          <div class="cv-confirm-actions">
            <button sb-button variant="primary" type="button" data-testid="cv-confirm" (click)="confirm()">Upload</button>
            <button sb-button type="button" data-testid="cv-cancel" (click)="cancel()">Cancel</button>
          </div>
        </div>
      }
      @if (store.uploadPercent() !== null) {
        <div class="cv-progress">
          <progress class="cv-progress-bar" max="100" [value]="store.uploadPercent()" aria-label="Uploading the CV"></progress>
          <span class="cv-progress-text">Uploading {{ store.uploadPercent() }}%</span>
        </div>
      }
      @if (problem(); as message) {
        <p class="cv-upload-error" role="alert">{{ message }}</p>
      }
    </div>
  `,
  styleUrl: './cv-upload.component.scss',
})
export class CvUpload {
  readonly uploaded = output<void>();

  protected readonly store = inject(CreditStore);
  private readonly injector = inject(Injector);
  private readonly destroyRef = inject(DestroyRef);
  private readonly picker = viewChild.required<ElementRef<HTMLInputElement>>('picker');
  private readonly confirmGroup = viewChild<ElementRef<HTMLElement>>('confirmGroup');

  /** A file that passed the client check and waits for the confirmation. */
  protected readonly pending = signal<File | null>(null);
  private readonly refusal = signal<string | null>(null);

  protected readonly busy = computed(() => this.store.uploadPercent() !== null);
  protected readonly replaces = computed(() => this.store.credit()?.cv.has_cv ?? false);
  protected readonly problem = computed(() => this.refusal() ?? this.store.uploadError());

  protected onPick(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    input.value = ''; // picking the same file again fires change again
    this.store.clearUploadError();
    if (!file) return;
    const refusal = checkCvFile(file);
    this.refusal.set(refusal);
    this.pending.set(refusal ? null : file);
    // Focus, not a live region: the question is read out and Upload is one Tab on.
    if (!refusal) afterNextRender(() => this.confirmGroup()?.nativeElement.focus(), { injector: this.injector });
  }

  protected async confirm(): Promise<void> {
    const file = this.pending();
    if (!file) return;
    this.pending.set(null);
    const stored = await this.store.upload(file);
    if (this.destroyRef.destroyed) return; // the page was left mid-upload
    if (stored) this.uploaded.emit();
    this.focusPicker();
  }

  protected cancel(): void {
    this.pending.set(null);
    this.focusPicker();
  }

  /** After the re-render: the input is disabled while an upload runs. */
  private focusPicker(): void {
    afterNextRender(() => this.picker().nativeElement.focus(), { injector: this.injector });
  }
}

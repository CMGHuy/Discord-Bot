import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  Signal,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';

import { Button } from './button';
import { FocusTrap } from './focus-trap';
import { DIALOG_CLOSING_EVENT } from './hint';
import { ControlRow } from './layout';
import { playExit } from './motion/exit';
import { MotionService } from './motion/motion.service';

export const HOLD_MS = 1200;
export const ARM_MS = 5000;
/** The stepped label that stands in for the fill under reduced motion. */
export const HOLD_STEPS = ['33%', '66%', 'done'] as const;
type HoldStep = (typeof HOLD_STEPS)[number];

/** v254 §2: "Confirm restart — press again". A blank or default "Confirm"
 *  label is not repeated. */
export function armedLabel(confirmLabel: string): string {
  const verb = confirmLabel.trim().toLowerCase();
  return verb === '' || verb === 'confirm' ? 'Confirm — press again' : `Confirm ${verb} — press again`;
}

/**
 * The gate in front of every destructive action — close, cancel, delete,
 * clear-open, the killswitch (the only caller that sets dangerVariant="danger").
 *
 * **`consequence` is required, and it is the point of the component.** Spec
 * v14: the dialog must name what is being destroyed, not ask "are you sure?".
 * These act on paper-trade history that has no undo and no backup, and "Are
 * you sure?" is answered yes reflexively by anyone who has seen it twice. A
 * sentence naming the specific trade, and what will not come back, is the only
 * part of this component doing any work. Making it a required input means a
 * call site cannot omit it and get a generic dialog.
 *
 * Built on `<dialog>`: the browser supplies the top layer, the backdrop, focus
 * trapping, the Escape key and the inert background. A div-plus-overlay
 * re-implements all five and typically gets focus trapping wrong.
 *
 * v254 §2: `requireHold` is required at every call site; a hold dialog confirms
 * by a 1.2s pointer hold or by two activations within 5s.
 */
@Component({
  selector: 'sb-confirm-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, ControlRow, FocusTrap],
  template: `
    <!-- v168 §3a: Cancel and Escape (cancel, prevented) play the fade-out
         first through requestClose(); the native close then emits once. -->
    <dialog #dialog class="elev-overlay" [class.sb-pop-in]="!closing()"
            (close)="onClosed()" (cancel)="onCancel($event)">
      <!-- Only present while open, so sbFocusTrap's constructor/ngOnDestroy
           pair runs on exactly open and close -- see focus-trap.ts. -->
      @if (open()) {
        <div sbFocusTrap>
          <h2>{{ title() }}</h2>
          <p class="consequence">{{ consequence() }}</p>

          <sb-control-row class="actions">
            <button #cancel class="cancel" sb-button variant="ghost" type="button" (click)="requestClose()">
              {{ cancelLabel() }}
            </button>
            <button
              class="confirm"
              [class.armed]="armed()"
              [attr.data-hold]="requireHold() ? '' : null"
              sb-button
              [variant]="destructive() ? dangerVariant() : 'primary'"
              type="button"
              [loading]="working()"
              [class.holding]="holding()"
              (click)="onConfirmClick($event)"
              (keydown)="onConfirmKeydown($event)"
              (pointerdown)="onHoldStart($event)"
              (pointermove)="onHoldMove($event)"
              (pointerup)="cancelHold()"
              (pointercancel)="cancelHold()"
              (pointerleave)="cancelHold()"
              (contextmenu)="onContextMenu($event)"
            >
              {{ armed() ? armedText() : confirmLabel() }}
              @if (fill()) {
                <span class="hold-fill" aria-hidden="true" [style.--hold]="holdProgress()"></span>
              }
              @if (!fill() && holdStep(); as step) {
                <span class="hold-step" aria-hidden="true">{{ step }}</span>
              }
            </button>
          </sb-control-row>
          <span class="arm-status sr-only" aria-live="polite">{{ armed() ? armedText() : '' }}</span>
        </div>
      }
    </dialog>
  `,
  styleUrl: './confirm-dialog.component.scss',
})
export class ConfirmDialog {
  readonly open = input(false);
  readonly title = input.required<string>();
  /** What this will do, named specifically. Not "Are you sure?" — see above. */
  readonly consequence = input.required<string>();
  readonly confirmLabel = input('Confirm');
  readonly cancelLabel = input('Cancel');
  /** Paints the confirm button in `dangerVariant`. Default true: everything
   *  routed through this dialog is destructive, and a caller that wants the
   *  primary variant should have to say so. */
  readonly destructive = input(true);
  /** Which danger paint a destructive confirm takes (v195 Phase 2,
   *  correction 6). `danger-quiet`, the default, is housekeeping: close,
   *  clear, restart, discard, delete. `danger`, the solid fill, is the
   *  killswitch's alone, so a halt never looks like housekeeping. Ignored
   *  when `destructive` is false. */
  readonly dangerVariant = input<'danger' | 'danger-quiet'>('danger-quiet');
  /** The command is in flight — the confirm button locks so it cannot be
   *  sent twice. */
  readonly working = input(false);
  /** Whether confirming takes a deliberate gesture (v254 §2). Required, so
   *  every call site states it. */
  readonly requireHold = input.required<boolean>();

  readonly confirmed = output<void>();
  readonly cancelled = output<void>();

  protected readonly closing = signal(false);
  private readonly armedState = signal(false);
  readonly armed: Signal<boolean> = this.armedState.asReadonly();
  protected readonly armedText = computed(() => armedLabel(this.confirmLabel()));

  private readonly holdProgressState = signal(0);
  /** The fill's target, 0..1: 1 as soon as a full-motion hold starts (CSS runs
   *  it over --dur-draw), or a third per reduced-motion step; 0 when idle. */
  readonly holdProgress: Signal<number> = this.holdProgressState.asReadonly();
  protected readonly holding = signal(false);
  protected readonly holdStep = signal<HoldStep | null>(null);

  private readonly motion = inject(MotionService);
  protected readonly fill = computed(() => this.requireHold() && this.motion.animate());
  private holdTimers: ReturnType<typeof setTimeout>[] = [];
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');
  // `read` because sb-button is a component: a bare ref yields its instance.
  private readonly cancelButton = viewChild('cancel', { read: ElementRef<HTMLButtonElement> });
  private readonly injector = inject(Injector);
  private cancelExit: () => void = () => undefined;
  private armTimer: ReturnType<typeof setTimeout> | null = null;
  private destroyed = false;

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      this.destroyed = true;
      this.clearTimers();
    });
    effect(() => {
      const element = this.dialog().nativeElement;
      // showModal() twice throws, and close() on a closed dialog fires a
      // spurious `close` event that would look like a cancellation.
      if (this.open() && !element.open) untracked(() => this.show(element));
      else if (!this.open() && element.open) untracked(() => this.hide(element));
    });
  }

  private show(element: HTMLDialogElement): void {
    this.stopExit();
    this.clearTimers();
    element.showModal();
    // Cancel is the safe default for Enter (v254 §2), whatever the DOM order.
    afterNextRender(() => this.cancelButton()?.nativeElement.focus(), { injector: this.injector });
  }

  private hide(element: HTMLDialogElement): void {
    this.clearTimers();
    element.close();
  }

  /** Cancel and Escape: one path, the fade-out first (v168 §3a). The
   *  `cancelled` output still comes from the dialog's own close event. */
  protected requestClose(): void {
    const element = this.dialog().nativeElement;
    if (this.closing() || !element.open) return;
    this.clearTimers();
    this.closing.set(true);
    // Hints inside close now, not after the fade (v194 A1; hint.ts).
    element.dispatchEvent(new Event(DIALOG_CLOSING_EVENT));
    this.cancelExit = playExit(element, 'sb-fade-out', this.motion.animate(), () => element.close());
  }

  protected onCancel(event: Event): void {
    event.preventDefault();
    this.requestClose();
  }

  protected onClosed(): void {
    this.stopExit();
    this.clearTimers();
    this.cancelled.emit();
  }

  /** A hold dialog leaves pointer clicks (detail >= 1) to the pointer hold;
   *  keyboard and assistive tech (detail 0) arm first, then confirm. */
  protected onConfirmClick(event: MouseEvent): void {
    if (!this.requireHold()) this.emitConfirmed();
    else if (event.detail !== 0) return;
    else if (this.armed()) this.emitConfirmed();
    else this.arm();
  }

  /** A held Enter auto-repeats its click (detail 0), which would arm and then
   *  confirm in one gesture. Other keys keep repeating, Tab included. */
  protected onConfirmKeydown(event: KeyboardEvent): void {
    if (event.repeat && (event.key === 'Enter' || event.key === ' ')) event.preventDefault();
  }

  /** The pointer path: the primary button held for HOLD_MS confirms. */
  protected onHoldStart(event: PointerEvent): void {
    if (event.button !== 0 || !this.requireHold() || this.working() || this.closing()) return;
    this.cancelHold();
    this.holding.set(true);
    if (this.motion.animate()) this.holdWithFill();
    else this.holdInSteps();
  }

  /** Touch captures the pointer implicitly, so sliding off the button fires no
   *  pointerleave until the lift: every move checks the position. */
  protected onHoldMove(event: PointerEvent): void {
    if (!this.holding()) return;
    const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const { clientX: x, clientY: y } = event;
    if (x < box.left || x > box.right || y < box.top || y > box.bottom) this.cancelHold();
  }

  protected cancelHold(): void {
    this.holdTimers.forEach((timer) => clearTimeout(timer));
    this.holdTimers = [];
    this.holding.set(false);
    this.holdProgressState.set(0);
    this.holdStep.set(null);
  }

  /** A long press on touch must not open the OS menu over a hold. */
  protected onContextMenu(event: Event): void {
    if (this.requireHold()) event.preventDefault();
  }

  private holdWithFill(): void {
    this.holdProgressState.set(1);
    this.holdTimers = [setTimeout(() => this.emitConfirmed(), HOLD_MS)];
  }

  private holdInSteps(): void {
    this.holdTimers = HOLD_STEPS.map((step, i) =>
      setTimeout(() => this.showStep(step, i + 1), (HOLD_MS / HOLD_STEPS.length) * (i + 1)),
    );
  }

  private showStep(step: HoldStep, count: number): void {
    this.holdStep.set(step);
    this.holdProgressState.set(count / HOLD_STEPS.length);
    // Confirming resets the hold, so the last label goes back up afterwards to
    // be painted; a release, a close or the next show takes it down.
    if (count === HOLD_STEPS.length && this.emitConfirmed()) this.holdStep.set(step);
  }

  private arm(): void {
    this.armedState.set(true);
    this.armTimer = setTimeout(() => this.clearTimers(), ARM_MS);
  }

  private clearTimers(): void {
    this.cancelHold();
    if (this.armTimer !== null) clearTimeout(this.armTimer);
    this.armTimer = null;
    this.armedState.set(false);
  }

  /** Returns whether `confirmed` was emitted. */
  private emitConfirmed(): boolean {
    this.clearTimers();
    if (this.destroyed || this.closing() || this.working()) return false;
    if (!this.dialog().nativeElement.open) return false;
    this.confirmed.emit();
    return true;
  }

  private stopExit(): void {
    this.cancelExit();
    this.cancelExit = () => undefined;
    this.closing.set(false);
  }
}

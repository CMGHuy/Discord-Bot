import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ConfirmDialog } from '../confirm-dialog';
import { confirmButton, confirmTwoStep } from './confirm';

@Component({
  imports: [ConfirmDialog],
  template: `
    <sb-confirm-dialog [open]="false" title="Other" consequence="Closed." [requireHold]="true" />
    <sb-confirm-dialog [open]="open()" title="Delete" consequence="Gone for good." confirmLabel="Delete"
      [requireHold]="hold()" (confirmed)="onConfirmed()" />
  `,
})
class TwoDialogs {
  readonly open = signal(true);
  readonly hold = signal(true);
  confirmed = 0;
  onConfirmed(): void { this.confirmed += 1; }
}

describe('confirm test helpers (v254)', () => {
  let fixture: ComponentFixture<TwoDialogs>;
  const root = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(TwoDialogs);
    fixture.detectChanges();
  });

  it('finds the confirm button of the open dialog only', () => {
    expect(confirmButton(root()).textContent!.trim()).toBe('Delete');
  });

  it('finds it from a dialog element as root too', () => {
    const dialog = root().querySelectorAll('sb-confirm-dialog dialog')[1];
    expect(confirmButton(dialog).textContent!.trim()).toBe('Delete');
  });

  it('throws a readable error when no dialog is open', () => {
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    expect(() => confirmButton(root())).toThrow(/no open sb-confirm-dialog/);
  });

  it('confirms a hold dialog through the two-step path, once', () => {
    confirmTwoStep(root(), fixture);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('refuses a dialog that does not require a hold', () => {
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    expect(() => confirmTwoStep(root(), fixture)).toThrow(/did not arm/);
  });
});

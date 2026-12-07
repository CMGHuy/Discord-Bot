import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ConfirmDialog } from '../confirm-dialog';
import { confirmButton, confirmTagsMissingHold, confirmTwoStep } from './confirm';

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

describe('confirmTagsMissingHold (v254 §2 gate)', () => {
  it('passes a tag with a bound requireHold, either value', () => {
    expect(confirmTagsMissingHold('a.ts', '<sb-confirm-dialog title="x" [requireHold]="true" />')).toEqual([]);
    expect(confirmTagsMissingHold('a.ts', '<sb-confirm-dialog\n  [requireHold]="false"\n  title="x"\n/>')).toEqual([]);
  });

  it('reports a missing binding with the line the tag starts on', () => {
    const src = 'template: `\n  <p>hi</p>\n  <sb-confirm-dialog\n    title="Restart"\n    (confirmed)="go()"\n  />\n`';
    expect(confirmTagsMissingHold('app/x.ts', src)).toEqual(['app/x.ts:3']);
  });

  it('reads past a ">" inside a quoted attribute value', () => {
    const src = '<sb-confirm-dialog (confirmed)="a > b && go()" [requireHold]="true" />\n'
      + '<sb-confirm-dialog [title]="n > 1 ? \'Delete them\' : \'Delete it\'" />';
    expect(confirmTagsMissingHold('y.ts', src)).toEqual(['y.ts:2']);
  });

  it('wants a binding, not a static attribute', () => {
    expect(confirmTagsMissingHold('z.ts', '<sb-confirm-dialog requireHold="true" title="x" />')).toEqual(['z.ts:1']);
  });

  it('reports every offender in one file and ignores the selector string', () => {
    const src = "selector: 'sb-confirm-dialog',\n<sb-confirm-dialog title=\"a\" />\n<sb-confirm-dialog title=\"b\"></sb-confirm-dialog>";
    expect(confirmTagsMissingHold('w.ts', src)).toEqual(['w.ts:2', 'w.ts:3']);
  });
});

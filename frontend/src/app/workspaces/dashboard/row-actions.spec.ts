import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { confirmButton, confirmTwoStep } from '../../ui/testing/confirm';

import { TradeRow } from '../../api/models';
import { RowActions } from './row-actions';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';

let role: Role = 'admin';
beforeEach(() => { role = 'admin'; installDialogPolyfill(); });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

function row(over: Partial<TradeRow> = {}): TradeRow {
  return {
    id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish',
    strategy: null, horizon: null, tier: null, badge: null,
    confidence_level: null, confidence_score: null, quality_score: null,
    entry: 100, stop_loss: 95, target: 110, target2: null,
    banked_fraction: null, banked_exit_price: null, banked_r: null,
    risk_reward: null, shares: 10, open_shares: 10, position_value: null,
    current_price: null, current_price_stale: false, exit_price: null, realized_pnl_amount: null,
    pnl_pct: null, r_multiple: null, held_hours: 1, opened_at: '2026-09-01T00:00:00Z',
    closed_at: null, has_note: false, today: false, created_at: null,
    trigger_price: null, follow_score: null, progress_pct: null, entry_pct: null,
    progress_band: null, blink_seconds: null, status_label: 'ACTIVE',
    target_is_banked_tp1: false, stop_kind: 'risk', bar_kind: 'none',
    floor_r: null, price_r: null, headroom_r: null, distance_to_trigger_r: null,
    bars_to_expiry: null, leg_index: 0, leg_total: 1,
    ...over,
  } as TradeRow;
}

let httpMock: HttpTestingController;

function mount(inputs: { row: TradeRow }): ComponentFixture<RowActions> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(),
      provideHttpClientTesting(),
    ],
  });
  signInAs(role);
  const f = TestBed.createComponent(RowActions);
  f.componentRef.setInput('row', inputs.row);
  f.detectChanges();
  httpMock = TestBed.inject(HttpTestingController);
  return f;
}

function openMenu(f: ComponentFixture<RowActions>): void {
  (f.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.trigger')!.click();
  f.detectChanges();
}

function items(f: ComponentFixture<RowActions>): string[] {
  openMenu(f);
  return [...(f.nativeElement as HTMLElement).querySelectorAll('[role="menuitem"]')]
    .map((b) => b.textContent!.trim());
}

function clickItem(f: ComponentFixture<RowActions>, label: string): void {
  const button = [...(f.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('[role="menuitem"]')]
    .find((b) => b.textContent!.trim() === label)!;
  button.click();
  f.detectChanges();
}

describe('row actions menu (v85 D13)', () => {
  it('offers close only on an open position', () => {
    expect(items(mount({ row: row({ status: 'ACTIVE' }) }))).toContain('Close position');
    expect(items(mount({ row: row({ status: 'PARTIAL' }) }))).toContain('Close position');
    expect(items(mount({ row: row({ status: 'PENDING' }) }))).not.toContain('Close position');
  });

  it('offers cancel only on a plan that has not filled', () => {
    expect(items(mount({ row: row({ status: 'PENDING' }) }))).toContain('Cancel plan');
    expect(items(mount({ row: row({ status: 'ACTIVE' }) }))).not.toContain('Cancel plan');
  });

  it('never offers delete, because the backend refuses it for plans', () => {
    for (const status of ['ACTIVE', 'PENDING', 'PARTIAL', 'CLOSED', 'CANCELLED']) {
      expect(items(mount({ row: row({ status }) })).join(' ')).not.toContain('Delete');
    }
  });

  it('always offers the note, whatever the status', () => {
    for (const status of ['ACTIVE', 'PENDING', 'CLOSED']) {
      expect(items(mount({ row: row({ status }) }))).toContain('Add note');
    }
  });

  it('posts a close and tells the page to refetch', () => {
    const f = mount({ row: row({ status: 'ACTIVE', id: 'p1' }) });
    let done = 0;
    f.componentInstance.done.subscribe(() => (done += 1));
    openMenu(f);
    clickItem(f, 'Close position');
    confirmTwoStep(f.nativeElement, f);

    const req = httpMock.expectOne('/api/v1/trades/p1/close');
    expect(req.request.method).toBe('POST');
    req.flush({});
    expect(done).toBe(1);
  });
});

const host = (f: ComponentFixture<unknown>) => f.nativeElement as HTMLElement;
const dialog = (f: ComponentFixture<unknown>) => host(f).querySelector<HTMLDialogElement>('sb-confirm-dialog dialog[open]');

function choose(status: string, label: string): ComponentFixture<RowActions> {
  const f = mount({ row: row({ status }) });
  openMenu(f);
  clickItem(f, label);
  return f;
}

describe('row actions confirm (v254 final review: hold for close and cancel)', () => {
  for (const [status, label, title, verb] of [
    ['ACTIVE', 'Close position', 'Close trade', 'close'],
    ['PENDING', 'Cancel plan', 'Cancel plan', 'cancel'],
  ] as const) {
    it(`sends nothing on the "${label}" menu click, and names the trade in a hold dialog`, () => {
      const f = choose(status, label);
      httpMock.expectNone(() => true);
      expect(dialog(f)!.querySelector('h2')!.textContent!.trim()).toBe(title);
      expect(dialog(f)!.querySelector('.consequence')!.textContent).toContain('AAPL');
      expect(confirmButton(host(f)).hasAttribute('data-hold')).toBe(true);
    });

    it(`sends ${verb} only after the confirm, then closes the dialog and emits done`, () => {
      const f = choose(status, label);
      let done = 0;
      f.componentInstance.done.subscribe(() => (done += 1));
      confirmTwoStep(host(f), f);
      httpMock.expectOne(`/api/v1/trades/p1/${verb}`).flush({});
      f.detectChanges();
      expect(done).toBe(1);
      expect(dialog(f)).toBeNull();
    });
  }

  it('emits done on a refused command too (unchanged)', () => {
    const f = choose('ACTIVE', 'Close position');
    let done = 0;
    f.componentInstance.done.subscribe(() => (done += 1));
    confirmTwoStep(host(f), f);
    httpMock.expectOne('/api/v1/trades/p1/close').flush({}, { status: 409, statusText: 'Conflict' });
    expect(done).toBe(1);
  });

  it('sends nothing on Cancel', async () => {
    const f = choose('ACTIVE', 'Close position');
    let done = 0;
    f.componentInstance.done.subscribe(() => (done += 1));
    dialog(f)!.querySelector<HTMLButtonElement>('button.cancel')!.click();
    await f.whenStable();
    f.detectChanges();
    expect(dialog(f)).toBeNull();
    httpMock.expectNone(() => true);
    expect(done).toBe(0);
  });

  it('keeps the dialog when the same trade is refreshed', () => {
    const f = choose('ACTIVE', 'Close position');
    f.componentRef.setInput('row', row({ status: 'PARTIAL', current_price: 111 }));
    f.detectChanges();
    confirmTwoStep(host(f), f);
    httpMock.expectOne('/api/v1/trades/p1/close').flush({});
  });

  for (const [what, next] of [
    ['becomes another trade', row({ id: 'p2', ticker: 'PLTR' })],
    ['can no longer be closed', row({ status: 'CLOSED' })],
  ] as const) {
    it(`drops the dialog and sends nothing when the row ${what}`, () => {
      const f = choose('ACTIVE', 'Close position');
      const confirm = confirmButton(host(f));
      confirm.click(); // arm
      f.componentRef.setInput('row', next);
      confirm.click(); // before any render
      f.detectChanges();
      expect(dialog(f)).toBeNull();
      httpMock.expectNone(() => true);
      f.componentRef.setInput('row', row()); // and it does not come back
      f.detectChanges();
      expect(dialog(f)).toBeNull();
    });
  }

  it('sends and emits nothing once destroyed with the dialog open', () => {
    const f = choose('ACTIVE', 'Close position');
    let done = 0;
    f.componentInstance.done.subscribe(() => (done += 1));
    const confirm = confirmButton(host(f));
    confirm.click(); // arm
    f.destroy();
    confirm.click();
    httpMock.expectNone(() => true);
    expect(done).toBe(0);
  });
});

@Component({
  imports: [RowActions],
  template: `
    <!-- eslint-disable-next-line @angular-eslint/template/interactive-supports-focus -- stands in for a row: it only listens -->
    <div (click)="note('click')" (keydown)="onKey($event)" (touchstart)="note('touchstart')"
         (touchmove)="note('touchmove')" (touchend)="note('touchend')">
      <sb-row-actions [row]="trade" />
    </div>`,
})
class Around {
  readonly trade = row();
  readonly heard: string[] = [];
  readonly escapes: boolean[] = [];
  note(what: string): void { this.heard.push(what); }
  onKey(event: KeyboardEvent): void {
    this.note(`keydown ${event.key}`);
    if (event.key === 'Escape') this.escapes.push(event.defaultPrevented);
  }
}

describe('row actions inside a row, a drawer or a pane (v254 final review)', () => {
  function around() {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    signInAs('admin');
    const f = TestBed.createComponent(Around);
    f.detectChanges();
    const q = (selector: string) => host(f).querySelector<HTMLElement>(selector)!;
    const press = (selector: string) => { q(selector).click(); f.detectChanges(); };
    const key = (target: Element, name: string) => {
      const event = new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true });
      target.dispatchEvent(event);
      f.detectChanges();
      return event;
    };
    return { q, press, key, page: f.componentInstance };
  }

  it('lets nothing from the confirm dialog reach the row or the drawer around it', () => {
    const { q, press, key, page } = around();
    press('.trigger');
    press('[role="menuitem"]');
    page.heard.length = 0;
    const inside = q('sb-confirm-dialog .consequence');
    inside.click();
    q('sb-confirm-dialog dialog').click();
    for (const name of ['ArrowRight', 'Enter', 'Escape']) key(inside, name);
    for (const type of ['touchstart', 'touchmove', 'touchend']) inside.dispatchEvent(new Event(type, { bubbles: true }));
    press('sb-confirm-dialog button.confirm');
    expect(page.heard).toEqual([]);
  });

  for (const from of ['.trigger', '[role="menuitem"]']) {
    it(`spends Escape on the open menu alone (from ${from})`, () => {
      const { q, press, key, page } = around();
      press('.trigger');
      expect(key(q(from), 'Escape').defaultPrevented).toBe(true);
      expect(page.escapes).toEqual([true]);
      expect(q('[role="menu"]')).toBeNull();
      expect(key(q('.trigger'), 'Escape').defaultPrevented).toBe(false);
    });
  }
});

describe('row actions for a viewer (v207)', () => {
  it('offers the admin the trigger and its commands (unchanged)', () => {
    const f = mount({ row: row({ status: 'ACTIVE' }) });
    expect((f.nativeElement as HTMLElement).querySelector('.trigger')).not.toBeNull();
    expect(items(f)).toContain('Close position');
  });

  it('renders nothing at all for a viewer, on any status', () => {
    role = 'viewer';
    for (const status of ['ACTIVE', 'PARTIAL', 'PENDING', 'CLOSED']) {
      const host = mount({ row: row({ status }) }).nativeElement as HTMLElement;
      expect(host.querySelector('button')).toBeNull();
      expect(host.querySelector('[role="menu"]')).toBeNull();
      expect(host.textContent!.trim()).toBe('');
    }
    httpMock.expectNone(() => true);
  });
});

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Component, Type, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService } from '../routing/page-memory.service';
import { RouteTitleService } from '../routing/route-title.service';
import { focusWorkspaceHeading } from '../shell/route-focus';
import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { Button } from './button';
import { ConfirmDialog } from './confirm-dialog';
import { Page } from './page';
import { componentCss, ruleBody } from './testing/component-css';

@Component({
  imports: [Page],
  template: `
    <sb-page>
      <span page-actions class="probe-action">Export</span>
      <div page-scope class="probe-scope">Scope</div>
      <div page-kpis class="probe-kpis">KPIs</div>
      <div page-primary class="probe-primary">Primary</div>
      <div page-secondary class="probe-secondary">A</div>
      <div page-secondary class="probe-secondary">B</div>
    </sb-page>
  `,
})
class EverySlot {}

@Component({
  imports: [Page],
  template: `
    <sb-page>
      <div page-primary class="probe-primary">Heat</div>
    </sb-page>
  `,
})
class PrimaryOnly {}

@Component({ imports: [Page], template: `<sb-page />` })
class RouteTitled {}

@Component({
  imports: [Page, Button, ConfirmDialog],
  template: `
    <sb-page>
      <button sb-button variant="danger-quiet" type="button" page-actions class="restart" (click)="asking.set(true)">
        Restart bot
      </button>
      <div page-primary>Logs</div>
      <sb-confirm-dialog
        [open]="asking()"
        title="Restart the bot?"
        [requireHold]="false"
        consequence="Scans stop until it is back."
        confirmLabel="Restart"
        dangerVariant="danger-quiet"
        (confirmed)="onConfirmed()"
        (cancelled)="asking.set(false)"
      />
    </sb-page>
  `,
})
class WithDestructive {
  readonly asking = signal(false);
  confirmed = 0;
  onConfirmed(): void {
    this.confirmed += 1;
    this.asking.set(false);
  }
}

@Component({
  imports: [Page],
  template: `<header class="topbar"><h1 class="bar-title">Trades</h1></header>
    <main class="workspace"><sb-page><div page-primary>Table</div></sb-page></main>`,
})
class UnderTheBar {}

/** v252: the page's compiled CSS, wherever it lives. */
const pageCss = componentCss('app/ui/page.ts');

describe('sb-page (v195 Phase 4)', () => {
  beforeAll(() => installDialogPolyfill());

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  async function render<T>(host: Type<T>): Promise<{ fixture: ComponentFixture<T>; el: HTMLElement }> {
    const fixture = TestBed.createComponent(host);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }

  it('draws no h1: the bar heads the page (v277 §3.1)', async () => {
    TestBed.inject(RouteTitleService).set('Risk');
    const { el } = await render(RouteTitled);
    expect(el.querySelector('h1, .title, p.description')).toBeNull();
    expect(el.textContent).not.toContain('Risk');
  });

  it('takes no heading input and reads no title service; its source writes no h1 (v278 gate A1)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/page.ts'), 'utf8');
    expect(source).not.toContain('<h1');
    expect(source).not.toMatch(/heading = input|RouteTitleService/);
    expect(pageCss).not.toMatch(/(^|\s)\.title\s*\{/);
  });

  it('aligns the as-of line and the actions on one baseline, not their top edges', async () => {
    const { el } = await render(EverySlot);
    const bar = el.querySelector<HTMLElement>('sb-page header.bar')!;
    expect(getComputedStyle(bar).alignItems).toBe('baseline');
  });

  it('keeps the baseline header when there are no actions', async () => {
    const { el } = await render(RouteTitled);
    expect(getComputedStyle(el.querySelector<HTMLElement>('header.bar')!).alignItems).toBe('baseline');
    expect(el.querySelector('header.bar .actions')!.children).toHaveLength(0);
  });

  it('projects each slot into its own region, in the spec order', async () => {
    const { el } = await render(EverySlot);
    const page = el.querySelector('sb-page')!;
    expect([...page.children].map((child) => child.classList[0])).toEqual(['bar', 'scope', 'kpis', 'primary', 'secondary']);
    expect(page.querySelector('header.bar > .actions > .probe-action')).not.toBeNull();
    expect(page.querySelector('.scope > .probe-scope')).not.toBeNull();
    expect(page.querySelector('.kpis > .probe-kpis')).not.toBeNull();
    expect(page.querySelector('.primary > .probe-primary')).not.toBeNull();
    expect(page.querySelectorAll('.secondary > .probe-secondary')).toHaveLength(2);
  });

  it('takes no space for an empty slot', async () => {
    const { el } = await render(PrimaryOnly);
    const page = el.querySelector('sb-page')!;
    for (const name of ['actions', 'scope', 'kpis', 'secondary']) {
      expect(page.querySelector(`.${name}`)!.matches(':empty'), name).toBe(true);
    }
    expect(page.querySelector('.primary')!.matches(':empty')).toBe(false);
    expect(ruleBody(pageCss, '.slot:empty')).toBe('display: none;');
  });

  it('opts into two secondary columns on a landscape tablet (640px+) only when asked', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/page.ts'), 'utf8');
    expect(source).toContain("'[class.secondary-tablet]': 'secondaryFromTablet()'");
    expect(pageCss).toMatch(/@media \(min-width: 640px\) and \(orientation: landscape\) \{\s*:host\(\.secondary-tablet\) \.secondary \{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);\s*\}/);
  });

  it('lays the secondary grid out in two columns from lg (1440px) and one below', () => {
    expect(pageCss).toMatch(/\.secondary \{[^}]*grid-template-columns: minmax\(0, 1fr\);/);
    expect(pageCss).toMatch(/@media \(min-width: 1440px\) \{\s*\.secondary \{\s*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\);\s*\}/);
  });

  it('keeps a destructive action in the header and opens the confirm dialog from it', async () => {
    const { fixture, el } = await render(WithDestructive);
    const restart = el.querySelector<HTMLButtonElement>('sb-page header.bar .actions button.restart')!;
    expect(restart.classList).toContain('danger-quiet');
    const dialog = el.querySelector('dialog')!;
    expect(dialog.hasAttribute('open')).toBe(false);

    restart.click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(dialog.hasAttribute('open')).toBe(true);
    const confirm = [...dialog.querySelectorAll<HTMLButtonElement>('button')]
      .find((button) => button.textContent!.trim() === 'Restart')!;
    expect(confirm.classList).toContain('danger-quiet');

    confirm.click();
    fixture.detectChanges();
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('projects anything without a slot after the grid, so dialogs need no slot of their own', async () => {
    const { el } = await render(WithDestructive);
    const page = el.querySelector('sb-page')!;
    expect(page.lastElementChild!.tagName.toLowerCase()).toBe('sb-confirm-dialog');
  });

  it('paints no surface of its own: the panels inside it do', () => {
    expect(pageCss).toContain('.slot:empty');
    expect(pageCss).not.toMatch(/background|box-shadow|border:/);
  });

  it('reserves the "as of" line inside the heading, its only child (v249, v277 §3.1)', async () => {
    const { el } = await render(RouteTitled);
    const heading = el.querySelector('header.bar .heading')!;
    expect([...heading.children].map((child) => child.tagName.toLowerCase())).toEqual(['sb-as-of-mark']);
    expect(heading.querySelector('sb-as-of-mark .as-of .as-of-live')!.getAttribute('aria-live')).toBe('polite');
    expect(el.querySelectorAll('sb-as-of-mark')).toHaveLength(1);
  });

  it('shows the mark of a page served from memory in the heading (v249)', async () => {
    const { el, fixture } = await render(RouteTitled);
    TestBed.inject(PageMemoryService).showServed('/risk', Date.parse('2026-11-26T14:07:00Z'));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.querySelector('header.bar .heading .as-of-text')!.textContent).toContain('· updating');
  });

  it("leaves route focus to the bar's h1: the page has none (v277 §3.1)", async () => {
    const { el } = await render(UnderTheBar);
    focusWorkspaceHeading(document);
    expect(document.activeElement).toBe(el.querySelector('header.topbar h1'));
  });

  it("moves focus to the bar's h1 before the as-of mark's Retry runs (v269, v277 §3.1)", async () => {
    let focusedAtRetry: Element | null = null;
    const retry = vi.fn(() => { focusedAtRetry = document.activeElement; });
    TestBed.overrideProvider(PageLoader, { useValue: { retry } });
    const { el, fixture } = await render(UnderTheBar);
    const memory = TestBed.inject(PageMemoryService);
    memory.showServed('/trades', Date.parse('2026-11-26T14:07:00Z'));
    memory.settleServed('/trades', false);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('sb-as-of-mark button.retry')!.click();
    const h1 = el.querySelector<HTMLElement>('header.topbar h1')!;
    expect(h1.matches(':focus')).toBe(true);
    expect(focusedAtRetry).toBe(h1);
    expect(retry).toHaveBeenCalledTimes(1);
  });
});

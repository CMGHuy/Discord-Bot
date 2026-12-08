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
    <sb-page heading="Risk" description="Open exposure against the cap">
      <div page-primary class="probe-primary">Heat</div>
    </sb-page>
  `,
})
class PrimaryOnly {}

@Component({ imports: [Page], template: `<sb-page />` })
class RouteTitled {}

@Component({
  imports: [Page],
  template: `<main class="workspace"><sb-page><div page-primary>Table</div></sb-page></main>`,
})
class InWorkspace {}

@Component({
  imports: [Page],
  template: `<main class="workspace"><sb-page heading="Leaving" /><sb-page heading="Arriving" /></main>`,
})
class TwoPages {}

@Component({
  imports: [Page, Button, ConfirmDialog],
  template: `
    <sb-page heading="System">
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

  it("renders the page's one h1 from the route title, and the route subtitle as its description", async () => {
    TestBed.inject(RouteTitleService).set('Risk', 'Open exposure against the cap');
    const { el } = await render(RouteTitled);
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('header.bar .heading h1.title')!.textContent!.trim()).toBe('Risk');
    expect(el.querySelector('.description')!.textContent!.trim()).toBe('Open exposure against the cap');
  });

  it('aligns the h1 and the actions on one baseline, not their top edges', async () => {
    const { el } = await render(EverySlot);
    const bar = el.querySelector<HTMLElement>('sb-page header.bar')!;
    expect(getComputedStyle(bar).alignItems).toBe('baseline');
  });

  it('keeps the baseline header when there are no actions', async () => {
    TestBed.inject(RouteTitleService).set('Versions', null);
    const { el } = await render(RouteTitled);
    expect(getComputedStyle(el.querySelector<HTMLElement>('header.bar')!).alignItems).toBe('baseline');
    expect(el.querySelector('header.bar .actions')!.children).toHaveLength(0);
  });

  it('lets the heading and description inputs win over the route', async () => {
    TestBed.inject(RouteTitleService).set('Something else', 'Another line');
    const { el } = await render(PrimaryOnly);
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Risk');
    expect(el.querySelector('.description')!.textContent!.trim()).toBe('Open exposure against the cap');
  });

  it('renders no description element when there is none', async () => {
    TestBed.inject(RouteTitleService).set('Versions', null);
    const { el } = await render(RouteTitled);
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Versions');
    expect(el.querySelector('.description')).toBeNull();
  });

  it('follows the route title when it changes', async () => {
    const titles = TestBed.inject(RouteTitleService);
    titles.set('Trades', null);
    const { fixture, el } = await render(RouteTitled);
    titles.set('Calendar', 'Every trading day');
    fixture.detectChanges();
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Calendar');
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

  it('is the heading route focus lands on inside the workspace', async () => {
    TestBed.inject(RouteTitleService).set('Trades', null);
    const { el } = await render(InWorkspace);
    focusWorkspaceHeading(document);
    const heading = el.querySelector('sb-page h1')!;
    expect(document.activeElement).toBe(heading);
    expect(heading.getAttribute('tabindex')).toBe('-1');
  });

  it('paints no surface of its own: the panels inside it do', () => {
    expect(pageCss).toContain('.slot:empty');
    expect(pageCss).not.toMatch(/background|box-shadow|border:/);
  });

  it('reserves the "as of" line directly under the h1, inside the heading (v249)', async () => {
    TestBed.inject(RouteTitleService).set('Risk', 'Open exposure against the cap');
    const { el } = await render(RouteTitled);
    const heading = el.querySelector('header.bar .heading')!;
    expect([...heading.children].map((child) => child.tagName.toLowerCase())).toEqual(['h1', 'sb-as-of-mark', 'p']);
    expect(heading.querySelector('sb-as-of-mark .as-of .as-of-live')!.getAttribute('aria-live')).toBe('polite');
    expect(el.querySelectorAll('sb-as-of-mark')).toHaveLength(1);
  });

  it('shows the mark of a page served from memory in the heading (v249)', async () => {
    TestBed.inject(RouteTitleService).set('Risk', null);
    const { el, fixture } = await render(RouteTitled);
    TestBed.inject(PageMemoryService).showServed('/risk', Date.parse('2026-11-26T14:07:00Z'));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.querySelector('header.bar .heading .as-of-text')!.textContent).toContain('· updating');
    expect(el.querySelector('h1')!.textContent!.trim()).toBe('Risk');
  });

  async function failMark(fixture: ComponentFixture<unknown>): Promise<void> {
    const memory = TestBed.inject(PageMemoryService);
    memory.showServed('/trades', Date.parse('2026-11-26T14:07:00Z'));
    memory.settleServed('/trades', false);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  it("moves focus to its own page's title before the as-of mark's Retry runs (v269)", async () => {
    let focusedAtRetry: Element | null = null;
    const retry = vi.fn(() => { focusedAtRetry = document.activeElement; });
    TestBed.overrideProvider(PageLoader, { useValue: { retry } });
    TestBed.inject(RouteTitleService).set('Trades', null);
    const { el, fixture } = await render(InWorkspace);
    await failMark(fixture);
    el.querySelector<HTMLButtonElement>('sb-as-of-mark button.retry')!.click();
    const h1 = el.querySelector<HTMLElement>('sb-page h1')!;
    expect(h1.tabIndex).toBe(-1);
    expect(h1.matches(':focus')).toBe(true);
    expect(focusedAtRetry).toBe(h1);
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("focuses the mark's own page title, never another page's during a transition (v269)", async () => {
    TestBed.overrideProvider(PageLoader, { useValue: { retry: vi.fn() } });
    const { el, fixture } = await render(TwoPages);
    await failMark(fixture);
    const pages = el.querySelectorAll('sb-page');
    pages[1].querySelector<HTMLButtonElement>('sb-as-of-mark button.retry')!.click();
    expect(document.activeElement).toBe(pages[1].querySelector('h1'));
    expect(pages[0].querySelector('h1')!.hasAttribute('tabindex')).toBe(false);
  });
});

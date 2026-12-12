import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { PageSpec } from './data-table/data-table.types';
import { PaginationComponent } from './pagination';
import { componentCss } from './testing/component-css';

const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/pagination.ts'), 'utf8');
/** v252: the pager's compiled CSS, wherever it lives. */
const SOURCE_CSS = componentCss('app/ui/pagination.ts');

/* NG39 — the pager. Every assertion here is really about one thing: the
 * numbers come from `total`, which is the post-filter pre-slice count, and
 * never from anything the pager can see on screen.
 */

@Component({
  imports: [PaginationComponent],
  template: `<sb-pagination [pagination]="spec()" (pageChange)="pages.push($event)" />`,
})
class Host {
  readonly spec = signal<PageSpec>({ total: 90, page: 1, perPage: 25 });
  readonly pages: number[] = [];
}

describe('PaginationComponent', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = (): HTMLElement => fixture.nativeElement;
  const buttons = () => [...el().querySelectorAll('button')] as HTMLButtonElement[];
  const range = () => el().querySelector('.range')!.textContent!.trim();

  it('keeps a row count visible when everything fits on one page', () => {
    host.spec.set({ total: 12, page: 1, perPage: 25 });
    fixture.detectChanges();

    expect(range()).toBe('12 rows');
    expect(buttons()).toHaveLength(0);
  });

  it('counts pages from the total, not from the rows on screen', () => {
    expect(el().querySelector('.of')!.textContent).toContain('/ 4');
  });

  it('shows the range of the current page', () => {
    expect(range()).toBe('1–25 of 90');

    host.spec.set({ total: 90, page: 3, perPage: 25 });
    fixture.detectChanges();
    expect(range()).toBe('51–75 of 90');
  });

  // Merged (v268) from "clamps the last page to the total rather than overshooting it" and
  // "survives a perPage of zero without dividing by it".
  it.each([
    { case: 'clamps the last page to the total rather than overshooting it', spec: { total: 90, page: 4, perPage: 25 }, expected: '76–90 of 90' },
    { case: 'survives a perPage of zero without dividing by it', spec: { total: 90, page: 1, perPage: 0 }, expected: '90 rows' },
  ])('range: $case', ({ spec, expected }) => {
    host.spec.set(spec);
    fixture.detectChanges();

    expect(range()).toBe(expected);
  });

  it('emits the target page', () => {
    buttons()[2].click();
    expect(host.pages).toEqual([2]);

    host.spec.set({ total: 90, page: 2, perPage: 25 });
    fixture.detectChanges();
    buttons()[1].click();
    expect(host.pages).toEqual([2, 1]);
  });

  it('disables previous on the first page and next on the last', () => {
    expect(buttons()[0].disabled).toBe(true);
    expect(buttons()[2].disabled).toBe(false);

    host.spec.set({ total: 90, page: 4, perPage: 25 });
    fixture.detectChanges();
    expect(buttons()[0].disabled).toBe(false);
    expect(buttons()[2].disabled).toBe(true);
  });

  it('emits nothing when a disabled end is clicked anyway', () => {
    buttons()[0].click();
    expect(host.pages).toEqual([]);
  });
});

describe('PaginationComponent touch sizing (v80 D4)', () => {
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  /** A selector list may break after any comma (prettier does, in the .scss). */
  const rule = (selector: string) => SOURCE_CSS.match(new RegExp(`${esc(selector).replace(/, /g, ',\\s*')}\\s*\\{[^}]*\\}`))?.[0] ?? '';
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('sizes pager buttons from --control-h', () => { expect(rule('button')).toContain('min-height: var(--control-h)'); expect(rule('button')).toContain('min-width: var(--control-h)'); });
  it('sizes page jump and rows select with touch text', () => { const r = rule('.per-page select, .jump'); expect(r).toContain('height: var(--control-h)'); expect(r).toContain('font-size: var(--text-control)'); });
  it('labels rows in the shared label style', () => { const f = TestBed.createComponent(PaginationComponent); f.componentRef.setInput('pagination', { page: 1, perPage: 25, total: 100 }); f.componentRef.setInput('showPerPage', true); f.detectChanges(); expect((f.nativeElement as HTMLElement).querySelector('.per-page .sb-label')!.textContent!.trim()).toBe('Rows'); });
  it('never prints readable text in divider grey', () => expect(`${SOURCE}\n${SOURCE_CSS}`).not.toContain('--text-faint'));
});

// --- SR15: the per-page selector -----------------------------------------

describe('PaginationComponent per-page selector', () => {
  function build(perPage: number, total: number, showPerPage: boolean) {
    const f = TestBed.createComponent(PaginationComponent);
    f.componentRef.setInput('pagination', { page: 1, perPage, total });
    f.componentRef.setInput('showPerPage', showPerPage);
    f.detectChanges();
    return f;
  }

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('is absent unless the table opts in', () => {
    const el = build(25, 100, false).nativeElement as HTMLElement;
    expect(el.querySelector('select')).toBeNull();
  });

  it('offers 5 / 10 / 20 / 50 / 100 / All', () => {
    const el = build(25, 100, true).nativeElement as HTMLElement;
    const options = [...el.querySelectorAll('option')].map((o) => o.textContent!.trim());
    expect(options).toEqual(['5', '10', '20', '50', '100', 'All']);
  });

  it('sits in the same bar as the page controls', () => {
    const el = build(10, 100, true).nativeElement as HTMLElement;
    const bar = el.querySelector('.bar')!;
    expect(bar.querySelector('.per-page select')).not.toBeNull();
    expect(bar.querySelector('.nav button')).not.toBeNull();
  });

  it('marks a capped All on a server-paged table', () => {
    const f = TestBed.createComponent(PaginationComponent);
    f.componentRef.setInput('pagination', { page: 1, perPage: 200, total: 1340 });
    f.componentRef.setInput('showPerPage', true);
    f.componentRef.setInput('perPageChoice', 0);
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('.range')!.textContent!.trim()).toBe('1–200 of 1340 (capped)');
    expect((el.querySelector('select') as HTMLSelectElement).value).toBe('0');
  });

  it('does not say capped when everything fits', () => {
    const f = TestBed.createComponent(PaginationComponent);
    f.componentRef.setInput('pagination', { page: 1, perPage: 200, total: 150 });
    f.componentRef.setInput('perPageChoice', 0);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).textContent).not.toContain('capped');
  });

  it('emits 0 for All', () => {
    const f = build(25, 100, true);
    const emitted: number[] = [];
    f.componentInstance.perPageChange.subscribe((v: number) => emitted.push(v));
    const select = (f.nativeElement as HTMLElement).querySelector('select')!;
    (select as HTMLSelectElement).value = '0';
    select.dispatchEvent(new Event('change'));
    expect(emitted).toEqual([0]);
  });

  it('stays visible when All collapses the list to one page', () => {
    // The trap this guards: nested inside the pager, choosing All removes the
    // pager and with it the only control that could undo the choice.
    const el = build(0, 3, true).nativeElement as HTMLElement;
    expect(el.querySelector('.bar')).not.toBeNull();
    expect(el.querySelector('select')).not.toBeNull();
  });
});

describe('PaginationComponent narrow layout (v167)', () => {
  it('re-flows on its own container width, not the viewport', () => {
    expect(SOURCE_CSS).toContain('container: pager/inline-size');
    expect(SOURCE_CSS).toContain('@container pager (max-width: 639px)');
  });

  it('gives phone and tablet prev/next a 44px target', () => {
    expect(SOURCE_CSS).toMatch(/@container pager \(max-width: 639px\)[\s\S]*min-height: 2\.75rem/);
  });
});

describe('PaginationComponent inset (v195 Phase 2)', () => {
  it('pads sideways with the table cells\' --cell-pad-x, so the pager shares their left edge', () => {
    expect(SOURCE_CSS).toMatch(/\.bar \{[^}]*padding: var\(--space-10\) var\(--cell-pad-x\);/);
    expect(SOURCE_CSS).toContain("the table cells' --cell-pad-x inset");
  });
});

describe('PaginationComponent per-page reflects the active page size', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function build(perPage: number) {
    const f = TestBed.createComponent(PaginationComponent);
    f.componentRef.setInput('pagination', { page: 1, perPage, total: 500 });
    f.componentRef.setInput('showPerPage', true);
    f.detectChanges();
    return (f.nativeElement as HTMLElement).querySelector('select') as HTMLSelectElement;
  }

  // Merged (v268) from "shows the size actually in use, not the first option" (binding [value]
  // on the select applies before @for creates the options, so it matched nothing and fell back
  // to "10" while the table paged by 50) and "shows All when paging is off".
  it.each([
    { case: 'shows the size actually in use, not the first option', size: 50, expected: '50' },
    { case: 'shows All when paging is off', size: 0, expected: '0' },
  ])('per-page: $case', ({ size, expected }) => {
    expect(build(size).value).toBe(expected);
  });
});

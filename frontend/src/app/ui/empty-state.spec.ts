import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import type { AsyncEmptyReason } from './async';
import { EmptyStateComponent } from './empty-state';
import { allSources, stripComments } from './testing/all-sources';
import { componentCss, ruleBody } from './testing/component-css';

const SOURCE_CSS = componentCss('app/ui/empty-state.ts');
const WHEN = 'They appear here once a plan’s entry fills.';
function render(title: string, opts: { reason?: string; hint?: string; kind?: AsyncEmptyReason } = {}): HTMLElement {
  const f = TestBed.createComponent(EmptyStateComponent);
  f.componentRef.setInput('title', title);
  f.componentRef.setInput('reason', opts.reason ?? WHEN);
  if (opts.hint !== undefined) f.componentRef.setInput('hint', opts.hint);
  if (opts.kind !== undefined) f.componentRef.setInput('kind', opts.kind);
  f.detectChanges();
  return f.nativeElement as HTMLElement;
}
const text = (el: HTMLElement, selector: string) => el.querySelector(selector)?.textContent?.trim() ?? null;

describe('EmptyStateComponent (v80 D4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('states title and hint', () => {
    const el = render('No trades match this filter', { hint: 'Clear the filters.' });
    expect(text(el, '.empty-title')).toBe('No trades match this filter');
    expect(text(el, '.empty-hint')).toBe('Clear the filters.');
  });
  it('omits hint when absent', () => expect(render('No trades yet').querySelector('.empty-hint')).toBeNull());
  it('names a measured zero', () => {
    const kind = render('No trades', { kind: 'measured-zero' }).querySelector('.empty-kind')!;
    expect(kind.textContent!.trim()).toBe('Result: 0');
    expect(kind.classList).toContain('sb-label');
  });
  it('names data not arrived', () => expect(text(render('No trades', { kind: 'no-data-yet' }), '.empty-kind')).toBe('Awaiting data'));
  it('shows no kind until specified', () => expect(render('No trades').querySelector('.empty-kind')).toBeNull());
  /* v195 Phase 2: the one empty style sits flat in the panel body; the panel is the frame. */
  it('sits flat in the panel body: no box, border or fill of its own', () => {
    const empty = SOURCE_CSS.match(/\.empty \{[^}]*\}/)![0];
    expect(empty).not.toMatch(/border|background/);
    expect(empty).toContain('padding: var(--space-20) var(--panel-pad)');
  });
  it('marks missing data as awaiting and leaves both kinds muted (v277)', () => {
    expect(render('No trades', { kind: 'no-data-yet' }).querySelector('.empty-kind')!.classList).toContain('awaiting');
    expect(render('No trades', { kind: 'measured-zero' }).querySelector('.empty-kind')!.classList).not.toContain('awaiting');
    expect(SOURCE_CSS).not.toMatch(/--warn/);
  });
});

/* v277 §2.5 (correction 9): an empty state says when its data will appear. */
describe('EmptyStateComponent says when data will appear (v277 §2.5)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('renders the reason sentence between the title and the hint', () => {
    const el = render('No active positions', { hint: 'Nothing is at risk right now.' });
    expect([...el.querySelectorAll('.empty > p')].map((p) => p.className)).toEqual(['empty-title', 'empty-reason', 'empty-hint']);
    expect(text(el, '.empty-reason')).toBe(WHEN);
  });

  it('renders no reason paragraph for an empty sentence (the bridged hosts, until V277-41/42)', () => {
    expect(render('No trades', { reason: '' }).querySelector('.empty-reason')).toBeNull();
  });

  it('draws the reason in secondary text at table size', () => {
    expect(ruleBody(SOURCE_CSS, '.empty-reason')).toBe('margin: 0; color: var(--text-secondary); font-size: var(--text-table);');
  });

  it('every sb-empty-state tag in a template passes a reason', () => {
    const missing = allSources().flatMap(({ name, source }) =>
      [...stripComments(source).matchAll(/<sb-empty-state\b[^>]*>/g)]
        .filter(([tag]) => !/\s\[?reason\]?=/.test(tag))
        .map(([tag]) => `${name}: ${tag.replace(/\s+/g, ' ')}`));
    expect(missing).toEqual([]);
  });

  it('no tag hands the old enum to reason: the kind of an empty state is kind=', () => {
    const offenders = allSources()
      .filter(({ source }) => /<sb-empty-state\b[^>]*\breason="(?:measured-zero|no-data-yet)"/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});

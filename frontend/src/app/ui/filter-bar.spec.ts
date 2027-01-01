import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import * as filterBarModule from './filter-bar';
import { FilterChips } from './filter-bar';
import { allSources } from './testing/all-sources';
import { componentCss, ruleBody } from './testing/component-css';
const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/filter-bar.ts'), 'utf8');
const CHIPS_CSS = componentCss('app/ui/filter-bar.ts', 'sb-filter-chips');

/* v277 §2.3 (correction 1): "N active / Clear all" ends the toolbar row
 * (toolbar.spec.ts), so the bar that only held it is gone. */
describe('filter-bar.ts after FilterBar retired (v277 §2.3)', () => {
  it('exports FilterChips and no FilterBar', () => {
    expect(Object.keys(filterBarModule)).toContain('FilterChips');
    expect(Object.keys(filterBarModule)).not.toContain('FilterBar');
  });

  it('declares and mounts sb-filter-bar nowhere', () => {
    const found = allSources()
      .filter((s) => /<sb-filter-bar\b|selector: 'sb-filter-bar'/.test(s.source))
      .map((s) => s.name);
    expect(found).toEqual([]);
  });

  it('deprecates filter chips', () => expect(SOURCE).toMatch(/Deprecated \(v80 D4\)[\s\S]*sb-segmented/));
});

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const rule = (selector: string) => {
  const found = CHIPS_CSS.match(new RegExp(`${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';
  expect(found, selector).not.toBe('');
  return found;
};

describe('FilterChips on a phone (v179 §3.3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('is one line that scrolls sideways, never a wrapped block', () => {
    const phone = CHIPS_CSS.match(/\/\* v179 chips \*\/\s*@media \(max-width: 639px\) \{([\s\S]*?)\n\}/)?.[1] ?? '';
    expect(phone).not.toBe('');
    expect(ruleBody(phone, ':host')).toBe('flex: 1 1 100%;');
    expect(phone).toMatch(/\.chips \{[^}]*flex-wrap: nowrap;[^}]*overflow-x: auto;/);
  });

  it('never squeezes or wraps a chip label', () => {
    expect(rule('.chip')).toContain('flex: 0 0 auto');
    expect(rule('.chip')).toContain('white-space: nowrap');
  });

  it('sizes chips from --control-h like every other control on the row', () => {
    expect(rule('.chip')).toContain('min-height: var(--control-h)');
  });

  it('lets its host shrink inside a flex row', () => {
    expect(ruleBody(CHIPS_CSS, ':host')).toContain('display: block; min-width: 0; max-width: 100%;');
  });

  it('still renders the All chip and every option', () => {
    const f = TestBed.createComponent(FilterChips);
    f.componentRef.setInput('chips', [{ value: 'open', label: 'Open' }, { value: 'closed', label: 'Closed' }]);
    f.detectChanges();
    const labels = [...(f.nativeElement as HTMLElement).querySelectorAll('.chip')].map((b) => b.textContent!.trim());
    expect(labels).toEqual(['All', 'Open', 'Closed']);
  });
});

/* v195 Phase 2: a selected filter chip looks like a selected segment (the
 * accent tint, here with the accent edge too); hover is the raised surface
 * and never borrows the accent. */
describe('FilterChips selected and hover states (v195 Phase 2)', () => {
  it('marks the selected chip with the accent edge on the accent tint', () => {
    const selected = rule('.chip.active');
    expect(selected).toContain('color: var(--text)');
    expect(selected).toContain('border-color: var(--accent)');
    expect(selected).toContain('background: var(--accent-soft)');
  });

  it('raises an unselected chip on hover without touching the accent', () => {
    const hover = rule('.chip:not(.active):hover');
    expect(hover).toContain('color: var(--text)');
    expect(hover).toContain('border-color: var(--border-strong)');
    expect(hover).toContain('background: var(--surface-raised)');
    expect(hover).not.toContain('accent');
    expect(CHIPS_CSS).not.toMatch(/\.chip:hover \{/);
  });
});

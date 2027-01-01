import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { allSources, stripComments } from './testing/all-sources';
import { resolveToken } from './testing/resolve-token';

/**
 * v179 §3.4: every interactive control has a 44x44px hit area on phone and
 * tablet. Asserted as source text: jsdom evaluates no media query and lays
 * nothing out (see tokens.spec.ts for why the stylesheet is read from disk).
 */
const read = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
const TOKENS = read('src/styles/_tokens.scss');
const GLOBAL = read('src/styles.scss');
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
/** The first rule whose selector STARTS a line, so `.rail-link` does not match
 *  a nested rule. '' when absent. */
const rule = (source: string, selector: string) =>
  source.match(new RegExp(`^\\s*${esc(selector)}\\s*\\{[^}]*\\}`, 'm'))?.[0] ?? '';

describe('v179: --hit-min and the touch block', () => {
  it('defaults --hit-min to 24px (WCAG 2.2 minimum target)', () => {
    expect(TOKENS).toMatch(/^\s*--hit-min:\s*24px;/m);
    expect(resolveToken('--hit-min')).toBe('24px');
  });

  it('raises --hit-min to 44px on phone and tablet', () => {
    const block = TOKENS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    expect(block![1]).toMatch(/--hit-min:\s*44px;/);
  });

  it('leaves no phone-only or bare coarse-pointer touch block anywhere', () => {
    const sources = [...allSources(), { name: 'styles/_tokens.scss', source: TOKENS }];
    const offenders = sources
      .filter(({ source }) => /@media \(pointer: coarse\), \(max-width: 639px\)/.test(source)
        || /@media \(pointer: coarse\)\s*\{/.test(source))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});

describe('v179: the .sb-hit utility', () => {
  it('makes the control the containing block', () => {
    expect(rule(GLOBAL, '.sb-hit')).toContain('position: relative');
  });

  it('centres a transparent box of at least --hit-min on the control', () => {
    const after = rule(GLOBAL, '.sb-hit::after');
    for (const declaration of [
      'content: ""', 'position: absolute', 'top: 50%', 'left: 50%',
      'width: max(100%, var(--hit-min))', 'height: max(100%, var(--hit-min))',
      'transform: translate(-50%, -50%)',
    ]) {
      expect(after).toContain(declaration);
    }
  });
});

describe('v179: controls that grow to the hit size', () => {
  const GROWN: [file: string, selector: string, declaration: string][] = [
    // v247 (spec v240 §5): a 44x44 rail entry is the 44px hit size at every width.
    ['src/app/shell/shell.component.scss', '.rail-link', 'width: 44px'],
    ['src/app/shell/shell.component.scss', '.rail-link', 'height: 44px'],
    ['src/app/ui/filter-bar.filter-chips.component.scss', '.chip', 'min-height: var(--control-h)'],
    ['src/app/ui/filter-bar.filter-chips.component.scss', '.chip', 'min-width: var(--hit-min)'],
    ['src/app/ui/column-picker.component.scss', '.trigger', 'min-height: var(--control-h)'],
    ['src/app/ui/column-picker.component.scss', 'label', 'min-height: var(--hit-min)'],
    ['src/app/ui/column-picker.component.scss', '.reset', 'min-height: var(--hit-min)'],
    ['src/app/ui/segmented.component.scss', '.segment', 'min-width: var(--hit-min)'],
    // v246 §A2: every option is one control tall (44px below 1024px), and the
    // equal phone segments of a 3+ option group never shrink under the target.
    ['src/app/ui/segmented.component.scss', '.segment', 'min-height: var(--control-h)'],
    ['src/app/ui/segmented.component.scss', ':host(.many) .segment', 'min-width: var(--hit-min)'],
    ['src/app/ui/form-controls.checkbox.component.scss', '.box', 'min-width: var(--hit-min)'],
    ['src/app/workspaces/system/settings-tab.component.scss', '.import-file input', 'min-height: var(--control-h)'],
    // v277 §3.2: the status button sits in the bar; one control tall, never under the hit size.
    ['src/app/shell/status/status-button.component.scss', '.status-trigger', 'min-height: var(--control-h)'],
    ['src/app/shell/status/status-button.component.scss', '.status-trigger', 'min-width: var(--hit-min)'],
  ];

  it.each(GROWN)('%s %s sets %s', (file, selector, declaration) => {
    expect(rule(read(file), selector)).toContain(declaration);
  });
});

describe('v179: controls that keep their look and take .sb-hit', () => {
  const PADDED: [file: string, markup: RegExp][] = [
    ['src/app/ui/row-link.ts', /<a class="row-link sb-hit"/],
    ['src/app/ui/panel-header.ts', /<button type="button" class="table sb-hit"/],
    ['src/app/workspaces/dashboard/positions-table.ts', /<a class="all-link sb-hit"/],
    ['src/app/workspaces/dashboard/panels/recent-activity.ts', /<a panel-actions class="all-link sb-hit"/],
    ['src/app/workspaces/plans/plan-detail.ts', /<a class="record-link sb-hit"/],
    ['src/app/workspaces/watchlist/ticker-detail.ts', /<a panel-actions class="all-link sb-hit"/],
    ['src/app/workspaces/analytics/tabs/overview.ts', /<a class="sb-hit" routerLink="\/calendar"/],
    ['src/app/workspaces/system/logs-tab.ts', /<a slot="raw" class="raw sb-hit"/],
    ['src/app/workspaces/system/settings-tab.ts', /<a class="export sb-hit"/],
    ['src/app/workspaces/system/settings-tab.ts', /<summary class="sb-hit">/],
    // The rail's brand mark pads with .sb-hit rather than grow.
    ['src/app/shell/shell.html', /<a class="rail-brand sb-hit" routerLink="\/dashboard"/],
    // v277 §3.1: the bar's parent link keeps its size and pads with .sb-hit.
    ['src/app/shell/parent-link.ts', /<a class="parent-link sb-hit"/],
    // Tooltip-only chart marks and the Versions timeline (v179 audit): thin by data, padded by .sb-hit.
    ['src/app/ui/bar-list.ts', /<li class="sb-hit" tabindex="0"/],
    ['src/app/ui/histogram.ts', /<li class="sb-hit" tabindex="0"/],
    ['src/app/ui/share-bar.ts', /<span class="seg sb-hit"/],
    ['src/app/ui/heat-grid.ts', /<td class="sb-hit" \[class\.withheld\]="cell\?\.value==null"/],
    ['src/app/workspaces/versions/versions.ts', /class="timeline-block sb-hit"/],
    // SVG shapes draw no ::after: the waterfall's transparent row rect and the dot plot's r=22 circle are the hit area.
    // The waterfall's is its row band: 48 units below 1024px or on a coarse pointer, so it still draws 44px in a
    // host under the chart's 240 floor; the compact 22 from 1024px with a fine pointer.
    ['src/app/ui/waterfall.ts', /const HIT = 48,[\s\S]*<rect class="hit"[^>]*\[attr\.height\]="rowH\(\)" tabindex="0"[\s\S]*isNarrow\(\) \|\| !this\.viewport\.finePointer\(\) \? HIT : ROW/],
    ['src/app/ui/dot-plot.ts', /<circle class="hit"[^>]*r="26" tabindex="0"/],
  ];

  it.each(PADDED)('%s pads its control with .sb-hit', (file, markup) => {
    expect(read(file)).toMatch(markup);
  });
});

/* v195 §1.4: row density is a desktop-only setting. It can never lower the
 * 44px touch targets: its one block needs >= 1024px AND a fine pointer, and
 * no component restyles by density on its own. */
describe('v195 §1.4: density never reaches touch', () => {
  it('gates the comfortable override to a desktop width and a fine pointer', () => {
    expect(TOKENS).toMatch(/@media \(min-width: 1024px\) and \(pointer: fine\)\s*\{\s*html\[data-density=comfortable\]/);
  });

  it('keeps every data-density selector in _tokens.scss', () => {
    const offenders = allSources()
      .filter(({ source }) => /\[data-density/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('keeps 44px rows beside the 44px hit area in the touch block', () => {
    const block = TOKENS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    expect(block![1]).toMatch(/--row-h:\s*44px;/);
    expect(block![1]).toMatch(/--hit-min:\s*44px;/);
  });

  it('keeps the touch cell padding, and phone moves only the panel padding (v277 §1.4)', () => {
    const touch = TOKENS.match(/@media \(pointer: coarse\), \(max-width: 1023px\)\s*\{([\s\S]*?)\n\}/)![1];
    expect(touch).toMatch(/--cell-pad-y:\s*var\(--space-10\);/);
    expect(touch).toMatch(/--cell-pad-x:\s*var\(--space-10\);/);
    expect(touch).not.toMatch(/--(panel-pad|section-gap)\s*:/);
    const phone = TOKENS.match(/@media \(max-width: 639px\)\s*\{([\s\S]*?)\n\}/);
    expect(phone).not.toBeNull();
    expect(phone![1]).not.toMatch(/--(row-h|control-h|hit-min|cell-pad-[xy]|section-gap)\s*:/);
    expect(phone![1]).toMatch(/--panel-pad:\s*var\(--space-12\);/);
  });

  it('holds the dense desktop default at a 34px row over the 24px minimum target', () => {
    expect(resolveToken('--row-h')).toBe('34px');
    expect(resolveToken('--hit-min')).toBe('24px');
  });
});

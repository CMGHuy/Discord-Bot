import { describe, expect, it } from 'vitest';

import { callSites } from './testing/call-sites';

/* The plan's given code for this gate imported readFileSync/join from
 * node:fs/node:path but never called them -- callSites() already reads the
 * files. Dropped as dead imports rather than transcribed unused. */

/**
 * Surfaces that fetch. Enumerated, not inferred: a workspace that stops
 * fetching should make this list fail so someone deletes the entry
 * deliberately, rather than the gate quietly covering one file less.
 */
const FETCHING = [
  'workspaces/dashboard/dashboard.ts',
  'workspaces/trades/trades.ts',
  'workspaces/trades/trade-detail.ts',
  // v151's plan page: the same detail fetch as the trade page.
  'workspaces/plans/plan-detail.ts',
  // v94: `workspaces/analytics/analytics.ts` used to be here and is not any
  // more. It is now a shell -- a tab strip, a scope bar and a switch -- and
  // it renders no fetched value of its own, so an sb-async on it would gate
  // nothing. Deleted deliberately, as this list's own rule requires. What
  // replaced it is panel-level: each tab under `workspaces/analytics/tabs/`
  // carries its own `sb-panel-error` and `sb-empty-state`, because v94 H4
  // makes every panel fail on its own terms rather than one gate blanking
  // a tab full of panels that arrived fine. ANALYTICS_PANELS below pins
  // that for the tabs that are finished; T2/T4/T5/T6 add theirs.
  'workspaces/risk/risk.ts',
  'workspaces/watchlist/watchlist.ts',
  'workspaces/versions/versions.ts',
  'workspaces/system/logs-tab.ts',
  'workspaces/system/settings-tab.ts',
  // v53's calendar.
  'workspaces/calendar/calendar.ts',
];

/**
 * v94's per-panel replacement for the Analytics workspace's one sb-async.
 * Enumerated for the same reason FETCHING is: a tab that loses its retry
 * affordance should fail here rather than quietly degrade to a blank panel
 * with no way back. Only the tabs whose own task has landed are listed.
 */
const ANALYTICS_PANELS = [
  'workspaces/analytics/tabs/overview.ts',
  'workspaces/analytics/tabs/execution.ts',
];

/**
 * Every `<sb-async …>` opening tag in a source (v253 §3). Quote-aware: a `>`
 * inside an attribute value (`[emptyTitle]="n > 0 ? … : …"`) does not end the
 * tag, which the old `[^>]*>` pattern got wrong on trades.ts. The lookahead,
 * not `\b`, keeps `<sb-async-anything>` out.
 */
function asyncTags(source: string): string[] {
  return [...source.matchAll(/<sb-async(?=[\s/>])(?:[^>"']|"[^"]*"|'[^']*')*>/g)].map(([tag]) => tag);
}

/** `shape="…"` or `[shape]="…"` as an attribute, not as text in a value. */
const hasShape = (tag: string): boolean => /\s(?:shape|\[shape\])="/.test(tag);

const sources = new Map(callSites().map(({ name, source }) => [name, source]));

describe('G1: every fetching surface uses sb-async', () => {
  for (const file of FETCHING) {
    it(`${file} wraps its fetch in sb-async`, () => {
      expect(sources.get(file) ?? '').toContain('<sb-async');
    });
  }

  for (const file of ANALYTICS_PANELS) {
    it(`${file} offers a retry on every panel that can fail`, () => {
      expect(sources.get(file) ?? '').toContain('<sb-panel-error');
    });
  }
});

describe('G2: every sb-async names which empty it is', () => {
  for (const { name, source } of callSites()) {
    const uses = asyncTags(source);
    if (!uses.length) continue;
    it(`${name} passes emptyReason on every sb-async`, () => {
      expect(uses.filter((tag) => !tag.includes('emptyReason'))).toEqual([]);
    });
  }
});

describe('the two empty reasons are both actually used', () => {
  const all = [...sources.values()].join('\n');
  // If every surface picked the same reason, the distinction was applied
  // mechanically rather than thought about -- which is the failure D3 exists
  // to prevent, and it would pass a per-file check.
  it('uses measured-zero somewhere', () => expect(all).toContain("'measured-zero'"));
  it('uses no-data-yet somewhere', () => expect(all).toContain("'no-data-yet'"));
});

describe('no workspace still hand-rolls a loading or error branch', () => {
  for (const { name, source } of callSites()) {
    if (!source.includes('<sb-async')) continue;
    it(`${name} has no leftover skeleton or error markup`, () => {
      expect(source).not.toMatch(/class="(skeleton|loading|error-panel)"/);
    });
  }
});

describe('asyncTags reads whole opening tags (v253 §3)', () => {
  it('does not stop at a > inside an attribute value', () => {
    const src = `<sb-async [emptyTitle]="n > 0 ? 'a' : 'b'" shape="table"><p>x</p></sb-async>`;
    expect(asyncTags(src)).toEqual([`<sb-async [emptyTitle]="n > 0 ? 'a' : 'b'" shape="table">`]);
  });

  it('finds multi-line and self-closing tags', () => {
    expect(asyncTags('<sb-async\n  shape="panel"\n  [loading]="x()"\n/>')).toHaveLength(1);
    expect(asyncTags('<sb-async shape="figure"></sb-async><sb-async shape="tiles">')).toHaveLength(2);
  });

  it('finds nothing in an empty source or in a longer element name', () => {
    expect(asyncTags('')).toEqual([]);
    expect(asyncTags('<sb-async-demo shape="table"></sb-async-demo>')).toEqual([]);
  });

  it('tells a tag that passes shape from one that does not', () => {
    expect(hasShape('<sb-async shape="tiles">')).toBe(true);
    expect(hasShape('<sb-async\n  [shape]="shape()">')).toBe(true);
    expect(hasShape('<sb-async emptyTitle="Pick a shape">')).toBe(false);
    expect(hasShape('<sb-async [skeletonShape]="x">')).toBe(false);
  });
});

describe('G3: every sb-async names its shape (v253 §3)', () => {
  const all = callSites().flatMap(({ name, source }) => asyncTags(source).map((tag) => ({ name, tag })));

  it('still sees every call site (23 tags in 17 files on 2026-11-27)', () => {
    expect(all.length).toBeGreaterThanOrEqual(23);
    expect(new Set(all.map(({ name }) => name)).size).toBeGreaterThanOrEqual(17);
  });

  it('passes shape on every tag', () => {
    expect(all.filter(({ tag }) => !hasShape(tag)).map(({ name }) => name)).toEqual([]);
  });

  it('sizes the skeleton through size, never the deleted rows and cols inputs', () => {
    expect(all.filter(({ tag }) => /skeleton(?:Rows|Cols)/.test(tag)).map(({ name }) => name)).toEqual([]);
  });
});

describe('G4: refresh in place is bound whole (v253 §3)', () => {
  const all = callSites().flatMap(({ name, source }) => asyncTags(source).map((tag) => ({ name, tag })));

  it('binds no staleAsOf, and refreshing only with stale and asOf', () => {
    expect(all.filter(({ tag }) => tag.includes('staleAsOf')).map(({ name }) => name)).toEqual([]);
    const partial = all.filter(({ tag }) => tag.includes('[refreshing]=') && !(tag.includes('[stale]=') && tag.includes('[asOf]=')));
    expect(partial.map(({ name }) => name)).toEqual([]);
  });

  it('binds stale on every tag that bound staleAsOf (16 on 2026-11-27)', () => {
    expect(all.filter(({ tag }) => tag.includes('[stale]=')).length).toBeGreaterThanOrEqual(16);
  });
});

/** `emptyWhen="…"` or `[emptyWhen]="…"` with a non-empty value, as an attribute. */
const hasWhen = (tag: string): boolean => /\s(?:emptyWhen|\[emptyWhen\])="[^"]+"/.test(tag);

describe('G5: every sb-async says when its data will appear (v277 §2.5)', () => {
  for (const { name, source } of callSites()) {
    const uses = asyncTags(source);
    if (!uses.length) continue;
    it(`${name} passes a non-empty emptyWhen on every sb-async`, () => {
      expect(uses.filter((tag) => !hasWhen(tag))).toEqual([]);
    });
  }

  it('tells a tag with a sentence from one without', () => {
    expect(hasWhen('<sb-async emptyWhen="Rows appear once one closes." shape="table">')).toBe(true);
    expect(hasWhen('<sb-async\n  [emptyWhen]="when()"\n  shape="panel">')).toBe(true);
    expect(hasWhen('<sb-async emptyWhen="" shape="table">')).toBe(false);
    expect(hasWhen('<sb-async emptyTitle="No rows" shape="table">')).toBe(false);
  });
});

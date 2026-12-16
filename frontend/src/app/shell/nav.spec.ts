import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { routes } from '../app.routes';
import { ICON_NAMES } from '../ui/icon';
import {
  ALIASES, DEFAULT_PHONE_TAB_PATHS, DESTINATION_LABEL_OVERRIDES, NAV_ENTRIES, SECTION_LABEL_OVERRIDES,
  SECTION_WORDS, breadcrumbFor, destinationFor, detailCrumb, isSectionUrl, navEntriesFor, navEntryFor,
  phoneTabPathFor, phoneTabsFor,
} from './nav';
import * as navModule from './nav';

const paths = (entries: readonly { path: string }[]) => entries.map((entry) => entry.path);

const titleAt = (path: string) => routes.find((route) => `/${route.path}` === path)?.title;

describe('NAV_ENTRIES (v202 §1)', () => {
  it('is nine destinations in rail order, Credit then System at the foot (v274, v275)', () => {
    expect(NAV_ENTRIES.map((entry) => [entry.path, entry.label])).toEqual([
      ['/dashboard', 'Dashboard'], ['/watchlist', 'Watchlist'], ['/trades', 'Trades'], ['/calendar', 'Calendar'],
      ['/risk', 'Risk'], ['/insights', 'Insights'], ['/guide', 'Guide'], ['/credit', 'Credit'], ['/system', 'System'],
    ]);
    expect(NAV_ENTRIES.find((entry) => entry.path === '/calendar')?.icon).toBe('calendar');
    expect(NAV_ENTRIES.find((entry) => entry.path === '/guide')).toEqual({ path: '/guide', label: 'Guide', icon: 'guide' });
    expect(NAV_ENTRIES.find((entry) => entry.path === '/credit'))
      .toEqual({ path: '/credit', label: 'Credit', icon: 'profile', foot: true });
    expect(paths(NAV_ENTRIES.filter((entry) => entry.foot))).toEqual(['/credit', '/system']);
  });

  it('gives Insights and System their sections; Trades, Calendar, Guide and Credit are single pages (v247, v274, v275)', () => {
    const sections = Object.fromEntries(
      NAV_ENTRIES.map((entry) => [entry.path, entry.sections?.map((s) => [s.path, s.label]) ?? null]),
    );
    expect(sections).toEqual({
      '/dashboard': null, '/watchlist': null, '/trades': null, '/calendar': null, '/risk': null,
      '/insights': [['/insights/analytics', 'Analytics'], ['/insights/research', 'Research'], ['/insights/reports', 'Reports']],
      '/guide': null,
      '/credit': null,
      '/system': [['/system', 'Health'], ['/system/versions', 'Versions']],
    });
  });

  it('keeps every section under its destination and leaves the /ui gallery off the rail', () => {
    for (const entry of NAV_ENTRIES) {
      for (const section of entry.sections ?? []) {
        expect(section.path === entry.path || section.path.startsWith(`${entry.path}/`), section.path).toBe(true);
      }
    }
    expect(paths(NAV_ENTRIES)).not.toContain('/ui');
  });

  it('labels every section with its route title, unless an override records why not', () => {
    for (const section of NAV_ENTRIES.flatMap((entry) => entry.sections ?? [])) {
      expect(titleAt(section.path), `no route for ${section.path}`).toBeDefined();
      expect(section.label, section.path).toBe(SECTION_LABEL_OVERRIDES[section.path] ?? titleAt(section.path));
    }
  });

  it("labels every destination with its first section's route title, unless an override records why not", () => {
    for (const entry of NAV_ENTRIES) {
      const first = entry.sections?.[0].path ?? entry.path;
      expect(titleAt(first), `no route for ${first}`).toBeDefined();
      expect(entry.label, entry.path).toBe(DESTINATION_LABEL_OVERRIDES[entry.path] ?? titleAt(first));
    }
  });

  it('records exactly its overrides, each one differing from the title it stands in for', () => {
    expect(SECTION_LABEL_OVERRIDES).toEqual({ '/system': 'Health' });
    expect(DESTINATION_LABEL_OVERRIDES).toEqual({ '/insights': 'Insights' });
    for (const [path, label] of Object.entries(SECTION_LABEL_OVERRIDES)) expect(titleAt(path)).not.toBe(label);
    expect(titleAt('/insights/analytics')).not.toBe(DESTINATION_LABEL_OVERRIDES['/insights']);
  });

  it('draws each destination with a known icon, no two sharing one', () => {
    const icons = NAV_ENTRIES.map((entry) => entry.icon);
    for (const icon of icons) expect(ICON_NAMES).toContain(icon);
    expect(new Set(icons).size).toBe(icons.length);
  });

  it('names the section words of the second-segment rule', () => {
    expect([...SECTION_WORDS].sort()).toEqual(['analytics', 'reports', 'research', 'versions']);
  });
});

describe('ALIASES (v202 §1)', () => {
  it('maps every moved page and the older renames onto their new home', () => {
    expect(ALIASES).toEqual({
      '/plans': '/trades', '/universe': '/watchlist', '/cockpit': '/dashboard',
      '/cancels': '/insights/analytics',
      '/analytics': '/insights/analytics', '/research': '/insights/research', '/reports': '/insights/reports',
      '/versions': '/system/versions',
    });
  });

  it('agrees with the redirects app.routes.ts declares', () => {
    for (const [from, to] of Object.entries(ALIASES)) {
      if (from === '/cancels') continue; // a function redirect to ?tab=cancels; app.routes.spec.ts lands it
      if (from === '/plans') continue; // plans/:id is a real detail route of the trade book, not a redirect
      const route = routes.find((candidate) => `/${candidate.path}` === from);
      // /cancels also names the tab it opens (?tab=cancels); the path is what must agree.
      expect(String(route?.redirectTo).split('?')[0], from).toBe(to.slice(1));
    }
  });

  it('lands every alias on a destination path or one of its sections', () => {
    const known = new Set(NAV_ENTRIES.flatMap((entry) => [entry.path, ...paths(entry.sections ?? [])]));
    for (const to of Object.values(ALIASES)) expect(known.has(to), to).toBe(true);
  });
});

describe('phone tabs (v240 §6)', () => {
  it('defaults to Home, Watchlist, Trades and Calendar, the rail order, each with its destination icon', () => {
    const tabs = phoneTabsFor(DEFAULT_PHONE_TAB_PATHS);
    expect(DEFAULT_PHONE_TAB_PATHS).toEqual(['/dashboard', '/watchlist', '/trades', '/calendar']);
    expect(paths(tabs)).toEqual([...DEFAULT_PHONE_TAB_PATHS]);
    expect(tabs.map((tab) => tab.label)).toEqual(['Home', 'Watchlist', 'Trades', 'Calendar']);
    for (const tab of tabs) {
      expect(NAV_ENTRIES.find((entry) => entry.path === tab.path)?.icon).toBe(tab.icon);
    }
  });

  it('exports no PHONE_TABS constant: the bar is TabBarPrefs.tabs() (v240 §6)', () => {
    expect('PHONE_TABS' in navModule).toBe(false);
  });

  it('maps paths in the order given, drops unknown ones and labels only the Dashboard Home', () => {
    const tabs = phoneTabsFor(['/risk', '/nowhere', '/dashboard', '/trades/calendar']);
    expect(tabs.map((tab) => [tab.path, tab.label])).toEqual([['/risk', 'Risk'], ['/dashboard', 'Home']]);
    expect(phoneTabsFor([])).toEqual([]);
  });

  it('reads only the entries it is given and never relabels NAV_ENTRIES', () => {
    expect(phoneTabsFor(['/system'], navEntriesFor(false))).toEqual([]);
    expect(paths(phoneTabsFor(['/system'], navEntriesFor(true)))).toEqual(['/system']);
    expect(NAV_ENTRIES[0].label).toBe('Dashboard');
  });
});

describe('navEntryFor (v202 second-segment rule)', () => {
  const at = (url: string) => {
    const found = navEntryFor(url);
    return found ? [found.entry.label, found.section?.label ?? null] : null;
  };

  it.each([
    ['/dashboard', ['Dashboard', null]],
    ['/trades', ['Trades', null]],
    ['/trades/812?tab=plan#why', ['Trades', null]],
    // Before its redirect lands, the old address is a Trades URL with a detail segment.
    ['/trades/calendar', ['Trades', null]],
    ['/trades/analytics', ['Trades', null]],
    ['/plans/5', ['Trades', null]],
    ['/calendar', ['Calendar', null]],
    ['/calendar/2026-10-01?strategy=EMA20', ['Calendar', null]],
    ['/watchlist/NVDA', ['Watchlist', null]],
    ['/universe', ['Watchlist', null]],
    ['/cockpit', ['Dashboard', null]],
    ['/cancels', ['Insights', 'Analytics']],
    ['/analytics?tab=tuning#x', ['Insights', 'Analytics']],
    ['/research', ['Insights', 'Research']],
    ['/reports', ['Insights', 'Reports']],
    ['/insights', ['Insights', 'Analytics']],
    ['/insights/reports?tab=gates', ['Insights', 'Reports']],
    ['/guide', ['Guide', null]],
    ['/guide/glossary#r-multiple', ['Guide', null]],
    ['/credit', ['Credit', null]],
    ['/credit?ref=cv#contact', ['Credit', null]],
    ['/system?tab=providers', ['System', 'Health']],
    ['/system/versions', ['System', 'Versions']],
    ['/versions', ['System', 'Versions']],
  ])('places %s', (url, expected) => {
    expect(at(url)).toEqual(expected);
  });

  it.each(['/ui', '/', '', '/nowhere', '/nowhere/calendar'])('finds nothing for %j', (url) => {
    expect(navEntryFor(url)).toBeNull();
  });
});

describe('phoneTabPathFor', () => {
  const DEFAULT_TABS = phoneTabsFor(DEFAULT_PHONE_TAB_PATHS);

  it.each([
    ['/calendar/2026-10-01', '/calendar'],
    ['/calendar?month=2026-11', '/calendar'],
    ['/trades', '/trades'],
    ['/trades/812', '/trades'],
    ['/plans/5', '/trades'],
    ['/dashboard', '/dashboard'],
    ['/risk', '/risk'],
    ['/system/versions', '/system'],
    ['/ui', null],
  ])('lights %s on the %j tab of the default bar', (url, expected) => {
    expect(phoneTabPathFor(url, DEFAULT_TABS)).toBe(expected);
  });

  it('reads the tab list it is given', () => {
    expect(phoneTabPathFor('/insights/research', phoneTabsFor(['/dashboard']))).toBe('/insights');
    expect(phoneTabPathFor('/calendar/2026-10-01', phoneTabsFor(['/dashboard', '/calendar']))).toBe('/calendar');
    expect(phoneTabPathFor('/plans/7', phoneTabsFor(['/dashboard', '/risk', '/trades']))).toBe('/trades');
  });

  it('still names the destination for an empty bar, so the caller lights More', () => {
    expect(phoneTabPathFor('/risk', [])).toBe('/risk');
    expect(phoneTabPathFor('/ui', [])).toBeNull();
  });
});

describe('destinationFor', () => {
  it.each([
    ['/analytics?tab=tuning#x', '/insights'],
    ['/trades/812', '/trades'],
    ['/calendar/2026-10-01', '/calendar'],
    ['/system/versions', '/system'],
    ['/risk', '/risk'],
    ['/credit', '/credit'],
    ['/ui', null],
    ['', null],
  ])('is the destination path of %j', (url, expected) => {
    expect(destinationFor(url)).toBe(expected);
  });
});

describe('isSectionUrl', () => {
  it.each(['/insights/analytics', '/insights/research?page=2',
    '/system/versions', '/versions'])('is true for %s', (url) => {
    expect(isSectionUrl(url)).toBe(true);
  });

  it.each(['/trades', '/trades/812', '/trades/analytics', '/trades/calendar', '/calendar', '/calendar/2026-10-01',
    '/system', '/system?tab=logs', '/risk', '/watchlist/NVDA', '/plans/5', '/ui', '',
    '/guide', '/guide/glossary', '/credit'])('is false for %j', (url) => {
    expect(isSectionUrl(url)).toBe(false);
  });
});

describe('breadcrumbFor (Destination / Section)', () => {
  it.each([
    ['/risk', null, ['Risk']],
    ['/risk', '', ['Risk']],
    ['/trades', null, ['Trades']],
    ['/calendar', null, ['Calendar']],
    ['/insights/analytics?tab=edge', null, ['Insights', 'Analytics']],
    ['/system', null, ['System', 'Health']],
    ['/system/versions', null, ['System', 'Versions']],
    ['/trades/812', 'NVDA #812', ['Trades', 'NVDA #812']],
    ['/calendar/2026-10-01', '23 Nov 2026', ['Calendar', '23 Nov 2026']],
    ['/watchlist/NVDA', 'NVDA', ['Watchlist', 'NVDA']],
    ['/guide', null, ['Guide']],
    ['/guide/glossary', 'Glossary', ['Guide', 'Glossary']],
    ['/credit', null, ['Credit']],
  ])('reads %s (detail %j) as %j', (url, detail, expected) => {
    expect(breadcrumbFor(url, detail)).toEqual(expected);
  });

  it('is empty off the nav, so the caller can fall back to the route title', () => {
    expect(breadcrumbFor('/ui', 'anything')).toEqual([]);
  });
});

describe('detailCrumb', () => {
  it.each([
    ['NVDA', 812, 'NVDA #812'],
    ['NVDA', '812', 'NVDA #812'],
    ['NVDA', null, 'NVDA'],
    [null, 812, '#812'],
    ['  ', 7, '#7'],
    [null, null, ''],
    [null, '', ''],
  ] as const)('(%j, %j) is %j', (ticker, id, expected) => {
    expect(detailCrumb(ticker, id)).toBe(expected);
  });
});

describe('v203: the v195 group model is gone', () => {
  it('exports no NAV_GROUPS or NavGroup, and the sliding indicator is deleted', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/nav.ts'), 'utf8');
    expect(source).not.toMatch(/\bNAV_GROUPS\b|\bNavGroup\b/);
    expect(existsSync(join(process.cwd(), 'src/app/shell/nav-indicator.ts'))).toBe(false);
  });
});

describe('navEntriesFor (v207)', () => {
  it('marks System, and only System, admin-only', () => {
    expect(paths(NAV_ENTRIES.filter((entry) => entry.adminOnly))).toEqual(['/system']);
  });

  it('keeps every destination for the admin, the same array', () => {
    expect(navEntriesFor(true)).toBe(NAV_ENTRIES);
  });

  it('drops System for a viewer and keeps the rest in rail order, Credit included (v275)', () => {
    expect(paths(navEntriesFor(false))).toEqual(
      ['/dashboard', '/watchlist', '/trades', '/calendar', '/risk', '/insights', '/guide', '/credit'],
    );
  });

  it('filters the entries it is given', () => {
    expect(navEntriesFor(false, [])).toEqual([]);
    expect(paths(navEntriesFor(false, NAV_ENTRIES.slice(-1)))).toEqual([]);
  });
});

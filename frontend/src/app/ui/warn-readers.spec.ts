import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { componentCss } from './testing/component-css';

/**
 * v277 §1.2: `--warn` marks a state that changes what the reader should do,
 * always with an icon and words; "all-time", a thin sample and an ordinary age
 * are `--text-muted`. Every file that reads the token is classified here, so a
 * new reader cannot slip in unreviewed:
 *  - KEEP: the template that draws the reader's glyph, and a string proving it;
 *  - EXEMPT: why a reader needs no glyph.
 * A new reader joins one of them in the commit that adds it.
 * Paths are relative to src/, as allSources() names them.
 */
const SRC = join(process.cwd(), 'src');
const WARNING_ICON = 'name="risk"';

const KEEP: Readonly<Record<string, readonly [template: string, proof: string]>> = {
  'styles.scss': ['app/workspaces/risk/risk.ts', 'class="refetch-failed"'],
  'app/shell/alarm-chip.component.scss': ['app/shell/alarm-chip.ts', WARNING_ICON],
  'app/shell/live/live-awaiting-section.component.scss': ['app/shell/live/live-awaiting-section.ts', WARNING_ICON],
  'app/shell/live/live-activity-section.component.scss': ['app/shell/live/live-activity-section.ts', WARNING_ICON],
  'app/shell/live/live-bot-section.component.scss': ['app/shell/live/live-bot-section.ts', WARNING_ICON],
  'app/shell/live/live-edge-tab.component.scss': ['app/shell/live/live-edge-tab.ts', WARNING_ICON],
  'app/shell/live/live-fold-strip.component.scss': ['app/shell/live/live-fold-strip.ts', 'class="item warnings" aria-hidden="true"><sb-icon name="risk"'],
  'app/shell/live/live-heat-section.component.scss': ['app/shell/live/live-heat-section.ts', WARNING_ICON],
  'app/shell/live/live-strip.component.scss': ['app/shell/live/live-strip.ts', WARNING_ICON],
  'app/shell/login/login.component.scss': ['app/shell/login/login.html', WARNING_ICON],
  'app/shell/refresher-banner.component.scss': ['app/shell/refresher-banner.ts', WARNING_ICON],
  'app/shell/regime-banner.component.scss': ['app/shell/regime-banner.ts', WARNING_ICON],
  'app/shell/scan-progress.component.scss': ['app/shell/scan-progress.ts', WARNING_ICON],
  'app/shell/status/status-button.component.scss': ['app/shell/status/status-button.ts', WARNING_ICON],
  'app/shell/status/status-banners.component.scss': ['app/shell/status/status-banners.ts', WARNING_ICON],
  'app/shell/toast-host.component.scss': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/toast-host.ts': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/voice-chip.component.scss': ['app/shell/voice-chip.ts', 'class="speaker"'],
  'app/ui/as-of-mark.component.scss': ['app/ui/as-of-mark.ts', '{{ glyph }}'],
  'app/ui/async.component.scss': ['app/ui/async.ts', WARNING_ICON],
  'app/ui/chip.component.scss': ['app/ui/chip.ts', WARNING_ICON],
  'app/ui/figure.figure.component.scss': ['app/ui/figure.ts', WARNING_ICON],
  'app/ui/layout.panel.component.scss': ['app/ui/layout.ts', WARNING_ICON],
  'app/ui/market-value.component.scss': ['app/ui/market-value.ts', WARNING_ICON],
  'app/ui/metric-card.component.scss': ['app/ui/metric-card.ts', WARNING_ICON],
  'app/ui/metric-chip.component.scss': ['app/ui/metric-chip.ts', WARNING_ICON],
  'app/workspaces/analytics/tabs/rth-cf.component.scss': ['app/workspaces/analytics/tabs/rth-cf.ts', WARNING_ICON],
  'app/workspaces/analytics/tabs/tuning.component.scss': ['app/workspaces/analytics/tabs/tuning.ts', WARNING_ICON],
  'app/workspaces/plans/plan-detail.component.scss': ['app/workspaces/plans/plan-detail.ts', WARNING_ICON],
  'app/workspaces/risk/risk.component.scss': ['app/workspaces/risk/risk.ts', WARNING_ICON],
  'app/workspaces/versions/versions.component.scss': ['app/workspaces/versions/versions.ts', 'class="not-regenerated" role="status"><sb-icon class="glyph" name="risk"'],
  'app/workspaces/system/providers-tab.component.scss': ['app/workspaces/system/providers-tab.ts', WARNING_ICON],
  'app/workspaces/system/scan-tab.component.scss': ['app/workspaces/system/scan-tab.ts', WARNING_ICON],
  'app/workspaces/system/settings-tab.component.scss': ['app/workspaces/system/settings-tab.ts', WARNING_ICON],
  'app/workspaces/system/system.component.scss': ['app/workspaces/system/system.ts', WARNING_ICON],
  'app/workspaces/trades/strategy-record-card.component.scss': ['app/workspaces/trades/strategy-record-card.ts', WARNING_ICON],
  'app/workspaces/watchlist/ticker-detail.component.scss': ['app/workspaces/watchlist/ticker-detail.ts', WARNING_ICON],
  'styles/_motion.scss': ['app/ui/attention/attention.directive.ts', "setInput('name', 'risk')"],
};

/** Views whose failed refetch has no other error surface: they use the global
 *  `.refetch-failed` class (styles.scss reads --warn for them). */
const REFETCH_FAILED = [
  'app/workspaces/risk/risk.ts',
  'app/workspaces/watchlist/watchlist.ts',
  'app/workspaces/trades/trade-detail.ts',
  'app/workspaces/calendar/calendar.ts',
  'app/workspaces/calendar/day/calendar-day.ts',
  'app/workspaces/dashboard/panels/trading-performance.ts',
];

const EXEMPT: Readonly<Record<string, string>> = {
  'styles/_tokens.scss': 'defines --warn, --warn-soft and --quality-2',
  'app/ui/chart/chart-theme.ts': 'the chart palette: only the working-stop line paints it, and that line carries its title and price',
  'app/ui/testing/theme-tokens.ts': 'test helper naming the token list; draws nothing',
  'app/workspaces/system/logs-tab.component.scss': 'a log line carries its own level word; a glyph per line inside <pre> would break copying the log',
};

/** `--warn` or `--warn-soft` outside a comment (never `--warning`, never the `.warn` class). */
function readsWarn(source: string): boolean {
  return /--warn\b/.test(stripComments(source));
}

/** Every source once: allSources() skips styles/, allStyleSources() adds it. */
function warnReaders(): string[] {
  const sources = new Map<string, string>();
  for (const { name, source } of [...allSources(), ...allStyleSources()]) sources.set(name, source);
  return [...sources].filter(([, source]) => readsWarn(source)).map(([name]) => name).sort();
}

describe('v277 §1.2: every --warn reader is kept with a glyph, exempt with a reason', () => {
  const readers = warnReaders();
  const listed = [...Object.keys(KEEP), ...Object.keys(EXEMPT)];

  it('lists every file that reads --warn', () => {
    expect(readers.filter((name) => !listed.includes(name))).toEqual([]);
  });

  it('lists no file that has stopped reading it, and none twice', () => {
    expect(listed.filter((name) => !readers.includes(name))).toEqual([]);
    expect(new Set(listed).size).toBe(listed.length);
  });

  it.each(Object.entries(KEEP))('%s draws its glyph in its template', (_, [template, proof]) => {
    expect(readFileSync(join(SRC, template), 'utf8')).toContain(proof);
  });

  it.each(REFETCH_FAILED)('%s marks its failed refetch with the glyph, never as an age', (file) => {
    const source = readFileSync(join(SRC, file), 'utf8');
    expect(source).toMatch(/class="refetch-failed" role="status"><sb-icon class="glyph" name="risk" title="" \/>/);
    expect(source).not.toContain('class="stale" role="status"');
  });

  it('paints a failed refetch in the warning colour', () => {
    expect(readFileSync(join(SRC, 'styles.scss'), 'utf8')).toMatch(/\.refetch-failed \{[^}]*color: var\(--warn\)/);
  });

  it('gives the glyph a fixed box and a gap before its words', () => {
    expect(componentCss('app/ui/icon.ts')).toMatch(/:host\(\.glyph\) \{\s*flex: none;\s*margin-inline-end: var\(--glyph-gap, var\(--space-4\)\);\s*\}/);
  });

  it('mutes the global .stale: an age, with the retry bar carrying any failure', () => {
    const styles = readFileSync(join(SRC, 'styles.scss'), 'utf8');
    expect(styles).toMatch(/\.stale \{ color: var\(--text-muted\); font-size: var\(--text-table\); \}/);
  });
});

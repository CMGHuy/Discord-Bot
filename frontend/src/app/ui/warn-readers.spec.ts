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
 *  - EXEMPT: why a reader needs no glyph;
 *  - PENDING_WARN: files V277-14b, V277-14c, V277-15 and V277-15b still have to
 *    classify (V277-15b deletes the list).
 * Paths are relative to src/, as allSources() names them.
 */
const SRC = join(process.cwd(), 'src');
const WARNING_ICON = 'name="risk"';

const KEEP: Readonly<Record<string, readonly [template: string, proof: string]>> = {
  'app/shell/alarm-chip.component.scss': ['app/shell/alarm-chip.ts', WARNING_ICON],
  'app/shell/live/live-activity-section.component.scss': ['app/shell/live/live-activity-section.ts', WARNING_ICON],
  'app/shell/live/live-bot-section.component.scss': ['app/shell/live/live-bot-section.ts', WARNING_ICON],
  'app/shell/live/live-edge-tab.component.scss': ['app/shell/live/live-edge-tab.ts', WARNING_ICON],
  'app/shell/live/live-fold-strip.component.scss': ['app/shell/live/live-fold-strip.ts', 'class="item warnings"'],
  'app/shell/live/live-heat-section.component.scss': ['app/shell/live/live-heat-section.ts', WARNING_ICON],
  'app/shell/live/live-strip.component.scss': ['app/shell/live/live-strip.ts', WARNING_ICON],
  'app/shell/login/login.component.scss': ['app/shell/login/login.html', WARNING_ICON],
  'app/shell/refresher-banner.component.scss': ['app/shell/refresher-banner.ts', WARNING_ICON],
  'app/shell/regime-banner.component.scss': ['app/shell/regime-banner.ts', WARNING_ICON],
  'app/shell/scan-progress.component.scss': ['app/shell/scan-progress.ts', WARNING_ICON],
  'app/shell/toast-host.component.scss': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/toast-host.ts': ['app/shell/toast-host.ts', '[name]="meta.icon"'],
  'app/shell/voice-chip.component.scss': ['app/shell/voice-chip.ts', 'class="speaker"'],
};

const EXEMPT: Readonly<Record<string, string>> = {
  'styles/_tokens.scss': 'defines --warn, --warn-soft and --quality-2',
  'styles/_motion.scss': 'the attention cues and the row blink: release 2 (spec §2.6) owns them',
  'app/ui/chart/chart-theme.ts': 'the chart palette: the working-stop line carries its title; release 3 owns chart colours',
  'app/ui/testing/theme-tokens.ts': 'test helper naming the token list; draws nothing',
};

const PENDING_WARN: readonly string[] = [
  'app/ui/as-of-mark.component.scss', 'app/ui/async.component.scss', 'app/ui/chart/live-pill.component.scss',
  'app/ui/chart/r-ruler.component.scss', 'app/ui/chip.component.scss', 'app/ui/data-table/data-table.component.scss',
  'app/ui/empty-state.component.scss', 'app/ui/excursion-estimate.component.scss', 'app/ui/figure.figure.component.scss',
  'app/ui/freshness.component.scss', 'app/ui/incomplete-note.component.scss', 'app/ui/layout.panel.component.scss',
  'app/ui/market-value.component.scss', 'app/ui/metric-card.component.scss', 'app/ui/metric-chip.component.scss',
  'app/ui/panel-header.component.scss', 'app/ui/share-bar.component.scss', 'app/ui/status-cell.component.scss',
  'app/workspaces/analytics/scope-bar.component.scss', 'app/workspaces/analytics/tabs/benchmark.component.scss',
  'app/workspaces/analytics/tabs/override-fidelity-panel.component.scss',
  'app/workspaces/analytics/tabs/overview.component.scss', 'app/workspaces/analytics/tabs/rth-cf.component.scss',
  'app/workspaces/analytics/tabs/runner-endings.component.scss', 'app/workspaces/analytics/tabs/tuning.component.scss',
  'app/workspaces/analytics/tabs/variance-band-panel.component.scss', 'app/workspaces/calendar/calendar.component.scss',
  'app/workspaces/calendar/day/calendar-day.component.scss', 'app/workspaces/cancels/cancels-summary.component.scss',
  'app/workspaces/dashboard/dashboard.component.scss', 'app/workspaces/dashboard/panels/equity-candles.component.scss',
  'app/workspaces/dashboard/panels/trading-performance.component.scss',
  'app/workspaces/plans/plan-detail.component.scss', 'app/workspaces/reports/gates-tab.component.scss',
  'app/workspaces/risk/risk.component.scss', 'app/workspaces/system/logs-tab.component.scss',
  'app/workspaces/system/providers-tab.component.scss', 'app/workspaces/system/scan-tab.component.scss',
  'app/workspaces/system/settings-tab.component.scss', 'app/workspaces/system/system.component.scss',
  'app/workspaces/trades/strategy-record-card.component.scss', 'app/workspaces/watchlist/ticker-detail.component.scss',
  'app/workspaces/watchlist/watchlist.component.scss', 'styles.scss',
];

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

describe('v277 §1.2: every --warn reader is kept with a glyph, exempt with a reason, or pending', () => {
  const readers = warnReaders();
  const listed = [...Object.keys(KEEP), ...Object.keys(EXEMPT), ...PENDING_WARN];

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

  it('gives the glyph a fixed box and a gap before its words', () => {
    expect(componentCss('app/ui/icon.ts')).toMatch(/:host\(\.glyph\) \{\s*flex: none;\s*margin-inline-end: var\(--space-4\);\s*\}/);
  });
});

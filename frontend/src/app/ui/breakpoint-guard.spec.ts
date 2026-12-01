import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { BREAKPOINTS } from './breakpoints';

/* Declared floors, and the max-width form of each (floor - 1). An @media
 * cannot read var(), so these literals are duplicated from breakpoints.ts by
 * necessity -- this test is what keeps the two in step. v252 §1.5: the walk
 * covers all of src/ and .scss, so the CSS-only token partials (which keep
 * raw @media, index Handoff 14) are held to the same values. */
const ALLOWED = new Set(
  Object.values(BREAKPOINTS).flatMap((v) => [String(v), String(v - 1)]),
);

/** Genuinely bespoke, documented in spec v95 §6; _breakpoints.scss is pinned
 * by scss-foundation.spec.ts's compile test instead. */
const EXEMPT = ['styles/_breakpoints.scss', 'shell/tape/tape.component.scss', 'workspaces/watchlist/earnings-calendar.component.scss'];

/** 80% of the 357 files walked on 2026-12-01. */
const MIN_FILES = 285;

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((entry) => {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.(ts|css|scss)$/.test(entry) && !/\.spec\.ts$/.test(entry) ? [path] : [];
  });
}

describe('breakpoint discipline', () => {
  const root = join(process.cwd(), 'src');
  const files = walk(root).map((path) => ({ path, relative: path.slice(root.length + 1).replace(/\\/g, '/') }));

  it('walks every .ts, .css and .scss under src/, styles/ included', () => {
    const names = files.map(({ relative }) => relative);
    expect(names.length).toBeGreaterThan(MIN_FILES);
    expect(names).toEqual(expect.arrayContaining(['styles/_tokens.scss', 'styles.scss', 'app/ui/button.ts']));
  });

  it('uses only declared breakpoint values in width queries', () => {
    const offenders: string[] = [];
    for (const { path, relative } of files) {
      if (EXEMPT.some((e) => relative.endsWith(e))) continue;
      const widths = [...readFileSync(path, 'utf8')
        .matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
      for (const width of widths) {
        if (!ALLOWED.has(width)) offenders.push(`${relative}: ${width}px`);
      }
    }
    // A value outside the declared set puts the stylesheet and
    // ViewportService on different scales -- the defect breakpoints.ts's own
    // docstring warns about, and the one v95 A2 found in shell.css.
    expect(offenders).toEqual([]);
  });
});

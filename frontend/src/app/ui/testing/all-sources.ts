import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Every .ts, .css, .scss and .html under frontend/src: the scope of the
 * colour and radius gates (spec v167 §5, amendment 3; v252 §1.5 adds .scss).
 * Unlike callSites() it reaches ui/, testing/, every component stylesheet,
 * styles.scss and index.html. Left out: *.spec.ts, and the styles/ directory
 * (the partials: primitives.spec.ts checks the two token files under their
 * own rules, and allStyleSources() below walks them for the SCSS rules).
 *
 * Names are relative to src/ with forward slashes ('app/ui/button.ts',
 * 'index.html') and sorted, so an allow-list Map keys on them on Windows
 * too. cwd is frontend/ under `ng test`, as for every spec in this repo.
 */
const SRC = join(process.cwd(), 'src');
const STYLES = join(SRC, 'styles');

/** 80% of the 352 files walked on 2026-12-01: fewer means the walk broke. */
export const MIN_SOURCES = 281;
/** 80% of the 8 .scss files under src/ on 2026-12-01; the move only adds more. */
export const MIN_STYLE_SOURCES = 6;

export type Source = { name: string; source: string };

function walk(dir: string, keep: (entry: string) => boolean, skip: string | null, out: Source[]): void {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (full !== skip) walk(full, keep, skip, out);
      continue;
    }
    if (!keep(entry)) continue;
    out.push({ name: full.slice(SRC.length + 1).replace(/\\/g, '/'), source: readFileSync(full, 'utf8') });
  }
}

/** Name order, once the walk is long enough to be believed. Exported for its spec. */
export function sorted(out: Source[], min: number, what: string): Source[] {
  if (out.length < min) throw new Error(`${what} walked ${out.length} files, fewer than ${min}: the walk is broken`);
  return out.sort((a, b) => a.name.localeCompare(b.name));
}

export function allSources(): Source[] {
  const out: Source[] = [];
  walk(SRC, (entry) => /\.(ts|css|scss|html)$/.test(entry) && !entry.endsWith('.spec.ts'), STYLES, out);
  return sorted(out, MIN_SOURCES, 'allSources()');
}

/** Every .scss under src/, styles/ included: the scope of the v252 source rules. */
export function allStyleSources(): Source[] {
  const out: Source[] = [];
  walk(SRC, (entry) => entry.endsWith('.scss'), null, out);
  return sorted(out, MIN_STYLE_SOURCES, 'allStyleSources()');
}

/**
 * Removes block comments, HTML comments and line comments, so a hex quoted
 * in prose (button.ts's contrast note) or a radius named in a comment stays
 * legal. A `//` counts as a comment only at the start of a line or after
 * whitespace: the `//` of `https://` follows a colon and is kept.
 */
export function stripComments(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/(^|\s)\/\/[^\n]*/gm, '$1');
}

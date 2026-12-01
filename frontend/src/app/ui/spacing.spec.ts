import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';

/** Static guards for the spacing rule. jsdom neither resolves var() nor lays
 * out the page, so these intentionally inspect the source text. */
const SRC = join(process.cwd(), 'src');

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.(ts|css|scss)$/.test(name) && !name.endsWith('.spec.ts') ? [path] : [];
  });
}

const FILES = walk(SRC).map((path) => ({ path: relative(SRC, path).replace(/\\/g, '/'), text: readFileSync(path, 'utf8') }));

describe('the spacing walk', () => {
  it('reads every .ts, .css and .scss under src/ (285 = 80% of 2026-12-01)', () => {
    expect(FILES.length).toBeGreaterThan(285);
    expect(FILES.map(({ path }) => path)).toContain('styles/_tokens.scss');
  });
});

const RUNTIME_DEFINED = new Set<string>([
  '--heat', // calendar.ts binds [style.--heat] per cell
]);

function definedTokens(): Set<string> {
  const out = new Set<string>(RUNTIME_DEFINED);
  for (const { text } of FILES) {
    for (const m of text.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)) out.add(m[1]);
    for (const m of text.matchAll(/\[style\.(--[a-zA-Z0-9-]+)\]/g)) out.add(m[1]);
    for (const m of text.matchAll(/setProperty\(\s*['\"](--[a-zA-Z0-9-]+)['\"]/g)) out.add(m[1]);
  }
  return out;
}

describe('design tokens are defined before they are used', () => {
  it('references no custom property that nothing defines', () => {
    const defined = definedTokens();
    const missing: string[] = [];
    for (const { path, text } of FILES) {
      const source = text.replace(/\/\*[\s\S]*?\*\//g, '');
      for (const m of source.matchAll(/var\((--[a-zA-Z0-9-]+)(\s*,)?/g)) {
        if (!m[2] && !defined.has(m[1])) missing.push(`${path}: ${m[1]}`);
      }
    }
    expect([...new Set(missing)]).toEqual([]);
  });
});

const PANEL_ELEMENTS = /^(sb-panel|sb-section-head|sb-async|sb-data-table|sb-exit-quality|sb-strategy-contribution)$/;
const LAYOUT_CLASSES = new Set(['panels', 'chart-grid', 'kpi-row', 'bottom-row', 'split', 'section', 'breakdowns', 'sb-stack', 'sb-row']);

function stylesOf(text: string): string {
  const at = text.indexOf('styles:');
  return (at < 0 ? '' : text.slice(at)).replace(/^styles:\s*`/, '').replace(/\/\*[\s\S]*?\*\//g, '');
}

function panelClassesOf(text: string): Set<string> {
  const out = new Set<string>();
  for (const m of text.matchAll(/<sb-panel\b[^>]*?\bclass="([^"]+)"/g)) {
    m[1].split(/\s+/).forEach((c) => out.add(c));
  }
  return out;
}

/** v252: the .component.scss files beside a .ts (the move writes them), comments
 *  stripped, so the margin check pairs the template's panel classes with the
 *  styles wherever they live. `<base>.` keeps trades.columns.ts off trades.ts. */
function ownStyles(tsPath: string): string {
  const prefix = tsPath.replace(/\.ts$/, '.');
  return FILES.filter((f) => f.path.startsWith(prefix) && f.path.endsWith('.component.scss'))
    .map((f) => f.text.replace(/\/\*[\s\S]*?\*\//g, ''))
    .join('\n');
}

function isPanelLevel(selector: string, panelClasses: Set<string>): boolean {
  const last = selector.trim().split(/\s+/).pop() ?? '';
  if (PANEL_ELEMENTS.test(last)) return true;
  const cls = /^\.([a-zA-Z0-9_-]+)/.exec(selector.trim());
  return cls !== null && (LAYOUT_CLASSES.has(cls[1]) || panelClasses.has(cls[1]));
}

describe('spacing between panels comes from the stack gap, not margins', () => {
  it('declares no outer margin on a panel-level selector', () => {
    const offenders: string[] = [];
    let styled = 0;
    for (const { path, text } of FILES.filter((f) => f.path.startsWith('app/workspaces/') && f.path.endsWith('.ts'))) {
      const panelClasses = panelClassesOf(text);
      const styles = `${stylesOf(text)}\n${ownStyles(path)}`;
      if (styles.trim()) styled += 1;
      for (const m of styles.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        const body = m[2];
        const margin = /margin(-top|-bottom|-block)?\s*:\s*([^;]+)/.exec(body);
        if (!margin || /^\s*(0|auto)\s*$/.test(margin[2])) continue;
        for (const selector of m[1].split(',').map((s) => s.trim()).filter(Boolean)) {
          if (!isPanelLevel(selector, panelClasses)) continue;
          offenders.push(`${path}|${selector}`);
        }
      }
    }
    expect(styled).toBeGreaterThan(56);
    expect(offenders).toEqual([]);
  });
});

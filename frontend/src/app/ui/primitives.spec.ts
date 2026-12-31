import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { focusHeading } from './focus-heading';
import { allSources, allStyleSources, stripComments } from './testing/all-sources';
import { callSites } from './testing/call-sites';
import { globalCss } from './testing/component-css';
import { resolveToken } from './testing/resolve-token';
import { resolveTokenIn } from './testing/theme-tokens';
import { THEME_PREF_KEY } from './theme.service';

/** v252: the template-bearing call sites only. callSites() also yields every .component.scss, whose
 *  comments may name a tag (`<input>`); the raw-element gates read markup, the style gates read both. */
const markupSites = () => callSites().filter((site) => !site.name.endsWith('.scss'));

/**
 * Raw buttons that stay raw, each with the reason.
 *
 * Four entries, all whole-surface hit areas, and it should stay that way. A
 * gate that starts life with a fistful of exceptions teaches everyone that
 * exceptions are normal.
 */
const RAW_BUTTON_ALLOWLIST = new Map<string, string>([
  // The toast is a div holding three raw buttons: the body (a full-bleed
  // icon, label and message surface that opens the target), the dismiss cross
  // and the "+N more" strip under the stack. Each is a surface or a strip with
  // its own geometry, not an sb-button variant.
  ['shell/toast-host.ts', 'class="toast'],
  // The whole activity row IS the drawer trigger (v179 §6a.4) -- icon, arrow,
  // ticker, detail and time laid out inside one native button, so the row
  // gets keyboard activation and focus for free. sb-button's variants style a
  // labelled control, not a row of mixed content; a row variant would be used
  // exactly once.
  ['workspaces/dashboard/panels/recent-activity.ts', 'class="event-hit"'],
  // The More tab IS a tab-bar cell -- glyph over label, laid out exactly like
  // its sibling <a class="tab"> cells so the five read as one bar. A button
  // variant would style a labelled control, not a bar cell (v195 V195-18).
  ['shell/phone-tab-bar.ts', 'class="tab more"'],
  // The More sheet's search row IS a field-shaped trigger for the palette --
  // glyph and placeholder text across the sheet's full width. It opens the
  // palette rather than taking input, so it is not a text input (v195 V195-18).
  ['shell/more-sheet.ts', 'class="search"'],
  // v203 shell controls: each is a chip, an edge tab or a full-width strip with its own
  // geometry (dot + words, a rotated 40px tab, a state line), not a labelled button. They pad
  // to 44px with .sb-hit and carry their own accessible names.
  ['shell/alarm-chip.ts', 'class="alarm-chip sb-hit"'],
  ['shell/live/live-edge-tab.ts', 'class="edge-tab sb-hit"'],
  ['shell/live/live-strip.ts', 'class="live-strip sb-hit"'],
  // v254: the folded live column is one full-height 56px strip of icons and counts.
  ['shell/live/live-fold-strip.ts', 'class="fold-strip sb-hit"'],
  // v227: the voice chip is a top-bar chip like the alarm chip -- speaker glyph
  // + state word, padded to 44px by .sb-hit, aria-label naming its action.
  ['shell/voice-chip.ts', 'class="voice-chip sb-hit"'],
  // v259: the phone intraday pill is a top-bar chip of the same family -- a 44px
  // target around a 24px face, named by its aria-label.
  ['shell/intraday-pill.ts', 'class="intraday-pill"'],
  // v277 §2.1: a timeline block is an absolutely positioned span of a lane, sized and tinted by
  // data, not a button style. It pads to 44px with .sb-hit and carries its own accessible name.
  ['workspaces/versions/versions.ts', 'class="timeline-block sb-hit"'],
  // v277 §3.2: the bar's status button is a state readout (risk glyph, state words, "+n") that
  // opens its list, not a labelled button style. It pads to 44px with .sb-hit and names itself.
  ['shell/status/status-button.ts', 'class="status-trigger sb-hit"'],
]);

describe('no call site hand-rolls a button', () => {
  for (const { name, source } of markupSites()) {
    it(`${name} routes every button through sb-button`, () => {
      const allowed = RAW_BUTTON_ALLOWLIST.get(name);
      const raw = [...source.matchAll(/<button\b[^>]*>/gs)]
        .map(([tag]) => tag.replace(/\s+/g, ' '))
        .filter((tag) => !tag.includes('sb-button'))
        .filter((tag) => !(allowed && tag.includes(allowed)));
      expect(raw).toEqual([]);
    });
  }
});

/**
 * Raw form controls that stay raw, each with the reason it cannot be wrapped.
 * Adding a name here is a claim about the control, so it needs a reason.
 */
const RAW_CONTROL_ALLOWLIST = new Map<string, string>([
  // A file input cannot be wrapped: the picker only opens from a real click
  // on the real element, and re-dispatching one loses the user-activation
  // that browsers require.
  ['workspaces/system/settings-tab.ts', 'type="file"'],
  // v275: the Credit page's CV picker, for the same reason as the .env
  // import above -- the picker opens only from a real click on the input.
  ['workspaces/credit/cv-upload.ts', 'type="file"'],
  // The command palette's field is an ARIA combobox (v195 §3.1): it carries
  // role="combobox", aria-activedescendant and aria-controls and owns the
  // arrow and Enter keys for the listbox under it. sb-text-input wraps a
  // plain field and exposes none of that; growing it a combobox mode for one
  // call site would be the worse trade.
  ['shell/palette/command-palette.ts', 'role="combobox"'],
  // v227: the voice rate slider. A range input has no primitive (this is the
  // app's only one), and a ui/ wrapper used exactly once is the worse trade;
  // its thumb takes the --hit-min square from voice-settings.ts.
  ['workspaces/system/voice-settings.ts', 'type="range"'],
]);

describe('no call site hand-rolls a form control', () => {
  for (const { name, source } of markupSites()) {
    it(`${name} routes every input and select through a primitive`, () => {
      const allowed = RAW_CONTROL_ALLOWLIST.get(name);
      const raw = [...source.matchAll(/<(input|select)\b[^>]*>/gs)]
        .map(([tag]) => tag.replace(/\s+/g, ' '))
        .filter((tag) => !(allowed && tag.includes(allowed)));
      expect(raw).toEqual([]);
    });
  }
});

/**
 * Promoted classes a call site may still define, each with the reason
 * sb-section-head cannot cover it. Adding a name here is a claim about
 * the file, so it needs a reason.
 */
const PROMOTED_ALLOWLIST = new Map<string, string[]>([
  // Trade detail's heading row (role=heading, level 2) is a ticker span plus a live sb-status-indicator --
  // rich content, not a string. sb-section-head's `heading` input is
  // `string` only (Task 5's given design); there is no slot to project a
  // component into in its place.
  ['workspaces/trades/trade-detail.component.scss', ['head']],
  // v252 batch 4: three analytics tabs style a `.note`, a small muted caption paragraph under a
  // panel (edge, runner-endings: one rule; override-fidelity-panel: grouped with `.waiting-on`
  // and `.recorded`). Inline they were minified mid-line, so the line-anchored pattern above
  // never saw them; the move writes one selector per line and exposes them. It is not the
  // promoted `note` composite, and the move must compile identically.
  ['workspaces/analytics/tabs/edge.component.scss', ['note']],
  ['workspaces/analytics/tabs/override-fidelity-panel.component.scss', ['note']],
  ['workspaces/analytics/tabs/runner-endings.component.scss', ['note']],
  // v252 batch 5: the same exposure. why-panel groups `.note` into `.parts, .note, .caveat`
  // (a margin-top) and cancels-summary into `.caption, .note, .as-of, ...` (a muted caption
  // line): grouped local rules, not the promoted composite.
  ['workspaces/trades/why/why-panel.component.scss', ['note']],
  ['workspaces/cancels/cancels-summary.component.scss', ['note']],
  // v259: `.note, .empty` is one muted caption line, not the promoted composite.
  ['workspaces/dashboard/panels/intraday-flips.component.scss', ['note']],
]);

/**
 * Valence classes a call site's own stylesheet may still carry, each with the reason.
 * Adding a name here is a claim about the file, so it needs a reason.
 */
const VALENCE_ALLOWLIST = new Map<string, string[]>([
  // Both sections group `.muted` into one rule with `.aside-note` and `.as-of`
  // (`.aside-note, .muted, .as-of { color: var(--text-muted); }`), which paints a
  // `<p class="muted">` placeholder. Inline, the list sat on one line, so the line-anchored
  // pattern below never saw it; the v252 move writes one selector per line and exposes it. Left
  // as is: the move must compile identically, and the group is a shared grey, not a forked red/green.
  ['shell/live/live-awaiting-section.component.scss', ['muted']],
  ['shell/live/live-heat-section.component.scss', ['muted']],
  // v252 batch 5: why-panel groups `.muted` as `dt, .muted { color: var(--text-secondary); }`,
  // a shared grey, not a forked red/green; the move must compile identically.
  ['workspaces/trades/why/why-panel.component.scss', ['muted']],
]);

describe('the valence law is not forked', () => {
  for (const { name, source } of callSites()) {
    it(`${name} does not redefine .pos, .neg or .muted`, () => {
      const allowed = new Set(VALENCE_ALLOWLIST.get(name) ?? []);
      const offenders = ['pos', 'neg', 'muted'].filter((cls) =>
        !allowed.has(cls) && new RegExp(`^\\s*\\.${cls}\\s*[,{]`, 'm').test(source),
      );
      expect(offenders).toEqual([]);
    });
  }
});

describe('no call site redefines a promoted composite', () => {
  const PROMOTED = ['head', 'row-link', 'note', 'chips'];
  for (const { name, source } of callSites()) {
    it(`${name} defines none of the promoted classes`, () => {
      const allowed = new Set(PROMOTED_ALLOWLIST.get(name) ?? []);
      const offenders = PROMOTED.filter((cls) =>
        !allowed.has(cls) && new RegExp(`^\\s*\\.${cls}\\s*[,{]`, 'm').test(source),
      );
      expect(offenders).toEqual([]);
    });
  }
});

/**
 * Colour literals outside the token files -- spec v167 §5, which extends
 * the gate this block used to be (hex only, over callSites() only).
 *
 * Scope: allSources() -- every .ts/.css/.html under src/, so ui/, every
 * stylesheet, styles.scss and index.html, minus specs and styles/.
 * Pattern: a hex literal, or rgb()/rgba()/hsl()/hsla() in either the comma
 * or the space syntax. (?<!&) keeps an HTML numeric character reference
 * (a glyph entity such as &#9650;) from reading as a hex colour; since v241
 * none is left in the sources (icon-glyphs.spec.ts keeps the replaced
 * marker glyphs out), but the lookbehind costs nothing. Comments are
 * stripped first, so a hex quoted in prose (button.ts's contrast note)
 * stays legal.
 *
 * An entry here is a copy of a token that cannot read var(). The list of
 * literals a file may hold is exact and in source order, so a third copy
 * fails as surely as a new hue.
 */
const COLOUR_RE = /(?<!&)#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(/g;

const HEX_ALLOWLIST = new Map<string, string[]>([
  // The four cold-load copies, in file order: the theme-color meta (Trading
  // desk, the default look since v277), DESK_BG and NAVY_BG in index.html's
  // pre-paint script, and the inline html/body ground (Trading desk). They
  // paint before any stylesheet has loaded, so they cannot read var(--bg); the
  // cold-load describes below fail the moment one drifts from _palette.scss.
  ['index.html', ['#0b0c0e', '#0b0c0e', '#00131f', '#0b0c0e']],
]);

describe('no colour is declared outside the token files', () => {
  for (const { name, source } of allSources()) {
    it(`${name} declares no colour literal`, () => {
      const found = [...stripComments(source).matchAll(COLOUR_RE)].map(([literal]) => literal);
      expect(found).toEqual(HEX_ALLOWLIST.get(name) ?? []);
    });
  }
});

/**
 * _tokens.scss under its own rules (spec v167 §5). _palette.scss is tier 1, the
 * only file free to hold hued literals. _tokens.scss keeps hex only on the
 * seven names jsdom and chart-palette.spec read as literals, and
 * rgb()/rgba() only inside the four tier-3 shadow and scrim tokens, black
 * or white at some alpha. A hued glow derives from a tier-2 token with
 * color-mix(), so a palette change reaches it. hsl() is in neither file.
 */
const TOKENS_HEX_ALLOWED = new Set([
  '--chart-1', '--chart-2', '--chart-3', '--chart-4', '--chart-5', '--chart-6', '--quality-4',
]);
/* v168 amendment 8 added the hover-lift shadow; v195 §1.2 deleted it. The
 * panel shadow is `none` under v195 and stays allowed, not required. */
const TIER3_RGB = new Set(['--panel-shadow', '--shadow-overlay', '--scrim-soft']);

describe('_tokens.scss holds no hued literal (v167 §5)', () => {
  const styles = (file: string) =>
    stripComments(readFileSync(join(process.cwd(), 'src/styles', file), 'utf8'));
  const TOKENS = styles('_tokens.scss');
  const declarations = [...TOKENS.matchAll(/(--[\w-]+):\s*([^;]+);/g)]
    .map(([, name, value]) => ({ name, value }));
  const hexIn = (text: string) => text.match(/(?<!&)#[0-9a-fA-F]{3,8}\b/g) ?? [];
  const rgbIn = (text: string) => text.match(/\brgba?\(/g) ?? [];
  const count = (find: (text: string) => string[]) =>
    declarations.reduce((n, { value }) => n + find(value).length, 0);

  it('keeps hex only on the seven allowed names', () => {
    const offenders = declarations
      .filter(({ name, value }) => hexIn(value).length > 0 && !TOKENS_HEX_ALLOWED.has(name))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('keeps rgb()/rgba() inside the tier-3 shadow and scrim tokens only', () => {
    const offenders = declarations
      .filter(({ name, value }) => rgbIn(value).length > 0 && !TIER3_RGB.has(name))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('declares no colour outside a custom property', () => {
    expect(hexIn(TOKENS)).toHaveLength(count(hexIn));
    expect(rgbIn(TOKENS)).toHaveLength(count(rgbIn));
  });

  it('uses only black or white in those rgb()/rgba() calls', () => {
    const channels = [...TOKENS.matchAll(/\brgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/g)]
      .map(([, r, g, b]) => `${r} ${g} ${b}`);
    expect(channels.length).toBeGreaterThan(0);
    expect(channels.filter((rgb) => rgb !== '0 0 0' && rgb !== '255 255 255')).toEqual([]);
  });

  it('uses hsl() in neither token file', () => {
    expect(TOKENS).not.toMatch(/\bhsla?\(/);
    expect(styles('_palette.scss')).not.toMatch(/\bhsla?\(/);
  });
});

/**
 * The cold-load copies of --bg (spec v167 §7). They cannot read var(), so
 * they are copies, and copies drift: before v167 all four said #0a0b10
 * while --bg said #0c0f16. These cases make a palette change that forgets
 * them fail here instead of flashing the old ground on a cold load and
 * leaving a stale PWA title bar.
 */
describe('the cold-load copies equal the resolved Trading desk --bg (v167 §7, v277)', () => {
  const bg = resolveToken('--bg').toLowerCase();
  const read = (file: string) => readFileSync(join(process.cwd(), file), 'utf8');

  it('reads the desk ground, not the Navy one', () => {
    expect(bg).toBe(resolveToken('--desk-950').toLowerCase());
    expect(bg).not.toBe(resolveTokenIn('navy', '--bg').toLowerCase());
  });

  it.each([
    { case: 'the theme-color meta', pattern: /<meta name="theme-color" content="([^"]+)">/ },
    { case: 'the inline cold-load ground', pattern: /<style>html, body \{ background: ([^;]+); \}<\/style>/ },
  ])('index.html paints $case in the desk --bg', ({ pattern }) => {
    const found = read('src/index.html').match(pattern);
    expect(found?.[1].toLowerCase()).toBe(bg);
  });

  it("the manifest's theme_color and background_color are the desk --bg", () => {
    const manifest = JSON.parse(read('public/manifest.webmanifest'));
    expect(manifest.theme_color.toLowerCase()).toBe(bg);
    expect(manifest.background_color.toLowerCase()).toBe(bg);
  });
});

/**
 * v225, v277: the chosen look paints from the first frame. index.html's
 * inline script reads ui.theme before the bundle parses and mirrors
 * ui/theme.service.ts readTheme: Dark blue only for exactly 'navy', Trading
 * desk otherwise (a stored 'graphite', missing, junk, or a throwing
 * localStorage). It always sets data-theme. For Dark blue it also swaps the
 * theme-color meta and adds a Navy ground scoped to html[data-theme="navy"],
 * so a later switch to Trading desk drops it. The manifest carries the desk
 * ground, the default.
 */
describe('the pre-paint theme script (v225, v277)', () => {
  const INDEX = readFileSync(join(process.cwd(), 'src/index.html'), 'utf8');
  const script = INDEX.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? '';
  const html = document.documentElement;
  const DESK = resolveToken('--bg').toLowerCase();
  const NAVY = resolveTokenIn('navy', '--bg').toLowerCase();
  let meta: HTMLMetaElement;

  const run = () => new Function(script)();
  const injected = () =>
    [...document.head.querySelectorAll('style')].filter((s) => s.textContent!.includes('html[data-theme="navy"]'));

  beforeEach(() => {
    meta = document.createElement('meta');
    meta.name = 'theme-color';
    meta.content = '';
    document.head.appendChild(meta);
  });

  afterEach(() => {
    meta.remove();
    injected().forEach((s) => s.remove());
    delete html.dataset['theme'];
    localStorage.removeItem(THEME_PREF_KEY);
    vi.restoreAllMocks();
  });

  it('holds each ground once: DESK_BG is --desk-950, NAVY_BG is --doctena-950', () => {
    const desk = script.match(/var DESK_BG = '([^']+)';/)?.[1].toLowerCase();
    const navy = script.match(/var NAVY_BG = '([^']+)';/)?.[1].toLowerCase();
    expect(desk).toBe(resolveToken('--desk-950').toLowerCase());
    expect(desk).toBe(DESK);
    expect(navy).toBe(resolveToken('--doctena-950').toLowerCase());
    expect(navy).toBe(NAVY);
    expect(script.match(/#[0-9a-f]{6}/gi)).toHaveLength(2);
  });

  it('sits after the theme-color meta and before the inline ground style', () => {
    const at = INDEX.indexOf('<script>');
    expect(at).toBeGreaterThan(INDEX.indexOf('<meta name="theme-color"'));
    expect(at).toBeLessThan(INDEX.indexOf('<style>html, body {'));
  });

  it(`turns Dark blue only on exactly 'navy' under ${THEME_PREF_KEY}, reading storage inside try/catch`, () => {
    expect(script).toContain(`localStorage.getItem('${THEME_PREF_KEY}') === 'navy'`);
    expect(script).toMatch(/try \{[\s\S]*\} catch \(e\) \{/);
    expect(script).not.toMatch(/graphite/i);
  });

  it('paints Dark blue when ui.theme is navy: attribute, meta and a scoped ground', () => {
    localStorage.setItem(THEME_PREF_KEY, 'navy');
    run();
    expect(html.dataset['theme']).toBe('navy');
    expect(meta.content.toLowerCase()).toBe(NAVY);
    const rules = injected();
    expect(rules).toHaveLength(1);
    expect(rules[0].textContent).toBe(
      `html[data-theme="navy"], html[data-theme="navy"] body { background: ${resolveToken('--doctena-950')}; }`,
    );
  });

  it.each([null, 'desk', 'graphite', 'NAVY', 'navy ', '', 'black'])('paints Trading desk for %j: attribute and meta, no injected ground', (stored) => {
    if (stored !== null) localStorage.setItem(THEME_PREF_KEY, stored);
    run();
    expect(html.dataset['theme']).toBe('desk');
    expect(meta.content.toLowerCase()).toBe(DESK);
    expect(injected()).toHaveLength(0);
  });

  it('swallows a throwing localStorage and paints Trading desk, the default', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('denied', 'SecurityError'); });
    expect(run).not.toThrow();
    expect(html.dataset['theme']).toBe('desk');
    expect(meta.content.toLowerCase()).toBe(DESK);
  });

  it('runs without a theme-color meta in the document', () => {
    meta.remove();
    localStorage.setItem(THEME_PREF_KEY, 'navy');
    expect(run).not.toThrow();
    expect(html.dataset['theme']).toBe('navy');
  });

  it('says beside the cold-load copies that the manifest takes the Trading desk ground', () => {
    expect(INDEX).toMatch(/manifest\.webmanifest takes the Trading desk ground/);
    expect(INDEX).not.toMatch(/manifest\.webmanifest takes the Navy ground/);
    const manifest = JSON.parse(readFileSync(join(process.cwd(), 'public/manifest.webmanifest'), 'utf8'));
    expect(manifest.theme_color.toLowerCase()).toBe(DESK);
  });
});

/**
 * v277 §1.1: 'graphite' (the retired Black) survives only as a stored value
 * readTheme reads as Trading desk. No source writes it, compares against it
 * or styles it; specs may still name it as a legacy input.
 */
describe('no source names the retired graphite theme (v277)', () => {
  const RETIRED = /(['"`])graphite\1|data-theme="graphite"/;
  for (const { name, source } of allSources()) {
    it(`${name} names no graphite theme value`, () => {
      expect(stripComments(source)).not.toMatch(RETIRED);
    });
  }
});

describe('every allowlist entry is justified', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/primitives.spec.ts'), 'utf8');

  // PROMOTED_ALLOWLIST is this file's own addition (v54 Task 5, the
  // trade-detail.ts rich-heading exception) -- the plan's own list here
  // named only the three it introduced, but the principle is general.
  for (const list of [
    'RAW_CONTROL_ALLOWLIST', 'RAW_BUTTON_ALLOWLIST', 'HEX_ALLOWLIST', 'PROMOTED_ALLOWLIST', 'VALENCE_ALLOWLIST',
  ]) {
    it(`${list} has a comment above every entry`, () => {
      const body = SOURCE.slice(SOURCE.indexOf(`const ${list}`));
      const block = body.slice(0, body.indexOf(']);'));
      const entries = [...block.matchAll(/^\s*\[['"]/gm)];
      const comments = [...block.matchAll(/^\s*\/\//gm)];
      expect(comments.length).toBeGreaterThanOrEqual(entries.length);
    });
  }
});

/**
 * G3 -- a non-inset box-shadow appears in exactly two rules of styles.scss,
 * .sb-panel (in flow, --panel-shadow) and .elev-overlay (out of flow,
 * --shadow-overlay), in that order. v168 §3 #5 added a hover lift and a
 * button glow in styles/_motion.scss; v195 §1.2 deleted both, so _motion.scss
 * casts none. No component casts one itself.
 *
 * Superseded by v167 (docs/superpowers/specs/2026-10-16-v167-arctic-navy-token-foundation-design.md §3):
 * this gate used to allow exactly one shadow, the L3 rule (spec v54 D2's
 * one-shadow law).
 *
 * `inset` is deliberately exempt and is not a loophole: an inset shadow is a
 * border drawn inside the box, not elevation. The four in this codebase are
 * the active-nav indicator, two focus/selection rings and the today marker,
 * and rewriting them as borders would change layout for no gain.
 */
describe('G3: only the two elevation rules cast a shadow', () => {
  const shadows = (source: string) =>
    [...source.matchAll(/box-shadow:\s*([^;]+);/g)]
      .map(([, value]) => value.trim())
      .filter((value) => !value.startsWith('inset'));

  for (const { name, source } of callSites()) {
    it(`${name} casts no elevation shadow`, () => {
      expect(shadows(source)).toEqual([]);
    });
  }

  it('styles.scss casts exactly two, both tokens, the panel first', () => {
    expect(shadows(globalCss())).toEqual(['var(--panel-shadow)', 'var(--shadow-overlay)']);
  });

  it('_motion.scss casts no shadow: its cue edge is inset (v195 §1.2, v277 §2.6)', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    expect(shadows(motion)).toEqual([]);
    expect(motion).toContain('box-shadow: inset 3px 0 0 var(--att-color)');
  });
});

/**
 * No raw or retired radius -- spec v167 §3 and §5. Every corner outside
 * styles/ reads one of the tier-3 targets: --panel-radius,
 * --panel-inner-radius, --pill-radius/--chip-radius or --radius-sm
 * (v252 §2.1 retired --control-radius). A px value is a corner
 * nobody classified. var(--radius) and var(--radius-chip) are retired:
 * _tokens.scss no longer declares them, so either would resolve to nothing
 * and the browser would silently square the corner. 50%, 0 and inherit
 * carry no px and stay legal.
 *
 * The value stops at `;` or `}`: one-line `styles:` strings end a rule with
 * `}` and no `;`, and running on to the next `;` would read the next
 * rule's px as this corner's.
 */
const RADIUS_DECL_RE = /border(?:-[a-z]+)*-radius:\s*([^;}]+)[;}]/g;
const RETIRED_RADIUS_RE = /var\(--radius(?:-chip)?\)/g;

describe('no raw or retired radius (v167 §3)', () => {
  for (const { name, source } of allSources()) {
    it(`${name} rounds every corner with a radius token`, () => {
      const code = stripComments(source);
      const raw = [...code.matchAll(RADIUS_DECL_RE)]
        .map(([, value]) => value.trim())
        .filter((value) => /\d+(\.\d+)?px/.test(value));
      expect(raw).toEqual([]);
      expect(code.match(RETIRED_RADIUS_RE) ?? []).toEqual([]);
    });
  }

  it('_tokens.scss declares neither --radius nor --radius-chip', () => {
    const tokens = stripComments(readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8'));
    expect(tokens).not.toMatch(/--radius:/);
    expect(tokens).not.toMatch(/--radius-chip:/);
  });
});

/* v195 §1.2 retires v168 §3 #5: no panel or card lifts on hover, so no
 * surface carries the marker class and no source names it. */
describe('v195 §1.2: no surface carries .sb-lift', () => {
  const source = (path: string) => readFileSync(join(process.cwd(), path), 'utf8');
  const SURFACES = [
    'src/app/ui/layout.ts',
    'src/app/ui/figure.ts',
    'src/app/ui/chart-container.ts',
    'src/app/ui/stat-tile.ts',
    'src/app/ui/metric-card.ts',
  ];
  for (const path of SURFACES) {
    it(`${path} marks no lift`, () => expect(source(path)).not.toMatch(/\bsb-lift\b/));
  }

  it('no source anywhere names .sb-lift', () => {
    const offenders = allSources()
      .filter(({ source: text }) => /\bsb-lift\b/.test(stripComments(text)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });
});

/* v252 §2.1 named the nested corner (--panel-inner-radius); v277 §1.4 sets
 * it and the panel's to the same 3px at every width, so a control is never
 * rounder than the panel that holds it. --control-radius is retired, so no
 * source may name it; switches, bars and dots keep --pill-radius. */
describe('v252 §2.1: controls nest inside their panels', () => {
  const sources = [...allSources(), ...allStyleSources()];

  it('names the retired --control-radius nowhere', () => {
    const offenders = sources
      .filter(({ source }) => /--control-radius\b/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(offenders).toEqual([]);
  });

  it('rounds a control no rounder than the panel that holds it: both 3px (v277 §1.4)', () => {
    expect(resolveToken('--panel-inner-radius')).toBe('3px');
    expect(resolveToken('--panel-radius')).toBe('3px');
  });
});

/* v277 §2.5: the route heading keeps programmatic focus for screen readers
 * (focusHeading sets tabindex="-1") and draws no ring: it is not a control.
 * Every control keeps the global :focus-visible ring. */
describe('a programmatically focused heading draws no ring (v277 §2.5)', () => {
  const GLOBAL = globalCss();

  it('turns the outline off for a tabindex=-1 h1 only', () => {
    expect(GLOBAL).toMatch(/h1\[tabindex=["']?-1["']?\]:is\(:focus,\s*:focus-visible\)\s*\{\s*outline:\s*none;?\s*\}/);
    expect(GLOBAL).toMatch(/(?:^|[\n}])\s*:focus-visible\s*\{\s*outline:/);
  });

  it('focusHeading still makes the heading focusable without a tab stop', () => {
    const heading = document.createElement('h1');
    heading.textContent = 'Trades';
    document.body.appendChild(heading);
    focusHeading(heading);
    expect(heading.getAttribute('tabindex')).toBe('-1');
    expect(document.activeElement).toBe(heading);
    heading.remove();
  });
});

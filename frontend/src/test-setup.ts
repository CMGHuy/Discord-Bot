import { flattenedRootCss, readFixture } from './app/ui/testing/resolve-token';
import { installPopoverPolyfill } from './app/testing/popover-polyfill';

/**
 * Put the real design tokens into the test document.
 *
 * Anything that paints to a canvas — the charts — cannot use `var(--pos)`; it
 * has to read the resolved value out of `getComputedStyle`. Without this file
 * that read comes back empty under jsdom, which is why `chart-theme.ts` used to
 * carry eight hex fallbacks. Those fallbacks were stale within one task of
 * being written (SR3's audit found them still holding the pre-SR2 palette), and
 * a stale fallback does not throw: it silently paints the previous design.
 *
 * **Flattened literals, not the CSS files (spec v167, Amendment 1).** Since
 * v167 the tokens come in tiers: _palette.scss holds the raw colours and
 * _tokens.scss refers to them (`--pos: var(--teal-400)`). jsdom resolves neither
 * a nested `var()` inside a custom property nor `color-mix()`, so injecting the
 * files would hand the charts the string `var(--teal-400)`. Instead this
 * injects one `:root` block of literals built from
 * tests/charts/resolved_tokens.json. The real browser still loads the tiers.
 *
 * **Generated, never copied by hand.** The fixture is written by
 * `python scripts/dev/dump_tokens.py`, and two tests keep it honest: the
 * TypeScript resolver must reproduce it (`ui/resolve-token.spec.ts`) and so
 * must the Python one (`tests/charts/test_chart_theme.py`). A token edit
 * without regenerating fails both, so this document cannot fall behind the
 * stylesheet the way the old fallbacks did.
 *
 * **`readFileSync`, not `import … from '…?raw'`.** `?raw` was tried first and
 * fails silently here in a way worth recording: the Angular compiler claims
 * every `.css` import ahead of Vite's `?raw` handler, the import resolves to an
 * **empty string**, and the injected `<style>` ends up empty — so every token
 * read still returns `''` and the only symptom is a chart with no colours.
 * `ui/tokens.spec.ts` hit the same wall and reads the file the same way.
 *
 * Resolved from `process.cwd()` rather than `import.meta.url`, for the reason
 * that file records: under `@angular/build:unit-test` the module's own URL is
 * an `http:` one, which `readFileSync` rejects. `ng test` always runs with the
 * frontend project root as its working directory.
 *
 * Appended to `<head>` on the shared jsdom document, once per worker. Nothing
 * removes it: every test in the process wants the tokens, and a per-test
 * teardown would only create an ordering rule to get wrong.
 */
const style = document.createElement('style');
style.textContent = flattenedRootCss(readFixture());
document.head.appendChild(style);

/**
 * Motion is off in every spec unless the spec asks (spec v253 §1.1):
 * `MotionService.animate()` is false, so count-up text is final after one
 * detectChanges(), draw-in never clips, exits close at once. Opt in with
 * provideMotion(true), or provideMotion('live') for the OS media query.
 *
 * A global, not a TestBed provider: under `ng test` this file is a separate
 * module copy, so a provideMotion imported here would carry a different
 * MOTION_FIXED token and do nothing. MOTION_FIXED's root factory reads this
 * key; keep it in step with MOTION_TEST_DEFAULT_KEY (motion.service.spec.ts
 * checks it).
 */
(globalThis as Record<string, unknown>)['__sbMotionTestDefault'] = false;

/**
 * The Popover API, for every spec (spec v194 A1).
 *
 * sb-hint shows its popover through showPopover(), and every sb-panel heading
 * renders an sb-hint, so a page spec that hovers any heading needs the API.
 * Per-spec installation (the dialog polyfill's pattern) would leave that
 * failure waiting in whichever page spec first hovers a panel. Patching
 * HTMLElement.prototype from here is safe under `ng test` for the reason the
 * motion default above records: prototypes are shared, only module
 * singletons are not. See app/testing/popover-polyfill.ts for what it does
 * and does not simulate.
 */
installPopoverPolyfill();


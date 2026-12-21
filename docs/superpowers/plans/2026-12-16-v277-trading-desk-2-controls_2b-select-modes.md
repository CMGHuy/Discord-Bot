# v277 — Trading desk, release 2, part 2b: specs choose the `sb-select` mode

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.2 Selects and dates, Testing and acceptance; "Brief-time corrections, release 2" item 3 wins over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

Task V277-25, moved out of part 2 (`_2-select.md`) when that file passed 1500 lines. It runs after V277-24: part 1's
V277-21 gave `viewportStub(viewport, { finePointer?, listboxSelect? })`, part 2's V277-23/23b/24 gave `sb-select` its
listbox (`button.select-trigger`, `ul.select-list`, `li.select-option`). Line numbers are of `main` before release 2.

Frontend narrow run, from the worktree root (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 5: Specs choose the select mode

### Task V277-25: Specs that drive a native select choose their mode

**Model:** haiku — the same provider line added to nine specs, two listbox twins copied from existing tests, and a source-scan gate in an existing pattern.

**Files:**
- Modify (tests only): `frontend/src/app/ui/controls.spec.ts`, `frontend/src/app/workspaces/analytics/scope-bar.spec.ts`, `frontend/src/app/workspaces/analytics/tabs/tuning.spec.ts`, `frontend/src/app/workspaces/calendar/calendar.spec.ts`, `frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts`, `frontend/src/app/workspaces/guide/guide.spec.ts`, `frontend/src/app/workspaces/system/voice-settings.spec.ts`, `frontend/src/app/workspaces/trades/trades.spec.ts`, `frontend/src/app/workspaces/workspace-consistency.spec.ts`
- Read only, no edit: `frontend/src/app/workspaces/trades/why/levels-block.spec.ts` — the ledger lists it, but `LevelsBlock` renders no `sb-select`; its no-controls selector `'button, a, input, select, textarea, .sources'` already counts a listbox trigger as a `button`.

**Interfaces:**
- Consumes: `viewportStub(viewport, { finePointer?, listboxSelect? })`, `ViewportService.listboxSelect` (V277-21); the listbox markup `button.select-trigger`, `li.select-option` (V277-23).
- Produces: in `trades.spec.ts`, `render(footer?: FooterFixture, providers: Provider[] = [])` (V277-27 and V277-30 call it unchanged) and the module constants `NATIVE_SELECT`, `LISTBOX_SELECT` (`Provider`s of `ViewportService`). In `workspace-consistency.spec.ts`, the gate `describe('specs that drive a native select state the select mode (v277 §2.2)', …)`.

Since V277-23, `Select` reads `ViewportService.listboxSelect()`. jsdom has no `matchMedia`, so the real service says
native and today's drivers still pass — by accident. The spec wants each driver to say which mode it tests (§2.2:
"the specs that drive a native `select` today choose their mode explicitly and both modes are covered"). Two fakes
need it to keep running at all: `trading-performance.spec.ts`'s phone fake and `guide.spec.ts`'s `fakeViewport`
are plain objects without `listboxSelect`, and both render an `sb-select` (`phone()` / picker mode), so
`this.viewport.listboxSelect()` would throw "is not a function".

- [ ] **Step 1: State the native mode in every driver**

The provider is `{ provide: ViewportService, useValue: viewportStub('md') }` — width 1024 ('md') is exactly what
the real service reports in jsdom, so nothing else about these pages changes. Add the imports where missing:
`import { ViewportService } from '<rel>/ui/breakpoints';` and `import { viewportStub } from '<rel>/ui/testing/viewport-stub';`
(`<rel>` = `.` in `ui/`, `../..` from `workspaces/<area>/`, `../../..` from `workspaces/<area>/<sub>/`).

1. `frontend/src/app/ui/controls.spec.ts` — after the imports add

```ts
/** v277 §2.2: sb-select's mode is stated, never left to jsdom's missing matchMedia. */
const NATIVE_SELECT = { provide: ViewportService, useValue: viewportStub('md') };
```

   and in `describe('input and layout components', …)`'s `beforeEach` (:134) the line becomes
   `TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), NATIVE_SELECT] });`.

2. `frontend/src/app/workspaces/analytics/tabs/tuning.spec.ts` — in `render()` (:100-108) add
   `{ provide: ViewportService, useValue: viewportStub('md') },` after the `PreferencesStore` provider.

3. `frontend/src/app/workspaces/calendar/calendar.spec.ts` — in `seed()` (:96-107) add
   `{ provide: ViewportService, useValue: viewportStub('md') },` after `CalendarStore,`, with the comment
   `// v277 §2.2: the month row's selects are driven as native selects.` above it.

4. `frontend/src/app/workspaces/system/voice-settings.spec.ts` — in `mount()` (:45-61) add
   `{ provide: ViewportService, useValue: viewportStub('md') },` after the `UTTERANCE` provider.

5. `frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts` — in
   `describe('trading performance scope on a phone (v181 §1)', …)` (:477-487) the fake becomes

```ts
        // v277 §2.2: the phone preset picker is the native select.
        { provide: ViewportService, useValue: { isPhone: signal(true), listboxSelect: signal(false) } },
```

   The four `{ isPhone: signal(false) }` fakes (:42, :547, :606, :701) stay: off the phone the panel renders
   its chip row and no `sb-select`.

6. `frontend/src/app/workspaces/guide/guide.spec.ts` — `fakeViewport` (:42-44) becomes

```ts
/** ViewportService pinned to one width: sb-drawer and sb-panel read `viewport()`, the page reads the two flags,
 *  and the phone chapter picker is driven as the native select (v277 §2.2). */
const fakeViewport = (width: Width) => ({
  viewport: signal(VIEWPORT[width]), isPhone: signal(width === 'phone'), isNarrow: signal(width !== 'desktop'),
  listboxSelect: signal(false),
});
```

7. `frontend/src/app/workspaces/analytics/scope-bar.spec.ts` — in `describe('ScopeBar fields (v246 §A2)', …)`'s
   `beforeEach` (:130-136) the providers become
   `[provideZonelessChangeDetection(), { provide: ConnectionStore, useValue: connection }, { provide: ViewportService, useValue: viewportStub('md') }]`.

8. `frontend/src/app/workspaces/trades/trades.spec.ts` — `Provider` joins the `@angular/core` import (:4); above
   `function render(` (:125) add

```ts
/** v277 §2.2: the two sb-select modes, stated by the tests that read a select. */
const NATIVE_SELECT: Provider = { provide: ViewportService, useValue: viewportStub('md') };
const LISTBOX_SELECT: Provider = {
  provide: ViewportService,
  useValue: viewportStub('md', { finePointer: true, listboxSelect: true }),
};
```

   `render` becomes `function render(footer?: FooterFixture, providers: Provider[] = []): ComponentFixture<Trades> {`
   and its providers array ends `{ provide: PreferencesStore, useValue: preferencesStub },` then `...providers,`.
   In `describe('Trades toolbar fields (v246 §A2)', …)`, `it('names every wrapped control from its field', …)`
   (:313) starts `const el = render(undefined, [NATIVE_SELECT]).nativeElement as HTMLElement;`.

- [ ] **Step 2: Add the listbox twins**

1. `frontend/src/app/ui/controls.spec.ts` — directly after the closing `});` of
   `describe('input and layout components', …)`, add:

```ts
describe('input and layout components with the listbox select (v277 §2.2)', () => {
  it('binds the listbox select two ways and keeps its label element', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ViewportService, useValue: viewportStub('md', { finePointer: true, listboxSelect: true }) },
      ],
    });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-select select')).toBeNull();
    expect(el.querySelector('sb-select label')).not.toBeNull();
    (el.querySelector('sb-select button.select-trigger') as HTMLButtonElement).click();
    fixture.detectChanges();
    (el.querySelector('sb-select li.select-option') as HTMLElement).click();
    fixture.detectChanges();
    expect(fixture.componentInstance.strategy()).toBe('rsi');
  });
});
```

2. `frontend/src/app/workspaces/analytics/scope-bar.spec.ts` — in `describe('ScopeBar fields (v246 §A2)', …)`, after
   `it('draws one caption per field and names every select from it', …)`, add:

```ts
  it('names every listbox trigger from its field when the select is a listbox (v277 §2.2)', () => {
    TestBed.overrideProvider(ViewportService, {
      useValue: viewportStub('md', { finePointer: true, listboxSelect: true }),
    });
    const fields = filterFields(create().el);
    expect(fields.map((f) => f.querySelector('select'))).toEqual([null, null, null, null, null]);
    expect(fields.map((f) => f.querySelector('button.select-trigger')!.getAttribute('aria-label')))
      .toEqual(['Range', 'Ledger', 'Strategy', 'Horizon', 'Direction']);
  });
```

3. `frontend/src/app/workspaces/trades/trades.spec.ts` — after `it('names every wrapped control from its field', …)`, add:

```ts
  it('names every wrapped control from its field when the select is a listbox (v277 §2.2)', () => {
    const el = render(undefined, [LISTBOX_SELECT]).nativeElement as HTMLElement;
    for (const [id, label] of FIELDS.filter(([id]) => id !== 'density' && id !== 'dates')) {
      expect(slot(el, id).querySelector('select'), id).toBeNull();
      expect(slot(el, id).querySelector('button.select-trigger, input')!.getAttribute('aria-label'), id).toBe(label);
    }
  });
```

- [ ] **Step 3: Gate it**

In `frontend/src/app/workspaces/workspace-consistency.spec.ts`, append at the end of the file:

```ts
/* v277 §2.2: sb-select's mode comes from ViewportService. A spec that
 * reaches the native element inside it says which mode it runs in. */
describe('specs that drive a native select state the select mode (v277 §2.2)', () => {
  const APP = join(process.cwd(), 'src/app');
  /** A query for the native element inside sb-select: 'sb-select select', 'sb-select.x select'. */
  const NATIVE_DRIVER = /sb-select[^'"`]*\sselect\b/;

  function specFiles(dir: string, out: string[] = []): string[] {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) specFiles(full, out);
      else if (entry.name.endsWith('.spec.ts')) out.push(full);
    }
    return out;
  }

  const drivers = specFiles(APP)
    .map((path) => ({ name: relative(APP, path).replace(/\\/g, '/'), source: readFileSync(path, 'utf8') }))
    .filter(({ source }) => NATIVE_DRIVER.test(source));

  it('finds the known native-select drivers', () => {
    expect(drivers.map((d) => d.name)).toEqual(expect.arrayContaining([
      'ui/controls.spec.ts',
      'workspaces/analytics/tabs/tuning.spec.ts',
      'workspaces/calendar/calendar.spec.ts',
      'workspaces/dashboard/panels/trading-performance.spec.ts',
      'workspaces/guide/guide.spec.ts',
      'workspaces/system/voice-settings.spec.ts',
    ]));
  });

  it('has every one of them state its mode through listboxSelect or viewportStub', () => {
    const silent = drivers.filter(({ source }) => !/listboxSelect|viewportStub\(/.test(source)).map((d) => d.name);
    expect(silent).toEqual([]);
  });
});
```

`readdirSync`, `readFileSync`, `join` and `relative` are already imported (:2-3).

- [ ] **Step 4: Prove the gate bites**

Temporarily delete the `{ provide: ViewportService, useValue: viewportStub('md') },` line from `voice-settings.spec.ts`
and its two imports, then run:
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: FAIL — `silent` is `['workspaces/system/voice-settings.spec.ts']`. Restore the three lines.

- [ ] **Step 5: Run every touched spec, and the partial fakes that render no select**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/controls.spec.ts --include src/app/workspaces/analytics/scope-bar.spec.ts --include src/app/workspaces/analytics/tabs/tuning.spec.ts --include src/app/workspaces/calendar/calendar.spec.ts --include src/app/workspaces/dashboard/panels/trading-performance.spec.ts --include src/app/workspaces/guide/guide.spec.ts --include src/app/workspaces/system/voice-settings.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/why/levels-block.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed.

Then the specs whose `ViewportService` fakes lack `listboxSelect` (found with
`git grep -n "provide: ViewportService" -- 'frontend/src/**/*.spec.ts' | grep -v "viewportStub(\|phoneViewport("`); none of
them renders an `sb-select`, which this run proves:

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/live/dock-state.spec.ts --include src/app/shell/tab-bar-editor.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/plan-lifecycle-diagram.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/workspaces/guide/guide.memory.spec.ts --include src/app/workspaces/guide/pipeline-diagram.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/trades/trades.routes.spec.ts`
Expected: PASS, 0 failed. A "listboxSelect is not a function" failure here means that fake now reaches an
`sb-select`: add `listboxSelect: signal(false)` to it, with the step-1 comment, and list the file in the report.

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/controls.spec.ts frontend/src/app/workspaces/analytics/scope-bar.spec.ts frontend/src/app/workspaces/analytics/tabs/tuning.spec.ts frontend/src/app/workspaces/calendar/calendar.spec.ts frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts frontend/src/app/workspaces/guide/guide.spec.ts frontend/src/app/workspaces/system/voice-settings.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts
git commit -m "test(ui): native-select specs state their sb-select mode, listbox twins and a gate (v277 V277-25)"
```


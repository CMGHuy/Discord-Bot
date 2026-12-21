# v277 — Trading desk, release 3, part 5: the status in the shell

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.2, "Testing and acceptance", "Risks" and "Brief-time corrections, release 3", items 4–7)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-61, V277-62, V277-62b. Parts 2–4 are merged first: the bar's `h1.bar-title` and `sb-parent-link` (V277-57b/58), the ranked `StatusEntry` model, `statusEntries`, `statusSummary` and `PHASE_WORDS` (V277-59/59b), `sb-status-menu` (V277-60/60c) and `sb-status-button` with its popover and drawer (V277-60b/60d). This part draws the new banners for ranks 2–4, puts the status button and the banners in the shell, and deletes what they replace: the alarm and killswitch chips, then the trend strip, the phone shock and intraday pills and the tape's market-state badge. The Live dock, strip, edge tab and fold strip stay until part 6 (V277-63): here "Open activity" still calls `DockState.reveal()`.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Releases 1 and 2 and parts 1–4 edited several of the files below: find code by selector or symbol, never by a line number quoted here, and keep every edit those tasks made that this task does not name.

# Phase 32: the banners for ranks 2 to 4

### Task V277-61: Status banners: bot down, disconnected, market shock

**Model:** sonnet — a new full-width alarm surface and `--warn` reader whose words, roles and order are spec rules pinned by DOM and gate tests.

Spec §3.2 and correction 5: ranks 1–5 are also banners. Rank 1 keeps the killswitch strip and rank 5 the refresher banner, both unchanged; ranks 2 ("Bot down") and 3 ("Disconnected") are new because a trader holding orders at a broker must know that fills and stops are no longer tracked, and rank 4 ("Market shock") is new too. This task builds `sb-status-banners`, which draws one full-width strip per raised rank 2–4 entry in rank order, from the entries the shell already computes (it reads no store). Index Handoff 6: ranks 2 and 3 read `--neg` with `role="alert"`, rank 4 reads `--warn` with the risk glyph and `role="status"`. Every banner carries the glyph and its words, so a colour-blind eye reads the state from the text. V277-62 mounts it directly under the bar.

**Files:**
- Create: `frontend/src/app/shell/status/status-banners.ts`, `frontend/src/app/shell/status/status-banners.component.scss`, `frontend/src/app/shell/status/status-banners.spec.ts`
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts` (one `KEEP` row)
- Read only (the look to match): `frontend/src/app/shell/refresher-banner.ts`, `frontend/src/app/shell/refresher-banner.component.scss`

**Interfaces:**
- Consumes: V277-59/59b's `StatusEntry` (`kind`, `rank`, `label`, `short`, `banner`), `StatusInput`, `statusEntries` (`shell/live/live-state.ts`; `bot-down` rank 2, `disconnected` rank 3 for a `dead` stream only, `shock` rank 4 for `shock.label === 'SHOCK'` only, each `banner: true`); `TapeShock` (`api/models.ts`); `Icon` and the glyph `<sb-icon class="glyph" name="risk" title="" />` (V277-14); `componentCss`, `ruleBody` (`ui/testing/component-css.ts`); `WARNING_ICON` in `warn-readers.spec.ts`.
- Produces (ledger contract): `StatusBanners` (`sb-status-banners`) with `entries = input.required<readonly StatusEntry[]>()`; one `div.status-banner[data-kind][role]` per `bot-down`, `disconnected` or `shock` entry, in the entries' (rank) order, each holding the glyph and `STATUS_BANNER_TEXT[kind]`; nothing at all when none applies. `type BannerKind = 'bot-down' | 'disconnected' | 'shock'`; `STATUS_BANNER_TEXT: Readonly<Record<BannerKind, string>>`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/status/status-banners.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeShock } from '../../api/models';
import { RegimeBanner } from '../../stores/regime.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { StatusInput, statusEntries } from '../live/live-state';
import { STATUS_BANNER_TEXT, StatusBanners } from './status-banners';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: new Date(NOW - 120_000).toISOString(), now: NOW,
  sessionActive: true, utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const SHOCK: TapeShock = {
  label: 'SHOCK', since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
};
const REGIME: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction', since: 3, numbers: null, words: null, pullback: false, accessibleName: 'Regime Correction',
};

function mount(change: Partial<StatusInput> = {}): ComponentFixture<StatusBanners> {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(StatusBanners);
  fixture.componentRef.setInput('entries', statusEntries({ ...calm, ...change }));
  fixture.detectChanges();
  return fixture;
}
const banners = (fixture: ComponentFixture<StatusBanners>) =>
  [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('div.status-banner')];
const kinds = (fixture: ComponentFixture<StatusBanners>) => banners(fixture).map((b) => b.getAttribute('data-kind'));

describe('StatusBanners: ranks 2 to 4 as full-width banners (v277 §3.2, correction 5)', () => {
  it('draws nothing on a calm book', () => {
    const fixture = mount();
    expect(banners(fixture)).toEqual([]);
    expect((fixture.nativeElement as HTMLElement).children).toHaveLength(0);
  });

  it.each<[Partial<StatusInput>, 'bot-down' | 'disconnected' | 'shock', 'alert' | 'status']>([
    [{ botAlive: false }, 'bot-down', 'alert'],
    [{ streamState: 'dead' }, 'disconnected', 'alert'],
    [{ shock: SHOCK }, 'shock', 'status'],
  ])('%o raises the %s banner, its words beside the risk glyph, as role=%s', (change, kind, role) => {
    const [banner, ...rest] = banners(mount(change));
    expect(rest).toEqual([]);
    expect(banner.getAttribute('data-kind')).toBe(kind);
    expect(banner.getAttribute('role')).toBe(role);
    expect(banner.textContent!.trim()).toBe(STATUS_BANNER_TEXT[kind]);
    expect(banner.firstElementChild!.matches('sb-icon.glyph[name="risk"]')).toBe(true);
  });

  it('stacks every raised banner worst first', () => {
    expect(kinds(mount({ shock: SHOCK, streamState: 'dead', botAlive: false }))).toEqual(['bot-down', 'disconnected', 'shock']);
  });

  it('leaves ranks 1 and 5 to the killswitch strip and the refresher banner, and raises none for ranks 6 to 9', () => {
    expect(kinds(mount({ killswitch: 'engaged' }))).toEqual([]);
    expect(kinds(mount({ killswitch: 'unknown' }))).toEqual([]);
    expect(kinds(mount({ pricesPaused: true }))).toEqual([]);
    expect(kinds(mount({ streamState: 'degraded', utilisationPct: 130, regime: REGIME }))).toEqual([]);
  });

  it('raises no shock banner for RECOVERY or NORMAL', () => {
    expect(kinds(mount({ shock: { ...SHOCK, label: 'RECOVERY' } }))).toEqual([]);
    expect(kinds(mount({ shock: { ...SHOCK, label: 'NORMAL' } }))).toEqual([]);
  });

  it('follows the entries: a banner goes when its state clears', () => {
    const fixture = mount({ botAlive: false });
    fixture.componentRef.setInput('entries', statusEntries(calm));
    fixture.detectChanges();
    expect(banners(fixture)).toEqual([]);
  });

  it('words each banner in sentence case, naming what the trader loses', () => {
    expect(STATUS_BANNER_TEXT).toEqual({
      'bot-down': 'Bot down: fills and stops are not being tracked',
      disconnected: 'Disconnected: this page has stopped updating, so fills and stops may be out of date',
      shock: 'Market shock: a broad sell-off across indices and sectors',
    });
  });
});

describe('StatusBanners styles', () => {
  const css = componentCss('app/shell/status/status-banners.ts');
  it('reads --neg for ranks 2 and 3 and --warn for rank 4, never the other way round', () => {
    expect(ruleBody(css, ".status-banner[data-kind='bot-down'],\n.status-banner[data-kind='disconnected']")).toContain('color: var(--neg)');
    expect(ruleBody(css, ".status-banner[data-kind='shock']")).toContain('color: var(--warn)');
  });
  it('is a full-width strip in the bar family: no capitals, no tracking, no animation', () => {
    expect(ruleBody(css, '.status-banner')).toContain('text-align: center');
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
    expect(css).not.toMatch(/letter-spacing/);
    expect(css).not.toMatch(/animation|@keyframes/);
  });
});
```

`ruleBody` compares whitespace-normalised selectors, so the two-selector string matches the compiled `a,\nb` list of Step 3; keep the SCSS selector list exactly those two selectors, in that order.

In `frontend/src/app/ui/warn-readers.spec.ts`, add to `KEEP` in name order (directly after the `app/shell/status/status-button.component.scss` row V277-60b added):

```ts
  'app/shell/status/status-banners.component.scss': ['app/shell/status/status-banners.ts', WARNING_ICON],
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-banners.spec.ts --include src/app/ui/warn-readers.spec.ts`
Expected: FAIL — `./status-banners` does not exist; `warn-readers.spec.ts` lists a file that is not there.

- [ ] **Step 3: Implement**

Create `frontend/src/app/shell/status/status-banners.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { Icon } from '../../ui/icon';
import { StatusEntry } from '../live/live-state';

/** The states that gain a banner in v277 (§3.2, correction 5). Rank 1 keeps the
 *  killswitch strip and rank 5 the refresher banner; both live in shell.html. */
export type BannerKind = 'bot-down' | 'disconnected' | 'shock';

/** Each banner names the state, then what the trader loses while it holds. */
export const STATUS_BANNER_TEXT: Readonly<Record<BannerKind, string>> = {
  'bot-down': 'Bot down: fills and stops are not being tracked',
  disconnected: 'Disconnected: this page has stopped updating, so fills and stops may be out of date',
  shock: 'Market shock: a broad sell-off across indices and sectors',
};

/** Index Handoff 6: ranks 2 and 3 interrupt (alert); rank 4 is announced politely (status). */
const BANNER_ROLE: Readonly<Record<BannerKind, 'alert' | 'status'>> = {
  'bot-down': 'alert',
  disconnected: 'alert',
  shock: 'status',
};

interface Banner { kind: BannerKind; text: string; role: 'alert' | 'status' }

const isBannerKind = (kind: string): kind is BannerKind => Object.hasOwn(STATUS_BANNER_TEXT, kind);

/**
 * Ranks 2 to 4 as full-width banners under the bar (spec v277 §3.2): bot down,
 * disconnected, market shock, worst first. The states and their order are
 * live-state.ts's; the shell hands them over once for the button, the menu and
 * these. Nothing renders while none applies, so a calm book costs no height.
 */
@Component({
  selector: 'sb-status-banners',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    @for (banner of banners(); track banner.kind) {
      <div class="status-banner" [attr.data-kind]="banner.kind" [attr.role]="banner.role">
        <sb-icon class="glyph" name="risk" title="" />{{ banner.text }}
      </div>
    }
  `,
  styleUrl: './status-banners.component.scss',
})
export class StatusBanners {
  readonly entries = input.required<readonly StatusEntry[]>();

  protected readonly banners = computed<Banner[]>(() =>
    this.entries().flatMap((entry) =>
      entry.banner && isBannerKind(entry.kind)
        ? [{ kind: entry.kind, text: STATUS_BANNER_TEXT[entry.kind], role: BANNER_ROLE[entry.kind] }]
        : []));
}
```

Create `frontend/src/app/shell/status/status-banners.component.scss` (the refresher banner's strip as release 1 left it: same padding, text token and weight; if release 1 renamed `--text-chip`, use the token `refresher-banner.component.scss` now reads, never a raw value):

```scss
@use 'sb' as *;

/* v277 §3.2: ranks 2-4 as full-width strips under the bar, in the family of
   the killswitch strip and the refresher banner. A state, never a control. */
:host {
  display: block;
}

.status-banner {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-6);
  padding: var(--space-6) var(--space-14);
  font-size: var(--text-chip);
  font-weight: 600;
  text-align: center;
}

/* Ranks 2 and 3: fills and stops are no longer tracked. */
.status-banner[data-kind='bot-down'],
.status-banner[data-kind='disconnected'] {
  background: var(--neg-soft);
  border-bottom: 1px solid var(--neg);
  color: var(--neg);
}

/* Rank 4: a warning, always with the risk glyph and its words (warn-readers KEEP). */
.status-banner[data-kind='shock'] {
  background: var(--warn-soft);
  border-bottom: 1px solid var(--warn);
  color: var(--warn);
}

.glyph {
  flex: none;
}
```

- [ ] **Step 4: Run the specs and the gates they reach**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-banners.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/contrast.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output (the spec above holds regexes).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/status/status-banners.ts frontend/src/app/shell/status/status-banners.component.scss frontend/src/app/shell/status/status-banners.spec.ts frontend/src/app/ui/warn-readers.spec.ts
git commit -m "feat(v277): sb-status-banners for bot down, disconnected and market shock (V277-61)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase 33: the status in the shell

### Task V277-62: The status button and banners in the shell; alarm and killswitch chips deleted

**Model:** sonnet — a shell rewire across eight specs and two deleted components, where a missed state is the spec's first risk.

Spec §3.2: the alarm chip and the killswitch chip become the status label, ranks 1–5 also banners. The shell computes the ranked entries once and hands them to `sb-status-button` and `sb-status-banners`. Index Handoff, controller item 1: trade cues never change the status label; a test pins that, with motion removed, a stop cue reaches the announcer while the label keeps its ranked state. Until V277-63 deletes the dock, "Open activity" calls `dock.reveal()`. Voice moves in V277-62c and the trend strip and phone pills go in V277-62b (split from one ledger row at the 20 KB cap): here the voice chip stays where it is, before the status button.

**Files:**
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/shell/live/live-state.ts`, `frontend/src/app/shell/live/live-state.spec.ts` (`alarmFor`, `Alarm`, `AlarmKind` deleted)
- Modify: `frontend/src/app/ui/hit-area.spec.ts`, `frontend/src/app/ui/primitives.spec.ts`, `frontend/src/app/workspaces/credit/public-credit.spec.ts`, `frontend/src/app/workspaces/risk/risk.spec.ts`
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts`
- Delete: `frontend/src/app/shell/alarm-chip.ts`, `frontend/src/app/shell/alarm-chip.component.scss`, `frontend/src/app/shell/alarm-chip.spec.ts`, `frontend/src/app/shell/killswitch-chip.ts`, `frontend/src/app/shell/killswitch-chip.component.scss`, `frontend/src/app/shell/killswitch-chip.spec.ts`
- Check only: `tests/.audit-keep.toml` (no key names a test this task deletes or renames today; Step 4's grep proves it)

**Interfaces:**
- Consumes: V277-59/59b's `KillswitchState`, `StatusEntry`, `statusEntries`, `phaseOf` (re-exported by `live-state.ts`); V277-60b/60d's `StatusButton` (`sb-status-button`: inputs `entries`, `killswitch`; output `activityRequested`; `button.status-trigger`, `span.status-label`, `span.status-polite`); V277-60c's `button.status-activity`; V277-61's `StatusBanners` (`sb-status-banners`, input `entries`); `ConnectionStore` (`state`, `botAlive`, `botLastSuccess`, `botSessionActive`, and the `unreachable` slice that turns `degraded` into `dead`); `LiveStore.heat`; `LiveValuesStore.stalled`, `.status`; `RegimeStore.banner`; `IntradayTrendStore.segment`; `TapeFeed.shock`; `DockState.reveal()`.
- Produces (ledger contract): `Shell.killswitchState: Signal<KillswitchState>` (`engaged` when the last answer is on, `unknown` once a read has failed, else `off`, also before the first answer); `Shell.statusEntries: Signal<StatusEntry[]>`; `sb-status-banners` the first sibling after `header.topbar`, before the tape strip and the killswitch strip; `sb-status-button` the cluster's last child. V277-62c gates the voice chip; V277-63 rebinds `(activityRequested)` to the activity drawer.

- [ ] **Step 1: Write the failing tests**

**`live-state.spec.ts`.** Remove `alarmFor` from the `./live-state` import and delete the whole `describe('alarmFor: the top bar alarm, in exactly three conditions', …)`; V277-59's `statusEntries` describes already pin bot down, disconnected and stale.

**`shell.spec.ts`.** Add `import { ConnectionStore } from '../stores/connection.store';`. Then:

(a) `describe('shell navigation', …)`, 'runs the tape as a strip under the top bar, not inside it (v195 Phase 3)': the children list becomes `['header', 'sb-status-banners', 'div', 'sb-regime-banner', 'sb-refresher-banner', 'div']`, `main.children[4]` becomes `main.children[5]` (workspace row) and `main.children[1]` becomes `main.children[2]` (tape strip). Keep any entry release 2 added, shifted by one.

(b) `describe('shell icon rail …')`, 'shows the read-only badge first in the status cluster for a viewer only (v207)': `cluster.querySelector('sb-killswitch-chip')` → `cluster.querySelector('sb-status-button')`.

(c) `describe('shell top-bar cluster (v195 Phase 3)', …)`: rename 'keeps only the voice, alarm and killswitch chips in the cluster, hidden at no width' to 'keeps only the voice chip and the status button in the cluster, hidden at no width'; its children list becomes `['sb-voice-chip', 'sb-status-button']`, its CSS regex `/(sb-status-button|sb-voice-chip|\.status-cluster)[^{}]*\{[^}]*display:\s*none/`; keep its freshness and connection line. Delete `alarmText`, 'raises no alarm before /health answers, nor while all is well', the `it.each` 'raises the alarm chip when %s', 'raises Disconnected when the event stream degrades' and 'shows no killswitch state until the risk endpoint answers, then the answer'. In their place:

```ts
  const statusLabel = (el: HTMLElement) =>
    el.querySelector('header.topbar > .status-cluster > sb-status-button .status-label')?.textContent?.trim() ?? null;
  const bannerKinds = (el: HTMLElement) =>
    [...el.querySelectorAll('.main > sb-status-banners .status-banner')].map((banner) => banner.getAttribute('data-kind'));

  it('reads the market phase before /health answers and while all is well, with no banner', async () => {
    const { fixture, el, backend } = await mount();
    expect(statusLabel(el)).toBe('Market open');               // botAlive still null: a cold load raises nothing
    for (const request of backend.match((r) => r.url.endsWith('/system/scan'))) request.flush(scanStatus({}));
    await settle(fixture);
    expect([statusLabel(el), bannerKinds(el)]).toEqual(['Market open', []]);
  });

  it.each<[string, Record<string, unknown>, string, string[]]>([
    ['the bot is not alive', { bot_alive: false }, 'Bot down', ['bot-down']],
    ['the last success is older than 900 s', { bot_last_success: '2026-10-27T11:40:00Z' }, 'Data stale', []],
    ['no tick ever succeeded', { bot_last_success: null }, 'Data stale', []],
  ])('reads the status when %s', async (_, overrides, label, banners) => {
    const { fixture, el, backend } = await mount();
    for (const request of backend.match((r) => r.url.endsWith('/system/scan'))) request.flush(scanStatus(overrides));
    await settle(fixture);
    expect([statusLabel(el), bannerKinds(el)]).toEqual([label, banners]);
  });

  it('reads Data stale for a degraded stream and Disconnected, with its banner, once the fallback fails too', async () => {
    class DegradedStream extends FakeEventStream {
      override state(): 'degraded' {
        return 'degraded';
      }
    }
    TestBed.overrideProvider(EventStream, { useValue: new DegradedStream() });
    const { fixture, el } = await mount();
    expect([statusLabel(el), bannerKinds(el)]).toEqual(['Data stale', []]);
    patchState(unprotected(TestBed.inject(ConnectionStore)), { unreachable: true });
    await settle(fixture);
    expect([statusLabel(el), bannerKinds(el)]).toEqual(['Disconnected', ['disconnected']]);
  });

  it('raises no killswitch state until the risk endpoint answers, then Killswitch engaged and the strip', async () => {
    const { fixture, el, backend } = await mount();
    expect(statusLabel(el)).toBe('Market open');
    for (const request of backend.match((r) => r.url.endsWith('/risk/killswitch'))) request.flush({ killswitch: { on: true } });
    await settle(fixture);
    expect(statusLabel(el)).toBe('Killswitch engaged');
    expect(el.querySelector('.killswitch-strip')).not.toBeNull();
    expect(el.querySelector('sb-killswitch-chip, sb-alarm-chip')).toBeNull();
  });

  it('reads Killswitch unknown after a failed read', async () => {
    const { fixture, el, backend } = await mount();
    for (const request of backend.match((r) => r.url.endsWith('/risk/killswitch'))) {
      request.flush({}, { status: 503, statusText: 'unavailable' });
    }
    await settle(fixture);
    expect(statusLabel(el)).toBe('Killswitch unknown');
  });
```

(d) `describe('shell on a phone (v195 Phase 3)', …)`, the phone-bar order test: its last two lines become `expect(bar.querySelector('.status-cluster sb-status-button')).not.toBeNull();` and `expect(bar.querySelector('sb-alarm-chip, sb-killswitch-chip')).toBeNull();`.

(e) `describe('shell live dock (v203)', …)`: under `mount` add

```ts
  /** v277 §3.2: the status menu's "Open activity" asks for the Live panel (the dock until V277-63). */
  async function openActivity(fixture: ComponentFixture<Shell>, el: HTMLElement): Promise<void> {
    el.querySelector<HTMLButtonElement>('header.topbar button.status-trigger')!.click();
    await settle(fixture);
    el.querySelector<HTMLButtonElement>('sb-status-menu button.status-activity')!.click();
    await settle(fixture);
  }
```

and rewrite the three alarm tests: 'opens the collapsed dock from the alarm chip' → 'opens the collapsed dock from Open activity'; 'opens the sheet from the alarm chip below 1024 px' → 'opens the sheet from Open activity below 1024 px' (also `viewport.set('sm')` after `narrow.set(true)`, so the menu opens as its drawer); in the folded describe, 'opens the sheet from the alarm chip while folded' → 'opens the sheet from Open activity while folded'. In each, drop the `/system/scan` flush (the button is always there) and replace the two `sb-alarm-chip` click-and-settle lines with `await openActivity(fixture, el);`; keep each test's final assertion.

(f) `describe('shell phone shock pill (v210)', …)`, 'shows SHOCK in the phone status cluster, before the alarm and killswitch chips': rename to '… before the status button'; its last two lines become one, `expect(tags.indexOf('sb-shock-pill')).toBeLessThan(tags.indexOf('sb-status-button'));` (V277-62b deletes the describe).

(g) `describe('shell voice notifications (v227)', …)`: rename 'mounts the chip after the viewer badge and before the alarm chip' to '… before the status button' and its last line to `expect(at('<sb-voice-chip />')).toBeLessThan(at('<sb-status-button'));` (V277-62c replaces the test).

(h) `describe('shell attention live regions (v253 §2.2)', …)`: append (the `announce` argument is copied from the test above it, as release 2 left it):

```ts
  it('keeps a trade cue out of the status label: a stop reaches the announcer, the label keeps its ranked state (motion removed)', () => {
    TestBed.configureTestingModule({ providers: [provideMotion(false)] });
    const fixture = createShell();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const label = () => el.querySelector('sb-status-button .status-label')!.textContent!.trim();
    expect(label()).toBe('Market open');
    TestBed.inject(AttentionService).announce({ kind: 'stop', id: 'p1', chip: 'STOP', announce: 'NVDA stop hit, −1.0R', assertive: true });
    fixture.detectChanges();
    expect(el.querySelector('.att-live[aria-live="assertive"]')!.textContent!.trim()).toBe('NVDA stop hit, −1.0R');
    expect(label()).toBe('Market open');
    expect(el.querySelector('sb-status-button .status-polite')!.textContent!.trim()).toBe('');
  });
```

**Gate and page specs.** `public-credit.spec.ts` `LIVE_PARTS`: replace `'sb-killswitch-chip', 'sb-alarm-chip'` with `'sb-status-button', 'sb-status-banners'`. `risk.spec.ts`: delete 'leaves the shell KillswitchChip rendered for a viewer: a read-only link, not a control' and the `KillswitchChip` import (the shell's read-only path to Risk is now the menu's killswitch row, V277-60c). `hit-area.spec.ts` `PADDED`: delete the `src/app/shell/alarm-chip.ts` row; its comment becomes "v203: the top bar's wordmark link keeps its size and pads with .sb-hit." `primitives.spec.ts` `RAW_BUTTON_ALLOWLIST`: replace `['shell/alarm-chip.ts', 'class="alarm-chip sb-hit"'],` with `['shell/status/status-button.ts', 'class="status-trigger sb-hit"'],` (if V277-60b already added that row, only delete the alarm row); in the v203 comment above it, "each is a chip, an edge tab or a full-width strip" → "each is a chip, the status button, an edge tab or a full-width strip"; in the v227 comment, "like the alarm chip" → "like the status button". `warn-readers.spec.ts`: delete every `KEEP`, `EXEMPT` or `PENDING_WARN` row naming `app/shell/alarm-chip`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/live/live-state.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: FAIL — no `sb-status-button` or `sb-status-banners` in the shell; `LIVE_PARTS` names parts the shell does not draw yet.

- [ ] **Step 3: Implement**

**`live-state.ts`.** Delete `AlarmKind`, `Alarm`, `MINUTE_MS`, `staleText`, `AlarmInput`, `ALARM_RULES` and `alarmFor` with their comments. In the file's doc comment, "the alarm chip" → "the status button".

**`shell.ts`.**
1. Imports: delete `AlarmChip` and `KillswitchChip`; the `live-state` import becomes `import { KillswitchState, heatStripText, liveWarnings, phaseOf, statusEntries as rankedStatus } from './live/live-state';` (aliased: the class has a `statusEntries` field); add `import { StatusBanners } from './status/status-banners';`, `import { StatusButton } from './status/status-button';`, `import { LiveValuesStore } from '../stores/live-values.store';`, `import { RegimeStore } from '../stores/regime.store';`. In `imports: [...]` replace `AlarmChip` with `StatusButton` and `KillswitchChip` with `StatusBanners`.
2. Delete `killswitchStale` and the `alarm` computed with its comment. In `killObservation`'s comment, "so the top bar's killswitch chip says nothing rather than a guessed "Armed"" → "so the status button raises no killswitch state before the first answer".
3. Below `awaitingCount` add:

```ts
  /* -- v277 §3.2: the status button and its banners -------------------- */

  private readonly liveValues = inject(LiveValuesStore);
  private readonly regime = inject(RegimeStore).banner;

  /** Engaged on an answer that says so; unknown once a read has failed; off before the first answer. */
  readonly killswitchState = computed<KillswitchState>(() => {
    const observed = this.killObservation();
    if (observed?.on === true) return 'engaged';
    return observed?.availability?.state === 'unavailable' ? 'unknown' : 'off';
  });

  /** Every state that applies, worst first, worded once in live-state.ts; the
   *  button, its menu and the banners all read this one list. */
  readonly statusEntries = computed(() => rankedStatus({
    killswitch: this.killswitchState(),
    botAlive: this.connection.botAlive(),
    streamState: this.connection.state(),
    lastSuccess: this.connection.botLastSuccess(),
    now: this.clock(),
    sessionActive: this.connection.botSessionActive() ?? true,
    utilisationPct: this.live.heat()?.utilisation_pct ?? null,
    shock: this.shock(),
    pricesPaused: this.liveValues.stalled(),
    regime: this.regime(),
    intraday: this.intradaySegment(),
    phase: phaseOf(this.liveValues.status()),
  }));
```

**`shell.html`.** Replace the cluster's v203 comment (above `<div class="status-cluster">`) with `<!-- v277 §3.2: the status button reads the most serious state and opens the rest. -->`. Replace the two lines `<sb-alarm-chip … />` and `<sb-killswitch-chip … />` with:

```html
        <sb-status-button [entries]="statusEntries()" [killswitch]="killswitchState()" (activityRequested)="dock.reveal()" />
```

Directly after `</header>`, before the tape strip's comment, add:

```html

    <!-- v277 §3.2: ranks 2-4 (bot down, disconnected, market shock) as banners directly under
         the bar; the killswitch strip and the refresher banner below carry ranks 1 and 5. -->
    <sb-status-banners [entries]="statusEntries()" />
```

and in the killswitch strip's comment, "the chip above is the state on every page" → "the status button is the state on every page".

**`shell.component.scss`.** The `.status-cluster` comment becomes `/* The right cluster: the voice chip and the status button (v277 §3.2), pushed to the bar's right edge and tighter than the bar's own gap. */`; in the phone block, "(viewer badge, SHOCK pill, alarm dot, killswitch)" → "(viewer badge, SHOCK pill, voice chip, status button)".

- [ ] **Step 4: Run the specs, the gates and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/live/live-state.spec.ts --include src/app/shell/status/status-button.spec.ts --include src/app/shell/status/status-banners.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/layout.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "sb-alarm-chip|AlarmChip|alarm-chip|alarmFor|AlarmKind|\bAlarm\b|sb-killswitch-chip|KillswitchChip|killswitch-chip|killswitchStale" -- frontend tests/.audit-keep.toml`
Expected: no output.

Run: `git grep -n "Killswitch unknown" -- frontend/src/app/shell`
Expected: at least `frontend/src/app/shell/live/live-state.ts` (v278 gate A4).

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git rm -q frontend/src/app/shell/alarm-chip.ts frontend/src/app/shell/alarm-chip.component.scss frontend/src/app/shell/alarm-chip.spec.ts frontend/src/app/shell/killswitch-chip.ts frontend/src/app/shell/killswitch-chip.component.scss frontend/src/app/shell/killswitch-chip.spec.ts
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/live/live-state.ts frontend/src/app/shell/live/live-state.spec.ts frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/workspaces/credit/public-credit.spec.ts frontend/src/app/workspaces/risk/risk.spec.ts
git commit -m "feat(v277): the status button and banners in the shell; alarm and killswitch chips deleted (V277-62)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-62c: Voice in the bar only while it waits for its tap, icon only on a phone

**Model:** sonnet — a shell condition over a speaker state, with an icon-only variant whose accessible name must survive.

Spec §3.2, "Voice": browsers need a tap on each page load before they speak (v227). While voice is on and that tap is still needed, an "Enable voice" button stays in the bar, icon only on a phone; otherwise voice lives in the status menu (V277-60c's `.status-voice` row). Index Handoff 7: the tap is pending while the speaker state is `locked` or `blocked`. This task adds `voiceWaitsForTap` and the chip's icon-only look, and draws the bar's chip only while the tap is pending (split from V277-62 at the 20 KB cap).

**Files:**
- Modify: `frontend/src/app/shell/voice-chip.ts`, `frontend/src/app/shell/voice-chip.component.scss`, `frontend/src/app/shell/voice-chip.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.spec.ts`

**Interfaces:**
- Consumes: V277-62's cluster (`sb-voice-chip` then `sb-status-button`) and its renamed tests; `VoiceSpeaker.state` (`VoiceState = 'off' | 'locked' | 'live' | 'muted' | 'blocked' | 'unavailable'`, `voice/voice-speaker.ts`); `viewportStub(viewport)` (`ui/testing/viewport-stub.ts`, V277-21); `componentCss`, `ruleBody`.
- Produces (ledger contract, V277-62's row): `voiceWaitsForTap(state: string | null): boolean` in `voice-chip.ts` (true for `locked` and `blocked`); `VoiceChip.iconOnly = input(false)` (class `icon-only` on `button.voice-chip`: the word hidden visually, the aria-label unchanged); the shell draws `<sb-voice-chip [iconOnly]="isPhone()" />` before `sb-status-button` only while `voiceInBar()` holds.

- [ ] **Step 1: Write the failing tests**

**`voice-chip.spec.ts`.** Import `voiceWaitsForTap` with the other `./voice-chip` names and add `import { componentCss, ruleBody } from '../ui/testing/component-css';`; append inside `describe('VoiceChip (v227)', …)`:

```ts
  it('hides the word but keeps the action named when icon only (v277 §3.2: the phone bar)', () => {
    speaker.state.set('locked');
    const fixture = TestBed.createComponent(VoiceChip);
    fixture.componentRef.setInput('iconOnly', true);
    fixture.detectChanges();
    const chip = button(fixture.nativeElement as HTMLElement);
    expect(chip.classList).toContain('icon-only');
    expect(chip.getAttribute('aria-label')).toBe('Enable voice notifications');
    expect(chip.querySelector('.text')!.textContent!.trim()).toBe('Enable voice');
  });

  it('shows the word by default', () => {
    const { el } = render('locked');
    expect(button(el).classList).not.toContain('icon-only');
  });

  it('hides the icon-only word visually, never from a screen reader', () => {
    const body = ruleBody(componentCss('app/shell/voice-chip.ts'), '.voice-chip.icon-only .text');
    expect(body).toContain('clip-path: inset(50%)');
    expect(body).not.toContain('display: none');
  });

  it.each<[VoiceState | null, boolean]>([
    ['locked', true], ['blocked', true], ['live', false], ['muted', false], ['off', false], ['unavailable', false], [null, false],
  ])('voiceWaitsForTap(%s) is %s', (state, waits) => expect(voiceWaitsForTap(state)).toBe(waits));
```

**`shell.spec.ts`.** Add `import { VoiceSpeaker, VoiceState } from '../voice/voice-speaker';` and, if release 2 did not already, `import { viewportStub } from '../ui/testing/viewport-stub';`. Then:

(a) `describe('shell top-bar cluster (v195 Phase 3)', …)`: rename V277-62's 'keeps only the voice chip and the status button in the cluster, hidden at no width' to 'keeps only the status button in the cluster while voice needs no tap, hidden at no width'; its children list becomes `['sb-status-button']` (the real speaker in jsdom has no voice to unlock). Keep its CSS regex and its freshness line.

(b) `describe('shell voice notifications (v227)', …)`: replace 'mounts the chip after the viewer badge and before the status button' with:

```ts
  function withVoice(state: VoiceState, viewport: Viewport = 'lg'): HTMLElement {
    const speaker = { state: signal<VoiceState>(state), busy: signal(false), unlock: vi.fn(), mute: vi.fn(), rearm: vi.fn() };
    TestBed.configureTestingModule({
      providers: [...shellProviders(), { provide: VoiceNotifier, useValue: { start: vi.fn() } }, { provide: VoiceSpeaker, useValue: speaker }],
    });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    const fixture = createShell();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const clusterTags = (el: HTMLElement) =>
    [...el.querySelector('header.topbar > .status-cluster')!.children].map((child) => child.tagName.toLowerCase());

  it.each<VoiceState>(['locked', 'blocked'])('keeps the voice chip in the bar while it waits for a tap (%s), before the status button', (state) => {
    expect(clusterTags(withVoice(state))).toEqual(['sb-voice-chip', 'sb-status-button']);
  });

  it.each<VoiceState>(['off', 'live', 'muted', 'unavailable'])('leaves voice to the status menu when no tap is needed (%s)', (state) => {
    expect(clusterTags(withVoice(state))).toEqual(['sb-status-button']);
  });

  it('draws the voice chip with its word from 640px and icon only on a phone, its action named either way', () => {
    const chipAt = (viewport: Viewport) => withVoice('locked', viewport).querySelector('header.topbar sb-voice-chip button.voice-chip')!;
    const tablet = chipAt('sm');
    expect(tablet.classList).not.toContain('icon-only');
    TestBed.resetTestingModule();
    const phone = chipAt('xs');
    expect(phone.classList).toContain('icon-only');
    expect(phone.getAttribute('aria-label')).toBe('Enable voice notifications');
  });
```

Keep 'starts the voice notifier once, when the shell is created' and 'never lets the chip shrink on a phone' as they are.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/voice-chip.spec.ts --include src/app/shell/shell.spec.ts`
Expected: FAIL — `voiceWaitsForTap` is not exported, `iconOnly` is not an input, and the cluster always holds `sb-voice-chip`.

- [ ] **Step 3: Implement**

**`voice-chip.ts`.** Add `input` to the `@angular/core` import. Above `function firstTimeThisSession` add:

```ts
/** v277 §3.2: voice is on and this page still needs the tap browsers ask for before they speak. */
const WAITS_FOR_TAP: ReadonlySet<string> = new Set(['locked', 'blocked']);

/** While true the chip sits in the top bar; otherwise voice lives in the status menu. */
export function voiceWaitsForTap(state: string | null): boolean {
  return state !== null && WAITS_FOR_TAP.has(state);
}
```

On the `button.voice-chip` element add `[class.icon-only]="iconOnly()"`, keeping every other attribute as release 2 left it (the static `class="voice-chip sb-hit"` stays byte-equal: `primitives.spec.ts` allows the raw button by it). In the class, as its first member:

```ts
  /** v277 §3.2: the phone bar shows the speaker alone; the word stays for screen readers. */
  readonly iconOnly = input(false);
```

In the class doc comment, "The voice state, in the top bar on every device (spec v227 §3)." → "The voice state (spec v227 §3): in the top bar while the tap is pending, else in the status menu (v277 §3.2)."

**`voice-chip.component.scss`**, appended:

```scss
/* v277 §3.2: icon only on a phone; the word is still read out. */
.voice-chip.icon-only .text {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
```

**`shell.ts`.** `import { VoiceChip } from './voice-chip';` becomes `import { VoiceChip, voiceWaitsForTap } from './voice-chip';`; add `import { VoiceSpeaker } from '../voice/voice-speaker';`. Below V277-62's `statusEntries` add:

```ts
  private readonly voice = inject(VoiceSpeaker);
  /** The voice chip sits in the bar only while voice waits for its tap (v277 §3.2). */
  protected readonly voiceInBar = computed(() => voiceWaitsForTap(this.voice.state()));
```

**`shell.html`.** Replace the v227 comment and the `<sb-voice-chip />` line inside the cluster with:

```html
        <!-- v277 §3.2 (v227): browsers need a tap on every load before they speak; until then the
             chip stays here, icon only on a phone. Otherwise voice lives in the status menu. -->
        @if (voiceInBar()) {
          <sb-voice-chip [iconOnly]="isPhone()" />
        }
```

and the cluster's comment becomes `<!-- v277 §3.2: the status button reads the most serious state and opens the rest; while voice waits for its tap the voice chip sits before it. -->`.

- [ ] **Step 4: Run the specs and the gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/voice-chip.spec.ts --include src/app/shell/shell.spec.ts --include src/app/shell/status/status-menu.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/type-gates.spec.ts`
Expected: PASS, 0 failed (`status-menu.spec.ts` mounts the chip without `iconOnly`, so its voice row keeps its word).

Run: `git grep -n "<sb-voice-chip" -- frontend/src/app/shell/shell.html`
Expected: one line, inside `@if (voiceInBar())`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/voice-chip.ts frontend/src/app/shell/voice-chip.component.scss frontend/src/app/shell/voice-chip.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(v277): voice in the bar only while it waits for its tap, icon only on a phone (V277-62c)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-62b: Trend strip, shock and intraday pills, tape state deleted

**Model:** sonnet — three deletions and a tape edit that must leave every market state reachable through the status label, pinned by a new shell describe.

Spec §3.2, "Where each current element goes": the trend strip, the shock and intraday pills and the tape's state badge become the status label and menu. After V277-62 the label already reads them (ranks 4 and 8, from `TapeFeed.shock`, `RegimeStore.banner` and `IntradayTrendStore.segment`), the menu shows the trend and its figures (V277-60) and the shock has its banner (V277-61). This task deletes the four old surfaces and proves, per width, that each state still reaches the label. The stores stay: the status reads them. `shockSummary` loses its last reader with the badge and the pill and goes too (the menu shows the trend's figures, not the shock's; spec §3.2 names no shock figures).

**Files:**
- Delete: `frontend/src/app/shell/shock-pill.ts`, `frontend/src/app/shell/shock-pill.component.scss`, `frontend/src/app/shell/shock-pill.spec.ts`, `frontend/src/app/shell/intraday-pill.ts`, `frontend/src/app/shell/intraday-pill.component.scss`, `frontend/src/app/shell/intraday-pill.spec.ts`, `frontend/src/app/shell/regime-banner.ts`, `frontend/src/app/shell/regime-banner.component.scss`, `frontend/src/app/shell/regime-banner.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.ts`, `frontend/src/app/shell/shell.component.scss`, `frontend/src/app/shell/shell.spec.ts`
- Modify: `frontend/src/app/shell/tape/tape.ts`, `frontend/src/app/shell/tape/tape.component.scss`, `frontend/src/app/shell/tape/tape.spec.ts`
- Modify: `frontend/src/app/ui/primitives.spec.ts`, `frontend/src/app/ui/title-usage.allow.ts`, `frontend/src/app/workspaces/credit/public-credit.spec.ts`, `tests/.audit-keep.toml`
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts`

**Interfaces:**
- Consumes: V277-62's `Shell.statusEntries` (reads `shock`, `intradaySegment` and the `RegimeStore` banner), `sb-status-banners` before the tape strip; V277-62c's shell spec imports (`viewportStub`, `VoiceSpeaker`); `REGIME_READING` (`shell.spec.ts`); `intradayStoreStub(res = intradayResponse())` (`stores/intraday-trend.fixture.ts`: the default is a Down segment, `null` gives none).
- Produces: nothing new. Deleted: `ShockPill`, `IntradayPill`, `RegimeBannerComponent`, `shockSummary`, the tape's `.shock-badge`, `shockTitle` and its `TapeFeed` read. `RegimeStore.banner`, `IntradayTrendStore.segment` and `TapeFeed.shock` stay. Shell `.main` children: `header`, `sb-status-banners`, `div.tape-strip`, `sb-refresher-banner`, `div.workspace-row` (plus `sb-live-strip` below 1024 until V277-63).

- [ ] **Step 1: Write the failing tests**

**`tape.spec.ts`.** The import becomes `import { TAPE_PROXY_HINT, Tape } from './tape';`; delete the `TapeFeed` import, the `{ provide: TapeFeed, … }` provider and `setup`'s fourth parameter (`shock`). Delete `shockState` and the seven tests that read it or `shockSummary`: 'shows no badge without a shock object (detector off)', 'labels the badge %s', 'says VIX missing when the reading has no VIX', 'sits after the tape lane, never inside its clipped viewport', 'carries the headline numbers in its title', 'summarises a reading with no numbers as n/a', 'signs a fall with a true minus and a flat reading with none (v240 §1)'. Add in their place:

```ts
  it('draws no market-state badge: the status button carries the shock (v277 §3.2)', () => {
    const el = setup([index], [stock]).nativeElement as HTMLElement;
    expect(el.querySelector('.shock-badge, .shock-label, .shock-vix')).toBeNull();
    expect([...el.children].map((child) => child.className)).toEqual(['lane']);
  });
```

**`shell.spec.ts`.**

(a) 'runs the tape as a strip under the top bar, not inside it (v195 Phase 3)': the children list becomes `['header', 'sb-status-banners', 'div', 'sb-refresher-banner', 'div']` and the workspace row is `main.children[4]` (tape strip still `main.children[2]`).

(b) 'renders the killswitch as a full-width strip below the bar, only when engaged': replace the v239 comment and the two sibling lines with

```ts
    // v277: the status banners (empty here) sit above the tape; the tape is directly above the strip.
    expect(strip.previousElementSibling?.classList.contains('tape-strip')).toBe(true);
    expect(strip.previousElementSibling?.previousElementSibling?.tagName.toLowerCase()).toBe('sb-status-banners');
```

(c) `describe('shell phone bar worst case (v210)', …)`: delete 'spends the wordmark on the shock pill: the diamond stays, the words go visually' and 'collapses the wordmark only when the read-only badge shares the bar with the pill'; keep 'lets the chip cluster shrink so search and the profile avatar stay on screen'.

(d) `describe('shell live dock (v203)', …)`: the selector `'.main > .tape-strip + sb-regime-banner + sb-live-strip button.live-strip'` becomes `'.main > .tape-strip + sb-live-strip button.live-strip'`.

(e) Delete `describe('shell phone shock pill (v210)', …)`, `describe('shell intraday pill (v259)', …)` and `describe('shell regime banner (v239)', …)`; keep `REGIME_READING`. In their place:

```ts
describe('shell status from the market feeds (v277 §3.2: the trend strip, pills and tape state folded in)', () => {
  const SHOCK: TapeShock = {
    label: 'SHOCK', since: '2026-11-05T14:45:00+00:00', as_of: '2026-11-05T15:00:00+00:00',
    breadth_pct: 42, sectors_down: 5, sectors_total: 8, spy_atr_move: -1.8, qqq_atr_move: -2.3,
    vix_level: 21.13, vix_chg_pct: 27.2, vix_missing: false,
  };
  interface Feeds { shock?: TapeShock | null; regime?: RegimeBanner | null; intradayDown?: boolean }

  // The real MarketIndexStore (the shell injects it) and sb-tape read the feed too,
  // so the fake carries every member they touch.
  function mount(viewport: Viewport, feeds: Feeds = {}): HTMLElement {
    TestBed.configureTestingModule({ providers: shellProviders() });
    TestBed.overrideProvider(TapeFeed, {
      useValue: {
        register: vi.fn(), refresh: vi.fn(), rows: signal({}), asOf: signal(null),
        loading: signal(false), shock: signal(feeds.shock ?? null),
      },
    });
    TestBed.overrideProvider(RegimeStore, { useValue: { banner: signal(feeds.regime ?? null), status: signal('ready'), refresh: vi.fn() } });
    TestBed.overrideProvider(IntradayTrendStore, { useValue: intradayStoreStub(feeds.intradayDown ? undefined : null) });
    TestBed.overrideProvider(ViewportService, { useValue: viewportStub(viewport) });
    const fixture = createShell();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const label = (el: HTMLElement) => el.querySelector('sb-status-button .status-label')!.textContent!.trim();
  const more = (el: HTMLElement) => el.querySelector('sb-status-button .status-more')?.textContent?.trim() ?? null;
  const banners = (el: HTMLElement) =>
    [...el.querySelectorAll('sb-status-banners .status-banner')].map((banner) => banner.getAttribute('data-kind'));
  const OLD_SURFACES = 'sb-shock-pill, sb-intraday-pill, sb-regime-banner, .regime-strip, .intraday-seg, .shock-badge';

  it.each<[Viewport, string]>([['xs', 'Shock'], ['sm', 'Market shock'], ['lg', 'Market shock']])(
    'reads a market shock in the label and raises its banner (%s)', (viewport, words) => {
      const el = mount(viewport, { shock: SHOCK });
      expect([label(el), banners(el)]).toEqual([words, ['shock']]);
      expect(el.querySelector(OLD_SURFACES)).toBeNull();
    });

  it('reads RECOVERY as no state: the phase, no banner', () => {
    const el = mount('lg', { shock: { ...SHOCK, label: 'RECOVERY' } });
    expect([label(el), banners(el)]).toEqual(['Market open', []]);
  });

  it.each<Viewport>(['xs', 'lg'])('reads the regime word in the label, with no trend strip (%s)', (viewport) => {
    const el = mount(viewport, { regime: REGIME_READING });
    expect(label(el)).toBe('Correction');
    expect(el.querySelector(OLD_SURFACES)).toBeNull();
  });

  it.each<[Viewport, string]>([['xs', 'Down'], ['lg', 'Intraday down']])(
    'reads an intraday Down during the session, with no pill (%s)', (viewport, words) => {
      const el = mount(viewport, { intradayDown: true });
      expect(label(el)).toBe(words);
      expect(el.querySelector(OLD_SURFACES)).toBeNull();
    });

  it('keeps the worst state first and counts the others', () => {
    const el = mount('lg', { shock: SHOCK, regime: REGIME_READING, intradayDown: true });
    expect([label(el), more(el)]).toEqual(['Market shock', '+2']);
  });
});
```

Drop `IntradayResponse` from the `../api/models` import if nothing else in the file reads it.

**Gate and page specs.** `public-credit.spec.ts` `LIVE_PARTS`: delete `'sb-regime-banner'`, `'sb-shock-pill'` and `'sb-intraday-pill'`. `primitives.spec.ts` `RAW_BUTTON_ALLOWLIST`: delete the `shell/intraday-pill.ts` row and its v259 comment. `title-usage.allow.ts`: delete the entries for `shell/shock-pill.ts` (`[attr.title]="summary()"`) and for `shell/tape/tape.ts` with `[attr.title]="shockTitle()"`; keep the tape's as-of entry. `warn-readers.spec.ts`: delete every `KEEP`, `EXEMPT` or `PENDING_WARN` row naming `app/shell/shock-pill`, `app/shell/regime-banner` or `app/shell/intraday-pill`, and the row naming `app/shell/tape/tape.component.scss` (the tape's last `--warn` read is the badge's `.shock-vix`; Step 4 greps it). `tests/.audit-keep.toml`: delete the lines whose keys are

```text
"frontend/src/app/shell/shell.spec.ts::shell phone bar worst case (v210) > collapses the wordmark only when the read-only badge shares the bar with the pill"
"frontend/src/app/shell/shock-pill.spec.ts::ShockPill (v210, phone header) > hides its host from 640px and never grows the 48px phone bar"
"frontend/src/app/shell/tape/tape.spec.ts::Tape > shows no badge without a shock object (detector off)"
"frontend/src/app/shell/regime-banner.spec.ts::sb-regime-banner > gives the segment a 44px line and leaves it to the phone pill below 640px"
"frontend/src/app/shell/intraday-pill.spec.ts::sb-intraday-pill (v259, phone top bar) > renders nothing without a segment (gate off, loading, error)"
"frontend/src/app/shell/regime-banner.spec.ts::sb-regime-banner > renders nothing without a banner (NORMAL, off, loading, error)"
"frontend/src/app/shell/shock-pill.spec.ts::ShockPill (v210, phone header) > renders nothing without a shock object (detector off)"
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/tape/tape.spec.ts`
Expected: FAIL — the shell still draws `sb-regime-banner` and, on a phone, `sb-shock-pill` and `sb-intraday-pill`; the tape still draws `.shock-badge`.

- [ ] **Step 3: Implement**

**`shell.html`.** Delete the v210 comment and the whole `@if (isPhone()) { <sb-shock-pill … /> <!-- v259 … --> <sb-intraday-pill … /> }` block inside the cluster, and the v239 comment with `<sb-regime-banner />` under the tape strip.

**`shell.ts`.** Delete the imports of `RegimeBannerComponent`, `IntradayPill` and `ShockPill` and the three names in `imports: [...]`. Above `protected readonly shock = …` add `/** The status reads these (v277 §3.2); no surface of their own any more. */`.

**`shell.component.scss`.** In the phone block, the v210 comment becomes `/* v210, v277 §3.2: the worst case (viewer badge, voice chip, status button) may not fit beside the wordmark, so the cluster may shrink (the badge ellipsises) and search and the avatar never leave the screen. */`; delete the rule `.topbar:has(.shock-pill):has(sb-read-only-badge) .brand .word { … }`.

**`tape/tape.ts`.**
1. `import { TapeRow, TapeShock } from '../../api/models';` → `import { TapeRow } from '../../api/models';`; delete `import { TapeFeed } from '../../stores/tape-feed';`; `import { ABSENT, fixed, num, pct } from '../../ui/format';` → `import { ABSENT, num, pct } from '../../ui/format';`.
2. Delete `NA`, `signed` (with its comment), `atr`, `sinceUtc` and `shockSummary` (with its v210 comment): nothing else reads them.
3. In the template, delete the `@if (shock(); as s) { <div class="shock-badge" …> … </div> }` block after the lane.
4. In the class, delete `private readonly feed = inject(TapeFeed);`, `protected readonly shock = this.feed.shock;` and `shockTitle`.

**`tape/tape.component.scss`.** Delete the v210 comment and every rule naming `.shock-badge`, `.shock-label` or `.shock-vix`, and the `@include tablet-down { … }` block that held only `.lane { flex-basis: 100%; }` and `.shock-badge { … }` (the lane rule only put the badge on a line of its own).

- [ ] **Step 4: Run the specs, the gates and the greps**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/shell.spec.ts --include src/app/shell/tape/tape.spec.ts --include src/app/shell/status/status-menu.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/title-usage.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/layout.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "shock-pill|ShockPill|intraday-pill|IntradayPill|regime-banner|RegimeBannerComponent|shock-badge|shockSummary|shockTitle|regime-strip|intraday-seg" -- frontend tests/.audit-keep.toml`
Expected: no output.

Run: `git grep -n "var(--warn" -- frontend/src/app/shell/tape`
Expected: no output.

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

- [ ] **Step 5: Commit**

```bash
git rm -q frontend/src/app/shell/shock-pill.ts frontend/src/app/shell/shock-pill.component.scss frontend/src/app/shell/shock-pill.spec.ts frontend/src/app/shell/intraday-pill.ts frontend/src/app/shell/intraday-pill.component.scss frontend/src/app/shell/intraday-pill.spec.ts frontend/src/app/shell/regime-banner.ts frontend/src/app/shell/regime-banner.component.scss frontend/src/app/shell/regime-banner.spec.ts
git add frontend/src/app/shell/shell.html frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts frontend/src/app/shell/tape/tape.ts frontend/src/app/shell/tape/tape.component.scss frontend/src/app/shell/tape/tape.spec.ts frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/title-usage.allow.ts frontend/src/app/workspaces/credit/public-credit.spec.ts tests/.audit-keep.toml
git commit -m "feat(v277): trend strip, shock and intraday pills and the tape's state badge folded into the status (V277-62b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```


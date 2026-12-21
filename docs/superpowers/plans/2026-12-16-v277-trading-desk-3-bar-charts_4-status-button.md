# v277 — Trading desk, release 3, part 4: the status button

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.2 and "Brief-time corrections, release 3", items 4–9)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-60b, V277-60d. Part 3 (V277-59..V277-60c) is merged first: the ranked `StatusEntry` model and `statusSummary` in `shell/live/live-state.ts`, `PHASE_WORDS` in `ui/attention/phase-words.ts`, and the complete `sb-status-menu`. This part draws `sb-status-button`: the worst state first with "+n", its tone, its live regions, then the menu it opens (the release-2 popover from 1024px, an `sb-drawer` below) and the "Open activity" hand-off. Nothing here touches the shell: V277-62 puts the button in the bar.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Release 1 and 2 edited several of the files below: find code by selector or symbol, never by a line number quoted here.

# Phase 31: the status button

### Task V277-60b: Status button: worst first, +n, tone and announcements

**Model:** sonnet — a new bar control and `--warn` reader whose words, tones and live regions are pinned by DOM and gate tests.

Spec §3.2: the label is the most serious current state and "+n" counts the others ranked 1–8, so one never hides another; the phone (below 640px) uses the short words, the accessible name always carries every full label. A label change is announced politely, the killswitch assertively. Index Handoff 6: ranks 1–3 read `--neg`, ranks 4–7 `--warn` with the risk glyph, ranks 8–9 the text colour. This task builds the trigger and its live regions; V277-60d opens the menu (popover from 1024px, drawer below) and adds "Open activity" (split from one ledger row at the 20 KB cap). V277-62 puts the button in the bar.

**Files:**
- Create: `frontend/src/app/shell/status/status-button.ts`, `frontend/src/app/shell/status/status-button.component.scss`, `frontend/src/app/shell/status/status-button.spec.ts`
- Modify (created by release 1, V277-14; on `main` once the start gate holds): `frontend/src/app/ui/warn-readers.spec.ts` (one `KEEP` row)
- Modify: `frontend/src/app/ui/hit-area.spec.ts` (two `GROWN` rows: the gate "hit-area.spec.ts covers new bar buttons")

**Interfaces:**
- Consumes: V277-59/59b's `StatusEntry`, `StatusRank`, `KillswitchState`, `StatusSummary`, `statusSummary`, `statusEntries`, `StatusInput`; `ViewportService.isPhone`; `viewportStub(viewport, opts)` (`ui/testing/viewport-stub.ts`, release 2 V277-21 adds `listboxSelect`); `Icon` and the glyph `<sb-icon class="glyph" name="risk" title="" />` (V277-14); `installDialogPolyfill`, `provideMotion` (used from V277-60d on, set up here).
- Produces (ledger contract, completed by V277-60d): `StatusButton` (`sb-status-button`) with `entries = input.required<readonly StatusEntry[]>()`, `killswitch = input.required<KillswitchState>()`; `button.status-trigger.sb-hit[aria-haspopup=dialog][aria-expanded][aria-label]` (named by `StatusSummary.accessibleName`) holding the glyph (ranks 4–7 only), `span.status-label` (full words from 640px, short below) and `span.status-more` ("+n", only when n > 0); host class `tone-neg`, `tone-warn` or `tone-neutral`; protected `open: WritableSignal<boolean>` toggled by the trigger; visually hidden `span.status-live.status-polite[aria-live=polite]` and `span.status-live.status-assertive[aria-live=assertive]`. Also `type StatusTone = 'neg' | 'warn' | 'neutral'`, `statusTone(rank: StatusRank): StatusTone`, `statusAnnouncement(before: StatusSummary | null, now: StatusSummary): { assertive: boolean; text: string } | null`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/status/status-button.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeShock } from '../../api/models';
import { RegimeBanner } from '../../stores/regime.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { provideMotion } from '../../ui/motion/motion.service';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { StatusEntry, StatusInput, statusEntries, statusSummary } from '../live/live-state';
import { StatusButton, statusAnnouncement, statusTone } from './status-button';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: new Date(NOW - 120_000).toISOString(), now: NOW,
  sessionActive: true, utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const REGIME: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction', since: 3, numbers: null, words: null, pullback: false, accessibleName: 'Regime Correction',
};
const SHOCK: TapeShock = {
  label: 'SHOCK', since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
};
const entriesAt = (change: Partial<StatusInput> = {}) => statusEntries({ ...calm, ...change });

function mount(viewport: Viewport, change: Partial<StatusInput> = {}): ComponentFixture<StatusButton> {
  installDialogPolyfill();
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), provideMotion(false), { provide: ViewportService, useValue: viewportStub(viewport) }],
  });
  const fixture = TestBed.createComponent(StatusButton);
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.componentRef.setInput('killswitch', change.killswitch ?? 'off');
  fixture.detectChanges();
  return fixture;
}
const el = (fixture: ComponentFixture<StatusButton>) => fixture.nativeElement as HTMLElement;
const trigger = (fixture: ComponentFixture<StatusButton>) => el(fixture).querySelector<HTMLButtonElement>('button.status-trigger')!;
const textOf = (fixture: ComponentFixture<StatusButton>, selector: string) => el(fixture).querySelector(selector)?.textContent?.trim() ?? null;
const press = (fixture: ComponentFixture<StatusButton>) => { trigger(fixture).click(); fixture.detectChanges(); };
const update = (fixture: ComponentFixture<StatusButton>, change: Partial<StatusInput>) => {
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.detectChanges();
  TestBed.tick();
  fixture.detectChanges();
};

describe('StatusButton: label, +n and tone (v277 §3.2)', () => {
  it('labels the button with the worst state and +n from 640px, every label in its name', () => {
    const fixture = mount('sm', { killswitch: 'engaged', botAlive: false, regime: REGIME });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Killswitch engaged', '+2']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Killswitch engaged, Bot down, Correction, Market open');
    expect([trigger(fixture).getAttribute('aria-haspopup'), trigger(fixture).getAttribute('aria-expanded')]).toEqual(['dialog', 'false']);
    expect(trigger(fixture).classList).toContain('sb-hit');
  });

  it('uses the phone words below 640px and keeps the full name', () => {
    const fixture = mount('xs', { streamState: 'dead', utilisationPct: 130 });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Offline', '+1']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Disconnected, Over cap, Market open');
  });

  it('reads the market phase with no count on a calm book', () => {
    const fixture = mount('lg');
    expect(textOf(fixture, '.status-label')).toBe('Market open');
    expect(el(fixture).querySelector('.status-more')).toBeNull();
  });

  it('toggles aria-expanded from the trigger', () => {
    const fixture = mount('md');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('true');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it.each<[Partial<StatusInput>, 'tone-neg' | 'tone-warn' | 'tone-neutral']>([
    [{ killswitch: 'unknown' }, 'tone-neg'], [{ botAlive: false }, 'tone-neg'], [{ streamState: 'dead' }, 'tone-neg'],
    [{ shock: SHOCK }, 'tone-warn'], [{ pricesPaused: true }, 'tone-warn'], [{ streamState: 'degraded' }, 'tone-warn'],
    [{ utilisationPct: 85 }, 'tone-warn'], [{ regime: REGIME }, 'tone-neutral'], [{}, 'tone-neutral'],
  ])('%o reads %s, with the risk glyph only for a warning', (change, tone) => {
    const fixture = mount('md', change);
    const host = el(fixture);
    expect(['tone-neg', 'tone-warn', 'tone-neutral'].filter((name) => host.classList.contains(name))).toEqual([tone]);
    expect(trigger(fixture).querySelector('sb-icon.glyph[name="risk"]') !== null).toBe(tone === 'tone-warn');
  });

  it.each<[number, string]>([[1, 'neg'], [3, 'neg'], [4, 'warn'], [7, 'warn'], [8, 'neutral'], [9, 'neutral']])(
    'statusTone(%s) is %s', (rank, tone) => expect(statusTone(rank as StatusEntry['rank'])).toBe(tone));
});

describe('StatusButton: announcements (v277 §3.2)', () => {
  it('announces nothing on first render', () => {
    const fixture = mount('md', { botAlive: false });
    expect([textOf(fixture, '.status-polite'), textOf(fixture, '.status-assertive')]).toEqual(['', '']);
    expect(el(fixture).querySelector('.status-polite')!.getAttribute('aria-live')).toBe('polite');
    expect(el(fixture).querySelector('.status-assertive')!.getAttribute('aria-live')).toBe('assertive');
  });

  it('announces a label change politely and the killswitch assertively', () => {
    const fixture = mount('md');
    update(fixture, { botAlive: false });
    expect(textOf(fixture, '.status-polite')).toBe('Status: Bot down');
    update(fixture, { botAlive: false, killswitch: 'engaged' });
    expect(textOf(fixture, '.status-assertive')).toBe('Killswitch engaged');
    expect(textOf(fixture, '.status-polite')).toBe('Status: Bot down');
  });

  it('words each change once, and stays quiet while the label holds', () => {
    const at = (change: Partial<StatusInput>) => statusSummary(entriesAt(change));
    expect(statusAnnouncement(null, at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({ streamState: 'dead' }))).toEqual({ assertive: false, text: 'Status: Disconnected' });
    expect(statusAnnouncement(at({}), at({ killswitch: 'unknown' }))).toEqual({ assertive: true, text: 'Killswitch unknown' });
    expect(statusAnnouncement(at({ killswitch: 'engaged' }), at({ killswitch: 'engaged', botAlive: false })))
      .toEqual({ assertive: false, text: 'Status: Killswitch engaged +1' });
  });
});

describe('StatusButton styles', () => {
  const css = componentCss('app/shell/status/status-button.ts');
  it('is a control-height target, never shouting', () => {
    expect(ruleBody(css, '.status-trigger')).toContain('min-height: var(--control-h)');
    expect(ruleBody(css, '.status-trigger')).toContain('min-width: var(--hit-min)');
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
  });
  it('colours ranks 1-3 in --neg and 4-7 in --warn', () => {
    expect(ruleBody(css, ':host(.tone-neg) .status-trigger')).toContain('color: var(--neg)');
    expect(ruleBody(css, ':host(.tone-warn) .status-trigger')).toContain('color: var(--warn)');
  });
  it('hides the live regions visually, never from a screen reader', () => {
    expect(ruleBody(css, '.status-live')).toContain('clip-path: inset(50%)');
    expect(ruleBody(css, '.status-live')).not.toContain('display: none');
  });
});
```

In `frontend/src/app/ui/warn-readers.spec.ts`, add to `KEEP` in name order (after the `app/shell/scan-progress…` row):

```ts
  'app/shell/status/status-button.component.scss': ['app/shell/status/status-button.ts', WARNING_ICON],
```

In `frontend/src/app/ui/hit-area.spec.ts`, append to the `GROWN` list (before its closing `];`):

```ts
    // v277 §3.2: the status button sits in the bar; one control tall, never under the hit size.
    ['src/app/shell/status/status-button.component.scss', '.status-trigger', 'min-height: var(--control-h)'],
    ['src/app/shell/status/status-button.component.scss', '.status-trigger', 'min-width: var(--hit-min)'],
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-button.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/hit-area.spec.ts`
Expected: FAIL — `./status-button` does not exist; `warn-readers.spec.ts` lists a file that is not there; the two `GROWN` rows find no rule.

- [ ] **Step 3: Implement**

Create `frontend/src/app/shell/status/status-button.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, effect, inject, input, signal, untracked } from '@angular/core';

import { ViewportService } from '../../ui/breakpoints';
import { Icon } from '../../ui/icon';
import { KillswitchState, StatusEntry, StatusRank, StatusSummary, statusSummary } from '../live/live-state';

export type StatusTone = 'neg' | 'warn' | 'neutral';

/** Index Handoff 6: ranks 1-3 negative, 4-7 a warning (glyph and words), 8-9 plain text. */
export function statusTone(rank: StatusRank): StatusTone {
  if (rank <= 3) return 'neg';
  return rank <= 7 ? 'warn' : 'neutral';
}

/** What a change of label says, and how (spec §3.2): the killswitch becoming the top state is
 *  assertive, any other label change polite. Nothing on first render or while the label holds. */
export function statusAnnouncement(before: StatusSummary | null, now: StatusSummary): { assertive: boolean; text: string } | null {
  if (before === null || before.label === now.label) return null;
  if (now.killswitch && before.top.label !== now.top.label) return { assertive: true, text: now.top.label };
  return { assertive: false, text: `Status: ${now.label}` };
}

/**
 * The bar's status button (spec v277 §3.2): the most serious state, worst
 * first, "+n" for the others ranked 1-8; the phone reads the short words and
 * the accessible name always carries every full label. The words are
 * live-state.ts's; this only draws them and announces a change.
 */
@Component({
  selector: 'sb-status-button',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  host: {
    '[class.tone-neg]': "tone() === 'neg'",
    '[class.tone-warn]': "tone() === 'warn'",
    '[class.tone-neutral]': "tone() === 'neutral'",
  },
  template: `
    <button #trigger type="button" class="status-trigger sb-hit" aria-haspopup="dialog"
            [attr.aria-expanded]="open()" [attr.aria-label]="summary().accessibleName" (click)="open.set(!open())">
      @if (tone() === 'warn') { <sb-icon class="glyph" name="risk" title="" /> }
      <span class="status-label">{{ phone() ? summary().top.short : summary().top.label }}</span>
      @if (summary().more > 0) { <span class="status-more">+{{ summary().more }}</span> }
    </button>
    <span class="status-live status-polite" aria-live="polite">{{ polite() }}</span>
    <span class="status-live status-assertive" aria-live="assertive">{{ assertive() }}</span>
  `,
  styleUrl: './status-button.component.scss',
})
export class StatusButton {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();

  private readonly viewport = inject(ViewportService);
  protected readonly open = signal(false);
  protected readonly phone = this.viewport.isPhone;
  protected readonly summary = computed(() => statusSummary(this.entries()));
  protected readonly tone = computed(() => statusTone(this.summary().top.rank));
  protected readonly polite = signal('');
  protected readonly assertive = signal('');
  private announced: StatusSummary | null = null;

  constructor() {
    effect(() => {
      const now = this.summary();
      untracked(() => this.announce(now));
    });
  }

  private announce(now: StatusSummary): void {
    const said = statusAnnouncement(this.announced, now);
    this.announced = now;
    if (said) (said.assertive ? this.assertive : this.polite).set(said.text);
  }
}
```

Create `frontend/src/app/shell/status/status-button.component.scss`:

```scss
@use 'sb' as *;

/* v277 §3.2: the bar's status button. One control tall (44px on touch);
   only its words and colour change with the state. */
:host {
  display: inline-flex;
  min-width: 0;
}

.status-trigger {
  display: inline-flex;
  align-items: center;
  gap: var(--space-4);
  min-height: var(--control-h);
  min-width: var(--hit-min);
  padding: 0 var(--space-8);
  border: 0;
  background: none;
  color: var(--text);
  font: inherit;
  font-size: var(--text-control);
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
}

.status-trigger:hover {
  background: var(--surface-raised);
}

/* Ranks 1-3: fills and stops are no longer tracked. */
:host(.tone-neg) .status-trigger {
  color: var(--neg);
}

/* Ranks 4-7: a warning, always with the risk glyph and its words (warn-readers KEEP). */
:host(.tone-warn) .status-trigger {
  color: var(--warn);
}

.status-more {
  font-variant-numeric: tabular-nums;
}

/* Read by a screen reader, never seen. */
.status-live {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
```

If release 1 renamed `--text-control` or `--surface-raised`, use the token `type-gates.spec.ts` names for control text and the one `sb-button`'s ghost hover reads (`button.component.scss`); never a raw value.

- [ ] **Step 4: Run the specs and the gates they reach**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-button.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output (the specs above hold regexes).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/status/status-button.ts frontend/src/app/shell/status/status-button.component.scss frontend/src/app/shell/status/status-button.spec.ts frontend/src/app/ui/warn-readers.spec.ts frontend/src/app/ui/hit-area.spec.ts
git commit -m "feat(v277): sb-status-button label, +n, tone and announcements (V277-60b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V277-60d: Status button opens the menu: popover from 1024, drawer below

**Model:** sonnet — the shared popover's fourth owner beside an `sb-drawer`, with dismissal, focus return and the activity hand-off pinned by DOM tests.

Index Handoff 5 and correction 9: from 1024px the menu is the release-2 `[sbPopoverPanel]` popover, below it an `sb-drawer` (a right drawer 640–1023, a bottom sheet below 640, as `sb-drawer` already behaves). Both overlays already carry `.elev-overlay` (the popover's host class from V277-50b, the drawer's `<dialog>`) and play the existing `sb-pop-in` / `sb-drawer-in`: no keyframe is added. The popover never closes itself: the button closes it on `route`, `outside` and `escape`, and refocuses the trigger after Escape (release 2's owner rule, V277-22). "Open activity" closes the menu first, so the activity drawer V277-63 opens is the only overlay (split from V277-60b at the 20 KB cap).

**Files:**
- Modify: `frontend/src/app/shell/status/status-button.ts`, `frontend/src/app/shell/status/status-button.component.scss`, `frontend/src/app/shell/status/status-button.spec.ts`

**Interfaces:**
- Consumes: V277-60b's `StatusButton` (`open`, `summary`, the `#trigger` button); V277-60/60c's `StatusMenu` (`sb-status-menu`: inputs `entries`, `killswitch`; output `activityRequested`); release 2's `PopoverPanel` and `PopoverDismiss` (`ui/popover-panel.ts`, V277-22: selector `[sbPopoverPanel]` taking the anchor element, input `open`, output `dismissed` with `'route' | 'outside' | 'escape'`; sets `popover="manual"`; host class `elev-overlay sb-pop-in` from V277-50b); `Drawer` (`sb-drawer`, `ui/layout.ts`: inputs `open`, `heading`, output `closed`); `ViewportService.viewport`; `POPOVER_OPEN_ATTR` (`testing/popover-polyfill.ts`).
- Produces (ledger contract, completing V277-60b): `activityRequested = output<void>()`; `div.status-popover[role=dialog][aria-label=Status][sbPopoverPanel]` (always rendered, open from `md` up) and `sb-drawer.status-drawer heading="Status"` (rendered below `md`), each holding `sb-status-menu` only while open; "Open activity" closes the menu, then emits `activityRequested`. V277-62 binds `(activityRequested)` in the shell; V277-66's audit opens `header.topbar button.status-trigger`, then `.status-popover` or `sb-drawer.status-drawer dialog`, then `button.status-activity`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/status/status-button.spec.ts`:

1. Imports: the first line becomes `import { Component, input, output, provideZonelessChangeDetection } from '@angular/core';`, the vitest line `import { describe, expect, it, vi } from 'vitest';`, and add:

```ts
import { POPOVER_OPEN_ATTR } from '../../testing/popover-polyfill';
import { KillswitchState, StatusEntry, StatusInput, statusEntries, statusSummary } from '../live/live-state';
import { StatusMenu } from './status-menu';
```

   (the `live-state` line replaces V277-60b's, adding `KillswitchState`).

2. Above `const NOW` add the stand-in for the menu body, which has its own spec:

```ts
/** The menu body has its own spec (V277-60/60c); here it only has to be there and ask for activity. */
@Component({
  selector: 'sb-status-menu',
  template: `<button type="button" class="stub-activity" (click)="activityRequested.emit()">Open activity</button>`,
})
class StubMenu {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();
  readonly activityRequested = output<void>();
}
```

3. In `mount`, directly after `TestBed.configureTestingModule({ … });`, add:

```ts
  TestBed.overrideComponent(StatusButton, { remove: { imports: [StatusMenu] }, add: { imports: [StubMenu] } });
```

4. Under the `press` helper add
   `const popover = (fixture: ComponentFixture<StatusButton>) => el(fixture).querySelector<HTMLElement>('.status-popover')!;`
   and append at the end of the file:

```ts
describe('StatusButton: the menu opens as a popover from 1024px, a drawer below (v277 §3.2)', () => {
  it.each<Viewport>(['md', 'sm'])('renders no menu while closed (%s)', (viewport) => {
    expect(el(mount(viewport)).querySelector('sb-status-menu')).toBeNull();
  });

  it('opens a top-layer dialog named Status from 1024px', () => {
    const fixture = mount('md');
    press(fixture);
    const panel = popover(fixture);
    expect(panel.hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    expect([panel.getAttribute('role'), panel.getAttribute('aria-label'), panel.getAttribute('popover')]).toEqual(['dialog', 'Status', 'manual']);
    expect(panel.classList).toContain('elev-overlay');
    expect(panel.querySelector('sb-status-menu')).not.toBeNull();
    expect(el(fixture).querySelector('sb-drawer')).toBeNull();
  });

  it('closes on Escape inside it and hands focus back to the button', () => {
    const fixture = mount('lg');
    press(fixture);
    popover(fixture).querySelector('.stub-activity')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(trigger(fixture));
  });

  it('closes on a press outside it, and toggles shut from the button', () => {
    const fixture = mount('md');
    press(fixture);
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    fixture.detectChanges();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    press(fixture);
    press(fixture);
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('opens an sb-drawer headed Status below 1024px, never the popover', () => {
    const fixture = mount('sm');
    press(fixture);
    const dialog = el(fixture).querySelector<HTMLDialogElement>('sb-drawer.status-drawer dialog')!;
    expect(dialog.open).toBe(true);
    expect(dialog.querySelector('header h2')!.textContent!.trim()).toBe('Status');
    expect(dialog.querySelector('sb-status-menu')).not.toBeNull();
    expect(popover(fixture).hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('closes the drawer from its close button', () => {
    const fixture = mount('xs');
    press(fixture);
    el(fixture).querySelector<HTMLButtonElement>('sb-drawer header button.close')!.click();
    fixture.detectChanges();
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it.each<Viewport>(['md', 'sm'])('closes the menu, then asks for activity (%s)', (viewport) => {
    const fixture = mount(viewport);
    const asked = vi.fn();
    fixture.componentInstance.activityRequested.subscribe(asked);
    press(fixture);
    el(fixture).querySelector<HTMLButtonElement>('.stub-activity')!.click();
    fixture.detectChanges();
    expect(asked).toHaveBeenCalledTimes(1);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it('sizes the popover body without restating the overlay surface', () => {
    const body = ruleBody(componentCss('app/shell/status/status-button.ts'), '.status-popover');
    expect(body).toContain('padding: var(--space-12)');
    expect(body).not.toMatch(/background|box-shadow|border:/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-button.spec.ts`
Expected: FAIL — no `.status-popover`, no `sb-drawer`, `activityRequested` is undefined (`overrideComponent` also fails: `StatusMenu` is not yet in the imports). V277-60b's tests otherwise pass.

- [ ] **Step 3: Implement**

In `frontend/src/app/shell/status/status-button.ts`:

1. Imports become:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, input, output, signal, untracked, viewChild,
} from '@angular/core';

import { ViewportService } from '../../ui/breakpoints';
import { Icon } from '../../ui/icon';
import { Drawer } from '../../ui/layout';
import { PopoverDismiss, PopoverPanel } from '../../ui/popover-panel';
import { KillswitchState, StatusEntry, StatusRank, StatusSummary, statusSummary } from '../live/live-state';
import { StatusMenu } from './status-menu';
```

2. Above the class doc comment add:

```ts
/** From 1024px (md) the menu is a popover; below, an sb-drawer (a bottom sheet under 640px). */
const WIDE: ReadonlySet<string> = new Set(['md', 'lg', 'xl']);
```

   and extend the doc comment with the line ` * From 1024px it opens the status menu in the shared popover, below it in an sb-drawer.`

3. `@Component`: `imports: [Drawer, Icon, PopoverPanel, StatusMenu],`; in the template, insert between the closing `</button>` and the first `status-live` span:

```html
    <!-- Always rendered: the directive needs its host; the menu exists only while open. -->
    <div class="status-popover" role="dialog" aria-label="Status"
         [sbPopoverPanel]="trigger" [open]="open() && wide()" (dismissed)="onDismissed($event)">
      @if (open() && wide()) {
        <sb-status-menu [entries]="entries()" [killswitch]="killswitch()" (activityRequested)="requestActivity()" />
      }
    </div>
    @if (!wide()) {
      <sb-drawer class="status-drawer" heading="Status" [open]="open()" (closed)="open.set(false)">
        @if (open()) {
          <sb-status-menu [entries]="entries()" [killswitch]="killswitch()" (activityRequested)="requestActivity()" />
        }
      </sb-drawer>
    }
```

4. Class: under the `killswitch` input add `readonly activityRequested = output<void>();`; under `private readonly viewport …` add

```ts
  private readonly trigger = viewChild.required<ElementRef<HTMLButtonElement>>('trigger');
  protected readonly wide = computed(() => WIDE.has(this.viewport.viewport()));
```

   and above `private announce` add:

```ts
  /** The popover asks; the button closes it, refocusing itself after Escape (release 2, V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.open.set(false);
    if (reason === 'escape') this.trigger().nativeElement.focus();
  }

  /** "Open activity": the menu closes first, so the activity drawer is the only overlay. */
  protected requestActivity(): void {
    this.open.set(false);
    this.activityRequested.emit();
  }
```

In `frontend/src/app/shell/status/status-button.component.scss`, add above the `.status-live` rule:

```scss
/* sbPopoverPanel gives the surface, border, radius, shadow and place;
   the body sets the menu's width and inner space. */
.status-popover {
  width: calc(var(--field-l) * 1.5);
  max-width: calc(100vw - var(--space-16));
  padding: var(--space-12);
}
```

- [ ] **Step 4: Run the specs and the gates they reach**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/shell/status/status-button.spec.ts --include src/app/shell/status/status-menu.spec.ts --include src/app/ui/popover-panel.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/elevation.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/warn-readers.spec.ts`
Expected: PASS, 0 failed. `motion-css.spec.ts` still counts the 17 keyframes (none added).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/status/status-button.ts frontend/src/app/shell/status/status-button.component.scss frontend/src/app/shell/status/status-button.spec.ts
git commit -m "feat(v277): status menu in a popover from 1024px, a drawer below; Open activity (V277-60d)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

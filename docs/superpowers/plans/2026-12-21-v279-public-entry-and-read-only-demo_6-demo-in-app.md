# v279 — Public entry page and read-only demo, part 6: the demo inside the app

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) for the goal, the global
constraints, `## Parallelisation`, `## Handoff` and the task ledger. This part covers spec §2.4 inside the
signed-in app: the top bar's read-only marks (V279-19), End demo and the time left (V279-20), the ten-minute
notice (V279-21). The Dashboard's Start here panel (V279-22, V279-22b) continues in
[`_6b-start-here.md`](2026-12-21-v279-public-entry-and-read-only-demo_6b-start-here.md), split off only for the
1500-line cap.

Decisions this part makes, inside the ledger's contracts:

- **The lock is an inline glyph in `profile-menu.ts`**, not a new `sb-icon` name: the icon set has no lock and
  `icon.ts` is outside the ledger's files. It is `aria-hidden`; the trigger's `aria-label` carries its name.
- **The phone wordmark rule goes.** `shell.component.scss`'s
  `.topbar:has(.shock-pill):has(sb-read-only-badge) .brand .word` only ever matched below 640, where V279-19
  removes the badge, so the rule and its two specs are deleted in V279-19 (one more file than the ledger lists).
- **Time left is read when the menu opens** (`Date.now()` at the opening click), never on a ticking clock:
  spec §2.4 "Nothing counts down on screen".
- **The ten-minute toast is `info` with `sticky: true`**: `info` toasts carry `role="status"`, so the toast is
  the one polite announcement; no second live region.
- **Start here projects into `[page-scope]`**, the row directly under v278's toolbar, as the single root of an
  `@if` (Angular 21 projects a single-root control-flow block by its root's attribute), so the slot stays
  `:empty`, and hidden, for the partner, a named viewer and a dismissed panel.
- **Trade stop:** the first row of the Dashboard's own `recent` rows (newest opened first) whose status is
  `ACTIVE` or `PARTIAL`, else the `CLOSED` row with the latest `closed_at`, else `/trades`.

Frontend verification is the narrow run: `node frontend/scripts/ng-test.mjs frontend --include <spec>` from the
repository root. No task runs the full suite.

# Phase 6 — the demo inside the app

### Task V279-19: Demo badge from 640, the read-only lock below

**Model:** sonnet — two presentational components gain one input each and the shell rebinds them; specs at two widths.

**Files:**
- Modify: `frontend/src/app/shell/read-only-badge.ts`, `frontend/src/app/shell/read-only-badge.component.scss` (doc only), `frontend/src/app/shell/read-only-badge.spec.ts`
- Modify: `frontend/src/app/shell/profile-menu.ts`, `frontend/src/app/shell/profile-menu.component.scss`, `frontend/src/app/shell/profile-menu.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`
- Modify: `frontend/src/app/shell/shell.component.scss` (delete the dead phone wordmark rule; see the part header)
- Modify: `frontend/src/app/shell/shell.spec.ts`

**Interfaces:**
- Consumes: `SessionStore.isViewer()`, `SessionStore.displayName()` (today); `SessionStore.isDemo()` (V279-12);
  `ViewportService.isPhone` (below 640, today).
- Produces:
  - `read-only-badge.ts`: `export type ReadOnlyKind = 'viewer' | 'demo';`
    `ReadOnlyBadge.kind = input<ReadOnlyKind>('viewer')`; `compact` is deleted.
  - `profile-menu.ts`: `ProfileMenu.readOnly = input<ReadOnlyKind | null>(null)`,
    `ProfileMenu.readOnlyName = input<string>('')` (the signed-in name a viewer's marks read),
    `ProfileMenu.lockOnTrigger = input(false)`. V279-20 adds `demoExpiresAt` beside them.

What each width shows (index Handoff, v277 §3.1):

| Session | From 640 (tablet, desktop) | Below 640 (phone) |
|---|---|---|
| admin | nothing | nothing |
| named viewer | badge "Read-only · <name>" | no badge; a lock on the profile button, its name "Read-only, signed in as <name>"; the menu's first line "Read-only · <name>" |
| demo | badge "Demo" | no badge; a lock on the profile button, its name "Demo, read-only"; the menu's first line "Demo" |

The trigger's accessible name is the menu name, then the lock's: "Account menu, Demo, read-only" (and "Close
account menu, …" while open). The badge's spoken text and `title`: viewer unchanged ("Read-only account, signed in
as <name>"), demo "Demo, read-only". The badge is still a label, never a control.

- [ ] **Step 1: Gate**

Run: `git grep -n "isDemo" frontend/src/app/stores/session.store.ts`
Expected: the `isDemo: computed(...)` line (V279-12). Empty means V279-12 is not merged: stop `BLOCKED:`.

- [ ] **Step 2: Rewrite the badge spec**

Replace the body of `frontend/src/app/shell/read-only-badge.spec.ts` after the imports with (the badge import gains
`ReadOnlyKind`, and the file imports `readFileSync` and `join` as `profile-menu.spec.ts` does):

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { ReadOnlyBadge, ReadOnlyKind } from './read-only-badge';

describe('ReadOnlyBadge (v207, v279)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function render(username: string, kind?: ReadOnlyKind): HTMLElement {
    const fixture = TestBed.createComponent(ReadOnlyBadge);
    fixture.componentRef.setInput('username', username);
    if (kind) fixture.componentRef.setInput('kind', kind);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const visible = (el: HTMLElement) => el.querySelector('[aria-hidden="true"]')!.textContent!.trim();
  const spoken = (el: HTMLElement) => el.querySelector('.sr-only')!.textContent!.trim();
  const title = (el: HTMLElement) => el.querySelector('.badge')!.getAttribute('title');

  it('reads "Read-only · <name>" for a named viewer, the default kind', () => {
    const el = render('viewer1');
    expect(visible(el)).toBe('Read-only · viewer1');
    expect(spoken(el)).toBe('Read-only account, signed in as viewer1');
    expect(title(el)).toBe('Read-only account, signed in as viewer1');
  });

  it('reads "Demo" for a demo session, and never the demo account name', () => {
    const el = render('demo', 'demo');
    expect(visible(el)).toBe('Demo');
    expect(spoken(el)).toBe('Demo, read-only');
    expect(title(el)).toBe('Demo, read-only');
    expect(el.textContent).not.toContain('signed in as');
  });

  it('has no compact input any more: the phone shows the lock instead (v279)', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/shell/read-only-badge.ts'), 'utf8');
    expect(source).not.toMatch(/compact/);
  });

  it.each<ReadOnlyKind>(['viewer', 'demo'])('is a label, not a control, for a %s: no link, no button, no tab stop', (kind) => {
    const el = render('viewer1', kind);
    expect(el.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('truncates a long name rather than growing the bar', () => {
    const sourceCss = componentCss('app/shell/read-only-badge.ts');
    expect(sourceCss).toMatch(/max-width:\s*16rem/);
    expect(sourceCss).toMatch(/text-overflow:\s*ellipsis/);
    expect(sourceCss).toMatch(/white-space:\s*nowrap/);
  });
});
```

- [ ] **Step 3: Add the profile menu specs**

Append to `frontend/src/app/shell/profile-menu.spec.ts`:

```ts
describe('ProfileMenu read-only marks (v279 §2.4)', () => {
  let fixture: ComponentFixture<ProfileMenu>;
  let el: HTMLElement;

  function render(readOnly: 'viewer' | 'demo' | null, lockOnTrigger: boolean, name = 'viewer1'): void {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(ProfileMenu);
    fixture.componentRef.setInput('readOnly', readOnly);
    fixture.componentRef.setInput('readOnlyName', name);
    fixture.componentRef.setInput('lockOnTrigger', lockOnTrigger);
    fixture.detectChanges();
    el = fixture.nativeElement as HTMLElement;
  }

  const trigger = () => el.querySelector('.avatar') as HTMLButtonElement;
  const lock = () => el.querySelector('.avatar .lock');
  const firstLine = () => el.querySelector('[role=menu] .who')!.textContent!.trim();
  function openMenu(): void {
    trigger().click();
    fixture.detectChanges();
  }

  it.each([
    { readOnly: 'viewer' as const, name: 'Account menu, Read-only, signed in as viewer1', line: 'Read-only · viewer1' },
    { readOnly: 'demo' as const, name: 'Account menu, Demo, read-only', line: 'Demo' },
  ])('puts a lock on the trigger and the mark first in the menu on a phone: $readOnly', ({ readOnly, name, line }) => {
    render(readOnly, true, readOnly === 'demo' ? 'demo' : 'viewer1');
    expect(lock()).not.toBeNull();
    expect(lock()!.getAttribute('aria-hidden')).toBe('true');
    expect(trigger().getAttribute('aria-label')).toBe(name);
    openMenu();
    expect(firstLine()).toBe(line);
    expect(trigger().getAttribute('aria-label')).toBe(`Close ${name.charAt(0).toLowerCase()}${name.slice(1)}`);
  });

  it('draws no lock and keeps the plain first line from 640, where the badge says it', () => {
    render('demo', false, 'demo');
    expect(lock()).toBeNull();
    expect(trigger().getAttribute('aria-label')).toBe('Account menu');
    openMenu();
    expect(firstLine()).toBe('Signed in');
  });

  it('draws no lock for the admin, even on a phone', () => {
    render(null, true, 'admin');
    expect(lock()).toBeNull();
    expect(trigger().getAttribute('aria-label')).toBe('Account menu');
  });

  it('sizes the lock inside the 44px trigger without moving the photo', () => {
    const css = componentCss('app/shell/profile-menu.ts');
    expect(css).toMatch(/\.lock\s*\{[^}]*position:\s*absolute/);
    expect(css).toMatch(/\.lock\s*\{[^}]*pointer-events:\s*none/);
  });
});
```

- [ ] **Step 4: Rewrite the shell specs**

In `frontend/src/app/shell/shell.spec.ts`, in `describe('shell phone bar worst case (v210)')`, delete the two tests
`spends the wordmark on the shock pill: the diamond stays, the words go visually` and `collapses the wordmark only
when the read-only badge shares the bar with the pill`, and add in their place:

```ts
  it('needs no wordmark rule for the badge: no badge shows below 640 (v279)', () => {
    expect(phone).not.toMatch(/sb-read-only-badge/);
    expect(phone).not.toMatch(/\.brand \.word \{[^}]*display: none/);
  });
```

After `describe('shell voice notifications (v227)')`, add:

```ts
describe('shell read-only marks by width (v279 §2.4)', () => {
  let phone: WritableSignal<boolean>;

  beforeEach(() => {
    phone = signal(false);
    TestBed.configureTestingModule({ providers: shellProviders() });
    TestBed.overrideProvider(ViewportService, {
      useValue: { isPhone: phone, isNarrow: phone, viewport: computed<Viewport>(() => (phone() ? 'xs' : 'md')) },
    });
  });

  const asViewer = () =>
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'viewer1', role: 'viewer' });
  const asDemo = () =>
    patchState(unprotected(TestBed.inject(SessionStore)), {
      status: 'authenticated', username: 'demo', role: 'viewer', demo: true, demoExpiresAt: '2026-12-21T18:00:00+00:00',
    });

  async function mount(): Promise<HTMLElement> {
    const fixture = createShell();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const badgeText = (el: HTMLElement) =>
    el.querySelector('.status-cluster sb-read-only-badge [aria-hidden="true"]')?.textContent?.trim() ?? null;
  const avatar = (el: HTMLElement) => el.querySelector<HTMLButtonElement>('sb-profile-menu .avatar')!;

  it('reads "Demo" first in the cluster from 640, with no lock on the avatar', async () => {
    asDemo();
    const el = await mount();
    expect(el.querySelector('.status-cluster')!.firstElementChild!.tagName.toLowerCase()).toBe('sb-read-only-badge');
    expect(badgeText(el)).toBe('Demo');
    expect(avatar(el).querySelector('.lock')).toBeNull();
  });

  it('keeps "Read-only · <name>" for a named viewer from 640', async () => {
    asViewer();
    const el = await mount();
    expect(badgeText(el)).toBe('Read-only · viewer1');
  });

  it.each([
    { who: 'viewer', sign: asViewer, name: 'Account menu, Read-only, signed in as viewer1' },
    { who: 'demo', sign: asDemo, name: 'Account menu, Demo, read-only' },
  ])('swaps the badge for the avatar lock below 640: $who', async ({ sign, name }) => {
    phone.set(true);
    sign();
    const el = await mount();
    expect(el.querySelector('sb-read-only-badge')).toBeNull();
    expect(avatar(el).querySelector('.lock')).not.toBeNull();
    expect(avatar(el).getAttribute('aria-label')).toBe(name);
  });

  it('gives the admin neither mark at either width', async () => {
    phone.set(true);
    const el = await mount();
    expect(el.querySelector('sb-read-only-badge')).toBeNull();
    expect(avatar(el).querySelector('.lock')).toBeNull();
  });
});
```

`WritableSignal`, `signal`, `Viewport`, `ViewportService`, `patchState`, `unprotected` and `SessionStore` are imported
by the file today; add `computed` to its `@angular/core` import.

- [ ] **Step 5: Run the specs to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/read-only-badge.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Expected: FAIL — `kind` is not an input of `ReadOnlyBadge`, `readOnly` is not an input of `ProfileMenu`, the phone
still renders the badge, and the wordmark rule still names `sb-read-only-badge`.

- [ ] **Step 6: Implement the badge**

Replace the class and the doc comment of `frontend/src/app/shell/read-only-badge.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/** Which read-only session the bar marks (v279): a named viewer or a demo visitor. */
export type ReadOnlyKind = 'viewer' | 'demo';

/**
 * The read-only label in the top bar (v207, v279 §2.4), shown from 640px only.
 * Presentation only: a non-interactive label, not a link or a control, so it
 * takes no focus stop and needs no 44px target.
 *
 * A named viewer reads "Read-only · <name>", the name ellipsised past 16rem; a
 * demo visitor reads "Demo" (the demo account's name says nothing to a
 * visitor). Below 640 the shell renders no badge: the profile button carries a
 * lock instead (`ProfileMenu.lockOnTrigger`). The full sentence stays in
 * `title` and in a visually hidden span.
 */
@Component({
  selector: 'sb-read-only-badge',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<span class="badge" [attr.title]="spoken()"><span aria-hidden="true">{{ visible() }}</span><span class="sr-only">{{ spoken() }}</span></span>`,
  styleUrl: './read-only-badge.component.scss',
})
export class ReadOnlyBadge {
  readonly username = input.required<string>();
  readonly kind = input<ReadOnlyKind>('viewer');

  protected readonly visible = computed(() => (this.kind() === 'demo' ? 'Demo' : `Read-only · ${this.username()}`));
  protected readonly spoken = computed(() =>
    this.kind() === 'demo' ? 'Demo, read-only' : `Read-only account, signed in as ${this.username()}`);
}
```

`read-only-badge.component.scss` keeps every rule; nothing in it names the phone.

- [ ] **Step 7: Implement the menu marks**

In `frontend/src/app/shell/profile-menu.ts`, import the type:

```ts
import { ReadOnlyKind } from './read-only-badge';
```

In the trigger button, after the `<img … />`, add the lock:

```html
      @if (lockName()) {
        <svg class="lock" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" focusable="false">
          <path d="M7.5 11V8a4.5 4.5 0 0 1 9 0v3 M5.5 11h13v9.5h-13z" />
        </svg>
      }
```

Replace `<span class="who">{{ username() || 'Signed in' }}</span>` with `<span class="who">{{ firstLine() }}</span>`.

In the class, after `marketActive`, add the three inputs and their derived text, and rewrite `label`:

```ts
  /** v279 §2.4: which read-only session this is, or null for the admin. */
  readonly readOnly = input<ReadOnlyKind | null>(null);
  /** The signed-in name a named viewer's marks read. */
  readonly readOnlyName = input<string>('');
  /** True below 640, where the shell renders no badge and this button carries the lock. */
  readonly lockOnTrigger = input(false);

  /** The lock's name, folded into the trigger's: '' when no lock is drawn. */
  protected readonly lockName = computed(() => {
    const kind = this.lockOnTrigger() ? this.readOnly() : null;
    if (kind === 'demo') return 'Demo, read-only';
    return kind === 'viewer' ? `Read-only, signed in as ${this.readOnlyName()}` : '';
  });

  /** The menu's first line: the read-only mark where the lock replaces the badge. */
  protected readonly firstLine = computed(() => {
    const kind = this.lockOnTrigger() ? this.readOnly() : null;
    if (kind === 'demo') return 'Demo';
    if (kind === 'viewer') return `Read-only · ${this.readOnlyName()}`;
    return this.username() || 'Signed in';
  });
```

```ts
  protected readonly label = computed(() => {
    const base = this.open() ? 'Close account menu' : 'Account menu';
    return this.lockName() ? `${base}, ${this.lockName()}` : base;
  });
```

Extend the class doc comment with one paragraph: "Read-only marks (v279 §2.4): below 640 the shell drops the
read-only badge and sets `lockOnTrigger`; this button then draws a lock and names it ("Demo, read-only" or
"Read-only, signed in as <name>"), and the menu's first line reads the mark."

Append to `frontend/src/app/shell/profile-menu.component.scss`, after `.halo.resting`:

```scss
/* v279 §2.4: the read-only lock, phone only. A small disc at the photo's
   lower right, in the bar's own surface so it reads over the halo; it never
   takes a click (the button under it does) and never resizes the trigger. */
.lock {
  position: absolute;
  right: -4px;
  bottom: -4px;
  padding: 1px;
  border-radius: 50%;
  background: var(--surface);
  color: var(--text);
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
  pointer-events: none;
}
```

`--surface` and `--text` are today's `_tokens.scss` names; if v277 renamed them, `git grep -n "^  --surface:\|^  --text:"
frontend/src/styles/_tokens.scss` shows the names to use.

- [ ] **Step 8: Rebind the shell and drop the dead rule**

In `frontend/src/app/shell/shell.html`, replace the badge block and its comment with:

```html
        <!-- v207, v279 §2.4: from 640 a read-only session's label leads the
             cluster: "Read-only · <name>" for a named viewer (name ellipsised
             past 16rem), "Demo" for a demo visitor. Below 640 there is no
             badge; the profile button carries a lock instead. -->
        @if (session.isViewer() && !isPhone()) {
          <sb-read-only-badge [username]="session.displayName()" [kind]="session.isDemo() ? 'demo' : 'viewer'" />
        }
```

and add three bindings to `<sb-profile-menu …>`:

```html
                       [readOnly]="session.isDemo() ? 'demo' : session.isViewer() ? 'viewer' : null"
                       [readOnlyName]="session.displayName()" [lockOnTrigger]="isPhone()"
```

In `frontend/src/app/shell/shell.component.scss`, inside the `@media (max-width: 639px)` block, delete the
`.topbar:has(.shock-pill):has(sb-read-only-badge) .brand .word { … }` rule, and in the comment above
`.status-cluster` replace "and while the pill and the badge both show the wordmark gives way to the diamond; its
words stay in the link's accessible name." with "(v279: no read-only badge shows here, so the wordmark always
fits)."

- [ ] **Step 9: Run the specs to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/read-only-badge.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/title-usage.spec.ts`
Expected: PASS, 0 failed (the title allow-list row for `read-only-badge.ts` still matches `[attr.title]="spoken()"`).

Run: `cd frontend && npx eslint src/app/shell`
Expected: no problems. `git grep -n "compact" -- frontend/src/app/shell` prints no badge binding.

- [ ] **Step 10: Check the three widths**

Start the local admin with `DEMO_ENABLED=true` (V279-1) and open a demo from the entry page; in a second browser
profile sign in as a named viewer. With Playwright at 390×844, 768×1024 and 1440×900, in both themes: at 768 and
1440 the cluster starts with "Demo" (viewer: "Read-only · viewer1", a 64-character name ellipsised); at 390 there
is no badge, the avatar shows the lock at its lower right inside the 44px button, the bar does not overflow with
the shock pill shown (force one with the tape's shock fixture or a stubbed `/market/tape`), and the menu's first
line reads "Demo" / "Read-only · viewer1". The admin's bar is unchanged at all three.

- [ ] **Step 11: Commit**

```bash
git add frontend/src/app/shell/read-only-badge.ts frontend/src/app/shell/read-only-badge.spec.ts \
  frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/profile-menu.component.scss \
  frontend/src/app/shell/profile-menu.spec.ts frontend/src/app/shell/shell.html \
  frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): demo badge from 640, read-only lock on the avatar below (V279-19)"
```

### Task V279-20: End demo and the time left in the profile menu

**Model:** sonnet — one pure formatter with a table spec, and one menu row relabelled from an input.

**Files:**
- Create: `frontend/src/app/shell/demo-time.ts`, `frontend/src/app/shell/demo-time.spec.ts`
- Modify: `frontend/src/app/shell/profile-menu.ts`, `frontend/src/app/shell/profile-menu.component.scss`, `frontend/src/app/shell/profile-menu.spec.ts`
- Modify: `frontend/src/app/shell/shell.html`, `frontend/src/app/shell/shell.spec.ts` (one binding test)

**Interfaces:**
- Consumes: `ProfileMenu.readOnly` (V279-19); `SessionStore.demoExpiresAt()` (V279-12, a UTC ISO-8601 string or null);
  `ProfileMenu.signedOut` → `Shell.logout()` → `SessionStore.logout()` (today; V279-12b clears the demo fields there).
- Produces:
  - `demo-time.ts`: `export function timeLeftWords(expiresAtIso: string, nowMs: number): string`.
  - `ProfileMenu.demoExpiresAt = input<string | null>(null)`.

**Behaviour decided here:**

- End demo is the menu's sign-out row, relabelled "End demo" in a demo session (index Handoff): the same button, the
  same `signedOut` output, the same `SessionStore.logout()`. No confirm step: a demo holds nothing to lose, and a new
  one is one click from the entry page.
- The time left sits under End demo as a `.menu-note` line, tied to the button by `aria-describedby`, so a screen
  reader hears "End demo, about 3 hours left". It is computed from `Date.now()` at the click that opens the menu and
  never updates while the menu is open (spec §2.4: nothing counts down on screen).
- `timeLeftWords` rules, on `ms = Date.parse(expiresAtIso) - nowMs`:

| `ms` | Words |
|---|---|
| unparseable ISO | `''` (the line is not drawn) |
| below 60 000 (also zero or negative) | "less than a minute left" |
| rounds to 1..59 whole minutes | "about N minutes left" ("about 1 minute left") |
| rounds to 60 minutes or more | "about N hours left", N = hours rounded, at least 1 ("about 1 hour left") |

- [ ] **Step 1: Write the formatter spec**

Create `frontend/src/app/shell/demo-time.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { timeLeftWords } from './demo-time';

const EXPIRES = '2026-12-21T18:00:00+00:00';
const AT = Date.parse(EXPIRES);
const MIN = 60_000;
const HOUR = 60 * MIN;

describe('timeLeftWords (v279 §2.4)', () => {
  it.each([
    { left: 8 * HOUR, words: 'about 8 hours left' },
    { left: 3 * HOUR, words: 'about 3 hours left' },
    { left: 90 * MIN, words: 'about 2 hours left' },
    { left: 89 * MIN, words: 'about 1 hour left' },
    { left: 61 * MIN, words: 'about 1 hour left' },
    { left: 59 * MIN + 40_000, words: 'about 1 hour left' },
    { left: 59 * MIN, words: 'about 59 minutes left' },
    { left: 25 * MIN, words: 'about 25 minutes left' },
    { left: 10 * MIN, words: 'about 10 minutes left' },
    { left: MIN + 10_000, words: 'about 1 minute left' },
    { left: MIN, words: 'about 1 minute left' },
    { left: 59_999, words: 'less than a minute left' },
    { left: 0, words: 'less than a minute left' },
    { left: -5 * MIN, words: 'less than a minute left' },
  ])('says "$words" with $left ms to go', ({ left, words }) => {
    expect(timeLeftWords(EXPIRES, AT - left)).toBe(words);
  });

  it('reads a Z suffix the same as +00:00', () => {
    expect(timeLeftWords('2026-12-21T18:00:00Z', AT - 3 * HOUR)).toBe('about 3 hours left');
  });

  it('draws nothing for a value it cannot read', () => {
    expect(timeLeftWords('not a date', AT)).toBe('');
    expect(timeLeftWords('', AT)).toBe('');
  });
});
```

- [ ] **Step 2: Add the menu specs**

Append to `frontend/src/app/shell/profile-menu.spec.ts` (the vitest import gains `afterEach` and `vi`):

```ts
describe('ProfileMenu End demo and the time left (v279 §2.4)', () => {
  const EXPIRES = '2026-12-21T18:00:00+00:00';
  let fixture: ComponentFixture<ProfileMenu>;
  let el: HTMLElement;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse(EXPIRES) - 3 * 3_600_000);
  });
  afterEach(() => vi.useRealTimers());

  function render(readOnly: 'viewer' | 'demo' | null, expiresAt: string | null): void {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(ProfileMenu);
    fixture.componentRef.setInput('readOnly', readOnly);
    fixture.componentRef.setInput('demoExpiresAt', expiresAt);
    fixture.detectChanges();
    el = fixture.nativeElement as HTMLElement;
  }

  function openMenu(): void {
    (el.querySelector('.avatar') as HTMLButtonElement).click();
    fixture.detectChanges();
  }
  const lastItem = () => [...el.querySelectorAll<HTMLButtonElement>('[role=menuitem]')].at(-1)!;
  const note = () => el.querySelector('[role=menu] .time-left');

  it('relabels the sign-out row "End demo" and says the time left under it', () => {
    render('demo', EXPIRES);
    openMenu();
    expect(lastItem().textContent!.trim()).toBe('End demo');
    expect(note()!.textContent!.trim()).toBe('about 3 hours left');
    expect(lastItem().getAttribute('aria-describedby')).toBe(note()!.id);
  });

  it('ends the demo through the same signedOut output as Sign out', () => {
    render('demo', EXPIRES);
    const emitted: unknown[] = [];
    fixture.componentInstance.signedOut.subscribe(() => emitted.push(true));
    openMenu();
    lastItem().click();
    fixture.detectChanges();
    expect(emitted).toHaveLength(1);
    expect(el.querySelector('[role=menu]')).toBeNull();
  });

  it('reads the time once, at opening, and does not count down while open', () => {
    render('demo', EXPIRES);
    openMenu();
    vi.setSystemTime(Date.parse(EXPIRES) - 20 * 60_000);
    fixture.detectChanges();
    expect(note()!.textContent!.trim()).toBe('about 3 hours left');
    lastItem().click();                       // closes
    fixture.detectChanges();
    openMenu();
    expect(note()!.textContent!.trim()).toBe('about 20 minutes left');
  });

  it.each([
    { who: 'named viewer', readOnly: 'viewer' as const, expiresAt: null },
    { who: 'admin', readOnly: null, expiresAt: null },
    { who: 'demo without an expiry', readOnly: 'demo' as const, expiresAt: null },
  ])('draws no time line for a $who, and End demo only in a demo', ({ readOnly, expiresAt }) => {
    render(readOnly, expiresAt);
    openMenu();
    expect(lastItem().textContent!.trim()).toBe(readOnly === 'demo' ? 'End demo' : 'Sign out');
    expect(note()).toBeNull();
    expect(lastItem().hasAttribute('aria-describedby')).toBe(false);
  });
});
```

- [ ] **Step 3: Add the shell binding spec**

In `frontend/src/app/shell/shell.spec.ts`, inside `describe('shell read-only marks by width (v279 §2.4)')` (V279-19),
add:

```ts
  it('hands the demo expiry to the menu, which offers End demo with the time left', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-12-21T18:00:00+00:00') - 25 * 60_000);
    try {
      asDemo();
      const el = await mount();
      avatar(el).click();
      TestBed.inject(ApplicationRef).tick();
      const items = [...el.querySelectorAll<HTMLButtonElement>('sb-profile-menu [role=menuitem]')];
      expect(items.at(-1)!.textContent!.trim()).toBe('End demo');
      expect(el.querySelector('sb-profile-menu .time-left')!.textContent!.trim()).toBe('about 25 minutes left');
    } finally {
      vi.useRealTimers();
    }
  });
```

Import `ApplicationRef` from `@angular/core` if the file's import list lacks it.

- [ ] **Step 4: Run the specs to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/demo-time.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Expected: FAIL — `./demo-time` does not resolve, `demoExpiresAt` is not an input of `ProfileMenu`, and the last menu
item still reads "Sign out".

- [ ] **Step 5: Implement the formatter**

Create `frontend/src/app/shell/demo-time.ts`:

```ts
/**
 * A demo session's time left, in words (spec v279 §2.4): "about 3 hours left",
 * "about 25 minutes left", "less than a minute left". Rounded, never a
 * countdown: the profile menu reads it once, when it opens.
 *
 * `expiresAtIso` is the server's `demo_expires_at` (UTC ISO-8601). An
 * unparseable value gives '' and the caller draws no line.
 */
const MINUTE_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;

const plural = (n: number, word: string): string => `about ${n} ${word}${n === 1 ? '' : 's'} left`;

export function timeLeftWords(expiresAtIso: string, nowMs: number): string {
  const at = Date.parse(expiresAtIso);
  if (Number.isNaN(at)) return '';
  const ms = at - nowMs;
  if (ms < MINUTE_MS) return 'less than a minute left';
  const minutes = Math.round(ms / MINUTE_MS);
  if (minutes < 60) return plural(minutes, 'minute');
  return plural(Math.max(1, Math.round(ms / HOUR_MS)), 'hour');
}
```

- [ ] **Step 6: Implement End demo**

In `frontend/src/app/shell/profile-menu.ts`, import the formatter:

```ts
import { timeLeftWords } from './demo-time';
```

Replace the sign-out button at the end of the menu with:

```html
        <button sb-button variant="ghost" type="button" role="menuitem" class="sign-out"
                [attr.aria-describedby]="timeLeft() ? 'sb-demo-time-left' : null" (click)="signOut()">
          <sb-icon name="signout" [size]="20" />
          <span>{{ signOutLabel() }}</span>
        </button>
        @if (timeLeft()) {
          <span class="menu-note time-left" id="sb-demo-time-left">{{ timeLeft() }}</span>
        }
```

In the class, after `lockOnTrigger` (V279-19), add:

```ts
  /** v279 §2.4: the demo's absolute end (UTC ISO-8601), or null outside a demo. */
  readonly demoExpiresAt = input<string | null>(null);

  /** When the menu was last opened: the time left is read then, never ticked. */
  private readonly openedAt = signal(0);

  /** The sign-out row is End demo in a demo session: same output, same logout. */
  protected readonly signOutLabel = computed(() => (this.readOnly() === 'demo' ? 'End demo' : 'Sign out'));

  protected readonly timeLeft = computed(() => {
    const at = this.readOnly() === 'demo' ? this.demoExpiresAt() : null;
    return at ? timeLeftWords(at, this.openedAt()) : '';
  });
```

and in `toggle`, read the clock as the menu opens:

```ts
  protected toggle(event: MouseEvent): void {
    // Stops the document listener below from seeing this same click and
    // closing the menu in the same tick it was opened.
    event.stopPropagation();
    if (!this.open()) this.openedAt.set(Date.now());
    this.open.update((v) => !v);
  }
```

Add one sentence to the class doc comment's read-only paragraph: "In a demo session the sign-out row reads End
demo, with the time left in words under it, read when the menu opens."

Append to `frontend/src/app/shell/profile-menu.component.scss`:

```scss
/* v279 §2.4: the time left under End demo, aligned with the row's label
   (icon 20px + the row's gap), not with the icon. */
.time-left {
  padding: 0 var(--space-6) var(--space-4) calc(var(--space-6) + 20px + var(--space-4));
  max-width: none;
}
```

- [ ] **Step 7: Bind the expiry in the shell**

In `frontend/src/app/shell/shell.html`, add to `<sb-profile-menu …>` after the V279-19 bindings:

```html
                       [demoExpiresAt]="session.demoExpiresAt()"
```

- [ ] **Step 8: Run the specs to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/demo-time.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/profile-menu.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Expected: PASS, 0 failed; the existing `emits signedOut from the menu item` test still finds "Sign out".

Run: `cd frontend && npx eslint src/app/shell`
Expected: no problems.

- [ ] **Step 9: Check the three widths**

In a local demo session (as in V279-19 Step 10), open the profile menu with Playwright at 390×844, 768×1024 and
1440×900: the last row reads End demo with "about 8 hours left" (a fresh demo) under it, the note wraps inside the
menu at 390 without widening it past the viewport, the row is 44px tall at 390 and 768, and End demo signs the visitor out (the page reloads to the entry page, and the old
cookie gets 401). A named viewer and the admin still read Sign out with no note.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/shell/demo-time.ts frontend/src/app/shell/demo-time.spec.ts \
  frontend/src/app/shell/profile-menu.ts frontend/src/app/shell/profile-menu.component.scss \
  frontend/src/app/shell/profile-menu.spec.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): End demo and the time left in words in the profile menu (V279-20)"
```

### Task V279-21: Ten-minute notice: one sticky toast

**Model:** sonnet — a root service with one effect and one timer, on contracts two earlier tasks built; fake-timer specs.

**Files:**
- Create: `frontend/src/app/shell/demo-expiry-notice.ts`, `frontend/src/app/shell/demo-expiry-notice.spec.ts`
- Modify: `frontend/src/app/shell/shell.ts` (constructor), `frontend/src/app/shell/shell.spec.ts` (one start test)

**Interfaces:**
- Consumes: `SessionStore.demoExpiresAt()` (V279-12; V279-12b clears it on `expire()` and `logout()`);
  `ToastService.show(message, kind = 'info', ms?, target?, options?: ToastOptions): number` with
  `options.sticky === true` → `ms: null` (V279-13); `ToastHost.roleOf('info')` is `'status'` (today), so the toast is
  the one polite announcement.
- Produces (`demo-expiry-notice.ts`): `@Injectable({ providedIn: 'root' }) export class DemoExpiryNotice` with
  `start(): void` (idempotent); `export const NOTICE_LEAD_MS = 600_000;`
  `export const DEMO_ENDING_MESSAGE = 'Your demo ends in 10 minutes. You can start a new one from the start page.';`
  `export const NOTICE_GRACE_MS = 60_000;`

**Behaviour decided here (spec §2.4):**

- One timer per demo expiry, armed by an effect over `demoExpiresAt()`, firing at `expiry − NOTICE_LEAD_MS`. When it
  fires the service shows `DEMO_ENDING_MESSAGE` as an `info` toast with `sticky: true`: it stays until dismissed and
  nothing counts down.
- **Once per expiry:** the service remembers the expiry it noticed; the same value never raises a second toast, a new
  demo (a new expiry) arms a new timer. A cleared expiry (`null`, after `expire()` or `logout()`) cancels the timer.
- **The message stays true:** "ends in 10 minutes" is only said while at least `NOTICE_LEAD_MS − NOTICE_GRACE_MS`
  (nine minutes) remain. A tab opened, reloaded or woken from sleep later than that shows no toast (the demo then
  ends by v279's ordinary expiry path). This is the plan's call; the spec fixes the words, not a late-tab rule.
- No toast past expiry, for an unparseable value, or for a delay beyond `setTimeout`'s 2^31−1 ms ceiling.

- [ ] **Step 1: Write the service spec**

Create `frontend/src/app/shell/demo-expiry-notice.spec.ts`:

```ts
import { ApplicationRef, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SessionStore } from '../stores/session.store';
import { DEMO_ENDING_MESSAGE, DemoExpiryNotice, NOTICE_GRACE_MS, NOTICE_LEAD_MS } from './demo-expiry-notice';
import { ToastService } from './toast.service';

const EXPIRES = '2026-12-21T18:00:00+00:00';
const AT = Date.parse(EXPIRES);
const MIN = 60_000;

describe('DemoExpiryNotice (v279 §2.4)', () => {
  let expiresAt: WritableSignal<string | null>;
  let toasts: ToastService;

  beforeEach(() => {
    vi.useFakeTimers();
    expiresAt = signal<string | null>(null);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: SessionStore, useValue: { demoExpiresAt: expiresAt } }],
    });
    toasts = TestBed.inject(ToastService);
  });
  afterEach(() => vi.useRealTimers());

  const tick = () => TestBed.inject(ApplicationRef).tick();
  const notices = () => toasts.toasts().filter((t) => t.message === DEMO_ENDING_MESSAGE);

  function startAt(nowMs: number, expiry: string | null = EXPIRES): void {
    vi.setSystemTime(nowMs);
    expiresAt.set(expiry);
    TestBed.inject(DemoExpiryNotice).start();
    tick();
  }

  it('says the spec sentence and leads by ten minutes', () => {
    expect(DEMO_ENDING_MESSAGE).toBe('Your demo ends in 10 minutes. You can start a new one from the start page.');
    expect(NOTICE_LEAD_MS).toBe(10 * MIN);
    expect(NOTICE_GRACE_MS).toBe(MIN);
  });

  it('shows one sticky info toast exactly ten minutes before the end', () => {
    startAt(AT - 30 * MIN);
    vi.advanceTimersByTime(20 * MIN - 1);
    expect(notices()).toHaveLength(0);
    vi.advanceTimersByTime(1);
    expect(notices()).toHaveLength(1);
    expect(notices()[0]).toMatchObject({ kind: 'info', ms: null, target: null });
  });

  it('stays until dismissed: nothing times it out', () => {
    startAt(AT - 11 * MIN);
    vi.advanceTimersByTime(MIN);
    vi.advanceTimersByTime(60 * MIN);
    expect(notices()).toHaveLength(1);
    toasts.dismiss(notices()[0].id);
    expect(notices()).toHaveLength(0);
  });

  it('never shows twice for the same expiry, even after a dismissal or a re-read', () => {
    startAt(AT - 11 * MIN);
    vi.advanceTimersByTime(MIN);
    toasts.dismiss(notices()[0].id);
    expiresAt.set(null);
    tick();
    expiresAt.set(EXPIRES);
    tick();
    vi.advanceTimersByTime(5 * MIN);
    expect(notices()).toHaveLength(0);
  });

  it('arms again for a new demo with a new expiry', () => {
    startAt(AT - 11 * MIN);
    vi.advanceTimersByTime(MIN);
    const next = new Date(AT + 8 * 60 * MIN).toISOString();
    expiresAt.set(next);
    tick();
    vi.advanceTimersByTime(8 * 60 * MIN);
    expect(notices()).toHaveLength(2);
  });

  it('cancels the timer when the session ends first', () => {
    startAt(AT - 30 * MIN);
    expiresAt.set(null);
    tick();
    vi.advanceTimersByTime(30 * MIN);
    expect(notices()).toHaveLength(0);
  });

  it('shows at once in a tab opened nine and a half minutes before the end', () => {
    startAt(AT - 9.5 * MIN);
    vi.advanceTimersByTime(0);
    expect(notices()).toHaveLength(1);
  });

  it('stays silent in a tab opened later than that: "10 minutes" would be false', () => {
    startAt(AT - 8 * MIN);
    vi.advanceTimersByTime(8 * MIN);
    expect(notices()).toHaveLength(0);
  });

  it('stays silent when the timer fires late, after the laptop slept', () => {
    startAt(AT - 30 * MIN);
    vi.setSystemTime(AT - 5 * MIN);          // the clock jumped while timers were frozen
    vi.advanceTimersByTime(20 * MIN);
    expect(notices()).toHaveLength(0);
  });

  it.each([
    { what: 'no demo', expiry: null },
    { what: 'an expiry already past', expiry: new Date(AT - MIN).toISOString() },
    { what: 'an unreadable expiry', expiry: 'not a date' },
    { what: 'an expiry past the timer ceiling', expiry: new Date(AT + 30 * 24 * 60 * MIN).toISOString() },
  ])('arms nothing for $what', ({ expiry }) => {
    startAt(AT - 30 * MIN, expiry);
    vi.advanceTimersByTime(60 * MIN);
    expect(notices()).toHaveLength(0);
  });

  it('is idempotent: a second start() arms no second timer', () => {
    startAt(AT - 11 * MIN);
    TestBed.inject(DemoExpiryNotice).start();
    tick();
    vi.advanceTimersByTime(MIN);
    expect(notices()).toHaveLength(1);
  });
});
```

- [ ] **Step 2: Add the shell start spec**

In `frontend/src/app/shell/shell.spec.ts`, inside `describe('shell voice notifications (v227)')`, after its test, add:

```ts
  it('starts the demo expiry notice once, when the shell is created (v279)', () => {
    const start = vi.fn();
    TestBed.configureTestingModule({
      providers: [...shellProviders(), { provide: DemoExpiryNotice, useValue: { start } }],
    });
    createShell().detectChanges();
    expect(start).toHaveBeenCalledTimes(1);
  });
```

with `import { DemoExpiryNotice } from './demo-expiry-notice';` beside the other `./` imports.

- [ ] **Step 3: Run the specs to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/demo-expiry-notice.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Expected: FAIL — `./demo-expiry-notice` does not resolve.

- [ ] **Step 4: Implement the service**

Create `frontend/src/app/shell/demo-expiry-notice.ts`:

```ts
import { Injectable, Injector, effect, inject } from '@angular/core';

import { SessionStore } from '../stores/session.store';
import { ToastService } from './toast.service';

/** How long before a demo's end the notice shows (spec v279 §2.4). */
export const NOTICE_LEAD_MS = 600_000;
/** The notice, verbatim from the spec. */
export const DEMO_ENDING_MESSAGE = 'Your demo ends in 10 minutes. You can start a new one from the start page.';
/** How late the notice may still show and its "10 minutes" stay true. */
export const NOTICE_GRACE_MS = 60_000;
/** `setTimeout`'s ceiling: a longer delay fires at once. */
const MAX_TIMER_MS = 2_147_483_647;

/**
 * The ten-minute notice of a demo session (spec v279 §2.4): one toast that
 * stays until dismissed, ten minutes before the demo's absolute end. The
 * toast is `info`, so `ToastHost` gives it `role="status"`: it is the one
 * polite announcement, and nothing on screen counts down.
 *
 * One timer per expiry, armed by an effect over `SessionStore.demoExpiresAt`;
 * a cleared expiry (the session ended or signed out) cancels it, and an expiry
 * already noticed never raises a second toast. A tab that reaches the notice
 * point more than `NOTICE_GRACE_MS` late (opened late, or woken from sleep)
 * says nothing, since "10 minutes" would no longer be true.
 */
@Injectable({ providedIn: 'root' })
export class DemoExpiryNotice {
  private readonly session = inject(SessionStore);
  private readonly toasts = inject(ToastService);
  private readonly injector = inject(Injector);
  private started = false;
  private noticed: string | null = null;

  /** Called once by the shell; later calls do nothing. */
  start(): void {
    if (this.started) return;
    this.started = true;
    effect((onCleanup) => {
      const expiresAt = this.session.demoExpiresAt();
      const wait = expiresAt ? this.delayFor(expiresAt) : null;
      if (expiresAt === null || wait === null) return;
      const timer = setTimeout(() => this.raise(expiresAt), wait);
      onCleanup(() => clearTimeout(timer));
    }, { injector: this.injector });
  }

  /** Milliseconds until the notice point, or null when nothing should be armed. */
  private delayFor(expiresAt: string): number | null {
    const at = Date.parse(expiresAt);
    if (expiresAt === this.noticed || Number.isNaN(at) || at <= Date.now()) return null;
    const wait = Math.max(0, at - NOTICE_LEAD_MS - Date.now());
    return wait > MAX_TIMER_MS ? null : wait;
  }

  private raise(expiresAt: string): void {
    const left = Date.parse(expiresAt) - Date.now();
    if (left < NOTICE_LEAD_MS - NOTICE_GRACE_MS) return;
    this.noticed = expiresAt;
    this.toasts.show(DEMO_ENDING_MESSAGE, 'info', undefined, undefined, { sticky: true });
  }
}
```

- [ ] **Step 5: Start it from the shell**

In `frontend/src/app/shell/shell.ts`, import `DemoExpiryNotice` from `./demo-expiry-notice`, and at the end of the
constructor, after `inject(AttentionToasts).start();`, add:

```ts
    // v279 §2.4: a demo session's ten-minute notice, one sticky toast. Root
    // service; start() is idempotent and arms nothing outside a demo.
    inject(DemoExpiryNotice).start();
```

- [ ] **Step 6: Run the specs to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/demo-expiry-notice.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast.service.spec.ts`
Expected: PASS, 0 failed.

Run: `cd frontend && npx eslint src/app/shell`
Expected: no problems.

- [ ] **Step 7: Check the three widths**

In a local demo session, drive the browser clock with Playwright's clock API, never the code: `await
page.clock.install()` before opening the entry page, start a demo, then `await page.clock.fastForward('07:50:00')`
(the server's own clock is untouched, so the session stays valid). At 390×844, 768×1024 and 1440×900: one toast reads
the sentence in full (wrapped, never truncated, at 390), it is still there after `fastForward('05:00')`, its close
control is a 44px target at 390 and 768, the toast carries `role="status"` (one polite message), and after dismissing
it a further `fastForward('04:00')` brings no second toast.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/shell/demo-expiry-notice.ts frontend/src/app/shell/demo-expiry-notice.spec.ts \
  frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): one sticky toast ten minutes before a demo ends (V279-21)"
```


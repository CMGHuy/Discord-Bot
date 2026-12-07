# v267 — 23h plan lifecycle, part 9b: frontend, Risk page (V267-31, V267-31b)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed. Part 9 ([`_9-frontend.md`](2026-12-04-v267-23h-plan-lifecycle_9-frontend.md))
ran past 1500 lines, so its last ledger row, V267-31, lives here, split in
two by the 20 KB task cap: V267-31 types the risk payload's v267 keys and
gives `RiskStore` the brake command; V267-31b draws the Risk page's
"Resting orders" panel (spec § 3, Handoff 2 and 11).

The shared rules of part 9's header apply here unchanged: frontend commands
run in `frontend/` (`npx ng test --watch=false --include <spec>`); every new
model field is optional; `grep -P` for byte 0x08 before each commit; the
layout audit at 390, 768 and 1440 against a local build with `static/app`
refreshed (`/replicate-prod-db`, `cd frontend && npm run build`, copy the build
over `static/app`, `python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`,
then `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`), at
most 4 clipped screenshots per task.

# Phase: Frontend, Risk page

### Task V267-31: Risk page: resting heat and brake clear — payload and store

**Model:** sonnet — three optional payload fields and one guarded command on the killswitch's existing store pattern; nothing is computed client-side.

Spec § 3: the admin risk view "shows the same heat the issuer enforces,
resting plans included", and Handoff 2: the admin clears the extended-hours
brake. V267-19 serves both on `GET /api/v1/risk` as **top-level** keys
(Handoff 11): `resting_heat` and `issue_heat` (percent of balance, the
issuer's own count; `null` when unreadable) and `ext_brake` (`{on, reason,
at, streak, entries}`, `on` null when the row is unreadable), and clears the
brake with `POST /api/v1/risk/ext-brake` body exactly `{"on": false}` →
`{"ext_brake": {...}}` (admin only; 400 for any other body, 503 on a write
failure).

This task types the three keys, adds the client call and gives `RiskStore`
the issuer's heat, the brake and a `clearExtBrake` command with its own lock
and held error (the killswitch toggle's pattern). A failed refresh or a failed
clear turns the brake to unknown, never to clear. V267-31b draws the panel.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (new `ExtBrake`, `ExtBrakeResult` after `Killswitch` :1694-1700; `Risk` :1788-1810 gains three optional keys)
- Modify: `frontend/src/app/api/api-client.ts` (new `clearExtBrake()` after `setKillswitch` :526-531)
- Modify: `frontend/src/app/stores/risk.store.ts` (`RiskSlice` :30-51, initial state ~:106, computed ~:202, `resolve` :250-261, new `clearExtBrake`, `dismissBrakeError`)
- Test: `frontend/src/app/stores/risk.store.spec.ts`

**Interfaces:**
- Consumes: V267-19 risk payload top-level `resting_heat: float | None`, `issue_heat: float | None`, `ext_brake: {on: bool | None, reason: str | None, at: str | None, streak: int | None, entries: str}`; `POST /api/v1/risk/ext-brake` body `{"on": false}` → `200 {"ext_brake": {...}}`, else `400 invalid` / `403 forbidden` / `503 unavailable`.
- Produces (V267-31b reads them):
  - models `ExtBrake { on: boolean | null; reason: string | null; at: string | null; streak: number | null; entries: string }`, `ExtBrakeResult { ext_brake: ExtBrake }`; `Risk.resting_heat?`, `Risk.issue_heat?`, `Risk.ext_brake?`.
  - `ApiClient.clearExtBrake(): Observable<ExtBrakeResult>`.
  - `RiskStore`: `restingHeatPct()`, `issueHeatPct()`, `extBrake()`, `clearingBrake()`, `brakeError()`, `clearExtBrake(): void`, `dismissBrakeError(): void`.

- [ ] **Step 1: Write the failing store tests**

In `frontend/src/app/stores/risk.store.spec.ts`, inside `describe('RiskStore', …)`:

```typescript
  /* -- v267: resting heat and the extended-hours brake ------------------- */

  const BRAKE_ON = { on: true, reason: '4 consecutive outside-regular stop-outs', at: '2026-12-08T07:14:00Z', streak: 4, entries: 'on' };
  const BRAKE_CLEAR = { on: false, reason: null, at: null, streak: 0, entries: 'on' };

  it('reads the issuer heat and the brake from the payload (v267)', () => {
    tick();
    respond({ resting_heat: 1.25, issue_heat: 4.25, ext_brake: BRAKE_ON });
    expect([store.restingHeatPct(), store.issueHeatPct()]).toEqual([1.25, 4.25]);
    expect(store.extBrake()?.on).toBe(true);
  });

  it('reads an older server without the keys as no figure, not zero (v267)', () => {
    tick();
    respond();
    expect([store.restingHeatPct(), store.issueHeatPct(), store.extBrake()]).toEqual([null, null, null]);
  });

  it('clears the brake with exactly {on: false} and shows the answer at once (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    const request = backend.expectOne('/api/v1/risk/ext-brake');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({ on: false });
    expect(store.clearingBrake()).toBe(true);
    request.flush({ ext_brake: BRAKE_CLEAR });
    expect([store.clearingBrake(), store.extBrake()?.on, store.brakeError()]).toEqual([false, false, null]);
    expect(store.data()?.ext_brake?.on).toBe(false);
  });

  it('says so when the answer still reads engaged or unknown (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    backend.expectOne('/api/v1/risk/ext-brake').flush({ ext_brake: { ...BRAKE_ON, on: null } });
    expect(store.brakeError()).toBe('Clear sent; the brake still reads engaged or unknown. Verify before relying on it.');
  });

  it('turns a failed clear into an unknown brake and holds the error (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    backend.expectOne('/api/v1/risk/ext-brake').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.extBrake()?.on).toBeNull();
    expect(store.brakeError()).toBe('Could not clear the extended-hours brake. Its current state is unknown.');
    store.dismissBrakeError();
    expect(store.brakeError()).toBeNull();
  });

  it('reads the brake as unknown, never as clear, once a refresh fails (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_CLEAR });
    store.load();
    backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.extBrake()?.on).toBeNull();
  });
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/risk.store.spec.ts`
Expected: FAIL — `Property 'clearExtBrake' does not exist`, `'resting_heat' does not exist in type 'Partial<Risk>'`.

- [ ] **Step 3: Model and client**

`frontend/src/app/api/models.ts`, after `Killswitch`:

```typescript
/** v267 Handoff 2: the extended-hours brake (killswitch row `ext_brake`) with
 *  the `EXT_ENTRIES` switch beside it. `on` null = unreadable (the bot then
 *  treats extended-hours entries as off). */
export interface ExtBrake { on: boolean | null; reason: string | null; at: string | null; streak: number | null; entries: string }
export interface ExtBrakeResult { ext_brake: ExtBrake }
```

In `Risk`, after `killswitch: Killswitch;`:

```typescript
  /** v267 (V267-19): the issuer's heat, resting plans included, % of balance.
   *  Optional: specs build full `Risk` literals and an older server omits them. */
  resting_heat?: number | null;
  issue_heat?: number | null;
  ext_brake?: ExtBrake;
```

`frontend/src/app/api/api-client.ts`, after `setKillswitch` (import `ExtBrakeResult`):

```typescript
  /** v267: clear the extended-hours brake. The route accepts exactly
   *  `{on: false}`: only the bot trips the brake. */
  clearExtBrake(): Observable<ExtBrakeResult> {
    return this.http.post<ExtBrakeResult>(`${this.base}/risk/ext-brake`, { on: false });
  }
```

- [ ] **Step 4: Store** (`frontend/src/app/stores/risk.store.ts`, import `ExtBrake`)

- `RiskSlice` gains `brake: ExtBrake | null;` `clearingBrake: boolean;` `brakeError: string | null;` (doc: the brake clear is a command like the killswitch toggle: its own lock and its own held error); initial state `brake: null, clearingBrake: false, brakeError: null`.
- above the store: `const unknownBrake = (b: ExtBrake | null): ExtBrake | null => (b === null ? null : { ...b, on: null, reason: null, at: null, streak: null });`
- first `withComputed(({ data, control, brake }) => ({ … }))` gains
  `restingHeatPct: computed(() => data()?.resting_heat ?? null),`
  `issueHeatPct: computed(() => data()?.issue_heat ?? null),`
  `extBrake: computed<ExtBrake | null>(() => brake()),`
- `resolve`: `next` patches `brake: data.ext_brake ?? null` beside `control`; `error` patches `brake: unknownBrake(store.brake())` beside `control`.
- methods, after `dismissCommandError`:

```typescript
      clearExtBrake(): void {
        patchState(store, { clearingBrake: true, brakeError: null });
        api.clearExtBrake().subscribe({
          next: ({ ext_brake }) => {
            const data = store.data();
            patchState(store, {
              clearingBrake: false, brake: ext_brake,
              brakeError: ext_brake.on === false
                ? null : 'Clear sent; the brake still reads engaged or unknown. Verify before relying on it.',
              data: data ? { ...data, ext_brake } : data,
            });
          },
          error: (error: ApiError) => patchState(store, {
            clearingBrake: false, brake: unknownBrake(store.brake()),
            brakeError: error.code === 'unavailable'
              ? 'Could not clear the extended-hours brake. Its current state is unknown.' : error.message,
          }),
        });
      },
      dismissBrakeError(): void { patchState(store, { brakeError: null }); },
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/risk.store.spec.ts --include src/app/workspaces/risk/risk.spec.ts`
Expected: all pass, `0 failed` (the page reads no new member yet; its specs build `Risk` without the optional keys).
Run: `cd frontend && npx tsc -p tsconfig.app.json --noEmit`
Expected: no errors.

- [ ] **Step 6: Byte check and commit**

Run: `grep -P "\x08" frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/risk.store.ts frontend/src/app/stores/risk.store.spec.ts`
Expected: no output. No layout audit here: nothing new renders (V267-31b runs it).

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/risk.store.ts frontend/src/app/stores/risk.store.spec.ts
git commit -m "feat(v267): risk store reads issuer heat and the extended-hours brake, and clears it (V267-31)"
```

### Task V267-31b: Risk page: the Resting orders panel and the brake clear

**Model:** sonnet — one new panel and a second hold-to-confirm dialog on the killswitch's existing page pattern, over V267-31's store members.

Spec § 3 and Handoff 2, the screen half: V267-31 gave `RiskStore` the
issuer's heat (`issueHeatPct`, `restingHeatPct`), the brake (`extBrake`) and
`clearExtBrake`. This task draws them.

A new secondary panel **"Resting orders"**, directly after Killswitch, carries
both, outside the Portfolio heat `sb-async` on purpose: that block hides behind
"No open risk" when no position is open, which is exactly when resting plans
can be all the heat there is.
- `Heat at issue (open + resting plans)`: `<issue_heat> · <resting_heat> of it
  from resting plans` (`riskPct`); at or over the heat cap, a warn line "At or
  over the cap: new plans are rejected until heat falls." A server without the
  keys reads `—`.
- The brake: state `Clear` / `BRAKE ENGAGED` (warn colour, not the
  killswitch's red) / `Unavailable`; a sentence on what new plans do
  (`entries` off by setting, the brake engaged, unreadable — the bot fails
  closed, V267-4 — or 23h allowed); the trip time, streak and reason when
  engaged.
- Admin only, and only while engaged: **Clear brake**, through its own
  `sb-confirm-dialog` with `[requireHold]="true"` (clearing puts overnight
  risk back on, as a killswitch release does). A failed clear is held in the
  panel (`role="alert"`) until dismissed. No "engage" control: only the bot
  trips the brake; `EXT_ENTRIES=off` in Settings stops extended-hours entries
  by hand.

The killswitch header button, its dialog and `KillswitchChip` stay as they
are. Three widths: the panel reuses the page's existing line and killswitch
classes (`.gap-risk`, `.kill`, `.kill-value`, `.kill-explain`,
`.kill-detail`, `.kill-actions`, `.command-error`, `.warn`), so it stacks on a
phone (`.kill` column rule) and sits in the secondary grid on tablet and
desktop; the button keeps `sb-hit` (touch target). No SCSS change.

**Files:**
- Modify: `frontend/src/app/workspaces/risk/risk.ts` (new panel after the Killswitch panel :440-463, second dialog after :628-638, helpers, class members)
- Test: `frontend/src/app/workspaces/risk/risk.spec.ts`

**Interfaces:**
- Consumes: V267-31 `ExtBrake`, `Risk.resting_heat?` / `issue_heat?` / `ext_brake?`; `RiskStore.restingHeatPct()`, `issueHeatPct()`, `extBrake()`, `clearingBrake()`, `brakeError()`, `clearExtBrake()`, `dismissBrakeError()`; existing `heatCapPct()`.
- Produces: `risk.ts` exports `issueHeatNote(issue, resting): string`, `brakeStateText(b: ExtBrake | null): string`, `extEntriesNote(b: ExtBrake | null): string`, `brakeDetailText(b: ExtBrake | null): string | null`; panel `sb-panel[heading="Resting orders"]`.

- [ ] **Step 1: Write the failing page tests**

In `frontend/src/app/workspaces/risk/risk.spec.ts`, inside `describe('Risk on sb-page (v195 Phase 4)', …)`: change the secondary list of `'puts Portfolio heat in the primary slot …'` to `['Killswitch', 'Resting orders', 'Risk metrics', ...BREAKDOWN]`, and add:

```typescript
  const BRAKE_ON = { on: true, reason: '4 consecutive outside-regular stop-outs', at: '2026-12-08T07:14:00Z', streak: 4, entries: 'on' };
  const resting = (el: HTMLElement) => el.querySelector<HTMLElement>('sb-panel[heading="Resting orders"]')!;
  const clearButton = (el: HTMLElement) => resting(el).querySelector<HTMLButtonElement>('button[data-action="ext-brake"]');

  it('shows the heat the issuer counts, resting plans included (v267)', async () => {
    const el = (await renderPage({ resting_heat: 1.25, issue_heat: 4.25 } as Partial<RiskData>)).nativeElement as HTMLElement;
    const line = resting(el).querySelector('[data-testid="issue-heat"]')!;
    expect(line.textContent).toContain('Heat at issue (open + resting plans)');
    expect(line.textContent).toContain('4.25% · 1.25% of it from resting plans');
    expect(resting(el).querySelector('.issue-over')).toBeNull();
  });

  it('warns at the cap that new plans are rejected (v267)', async () => {
    const el = (await renderPage({ resting_heat: 18, issue_heat: 21 } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(resting(el).querySelector('.issue-over')?.textContent).toContain('new plans are rejected until heat falls');
  });

  it('shows the panel with no open position too, outside the No open risk state (v267)', async () => {
    const el = (await renderPage({ positions: [], resting_heat: 2, issue_heat: 2 } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(el.textContent).toContain('No open risk');
    expect(resting(el).querySelector('[data-testid="issue-heat"]')?.textContent).toContain('2.00%');
  });

  it('reads an older server as unavailable, never as clear (v267)', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    expect(resting(el).querySelector('[data-testid="issue-heat"]')?.textContent).toContain('—');
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('Unavailable');
    expect(clearButton(el)).toBeNull();
  });

  it('offers Clear brake to the admin only while engaged, through a hold-to-confirm dialog (v267)', async () => {
    const fixture = await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>);
    const el = fixture.nativeElement as HTMLElement;
    const backend = TestBed.inject(HttpTestingController);
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('BRAKE ENGAGED');
    expect(resting(el).textContent).toContain('4 outside-regular stop-outs in a row');
    clearButton(el)!.click();
    fixture.detectChanges();
    backend.expectNone('/api/v1/risk/ext-brake');
    confirmTwoStep(el, fixture);
    const request = backend.expectOne('/api/v1/risk/ext-brake');
    expect(request.request.body).toEqual({ on: false });
    request.flush({ ext_brake: { ...BRAKE_ON, on: false, reason: null, at: null, streak: 0 } });
    await fixture.whenStable(); fixture.detectChanges();
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('Clear');
    expect(clearButton(el)).toBeNull();
  });

  it('shows no Clear brake to a viewer (v267)', async () => {
    role = 'viewer';
    const el = (await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(clearButton(el)).toBeNull();
    expect(resting(el).textContent).toContain('BRAKE ENGAGED');
  });

  it('holds a failed clear in the panel (v267)', async () => {
    const fixture = await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>);
    const el = fixture.nativeElement as HTMLElement;
    clearButton(el)!.click();
    fixture.detectChanges();
    confirmTwoStep(el, fixture);
    TestBed.inject(HttpTestingController).expectOne('/api/v1/risk/ext-brake').flush(DOWN, UNAVAILABLE);
    fixture.detectChanges();
    expect(resting(el).querySelector('[role="alert"]')?.textContent).toContain('Could not clear the extended-hours brake');
  });
```

and, at file level, a helper block (import `brakeStateText`, `extEntriesNote`, `brakeDetailText`, `issueHeatNote` from `./risk`):

```typescript
describe('Resting orders helpers (v267)', () => {
  const brake = (over = {}) => ({ on: false, reason: null, at: null, streak: 0, entries: 'on', ...over });

  it('names the brake state, unreadable included', () => {
    expect([brakeStateText(null), brakeStateText(brake({ on: null })), brakeStateText(brake({ on: true })),
      brakeStateText(brake())]).toEqual(['Unavailable', 'Unavailable', 'BRAKE ENGAGED', 'Clear']);
  });

  it('says what new plans do in each state', () => {
    expect(extEntriesNote(brake({ entries: 'off', on: true }))).toContain('off by setting (EXT_ENTRIES)');
    expect(extEntriesNote(brake({ on: true }))).toContain('The brake stopped extended-hours entries');
    expect(extEntriesNote(brake({ on: null }))).toContain('the bot treats it as engaged');
    expect(extEntriesNote(brake())).toContain('New plans may rest in every live session (23h)');
    expect(extEntriesNote(null)).toContain('unavailable from this server');
  });

  it('details a trip, and a running streak while clear', () => {
    expect(brakeDetailText(brake({ on: true, streak: 4, reason: 'four in a row', at: null })))
      .toBe('4 outside-regular stop-outs in a row · Reason: four in a row');
    expect(brakeDetailText(brake({ streak: 1 }))).toBe('1 outside-regular stop-out in a row so far');
    expect(brakeDetailText(brake())).toBeNull();
  });

  it('prints issue heat with its resting share, and a dash for no figure', () => {
    expect(issueHeatNote(4.25, 1.25)).toBe('4.25% · 1.25% of it from resting plans');
    expect(issueHeatNote(null, 1.25)).toBe('— · 1.25% from resting plans');
    expect(issueHeatNote(undefined, undefined)).toBe('—');
  });
});
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/risk/risk.spec.ts`
Expected: FAIL — `has no exported member 'brakeStateText'` (and the other helpers); once they exist, the panel tests find no `sb-panel[heading="Resting orders"]`.

- [ ] **Step 3: Page** (`frontend/src/app/workspaces/risk/risk.ts`, import `ExtBrake` from `../../api/models`)

Module-level helpers, above the component:

```typescript
/** v267: the issuer's heat line; a missing figure prints as a dash, never 0. */
export function issueHeatNote(issue: number | null | undefined, resting: number | null | undefined): string {
  if (issue === null || issue === undefined) {
    return resting === null || resting === undefined ? ABSENT : `${ABSENT} · ${riskPct(resting)} from resting plans`;
  }
  return `${riskPct(issue)} · ${riskPct(resting ?? null)} of it from resting plans`;
}

export function brakeStateText(b: ExtBrake | null): string {
  if (b === null || b.on === null) return 'Unavailable';
  return b.on ? 'BRAKE ENGAGED' : 'Clear';
}

export function extEntriesNote(b: ExtBrake | null): string {
  if (b === null) return 'Extended-hours entry state is unavailable from this server.';
  if (b.entries !== 'on') return 'Extended-hours entries are off by setting (EXT_ENTRIES): new plans are regular hours only.';
  if (b.on === null) return 'The brake state is unavailable; the bot treats it as engaged, so new plans are regular hours only.';
  if (b.on) return 'The brake stopped extended-hours entries: new plans are regular hours only. Plans already resting keep the order line they were issued with.';
  return 'New plans may rest in every live session (23h). Open stops rest 23h either way.';
}

export function brakeDetailText(b: ExtBrake | null): string | null {
  if (b === null) return null;
  const streak = b.streak ?? 0;
  const run = `${streak} outside-regular stop-out${streak === 1 ? '' : 's'} in a row`;
  if (b.on === true) {
    return [b.at ? `Tripped ${dateTime(b.at)}` : null, b.streak !== null ? run : null,
      b.reason ? `Reason: ${b.reason}` : null].filter(Boolean).join(' · ') || null;
  }
  return b.on === false && streak > 0 ? `${run} so far` : null;
}
```

Template, after the Killswitch panel's `</sb-panel>`:

```html
    <!-- v267 spec § 3: the heat the issuer enforces, resting plans included,
         and the extended-hours brake. Outside the heat sb-async on purpose:
         with no open position resting plans can be all the heat there is. -->
    <sb-panel page-secondary heading="Resting orders">
      <p class="gap-risk" data-testid="issue-heat">
        <span class="gap-risk-label">Heat at issue (open + resting plans)</span>
        <span class="num">{{ issueNote() }}</span>
      </p>
      @if (issueOverCap()) {
        <p class="heat-note warn issue-over">At or over the cap: new plans are rejected until heat falls.</p>
      }
      <div class="kill">
        <div class="kill-state">
          <span class="kill-value" data-testid="ext-brake-state" role="status" [class.warn]="store.extBrake()?.on === true">
            {{ brakeState() }}
          </span>
          <p class="kill-explain">{{ entriesNote() }}</p>
          @if (brakeDetail(); as detail) { <p class="kill-detail">{{ detail }}</p> }
        </div>
        @if (store.extBrake()?.on === true) {
          <div *sbIfAdmin class="kill-actions">
            <button sb-button data-action="ext-brake" variant="secondary" type="button" class="sb-hit"
              [loading]="store.clearingBrake()" [disabled]="store.clearingBrake()" (click)="askingBrake.set(true)">
              Clear brake
            </button>
          </div>
        }
      </div>
      @if (store.brakeError(); as message) {
        <p class="command-error" role="alert">
          {{ message }}
          <button sb-button variant="ghost" type="button" (click)="store.dismissBrakeError()">Dismiss</button>
        </p>
      }
    </sb-panel>
```

After the killswitch `<sb-confirm-dialog … />`:

```html
    <sb-confirm-dialog
      [open]="askingBrake()"
      title="Clear the extended-hours brake"
      [requireHold]="true"
      [consequence]="brakeConsequence"
      confirmLabel="Clear brake"
      [working]="store.clearingBrake()"
      dangerVariant="danger"
      (confirmed)="confirmBrake()"
      (cancelled)="askingBrake.set(false)"
    />
```

Class members (beside `killswitchDetail`):

```typescript
  protected readonly askingBrake = signal(false);
  protected readonly issueNote = computed(() => issueHeatNote(this.store.issueHeatPct(), this.store.restingHeatPct()));
  protected readonly issueOverCap = computed(() => {
    const issue = this.store.issueHeatPct();
    const cap = this.store.heatCapPct();
    return issue !== null && cap !== null && issue >= cap;
  });
  protected readonly brakeState = computed(() => brakeStateText(this.store.extBrake()));
  protected readonly entriesNote = computed(() => extEntriesNote(this.store.extBrake()));
  protected readonly brakeDetail = computed(() => brakeDetailText(this.store.extBrake()));
  protected readonly brakeConsequence = 'Clear the brake so plans issued from now on may rest in extended hours again. '
    + 'Plans already resting keep their order line. The bot trips it again after EXT_LOSS_STREAK outside-regular stop-outs in a row.';

  protected confirmBrake(): void {
    this.store.clearExtBrake();
    this.askingBrake.set(false);
  }
```

(`signal` joins the `@angular/core` import if absent; `ABSENT`, `riskPct`, `dateTime` are already imported here.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/risk/risk.spec.ts --include src/app/stores/risk.store.spec.ts --include src/app/shell/killswitch-chip.spec.ts`
Expected: all pass, `0 failed` (the killswitch dialog stays the first `sb-confirm-dialog`, so the existing dialog tests read the same element; the confirm-dialog census finds `[requireHold]` on both).

- [ ] **Step 5: Byte check and the three widths**

Run: `grep -P "\x08" frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.spec.ts`
Expected: no output.

Run the layout audit (part header): `node frontend/scripts/layout-audit.mjs --base http://localhost:1234`
Expected: exit 0 at 390, 768 and 1440 (`/risk` is in `ROUTES`). Two clipped shots:
`node frontend/scripts/browse.mjs shots --path /risk --widths 390,1440 --clip "sb-panel[heading='Resting orders']"`
Expected: the heat line wraps inside the panel at 390 and the state stacks above its text; at 1440 the panel sits in the secondary grid after Killswitch. The replica's brake row is absent, so the state reads Clear and no button shows (the engaged layout is pinned by the page tests).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.spec.ts
git commit -m "feat(v267): risk page shows heat with resting plans; admin clears the extended-hours brake (V267-31b)"
```


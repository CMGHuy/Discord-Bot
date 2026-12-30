import { fixed as formatFixed } from '../../ui/format';
import {
  ChangeDetectionStrategy,
  Component,
  TemplateRef,
  computed,
  effect,
  inject,
  linkedSignal,
  untracked,
  viewChild,
} from '@angular/core';
import { tablePerPage } from '../../ui/table-per-page';
import { Router } from '@angular/router';

import { LedgerRow, StrategyRow } from '../../api/models';
import { LedgerFilters, ResearchStore, filtersToParams } from '../../stores/research.store';
import { Async, asyncInputs } from '../../ui/async';
import { Button } from '../../ui/button';
import { Chip, ChipTone } from '../../ui/chip';
import { DataTable } from '../../ui/data-table/data-table';
import { ColumnDef, EmptyState, RowContext } from '../../ui/data-table/data-table.types';
import { TextInput } from '../../ui/form-controls';
import { Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { SegmentOption, Segmented } from '../../ui/segmented';
import { SelectionModel } from '../../ui/selection';
import { SplitDetail, SplitHost } from '../../ui/split-host';
import { Toolbar, ToolbarControl } from '../../ui/toolbar';

export const DISCLAIMER = 'Historical measurement on paper trades; not a forecast or advice.';

const HYPOTHESIS_MAX = 90;

/** A verdict's colour says how the measurement came out, never whether to
 *  act on it. A verdict added to the ledger later stays neutral. */
export const VERDICT_TONE: Record<string, ChipTone> = {
  PASS: 'good',
  'SCREEN-PASS': 'good',
  FAIL: 'bad',
  'SCREEN-FAIL': 'bad',
  'NO-LIFT': 'neutral',
  OPEN: 'info',
  UNMEASURABLE: 'muted',
  WITHDRAWN: 'muted',
  'SCREEN-UNDERPOWERED': 'muted',
  // v173 override fidelity: how the overrides came out against the engine.
  SAVED: 'good',
  COST: 'bad',
  INCONCLUSIVE: 'neutral',
};

const fixed = (value: number | null, digits: number): string | null =>
  value === null ? null : formatFixed(value, digits);

/** v277 §2.3: what a ledger filter's chip remove resets, by toolbar control id. */
const RESEARCH_FILTER_RESET: Readonly<Record<string, Partial<LedgerFilters>>> = {
  verdict: { verdicts: [] },
  instrument: { instrument: '' },
  search: { search: '' },
};

/**
 * Research — every pre-registration this repo has measured, and the badge
 * each strategy earned.
 *
 * Read-only. The ledger is a git-tracked record that ships inside the image,
 * so the page shows it as of the deployed build and offers no way to edit
 * it; rows are appended through `scripts/reports/preregistration_ledger.py`.
 *
 * Two stacked sections rather than tabs: the registry is about a dozen rows
 * and reads as context for the ledger below it.
 */
@Component({
  selector: 'sb-research',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Page, Async, Button, Chip, DataTable, SplitHost, SplitDetail, Panel, Segmented, TextInput, Toolbar],
  host: { class: 'register-instrument' },
  template: `
    <!-- v195 Phase 4: the route title is the page's one h1. One primary
         element: the registry stays above the ledger it gives context to
         (see the class comment), and the footer closes it. -->
    <sb-page>
    <sb-split-host page-primary class="research-split" pageKey="research" [selection]="selection"
                   [heading]="store.selected()?.id ?? ''">
      <div split-list class="research-body">
    <sb-async
      [loading]="async().loading"
      [error]="async().error"
      [empty]="async().empty"
      [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
      emptyReason="no-data-yet"
      emptyTitle="No ledger"
      emptyWhen="Rows appear here in the first deploy after a pre-registration is recorded."
      emptyHint="The pre-registration ledger is empty in this build."
      shape="table" [size]="{ rows: 10, cols: 6 }"
      (retry)="store.load()"
    >
      <sb-panel heading="Strategy registry">
        <p class="caption">Figures in R, pre-tax.</p>
        <sb-async
          [empty]="store.registry().length === 0"
          [stale]="false"
          emptyReason="measured-zero"
          emptyTitle="No strategy has a registry entry"
          emptyWhen="A strategy appears here in the first deploy after a validation run registers it."
          shape="table"
        >
          <sb-data-table
            [rows]="store.registry()"
            [columns]="registryColumns()"
            [visible]="registryVisible"
            [rowKey]="strategyKey"
            clientPaging="research-registry"
            [fillPage]="false"
            phoneTap="drawer"
          />
        </sb-async>
      </sb-panel>

      <sb-panel heading="Pre-registration ledger">
        <sb-toolbar
          [controls]="controls()"
          [activeTotal]="activeFilters()"
          (removed)="onFilterRemoved($event)"
          (clearedAll)="clearFilters()"
        >
          <div slot="verdict" class="verdicts" role="group" aria-label="Verdict">
            @for (verdict of store.verdicts(); track verdict) {
              <button sb-button variant="secondary" type="button" class="verdict"
                      [pressed]="isOn(verdict)"
                      (click)="toggleVerdict(verdict)">
                {{ verdict }} <span class="num">{{ store.verdictCounts()[verdict] }}</span>
              </button>
            }
          </div>
          <sb-segmented slot="instrument" label="Instrument" [options]="instrumentOptions()"
                        [value]="store.filters().instrument" (valueChange)="setInstrument($event)" />
          <sb-text-input slot="search" type="search" ariaLabel="Search id and hypothesis"
                         placeholder="Search id or hypothesis"
                         [value]="store.filters().search" (valueChange)="setSearch($event)" />
        </sb-toolbar>

        <sb-data-table
          [rows]="store.visible()"
          [columns]="ledgerColumns()"
          [visible]="ledgerVisible"
          [rowKey]="ledgerKey"
          [selection]="selection"
          [sort]="store.sort()"
          [pagination]="store.pageSpec()"
          [showPerPage]="true"
          (perPageChange)="onPerPage($event)"
          [emptyState]="noMatch"
          (sortChange)="store.setSort($event)"
          (pageChange)="store.setPage($event)"
          phoneTap="emit"
          (rowActivate)="store.select($event.id)"
        />
        <p class="caption">
          The ledger as of the deployed build. Append rows with
          <code>scripts/reports/preregistration_ledger.py</code>; this page never edits it.
        </p>
      </sb-panel>
    </sb-async>

    <p class="disclaimer">{{ disclaimer }}</p>
      </div>
      <ng-template sbSplitDetail>
        <sb-async shape="panel" [size]="{ rows: 9 }" [loading]="async().loading" [error]="async().error"
                  [empty]="false" emptyReason="no-data-yet" emptyTitle="No ledger" emptyWhen="Rows appear here in the first deploy after a pre-registration is recorded." (retry)="store.load()">
          @if (store.selected(); as row) {
            <dl class="detail">
              <dt>Date</dt><dd>{{ row.date }}</dd>
              <dt>Hypothesis</dt><dd>{{ row.hypothesis }}</dd>
              <dt>Instrument</dt><dd>{{ row.instrument }}</dd>
              <dt>Verdict</dt><dd><sb-chip [label]="row.verdict" [tone]="verdictTone(row.verdict)" /></dd>
              <dt>N</dt><dd class="num">{{ row.n ?? '—' }}</dd>
              <dt>ExpR</dt><dd class="num">{{ figure(row.exp_r, 3) }}</dd>
              <dt>p</dt><dd class="num">{{ figure(row.p, 4) }}</dd>
              <dt>q</dt>
              <dd>
                <span class="num">{{ figure(row.q, 4) }}</span>
                <span class="aside">
                  reported, never gating — BH over all {{ store.familySize() }} ledger rows with a
                  p-value, mixing instruments; filters do not change it
                </span>
              </dd>
              <dt>Record</dt>
              <dd>
                <code class="record" [class.missing]="!row.record_exists">{{ row.record }}</code>
                <button sb-button variant="link" type="button" (click)="copy(row.record)">
                  {{ copied() === row.record ? 'Copied' : 'Copy path' }}
                </button>
                @if (!row.record_exists) { <span class="aside">not in this deploy</span> }
                <span class="aside">window and method: see record</span>
              </dd>
            </dl>
          }
        </sb-async>
      </ng-template>
    </sb-split-host>

    <ng-template #tierCell let-row>
      <span class="tier">
        <sb-chip [label]="row.status" [tone]="tierTone(row.status)" />
        <span class="aside">{{ row.run_date ?? 'no run date' }} · {{ row.window ?? 'no window' }}</span>
      </span>
    </ng-template>
    <ng-template #verdictCell let-row>
      <sb-chip [label]="row.verdict" [tone]="verdictTone(row.verdict)" />
    </ng-template>
    <ng-template #hypothesisCell let-row>
      <span [attr.title]="row.hypothesis">{{ truncate(row.hypothesis) }}</span>
    </ng-template>
    </sb-page>
  `,
  styleUrl: './research.component.scss',
})
export class Research {
  protected readonly store = inject(ResearchStore);
  private readonly perPageState = tablePerPage('research-ledger');
  private readonly syncPerPage = effect(() => this.store.setPerPage(this.perPageState.value()));
  protected onPerPage(value: number): void { this.perPageState.set(value); }
  private readonly router = inject(Router);

  protected readonly disclaimer = DISCLAIMER;
  /** The record path just copied; forgotten when another row opens. */
  protected readonly copied = linkedSignal<string | null, string | null>({
    source: () => this.store.selectedId(),
    computation: () => null,
  });

  protected readonly async = computed(() =>
    asyncInputs(this.store, { isEmpty: (data) => data.ledger.rows.length === 0 }),
  );

  private readonly tierCell = viewChild.required<TemplateRef<RowContext<StrategyRow>>>('tierCell');
  private readonly verdictCell = viewChild.required<TemplateRef<RowContext<LedgerRow>>>('verdictCell');
  private readonly hypothesisCell = viewChild.required<TemplateRef<RowContext<LedgerRow>>>('hypothesisCell');

  protected readonly registryVisible = ['strategy', 'status', 'n', 'expectancy_r', 'live_n', 'evidence_decay'];
  /** v179 §3.1 badge floor: on a phone the tier (with its run date and
   *  window) stays on line 1 and evidence freshness on line 2, so a WEAK or
   *  decayed strategy never reads like a validated one. */
  protected readonly registryColumns = computed<ColumnDef<StrategyRow>[]>(() => [
    { key: 'strategy', header: 'Strategy', value: (row) => row.strategy, compact: { line: 1, order: 1 } },
    { key: 'status', header: 'Badge tier', cell: this.tierCell(), compact: { line: 1, order: 2 } },
    { key: 'n', header: 'OOS N', numeric: true, value: (row) => row.n, compact: { line: 2, order: 2 } },
    { key: 'expectancy_r', header: 'OOS ExpR', numeric: true, value: (row) => fixed(row.expectancy_r, 2), compact: { line: 2, order: 1 } },
    { key: 'live_n', header: 'Live N', numeric: true, value: (row) => row.live_n },
    { key: 'evidence_decay', header: 'Evidence', value: (row) => row.evidence_decay, compact: { line: 2, order: 3 } },
  ]);

  protected readonly ledgerVisible = ['date', 'id', 'hypothesis', 'instrument', 'n', 'exp_r', 'p', 'q', 'verdict'];
  /** v179 §6a.4: on a phone a ledger row emits only (`phoneTap="emit"`) and
   *  opens the store drawer below, which lists every field. */
  protected readonly ledgerColumns = computed<ColumnDef<LedgerRow>[]>(() => [
    { key: 'date', header: 'Date', sortable: true, value: (row) => row.date, compact: { line: 2, order: 1 } },
    { key: 'id', header: 'Id', sortable: true, value: (row) => row.id, compact: { line: 1, order: 1 } },
    { key: 'hypothesis', header: 'Hypothesis', cell: this.hypothesisCell(), inlineFrom: 'md' },
    { key: 'instrument', header: 'Instrument', sortable: true, value: (row) => row.instrument, inlineFrom: 'md' },
    { key: 'n', header: 'N', numeric: true, sortable: true, value: (row) => row.n, compact: { line: 2, order: 2 } },
    { key: 'exp_r', header: 'ExpR', numeric: true, sortable: true, value: (row) => fixed(row.exp_r, 3), compact: { line: 2, order: 3 } },
    { key: 'p', header: 'p', numeric: true, sortable: true, value: (row) => fixed(row.p, 4), inlineFrom: 'md' },
    { key: 'q', header: 'q', numeric: true, sortable: true, value: (row) => fixed(row.q, 4), inlineFrom: 'md' },
    { key: 'verdict', header: 'Verdict', sortable: true, cell: this.verdictCell(), compact: { line: 1, order: 2 } },
  ]);

  protected readonly noMatch: EmptyState = {
    title: 'No pre-registration matches these filters',
    reason: 'A pre-registration appears here in the first deploy after it is recorded; none in this build matches these filters.',
    hint: 'Clear a verdict, the instrument or the search.',
  };

  protected readonly instrumentOptions = computed<SegmentOption[]>(() => [
    { value: '', label: 'All' },
    ...this.store.instruments().map((instrument) => ({ value: instrument, label: instrument })),
  ]);

  protected readonly controls = computed<ToolbarControl[]>(() => {
    const filters = this.store.filters();
    return [
      { id: 'verdict', label: 'Verdict', active: filters.verdicts.length > 0,
        chip: filters.verdicts.length ? `Verdict: ${filters.verdicts.join(', ')}` : null },
      { id: 'instrument', label: 'Instrument', inlineFrom: 'md', active: filters.instrument !== '',
        chip: filters.instrument ? `Instrument: ${filters.instrument}` : null },
      { id: 'search', label: 'Search', inlineFrom: 'md', active: filters.search !== '',
        chip: filters.search ? `Search: ${filters.search}` : null },
    ];
  });
  /** v277 §2.3: "N active" at the toolbar row's end, inline and hidden alike. */
  protected readonly activeFilters = computed(() => this.controls().filter((control) => control.active).length);

  protected readonly strategyKey = (row: StrategyRow): string => row.strategy;
  protected readonly ledgerKey = (row: LedgerRow): string => row.id;

  /** The ledger row open in sb-split-host, over the visible page's ids. The store owns it. */
  protected readonly selection = new SelectionModel(computed(() => this.store.visible().map(this.ledgerKey)));
  private readonly rowFromStore = effect(() => {
    const id = this.store.selectedId();
    untracked(() => (id === null ? this.selection.clear() : this.selection.select(id)));
  });
  /** ‹ ›, ✕ and Esc in the host write back; the store is read untracked. */
  private readonly rowToStore = effect(() => {
    const id = this.selection.selected();
    untracked(() => {
      if (id !== this.store.selectedId()) this.store.select(id);
    });
  });

  protected isOn(verdict: string): boolean {
    return this.store.filters().verdicts.includes(verdict);
  }

  protected toggleVerdict(verdict: string): void {
    const current = this.store.filters().verdicts;
    const verdicts = current.includes(verdict)
      ? current.filter((v) => v !== verdict)
      : [...current, verdict];
    this.apply({ verdicts });
  }

  protected setInstrument(instrument: string): void {
    if (instrument !== this.store.filters().instrument) this.apply({ instrument });
  }

  protected setSearch(search: string): void {
    if (search !== this.store.filters().search) this.apply({ search });
  }

  /** A chip's remove: that one filter back to its default, through the URL. */
  protected onFilterRemoved(id: string): void {
    const reset = RESEARCH_FILTER_RESET[id];
    if (reset) this.apply(reset);
  }

  /** Clear all: every ledger filter off, in one URL write. */
  protected clearFilters(): void {
    this.apply({ verdicts: [], instrument: '', search: '' });
  }

  protected verdictTone(verdict: string): ChipTone {
    return VERDICT_TONE[verdict] ?? 'neutral';
  }

  /** WEAK is muted so it is visibly not VALIDATED. The tier text itself is
   *  the server's, verbatim. */
  protected tierTone(status: string): ChipTone {
    return status === 'VALIDATED' ? 'good' : 'muted';
  }

  protected truncate(text: string): string {
    return text.length > HYPOTHESIS_MAX ? `${text.slice(0, HYPOTHESIS_MAX - 1)}…` : text;
  }

  protected figure(value: number | null, digits: number): string {
    return fixed(value, digits) ?? '—';
  }

  protected copy(path: string): void {
    void navigator.clipboard?.writeText(path);
    this.copied.set(path);
  }

  /** The URL is the filter state: the resolver reads it back into the store,
   *  so a reload and a shared link land on the same rows. */
  private apply(patch: Partial<LedgerFilters>): void {
    const next = { ...this.store.filters(), ...patch };
    this.router.navigate([], {
      queryParams: filtersToParams(next), queryParamsHandling: 'merge', replaceUrl: true,
    });
  }
}

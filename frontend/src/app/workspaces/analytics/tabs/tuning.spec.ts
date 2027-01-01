import { provideZonelessChangeDetection, signal, WritableSignal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AnalyticsStrategies, TuneDefaults } from '../../../api/models';
import { AnalyticsStore, GridRow, JobStatus, JobSummary, ProposalRow } from '../../../stores/analytics.store';
import { PreferencesStore } from '../../../stores/preferences.store';
import { installDialogPolyfill } from '../../../testing/dialog-polyfill';
import { ConfirmDialog } from '../../../ui/confirm-dialog';
import { ViewportService } from '../../../ui/breakpoints';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { confirmTwoStep } from '../../../ui/testing/confirm';
import { viewportStub } from '../../../ui/testing/viewport-stub';
import { TuningTab } from './tuning';

// ConfirmDialog is a real <dialog>; jsdom has no showModal()/close(). See the
// polyfill for why <dialog> stays.
installDialogPolyfill();

function strategies(names: string[]): AnalyticsStrategies {
  return {
    strategies: [],
    registry_scope: 'all-time',
    contribution: names.map((strategy) => ({ strategy, total_r: 1, n: 40 })),
    cumulative: {},
    scope: {} as never,
    n: names.length,
  };
}

function gridRow(overrides: Partial<GridRow> = {}): GridRow {
  return {
    row_index: 0,
    params: { rsi_period: 14 },
    paramLabel: 'rsi_period=14',
    n_eval: 40,
    win_rate: 82,
    expectancy_r: 0.3,
    excluded_share: 0.1,
    passes: true,
    ...overrides,
  };
}

function proposalRow(overrides: Partial<ProposalRow> = {}): ProposalRow {
  return {
    filename: 'rsi-1.json',
    strategy: 'RSI',
    created_at: '2026-09-01T12:00:00Z',
    job_id: 'job-1',
    proposed_params: { rsi_period: 21 },
    current_params: { rsi_period: 14 },
    train_stats: { n_eval: 40, win_rate: 82, expectancy_r: 0.3 },
    ...overrides,
  };
}

interface StoreStub {
  strategies: WritableSignal<AnalyticsStrategies | null>;
  jobActive: WritableSignal<boolean>;
  launching: WritableSignal<boolean>;
  launchError: WritableSignal<string | null>;
  job: WritableSignal<JobStatus | null>;
  grid: WritableSignal<GridRow[]>;
  gridStrategy: WritableSignal<string | null>;
  gridDataSource: WritableSignal<string | null>;
  tuneDefaults: WritableSignal<TuneDefaults | null>;
  proposeResult: WritableSignal<string | null>;
  proposeError: WritableSignal<string | null>;
  proposing: WritableSignal<number | null>;
  pastJobs: WritableSignal<JobSummary[]>;
  proposals: WritableSignal<ProposalRow[]>;
  startTune: ReturnType<typeof vi.fn>;
  propose: ReturnType<typeof vi.fn>;
  removeProposal: ReturnType<typeof vi.fn>;
}

function storeStub(overrides: Partial<Record<keyof StoreStub, unknown>> = {}): StoreStub {
  return {
    strategies: signal(strategies(['RSI', 'MACD'])),
    jobActive: signal(false),
    launching: signal(false),
    launchError: signal(null),
    job: signal(null),
    grid: signal([]),
    gridStrategy: signal(null),
    gridDataSource: signal(null),
    tuneDefaults: signal({ data_source: 'alpaca', choices: ['alpaca', 'yfinance'] }),
    proposeResult: signal(null),
    proposeError: signal(null),
    proposing: signal(null),
    pastJobs: signal([]),
    proposals: signal([]),
    startTune: vi.fn(),
    propose: vi.fn(),
    removeProposal: vi.fn(),
    ...overrides,
  } as StoreStub;
}

function render(store: StoreStub) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: AnalyticsStore, useValue: store },
      { provide: PreferencesStore, useValue: { values: () => ({}), update: () => undefined } },
      { provide: ViewportService, useValue: viewportStub('md') },
    ],
  });
  const fixture = TestBed.createComponent(TuningTab);
  fixture.detectChanges();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

/** v254 §2: title -> requireHold for every rendered sb-confirm-dialog. */
const holds = (fixture: ComponentFixture<unknown>) => Object.fromEntries(
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => d.componentInstance as ConfirmDialog)
    .map((d) => [d.title(), d.requireHold()]),
);

describe('TuningTab', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('offers every strategy with contribution history in the launcher, in the server\'s contribution-magnitude order, and disables Launch until one is picked', () => {
    // RSI before MACD -- alphabetically backwards -- so this also proves the
    // picker does not re-sort what `/analytics/strategies` already ordered.
    const { el } = render(storeStub());
    const options = [...el.querySelector('sb-select')!.querySelectorAll('option')].map((o) => o.textContent!.trim());
    expect(options).toEqual(['Pick a strategy', 'RSI', 'MACD']);
    const launch = [...el.querySelectorAll('button')].find((b) => b.textContent!.includes('Launch TRAIN grid'))!;
    expect(launch.disabled).toBe(true);
  });

  it('launches the picked strategy and hides the form while a job is queued or running', () => {
    const store = storeStub();
    const { fixture, el } = render(store);
    const select = el.querySelector<HTMLSelectElement>('sb-select select')!;
    select.value = 'RSI';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    const launch = [...el.querySelectorAll('button')].find((b) => b.textContent!.includes('Launch TRAIN grid'))!;
    expect(launch.disabled).toBe(false);
    launch.click();
    expect(store.startTune).toHaveBeenCalledWith('RSI', 'alpaca');

    store.jobActive.set(true);
    fixture.detectChanges();
    expect(el.querySelector('sb-select')).toBeNull();
    expect(el.textContent).toContain('A job is running.');
  });

  it('surfaces a launch error without touching the form state', () => {
    const store = storeStub({ launchError: signal('startTune failed: 409') });
    const { el } = render(store);
    expect(el.querySelector('.alert')?.textContent).toContain('startTune failed: 409');
  });

  /** The tuning page used to poll with a 3s `setTimeout` + reload; the store
   *  now updates `job` purely off the server's `jobs` event. This proves the
   *  component reflects that signal the instant it changes -- no timer of any
   *  length has to elapse for the log tail to update. */
  it('renders job progress the instant the jobs-event-driven signal changes, never a timer', () => {
    vi.useFakeTimers();
    try {
      const store = storeStub();
      const { fixture, el } = render(store);
      expect(el.querySelector('.log')).toBeNull();

      store.job.set({
        id: 'job-9', kind: 'tune', state: 'running', started_at: '2026-09-01T10:00:00Z',
        finished_at: null, returncode: null, log_tail: 'evaluating combo 4/50',
      });
      fixture.detectChanges();

      expect(el.querySelector('.log')!.textContent).toContain('evaluating combo 4/50');
      expect(el.textContent).toContain('Progress arrives on the');
    } finally {
      vi.useRealTimers();
    }
  });

  it('labels a failed job with its exit code', () => {
    const store = storeStub({
      job: signal({
        id: 'job-2', kind: 'tune', state: 'failed', started_at: '2026-09-01T10:00:00Z',
        finished_at: '2026-09-01T10:05:00Z', returncode: 1, log_tail: 'Traceback...',
      }),
    });
    const { el } = render(store);
    expect(el.querySelector('sb-chip')?.textContent).toContain('FAILED (exit 1)');
  });

  it('shows no grid panel until a grid exists', () => {
    const { el } = render(storeStub());
    expect(el.textContent).not.toContain('Grid results');
  });

  it('heads the grid panel with the strategy that produced it once a grid exists', () => {
    const { el } = render(storeStub({ grid: signal([gridRow()]), gridStrategy: signal('RSI') }));
    expect(el.textContent).toContain('Grid results — RSI');
    expect(el.querySelector('sb-data-table')).not.toBeNull();
  });

  it('stages a proposal only after the confirm dialog is accepted', () => {
    const store = storeStub({ grid: signal([gridRow({ row_index: 3 })]), gridStrategy: signal('RSI') });
    const { fixture, el } = render(store);

    const proposeButton = [...el.querySelectorAll('button')].find((b) => b.textContent!.trim() === 'Propose')!;
    proposeButton.click();
    fixture.detectChanges();

    const dialogs = el.querySelectorAll<HTMLDialogElement>('sb-confirm-dialog dialog');
    expect(dialogs[1].open).toBe(true);
    expect(dialogs[1].textContent).toContain('rsi_period=14');
    expect(store.propose).not.toHaveBeenCalled();

    [...dialogs[1].querySelectorAll('button')].at(-1)!.click();
    expect(store.propose).toHaveBeenCalledWith(3);
  });

  it('names what a delete removes before it removes it', () => {
    const store = storeStub({ proposals: signal([proposalRow({ filename: 'rsi-2.json', strategy: 'RSI' })]) });
    const { fixture, el } = render(store);

    const deleteButton = [...el.querySelectorAll('button')].find((b) => b.textContent!.trim() === 'Delete')!;
    deleteButton.click();
    fixture.detectChanges();

    const dialogs = el.querySelectorAll<HTMLDialogElement>('sb-confirm-dialog dialog');
    expect(dialogs[0].open).toBe(true);
    expect(dialogs[0].textContent).toContain('Removes the staged RSI proposal from disk.');

    confirmTwoStep(dialogs[0], fixture);
    expect(store.removeProposal).toHaveBeenCalledWith('rsi-2.json');
  });

  it('holds Delete, not Propose (v254 §2)', () => {
    const { fixture } = render(storeStub({ proposals: signal([proposalRow({ filename: 'rsi-2.json', strategy: 'RSI' })]) }));
    expect(holds(fixture)).toEqual({ 'Delete this proposal?': true, 'Stage these parameters?': false });
  });

  it('renders the parameter diff and the TRAIN summary for each proposal', () => {
    const { el } = render(storeStub({ proposals: signal([proposalRow()]) }));
    expect(el.querySelector('.diff')!.textContent).toContain('rsi_period');
    expect(el.textContent).toContain('TRAIN: N=40 · WR=');
  });

  it('says plainly that there are no proposals yet, rather than an empty table', () => {
    const { el } = render(storeStub());
    expect(el.textContent).toContain('No proposals yet.');
  });

  it('is not scoped -- no N badge and no all-time badge on its panel headers', () => {
    const { el } = render(storeStub({ grid: signal([gridRow()]) }));
    expect(el.querySelector('.n')).toBeNull();
    expect(el.querySelector('.all-time')).toBeNull();
  });

  /* -- v162: training data --------------------------------------------- */

  function sourceSelect(el: HTMLElement): HTMLSelectElement {
    return el.querySelectorAll<HTMLSelectElement>('sb-select select')[1];
  }

  function pickStrategy(fixture: { detectChanges(): void }, el: HTMLElement, value: string) {
    const select = el.querySelector<HTMLSelectElement>('sb-select select')!;
    select.value = value;
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  function launchButton(el: HTMLElement): HTMLButtonElement {
    return [...el.querySelectorAll('button')].find((b) => b.textContent!.includes('Launch TRAIN grid'))!;
  }

  it('offers the training data with the server default first and preselected', () => {
    const store = storeStub({ tuneDefaults: signal({ data_source: 'yfinance', choices: ['alpaca', 'yfinance'] }) });
    const { el } = render(store);
    const select = sourceSelect(el);
    const labels = [...select.querySelectorAll('option')].map((o) => o.textContent!.trim());
    expect(labels).toEqual(['yfinance cache (default)', 'Alpaca history store']);
    expect(select.value).toBe('yfinance');
    expect(el.textContent).toContain('Training data');
  });

  it('launches with the source the user picked', () => {
    const store = storeStub();
    const { fixture, el } = render(store);
    pickStrategy(fixture, el, 'MACD');
    const source = sourceSelect(el);
    source.value = 'yfinance';
    source.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    launchButton(el).click();
    expect(store.startTune).toHaveBeenCalledWith('MACD', 'yfinance');
  });

  it('hides the source picker when the defaults never arrived, and still launches', () => {
    const store = storeStub({ tuneDefaults: signal(null) });
    const { fixture, el } = render(store);
    expect(el.querySelectorAll('sb-select')).toHaveLength(1);
    pickStrategy(fixture, el, 'RSI');
    launchButton(el).click();
    // An empty source: the server applies TRAINING_DATA_SOURCE itself.
    expect(store.startTune).toHaveBeenCalledWith('RSI', '');
  });

  it('names the training data a grid was measured on in its heading', () => {
    const { el } = render(storeStub({
      grid: signal([gridRow()]), gridStrategy: signal('RSI'), gridDataSource: signal('alpaca'),
    }));
    expect(el.textContent).toContain('Grid results — RSI · training data: alpaca');
  });
});

/* v252 §2.1: every sb-panel-header draws its own divider; the flush panels'
 * header already has one on its host, and the flush body now has a phone
 * gutter under these blocks' own 14px. */
describe('flush panel headers and the v252 panel chrome', () => {
  const css = componentCss('app/workspaces/analytics/tabs/tuning.ts');
  const phone = [...css.matchAll(/@media \(max-width: 639px\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('\n');

  it('draws one rule per flush header: the host keeps it, the inner header drops its rule and margin', () => {
    expect(ruleBody(css, '.flush-head')).toContain('border-bottom: 1px solid var(--border);');
    expect(ruleBody(css, ':host ::ng-deep .flush-head > header')).toBe('margin-bottom: 0; border-bottom: 0;');
  });

  it('runs the header rule and the log across the phone gutter, their text at 12px', () => {
    expect(ruleBody(phone, '.flush-head, .log'))
      .toBe('margin-inline: calc(-1 * var(--space-12)); padding-inline: var(--space-12);');
  });

  it('adds no 14px of its own to the phone gutter under the job line and the help text', () => {
    expect(ruleBody(phone, '.jobhead, .flush-head ~ .section-help')).toBe('padding-inline: 0;');
  });
});

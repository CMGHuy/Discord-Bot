import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  ApplicationRef,
  Signal,
  WritableSignal,
  provideZonelessChangeDetection,
  signal,
} from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, convertToParamMap } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { EventStream } from '../api/event-stream';
import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../api/interceptors';
import { EventsSummary, Risk, SettingField, Settings } from '../api/models';
import { TAB_PAGES } from '../shell/palette/palette-items';
import { refreshOnSystem } from '../workspaces/system/system.routes';
import { EVENT_RANGES, SYSTEM_TABS, SystemStore, eventRangeFrom, systemTabFrom } from './system.store';

/* NG50 — settings, logs and scan.
 *
 * The tests that matter are about NOT losing things: a draft to another
 * session's save, an unknown key to a silent skip, a credential to a form
 * that writes the mask back as a real value.
 */

class FakeEventStream {
  private readonly counters = new Map<string, WritableSignal<number>>();

  private counterFor(name: string): WritableSignal<number> {
    let counter = this.counters.get(name);
    if (!counter) {
      counter = signal(0);
      this.counters.set(name, counter);
    }
    return counter;
  }

  changes(name: string): Signal<number> {
    return this.counterFor(name).asReadonly();
  }

  raise(name: string): void {
    this.counterFor(name).update((n) => n + 1);
  }
}

function field(over: Partial<SettingField> = {}): SettingField {
  return {
    key: 'RISK_PCT',
    label: 'Risk per trade',
    type: 'float',
    value: '1.0',
    default: '1.0',
    help: '',
    min: 0.1,
    max: 5,
    step: 0.1,
    options: [],
    sensitive: false,
    hot_reloadable: true,
    ...over,
  };
}

const TOKEN = field({
  key: 'DISCORD_TOKEN',
  label: 'Bot token',
  type: 'password',
  value: '•••',
  sensitive: true,
  hot_reloadable: false,
});

const FLAG = field({
  key: 'SCALE_OUT',
  label: 'Scale out',
  type: 'checkbox',
  value: false,
});

const SETTINGS: Settings = {
  sections: [
    {
      name: 'Risk',
      icon: '',
      description: '',
      fields: [field(), FLAG],
    },
    { name: 'Discord Connection', icon: '', description: '', fields: [TOKEN] },
  ],
  audit: [
    { ts: '2026-08-12T10:00:00Z', changes: [{ key: 'RISK_PCT', old: '0.5', new: '1.0' }] },
    'not an entry',
  ],
  restart_available: true,
};

const SCAN = {
  pending: false,
  triggered_at: null,
  paused: false,
  paused_at: null,
  running: false,
  bot_alive: true,
  bot_last_seen: null,
  bot_session_active: true,
  bot_scan_paused: false,
};

const HEALTH = {
  providers: [
    {
      at: '2026-10-09T14:05:00+00:00',
      tickers: 150,
      provider_fallback_rate: 0.04,
      old_print_rate: 0.92,
      stale_symbols: 0,
      empty_symbols: 2,
      empty_rate: 0.0133,
    },
  ],
  thresholds: { fallback_pct: 20, empty_pct: 5 },
  notifications: null,
  swallowed: [
    {
      process: 'bot' as const,
      tag: 'scan.run_bounded',
      count: 3,
      first_at: '2026-10-09T13:00:00+00:00',
      last_at: '2026-10-09T14:00:00+00:00',
      last_error: 'TimeoutError: cold-fetch chunk 2',
    },
  ],
  bot_counts_since: '2026-10-09T06:00:00+00:00',
};

describe('SystemStore', () => {
  let store: InstanceType<typeof SystemStore>;
  let backend: HttpTestingController;
  let events: FakeEventStream;

  beforeEach(() => {
    events = new FakeEventStream();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: events },
        SystemStore,
      ],
    });
    store = TestBed.inject(SystemStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const tick = () => TestBed.inject(ApplicationRef).tick();

  /** The three requests the store issues on creation, in one call. */
  const boot = (settings: Partial<Settings> = {}) => {
    store.resolveSettings().subscribe();
    store.resolveLogs().subscribe();
    store.resolveScan().subscribe();
    backend.expectOne('/api/v1/system/settings').flush({ ...SETTINGS, ...settings });
    // SR57 sends the line count too, so match on the path rather than on a
    // literal query string that now has two parameters in it.
    backend.expectOne((req) => req.url === '/api/v1/system/logs').flush({
      source: 'bot',
      lines: 500,
      path: '/app/logs/bot.log',
      content: 'started',
    });
    backend.expectOne('/api/v1/system/scan').flush(SCAN);
  };

  /* -- the schema-driven form -------------------------------------------- */

  it('resolves only the selected tab', () => {
    store.resolveTab('logs').subscribe();

    backend.expectOne((request) => request.url === '/api/v1/system/logs').flush({
      source: 'bot', lines: 500, path: '/app/logs/bot.log', content: 'started',
    });
    backend.expectNone('/api/v1/system/settings');
    backend.expectNone('/api/v1/system/scan');
  });

  it('holds the schema and derives no field list of its own', () => {
    boot();

    expect(store.sections()).toHaveLength(2);
    expect(store.fields().map((f) => f.key)).toEqual([
      'RISK_PCT',
      'SCALE_OUT',
      'DISCORD_TOKEN',
    ]);
    expect(store.restartAvailable()).toBe(true);
  });

  /* -- SR57: reading the log ------------------------------------------ */

  describe('log triage', () => {
    const LOG = [
      '2026-08-14 10:00:00 [INFO] scan started',
      '2026-08-14 10:00:01 [WARNING] AAPL data stale',
      '2026-08-14 10:00:02 [ERROR] fetch failed',
      'Traceback (most recent call last):',
      '  File "bot.py", line 1, in <module>',
      'ValueError: boom',
      '2026-08-14 10:00:03 [INFO] scan finished',
    ].join('\n');

    const bootWithLog = (content = LOG, lines = 500) => {
      store.resolveSettings().subscribe();
      store.resolveLogs().subscribe();
      store.resolveScan().subscribe();
      backend.expectOne('/api/v1/system/settings').flush(SETTINGS);
      // SR57 sends the line count too, so match on the path rather than on a
    // literal query string that now has two parameters in it.
    backend.expectOne((req) => req.url === '/api/v1/system/logs').flush({
        source: 'bot', lines, path: '/app/logs/bot.log', content,
      });
      backend.expectOne('/api/v1/system/scan').flush(SCAN);
    };

    it('reloads at the chosen line count', () => {
      bootWithLog();

      store.setLogLines(2000);

      const request = backend.expectOne(
        (req) => req.url === '/api/v1/system/logs',
      );
      expect(request.request.params.get('lines')).toBe('2000');
      expect(request.request.params.get('source')).toBe('bot');
      request.flush({ source: 'bot', lines: 2000, path: 'p', content: '' });
      expect(store.logLines()).toBe(2000);
    });

    it('does not refetch when the count is already selected', () => {
      bootWithLog();
      store.setLogLines(500);
      backend.verify();
    });

    it('shows everything when every level is checked', () => {
      bootWithLog();
      expect(store.visibleLog().split('\n')).toHaveLength(7);
      expect(store.hiddenLogLines()).toBe(0);
    });

    it('unchecking a level hides its lines and counts them', () => {
      bootWithLog();

      store.setLogLevel('INFO', false);

      const shown = store.visibleLog().split('\n');
      expect(shown).not.toContain('2026-08-14 10:00:00 [INFO] scan started');
      expect(shown).not.toContain('2026-08-14 10:00:03 [INFO] scan finished');
      expect(store.hiddenLogLines()).toBe(2);
    });

    it('keeps a traceback with the ERROR line it belongs to', () => {
      // The continuation lines carry no [LEVEL] marker of their own. Losing
      // them when filtering to ERROR would eat the thing being read.
      bootWithLog();

      store.setLogLevel('INFO', false);
      store.setLogLevel('WARNING', false);

      const shown = store.visibleLog();
      expect(shown).toContain('[ERROR] fetch failed');
      expect(shown).toContain('Traceback (most recent call last):');
      expect(shown).toContain('ValueError: boom');
    });

    it('keeps an unattributable line visible whenever INFO is checked', () => {
      // A line before any level marker at all has nothing to inherit. INFO
      // is the catch-all, so it shows rather than vanishing.
      bootWithLog('orphan line with no level\n2026-08-14 [ERROR] later');

      store.setLogLevel('ERROR', false);

      expect(store.visibleLog()).toContain('orphan line with no level');
    });

    it('gives each line its own level, so a whole line can be coloured', () => {
      bootWithLog();

      const lines = store.visibleLogLines();
      expect(lines[1].level).toBe('WARNING');
      expect(lines[2].level).toBe('ERROR');
    });

    it('a traceback line inherits the level of the error above it', () => {
      // Colouring only the [ERROR] token would leave the message that matters
      // indistinguishable from the INFO above it at a glance.
      bootWithLog();

      const lines = store.visibleLogLines();
      expect(lines[3].text).toContain('Traceback');
      expect(lines[3].level).toBe('ERROR');
      expect(lines[5].level).toBe('ERROR');
    });

    it('an empty log has no lines rather than one empty one', () => {
      bootWithLog('');
      expect(store.visibleLogLines()).toEqual([]);
    });

    it('an empty log filters to an empty string, not to a stray newline', () => {
      bootWithLog('');
      expect(store.visibleLog()).toBe('');
      expect(store.hiddenLogLines()).toBe(0);
    });

    it('switching source keeps the chosen line count', () => {
      bootWithLog();
      store.setLogLines(100);
      backend
        .expectOne((req) => req.url === '/api/v1/system/logs')
        .flush({ source: 'bot', lines: 100, path: 'p', content: '' });

      store.setLogSource('admin');

      const request = backend.expectOne((req) => req.url === '/api/v1/system/logs');
      expect(request.request.params.get('lines')).toBe('100');
      expect(request.request.params.get('source')).toBe('admin');
      request.flush({ source: 'admin', lines: 100, path: 'p', content: '' });
    });
  });

  /* -- SR56: finding a setting again ---------------------------------- */

  describe('settings navigability', () => {
    it('searches label, key AND help text, like the Jinja page did', () => {
      boot();

      store.setSettingsQuery('risk per');
      expect(store.visibleFields().map((f) => f.key)).toEqual(['RISK_PCT']);

      store.setSettingsQuery('scale_out');
      expect(store.visibleFields().map((f) => f.key)).toEqual(['SCALE_OUT']);

      store.setSettingsQuery('bot token');
      expect(store.visibleFields().map((f) => f.key)).toEqual(['DISCORD_TOKEN']);
    });

    it('matches case-insensitively and on a substring', () => {
      boot();
      store.setSettingsQuery('RISK');
      expect(store.visibleFields().map((f) => f.key)).toEqual(['RISK_PCT']);
    });

    it('hides a section whose every field is filtered out', () => {
      // Otherwise the page becomes a column of empty headings.
      boot();
      store.setSettingsQuery('token');
      expect(store.visibleSections().map((s) => s.name)).toEqual(['Discord Connection']);
    });

    it('an empty query shows everything', () => {
      boot();
      store.setSettingsQuery('   ');
      expect(store.visibleSections()).toHaveLength(2);
      expect(store.visibleFields()).toHaveLength(3);
    });

    it('marks a field that DIFFERS FROM ITS DEFAULT, not one merely edited', () => {
      // The whole trap in this task: `isChanged` answered "edited in this
      // draft", which is a different question from the Jinja page's dot.
      boot({
        sections: [{
          name: 'Risk', icon: '', description: '',
          fields: [field({ key: 'RISK_PCT', value: '2.5', default: '1.0' })],
        }],
      });

      // Untouched this session, but away from the code default.
      expect(store.differsFromDefault(store.fields()[0])).toBe(true);
    });

    // Merged (v268) from "compares numerically, so 0.50 and 0.5 are the same default" (string
    // comparison would mark an untouched float as modified for ever) and "compares a checkbox
    // against its string default".
    it.each([
      { case: 'numerically, so 0.50 and 0.5 are the same default',
        over: { key: 'RISK_PCT', type: 'float' as const, value: 0.5, default: '0.50' }, differs: false },
      { case: 'a checkbox against its string default',
        over: { key: 'SCALE_OUT', type: 'checkbox' as const, value: true, default: 'false' }, differs: true },
    ])('compares $case', ({ over, differs }) => {
      boot({
        sections: [{
          name: 'Risk', icon: '', description: '',
          fields: [field(over)],
        }],
      });
      expect(store.differsFromDefault(store.fields()[0])).toBe(differs);
    });

    it('only-changed hides fields sitting at their default', () => {
      boot();
      store.setOnlyChanged(true);
      // Every fixture field is at its default except the token, whose stored
      // value is masked and therefore cannot be compared.
      expect(store.visibleFields().map((f) => f.key)).not.toContain('RISK_PCT');
    });

    it('never hides a sensitive field, whose stored value cannot be compared', () => {
      // The server sends bullets, not the secret. Calling that "changed" or
      // "unchanged" would both be guesses, so it stays visible.
      boot();
      store.setOnlyChanged(true);
      expect(store.visibleFields().map((f) => f.key)).toContain('DISCORD_TOKEN');
    });

    it('only-changed keeps a field edited in this draft even if it matched', () => {
      boot();
      store.edit(store.fields()[0], '3.0');
      store.setOnlyChanged(true);
      expect(store.visibleFields().map((f) => f.key)).toContain('RISK_PCT');
    });

    it('resets one field to its default without touching the rest of the draft', () => {
      boot();
      const [risk, flag] = store.fields();
      store.edit(risk, '4.0');
      store.edit(flag, true);

      store.resetField(risk);

      expect(store.currentValue(risk)).toBe('1.0');
      // The other edit survives — a per-field reset is not a discard.
      expect(store.currentValue(flag)).toBe(true);
      expect(store.dirtyKeys()).toContain('SCALE_OUT');
    });

    it('resetting a field already at its default leaves the draft clean', () => {
      boot();
      const risk = store.fields()[0];
      store.edit(risk, '4.0');

      store.resetField(risk);

      // Not "draft it back to the same value" — the key leaves the draft, so
      // the save bar stops counting a change that is not one.
      expect(store.dirtyKeys()).not.toContain('RISK_PCT');
    });
  });

  it('shows the server value until a field is edited', () => {
    boot();
    const risk = store.fields()[0];

    expect(store.currentValue(risk)).toBe('1.0');
    store.edit(risk, '2.0');
    expect(store.currentValue(risk)).toBe('2.0');
    expect(store.dirtyKeys()).toEqual(['RISK_PCT']);
  });

  it('drops a field from the draft when it is edited back', () => {
    // Typing a value and undoing it must not leave a pending save, and must
    // not send a no-op the server would diff to nothing.
    boot();
    const risk = store.fields()[0];

    store.edit(risk, '2.0');
    store.edit(risk, '1.0');

    expect(store.dirty()).toBe(false);
  });

  it('keeps checkbox values as booleans, not strings', () => {
    boot();
    const flag = store.fields()[1];

    expect(store.currentValue(flag)).toBe(false);
    store.edit(flag, true);
    expect(store.currentValue(flag)).toBe(true);
  });

  it('never sends the mask back as a credential', () => {
    // The server reads `•••` as "leave it", but only because it arrives
    // unchanged. Retyping it identically must also be a no-op here.
    boot();
    const token = store.fields()[2];

    expect(store.currentValue(token)).toBe('•••');
    store.edit(token, '•••');

    expect(store.dirty()).toBe(false);
  });

  it('narrows the audit log and drops entries it cannot read', () => {
    boot();

    expect(store.audit()).toHaveLength(1);
    expect(store.audit()[0].changes[0].key).toBe('RISK_PCT');
  });

  /* -- preview and save --------------------------------------------------- */

  it('previews only the changed fields, wrapped in settings', () => {
    boot();
    store.edit(store.fields()[0], '2.0');
    store.previewChanges();

    const request = backend.expectOne('/api/v1/system/settings/preview');
    // A partial body is the expected shape: the server overlays it on what
    // is on disk, where a full-form submission would write back every value
    // this form loaded and revert a concurrent change.
    expect(request.request.body).toEqual({ settings: { RISK_PCT: '2.0' } });

    request.flush({
      diff: [
        { key: 'RISK_PCT', label: 'Risk per trade', old: '1.0', new: '2.0', sensitive: false },
      ],
      restart_required: [],
    });

    expect(store.preview()).toHaveLength(1);
    expect(store.awaitingSave()).toBe(true);
  });

  it('refuses to save without a preview', () => {
    // Preview-before-save is spec v14's, and a save path that could skip it
    // would become the one every later caller used.
    boot();
    store.edit(store.fields()[0], '2.0');

    store.save();

    backend.verify();
    expect(store.saving()).toBe(false);
  });

  it('drops an approved preview as soon as anything else is edited', () => {
    // The diff on screen would no longer be the diff that gets written.
    boot();
    store.edit(store.fields()[0], '2.0');
    store.previewChanges();
    backend
      .expectOne('/api/v1/system/settings/preview')
      .flush({ diff: [], restart_required: [] });

    store.edit(store.fields()[1], true);

    expect(store.preview()).toBeNull();
    expect(store.awaitingSave()).toBe(false);
  });

  it('saves the approved draft and re-reads the document', () => {
    boot();
    store.edit(store.fields()[0], '2.0');
    store.previewChanges();
    backend
      .expectOne('/api/v1/system/settings/preview')
      .flush({ diff: [], restart_required: [] });

    store.save();
    const request = backend.expectOne('/api/v1/system/settings');
    expect(request.request.method).toBe('PUT');
    expect(request.request.body).toEqual({ settings: { RISK_PCT: '2.0' } });

    request.flush({
      diff: [
        { key: 'RISK_PCT', label: 'Risk per trade', old: '1.0', new: '2.0', sensitive: false },
      ],
      restart_required: [],
      hot_reload: { ok: true, message: 'signalled' },
    });

    // Re-read rather than patched from the diff: the server may normalise a
    // value, and the audit list has a new entry either way.
    backend.expectOne('/api/v1/system/settings').flush(SETTINGS);
    expect(store.dirty()).toBe(false);
    expect(store.saved()?.hot_reload.ok).toBe(true);
  });

  it('reports a failed hot reload without calling the save a failure', () => {
    // The .env write SUCCEEDED; only the signal telling the bot to re-read
    // it did not, which is routine outside Docker.
    boot();
    store.edit(store.fields()[0], '2.0');
    store.previewChanges();
    backend
      .expectOne('/api/v1/system/settings/preview')
      .flush({ diff: [], restart_required: [] });
    store.save();
    backend.expectOne('/api/v1/system/settings').flush({
      diff: [],
      restart_required: [],
      hot_reload: { ok: false, message: 'no bot container' },
    });
    backend.expectOne('/api/v1/system/settings').flush(SETTINGS);

    expect(store.formError()).toBeNull();
    expect(store.saved()?.hot_reload.ok).toBe(false);
  });

  it('keeps the draft when the server rejects a value', () => {
    boot();
    store.edit(store.fields()[0], '99');
    store.previewChanges();
    backend.expectOne('/api/v1/system/settings/preview').flush(
      { error: { code: 'invalid', message: 'Risk per trade must be at most 5' } },
      { status: 400, statusText: 'Bad Request' },
    );

    expect(store.formError()).toContain('at most 5');
    expect(store.currentValue(store.fields()[0])).toBe('99');
    expect(store.preview()).toBeNull();
  });

  /* -- the settings event ------------------------------------------------- */

  it('reloads on a settings event when nothing is being edited', () => {
    boot();

    events.raise('settings');
    store.resolveSettings().subscribe();
    store.resolveLogs().subscribe();
    store.resolveScan().subscribe();
    backend.expectOne('/api/v1/system/settings').flush(SETTINGS);

    expect(store.settingsStale()).toBe(false);
  });

  it('warns instead of reloading a form with unsaved edits', () => {
    // Spec v14 Decision 8. Losing typed configuration to another session's
    // save is worse than showing values a few seconds old -- and it is the
    // kind of loss noticed only after pressing save.
    boot();
    store.edit(store.fields()[0], '2.0');

    store.applySettingsEvent();

    backend.verify();
    expect(store.settingsStale()).toBe(true);
    expect(store.currentValue(store.fields()[0])).toBe('2.0');
  });

  it('discards the draft only when asked to', () => {
    boot();
    store.edit(store.fields()[0], '2.0');
    store.applySettingsEvent();

    store.discardDraftAndReload();
    backend.expectOne('/api/v1/system/settings').flush(SETTINGS);

    expect(store.dirty()).toBe(false);
    expect(store.settingsStale()).toBe(false);
  });

  /* -- import ------------------------------------------------------------- */

  it('names the keys an import skipped, not just the count', () => {
    // Someone importing an older export needs to know what did not land.
    boot();
    store.importSettings('RISK_PCT=2.0\nOLD_KEY=1\n');
    backend
      .expectOne('/api/v1/system/settings/import')
      .flush({ applied: 1, unknown_keys: ['OLD_KEY'] });
    backend.expectOne('/api/v1/system/settings').flush(SETTINGS);

    expect(store.importMessage()).toContain('OLD_KEY');
    expect(store.importMessage()).toContain('Applied 1');
  });

  /* -- logs --------------------------------------------------------------- */

  it('clears the tail when switching source, so the wrong log is never shown under the right heading', () => {
    boot();

    store.setLogSource('admin');
    expect(store.logs()).toBeNull();

    // Matched by path: SR57 added the line count as a second parameter.
    backend.expectOne((req) => req.url === '/api/v1/system/logs').flush({
      source: 'admin',
      lines: 500,
      path: '/app/logs/admin.log',
      content: 'admin line',
    });
    expect(store.logs()?.content).toBe('admin line');
  });

  it('treats "no file to clear" as a message rather than a failure', () => {
    boot();

    store.clearLogs();
    backend
      .expectOne('/api/v1/system/logs?source=bot')
      .flush({ source: 'bot', ok: false, message: 'No log file to clear.' });

    // No refetch: there was nothing to clear, so the tail on screen is
    // still correct.
    backend.verify();
    expect(store.logsMessage()).toContain('No log file');
    expect(store.logsError()).toBeNull();
  });

  /* -- scan and restart --------------------------------------------------- */

  it('takes the new status from the command response, with no follow-up GET', () => {
    boot();

    store.runScanCommand('pause');
    backend.expectOne('/api/v1/system/scan/pause').flush({
      ok: true,
      message: 'Automatic scanning paused — manual !check still works.',
      scan: { ...SCAN, paused: true },
    });

    backend.verify();
    expect(store.scanPaused()).toBe(true);
    expect(store.scanMessage()).toContain('paused');
  });

  it('resolves the scan tab without fetching another tab', () => {
    boot();

    store.resolveTab('scan').subscribe();
    backend.expectOne('/api/v1/system/scan').flush({ ...SCAN, bot_alive: false });

    expect(store.botAlive()).toBe(false);
  });

  it('tells "cannot restart here" apart from "the restart failed"', () => {
    // The Docker socket mount is optional. A deployment that cannot restart
    // must not be reported as a restart that went wrong.
    boot();

    store.restartBot();
    backend.expectOne('/api/v1/system/bot/restart').flush(
      {
        error: {
          code: 'unavailable',
          message: 'Restarting needs the Docker socket mounted into the admin container.',
        },
      },
      { status: 503, statusText: 'Service Unavailable' },
    );

    expect(store.restartUnavailable()).toBe(true);
    expect(store.restartMessage()).toContain('Docker socket');
    expect(store.restarting()).toBe(false);
  });

  /* -- v148: system health ------------------------------------------------ */

  it('carries the old-print rate through from the health answer (v223)', () => {
    store.resolveProviders().subscribe();
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush({});

    expect(store.health()!.providers[0].old_print_rate).toBe(0.92);
  });

  it('resolves health with the Providers tab, and the Scan tab no longer reads it (v195 §5.1)', () => {
    store.resolveProviders().subscribe();
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush({});

    expect(store.health()).toEqual(HEALTH);
    expect(store.healthError()).toBeNull();

    store.resolveScan().subscribe();
    backend.expectOne('/api/v1/system/scan').flush(SCAN);
    backend.expectNone('/api/v1/system/health');
  });

  it('refreshes health with the Providers tab, so scan and bot events update both panels', () => {
    store.resolveTab('providers').subscribe();
    backend.expectOne('/api/v1/system/health').flush({ ...HEALTH, swallowed: [] });
    backend.expectOne('/api/v1/risk').flush({});

    expect(store.health()?.swallowed).toEqual([]);
    backend.expectNone('/api/v1/system/settings');
  });

  it('keeps the scan-health reading and finishes the route when health fails', () => {
    let finished = 0;
    store.resolveProviders().subscribe({ complete: () => { finished += 1; } });
    backend.expectOne('/api/v1/risk').flush({ scan_health: { durations_s: [], latest_s: 9, slowdown: false } });
    backend.expectOne('/api/v1/system/health').flush(
      { error: { code: 'unavailable', message: 'down' } },
      { status: 503, statusText: 'Service Unavailable' },
    );

    expect(store.scanLatestS()).toBe(9);
    expect(store.health()).toBeNull();
    expect(store.healthError()).toBe('The admin is not responding.');
    expect(finished).toBe(1);
  });

  it('clears old notification health after a failed refresh and recovers on success', () => {
    const first = {
      ...HEALTH,
      notifications: { pending_count: 0, oldest_pending_age_seconds: null, blocked_count: 0 },
    };
    store.resolveHealth().subscribe();
    backend.expectOne('/api/v1/system/health').flush(first);
    expect(store.health()?.notifications?.pending_count).toBe(0);

    store.resolveHealth().subscribe();
    backend.expectOne('/api/v1/system/health').flush(
      { error: { code: 'unavailable', message: 'down' } },
      { status: 503, statusText: 'Service Unavailable' },
    );
    expect(store.health()).toBeNull();
    expect(store.healthError()).toBe('The admin is not responding.');

    const recovered = {
      ...HEALTH,
      notifications: { pending_count: 2, oldest_pending_age_seconds: 901, blocked_count: 1 },
    };
    store.resolveHealth().subscribe();
    backend.expectOne('/api/v1/system/health').flush(recovered);
    expect(store.health()?.notifications).toEqual(recovered.notifications);
    expect(store.healthError()).toBeNull();
  });

  it('shows the server message for a health error that is not unavailability', () => {
    store.resolveHealth().subscribe();
    backend.expectOne('/api/v1/system/health').flush(
      { error: { code: 'invalid', message: 'bad telemetry row' } },
      { status: 400, statusText: 'Bad Request' },
    );

    expect(store.healthError()).toBe('bad telemetry row');
  });
});

/* -- v195 §5.1: scan health and the data source move to System → Providers -- */

const RISK = {
  heat: { open_pct: 3, cap_pct: 6, utilisation_pct: 50 },
  positions: [],
  sector_heat: [],
  clusters: [],
  throttle: { multiplier: 1, paused: false },
  killswitch: { on: false, reason: null, at: null },
  scan_health: {
    durations_s: [12, 14, 31],
    latest_s: 31,
    slowdown: true,
    data_sources: {
      enabled: true, feed: 'iex', breaker_open: false, fallback_rate: 0.05, scans: 20,
    },
  },
  metrics: null,
  correlation: null,
} as unknown as Risk;

const routeFor = (tab: string | null) =>
  ({ queryParamMap: convertToParamMap(tab === null ? {} : { tab }) }) as ActivatedRouteSnapshot;

describe('System tabs (v195 §5.1, correction 4)', () => {
  it('orders the bar Scan, Providers, Events, Settings, Logs, Users', () => {
    expect([...SYSTEM_TABS]).toEqual(['scan', 'providers', 'events', 'settings', 'logs', 'users']);
  });

  it('opens every known tab by its query value', () => {
    for (const tab of SYSTEM_TABS) {
      expect(systemTabFrom(tab)).toBe(tab);
    }
  });

  it('lands on Settings when the value is absent, empty or unknown, not on the first tab', () => {
    expect(systemTabFrom(null)).toBe('settings');
    expect(systemTabFrom(undefined)).toBe('settings');
    expect(systemTabFrom('')).toBe('settings');
    expect(systemTabFrom('health')).toBe('settings');
  });

  it('resolves every System tab the command palette links to (V195-19 TAB_PAGES)', () => {
    const linked = TAB_PAGES
      .filter((item) => item.route === '/system')
      .map((item) => item.queryParams?.['tab'] ?? '');
    expect(linked).toContain('providers');
    for (const tab of linked) {
      expect(systemTabFrom(tab)).toBe(tab);
    }
  });

  it('refreshes the Providers tab on scan and bot events, as the Scan tab does', () => {
    for (const tab of ['providers', 'scan']) {
      expect(refreshOnSystem('scan', routeFor(tab))).toBe(true);
      expect(refreshOnSystem('bot', routeFor(tab))).toBe(true);
      expect(refreshOnSystem('settings', routeFor(tab))).toBe(false);
    }
    expect(refreshOnSystem('settings', routeFor(null))).toBe(true);
    expect(refreshOnSystem('scan', routeFor('logs'))).toBe(false);
  });
});

describe('SystemStore scan health and data source (v195 §5.1, correction 3)', () => {
  let store: InstanceType<typeof SystemStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        SystemStore,
      ],
    });
    store = TestBed.inject(SystemStore);
    backend = TestBed.inject(HttpTestingController);
  });

  it('reads nothing until a tab asks, and starts from empty, not zero', () => {
    backend.expectNone('/api/v1/risk');
    expect(store.risk()).toBeNull();
    expect(store.scanDurations()).toEqual([]);
    expect(store.scanLatestS()).toBeNull();
    expect(store.scanSlowdown()).toBe(false);
    expect(store.dataSources()).toBeNull();
  });

  it('resolves the Providers tab from the health and risk reads, and nothing else', () => {
    store.resolveTab('providers').subscribe();
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush(RISK);
    backend.expectNone('/api/v1/system/settings');
    backend.expectNone('/api/v1/system/scan');

    expect(store.health()).toEqual(HEALTH);
    expect(store.scanDurations()).toEqual([12, 14, 31]);
    expect(store.scanLatestS()).toBe(31);
    expect(store.scanSlowdown()).toBe(true);
    expect(store.dataSources()).toEqual({
      enabled: true, feed: 'iex', breaker_open: false, fallback_rate: 0.05, scans: 20,
    });
    expect(store.riskError()).toBeNull();
  });

  it('reads a payload from before v106 as no data-source reading, not as a broken one', () => {
    store.resolveProviders().subscribe();
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush({
      ...RISK, scan_health: { durations_s: [], latest_s: null, slowdown: false },
    });

    expect(store.dataSources()).toBeNull();
    expect(store.scanLatestS()).toBeNull();
  });

  it('keeps the last good reading, says so, and still finishes the route when /risk fails', () => {
    store.resolveProviders().subscribe();
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush(RISK);

    let finished = 0;
    store.resolveProviders().subscribe({ complete: () => { finished += 1; } });
    backend.expectOne('/api/v1/system/health').flush(HEALTH);
    backend.expectOne('/api/v1/risk').flush(
      { error: { code: 'unavailable', message: 'down' } },
      { status: 503, statusText: 'Service Unavailable' },
    );

    expect(store.scanLatestS()).toBe(31);
    expect(store.riskError()).toBe('The admin is not responding.');
    expect(store.health()).toEqual(HEALTH);
    expect(finished).toBe(1);
  });

  it('shows the server message for a risk error that is not unavailability', () => {
    store.resolveRisk().subscribe();
    backend.expectOne('/api/v1/risk').flush(
      { error: { code: 'invalid', message: 'bad scan_health row' } },
      { status: 400, statusText: 'Bad Request' },
    );

    expect(store.riskError()).toBe('bad scan_health row');
  });

  it('reads only the scan status for the Scan tab', () => {
    store.resolveTab('scan').subscribe();
    backend.expectOne('/api/v1/system/scan').flush(SCAN);
    backend.expectNone('/api/v1/system/health');
    backend.expectNone('/api/v1/risk');
  });
});

const EVENTS_EMPTY: EventsSummary = {
  files: [], files_failed: [], lines_skipped: 0, providers: [], ratelimits: [],
  budget_failed_open: [],
  freshness: { scans: 0, age_s_p50: null, age_s_p95: null, by_source: {}, missing: 0 },
  scan: { scans: 0, duration_s_p50: null, duration_s_p90: null, phases: [] },
  latency: { signal_to_post_s: { n: 0, p50: null, p90: null },
             touch_to_detect_s: { n: 0, p50: null, p90: null } },
  errors: [],
};

describe('System › Events range (v261)', () => {
  it('offers 1, 5 and 10 days', () => {
    expect([...EVENT_RANGES]).toEqual([1, 5, 10]);
  });

  it('reads 5 and 10 from ?range= and falls back to 1 for anything else', () => {
    expect(eventRangeFrom('5')).toBe(5);
    expect(eventRangeFrom('10')).toBe(10);
    expect(eventRangeFrom('1')).toBe(1);
    for (const raw of [null, undefined, '', '7', 'abc', '05', '5.0', '-5']) {
      expect(eventRangeFrom(raw), String(raw)).toBe(1);
    }
  });

  it('places Events after Providers and never refreshes it on an event', () => {
    expect([...SYSTEM_TABS]).toEqual(['scan', 'providers', 'events', 'settings', 'logs', 'users']);
    for (const event of ['scan', 'bot', 'settings'] as const) {
      expect(refreshOnSystem(event, routeFor('events'))).toBe(false);
    }
  });
});

describe('SystemStore events summary (v261)', () => {
  let store: InstanceType<typeof SystemStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        SystemStore,
      ],
    });
    store = TestBed.inject(SystemStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const summaryReq = (days: string) => backend.expectOne(
    (r) => r.url === '/api/v1/system/events/summary' && r.params.get('days') === days);

  it('starts idle and resolves the Events tab without a request', () => {
    expect(store.eventsState()).toEqual({ status: 'idle', data: null, error: null });
    store.resolveTab('events').subscribe();
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });

  it('loads the chosen range and holds the summary', () => {
    store.loadEvents(5);
    expect(store.eventsState().status).toBe('loading');
    summaryReq('5').flush({ ...EVENTS_EMPTY, files: ['2026-12-03'] });
    expect(store.eventsState()).toEqual({
      status: 'ok', data: { ...EVENTS_EMPTY, files: ['2026-12-03'] }, error: null,
    });
  });

  it('keeps the short server message on a failed read', () => {
    store.loadEvents(1);
    summaryReq('1').flush(
      { error: { code: 'unavailable', message: 'Could not read the event files' } },
      { status: 500, statusText: 'Internal Server Error' },
    );
    expect(store.eventsState()).toEqual({
      status: 'error', data: null, error: 'Could not read the event files',
    });
  });

  it('ignores an older range that answers after a newer one', () => {
    store.loadEvents(10);
    store.loadEvents(1);
    const slow = summaryReq('10');
    summaryReq('1').flush({ ...EVENTS_EMPTY, files: ['2026-12-03'] });
    slow.flush({ ...EVENTS_EMPTY, files: ['2026-12-03', '2026-12-02'] });
    expect(store.eventsState().data!.files).toEqual(['2026-12-03']);
    expect(store.eventsState().status).toBe('ok');
  });

  it('ignores an older range that fails after a newer one answered', () => {
    store.loadEvents(10);
    store.loadEvents(5);
    const slow = summaryReq('10');
    summaryReq('5').flush(EVENTS_EMPTY);
    slow.flush({ error: { code: 'unavailable', message: 'x' } }, { status: 500, statusText: 'x' });
    expect(store.eventsState().status).toBe('ok');
  });
});

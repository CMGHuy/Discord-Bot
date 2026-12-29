import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { describe, expect, it } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { Logs } from '../../api/models';
import { SystemStore } from '../../stores/system.store';
import { LOG_CONTROLS, LogsTab } from './logs-tab';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

function payload(overrides: Partial<Logs> = {}): Logs {
  return { source: 'bot', lines: 500, path: 'logs/bot.log', content: '', ...overrides };
}

/** SystemStore's onInit fires all three of settings/logs/scan together
 *  regardless of which tab component is under test -- flushed empty so
 *  they don't leave pending requests behind for a spec that only cares
 *  about logs. */
function flushOtherFetches(backend: HttpTestingController): void {
  backend
    .expectOne('/api/v1/system/settings')
    .flush({ sections: [], audit: [], restart_available: false });
  backend
    .expectOne((r) => r.url === '/api/v1/system/scan')
    .flush({ status: 'idle' } as never);
}

function seed(): { fixture: ComponentFixture<LogsTab>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      SystemStore,
    ],
  });
  const store = TestBed.inject(SystemStore);
  store.loadLogs();
  const fixture = TestBed.createComponent(LogsTab);
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describeFirstLoadStatesContract('LogsTab', () => {
  const { fixture, backend } = seed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne((r) => r.url === '/api/v1/system/logs')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('LogsTab states', () => {
  it('shows the empty state, not a spinner, for an empty log file', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs')
      .flush(payload({ content: '' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('This log is empty');
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('keeps the source picker and refresh button usable while the log is empty', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs')
      .flush(payload({ content: '' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const refresh = [...el.querySelectorAll('button')].find((b) =>
      b.textContent?.includes('Refresh'),
    );
    expect(refresh).toBeTruthy();
  });
});

describe('LogsTab after System moved onto sb-page (v195 Phase 4)', () => {
  it('leaves Clear to the page header and keeps source, Refresh and Raw', async () => {
    expect(LOG_CONTROLS.map((control) => control.id)).toEqual(['source', 'refresh', 'raw']);

    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs')
      .flush(payload({ content: 'started' }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const labels = [...el.querySelectorAll('button')].map((b) => b.textContent!.trim());
    expect(labels).toContain('Refresh');
    expect(labels).not.toContain('Clear');
    expect(el.querySelector('sb-confirm-dialog')).toBeNull();
    expect(el.querySelector('a.raw')).toBeTruthy();
  });

  it('holds no filter on its toolbar, so it draws no chip line and no Clear all (v277 §2.3)', async () => {
    expect(LOG_CONTROLS.some((control) => control.active || control.chip)).toBe(false);
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne((r) => r.url === '/api/v1/system/logs').flush(payload({ content: 'started' }));
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-toolbar .toolbar-summary, sb-toolbar .toolbar-chips')).toBeNull();
    expect(readFileSync(join(process.cwd(), 'src/app/workspaces/system/logs-tab.ts'), 'utf8')).toContain('no filter');
  });

  it('gives the panel-header toolbar a 12rem floor: a long log path left it 9px wide and spilled the buttons at 820 (v253 audit)', () => {
    expect(ruleBody(componentCss('app/workspaces/system/logs-tab.ts'), 'sb-toolbar')).toContain('min-width: 12rem');
  });
});

describe('LogsTab refresher source (v261)', () => {
  async function ready(): Promise<{
    fixture: ComponentFixture<LogsTab>;
    backend: HttpTestingController;
    el: HTMLElement;
  }> {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne((r) => r.url === '/api/v1/system/logs').flush(payload({ content: 'bot up' }));
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, backend, el: fixture.nativeElement as HTMLElement };
  }

  function sourceButton(el: HTMLElement, name: string): HTMLButtonElement | undefined {
    return [...el.querySelectorAll('button')].find((b) => b.textContent?.trim() === name);
  }

  it('offers bot, admin and refresher, with bot pressed', async () => {
    const { el } = await ready();
    for (const name of ['bot', 'admin', 'refresher']) {
      expect(sourceButton(el, name)).toBeTruthy();
    }
    expect(sourceButton(el, 'bot')!.getAttribute('aria-pressed')).toBe('true');
    expect(sourceButton(el, 'refresher')!.getAttribute('aria-pressed')).toBe('false');
  });

  it('loads the refresher log when its source is picked', async () => {
    const { fixture, backend, el } = await ready();
    sourceButton(el, 'refresher')!.click();
    backend
      .expectOne(
        (r) => r.url === '/api/v1/system/logs' && r.params.get('source') === 'refresher',
      )
      .flush(payload({ source: 'refresher', path: 'logs/refresher.log', content: 'refresher up' }));
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el.textContent).toContain('refresher up');
    expect(sourceButton(el, 'refresher')!.getAttribute('aria-pressed')).toBe('true');
    expect(el.querySelector('a.raw')!.getAttribute('href')).toContain('source=refresher');
  });

  it('clears the refresher log, not the bot log', async () => {
    const { fixture, backend, el } = await ready();
    sourceButton(el, 'refresher')!.click();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs' && r.method === 'GET')
      .flush(payload({ source: 'refresher', content: 'x' }));
    await fixture.whenStable();

    TestBed.inject(SystemStore).clearLogs();
    const clear = backend.expectOne(
      (r) => r.url === '/api/v1/system/logs' && r.method === 'DELETE',
    );
    expect(clear.request.params.get('source')).toBe('refresher');
  });
});

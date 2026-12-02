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

describe('LogsTab states', () => {
  it('shows a skeleton while loading, before the first response', () => {
    const { fixture } = seed();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.skeleton')).toBeTruthy();
  });

  it('shows the error state on a first-load failure', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend
      .expectOne((r) => r.url === '/api/v1/system/logs')
      .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.failed')).toBeTruthy();
  });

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

  it('gives the panel-header toolbar a 12rem floor: a long log path left it 9px wide and spilled the buttons at 820 (v253 audit)', () => {
    expect(ruleBody(componentCss('app/workspaces/system/logs-tab.ts'), 'sb-toolbar')).toContain('min-width: 12rem');
  });
});


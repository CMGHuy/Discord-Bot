import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { SystemStore } from '../../stores/system.store';
import { SCAN_CONTROLS, ScanTab } from './scan-tab';

async function botState(botAlive: boolean): Promise<Element> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      SystemStore,
    ],
  });
  const fixture = TestBed.createComponent(ScanTab);
  TestBed.inject(SystemStore).loadScan();
  TestBed.inject(HttpTestingController).expectOne('/api/v1/system/scan')
    .flush({ pending: false, paused: false, running: false, bot_alive: botAlive, bot_last_seen: null });
  await fixture.whenStable();
  fixture.detectChanges();
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('.states .state')]
    .find((state) => state.textContent!.includes('Bot '))!;
}

describe('Scan tab bot state', () => {
  it.each([[false, true], [true, false]])('bot alive %s: warning glyph %s', async (alive, shown) => {
    const state = await botState(alive);
    expect(state.querySelector('sb-icon.glyph') !== null).toBe(shown);
  });
});

describe('Scan tab controls', () => {
  it('declares a floor for every control', () => {
    expect(SCAN_CONTROLS.every((c) => c.inlineFrom !== undefined)).toBe(true);
  });

  it('keeps every scan command inline -- three short buttons never need a sheet', () => {
    expect(SCAN_CONTROLS.every((c) => c.inlineFrom === 'xs')).toBe(true);
  });

  it('holds commands, not filters: no active control, no Clear all (v277 §2.3)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/scan-tab.ts'), 'utf8');
    expect(SCAN_CONTROLS.some((control) => control.active || control.chip)).toBe(false);
    expect(src).not.toContain('[activeTotal]');
    expect(src).not.toContain('(clearedAll)');
    expect(src).toContain('no filter');
  });
});

describe('Scan tab after the Providers split (v195 §5.1)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/scan-tab.ts'), 'utf8');

  it('no longer carries the provider and swallowed-error panels; Providers does', () => {
    expect(src).not.toContain('sb-provider-health-panel');
    expect(src).not.toContain('sb-swallowed-errors-panel');
    expect(src).not.toContain('store.health');
  });

  it('does not paint a queued scan as a warning: it only waits its turn', () => {
    expect(src).toContain('<span class="state">Scan queued</span>');
  });
});

describe('Scan tab after System moved onto sb-page (v195 Phase 4)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/scan-tab.ts'), 'utf8');

  it('leaves Restart bot to the page header and keeps the explanation and the unavailable text', () => {
    expect(src).not.toContain('asking');
    expect(src).not.toContain('<sb-confirm-dialog');
    expect(src).toContain('Restart bot, in the page header,');
    expect(src).toContain('Restarting is unavailable in this deployment');
  });
});
